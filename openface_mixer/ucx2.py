"""RME Fireface UCX II over USB, in Class Compliant mode: channel layout and DSP registers.
Pure Python, no Qt.

Linux runs the UCX II only in Class Compliant (CC) mode, where its TotalMix FX DSP takes SysEx
register writes on its second USB MIDI port, the same transport as the Fireface 802 over USB
(engine/fireface_usb.c). Registers from oscmix (github.com/michaelforney/oscmix) and verified
against a live RME Fireface UCX II; see docs/HARDWARE.md.

Registers: (channel << 6) | setting, channels 0-19 the inputs and 20-39 the outputs; the
mixer (0x4000 + 0x40 * output + source, playback from source 0x20), output volumes and output
mutes are driven atomically by the engine. Clock and options sit at 0x3064-0x307b, global
status telemetry at 0x3080-0x3083.

Channel layout (the same numbering for meters and the mixer):
  inputs   0-1 AN 1/2 (mic/line, 48V, 0-75 dB), 2-3 AN 3/4 (instrument/line, Hi-Z, 0-24 dB),
           4-7 AN 5-8 (line, 0-12 dB), 8-9 S/PDIF, 10-11 AES, 12-19 ADAT
  outputs  0-5 AN 1-6, 6-7 PH 7/8, 8-9 S/PDIF, 10-11 AES, 12-19 ADAT
  playback 0-19, named like the outputs
"""
import math

from . import fireface802 as ff802
from . import fx as fxmod
from .model import FADER_MAX_DB, FADER_MIN_DB, db2lin, is_num, lin2db, pan_gains

N_IN = N_OUT = 20
N_ANALOG_IN = 8
N_LINE_OUT = 6                  # AN 1-6; 6/7 are the phones
SPDIF, AES, ADAT = 8, 10, 12
PHONES_PAIRS = (3,)             # PH 7/8
MIC_INPUTS = (0, 1)             # 48V, gain 0-75 dB
LEVEL_INPUTS = (2, 3, 4, 5, 6, 7)   # reference level (+13/+19 dBu)
HIZ_INPUTS = (2, 3)             # AN 3/4: Hi-Z, gain 0-24 dB
LINE_INPUTS = (4, 5, 6, 7)      # AN 5-8: line, gain 0-12 dB
AUTOSET_INPUTS = (0, 1, 2, 3)   # AN 1-4: Autoset lowers the gain before the input clips
MIC_GAIN_MAX_DB = 75.0
INST_GAIN_MAX_DB = 24.0
LINE_GAIN_MAX_DB = 12.0
OUT_CH = 20                     # register channel of output 0
USB_CARD_NAME = "Fireface UCX II"

IN_LEVELS = ("+13 dBu", "+19 dBu")
OUT_LEVELS = ("+4 dBu", "+13 dBu", "+19 dBu")     # AN 1-6
PHONES_LEVELS = ("Low", "High")                   # PH 7/8
CROSSFEED_LEVELS = ("Off", "1", "2", "3", "4", "5")
BALANCE_MIN, BALANCE_MAX = -100, 100

# Verified channel setting offsets from oscmix (device_ffucxii.c) and live UCX II dump
# (register = channel << 6 | setting):
# IN:  +0x00 mute, +0x01 fx_send, +0x02 stereo, +0x03 record, +0x04 width(10=1.0),
#      +0x05 playchan, +0x06 ms_proc, +0x07 phase, +0x08 gain, +0x09 48V/level,
#      +0x0a autoset, +0x0b hiz, +0x0c..+0x26 strip FX.
# OUT: +0x00 vol, +0x01 balance/pan, +0x02 mute, +0x03 fx_return, +0x04 stereo,
#      +0x05 record, +0x06 unknown (do not write mono), +0x07 playchan, +0x08 phase,
#      +0x09 level, +0x0a crossfeed (0..5), +0x0b volcal (0.01 dB), +0x0c..+0x26 strip FX.
# Note on loopback and mono:
# - Loopback is NOT output register +0x0A (which is crossfeed). oscmix uses SysEx
#   subid=3 (val << 7 | out). out["loopback"] is kept in state without writing +0x0A.
# - Output offset +0x06 is unknown in oscmix (not width/mono), so out["mono"] is kept
#   in state without writing +0x06.
IN_MUTE, IN_FX_SEND, IN_STEREO, IN_RECORD, IN_WIDTH = 0x00, 0x01, 0x02, 0x03, 0x04
IN_PLAYCHAN, IN_MS_PROC = 0x05, 0x06
IN_PHASE, IN_GAIN, IN_48V_LEVEL, IN_AUTOSET, IN_HIZ = 0x07, 0x08, 0x09, 0x0A, 0x0B
OUT_VOL, OUT_BALANCE, OUT_MUTE, OUT_FX_RETURN, OUT_STEREO = 0x00, 0x01, 0x02, 0x03, 0x04
OUT_RECORD, OUT_PLAYCHAN, OUT_PHASE, OUT_LEVEL = 0x05, 0x07, 0x08, 0x09
OUT_CROSSFEED, OUT_VOLCAL = 0x0A, 0x0B
# effects (low cut, EQ, dynamics, auto level, FX send/return, reverb, echo, room EQ): fx.py
FX = fxmod.MODELS["ucx2"]
REG_CLOCK, REG_RATE, REG_WORD_SINGLE = 0x3064, 0x3065, 0x3067
REG_OPT_OUT_SPDIF, REG_SPDIF_PRO = 0x3078, 0x3079
# Hardware CC Mix modes (0x307B):
#   0 = TotalMix App (DSP mixer)
#   1 = 8 Ch. + Phones (mirrors PB 1/2 to Phones 7/8)
#   2 = 8 Ch.
#   3 = 20 Ch.
REG_CC_MIX = 0x307B
REG_DSP_LOAD = 0x3080           # global DSP load telemetry (readback)
VOL_MIN = -650

CLOCK_SOURCES = (               # (key, label, register value)
    ("internal", "Internal", 0),
    ("word", "Word Clock", 1),
    ("spdif", "S/PDIF", 2),
    ("aes", "AES", 3),
    ("optical", "Optical", 4),
)
_CLOCK_TO_VAL = {k: v for k, _, v in CLOCK_SOURCES}
_VAL_TO_CLOCK = {v: k for k, _, v in CLOCK_SOURCES}
STATUS_INPUTS = ()              # CC mode reports the clock setting and rate, not lock states
OPTION_ROWS = (                 # settings panel: (label, key, ((text, value), ...))
    ("Optical out", "opt_out", (("ADAT", "adat"), ("S/PDIF", "spdif"))),
    ("S/PDIF out", "spdif_pro", (("Consumer", False), ("Professional", True))),
)


def channels(kind, mode):
    """Channels present at speed mode 1/2/4: Class Compliant mode streams 20 channels at
    single speed, 16 at double speed (ADAT 1-4) and 14 at quad speed (ADAT 1-2)."""
    fixed = list(range(ADAT))
    return fixed + list(range(ADAT, ADAT + 8 // mode))


def chan_label(kind, c):
    if c >= ADAT:
        return f"A {c - ADAT + 1}"
    if c >= AES:
        return "AES " + "LR"[c - AES]
    if c >= SPDIF:
        return "SPDIF " + "LR"[c - SPDIF]
    if kind != "in" and c >= N_LINE_OUT:
        return f"PH {c + 1}"
    return f"AN {c + 1}"


def pair_label(kind, c):
    a = chan_label(kind, c)
    if a.startswith(("SPDIF", "AES")):
        return a.split()[0]
    return f"{a}/{chan_label(kind, c + 1).split()[1]}"


# Settings

def default_settings():
    return {
        "clock": "internal",
        "clock_edited": False,         # True once the user explicitly changed clock/options here
        "hw_edited": True,             # False on fresh first launch until user edits hardware
        "opt_out": "adat",
        "spdif_pro": False,
        "word_single": False,
        "in": {
            "phase": [False] * N_IN,
            "gain": [0.0] * N_ANALOG_IN,      # dB
            "p48": [False] * len(MIC_INPUTS),
            "level": [0] * len(LEVEL_INPUTS),  # index into IN_LEVELS (0..1)
            "hiz": [False] * len(HIZ_INPUTS),
            "autoset": [False] * len(AUTOSET_INPUTS),
            "ms_proc": [False] * N_IN,
        },
        "out": {
            "phase": [False] * N_OUT,
            "level": [0] * (N_LINE_OUT + 2),   # OUT_LEVELS (0..2) AN 1-6, PHONES_LEVELS (0..1) PH
            "balance": [0] * N_OUT,            # -100..100
            "stereo": [True] * (N_OUT // 2),   # hardware stereo link per output pair (readback)
            "loopback": [False] * N_OUT,       # state only; CC mode uses SysEx subid=3 (val << 7 | out)
            "mono": [False] * N_OUT,           # state only; output +0x06 is unknown in oscmix
            "crossfeed": [0] * N_OUT,          # 0..5 (0 = Off; hardware register +0x0A)
        },
        "fx": fxmod.default_settings(FX),     # TotalMix FX effects (fx.py)
    }


def _bool_list(cur, default):
    if not isinstance(cur, list) or len(cur) != len(default):
        return list(default)
    return [v if isinstance(v, bool) else d for v, d in zip(cur, default)]


def _out_level_count(c):
    return len(OUT_LEVELS) if c < N_LINE_OUT else len(PHONES_LEVELS)


def upgrade_settings(s):
    """Validate and upgrade UCX II hardware settings, strictly enforcing upper bounds and
    enum domains so damaged or hand-edited files never reach hardware registers."""
    base = default_settings()
    if not isinstance(s, dict):
        return base
    out = base
    clock = s.get("clock")
    if isinstance(clock, str) and clock in _CLOCK_TO_VAL:
        out["clock"] = clock
    if isinstance(s.get("clock_edited"), bool):
        out["clock_edited"] = s["clock_edited"]
    if isinstance(s.get("hw_edited"), bool):
        out["hw_edited"] = s["hw_edited"]
    opt_out = s.get("opt_out")
    if isinstance(opt_out, str) and opt_out in ("adat", "spdif"):
        out["opt_out"] = opt_out
    if isinstance(s.get("spdif_pro"), bool):
        out["spdif_pro"] = s["spdif_pro"]
    if isinstance(s.get("word_single"), bool):
        out["word_single"] = s["word_single"]

    src_in = s.get("in") if isinstance(s.get("in"), dict) else {}
    base_in = base["in"]
    in_gain = src_in.get("gain")
    if not isinstance(in_gain, list) or len(in_gain) != len(base_in["gain"]):
        in_gain = base_in["gain"]
    in_level = src_in.get("level")
    if not isinstance(in_level, list) or len(in_level) != len(base_in["level"]):
        in_level = base_in["level"]
    out["in"] = {
        "phase": _bool_list(src_in.get("phase"), base_in["phase"]),
        "gain": [
            min(gain_max(c), max(0.0, float(v))) if is_num(v) else d
            for c, (v, d) in enumerate(zip(in_gain, base_in["gain"]))
        ],
        "p48": _bool_list(src_in.get("p48"), base_in["p48"]),
        "level": [
            v if type(v) is int and 0 <= v < len(IN_LEVELS) else d
            for v, d in zip(in_level, base_in["level"])
        ],
        "hiz": _bool_list(src_in.get("hiz"), base_in["hiz"]),
        "autoset": _bool_list(src_in.get("autoset"), base_in["autoset"]),
        "ms_proc": _bool_list(src_in.get("ms_proc"), base_in["ms_proc"]),
    }

    src_out = s.get("out") if isinstance(s.get("out"), dict) else {}
    base_out = base["out"]
    out_level = src_out.get("level")
    if not isinstance(out_level, list) or len(out_level) != len(base_out["level"]):
        out_level = base_out["level"]
    out_balance = src_out.get("balance")
    if not isinstance(out_balance, list) or len(out_balance) != len(base_out["balance"]):
        out_balance = base_out["balance"]
    out_crossfeed = src_out.get("crossfeed")
    if not isinstance(out_crossfeed, list) or len(out_crossfeed) != len(base_out["crossfeed"]):
        out_crossfeed = base_out["crossfeed"]
    out["out"] = {
        "phase": _bool_list(src_out.get("phase"), base_out["phase"]),
        "level": [
            v if type(v) is int and 0 <= v < _out_level_count(c) else d
            for c, (v, d) in enumerate(zip(out_level, base_out["level"]))
        ],
        "balance": [
            max(BALANCE_MIN, min(BALANCE_MAX, int(round(v)))) if is_num(v) else d
            for v, d in zip(out_balance, base_out["balance"])
        ],
        "stereo": _bool_list(src_out.get("stereo"), base_out["stereo"]),
        "loopback": _bool_list(src_out.get("loopback"), base_out["loopback"]),
        "mono": _bool_list(src_out.get("mono"), base_out["mono"]),
        "crossfeed": [
            v if type(v) is int and 0 <= v < len(CROSSFEED_LEVELS) else d
            for v, d in zip(out_crossfeed, base_out["crossfeed"])
        ],
    }

    out["fx"] = fxmod.upgrade_settings(s.get("fx"), FX)
    return out


def reg(ch, setting, value):
    return ff802.reg_cmd(ch << 6 | setting, value)


def gain_max(c):
    if c in MIC_INPUTS:
        return MIC_GAIN_MAX_DB
    if c in HIZ_INPUTS:
        return INST_GAIN_MAX_DB
    return LINE_GAIN_MAX_DB


def config_ready(s):
    """True once the user explicitly changed clock/options on the UCX II. While False,
    REG_CLOCK is not emitted so connecting never overrides the unit's existing clock source."""
    return bool(s.get("clock_edited", False) and s.get("clock") in _CLOCK_TO_VAL)


def follow_unit(s, status):
    """Follow the UCX II's reported clock source (USB dev_status word) until the user
    explicitly changes clock/options (clock_edited). Returns True if s['clock'] changed."""
    if config_ready(s) or not isinstance(status, int):
        return False
    if not (status & ff802.USB_STATUS_VALID):
        return False
    key = _VAL_TO_CLOCK.get(status & 0xFF)
    if key is None or s.get("clock") == key:
        return False
    s["clock"] = key
    return True


settings_from_status = follow_unit


def _in_src(st, c):
    """For a stereo-linked input pair, the right channel mirrors the left channel's hardware
    preamp settings while keeping its own stored values for unlinking."""
    if not st or not (c % 2):
        return c
    stereo = st.get("stereo", {}).get("in", ())
    pair = c // 2
    return c - 1 if pair < len(stereo) and stereo[pair] else c


def usb_commands(s, st=None, cue=None):
    """All register writes for UCX II settings s: channel settings, effects (fx.commands),
    and options. Output mutes (OUT_MUTE) are driven atomically by the C engine and are not
    overwritten here. REG_CLOCK is emitted only once config_ready(s) is True. While
    s['hw_edited'] is False (fresh first launch), only REG_CC_MIX=0 is emitted so existing
    hardware preamps, 48V, Hi-Z, reference levels, and EQ are preserved."""
    if s.get("hw_edited") is False:
        return [ff802.reg_cmd(REG_CC_MIX, 0)]
    i, o = s["in"], s["out"]
    ms_proc = i.get("ms_proc", (False,) * N_IN)
    balance = o.get("balance", (0,) * N_OUT)
    crossfeed = o.get("crossfeed", (0,) * N_OUT)
    cmds = []
    for c in range(N_IN):
        cmds.append(reg(c, IN_PHASE, i["phase"][c]))
    for c in range(N_ANALOG_IN):
        src = _in_src(st, c)
        cmds.append(reg(c, IN_GAIN, round(max(0.0, min(gain_max(c), i["gain"][src])) * 10)))
    for n, c in enumerate(MIC_INPUTS):
        src = MIC_INPUTS.index(_in_src(st, c))
        cmds.append(reg(c, IN_48V_LEVEL, i["p48"][src]))
    for n, c in enumerate(LEVEL_INPUTS):
        src = LEVEL_INPUTS.index(_in_src(st, c))
        cmds.append(reg(c, IN_48V_LEVEL, i["level"][src]))
    for n, c in enumerate(HIZ_INPUTS):
        src = HIZ_INPUTS.index(_in_src(st, c))
        cmds.append(reg(c, IN_HIZ, i["hiz"][src]))
    for n, c in enumerate(AUTOSET_INPUTS):
        src = AUTOSET_INPUTS.index(_in_src(st, c))
        cmds.append(reg(c, IN_AUTOSET, i["autoset"][src]))
    for c in range(N_IN):
        cmds.append(reg(c, IN_MS_PROC, ms_proc[_in_src(st, c)]))
    for c in range(N_OUT):
        cmds.append(reg(OUT_CH + c, OUT_PHASE, o["phase"][c]))
    for c in range(N_LINE_OUT + 2):
        cmds.append(reg(OUT_CH + c, OUT_LEVEL, o["level"][c]))

    for c in range(N_IN):
        # input 1's mute is register 0 = 0, and a 0 word is an empty slot to the engine: every
        # word here carries the parity bit the engine puts on the wire anyway, so none is 0
        cmds.append(ff802.with_parity(reg(c, IN_MUTE, 0)))
    for c in range(N_OUT):
        bal = max(BALANCE_MIN, min(BALANCE_MAX, int(round(balance[c]))))
        raw_cf = crossfeed[c]
        cf = raw_cf if type(raw_cf) is int and 0 <= raw_cf < len(CROSSFEED_LEVELS) else 0
        # Do not write out["loopback"] to +0x0A (that is crossfeed; loopback uses SysEx
        # subid=3) and do not write out["mono"] to +0x06 (unknown in oscmix).
        cmds += [
            reg(OUT_CH + c, OUT_BALANCE, bal),
            reg(OUT_CH + c, OUT_CROSSFEED, cf),
        ]
    cmds += [
        ff802.reg_cmd(REG_CC_MIX, 0),
        ff802.reg_cmd(REG_WORD_SINGLE, s["word_single"]),
        ff802.reg_cmd(REG_OPT_OUT_SPDIF, s["opt_out"] == "spdif"),
        ff802.reg_cmd(REG_SPDIF_PRO, s["spdif_pro"]),
    ]
    cr_state = st if (st and ("control_room" in st or cue is not None)) else None
    cmds += fxmod.commands(s["fx"], FX, st, usb=True, cr_state=cr_state, cue=cue)
    # Emitted last so toggling clock_edited never shifts preceding command slot indices.
    if config_ready(s):
        clock = _CLOCK_TO_VAL.get(s["clock"], 0)
        cmds.append(ff802.reg_cmd(REG_CLOCK, clock))
    return cmds


def decode_usb_status(word):
    return ff802.decode_usb_status(word, CLOCK_SOURCES)


def _s16(val):
    val &= 0xFFFF
    return val - 0x10000 if val >= 0x8000 else val


def _decode_mix_gain(val):
    """Inverse of ff802usb_encode_gain(): linear crosspoint gain from 16-bit UCX II value."""
    val &= 0xFFFF
    if val == 0:
        return 0.0
    if val & 0x8000:
        return (val & 0x7FFF) / 4096.0
    return val / 32768.0


def _decode_fx_val(val, scale, lo, hi):
    """Decode a 16-bit UCX II FX register value using fx.py parameter bounds and scale."""
    raw = _s16(val) if lo < 0 else (val & 0xFFFF)
    if isinstance(lo, int) and scale == 1:
        return max(lo, min(hi, int(raw)))
    digits = 0 if scale == 1 else (1 if scale == 10 else (2 if scale == 100 else 3))
    return round(max(lo, min(hi, raw / scale)), digits)


def _build_fx_tables():
    strip_map = {}
    for section in fxmod.STRIP_SECTIONS:
        name = section[0]
        base = FX.STRIP_BASE[name]
        strip_map[base] = (name, None)
        for i, param in enumerate(FX.params(section)):
            strip_map[base + i + 1] = (f"{name}_{param[0]}", param)
    global_map = {}
    for section in (fxmod.REVERB, fxmod.ECHO):
        name = section[0]
        base = FX.FX_BASE[name]
        global_map[base] = (name, "on", None)
        for i, param in enumerate(FX.params(section)):
            global_map[base + i + 1] = (name, param[0], param)
    return strip_map, global_map


_FX_STRIP_REGS, _FX_GLOBAL_REGS = _build_fx_tables()


def _apply_fx_param(target, key, param, val):
    if not isinstance(target, dict) or key not in target:
        return False
    if param is None:
        v = bool(val)
        changed = target[key] != v
        if changed:
            target[key] = v
        return changed
    _pkey, scale, lo, hi, _default = param
    v = _decode_fx_val(val, scale, lo, hi)
    cur = target[key]
    changed = (not is_num(cur)) or abs(cur - v) > 1e-6
    if changed:
        target[key] = v
    return changed


def apply_hw_event(st, reg_addr, val, protected_outputs=None, cr_attenuated=False):
    """Decode one incoming UCX II hardware register readback event from shared memory into st.

    protected_outputs: optional collection of output pair indices whose stored gain/mute/sends
        must not be overwritten by control-room routing (e.g. Speaker B, Cue, Ext In).
    cr_attenuated: when True, Dim/Mono/Talkback attenuation is active so incoming OUT_VOL and
        mix crosspoint reports do not clobber stored gains.

    Returns (changed, kind, ch) so the GUI can stay live-synced with front-panel encoders and
    buttons without re-pushing unchanged registers.
    """
    if not isinstance(st, dict):
        return False, None, None
    hw = st.get("hw")
    if not isinstance(hw, dict):
        return False, None, None
    reg_addr = int(reg_addr) & 0x7FFF
    val = int(val) & 0xFFFF

    if reg_addr == REG_CLOCK:
        key = _VAL_TO_CLOCK.get(val)
        if key is None:
            return False, None, None
        changed = hw.get("clock") != key
        if changed:
            hw["clock"] = key
        return changed, "clock", None

    if reg_addr == REG_RATE:
        rate = ff802.USB_RATES[val] if val < len(ff802.USB_RATES) else None
        if rate is None:
            return False, None, None
        changed = st.get("hw_rate") != rate
        if changed:
            st["hw_rate"] = rate
        return changed, "rate", rate

    if reg_addr == REG_DSP_LOAD:
        changed = st.get("hw_dsp_load") != val
        if changed:
            st["hw_dsp_load"] = val
        return changed, "dsp_load", val

    if reg_addr == REG_WORD_SINGLE:
        v = bool(val)
        changed = hw.get("word_single") != v
        if changed:
            hw["word_single"] = v
        return changed, "options", None

    if reg_addr == REG_OPT_OUT_SPDIF:
        v = "spdif" if val else "adat"
        changed = hw.get("opt_out") != v
        if changed:
            hw["opt_out"] = v
        return changed, "options", None

    if reg_addr == REG_SPDIF_PRO:
        v = bool(val)
        changed = hw.get("spdif_pro") != v
        if changed:
            hw["spdif_pro"] = v
        return changed, "options", None

    if 0x4000 <= reg_addr < 0x4000 + 0x40 * N_OUT:
        o = (reg_addr - 0x4000) >> 6
        msrc = (reg_addr - 0x4000) & 0x3F
        if msrc < N_IN:
            kind, c = "in", msrc
        elif 0x20 <= msrc < 0x20 + N_OUT:
            kind, c = "play", msrc - 0x20
        else:
            return False, None, None
        sends_kind = st.get("sends", {}).get(kind)
        pair = o // 2
        if cr_attenuated or (protected_outputs is not None and pair in protected_outputs):
            return False, None, None
        if not isinstance(sends_kind, list) or c >= len(sends_kind):
            return False, None, None
        row = sends_kind[c]
        if not isinstance(row, list) or pair >= len(row):
            return False, None, None
        send = row[pair]
        if not isinstance(send, list) or len(send) < 2:
            return False, None, None
        stereo_list = st.get("stereo", {}).get(kind)
        is_stereo = isinstance(stereo_list, list) and (c // 2) < len(stereo_list) and bool(stereo_list[c // 2])
        new_lin = _decode_mix_gain(val)
        cur_db, cur_pan = send[0], send[1]
        if is_stereo:
            if (o & 1) != (c & 1):
                return False, None, None
            width_key = "input_width" if kind == "in" else "play_width"
            widths = st.get(width_key)
            if (isinstance(widths, list) and (c // 2) < len(widths)
                    and is_num(widths[c // 2]) and abs(float(widths[c // 2]) - 1.0) > 1e-6):
                return False, None, None
            if is_num(cur_pan) and abs(float(cur_pan)) > 1e-3:
                return False, None, None
            new_db = None if new_lin <= 0.0 else round(max(FADER_MIN_DB, min(FADER_MAX_DB, lin2db(new_lin))), 1)
            changed = (cur_db is not None) if new_db is None else (cur_db is None or abs(cur_db - new_db) > 1e-6)
            if changed:
                send[0] = new_db
            return changed, "mix", (o, kind, c)
        cur_lin = db2lin(cur_db)
        gl, gr = pan_gains(cur_pan)
        lin_l, lin_r = cur_lin * gl, cur_lin * gr
        if (o & 1) == 0:
            lin_l = new_lin
        else:
            lin_r = new_lin
        if lin_l <= 0.0 and lin_r <= 0.0:
            new_db, new_pan = None, cur_pan
        else:
            mag = math.hypot(lin_l, lin_r)
            new_db = round(max(FADER_MIN_DB, min(FADER_MAX_DB, lin2db(mag))), 1)
            new_pan = round(max(-1.0, min(1.0, math.atan2(lin_r, lin_l) * 4.0 / math.pi - 1.0)), 3)
        db_changed = (cur_db is not None) if new_db is None else (cur_db is None or abs(cur_db - new_db) > 1e-6)
        pan_changed = abs(cur_pan - new_pan) > 1e-3
        changed = db_changed or pan_changed
        if changed:
            send[0], send[1] = new_db, new_pan
        return changed, "mix", (o, kind, c)

    if reg_addr in _FX_GLOBAL_REGS:
        unit_name, key, param = _FX_GLOBAL_REGS[reg_addr]
        unit = hw.get("fx", {}).get(unit_name)
        changed = _apply_fx_param(unit, key, param, val)
        return changed, unit_name, None

    if reg_addr >= 0x1000:
        # Room EQ write (0x3400 + 0x20*out) and read-only report block (0x35d0 + 0x20*out)
        # overlap for out >= 14, so ignore those addresses instead of corrupting state.
        return False, None, None

    ch_raw = reg_addr >> 6
    off = reg_addr & 0x3F

    if 0 <= ch_raw < N_IN:
        c = ch_raw
        i = hw.get("in")
        if not isinstance(i, dict):
            return False, None, None
        if off == IN_MUTE:
            mutes = st.get("mute", {}).get("in")
            if isinstance(mutes, list) and c < len(mutes):
                v = bool(val)
                changed = mutes[c] != v
                mutes[c] = v
                return changed, "in_mute", c
            return False, None, None
        if off == IN_FX_SEND:
            sends = hw.get("fx", {}).get("send", {}).get("in")
            if isinstance(sends, list) and c < len(sends):
                raw = _s16(val)
                db = None if raw <= fxmod.FX_OFF_RAW else round(max(fxmod.FX_MIN_DB, min(0.0, raw / 10.0)), 1)
                cur = sends[c]
                changed = (cur is not None) if db is None else (cur is None or abs(cur - db) > 1e-6)
                if changed:
                    sends[c] = db
                return changed, "in_fx_send", c
            return False, None, None
        if off == IN_STEREO and c % 2 == 0:
            stereo = st.get("stereo", {}).get("in")
            pair = c // 2
            if isinstance(stereo, list) and pair < len(stereo):
                v = bool(val)
                changed = stereo[pair] != v
                stereo[pair] = v
                return changed, "in_stereo", c
            return False, None, None
        if off == IN_MS_PROC and "ms_proc" in i and c < len(i["ms_proc"]):
            v = bool(val)
            changed = i["ms_proc"][c] != v
            i["ms_proc"][c] = v
            return changed, "in", c
        if off == IN_PHASE and c < len(i.get("phase", ())):
            v = bool(val)
            changed = i["phase"][c] != v
            i["phase"][c] = v
            return changed, "in", c
        if off == IN_GAIN and c < N_ANALOG_IN and c < len(i.get("gain", ())):
            v = round(max(0.0, min(gain_max(c), _s16(val) / 10.0)), 1)
            changed = abs(i["gain"][c] - v) > 1e-6
            i["gain"][c] = v
            return changed, "in", c
        if off == IN_48V_LEVEL:
            if c in MIC_INPUTS:
                n = MIC_INPUTS.index(c)
                v = bool(val)
                changed = i["p48"][n] != v
                i["p48"][n] = v
                return changed, "in", c
            if c in LEVEL_INPUTS and val < len(IN_LEVELS):
                n = LEVEL_INPUTS.index(c)
                changed = i["level"][n] != val
                i["level"][n] = val
                return changed, "in", c
        if off == IN_AUTOSET and c in AUTOSET_INPUTS:
            n = AUTOSET_INPUTS.index(c)
            v = bool(val)
            changed = i["autoset"][n] != v
            i["autoset"][n] = v
            return changed, "in", c
        if off == IN_HIZ and c in HIZ_INPUTS:
            n = HIZ_INPUTS.index(c)
            v = bool(val)
            changed = i["hiz"][n] != v
            i["hiz"][n] = v
            return changed, "in", c
        if off in _FX_STRIP_REGS:
            fx_in = hw.get("fx", {}).get("in")
            if isinstance(fx_in, list) and c < len(fx_in):
                key, param = _FX_STRIP_REGS[off]
                return _apply_fx_param(fx_in[c], key, param, val), "in_fx", c
        return False, None, None

    if OUT_CH <= ch_raw < OUT_CH + N_OUT:
        c = ch_raw - OUT_CH
        o = hw.get("out")
        if not isinstance(o, dict):
            return False, None, None
        if off == OUT_VOL:
            pair = c // 2
            outs = st.get("out")
            if not isinstance(outs, list) or pair >= len(outs):
                return False, None, None
            if cr_attenuated or (protected_outputs is not None and pair in protected_outputs):
                return False, None, None
            raw = _s16(val)
            if raw <= VOL_MIN and outs[pair].get("mute"):
                return False, None, None
            db = None if raw <= VOL_MIN else round(max(-65.0, min(6.0, raw / 10.0)), 1)
            cur = outs[pair].get("gain")
            changed = (cur is not None) if db is None else (cur is None or abs(cur - db) > 1e-6)
            if changed:
                outs[pair]["gain"] = db
            return changed, "out_vol", c
        if off == OUT_MUTE:
            pair = c // 2
            outs = st.get("out")
            if not isinstance(outs, list) or pair >= len(outs):
                return False, None, None
            if protected_outputs is not None and pair in protected_outputs:
                return False, None, None
            v = bool(val)
            changed = outs[pair].get("mute") != v
            if changed:
                outs[pair]["mute"] = v
            return changed, "out_mute", c
        if off == OUT_FX_RETURN:
            rets = hw.get("fx", {}).get("ret")
            if isinstance(rets, list) and c < len(rets):
                raw = _s16(val)
                db = None if raw <= fxmod.FX_OFF_RAW else round(max(fxmod.FX_MIN_DB, min(0.0, raw / 10.0)), 1)
                cur = rets[c]
                changed = (cur is not None) if db is None else (cur is None or abs(cur - db) > 1e-6)
                if changed:
                    rets[c] = db
                return changed, "out_fx_return", c
            return False, None, None
        if off == OUT_STEREO and c % 2 == 0:
            stereo = o.get("stereo")
            pair = c // 2
            if isinstance(stereo, list) and pair < len(stereo):
                v = bool(val)
                changed = stereo[pair] != v
                stereo[pair] = v
                return changed, "out_stereo", c
            return False, None, None
        if off == OUT_BALANCE and "balance" in o and c < len(o["balance"]):
            v = max(BALANCE_MIN, min(BALANCE_MAX, _s16(val)))
            changed = o["balance"][c] != v
            o["balance"][c] = v
            return changed, "out", c
        if off == OUT_PHASE and c < len(o.get("phase", ())):
            v = bool(val)
            changed = o["phase"][c] != v
            o["phase"][c] = v
            return changed, "out", c
        if off == OUT_LEVEL and c < N_LINE_OUT + 2 and val < _out_level_count(c):
            changed = o["level"][c] != val
            o["level"][c] = val
            return changed, "out", c
        if off == OUT_CROSSFEED and "crossfeed" in o and c < len(o["crossfeed"]):
            if 0 <= val < len(CROSSFEED_LEVELS):
                changed = o["crossfeed"][c] != val
                o["crossfeed"][c] = val
                return changed, "out", c
            return False, None, None
        if off == OUT_VOLCAL:
            rooms = hw.get("fx", {}).get("room")
            if isinstance(rooms, list) and c < len(rooms):
                v = round(max(-24.0, min(3.0, _s16(val) / 100.0)), 2)
                changed = abs(rooms[c].get("volcal", 0.0) - v) > 1e-6
                rooms[c]["volcal"] = v
                return changed, "room", c
        if off in _FX_STRIP_REGS:
            fx_out = hw.get("fx", {}).get("out")
            if isinstance(fx_out, list) and c < len(fx_out):
                key, param = _FX_STRIP_REGS[off]
                return _apply_fx_param(fx_out[c], key, param, val), "out_fx", c
        return False, None, None

    return False, None, None


def channel_has_settings(kind, c):
    return kind in ("in", "out")      # phase invert on every channel


def channel_settings_active(s, kind, c):
    if kind == "in":
        i = s["in"]
        ms = i.get("ms_proc")
        return bool(i["phase"][c] or (c < N_ANALOG_IN and i["gain"][c]) or
                    (c in MIC_INPUTS and i["p48"][MIC_INPUTS.index(c)]) or
                    (c in HIZ_INPUTS and i["hiz"][HIZ_INPUTS.index(c)]) or
                    (c in AUTOSET_INPUTS and i.get("autoset") and
                     i["autoset"][AUTOSET_INPUTS.index(c)]) or
                    (ms and c < len(ms) and ms[c]))
    o = s["out"]
    bal = o.get("balance")
    lb = o.get("loopback")
    mono = o.get("mono")
    cf = o.get("crossfeed")
    return bool(o["phase"][c] or
                (bal and c < len(bal) and bal[c] != 0) or
                (lb and c < len(lb) and lb[c]) or
                (mono and c < len(mono) and mono[c]) or
                (cf and c < len(cf) and cf[c] != 0))
