/*
 * The RME Digiface USB as an engine backend, on top of digiface_usb.c.
 */
#include <errno.h>
#include <sched.h>
#include <stdlib.h>
#include <string.h>

#include "backend.h"
#include "digiface_usb.h"

struct digiface {
	struct dfu *dfu;
	bool enabled;      /* we switched the DSP mixer on */
	bool pending;      /* retry sync on next tick (error or seqlock contention) */
	bool pending_full; /* full sync still needed */
	int last_ret;      /* last sync result (0 or -ENOSPC) preserved across idle ticks */
	uint32_t last_matrix_seq;
	float snap_gain[OFM_N_OUT][OFM_N_SRC];
	float snap_out[OFM_N_OUT];
};

static void *create(void)
{
	struct digiface *d = calloc(1, sizeof(*d));
	if (d == NULL)
		return NULL;
	d->dfu = dfu_new();
	if (d->dfu == NULL) {
		free(d);
		return NULL;
	}
	return d;
}

static void destroy(void *h)
{
	struct digiface *d = h;
	dfu_free(d->dfu);
	free(d);
}

static int open_dev(void *h)
{
	struct digiface *d = h;
	return dfu_open(d->dfu);
}

static void close_dev(void *h)
{
	struct digiface *d = h;
	dfu_close(d->dfu);
	d->enabled = false;
	d->pending = false;
	d->pending_full = false;
	d->last_ret = 0;
}

static bool is_open(void *h)
{
	struct digiface *d = h;
	return dfu_is_open(d->dfu);
}

static int status(void *h, struct ofm_shm *s, bool *reset)
{
	struct digiface *d = h;
	uint32_t st[4];
	int r = dfu_read_status(d->dfu, st);
	if (r < 0)
		return r;
	s->rate = dfu_status_rate(st);
	/* the driver re-initialised the device (replug, resume) */
	*reset = d->enabled && !dfu_status_mixer_enabled(st);
	return 0;
}

static int sync_mix(void *h, struct ofm_shm *s, bool full)
{
	struct digiface *d = h;
	if (full)
		d->pending_full = true;
	bool do_full = d->pending_full;
	uint32_t mseq = __atomic_load_n(&s->matrix_seq, __ATOMIC_ACQUIRE);
	if (!do_full && !d->pending && mseq == d->last_matrix_seq)
		return d->last_ret;

	/* Snapshot only the Digiface's 34 x 66 channels under the seqlock so a torn write never
	 * reaches the DSP mixer. */
	uint32_t snap_seq = d->last_matrix_seq;
	bool ok = false;
	for (int tries = 0; tries < 8; tries++) {
		uint32_t s1 = __atomic_load_n(&s->matrix_seq, __ATOMIC_ACQUIRE);
		if (s1 & 1u) {
			sched_yield();
			continue;
		}
		for (int o = 0; o < DFU_N_OUT; o++) {
			memcpy(d->snap_gain[o], s->gain[o], DFU_N_IN * sizeof(float));
			memcpy(d->snap_gain[o] + OFM_N_IN, s->gain[o] + OFM_N_IN,
			       DFU_N_PLAY * sizeof(float));
		}
		memcpy(d->snap_out, s->out_gain, DFU_N_OUT * sizeof(float));
		__atomic_thread_fence(__ATOMIC_ACQUIRE);
		uint32_t s2 = __atomic_load_n(&s->matrix_seq, __ATOMIC_ACQUIRE);
		if (s1 == s2) {
			snap_seq = s1;
			ok = true;
			break;
		}
	}
	if (!ok) {
		d->pending = true;
		return d->last_ret;
	}

	int r = dfu_sync(d->dfu, d->snap_gain, d->snap_out, do_full);
	if (r < 0 && r != -ENOSPC) {
		d->pending = true;
		return r;
	}
	if (do_full) {
		int e = dfu_set_mixer_enabled(d->dfu, true);
		if (e < 0) {
			d->pending = true;
			return e;
		}
		d->enabled = true;
		d->pending_full = false;
	}
	d->pending = false;
	d->last_matrix_seq = snap_seq;
	d->last_ret = r;
	return r;
}

static int routes(void *h)
{
	struct digiface *d = h;
	return dfu_nodes_used(d->dfu);
}

static int meters(void *h, struct ofm_shm *s)
{
	struct digiface *d = h;
	struct dfu_meters m;
	if (!d->enabled)
		return -EAGAIN;
	int r = dfu_read_meters(d->dfu, &m);
	if (r < 0)
		return r;
	for (int i = 0; i < DFU_N_IN; i++) {
		raise_peak(&s->peak_src[i], m.peak[DFU_METER_INPUT][i]);
		raise_peak(&s->rms_src[i], m.rms[DFU_METER_INPUT][i]);
	}
	for (int i = 0; i < DFU_N_PLAY; i++) {
		raise_peak(&s->peak_src[OFM_N_IN + i], m.peak[DFU_METER_PLAYBACK][i]);
		raise_peak(&s->rms_src[OFM_N_IN + i], m.rms[DFU_METER_PLAYBACK][i]);
	}
	for (int o = 0; o < DFU_N_OUT; o++) {
		raise_peak(&s->peak_out[o], m.peak[DFU_METER_OUTPUT][o]);
		raise_peak(&s->rms_out[o], m.rms[DFU_METER_OUTPUT][o]);
	}
	return 0;
}

const struct ofm_backend ofm_backend_digiface = {
	.key = "digiface",
	.name = "Digiface",
	.out_node_prefix = "alsa_output.usb-RME_Digiface_USB",
	.meter_us = 10000,
	.meter_idle_us = 1000000,
	.create = create,
	.destroy = destroy,
	.open = open_dev,
	.close = close_dev,
	.is_open = is_open,
	.status = status,
	.sync = sync_mix,
	.routes = routes,
	.meters = meters,
};
