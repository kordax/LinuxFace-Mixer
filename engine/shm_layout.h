/*
 * Shared-memory contract between openface-mixer-engine (C) and the GUI (Python).
 *
 * The engine creates /dev/shm/openface-mixer-<uid> (Digiface) or /dev/shm/openface-mixer-<device>-<uid>
 * and maps this struct into it. The GUI writes gain[][] and out_gain[], which the engine loads
 * into the interface's DSP mixer, and reads/clears the peak meters, which the engine fills from
 * the device. Channel counts are the largest any device has (the RayDAT's); each device uses a
 * subset.
 * If you change anything here, bump OFM_SHM_VERSION and update
 * the HDR/OFF constants in openface_mixer/engine.py to match.
 */
#ifndef OPENFACE_MIXER_SHM_LAYOUT_H
#define OPENFACE_MIXER_SHM_LAYOUT_H

#include <stddef.h>
#include <stdint.h>
#include <stdatomic.h>

#define OFM_N_IN    94                      /* hardware inputs (Fireface UFX III: 94) */
#define OFM_N_PLAY  94                      /* playback channels from the computer */
#define OFM_N_SRC   (OFM_N_IN + OFM_N_PLAY) /* mixer sources: inputs then playback */
#define OFM_N_OUT   94                      /* hardware outputs */

#define OFM_SHM_MAGIC   0x584d464fu /* "OFMX" in little-endian byte order */
#define OFM_N_DEV_CMD 4096                  /* device setting command slots (802/UFX/UCX II effects) */

#define OFM_SHM_VERSION 19u
#define OFM_DESKTOP_PLAY_WORDS ((OFM_N_PLAY + 63) / 64)
#define OFM_DESKTOP_CAPTURE_WORDS ((OFM_N_IN * 2 + 31) / 32)

/* meter_mode bit flags (header offset 60) */
#define OFM_METER_IN_POST_FX    (1u << 0) /* 1 = inputs post-FX (subid 1), 0 = pre-FX (subid 4) */
#define OFM_METER_OUT_PRE_FADER (1u << 1) /* 1 = outputs pre-fader (subid 3), 0 = post-fader (subid 5) */

/* Hardware event ring buffer (monotonic uint32 head/tail, indexed with & 4095) */
#define OFM_HW_EVENTS_CAP 4096u
#define OFM_HW_EV_REG     0x01u

struct ofm_hw_event {
	uint32_t reg;
	uint16_t val;
	uint16_t flags;
};

_Static_assert(sizeof(struct ofm_hw_event) == 8, "ofm_hw_event must be 8 bytes");
_Static_assert(sizeof(_Atomic uint32_t) == 4 && ATOMIC_INT_LOCK_FREE == 2,
	       "desktop capture gain requires lock-free 32-bit atomics");

/* Header is exactly 64 bytes; gui_heartbeat, exit_when_idle and meter_mode are written by the GUI. */
struct ofm_shm {
	uint32_t magic;
	uint32_t version;
	uint32_t n_src;
	uint32_t n_out;
	uint32_t heartbeat;      /* incremented on every engine tick (20 ms) */
	uint32_t rate;           /* Digiface sample rate from its status register, 0 if unknown */
	uint32_t engine_pid;     /* 0 after a clean shutdown */
	uint32_t hw_state;       /* DFU_STATE_* (digiface_usb.h) */
	uint32_t hw_nodes;       /* hardware mixer nodes in use */
	uint32_t hw_levels;      /* 1 while the meters come from the hardware */
	uint32_t sink_linked;    /* legacy: 1 while every desktop sink/source (pw_nodes) is linked */
	uint32_t dev_status;     /* device status word (Fireface 802: sync status register;
	                          * Fireface 800: first status quadlet) */
	uint32_t dev_status2;    /* Fireface 800: second status quadlet */
	uint32_t gui_heartbeat;  /* written by the GUI: incremented each time it reads the meters.
	                          * While it stands still nobody is looking, and the engine reads
	                          * the device's meters at its idle rate */
	uint32_t exit_when_idle; /* GUI closed: exit when no desktop ports or playback links remain */
	uint32_t meter_mode;     /* bit 0: inputs post-FX (1) vs pre-FX (0);
	                          * bit 1: outputs pre-fader (1) vs post-fader (0) */

	/* Written by the GUI: linear gain from source k to output channel o.
	 * Pan and source mute are folded in; the output master is separate. */
	float gain[OFM_N_OUT][OFM_N_SRC];

	/* Written by the GUI: output master level per channel (linear, 0 = muted). */
	float out_gain[OFM_N_OUT];

	/* Max-hold peak meters (linear). The engine raises them, the GUI reads and zeroes them. */
	float peak_src[OFM_N_SRC];
	float peak_out[OFM_N_OUT];

	/* Written by the GUI, for devices whose settings are DSP commands (Fireface 802): the
	 * configuration register (0 = leave alone) and setting commands (0 = unused slot). The engine
	 * sends the ones that changed, and all of them when it (re)connects. The Fireface 800 takes
	 * its three configuration quadlets from dev_cmd[0..2], sent while dev_config is non-zero. */
	uint32_t dev_config;
	uint32_t dev_cmd[OFM_N_DEV_CMD];

	/* Meter extras (version 8), raised by the engine and zeroed by the GUI with the peaks.
	 * RMS level, linear: a full-scale sine reads 0.707; 0 where the device reports none.
	 * Overs: the most consecutive full-scale samples the device counted (HDSPe / UCX II),
	 * 0 where it counts none. */
	float rms_src[OFM_N_SRC];
	float rms_out[OFM_N_OUT];
	float over_src[OFM_N_SRC];
	float over_out[OFM_N_OUT];

	/* PipeWire status/reload block (version 9), retained for layout compatibility. */
	uint32_t pw_reload;
	uint32_t pw_connected;   /* 1 while the engine is connected to PipeWire */
	uint32_t pw_nodes;       /* virtual playback sinks made */
	uint32_t pw_linked;      /* those of them linked to the interface */

	/* Linear recording gains, indexed by input channel * 2 + stereo selection. */
	_Atomic uint32_t capture_gain[OFM_N_IN * 2];

	/* Confirmed hardware links: playback PCM pair; capture device gain-slot identity. */
	uint32_t desktop_play_link[OFM_DESKTOP_PLAY_WORDS];
	uint32_t desktop_capture_link[OFM_DESKTOP_CAPTURE_WORDS];

	/* Seqlocks and hardware feedback (version 19). */
	uint32_t matrix_seq;     /* seqlock: odd = GUI writing gain/out_gain, even = stable */
	uint32_t dev_seq;        /* seqlock: odd = GUI writing dev_config/dev_cmd, even = stable */
	uint32_t hw_dsp_load;    /* UCX II global status reg 0x3080: (dsp_vers << 8) | dsp_load */
	uint32_t hw_sync_status; /* UCX II global status reg 0x3081 */
	uint32_t hw_ev_head;     /* monotonic producer counter (engine writes) */
	uint32_t hw_ev_tail;     /* monotonic consumer counter (GUI writes) */
	struct ofm_hw_event hw_events[OFM_HW_EVENTS_CAP];
	uint32_t hw_ev_overflow; /* dropped hardware events when ring buffer was full */
};

_Static_assert(offsetof(struct ofm_shm, meter_mode) == 60, "meter_mode offset");
_Static_assert(offsetof(struct ofm_shm, gain) == 64, "gain offset");
_Static_assert(offsetof(struct ofm_shm, out_gain) == 70752, "out_gain offset");
_Static_assert(offsetof(struct ofm_shm, peak_src) == 71128, "peak_src offset");
_Static_assert(offsetof(struct ofm_shm, peak_out) == 71880, "peak_out offset");
_Static_assert(offsetof(struct ofm_shm, dev_config) == 72256, "dev_config offset");
_Static_assert(offsetof(struct ofm_shm, dev_cmd) == 72260, "dev_cmd offset");
_Static_assert(offsetof(struct ofm_shm, rms_src) == 88644, "rms_src offset");
_Static_assert(offsetof(struct ofm_shm, rms_out) == 89396, "rms_out offset");
_Static_assert(offsetof(struct ofm_shm, over_src) == 89772, "over_src offset");
_Static_assert(offsetof(struct ofm_shm, over_out) == 90524, "over_out offset");
_Static_assert(offsetof(struct ofm_shm, pw_reload) == 90900, "pw_reload offset");
_Static_assert(offsetof(struct ofm_shm, capture_gain) == 90916, "capture_gain offset");
_Static_assert(offsetof(struct ofm_shm, desktop_play_link) == 91668, "desktop_play_link offset");
_Static_assert(offsetof(struct ofm_shm, desktop_capture_link) == 91676,
	       "desktop_capture_link offset");
_Static_assert(offsetof(struct ofm_shm, matrix_seq) == 91700, "matrix_seq offset");
_Static_assert(offsetof(struct ofm_shm, dev_seq) == 91704, "dev_seq offset");
_Static_assert(offsetof(struct ofm_shm, hw_dsp_load) == 91708, "hw_dsp_load offset");
_Static_assert(offsetof(struct ofm_shm, hw_sync_status) == 91712, "hw_sync_status offset");
_Static_assert(offsetof(struct ofm_shm, hw_ev_head) == 91716, "hw_ev_head offset");
_Static_assert(offsetof(struct ofm_shm, hw_ev_tail) == 91720, "hw_ev_tail offset");
_Static_assert(offsetof(struct ofm_shm, hw_events) == 91724, "hw_events offset");
_Static_assert(offsetof(struct ofm_shm, hw_ev_overflow) == 124492, "hw_ev_overflow offset");
_Static_assert(sizeof(struct ofm_shm) == 124496, "ofm_shm total size must be 124496 bytes");

#endif
