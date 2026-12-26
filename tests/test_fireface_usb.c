/* Unit test for the Fireface 802 and UCX II USB (Class Compliant) SysEx encoding and decoding,
 * and for what the backends send: a fake port records the messages (no device needed). */
#include <errno.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sound/asequencer.h>

#include "../engine/backend.h"
#include "../engine/digiface_usb.h"   /* DFU_STATE_* */
#include "../engine/fireface_fw.h"
#include "../engine/fireface_usb.h"

static int failed;

static void check(const char *what, long got, long want)
{
	if (got != want) {
		fprintf(stderr, "%s = 0x%lx (%ld), want 0x%lx (%ld)\n", what, got, got, want, want);
		failed = 1;
	}
}

static void check_bytes(const char *what, const uint8_t *got, const uint8_t *want, size_t n)
{
	if (memcmp(got, want, n) != 0) {
		fprintf(stderr, "%s:", what);
		for (size_t i = 0; i < n; i++)
			fprintf(stderr, " %02x", got[i]);
		fprintf(stderr, "\n");
		failed = 1;
	}
}

static void put_word(uint8_t *p, uint32_t w)
{
	for (int i = 0; i < 5; i++)
		p[i] = (uint8_t)((w >> (7 * i)) & 0x7f);
}

/* ---------- what the backends send, to a fake port ---------- */

#define MAX_SENT 25000

static struct {
	int subid;
	uint32_t word;         /* a register write's word, with its parity bit */
} sent[MAX_SENT];
static int n_sent;
static int n_frames;
static size_t bytes_sent;
static size_t max_batch_words;
static long port_room;         /* what the MIDI output buffer can take */
static int port_err;           /* what every write answers (0 = sent) */

static void reset_rec(void)
{
	n_sent = 0;
	n_frames = 0;
	bytes_sent = 0;
	max_batch_words = 0;
}

static int fake_write(struct ff802usb *f, const uint8_t *msg, size_t len)
{
	static const uint8_t head[] = { 0xf0, 0x00, 0x20, 0x0d, 0x10 };
	if (port_err)
		return port_err;
	check("valid sysex frame", len >= 7 && memcmp(msg, head, sizeof(head)) == 0 &&
	      msg[len - 1] == 0xf7, 1);
	n_frames++;
	bytes_sent += len;
	int subid = msg[5];
	if (subid == 0) {
		check("subid 0 payload is multiple of 5", (long)((len - 7) % 5), 0);
		size_t nw = (len - 7) / 5;
		check("batch size within 1..16", nw >= 1 && nw <= FF802USB_BATCH_MAX, 1);
		if (nw > max_batch_words)
			max_batch_words = nw;
		for (size_t k = 0; k < nw; k++) {
			uint32_t w = 0;
			for (int i = 0; i < 5; i++)
				w |= (uint32_t)msg[6 + 5 * k + i] << (7 * i);
			if (n_sent < MAX_SENT) {
				sent[n_sent].subid = 0;
				sent[n_sent].word = w;
			}
			n_sent++;
		}
	} else {
		if (n_sent < MAX_SENT) {
			sent[n_sent].subid = subid;
			sent[n_sent].word = 0;
		}
		n_sent++;
	}
	return 0;
}

static long fake_room(struct ff802usb *f)
{
	return port_room;
}

/* Sends until a sync has nothing left, with a given byte budget per tick. Returns sync calls. */
static int send_all_bytes(const struct ofm_backend *be, void *h, struct ofm_shm *s, bool full,
			  long budget)
{
	int calls = 0;
	port_room = budget;
	for (int before = -1; n_sent != before && calls < MAX_SENT; calls++, full = false) {
		before = n_sent;
		size_t b0 = bytes_sent;
		check("sync", be->sync(h, s, full), 0);
		check("bytes sent within budget", (long)(bytes_sent - b0) <= budget, 1);
	}
	check("the send comes to an end", calls < MAX_SENT, 1);
	return calls;
}

static void check_sends(const struct ofm_backend *be, const struct ffusb_model *m)
{
	static struct ofm_shm s;
	static uint32_t whole[MAX_SENT];
	const int n_src = m->n_src_in + m->n_out;
	const bool has_mute = m->out_mute_reg != 0;
	const int per_out = n_src + 1 + (has_mute ? 1 : 0);
	const int hdr_words = m->cc_mix_reg ? 1 : 0;
	/* Outputs 0, 1 and 3 are unmuted; the remaining (n_out - 3) muted outputs skip OUT_VOL=-650. */
	const int full = hdr_words + m->n_out * per_out - (has_mute ? (m->n_out - 3) : 0) + 3;   /* cc_mix, crosspoints, vol/mute, 3 cmds */
	void *h = be->create();

	memset(&s, 0, sizeof(s));
	if (m->cc_mix_reg) {
		s.matrix_seq = 2;
		s.dev_seq = 2;
	}
	s.gain[0][OFM_N_IN] = 1.0f;          /* playback 1 to output 1 */
	s.gain[1][2] = 0.5f;                 /* input 3 to output 2 */
	s.gain[2][0] = 1.0f;                 /* into a muted output */
	if (!m->mixer_v2)
		s.gain[3][OFM_N_IN - 1] = 1.0f;  /* a source the interface doesn't have */
	s.out_gain[0] = s.out_gain[1] = s.out_gain[3] = 1.0f;
	s.dev_cmd[0] = 0x3d200001;           /* three settings, with unused slots between */
	s.dev_cmd[7] = 0x00410123;
	s.dev_cmd[OFM_N_DEV_CMD - 1] = 0x00420001;
	if (has_mute) {
		/* legacy OUT_MUTE=0 and REG_CC_MIX=0 in dev_cmd must be ignored by engine */
		s.dev_cmd[10] = ffusb_out_mute_cmd(m, 2, false);
		s.dev_cmd[11] = (uint32_t)m->cc_mix_reg << 16;
	}

	/* the first sync after open: every crosspoint, volume (and CC_MIX/OUT_MUTE on UCX II),
	 * then settings in slot order, packed up to 16 words per SysEx frame, paced safely per
	 * tick so rapid bursts never overflow the USB MIDI FIFO. */
	reset_rec();
	port_room = 1 << 20;
	check("first sync tick", be->sync(h, &s, true), 0);
	check("single tick capped at safe burst limit", bytes_sent <= 192, 1);
	send_all_bytes(be, h, &s, false, 1 << 20);
	check("everything sent", n_sent, full);
	check("packed into 16-word frames", n_frames, (full + FF802USB_BATCH_MAX - 1) / FF802USB_BATCH_MAX);
	check("max batch used 16 words", (long)max_batch_words, FF802USB_BATCH_MAX);
	if (m->cc_mix_reg) {
		check("UCX II sends REG_CC_MIX=0 before crosspoints", sent[0].word,
		      ff802_parity((uint32_t)m->cc_mix_reg << 16));
	}
	check("first: input 1 to output 1, off", sent[hdr_words].word,
	      ff802_parity(ffusb_mix_cmd(m, 0, 0, 0.0f)));
	check("playback 1 to output 1", sent[hdr_words + m->n_src_in].word,
	      ff802_parity(ffusb_mix_cmd(m, 0, m->n_src_in, 1.0f)));
	check("output 1 volume after its crosspoints", sent[hdr_words + n_src].word,
	      ff802_parity(ffusb_vol_cmd(m, 0, 0)));
	if (has_mute) {
		check("unmuted output 1 clears OUT_MUTE after volume", sent[hdr_words + n_src + 1].word,
		      ff802_parity(ffusb_out_mute_cmd(m, 0, false)));
		check("input 3 to output 2", sent[hdr_words + per_out + 2].word,
		      ff802_parity(ffusb_mix_cmd(m, 1, 2, 0.5f)));
		/* muted output 3: OUT_MUTE=1 first, then crosspoints, skipping OUT_VOL=-650 */
		int o2 = hdr_words + 2 * per_out;
		check("muted output sets OUT_MUTE=1 first", sent[o2].word,
		      ff802_parity(ffusb_out_mute_cmd(m, 2, true)));
		check("muted output keeps its crosspoint behind hardware mute", sent[o2 + 1].word,
		      ff802_parity(ffusb_mix_cmd(m, 2, 0, 1.0f)));
		check("muted output skips OUT_VOL=-650", sent[o2 + 1 + n_src].word,
		      ff802_parity(ffusb_mix_cmd(m, 3, 0, 0.0f)));
	} else {
		check("input 3 to output 2", sent[n_src + 1 + 2].word,
		      ff802_parity(ffusb_mix_cmd(m, 1, 2, 0.5f)));
		check("a muted output's crosspoints are off", sent[2 * (n_src + 1)].word,
		      ff802_parity(ffusb_mix_cmd(m, 2, 0, 0.0f)));
		check("and its volume at the bottom", sent[2 * (n_src + 1) + n_src].word,
		      ff802_parity(ffusb_vol_cmd(m, 2, -650)));
	}
	check("settings last, in slot order", sent[full - 3].word, ff802_parity(0x3d200001));
	check("last setting", sent[full - 1].word, ff802_parity(0x00420001));
	check("routes", be->routes(h), 2);
	for (int i = 0; i < full; i++) {
		check("all register writes", sent[i].subid, 0);
		whole[i] = sent[i].word;
	}

	/* nothing changed: nothing is sent */
	reset_rec();
	check("idle sync", be->sync(h, &s, false), 0);
	check("idle sync is silent", n_sent, 0);

	/* mutating SHM without bumping seqlock is dirty-skipped */
	s.gain[1][2] = 1.0f;
	s.dev_cmd[7] = 0x00410124;
	check("dirty skip without seq bump", be->sync(h, &s, false), 0);
	check("nothing sent without seq bump", n_sent, 0);

	/* odd seqlock (writer in progress) skips torn reads */
	s.matrix_seq++;
	s.dev_seq++;
	check("odd seq skipped", be->sync(h, &s, false), 0);
	check("nothing sent on odd seq", n_sent, 0);

	/* once seqlocks become even: just those two writes in one batched frame */
	s.matrix_seq++;
	s.dev_seq++;
	check("change", be->sync(h, &s, false), 0);
	check("two writes", n_sent, 2);
	check("batched into one frame", n_frames, 1);
	check("the crosspoint", sent[0].word, ff802_parity(ffusb_mix_cmd(m, 1, 2, 1.0f)));
	check("the setting", sent[1].word, ff802_parity(0x00410124));

	/* muting an output */
	reset_rec();
	s.out_gain[0] = 0.0f;
	s.matrix_seq += 2;
	check("mute", be->sync(h, &s, false), 0);
	if (has_mute) {
		/* UCX II mute preserves hardware OUT_VOL: sends only OUT_MUTE=1 */
		check("UCX II mute is 1 word (OUT_MUTE only)", n_sent, 1);
		check("UCX II mute is 1 SysEx frame", n_frames, 1);
		check("UCX II OUT_MUTE=1", sent[0].word,
		      ff802_parity(ffusb_out_mute_cmd(m, 0, true)));
	} else {
		check("crosspoint and volume", n_sent, 2);
		check("crosspoint off first", sent[0].word,
		      ff802_parity(ffusb_mix_cmd(m, 0, m->n_src_in, 0.0f)));
		check("then the volume", sent[1].word, ff802_parity(ffusb_vol_cmd(m, 0, -650)));
	}
	check("one route left", be->routes(h), 1);

	/* a write that fails is reported and sent again by the next sync */
	reset_rec();
	s.out_gain[0] = 1.0f;
	s.matrix_seq += 2;
	port_err = -ETIMEDOUT;
	check("port does not take it", be->sync(h, &s, false), -ETIMEDOUT);
	port_err = 0;
	check("retry", be->sync(h, &s, false), 0);
	if (has_mute) {
		/* Hardware kept OUT_VOL=0 while muted, so unmuting back to 0 dB sends OUT_MUTE=0 */
		check("UCX II unmute clears OUT_MUTE", n_sent, 1);
		check("UCX II unmute word", sent[0].word,
		      ff802_parity(ffusb_out_mute_cmd(m, 0, false)));
	} else {
		check("both writes went out", n_sent, 2);
	}
	s.gain[1][2] = 0.5f;
	s.dev_cmd[7] = 0x00410123;
	s.matrix_seq += 2;
	s.dev_seq += 2;

	/* Small and varied byte budgets: full resend arrives whole, in exact order, never exceeding
	 * the per-tick room budget. */
	static const long budgets[] = { 12, 17, 22, 35, 87, 150, 384, 1024 };
	for (size_t bi = 0; bi < sizeof(budgets) / sizeof(budgets[0]); bi++) {
		reset_rec();
		send_all_bytes(be, h, &s, true, budgets[bi]);
		check("the whole resend", n_sent, full);
		for (int i = 0; i < full && i < n_sent; i++)
			if (sent[i].word != whole[i]) {
				check("same messages in the same order", sent[i].word, whole[i]);
				break;
			}
	}
	/* no room at all: nothing goes out, nothing is lost */
	reset_rec();
	port_room = FF802USB_MSG_LEN - 1;
	check("full buffer", be->sync(h, &s, true), 0);
	check("nothing sent into a full buffer", n_sent, 0);
	send_all_bytes(be, h, &s, false, 4096);
	check("then everything", n_sent, full);
	/* a change during a resend goes out in its place, not ahead of what waits before it */
	reset_rec();
	port_room = 87;   /* one 16-word batch */
	check("resend starts", be->sync(h, &s, true), 0);
	s.dev_cmd[0] = 0x3d200002;
	s.dev_seq += 2;
	send_all_bytes(be, h, &s, false, 4096);
	check("the resend with the change", n_sent, full);
	check("the changed setting in its slot", sent[full - 3].word, ff802_parity(0x3d200002));

	/* meters() respects output_room() when MIDI buffer is nearly full */
	reset_rec();
	port_room = 10;
	check("meters with tiny room skips write", be->meters(h, &s), -ETIMEDOUT);
	check("nothing written when room < 19", n_sent, 0);

	/* the meter read asks for the levels and sends the keep-alive, counting 0 to 15 */
	reset_rec();
	port_room = 4096;
	for (int i = 0; i < 17; i++)
		check("no levels have come", be->meters(h, &s), -ETIMEDOUT);
	check("two messages a read", n_sent, 34);
	check("the level request", sent[0].subid, 2);
	check("then the keep-alive", sent[1].word, ff802_parity((uint32_t)FF802USB_REG_SERIAL << 16));
	check("counting up", sent[31].word, ff802_parity((uint32_t)FF802USB_REG_SERIAL << 16 | 15));
	check("and around", sent[33].word, ff802_parity((uint32_t)FF802USB_REG_SERIAL << 16));
	be->destroy(h);
}

static void check_ucx2_handshake_and_readback(void)
{
	static struct ofm_shm s;
	const struct ofm_backend *be = &ofm_backend_ucx2;
	void *h = be->create();
	uint8_t pkt[32];

	/* Handshake: 0x3f00=0 (with odd parity bit 31) MUST be sent before dump 0x3e04=0x67cd */
	reset_rec();
	port_room = 4096;
	check("request dump succeeds", ffusb_request_dump(h), 0);
	check("handshake sends 2 messages", n_sent, 2);
	check("first word is keep-alive 0x3f00 with odd parity", sent[0].word,
	      ff802_parity(0x3f000000u));
	check("keep-alive has odd parity bit 31 set", (sent[0].word >> 31) & 1u, 1);
	check("second word is UCX II dump 0x3e0467cd with odd parity", sent[1].word,
	      ff802_parity(0x3e0467cdu));
	check("dump has odd parity bit 31 set", (sent[1].word >> 31) & 1u, 1);

	/* Non-destructive startup: when matrix_seq == 0 && dev_seq == 0 (no saved matrix.bin
	 * and no GUI writes yet), UCX II sends ONLY REG_CC_MIX=0 and does NOT overwrite hardware
	 * volumes, mutes, crosspoints, or preamps. */
	port_room = 1 << 20;
	memset(&s, 0, sizeof(s));
	s.out_gain[6] = 1.0f;                 /* PH 7/8 L at 0 dB */
	s.out_gain[0] = 1.0f;                 /* AN 1 at 0 dB */
	s.gain[6][OFM_N_IN] = 1.0f;           /* playback 1 -> PH 7/8 L */
	s.dev_cmd[0] = 0x00080064u;           /* IN 1 gain = 10.0 dB */
	reset_rec();
	check("non-destructive initial sync", be->sync(h, &s, true), 0);
	check("only REG_CC_MIX=0 sent when seqs are 0", n_sent, 1);
	check("word is REG_CC_MIX=0", sent[0].word, ff802_parity(0x307b0000u));
	reset_rec();
	check("follow-up sync while seqs stay 0", be->sync(h, &s, false), 0);
	check("zero writes after REG_CC_MIX=0", n_sent, 0);

	/* Once saved matrix.bin or GUI writes bump seqs, full sync runs normally (paced). */
	s.matrix_seq = 2;
	s.dev_seq = 2;
	reset_rec();
	send_all_bytes(be, h, &s, true, 1 << 20);
	reset_rec();
	check("initial full sync completed cleanly", be->sync(h, &s, false), 0);
	check("no leftover words after initial sync", n_sent, 0);

	/* Front-panel knob turns on UCX II: PH 7/8 L volume -> -12.0 dB (0x0680 = -120),
	 * PH 7/8 L muted (0x0682 = 1), IN 1 gain -> 25.0 dB (0x0008 = 250),
	 * DSP load 0x3080 = 0x2406, sync status 0x3081 = 0xffff. */
	memcpy(pkt, (uint8_t[]){ 0xf0, 0x00, 0x20, 0x0d, 0x10, 0x00 }, 6);
	put_word(pkt + 6, 0x06800000u | (uint16_t)(-120));
	put_word(pkt + 11, 0x06820001u);
	put_word(pkt + 16, 0x000800fau);
	put_word(pkt + 21, 0x30802406u);
	put_word(pkt + 26, 0x3081ffffu);
	pkt[31] = 0xf7;
	check("feed subid 0 batch", ffusb_feed_sysex(h, pkt, 32, &s), 0);
	check("hw_dsp_load updated", s.hw_dsp_load, 0x2406);
	check("hw_sync_status updated", s.hw_sync_status, 0xffff);
	check("5 events pushed to ring buffer", s.hw_ev_head, 5);
	check("event 0 reg", s.hw_events[0].reg, 0x0680);
	check("event 0 val", s.hw_events[0].val, (uint16_t)(-120));
	check("event 0 flags", s.hw_events[0].flags, OFM_HW_EV_REG);
	check("event 2 reg (IN 1 gain)", s.hw_events[2].reg, 0x0008);
	check("event 2 val", s.hw_events[2].val, 250);

	/* Even if another channel changes in SHM before GUI reads hw_events, front-panel
	 * PH 7/8 volume/mute and IN 1 gain MUST NOT snap back! */
	reset_rec();
	s.out_gain[0] = 0.5f;
	s.matrix_seq += 2;
	s.dev_cmd[1] = 0x00470001u;           /* unrelated channel setting */
	s.dev_seq += 2;
	check("sync other channel", be->sync(h, &s, false), 0);
	check("only unrelated vol and setting sent", n_sent, 2);
	check("unrelated out 0 vol sent", sent[0].word,
	      ff802_parity(ffusb_vol_cmd(&ucx2usb_model, 0, -60)));
	check("unrelated setting sent", sent[1].word, ff802_parity(0x00470001u));

	/* Now GUI reads hw_events and adopts the front-panel values into SHM: zero echo writes! */
	reset_rec();
	s.dev_cmd[0] = 0x000800fau;           /* matches IN 1 gain = 250 */
	s.dev_seq += 2;
	check("GUI adopts IN 1 gain", be->sync(h, &s, false), 0);
	check("zero echo write for adopted IN 1 gain", n_sent, 0);

	/* Adopt PH 7/8 volume = -12.0 dB (unmuted after front-panel unmute) */
	memcpy(pkt, (uint8_t[]){ 0xf0, 0x00, 0x20, 0x0d, 0x10, 0x00 }, 6);
	put_word(pkt + 6, 0x06820000u);       /* front panel unmuted */
	pkt[11] = 0xf7;
	ffusb_feed_sysex(h, pkt, 12, &s);
	reset_rec();
	s.out_gain[6] = powf(10.0f, -12.0f / 20.0f);
	s.matrix_seq += 2;
	check("GUI adopts PH 7/8 -12 dB", be->sync(h, &s, false), 0);
	check("zero echo write for adopted PH 7/8 vol/mute", n_sent, 0);

	/* Now user drags GUI fader to -6.0 dB: MUST send to hardware even if a stale report arrives */
	reset_rec();
	s.out_gain[6] = 0.5f;
	s.matrix_seq += 2;
	/* Stale hardware report arrives while GUI override is pending (matrix_seq != last_matrix_seq) */
	memcpy(pkt, (uint8_t[]){ 0xf0, 0x00, 0x20, 0x0d, 0x10, 0x00 }, 6);
	put_word(pkt + 6, 0x06800000u | (uint16_t)(-60));
	pkt[11] = 0xf7;
	ffusb_feed_sysex(h, pkt, 12, &s);
	check("GUI overrides PH 7/8 to -6 dB", be->sync(h, &s, false), 0);
	check("new volume sent despite stale report during active GUI edit", n_sent, 1);
	check("PH 7/8 -6 dB word", sent[0].word,
	      ff802_parity(ffusb_vol_cmd(&ucx2usb_model, 6, -60)));

	/* Unmuting after a hardware OUT_VOL change while muted restores OUT_VOL before OUT_MUTE=0 */
	reset_rec();
	s.out_gain[6] = 0.0f;
	s.matrix_seq += 2;
	check("mute PH 7/8 L", be->sync(h, &s, false), 0);
	check("mute PH 7/8 L sends only OUT_MUTE=1", n_sent, 1);
	check("mute word", sent[0].word, ff802_parity(ffusb_out_mute_cmd(&ucx2usb_model, 6, true)));
	memcpy(pkt, (uint8_t[]){ 0xf0, 0x00, 0x20, 0x0d, 0x10, 0x00 }, 6);
	put_word(pkt + 6, 0x06800000u | (uint16_t)(-240));
	pkt[11] = 0xf7;
	ffusb_feed_sysex(h, pkt, 12, &s);
	reset_rec();
	s.out_gain[6] = 0.5f;                 /* -6.0 dB */
	s.matrix_seq += 2;
	check("unmute PH 7/8 L restores vol", be->sync(h, &s, false), 0);
	check("unmute sends vol then mute=0", n_sent, 2);
	check("unmute vol -6 dB first", sent[0].word,
	      ff802_parity(ffusb_vol_cmd(&ucx2usb_model, 6, -60)));
	check("unmute clears OUT_MUTE second", sent[1].word,
	      ff802_parity(ffusb_out_mute_cmd(&ucx2usb_model, 6, false)));

	/* Hash-map readback lookup on last dev_cmd slot adopts value without echo write */
	s.dev_cmd[OFM_N_DEV_CMD - 1] = 0x00420001u;
	s.dev_seq += 2;
	check("sync high dev_cmd slot", be->sync(h, &s, false), 0);
	memcpy(pkt, (uint8_t[]){ 0xf0, 0x00, 0x20, 0x0d, 0x10, 0x00 }, 6);
	put_word(pkt + 6, 0x00420009u);
	pkt[11] = 0xf7;
	ffusb_feed_sysex(h, pkt, 12, &s);
	reset_rec();
	s.dev_cmd[OFM_N_DEV_CMD - 1] = 0x00420009u;
	s.dev_seq += 2;
	check("adopt high dev_cmd slot", be->sync(h, &s, false), 0);
	check("zero echo write via hash map", n_sent, 0);

	/* Ring buffer wrap-around and overflow counter */
	s.hw_ev_head = 0;
	s.hw_ev_tail = 0;
	s.hw_ev_overflow = 0;
	memcpy(pkt, (uint8_t[]){ 0xf0, 0x00, 0x20, 0x0d, 0x10, 0x00 }, 6);
	pkt[11] = 0xf7;
	for (uint32_t i = 0; i < OFM_HW_EVENTS_CAP + 5; i++) {
		put_word(pkt + 6, (0x0100u << 16) | (i & 0xffffu));
		ffusb_feed_sysex(h, pkt, 12, &s);
	}
	check("ring capped at 4096", s.hw_ev_head, OFM_HW_EVENTS_CAP);
	check("5 overflows counted", s.hw_ev_overflow, 5);
	check("slot 0 kept oldest", s.hw_events[0].val, 0);
	check("last slot kept 4095th", s.hw_events[OFM_HW_EVENTS_CAP - 1].val,
	      OFM_HW_EVENTS_CAP - 1);
	/* Consumer drains 2 events -> 2 new events wrap into slots 0 and 1 */
	s.hw_ev_tail = 2;
	put_word(pkt + 6, (0x0100u << 16) | 0x1234u);
	ffusb_feed_sysex(h, pkt, 12, &s);
	check("head advanced to 4097", s.hw_ev_head, OFM_HW_EVENTS_CAP + 1);
	check("wrapped into slot 0", s.hw_events[0].val, 0x1234);

	be->destroy(h);
}

static void check_meter_modes_and_rx_large(void)
{
	static struct ofm_shm s;
	struct ff802usb_info info = { .m = &ucx2usb_model, .clock = -1, .rate = -1 };
	uint8_t pkt[7 + 5 * 3 * 22];

	/* Default meter_mode = 0: inputs pre-FX (subid 4), outputs post-fader (subid 5),
	 * plus over counter extraction from peak & 0xf. */
	memset(&s, 0, sizeof(s));
	memset(pkt, 0, sizeof(pkt));
	memcpy(pkt, (uint8_t[]){ 0xf0, 0x00, 0x20, 0x0d, 0x10, 0x01 }, 6);   /* subid 1 (post-FX) */
	put_word(pkt + 6 + 5 * (3 * 0 + 2), 0x04000003u);
	pkt[sizeof(pkt) - 1] = 0xf7;
	ff802usb_handle_sysex(pkt, sizeof(pkt), &info, &s);
	check("subid 1 ignored when meter_mode bit 0 is 0", s.peak_src[0] == 0.0f, 1);

	pkt[5] = 0x03;   /* subid 3 (outputs pre-fader) */
	ff802usb_handle_sysex(pkt, sizeof(pkt), &info, &s);
	check("subid 3 ignored when meter_mode bit 1 is 0", s.peak_out[0] == 0.0f, 1);

	pkt[5] = 0x05;   /* subid 5 (outputs post-fader): real live UCX II peak_raw 0x07fffff4 */
	put_word(pkt + 6 + 5 * (3 * 0 + 2), 0x07fffff4u);
	put_word(pkt + 6 + 5 * (3 * 1 + 2), 0x07e78a30u);
	ff802usb_handle_sysex(pkt, sizeof(pkt), &info, &s);
	check("subid 5 accepted in post-fader mode", fabsf(s.peak_out[0] - 1.0f) < 1e-4f, 1);
	check("over counter extracted (4)", s.over_out[0] == 4.0f, 1);
	check("zero over counter stays 0", s.over_out[1] == 0.0f, 1);

	/* Switch meter_mode: bit 0 = post-FX inputs (subid 1), bit 1 = pre-fader outputs (subid 3) */
	memset(&s, 0, sizeof(s));
	s.meter_mode = OFM_METER_IN_POST_FX | OFM_METER_OUT_PRE_FADER;
	pkt[5] = 0x04;   /* pre-FX inputs ignored */
	put_word(pkt + 6 + 5 * (3 * 0 + 2), 0x07fffff2u);
	ff802usb_handle_sysex(pkt, sizeof(pkt), &info, &s);
	check("subid 4 ignored when meter_mode bit 0 is 1", s.peak_src[0] == 0.0f, 1);

	pkt[5] = 0x01;   /* post-FX inputs accepted */
	ff802usb_handle_sysex(pkt, sizeof(pkt), &info, &s);
	check("subid 1 accepted when meter_mode bit 0 is 1", fabsf(s.peak_src[0] - 1.0f) < 1e-4f, 1);
	check("input over counter extracted (2)", s.over_src[0] == 2.0f, 1);

	pkt[5] = 0x05;   /* post-fader outputs ignored */
	ff802usb_handle_sysex(pkt, sizeof(pkt), &info, &s);
	check("subid 5 ignored when meter_mode bit 1 is 1", s.peak_out[0] == 0.0f, 1);

	pkt[5] = 0x03;   /* pre-fader outputs accepted */
	ff802usb_handle_sysex(pkt, sizeof(pkt), &info, &s);
	check("subid 3 accepted when meter_mode bit 1 is 1", fabsf(s.peak_out[0] - 1.0f) < 1e-4f, 1);

	/* Large SysEx packet > 4096 bytes reassembled cleanly in 16384-byte rx.buf */
	static uint8_t big[7 + 5 * 1200];   /* 6007 bytes > 4096 */
	static struct ff802usb_rx rx;
	memset(&rx, 0, sizeof(rx));
	memset(&s, 0, sizeof(s));
	memcpy(big, (uint8_t[]){ 0xf0, 0x00, 0x20, 0x0d, 0x10, 0x00 }, 6);
	for (size_t i = 0; i < 1200; i++)
		put_word(big + 6 + 5 * i, 0x01000000u | (uint32_t)(i & 0xffffu));
	put_word(big + 6 + 5 * 1199, 0x30801234u);
	big[sizeof(big) - 1] = 0xf7;
	unsigned int before_replies = info.replies;
	ff802usb_rx_feed(&rx, big, 2500, &info, &s);
	ff802usb_rx_feed(&rx, big + 2500, sizeof(big) - 2500, &info, &s);
	check("6007-byte sysex handled by 16 KB rx.buf", info.replies, before_replies + 1);
	check("last word in 6007-byte sysex decoded", s.hw_dsp_load, 0x1234);
}

int main(void)
{
	uint8_t msg[FF802USB_MSG_LEN];
	uint8_t batch[FF802USB_BATCH_LEN(FF802USB_BATCH_MAX)];

	ffusb_port = (struct ffusb_port){ fake_write, fake_room };
	check_sends(&ofm_backend_ff802usb, &ff802usb_model);
	check_sends(&ofm_backend_ucx2, &ucx2usb_model);
	check_sends(&ofm_backend_ufx, &ufxusb_model);
	check_sends(&ofm_backend_ufx2, &ufx2usb_model);
	check_sends(&ofm_backend_ufx3, &ufx3usb_model);
	check_sends(&ofm_backend_ufxplus, &ufxplususb_model);
	check_ucx2_handshake_and_readback();
	check_meter_modes_and_rx_large();

	/* multi-word batch encoder edge cases */
	uint32_t words16[FF802USB_BATCH_MAX];
	for (size_t i = 0; i < FF802USB_BATCH_MAX; i++)
		words16[i] = 0x05000000u + (uint32_t)i;
	check("batch 0 rejected", (long)ff802usb_reg_batch_msg(words16, 0, batch, sizeof(batch)), 0);
	check("batch 17 rejected", (long)ff802usb_reg_batch_msg(words16, 17, batch, sizeof(batch)), 0);
	check("batch too small buffer rejected",
	      (long)ff802usb_reg_batch_msg(words16, 16, batch, sizeof(batch) - 1), 0);
	check("batch 16 length is 87",
	      (long)ff802usb_reg_batch_msg(words16, 16, batch, sizeof(batch)), 87);
	check("batch ends with F7", batch[86], 0xf7);

	check("UFX+ card match", ofm_card_match("Fireface UFX+ (123)", ufxplususb_model.card), 1);
	check("UFX II is not UFX+", ofm_card_match("Fireface UFX II", ufxplususb_model.card), 0);
	check("UFX III is not UFX+", ofm_card_match("Fireface UFX III", ufxplususb_model.card), 0);
	check("UFX+ is not original UFX", ofm_card_match("Fireface UFX+ (123)", ufxusb_model.card),
	      0);
	unsigned int duplex = SNDRV_SEQ_PORT_CAP_READ | SNDRV_SEQ_PORT_CAP_WRITE |
			      SNDRV_SEQ_PORT_CAP_SUBS_READ | SNDRV_SEQ_PORT_CAP_SUBS_WRITE;
	unsigned int caps[] = { 1u << 9, duplex, duplex, duplex };
	check("UFX+ last port", ffusb_select_control_port(-1, caps, 4), 3);
	check("fixed port ignores UMP", ffusb_select_control_port(1, caps, 4), 2);
	check("UFX+ incomplete ports", ffusb_select_control_port(-1, caps, 3), -1);
	caps[3] = SNDRV_SEQ_PORT_CAP_READ;
	check("UFX+ refuses an unusable last port", ffusb_select_control_port(-1, caps, 4), -1);
	check("UFX+ input unity", ffusb_mix_cmd(&ufxplususb_model, 0, 0, 1.0f), 0x40000000);
	check("UFX+ right input unity", ffusb_mix_cmd(&ufxplususb_model, 1, 0, 1.0f),
	      0x40008000);
	check("UFX+ playback", ffusb_mix_cmd(&ufxplususb_model, 0, 94, 1.0f), 0x57800000);
	check("UFX+ mixer mute", ffusb_mix_cmd(&ufxplususb_model, 0, 0, 0.0f), 0x40003448);
	check("UFX+ last output volume", ffusb_vol_cmd(&ufxplususb_model, 93, -650),
	      0x2310fd76);

	check("UFX input mixer", ffusb_mix_cmd(&ufxusb_model, 0, 0, 1.0f),
	      ff802_mixer_cmd(0, 0, ff802usb_encode_gain(1.0f)));
	check("UFX output volume address", ffusb_vol_cmd(&ufxusb_model, 0, -650),
	      0x1e00fd76);
	check("UFX II input mixer unity", ffusb_mix_cmd(&ufx2usb_model, 0, 0, 1.0f),
	      0x40004000);
	check("UFX II playback mixer", ffusb_mix_cmd(&ufx2usb_model, 0, 30, 1.0f),
	      0x47804000);
	check("UFX II output volume address", ffusb_vol_cmd(&ufx2usb_model, 29, -650),
	      0x0b10fd76);
	check("UFX III input mixer unity", ffusb_mix_cmd(&ufx3usb_model, 0, 0, 1.0f),
	      0x40004000);
	check("UFX III right mixer channel", ffusb_mix_cmd(&ufx3usb_model, 1, 0, 1.0f),
	      0x4000c000);
	check("UFX III playback mixer", ffusb_mix_cmd(&ufx3usb_model, 0, 94, 1.0f),
	      0x57804000);
	check("UFX III mixer minimum gain", ffusb_mix_cmd(&ufx3usb_model, 0, 0, 0.0f),
	      0x40007d76);
	check("UFX III output volume address", ffusb_vol_cmd(&ufx3usb_model, 93, -650),
	      0x2310fd76);

	/* oscmix's protocol notes: mute output 3 (register 0x0582 = 1), no parity bit */
	static const uint8_t mute[] = { 0xf0, 0x00, 0x20, 0x0d, 0x10, 0x00,
					0x01, 0x00, 0x08, 0x2c, 0x00, 0xf7 };
	ff802usb_reg_msg(0x05820001, msg);
	check_bytes("mute msg", msg, mute, sizeof(mute));
	/* a packet captured from an 802: register 0x3f00 = 0x0900, with the parity bit */
	static const uint8_t serial[] = { 0xf0, 0x00, 0x20, 0x0d, 0x10, 0x00,
					  0x00, 0x12, 0x00, 0x78, 0x0b, 0xf7 };
	ff802usb_reg_msg(0x3f000900, msg);
	check_bytes("serial msg", msg, serial, sizeof(serial));
	/* the UCX II's input 1 mute off is register 0 = 0. The GUI sends it as 0x80000000 (with its
	 * parity bit) because a 0 word is an empty slot; on the wire it is the same message */
	static const uint8_t in1_mute[] = { 0xf0, 0x00, 0x20, 0x0d, 0x10, 0x00,
					    0x00, 0x00, 0x00, 0x00, 0x08, 0xf7 };
	ff802usb_reg_msg(0x80000000, msg);
	check_bytes("input 1 mute msg", msg, in1_mute, sizeof(in1_mute));
	ff802usb_reg_msg(0, msg);
	check_bytes("register 0 = 0 msg", msg, in1_mute, sizeof(in1_mute));
	check("parity of 0", ff802_parity(0), 0x80000000);
	check("parity is idempotent", ff802_parity(0x80c00000), 0x80c00000);

	check("gain off", ff802usb_encode_gain(0.0f), 0);
	check("gain neg", ff802usb_encode_gain(-1.0f), 0);
	check("gain nan", ff802usb_encode_gain(NAN), 0);
	check("gain -inf", ff802usb_encode_gain(-INFINITY), 0);
	check("gain +inf", ff802usb_encode_gain(INFINITY), 0xa000);
	check("gain huge", ff802usb_encode_gain(1e30f), 0xa000);
	check("gain unity", ff802usb_encode_gain(1.0f), 0x9000);
	check("gain +6 dB", ff802usb_encode_gain(2.0f), 0xa000);
	check("gain clamp", ff802usb_encode_gain(8.0f), 0xa000);
	check("gain -6 dB", ff802usb_encode_gain(0.5f), 0x4000);
	check("gain -40 dB", ff802usb_encode_gain(0.01f), 328);
	check("gain tiny floor", ff802usb_encode_gain(1e-20f), 1);

	check("rate 48k", ff802usb_rate(2), 48000);
	check("rate 192k", ff802usb_rate(8), 192000);
	check("rate bad", ff802usb_rate(9), 0);

	/* register notifications: clock source and rate */
	struct ff802usb_info info = { .m = &ff802usb_model, .clock = -1, .rate = -1 };
	static struct ofm_shm s;
	uint8_t pkt[7 + 5 * 3 * 30];
	memset(&s, 0, sizeof(s));
	memcpy(pkt, (uint8_t[]){ 0xf0, 0x00, 0x20, 0x0d, 0x10, 0x00 }, 6);
	put_word(pkt + 6, 0x3d200003);
	put_word(pkt + 11, 0x3d210005);
	pkt[16] = 0xf7;
	/* link health: no reply until the unit sends something, however long that takes */
	check("link: opened", ffusb_link_state(&info, 0), DFU_STATE_NO_REPLY);
	check("link: never answered", ffusb_link_state(&info, 10 * FFUSB_REPLY_TIMEOUT_MS),
	      DFU_STATE_NO_REPLY);
	pkt[3] = 0x0e;   /* not RME's header: not a reply */
	check("foreign sysex", ff802usb_handle_sysex(pkt, 17, &info, &s), -1);
	check("foreign sysex is no reply", info.replies, 0);
	pkt[3] = 0x0d;
	check("subid", ff802usb_handle_sysex(pkt, 17, &info, &s), 0);
	check("clock", info.clock, 3);
	check("rate", info.rate, 5);
	check("replies", info.replies, 1);
	check("link: answered", ffusb_link_state(&info, 0), DFU_STATE_ACTIVE);
	/* it has sent no levels yet, so silence says nothing: no reopen and resend */
	check("link: no levels, silent", ffusb_link_state(&info, FFUSB_REPLY_TIMEOUT_MS),
	      DFU_STATE_ACTIVE);

	/* levels: subid 4 (inputs), channel 3 at half scale; delivered in two pieces */
	memset(pkt, 0, sizeof(pkt));
	memcpy(pkt, (uint8_t[]){ 0xf0, 0x00, 0x20, 0x0d, 0x10, 0x04 }, 6);
	put_word(pkt + 6 + 5 * (3 * 2 + 2), (1u << 22) << 4);   /* peak word of channel 3 */
	put_word(pkt + 6 + 5 * (3 * 2 + 1), 1u << 19);   /* its RMS, high word: 0.25^2 * 2^55 */
	put_word(pkt + 6 + 5 * (3 * 3), 0x80000000u);     /* channel 4: low word only */
	pkt[sizeof(pkt) - 1] = 0xf7;
	struct ff802usb_rx rx = { 0 };
	ff802usb_rx_feed(&rx, pkt, 100, &info, &s);
	ff802usb_rx_feed(&rx, pkt + 100, sizeof(pkt) - 100, &info, &s);
	check("level packets", info.level_packets, 1);
	check("level packets are replies", info.replies, 2);
	/* once levels have come, they come all the time: 3 s without any is a dead link */
	check("link: levels", ffusb_link_state(&info, FFUSB_REPLY_TIMEOUT_MS - 1), DFU_STATE_ACTIVE);
	check("link: levels stopped", ffusb_link_state(&info, FFUSB_REPLY_TIMEOUT_MS), -ENODATA);
	if (fabsf(s.peak_src[2] - 0.5f) > 1e-6f || s.peak_src[1] != 0.0f) {
		fprintf(stderr, "input meters: %g %g\n", s.peak_src[1], s.peak_src[2]);
		failed = 1;
	}
	if (fabsf(s.rms_src[2] - 0.25f) > 1e-6f || fabsf(s.rms_src[3] - 0x1p-12f) > 1e-9f ||
	    s.rms_src[1] != 0.0f || s.over_src[2] != 0.0f) {
		fprintf(stderr, "input RMS: %g %g %g\n", s.rms_src[1], s.rms_src[2], s.rms_src[3]);
		failed = 1;
	}

	/* output volume: the 802's channel commands; the UCX II's 0x0500 + 0x40 * output */
	check("802 vol", ffusb_vol_cmd(&ff802usb_model, 0, -60), 0x1e00ffc4);
	check("802 vol out 3", ffusb_vol_cmd(&ff802usb_model, 2, 0), 0x20000000);
	check("UCX II vol out 3", ffusb_vol_cmd(&ucx2usb_model, 2, -650), 0x0580fd76);
	check("UCX II mute out 3", ffusb_out_mute_cmd(&ucx2usb_model, 2, true), 0x05820001);

	/* UCX II: clock registers 0x3064/0x3065, 20 inputs */
	info = (struct ff802usb_info){ .m = &ucx2usb_model, .clock = -1, .rate = -1 };
	memset(&s, 0, sizeof(s));
	memset(pkt, 0, sizeof(pkt));
	memcpy(pkt, (uint8_t[]){ 0xf0, 0x00, 0x20, 0x0d, 0x10, 0x00 }, 6);
	put_word(pkt + 6, 0x30640004);
	put_word(pkt + 11, 0x30650001);
	pkt[16] = 0xf7;
	ff802usb_handle_sysex(pkt, 17, &info, &s);
	check("UCX II clock", info.clock, 4);
	check("UCX II rate", info.rate, 1);
	memset(pkt, 0, sizeof(pkt));
	memcpy(pkt, (uint8_t[]){ 0xf0, 0x00, 0x20, 0x0d, 0x10, 0x04 }, 6);
	put_word(pkt + 6 + 5 * (3 * 25 + 2), (1u << 22) << 4);  /* past the UCX II's inputs */
	pkt[sizeof(pkt) - 1] = 0xf7;
	ff802usb_handle_sysex(pkt, sizeof(pkt), &info, &s);
	check("UCX II ignores channel 26", s.peak_src[25] != 0.0f, 0);

	/* the rawmidi proc file */
	const char *proc =
		"Fireface 802 (23735948)\n\n"
		"Output 0\n  Tx bytes     : 0\n"
		"Output 1\n  Tx bytes     : 120\n  Owner PID    : 1234\n  Mode         : native\n"
		"  Buffer size  : 4096\n  Avail        : 4000\n"
		"Input 0\n  Rx bytes     : 0\n";
	check("avail 1", ff802usb_proc_avail(proc, 1), 4000);
	check("avail 0 (closed)", ff802usb_proc_avail(proc, 0), -1);
	check("avail 2 (none)", ff802usb_proc_avail(proc, 2), -1);

	/* stream0 and hw_params fallback rate parsing */
	const char *stream0 =
		"RME Fireface UCX II (12345678) at usb-0000:77:00.0-1, high speed : USB Audio\n\n"
		"Playback:\n  Status: Running\n    Interface = 1\n"
		"    Momentary freq = 47999 Hz (0x5.fff8)\n"
		"  Interface 1\n    Rates: 44100, 48000, 88200, 96000\n";
	check("stream0 momentary freq snaps 47999->48000", ff802usb_proc_rate(stream0), 48000);
	const char *stream0_stop =
		"Playback:\n  Status: Stop\n  Interface 1\n    Rates: 44100, 48000\n";
	check("stopped stream0 returns 0", ff802usb_proc_rate(stream0_stop), 0);
	const char *hw_params =
		"access: MMAP_INTERLEAVED\nformat: S24_3LE\nchannels: 20\nrate: 96000 (96000/1)\n";
	check("hw_params rate parsed", ff802usb_proc_rate(hw_params), 96000);

	if (!failed)
		printf("test_fireface_usb: ok\n");
	return failed;
}
