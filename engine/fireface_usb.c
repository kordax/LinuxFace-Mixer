/*
 * Fireface USB Class Compliant backends: DSP mixer, settings and meters via SysEx.
 * See fireface_usb.h for the protocol.
 */
#include <errno.h>
#include <fcntl.h>
#include <math.h>
#include <poll.h>
#include <sched.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <time.h>
#include <unistd.h>

#include <sound/asound.h>
#include <sound/asequencer.h>

#include "backend.h"
#include "digiface_usb.h"   /* DFU_STATE_* */
#include "fireface_fw.h"
#include "fireface_usb.h"

#define SEQ_DEVICE        "/dev/snd/seq"
#define UNSENT            0xffffffffu
#define DEFAULT_BUDGET    384      /* bytes per tick when the MIDI buffer can't be read */
#define MAX_TICK_BUDGET   (2 * (long)FF802USB_BATCH_LEN(FF802USB_BATCH_MAX)) /* 174 B per 20 ms tick */
#define BUDGET_MARGIN     128      /* left free for other writers (PipeWire's MIDI bridge) */
#define LEVELS_TIMEOUT_MS 1000     /* meters count as live while level packets keep coming */
#define CLOCK_READBACK_MS 1500     /* wait before asking for the clock source after setting it */
#define WRITE_TIMEOUT_MS  10       /* short poll wait on EAGAIN to avoid stalling usb_lock */
#define ROOM_CACHE_MIN    512      /* re-read /proc midi0 once tracked room drops below this */
#define ROOM_CACHE_MAX_MS 200      /* or once the cached room is older than this */
#define CMD_MAP_BUCKETS   4096u    /* power-of-2 hash buckets for dev_cmd/sent_cmd lookup */
#define SEQLOCK_TRIES     8
#define SEQ_EXT_MASK      0xc0000000u  /* flag bits the kernel keeps in ext.len */
#ifndef SNDRV_SEQ_PORT_CAP_UMP_ENDPOINT
#define SNDRV_SEQ_PORT_CAP_UMP_ENDPOINT (1 << 9)   /* kernel headers before 6.5 */
#endif
#ifndef SNDRV_SEQ_PORT_CAP_INACTIVE
#define SNDRV_SEQ_PORT_CAP_INACTIVE (1 << 8)
#endif

static const uint8_t SYSEX_HEAD[] = { 0xf0, 0x00, 0x20, 0x0d, 0x10 };

const struct ffusb_model ff802usb_model = {
	.card = "Fireface 802 (", .n_in = FF802_N_IN, .n_out = FF802_N_OUT,
	.n_src_in = FF802_PLAY_SRC, .control_port = 1, .vol_reg = 0x1e00, .vol_step = 0x100,
	.clock_reg = 0x3d20, .rate_reg = 0x3d21, .dump = 0x3f990812,
};
const struct ffusb_model ucx2usb_model = {
	.card = "Fireface UCX II", .n_in = 20, .n_out = 20,
	.n_src_in = 20, .control_port = 1, .vol_reg = 0x0500, .vol_step = 0x40,
	.clock_reg = 0x3064, .rate_reg = 0x3065, .dump = 0x3e0467cd,
	.cc_mix_reg = 0x307b, .out_mute_reg = 0x0502,
};
const struct ffusb_model ufxusb_model = {
	.card = "Fireface UFX (", .n_in = 30, .n_out = 30,
	.n_src_in = 30, .control_port = 2, .vol_reg = 0x1e00, .vol_step = 0x100,
	.clock_reg = 0x3d20, .rate_reg = 0x3d21, .dump = 0x3f990812,
};
const struct ffusb_model ufx2usb_model = {
	.card = "Fireface UFX II", .n_in = 30, .n_out = 30,
	.n_src_in = 30, .control_port = 2, .vol_reg = 0x05a0, .vol_step = 0x30,
	.clock_reg = 0x3064, .rate_reg = 0x3065, .dump = 0x3e03234a,
	.mixer_in_base = 0x4000, .mixer_play_base = 0x4780, .mixer_stride = 0x40,
	.mixer_v2 = true,
};
const struct ffusb_model ufx3usb_model = {
	.card = "Fireface UFX III", .n_in = 94, .n_out = 94,
	.n_src_in = 94, .control_port = 3, .vol_reg = 0x11a0, .vol_step = 0x30,
	.clock_reg = 0x3064, .rate_reg = 0x3065, .dump = 0x3e0467cd,
	.mixer_in_base = 0x4000, .mixer_play_base = 0x5780, .mixer_stride = 0x40,
	.mixer_v2 = true,
};
const struct ffusb_model ufxplususb_model = {
	.card = "Fireface UFX+", .n_in = 94, .n_out = 94,
	.n_src_in = 94, .control_port = -1, .vol_reg = 0x11a0, .vol_step = 0x30,
	.clock_reg = 0x3064, .rate_reg = 0x3065, .dump = 0x3e0467cd,
	.mixer_in_base = 0x4000, .mixer_play_base = 0x5780, .mixer_stride = 0x40,
	.mixer_v2 = true, .mixer_ufxplus = true,
};

/* ---------- state ---------- */

struct ff802usb {
	const struct ffusb_model *m;
	int fd;
	struct snd_seq_addr me, dev;
	int card;
	int sub;                    /* the control port's rawmidi substream */
	char dev_name[64];

	struct ff802usb_rx rx;
	struct ff802usb_info info;
	uint8_t drain_buf[16384];
	unsigned int seen_levels;
	struct timespec last_levels;
	struct timespec last_reply;  /* the unit's last SysEx, or when the port was opened */
	struct timespec clock_written;   /* when the clock source was last set, for a fresh dump */
	bool clock_dump_due;
	unsigned int serial;

	long budget;                /* bytes this sync may still send */
	long cached_room;           /* tracked output room from last /proc midi0 read */
	struct timespec cached_room_ts;
	bool cached_room_valid;
	/* sent_* holds what the hardware has (updated on send and on idle hardware readback);
	 * shm_* holds what was last consumed from shared memory, so front-panel changes do not
	 * snap back before the GUI reads hw_events and updates shared memory. */
	uint32_t sent_gain[OFM_N_OUT][OFM_N_SRC];   /* encoded, or UNSENT */
	uint32_t shm_gain[OFM_N_OUT][OFM_N_SRC];
	uint32_t sent_vol[OFM_N_OUT];
	uint32_t shm_vol[OFM_N_OUT];
	uint32_t sent_mute[OFM_N_OUT];
	uint32_t shm_mute[OFM_N_OUT];
	uint32_t sent_cmd[OFM_N_DEV_CMD];           /* stored with parity, 0 = unsent */
	uint32_t shm_cmd[OFM_N_DEV_CMD];
	uint32_t sent_cc_mix;
	int routes;

	uint32_t last_matrix_seq;
	uint32_t last_dev_seq;
	bool pending_mix;
	bool pending_cmd;
	float snap_gain[OFM_N_OUT][OFM_N_SRC];
	float snap_out_gain[OFM_N_OUT];
	uint32_t snap_cmd[OFM_N_DEV_CMD];
	bool snap_cmd_valid;
	bool sent_map_dirty;
	uint32_t snap_map_seq;
	int16_t sent_map_head[CMD_MAP_BUCKETS];
	int16_t sent_map_next[OFM_N_DEV_CMD];
	int16_t snap_map_head[CMD_MAP_BUCKETS];
	int16_t snap_map_next[OFM_N_DEV_CMD];
};

static long ms_since(const struct timespec *t);

static inline unsigned int cmd_hash(unsigned int reg)
{
	return ((reg * 2654435761u) >> 20) & (CMD_MAP_BUCKETS - 1u);
}

static void rebuild_sent_map(struct ff802usb *f)
{
	memset(f->sent_map_head, 0xff, sizeof(f->sent_map_head));
	for (int i = 0; i < OFM_N_DEV_CMD; i++) {
		uint32_t sc = f->sent_cmd[i];
		if (sc == 0)
			continue;
		unsigned int h = cmd_hash((sc >> 16) & 0x7fff);
		f->sent_map_next[i] = f->sent_map_head[h];
		f->sent_map_head[h] = (int16_t)i;
	}
	f->sent_map_dirty = false;
}

static void rebuild_snap_map(struct ff802usb *f, uint32_t seq)
{
	memset(f->snap_map_head, 0xff, sizeof(f->snap_map_head));
	for (int i = 0; i < OFM_N_DEV_CMD; i++) {
		uint32_t dc = f->snap_cmd[i];
		if (dc == 0)
			continue;
		unsigned int h = cmd_hash((dc >> 16) & 0x7fff);
		f->snap_map_next[i] = f->snap_map_head[h];
		f->snap_map_head[h] = (int16_t)i;
	}
	f->snap_map_seq = seq;
	f->snap_cmd_valid = true;
}

static bool snapshot_cmd_tries(struct ff802usb *f, const struct ofm_shm *s,
			       uint32_t *seq_out, int max_tries)
{
	for (int tries = 0; tries < max_tries; tries++) {
		uint32_t s1 = __atomic_load_n(&s->dev_seq, __ATOMIC_ACQUIRE);
		if (s1 & 1u) {
			if (tries + 1 < max_tries)
				sched_yield();
			continue;
		}
		memcpy(f->snap_cmd, s->dev_cmd, sizeof(f->snap_cmd));
		__atomic_thread_fence(__ATOMIC_ACQUIRE);
		uint32_t s2 = __atomic_load_n(&s->dev_seq, __ATOMIC_ACQUIRE);
		if (s1 == s2) {
			*seq_out = s1;
			rebuild_snap_map(f, s1);
			return true;
		}
	}
	return false;
}

/* ---------- encoding (no I/O) ---------- */

uint16_t ff802usb_encode_gain(float lin)
{
	/* oscmix: L * 0x1000 | 0x8000 above -6 dB, L * 0x8000 below (finer steps) */
	if (!(lin > 0.0f))
		return 0;
	if (lin >= 2.0f)
		return 0xa000;
	if (lin > 0.5f) {
		long v = lround((double)lin * 4096.0);
		return (uint16_t)(0x8000 | (v > 0x2000 ? 0x2000 : v));
	}
	long v = lround((double)lin * 32768.0);
	return (uint16_t)(v < 1 ? 1 : v);
}

uint32_t ffusb_mix_cmd(const struct ffusb_model *m, int out, int source, float lin)
{
	if (!m->mixer_v2) {
		int mixer_source = source < m->n_src_in ? source :
			FF802_PLAY_SRC + source - m->n_src_in;
		return ff802_mixer_cmd(out, mixer_source, ff802usb_encode_gain(lin));
	}

	int16_t db = m->mixer_ufxplus && !(lin > 0.0f) ? -3000 : ff802_out_vol(lin);
	uint16_t value = (uint16_t)db & 0x3fff;
	value |= (m->mixer_ufxplus ? 0 : 0x4000) | ((out & 1) << 15);
	uint16_t base = source < m->n_src_in ? m->mixer_in_base : m->mixer_play_base;
	int index = source < m->n_src_in ? source : source - m->n_src_in;
	uint16_t reg = base + index * m->mixer_stride + out / 2;
	return (uint32_t)reg << 16 | value;
}

static void put_word(uint8_t *p, uint32_t w)
{
	for (int i = 0; i < 5; i++)
		p[i] = (uint8_t)((w >> (7 * i)) & 0x7f);
}

static uint32_t get_word(const uint8_t *p)
{
	uint32_t w = 0;
	for (int i = 0; i < 5; i++)
		w |= (uint32_t)(p[i] & 0x7f) << (7 * i);
	return w;
}

size_t ff802usb_reg_batch_msg(const uint32_t *words, size_t n_words, uint8_t *msg, size_t cap)
{
	if (n_words == 0 || n_words > FF802USB_BATCH_MAX)
		return 0;
	size_t need = FF802USB_BATCH_LEN(n_words);
	if (cap < need)
		return 0;
	memcpy(msg, SYSEX_HEAD, sizeof(SYSEX_HEAD));
	msg[5] = 0;
	for (size_t i = 0; i < n_words; i++)
		put_word(msg + 6 + 5 * i, ff802_parity(words[i]));
	msg[need - 1] = 0xf7;
	return need;
}

void ff802usb_reg_msg(uint32_t word, uint8_t msg[FF802USB_MSG_LEN])
{
	ff802usb_reg_batch_msg(&word, 1, msg, FF802USB_MSG_LEN);
}

uint32_t ffusb_vol_cmd(const struct ffusb_model *m, int out, int16_t vol)
{
	return (uint32_t)(m->vol_reg + m->vol_step * out) << 16 | (uint16_t)vol;
}

uint32_t ffusb_out_mute_cmd(const struct ffusb_model *m, int out, bool muted)
{
	return (uint32_t)(m->out_mute_reg + m->vol_step * out) << 16 | (muted ? 1u : 0u);
}

int ffusb_link_state(const struct ff802usb_info *info, long silent_ms)
{
	if (info->level_packets && silent_ms >= FFUSB_REPLY_TIMEOUT_MS)
		return -ENODATA;
	return info->replies ? DFU_STATE_ACTIVE : DFU_STATE_NO_REPLY;
}

uint32_t ff802usb_rate(unsigned int value)
{
	static const uint32_t rates[] = {
		32000, 44100, 48000, 64000, 88200, 96000, 128000, 176400, 192000,
	};
	return value < sizeof(rates) / sizeof(rates[0]) ? rates[value] : 0;
}

static uint32_t snap_standard_rate(unsigned long measured)
{
	static const uint32_t std[] = {
		32000, 44100, 48000, 64000, 88200, 96000, 128000, 176400, 192000,
	};
	if (measured == 0 || measured > 768000)
		return 0;
	for (size_t i = 0; i < sizeof(std) / sizeof(std[0]); i++) {
		unsigned long tol = std[i] / 50;   /* 2% tolerance for USB momentary freq jitter */
		if (measured >= std[i] - tol && measured <= std[i] + tol)
			return std[i];
	}
	return (uint32_t)measured;
}

uint32_t ff802usb_proc_rate(const char *text)
{
	if (text == NULL)
		return 0;
	const char *p = strstr(text, "Momentary freq =");
	if (p != NULL) {
		p += strlen("Momentary freq =");
		unsigned long hz = strtoul(p, NULL, 10);
		if (hz > 0)
			return snap_standard_rate(hz);
	}
	static const char *const keys[] = {
		"Sample rate =", "Sample rate:", "sample rate =", "sample rate:", "\nrate:",
	};
	for (size_t i = 0; i < sizeof(keys) / sizeof(keys[0]); i++) {
		p = strstr(text, keys[i]);
		if (p != NULL) {
			unsigned long hz = strtoul(p + strlen(keys[i]), NULL, 10);
			if (hz > 0)
				return snap_standard_rate(hz);
		}
	}
	if (strncmp(text, "rate:", 5) == 0) {
		unsigned long hz = strtoul(text + 5, NULL, 10);
		if (hz > 0)
			return snap_standard_rate(hz);
	}
	return 0;
}

static void push_hw_event(struct ofm_shm *s, uint32_t reg, uint16_t val, uint16_t flags)
{
	uint32_t head = __atomic_load_n(&s->hw_ev_head, __ATOMIC_RELAXED);
	uint32_t tail = __atomic_load_n(&s->hw_ev_tail, __ATOMIC_ACQUIRE);
	if ((uint32_t)(head - tail) >= OFM_HW_EVENTS_CAP) {
		__atomic_fetch_add(&s->hw_ev_overflow, 1, __ATOMIC_RELAXED);
		return;
	}
	s->hw_events[head & (OFM_HW_EVENTS_CAP - 1)] = (struct ofm_hw_event){
		.reg = reg,
		.val = val,
		.flags = flags,
	};
	__atomic_store_n(&s->hw_ev_head, head + 1, __ATOMIC_RELEASE);
}

static void handle_hw_reg_report(struct ff802usb *f, const struct ofm_shm *s,
				 unsigned int reg, uint16_t val)
{
	const struct ffusb_model *m = f->m;
	if (!m->out_mute_reg)
		return;   /* UCX II bidirectional readback tracking */

	bool mix_idle = !f->pending_mix &&
		(s == NULL || __atomic_load_n(&s->matrix_seq, __ATOMIC_ACQUIRE) == f->last_matrix_seq);
	bool cmd_idle = !f->pending_cmd &&
		(s == NULL || __atomic_load_n(&s->dev_seq, __ATOMIC_ACQUIRE) == f->last_dev_seq);

	/* Output volume: vol_reg + vol_step * o */
	if (reg >= m->vol_reg && (reg - m->vol_reg) % m->vol_step == 0) {
		int o = (int)((reg - m->vol_reg) / m->vol_step);
		if (o >= 0 && o < m->n_out) {
			if (f->sent_vol[o] == UNSENT || mix_idle)
				f->sent_vol[o] = (uint32_t)val;
			return;
		}
	}

	/* Output mute: out_mute_reg + vol_step * o */
	if (reg >= m->out_mute_reg && (reg - m->out_mute_reg) % m->vol_step == 0) {
		int o = (int)((reg - m->out_mute_reg) / m->vol_step);
		if (o >= 0 && o < m->n_out) {
			if (f->sent_mute[o] == UNSENT || mix_idle)
				f->sent_mute[o] = val ? 1u : 0u;
			return;
		}
	}

	/* Mixer crosspoint: 0x4000 + 0x40 * o + msrc */
	if (!m->mixer_v2 && reg >= 0x4000u && reg < 0x4000u + 0x40u * (unsigned int)m->n_out) {
		int o = (int)((reg - 0x4000u) / 0x40u);
		int msrc = (int)((reg - 0x4000u) % 0x40u);
		int k = -1;
		if (msrc < m->n_src_in)
			k = msrc;
		else if (msrc >= FF802_PLAY_SRC && msrc - FF802_PLAY_SRC < m->n_out)
			k = m->n_src_in + (msrc - FF802_PLAY_SRC);
		if (k >= 0 && (f->sent_gain[o][k] == UNSENT || mix_idle))
			f->sent_gain[o][k] = ((uint32_t)reg << 16) | val;
		return;
	}

	/* Channel, FX and option settings in cached snap_cmd[] / sent_cmd[] via O(1) hash map */
	uint32_t dseq = s ? __atomic_load_n(&s->dev_seq, __ATOMIC_ACQUIRE) : 0;
	if (s != NULL && (!f->snap_cmd_valid || dseq != f->snap_map_seq) && !(dseq & 1u)) {
		uint32_t snap_dseq = 0;
		snapshot_cmd_tries(f, s, &snap_dseq, 1);
	}
	if (f->sent_map_dirty)
		rebuild_sent_map(f);

	uint32_t pw = ff802_parity(((uint32_t)reg << 16) | val);
	unsigned int h = cmd_hash(reg);
	for (int16_t i = f->sent_map_head[h]; i >= 0; i = f->sent_map_next[i]) {
		uint32_t sc = f->sent_cmd[i];
		if (sc != 0 && ((sc >> 16) & 0x7fff) == reg && cmd_idle)
			f->sent_cmd[i] = pw;
	}
	if (f->snap_cmd_valid) {
		for (int16_t i = f->snap_map_head[h]; i >= 0; i = f->snap_map_next[i]) {
			uint32_t sc = f->sent_cmd[i];
			uint32_t dc = f->snap_cmd[i];
			if (sc == 0 && dc != 0 && ((dc >> 16) & 0x7fff) == reg) {
				f->sent_cmd[i] = pw;
				f->sent_map_next[i] = f->sent_map_head[h];
				f->sent_map_head[h] = i;
			}
		}
	}
}

static void levels(const struct ffusb_model *m, int subid, const uint8_t *p, size_t n_words,
		   struct ofm_shm *s)
{
	uint32_t mode = __atomic_load_n(&s->meter_mode, __ATOMIC_RELAXED);
	int in_subid = (mode & OFM_METER_IN_POST_FX) ? 1 : 4;
	int out_subid = (mode & OFM_METER_OUT_PRE_FADER) ? 3 : 5;
	float *dst, *rms, *over;
	int n;

	if (subid == in_subid) {
		dst = s->peak_src;
		rms = s->rms_src;
		over = s->over_src;
		n = m->n_in;
	} else if (subid == 2) {
		dst = s->peak_src + OFM_N_IN;
		rms = s->rms_src + OFM_N_IN;
		over = s->over_src + OFM_N_IN;
		n = m->n_out;
	} else if (subid == out_subid) {
		dst = s->peak_out;
		rms = s->rms_out;
		over = s->over_out;
		n = m->n_out;
	} else {
		return;
	}

	for (int i = 0; i < n && 3 * (size_t)i + 2 < n_words; i++) {
		uint32_t peak = get_word(p + 5 * (3 * i + 2));
		float v = (float)((peak >> 4) & 0xffffff) / 8388608.0f;
		raise_peak(&dst[i], v > 1.0f ? 1.0f : v);
		unsigned int ov = peak & 0xfu;
		if (ov > 0)
			raise_over(&over[i], (float)ov);
		/* twice the mean square of the peak words, as the Digiface's (oscmix, "Protocol") */
		uint64_t ms = get_word(p + 5 * (3 * i)) | (uint64_t)get_word(p + 5 * (3 * i + 1)) << 32;
		float r = (float)sqrt((double)ms / 0x1p55);
		raise_peak(&rms[i], r > 1.0f ? 1.0f : r);
	}
}

int ff802usb_handle_sysex(const uint8_t *msg, size_t len, struct ff802usb_info *info,
			  struct ofm_shm *s)
{
	if (len < sizeof(SYSEX_HEAD) + 2 || memcmp(msg, SYSEX_HEAD, sizeof(SYSEX_HEAD)) != 0 ||
	    msg[len - 1] != 0xf7)
		return -1;
	int subid = msg[5];
	const uint8_t *p = msg + 6;
	size_t n_words = (len - 7) / 5;
	info->replies++;

	if (subid == 0) {
		for (size_t i = 0; i < n_words; i++) {
			uint32_t w = get_word(p + 5 * i);
			unsigned int reg = (w >> 16) & 0x7fff;
			uint16_t val = (uint16_t)(w & 0xffff);
			if (reg == info->m->clock_reg)
				info->clock = (int)val;
			else if (reg == info->m->rate_reg)
				info->rate = (int)val;
			if (s != NULL) {
				if (reg == FF802USB_REG_DSP_LOAD)
					__atomic_store_n(&s->hw_dsp_load, (uint32_t)val,
							 __ATOMIC_RELAXED);
				else if (reg == FF802USB_REG_SYNC_STATUS)
					__atomic_store_n(&s->hw_sync_status, (uint32_t)val,
							 __ATOMIC_RELAXED);
				push_hw_event(s, (uint32_t)reg, val, OFM_HW_EV_REG);
			}
			if (info->dev != NULL)
				handle_hw_reg_report(info->dev, s, reg, val);
		}
	} else if (subid >= 1 && subid <= 5) {
		info->level_packets++;
		if (s != NULL)
			levels(info->m, subid, p, n_words, s);
	}
	return subid;
}

int ffusb_feed_sysex(void *h, const uint8_t *msg, size_t len, struct ofm_shm *s)
{
	struct ff802usb *f = h;
	return ff802usb_handle_sysex(msg, len, &f->info, s);
}

void ff802usb_rx_feed(struct ff802usb_rx *rx, const uint8_t *data, size_t len,
		      struct ff802usb_info *info, struct ofm_shm *s)
{
	for (size_t i = 0; i < len; i++) {
		uint8_t b = data[i];
		if (b == 0xf0) {
			rx->in_sysex = 1;
			rx->len = 0;
		} else if (!rx->in_sysex || (b & 0x80 && b != 0xf7 && b < 0xf8)) {
			rx->in_sysex = 0;    /* not ours, or another message cut it short */
			continue;
		} else if (b >= 0xf8) {
			continue;            /* real-time bytes may sit inside SysEx */
		}
		if (rx->len < sizeof(rx->buf))
			rx->buf[rx->len++] = b;
		else
			rx->in_sysex = 0;
		if (b == 0xf7 && rx->in_sysex) {
			ff802usb_handle_sysex(rx->buf, rx->len, info, s);
			rx->in_sysex = 0;
		}
	}
}

long ff802usb_proc_avail(const char *text, int sub)
{
	char head[32];
	snprintf(head, sizeof(head), "\nOutput %d\n", sub);
	const char *p = strstr(text, head);
	if (p == NULL)
		return -1;
	p += strlen(head);
	const char *end = strstr(p, "\nInput ");
	const char *next = strstr(p, "\nOutput ");
	if (next && (!end || next < end))
		end = next;
	const char *a = strstr(p, "Avail");
	if (a == NULL || (end && a > end))
		return -1;     /* the substream isn't open */
	a = strchr(a, ':');
	return a ? strtol(a + 1, NULL, 10) : -1;
}

/* ---------- ALSA sequencer ---------- */

static int seq_write_sysex(struct ff802usb *f, const uint8_t *msg, size_t len)
{
	uint8_t buf[sizeof(struct snd_seq_event) + 256];
	struct snd_seq_event ev = {
		.type = SNDRV_SEQ_EVENT_SYSEX,
		.flags = SNDRV_SEQ_EVENT_LENGTH_VARIABLE,
		.queue = SNDRV_SEQ_QUEUE_DIRECT,
		.source = f->me,
		.dest = { .client = SNDRV_SEQ_ADDRESS_SUBSCRIBERS, .port = 0 },
	};
	if (len > sizeof(buf) - sizeof(ev))
		return -EINVAL;
	ev.data.ext.len = (unsigned int)len;
	memcpy(buf, &ev, sizeof(ev));
	memcpy(buf + sizeof(ev), msg, len);
	for (int tries = 0; ; tries++) {
		ssize_t n = write(f->fd, buf, sizeof(ev) + len);
		if (n >= 0) {
			if (f->cached_room_valid)
				f->cached_room -= (long)len;
			return 0;
		}
		if (errno == EINTR)
			continue;
		f->cached_room_valid = false;
		if (errno != EAGAIN)
			return -errno;
		if (tries >= 1)
			return -EAGAIN;
		struct pollfd p = { .fd = f->fd, .events = POLLOUT };
		int pr = poll(&p, 1, WRITE_TIMEOUT_MS);
		if (pr < 0 && errno != EINTR)
			return -errno;
		if (pr == 0)
			return -EAGAIN;
	}
}

static int write_reg(struct ff802usb *f, uint32_t word)
{
	uint8_t msg[FF802USB_MSG_LEN];
	ff802usb_reg_msg(word, msg);
	int r = ffusb_port.write(f, msg, sizeof(msg));
	if (r == 0)
		f->budget -= FF802USB_MSG_LEN;
	return r;
}

int ffusb_request_dump(struct ff802usb *f)
{
	/* UCX II ignores 0x3e04=0x67cd unless host keep-alive 0x3f00 with odd parity is sent first. */
	int r = write_reg(f, (uint32_t)FF802USB_REG_SERIAL << 16 | (f->serial++ & 0xf));
	if (r == 0)
		r = write_reg(f, f->m->dump);
	return r;
}

/* Reads every event waiting on the sequencer and handles the SysEx in it. */
static void seq_drain(struct ff802usb *f, struct ofm_shm *s)
{
	if (f->fd < 0)
		return;
	for (;;) {
		ssize_t n = read(f->fd, f->drain_buf, sizeof(f->drain_buf));
		if (n <= 0)
			return;
		size_t off = 0;
		while (off + sizeof(struct snd_seq_event) <= (size_t)n) {
			struct snd_seq_event ev;
			memcpy(&ev, f->drain_buf + off, sizeof(ev));
			off += sizeof(ev);
			if ((ev.flags & SNDRV_SEQ_EVENT_LENGTH_MASK) != SNDRV_SEQ_EVENT_LENGTH_VARIABLE)
				continue;
			size_t len = ev.data.ext.len & ~SEQ_EXT_MASK;
			if (off + len > (size_t)n)
				return;
			if (ev.type == SNDRV_SEQ_EVENT_SYSEX &&
			    ev.source.client == f->dev.client &&
			    ev.source.port == f->dev.port)
				ff802usb_rx_feed(&f->rx, f->drain_buf + off, len, &f->info, s);
			/* variable data is padded to whole event cells */
			off += (len + sizeof(ev) - 1) / sizeof(ev) * sizeof(ev);
		}
	}
}

int ffusb_select_control_port(int control_port, const unsigned int *caps, int n)
{
	unsigned int need = SNDRV_SEQ_PORT_CAP_READ | SNDRV_SEQ_PORT_CAP_WRITE |
			    SNDRV_SEQ_PORT_CAP_SUBS_READ | SNDRV_SEQ_PORT_CAP_SUBS_WRITE;
	int eligible = 0, last = -1, active = 0;
	for (int i = 0; i < n; i++) {
		if (caps[i] & (SNDRV_SEQ_PORT_CAP_UMP_ENDPOINT | SNDRV_SEQ_PORT_CAP_INACTIVE))
			continue;
		active++;
		last = i;
		if ((caps[i] & need) == need && control_port == eligible++)
			return i;
	}
	if (control_port < 0 && active >= 3 && last >= 0 && (caps[last] & need) == need)
		return last;
	return -1;
}

/* Finds the interface's sequencer client and the address of its control port. */
static int find_device(struct ff802usb *f)
{
	struct snd_seq_client_info ci;
	memset(&ci, 0, sizeof(ci));
	ci.client = -1;
	while (ioctl(f->fd, SNDRV_SEQ_IOCTL_QUERY_NEXT_CLIENT, &ci) == 0) {
		if (!ofm_card_match(ci.name, f->m->card))
			continue;
		/* its MIDI ports in order; a MIDI 2.0 (UMP) client adds an endpoint port first */
		struct snd_seq_port_info pi;
		memset(&pi, 0, sizeof(pi));
		pi.addr.client = (unsigned char)ci.client;
		pi.addr.port = 255;    /* QUERY_NEXT_PORT starts after this */
		struct snd_seq_addr addresses[256];
		unsigned int caps[256];
		int n = 0;
		while (n < 256 && ioctl(f->fd, SNDRV_SEQ_IOCTL_QUERY_NEXT_PORT, &pi) == 0) {
			addresses[n] = pi.addr;
			caps[n++] = pi.capability;
		}
		int selected = ffusb_select_control_port(f->m->control_port, caps, n);
		if (selected < 0)
			continue;
		f->dev = addresses[selected];
		f->card = ci.card;
		f->sub = f->m->control_port >= 0 ? f->m->control_port : 0;
		if (f->m->control_port < 0) {
			unsigned int need = SNDRV_SEQ_PORT_CAP_READ | SNDRV_SEQ_PORT_CAP_WRITE |
					    SNDRV_SEQ_PORT_CAP_SUBS_READ | SNDRV_SEQ_PORT_CAP_SUBS_WRITE;
			for (int i = 0; i < selected; i++) {
				if (caps[i] & (SNDRV_SEQ_PORT_CAP_UMP_ENDPOINT | SNDRV_SEQ_PORT_CAP_INACTIVE))
					continue;
				if ((caps[i] & need) != need) {
					f->sub = -1; /* the rawmidi substream number is ambiguous */
					break;
				}
				f->sub++;
			}
		}
		snprintf(f->dev_name, sizeof(f->dev_name), "%s", ci.name);
		return 0;
	}
	return -ENODEV;
}

static int subscribe(struct ff802usb *f, struct snd_seq_addr from, struct snd_seq_addr to)
{
	struct snd_seq_port_subscribe sub;
	memset(&sub, 0, sizeof(sub));
	sub.sender = from;
	sub.dest = to;
	return ioctl(f->fd, SNDRV_SEQ_IOCTL_SUBSCRIBE_PORT, &sub) == 0 ? 0 : -errno;
}

/* How many bytes the control port's MIDI output buffer can take now. */
static long output_room(struct ff802usb *f)
{
	char path[64], text[4096];
	if (f->card < 0)
		return DEFAULT_BUDGET;
	if (f->cached_room_valid && f->cached_room >= ROOM_CACHE_MIN &&
	    ms_since(&f->cached_room_ts) < ROOM_CACHE_MAX_MS)
		return f->cached_room;
	snprintf(path, sizeof(path), "/proc/asound/card%d/midi0", f->card);
	int fd = open(path, O_RDONLY | O_CLOEXEC);
	if (fd < 0) {
		f->cached_room_valid = false;
		return DEFAULT_BUDGET;
	}
	ssize_t n = read(fd, text, sizeof(text) - 1);
	close(fd);
	if (n <= 0) {
		f->cached_room_valid = false;
		return DEFAULT_BUDGET;
	}
	text[n] = '\0';
	long avail = ff802usb_proc_avail(text, f->sub);
	if (avail < 0) {
		f->cached_room_valid = false;
		return DEFAULT_BUDGET;
	}
	long room = avail - BUDGET_MARGIN;
	f->cached_room = room;
	clock_gettime(CLOCK_MONOTONIC, &f->cached_room_ts);
	f->cached_room_valid = true;
	return room;
}

static uint32_t read_proc_rate_file(const char *path)
{
	char text[4096];
	int fd = open(path, O_RDONLY | O_CLOEXEC);
	if (fd < 0)
		return 0;
	ssize_t n = read(fd, text, sizeof(text) - 1);
	close(fd);
	if (n <= 0)
		return 0;
	text[n] = '\0';
	return ff802usb_proc_rate(text);
}

static uint32_t proc_card_rate(int card)
{
	char path[64];
	if (card < 0)
		return 0;
	snprintf(path, sizeof(path), "/proc/asound/card%d/stream0", card);
	uint32_t rate = read_proc_rate_file(path);
	if (rate)
		return rate;
	snprintf(path, sizeof(path), "/proc/asound/card%d/pcm0p/sub0/hw_params", card);
	rate = read_proc_rate_file(path);
	if (rate)
		return rate;
	snprintf(path, sizeof(path), "/proc/asound/card%d/pcm0c/sub0/hw_params", card);
	return read_proc_rate_file(path);
}

struct ffusb_port ffusb_port = { seq_write_sysex, output_room };

/* ---------- backend ---------- */

static void forget_sent(struct ff802usb *f)
{
	memset(f->sent_gain, 0xff, sizeof(f->sent_gain));
	memset(f->shm_gain, 0xff, sizeof(f->shm_gain));
	memset(f->sent_vol, 0xff, sizeof(f->sent_vol));
	memset(f->shm_vol, 0xff, sizeof(f->shm_vol));
	memset(f->sent_mute, 0xff, sizeof(f->sent_mute));
	memset(f->shm_mute, 0xff, sizeof(f->shm_mute));
	memset(f->sent_cmd, 0, sizeof(f->sent_cmd));
	memset(f->shm_cmd, 0, sizeof(f->shm_cmd));
	memset(f->sent_map_head, 0xff, sizeof(f->sent_map_head));
	f->sent_map_dirty = false;
	f->sent_cc_mix = UNSENT;
	f->routes = 0;
}

static void *create_model(const struct ffusb_model *m)
{
	struct ff802usb *f = calloc(1, sizeof(*f));
	if (f == NULL)
		return NULL;
	f->m = m;
	f->fd = -1;
	f->card = -1;
	f->info = (struct ff802usb_info){ .m = m, .clock = -1, .rate = -1, .dev = f };
	memset(f->snap_map_head, 0xff, sizeof(f->snap_map_head));
	forget_sent(f);
	return f;
}

static void *create(void)
{
	return create_model(&ff802usb_model);
}

static void *create_ucx2(void)
{
	return create_model(&ucx2usb_model);
}

static void *create_ufx3(void)
{
	return create_model(&ufx3usb_model);
}

static void *create_ufxplus(void)
{
	return create_model(&ufxplususb_model);
}

static void *create_ufx(void)
{
	return create_model(&ufxusb_model);
}

static void *create_ufx2(void)
{
	return create_model(&ufx2usb_model);
}

static void close_dev(void *h)
{
	struct ff802usb *f = h;
	if (f->fd >= 0)
		close(f->fd);   /* closing the client drops its port and subscriptions */
	f->fd = -1;
	f->card = -1;
	f->clock_dump_due = false;
	f->pending_mix = false;
	f->pending_cmd = false;
	f->snap_cmd_valid = false;
	f->cached_room_valid = false;
	forget_sent(f);
}

static void destroy(void *h)
{
	close_dev(h);
	free(h);
}

static bool is_open(void *h)
{
	return ((struct ff802usb *)h)->fd >= 0;
}

static int open_dev(void *h)
{
	struct ff802usb *f = h;
	if (f->fd >= 0)
		return DFU_STATE_ACTIVE;

	f->fd = open(SEQ_DEVICE, O_RDWR | O_NONBLOCK | O_CLOEXEC);
	if (f->fd < 0)
		return errno == EACCES || errno == EPERM ? DFU_STATE_NO_ACCESS :
		       errno == ENOENT ? DFU_STATE_NO_DEVICE : DFU_STATE_ERROR;

	int state = DFU_STATE_ERROR, me = -1, r;
	if (find_device(f) < 0) {
		state = DFU_STATE_NO_DEVICE;
		goto fail;
	}
	if (ioctl(f->fd, SNDRV_SEQ_IOCTL_CLIENT_ID, &me) < 0)
		goto fail;

	struct snd_seq_client_info ci;
	memset(&ci, 0, sizeof(ci));
	ci.client = me;
	if (ioctl(f->fd, SNDRV_SEQ_IOCTL_GET_CLIENT_INFO, &ci) == 0) {
		snprintf(ci.name, sizeof(ci.name), "Openface Mixer");
		ioctl(f->fd, SNDRV_SEQ_IOCTL_SET_CLIENT_INFO, &ci);
	}

	/* room for a full register dump between two meter reads */
	struct snd_seq_client_pool pool;
	memset(&pool, 0, sizeof(pool));
	pool.client = me;
	if (ioctl(f->fd, SNDRV_SEQ_IOCTL_GET_CLIENT_POOL, &pool) == 0 && pool.input_pool < 2000) {
		pool.input_pool = 2000;
		ioctl(f->fd, SNDRV_SEQ_IOCTL_SET_CLIENT_POOL, &pool);
	}

	struct snd_seq_port_info pi;
	memset(&pi, 0, sizeof(pi));
	pi.addr.client = (unsigned char)me;
	snprintf(pi.name, sizeof(pi.name), "Openface control");
	pi.capability = SNDRV_SEQ_PORT_CAP_READ | SNDRV_SEQ_PORT_CAP_WRITE |
			SNDRV_SEQ_PORT_CAP_NO_EXPORT;
	pi.type = SNDRV_SEQ_PORT_TYPE_MIDI_GENERIC | SNDRV_SEQ_PORT_TYPE_APPLICATION;
	if (ioctl(f->fd, SNDRV_SEQ_IOCTL_CREATE_PORT, &pi) < 0)
		goto fail;
	f->me = pi.addr;

	/* the device's replies to us, and our commands to the device */
	if ((r = subscribe(f, f->dev, f->me)) < 0 || (r = subscribe(f, f->me, f->dev)) < 0) {
		state = r == -EBUSY ? DFU_STATE_BUSY : r == -EPERM ? DFU_STATE_NO_ACCESS
								  : DFU_STATE_ERROR;
		goto fail;
	}

	memset(&f->rx, 0, sizeof(f->rx));
	f->info = (struct ff802usb_info){ .m = f->m, .clock = -1, .rate = -1, .dev = f };
	f->seen_levels = 0;
	f->clock_dump_due = false;
	f->pending_mix = false;
	f->pending_cmd = false;
	f->snap_cmd_valid = false;
	f->cached_room_valid = false;
	f->serial = 0;
	clock_gettime(CLOCK_MONOTONIC, &f->last_levels);
	f->last_reply = f->last_levels;
	forget_sent(f);
	/* wake the control port with keep-alive 0x3f00 before requesting the register dump */
	f->budget = 2 * FF802USB_MSG_LEN;
	ffusb_request_dump(f);
	return DFU_STATE_NO_REPLY;   /* open; ACTIVE once the unit has answered (link_state) */

fail:
	close(f->fd);
	f->fd = -1;
	f->card = -1;
	return state;
}

/* Is the interface's sequencer client still there (it goes away when unplugged), and our
 * subscription to its control port with it? A port that was removed and came back between two
 * polls has the old address but no subscribers, so nothing we send would arrive. */
static bool device_present(struct ff802usb *f)
{
	struct snd_seq_client_info ci;
	struct snd_seq_port_subscribe sub;
	memset(&ci, 0, sizeof(ci));
	ci.client = f->dev.client;
	memset(&sub, 0, sizeof(sub));
	sub.sender = f->me;
	sub.dest = f->dev;
	return ioctl(f->fd, SNDRV_SEQ_IOCTL_GET_CLIENT_INFO, &ci) == 0 &&
	       strcmp(ci.name, f->dev_name) == 0 &&
	       ioctl(f->fd, SNDRV_SEQ_IOCTL_GET_SUBSCRIPTION, &sub) == 0;
}

static long ms_since(const struct timespec *t)
{
	struct timespec now;
	clock_gettime(CLOCK_MONOTONIC, &now);
	return (now.tv_sec - t->tv_sec) * 1000 + (now.tv_nsec - t->tv_nsec) / 1000000;
}

static int link_state(struct ff802usb *f)
{
	return ffusb_link_state(&f->info, ms_since(&f->last_reply));
}

static bool answered(void *h)
{
	return link_state(h) == DFU_STATE_ACTIVE;
}

static int status(void *h, struct ofm_shm *s, bool *reset)
{
	struct ff802usb *f = h;
	if (!device_present(f))
		return -ENODEV;
	if (link_state(f) < 0)
		return -ENODATA;
	s->rate = f->info.rate >= 0 ? ff802usb_rate((unsigned int)f->info.rate)
				    : proc_card_rate(f->card);
	s->dev_status = f->info.rate >= 0 && f->info.clock >= 0
		? FF802USB_STATUS_VALID | (uint32_t)(f->info.rate & 0xff) << 8 |
		  (uint32_t)(f->info.clock & 0xff)
		: 0;
	*reset = false;
	return 0;
}

/* ---------- batched sync ---------- */

struct ffusb_batch {
	uint32_t words[FF802USB_BATCH_MAX];
	uint32_t *sent_dst[FF802USB_BATCH_MAX];
	uint32_t *shm_dst[FF802USB_BATCH_MAX];
	uint32_t val[FF802USB_BATCH_MAX];
	bool is_clock[FF802USB_BATCH_MAX];
	size_t n;
};

static int batch_flush(struct ff802usb *f, struct ffusb_batch *b)
{
	if (b->n == 0)
		return 0;
	uint8_t msg[FF802USB_BATCH_LEN(FF802USB_BATCH_MAX)];
	size_t len = ff802usb_reg_batch_msg(b->words, b->n, msg, sizeof(msg));
	int r = ffusb_port.write(f, msg, len);
	if (r < 0) {
		if (r == -EAGAIN)
			b->n = 0;
		return r;
	}
	f->budget -= (long)len;
	for (size_t i = 0; i < b->n; i++) {
		if (b->sent_dst[i]) {
			*b->sent_dst[i] = b->val[i];
			if (b->sent_dst[i] >= f->sent_cmd &&
			    b->sent_dst[i] < f->sent_cmd + OFM_N_DEV_CMD)
				f->sent_map_dirty = true;
		}
		if (b->shm_dst[i])
			*b->shm_dst[i] = b->val[i];
		if (b->is_clock[i]) {
			clock_gettime(CLOCK_MONOTONIC, &f->clock_written);
			f->clock_dump_due = true;
		}
	}
	b->n = 0;
	return 0;
}

static int batch_push(struct ff802usb *f, struct ffusb_batch *b, uint32_t word,
		      uint32_t *sent_dst, uint32_t *shm_dst, uint32_t val,
		      bool is_clock, bool *room)
{
	if (!*room)
		return 0;
	if (b->n == FF802USB_BATCH_MAX) {
		int r = batch_flush(f, b);
		if (r == -EAGAIN) {
			*room = false;
			return 0;
		}
		if (r < 0)
			return r;
	}
	if (f->budget < (long)FF802USB_BATCH_LEN(b->n + 1)) {
		*room = false;
		return 0;
	}
	b->words[b->n] = word;
	b->sent_dst[b->n] = sent_dst;
	b->shm_dst[b->n] = shm_dst;
	b->val[b->n] = val;
	b->is_clock[b->n] = is_clock;
	b->n++;
	return 0;
}

static bool is_out_mute_reg(const struct ffusb_model *m, unsigned int reg)
{
	if (!m->out_mute_reg || reg < m->out_mute_reg)
		return false;
	unsigned int diff = reg - m->out_mute_reg;
	return diff % m->vol_step == 0 && (int)(diff / m->vol_step) < m->n_out;
}

static bool snapshot_mix(struct ff802usb *f, const struct ofm_shm *s, uint32_t *seq_out)
{
	const struct ffusb_model *m = f->m;
	int n_src = m->n_src_in + m->n_out;
	for (int tries = 0; tries < SEQLOCK_TRIES; tries++) {
		uint32_t s1 = __atomic_load_n(&s->matrix_seq, __ATOMIC_ACQUIRE);
		if (s1 & 1u) {
			sched_yield();
			continue;
		}
		for (int o = 0; o < m->n_out; o++) {
			f->snap_out_gain[o] = s->out_gain[o];
			for (int k = 0; k < n_src; k++) {
				int shm_source = k < m->n_src_in ? k : OFM_N_IN + k - m->n_src_in;
				f->snap_gain[o][k] = s->gain[o][shm_source];
			}
		}
		__atomic_thread_fence(__ATOMIC_ACQUIRE);
		uint32_t s2 = __atomic_load_n(&s->matrix_seq, __ATOMIC_ACQUIRE);
		if (s1 == s2) {
			*seq_out = s1;
			return true;
		}
	}
	return false;
}

static bool snapshot_cmd(struct ff802usb *f, const struct ofm_shm *s, uint32_t *seq_out)
{
	return snapshot_cmd_tries(f, s, seq_out, SEQLOCK_TRIES);
}

static int sync_mix(void *h, struct ofm_shm *s, bool full)
{
	struct ff802usb *f = h;
	const struct ffusb_model *m = f->m;
	int r, routes = 0;

	uint32_t mseq = __atomic_load_n(&s->matrix_seq, __ATOMIC_ACQUIRE);
	uint32_t dseq = __atomic_load_n(&s->dev_seq, __ATOMIC_ACQUIRE);

	if (full) {
		forget_sent(f);
		f->pending_mix = !m->cc_mix_reg || mseq != 0;
		f->pending_cmd = !m->cc_mix_reg || dseq != 0;
	}

	/* On UCX II (cc_mix_reg != 0), matrix_seq == 0 && dev_seq == 0 means no saved matrix.bin
	 * was loaded and the GUI has not written any mix or settings yet. Switch the unit into
	 * TotalMix mode (REG_CC_MIX = 0) without overwriting its existing hardware mix or
	 * channel settings. */
	if (m->cc_mix_reg && mseq == 0 && dseq == 0) {
		f->pending_mix = false;
		f->pending_cmd = false;
		if (f->sent_cc_mix == 0)
			return 0;
		long budget = ffusb_port.room(f);
		if (budget > MAX_TICK_BUDGET)
			budget = MAX_TICK_BUDGET;
		f->budget = budget;
		bool room = true;
		struct ffusb_batch b = { 0 };
		if ((r = batch_push(f, &b, (uint32_t)m->cc_mix_reg << 16,
				    &f->sent_cc_mix, NULL, 0, false, &room)) < 0)
			return r;
		if ((r = batch_flush(f, &b)) < 0)
			return r == -EAGAIN ? 0 : r;
		if (!room && f->budget < budget)
			clock_gettime(CLOCK_MONOTONIC, &f->last_reply);
		return 0;
	}

	bool need_mix = f->pending_mix || mseq != f->last_matrix_seq;
	bool need_cmd = f->pending_cmd || dseq != f->last_dev_seq;
	if (!need_mix && !need_cmd)
		return 0;

	if (need_mix)
		f->pending_mix = true;
	if (need_cmd)
		f->pending_cmd = true;

	uint32_t snap_mseq = f->last_matrix_seq;
	uint32_t snap_dseq = f->last_dev_seq;
	bool mix_ok = need_mix && snapshot_mix(f, s, &snap_mseq);
	bool cmd_ok = need_cmd && snapshot_cmd(f, s, &snap_dseq);
	if (!mix_ok && !cmd_ok)
		return 0;

	long budget = ffusb_port.room(f);
	if (budget > MAX_TICK_BUDGET)
		budget = MAX_TICK_BUDGET;
	f->budget = budget;
	bool room = true;
	struct ffusb_batch b = { 0 };

	if (m->cc_mix_reg && f->sent_cc_mix != 0) {
		if ((r = batch_push(f, &b, (uint32_t)m->cc_mix_reg << 16,
				    &f->sent_cc_mix, NULL, 0, false, &room)) < 0)
			return r;
	}

	/* the mix first, it's what is heard; then the channel settings */
	if (mix_ok) {
		int n_src = m->n_src_in + m->n_out;
		for (int o = 0; o < m->n_out; o++) {
			bool muted = !(f->snap_out_gain[o] > 0.0f);
			if (m->out_mute_reg) {
				uint32_t mv = muted ? 1u : 0u;
				if (muted && mv != f->shm_mute[o]) {
					if (mv == f->sent_mute[o]) {
						f->shm_mute[o] = mv;
					} else if ((r = batch_push(f, &b,
								   ffusb_out_mute_cmd(m, o, true),
								   &f->sent_mute[o], &f->shm_mute[o],
								   mv, false, &room)) < 0) {
						return r;
					}
				}
				for (int k = 0; k < n_src; k++) {
					float lin = f->snap_gain[o][k];
					if (!muted && lin > 0.0f)
						routes++;
					uint32_t g = ffusb_mix_cmd(m, o, k, lin);
					if (g == f->shm_gain[o][k])
						continue;
					if (g == f->sent_gain[o][k]) {
						f->shm_gain[o][k] = g;
						continue;
					}
					if ((r = batch_push(f, &b, g, &f->sent_gain[o][k],
							    &f->shm_gain[o][k], g, false, &room)) < 0)
						return r;
				}
				if (!muted) {
					uint32_t v = (uint16_t)ff802_out_vol(f->snap_out_gain[o]);
					bool unmuting = mv != f->shm_mute[o] && mv != f->sent_mute[o];
					if (v != f->shm_vol[o] || (unmuting && v != f->sent_vol[o])) {
						if (v == f->sent_vol[o]) {
							f->shm_vol[o] = v;
						} else if ((r = batch_push(f, &b,
									   ffusb_vol_cmd(m, o, (int16_t)v),
									   &f->sent_vol[o], &f->shm_vol[o],
									   v, false, &room)) < 0) {
							return r;
						}
					}
					if (mv != f->shm_mute[o]) {
						if (mv == f->sent_mute[o]) {
							f->shm_mute[o] = mv;
						} else if ((r = batch_push(f, &b,
									   ffusb_out_mute_cmd(m, o, false),
									   &f->sent_mute[o], &f->shm_mute[o],
									   mv, false, &room)) < 0) {
							return r;
						}
					}
				}
			} else {
				for (int k = 0; k < n_src; k++) {
					float lin = muted ? 0.0f : f->snap_gain[o][k];
					if (lin > 0.0f)
						routes++;
					uint32_t g = ffusb_mix_cmd(m, o, k, lin);
					if (g == f->shm_gain[o][k])
						continue;
					if (g == f->sent_gain[o][k]) {
						f->shm_gain[o][k] = g;
						continue;
					}
					if ((r = batch_push(f, &b, g, &f->sent_gain[o][k],
							    &f->shm_gain[o][k], g, false, &room)) < 0)
						return r;
				}
				uint32_t v = (uint16_t)ff802_out_vol(f->snap_out_gain[o]);
				if (v != f->shm_vol[o]) {
					if (v == f->sent_vol[o]) {
						f->shm_vol[o] = v;
					} else if ((r = batch_push(f, &b,
								   ffusb_vol_cmd(m, o, (int16_t)v),
								   &f->sent_vol[o], &f->shm_vol[o],
								   v, false, &room)) < 0) {
						return r;
					}
				}
			}
		}
		f->routes = routes;
	}
	bool mix_done = mix_ok && room;

	if (cmd_ok && room) {
		for (int i = 0; i < OFM_N_DEV_CMD && room; i++) {
			uint32_t c = f->snap_cmd[i];
			if (c == 0) {
				f->shm_cmd[i] = 0;
				continue;
			}
			unsigned int reg = (c >> 16) & 0x7fff;
			uint32_t pc = ff802_parity(c);
			if (is_out_mute_reg(m, reg) ||
			    (m->cc_mix_reg && reg == m->cc_mix_reg && (c & 0xffff) == 0)) {
				f->shm_cmd[i] = pc;
				f->sent_cmd[i] = pc;
				f->sent_map_dirty = true;
				continue;
			}
			if (pc == f->shm_cmd[i])
				continue;
			if (pc == f->sent_cmd[i]) {
				f->shm_cmd[i] = pc;
				continue;
			}
			if ((r = batch_push(f, &b, c, &f->sent_cmd[i], &f->shm_cmd[i], pc,
					    reg == m->clock_reg, &room)) < 0)
				return r;
		}
	}
	bool cmd_done = cmd_ok && room;

	if ((r = batch_flush(f, &b)) < 0) {
		if (r == -EAGAIN)
			room = false;
		else
			return r;
	}

	if (mix_done && room) {
		f->pending_mix = false;
		f->last_matrix_seq = snap_mseq;
	}
	if (cmd_done && room) {
		f->pending_cmd = false;
		f->last_dev_seq = snap_dseq;
	}

	/* more to send and the port is taking it: the unit's replies wait behind that, so this
	 * is not silence yet */
	if (!room && f->budget < budget)
		clock_gettime(CLOCK_MONOTONIC, &f->last_reply);
	return 0;   /* what didn't fit goes out on the next ticks */
}

static int routes(void *h)
{
	return ((struct ff802usb *)h)->routes;
}

static int meters(void *h, struct ofm_shm *s)
{
	struct ff802usb *f = h;
	unsigned int replies = f->info.replies;
	seq_drain(f, s);
	if (f->info.replies != replies)
		clock_gettime(CLOCK_MONOTONIC, &f->last_reply);
	if (f->info.level_packets != f->seen_levels) {
		f->seen_levels = f->info.level_packets;
		clock_gettime(CLOCK_MONOTONIC, &f->last_levels);
	}

	long avail = ffusb_port.room(f);

	/* the unit does not announce a clock source change, so read it back once it has settled
	 * (and not just from the dump at open, which comes before the source is set) */
	if (f->clock_dump_due && ms_since(&f->clock_written) > CLOCK_READBACK_MS &&
	    avail >= 2 * FF802USB_MSG_LEN) {
		f->clock_dump_due = false;
		f->budget = avail;
		if (ffusb_request_dump(f) == 0)
			avail = f->budget;
	}

	/* keep-alive and the next level request, as TotalMix for iPad and oscmix send them */
	uint8_t req[] = { 0xf0, 0x00, 0x20, 0x0d, 0x10, 0x02, 0xf7 };
	int r = 0;
	if (avail >= (long)(sizeof(req) + FF802USB_MSG_LEN)) {
		r = ffusb_port.write(f, req, sizeof(req));
		if (r == 0) {
			f->budget = avail - (long)sizeof(req);
			r = write_reg(f, (uint32_t)FF802USB_REG_SERIAL << 16 | (f->serial++ & 0xf));
		}
	}
	if (r < 0 && r != -EAGAIN)
		return r;
	return ms_since(&f->last_levels) < LEVELS_TIMEOUT_MS ? 0 : -ETIMEDOUT;
}

/* snd-usb-audio names the card after the USB product string, "Fireface 802 (serial)". The
 * meter read also carries the keep-alive and takes in what the unit reports, so with no GUI it
 * only slows down to oscmix's rate, 10 a second. */
#define FFUSB_BACKEND(k, n, card_name, create_fn)	\
	{						\
		.key = k,				\
		.name = n,				\
		.out_node_card = card_name,		\
		.meter_us = 30000,			\
		.meter_idle_us = 100000,		\
		.create = create_fn,			\
		.destroy = destroy,			\
		.open = open_dev,			\
		.close = close_dev,			\
		.is_open = is_open,			\
		.status = status,			\
		.sync = sync_mix,			\
		.routes = routes,			\
		.meters = meters,			\
		.answered = answered,			\
	}

const struct ofm_backend ofm_backend_ff802usb =
	FFUSB_BACKEND("ff802usb", "Fireface 802 USB", "Fireface 802 (", create);
const struct ofm_backend ofm_backend_ucx2 =
	FFUSB_BACKEND("ucx2", "Fireface UCX II", "Fireface UCX II", create_ucx2);
const struct ofm_backend ofm_backend_ufx =
	FFUSB_BACKEND("ufx", "Fireface UFX", "Fireface UFX (", create_ufx);
const struct ofm_backend ofm_backend_ufx2 =
	FFUSB_BACKEND("ufx2", "Fireface UFX II", "Fireface UFX II", create_ufx2);
const struct ofm_backend ofm_backend_ufx3 =
	FFUSB_BACKEND("ufx3", "Fireface UFX III", "Fireface UFX III", create_ufx3);
const struct ofm_backend ofm_backend_ufxplus =
	FFUSB_BACKEND("ufxplus", "Fireface UFX+", "Fireface UFX+", create_ufxplus);
