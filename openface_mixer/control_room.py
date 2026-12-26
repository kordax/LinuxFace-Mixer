"""TotalMix-style control room functions: Main Out, Dim, Recall, Mono, Speaker B, Phones,
Talkback, External In, Cue.

These are what the ARC USB's keys and encoder drive. Pure Python, no Qt. They live in
st["control_room"] (not in MIX_KEYS, so presets don't recall them, as in TotalMix) and are applied
on top of the gain matrix and output masters that model.py computes, by apply().
"""
import math

from .model import (
    FADER_MAX_DB, FADER_MIN_DB, N_IN, N_PAIRS, N_SRC, NEG_INF, db2lin, get_strip_db, is_index,
    is_num, parse_key, set_strip_db, strip_key,
)

ENCODER_STEP_DB = 0.5     # per encoder click, like TotalMix's ARC volume steps
ENCODER_TARGETS = ("main", "phones", "phones2")    # Main Out, the first and the second Phones
# cr["encoder"] is one of those, or the key of any fader ("in:3", "play:0", "out:2"), which an
# ARC key can point the encoder at
NO_PAIR = -1              # no Main Out or Speaker B pair assigned
MAX_PHONES = 4            # as TotalMix
# Constant-power pan compensation (-3.01 dB per side) so mono talkback sent to L+R stays at
# 0 dB acoustic power instead of a +3 dB dual-mono boost.
TALKBACK_PAN_LAW = math.sqrt(0.5)
FX_MIN_DB = -65.0
# 2: the Speaker B pair is silent while Speaker B is off
# 3: several Phones pairs; Talkback goes to them, and talkback_dests are further outputs
CR_VERSION = 3


def default_control_room(phones=N_PAIRS - 1):
    return {
        "main": 0,                # output pair that is Main Out (AD1 1/2, AN 1/2)
        "main_b": NO_PAIR,        # Speaker B pair, or NO_PAIR; silent while Speaker B is off
        "phones": [phones],       # up to MAX_PHONES pairs, the device's first headphones to start
        "dim": False,
        "dim_db": -20.0,
        "recall_db": -10.0,       # the Main Out level that Recall goes back to
        "mono": False,
        "speaker_b": False,
        "talkback": False,
        "talkback_src": 0,        # hardware input channel used as the talkback mic
        "talkback_dests": [],     # output pairs that get Talkback besides the Phones
        "talkback_dim_db": -20.0,  # other signals on the talkback outputs while talking
        "talkback_gain": 0.0,     # dB relative to constant-power center (-3.01 dB per side)
        "ext_in": False,
        "ext_src": 0,             # left (even) channel of the hardware input pair for External In
        "encoder": "main",        # what the ARC encoder controls, see ENCODER_TARGETS
        "version": CR_VERSION,
    }


def control_room(st, phones=None):
    """st["control_room"], created or completed with defaults. phones is the device's phones
    pair, used only when the control room is created (load() passes it)."""
    cr = st.setdefault("control_room", {})
    if cr and cr.get("version", 1) < 2:
        # Up to version 1 the Speaker B pair (AD1 3/4 by default) kept its own mix while
        # Speaker B was off, so it may be in use as a normal output: unassign it unless
        # Speaker B is on right now.
        if not cr.get("speaker_b"):
            cr["main_b"] = NO_PAIR
        cr["version"] = CR_VERSION
    for k, v in default_control_room(N_PAIRS - 1 if phones is None else phones).items():
        cr.setdefault(k, v)
    return cr


def _device_limits(dev=None, max_in=None, max_pairs=None):
    valid_in = valid_pairs = None
    if dev is not None:
        valid_in = set(dev.all_channels("in"))
        valid_pairs = {c // 2 for c in dev.all_channels("out")}
        if max_in is None:
            max_in = (max(valid_in) + 1) if valid_in else 0
        if max_pairs is None:
            max_pairs = (max(valid_pairs) + 1) if valid_pairs else 0
    n_in = N_IN if max_in is None else max(0, min(N_IN, int(max_in)))
    n_pairs = N_PAIRS if max_pairs is None else max(0, min(N_PAIRS, int(max_pairs)))
    return n_in, n_pairs, valid_in, valid_pairs


def sanitize(cr, phones=N_PAIRS - 1, dev=None, max_in=None, max_pairs=None):
    """Validate and sanitize a control room dict in place (returning a clean dict), checking
    types, ranges, device channel limits, even ext_src pairs, and rejecting overlaps between
    main, main_b and phones."""
    n_in, n_pairs, valid_in, valid_pairs = _device_limits(dev, max_in, max_pairs)

    def pair_ok(v):
        if not is_index(v, n_pairs):
            return False
        return valid_pairs is None or v in valid_pairs

    def pairs_ok(v):
        return isinstance(v, list) and all(pair_ok(p) for p in v)

    def in_ok(v):
        if not is_index(v, n_in):
            return False
        return valid_in is None or v in valid_in

    def ext_ok(v):
        if not (is_index(v, max(0, n_in - 1)) and v % 2 == 0):
            return False
        return valid_in is None or (v in valid_in and (v + 1) in valid_in)

    def cut(v):
        return is_num(v) and v <= 0

    def gain_ok(v):
        return is_num(v) and FADER_MIN_DB <= v <= FADER_MAX_DB

    def encoder_ok(v):
        if v in ENCODER_TARGETS:
            return True
        if not is_wheel_target(v):
            return False
        kind, c = parse_key(v)
        if kind == "out":
            return pair_ok(c)
        if kind == "in":
            return in_ok(c)
        return True

    default_phones = phones if pair_ok(phones) else (n_pairs - 1 if n_pairs > 0 else NO_PAIR)
    base = default_control_room(default_phones)
    if not pair_ok(base["main"]):
        base["main"] = min(valid_pairs) if valid_pairs else (0 if n_pairs > 0 else NO_PAIR)
    if default_phones == NO_PAIR or default_phones == base["main"]:
        base["phones"] = []

    if not isinstance(cr, dict):
        return base

    ver = cr.get("version", 1)
    if cr and type(ver) is int and ver < 2:
        if not cr.get("speaker_b"):
            cr["main_b"] = NO_PAIR
        cr["version"] = CR_VERSION

    one = cr.get("phones")
    if pair_ok(one):
        # Up to version 2 there was one Phones pair, and Talkback went to talkback_dests
        # alone. Nothing on screen could change that list: it held the device's own phones
        # pair, also after another pair was chosen as Phones. Neither is a further output.
        cr["phones"] = [one]
        if pairs_ok(cr.get("talkback_dests")):
            cr["talkback_dests"] = [p for p in cr["talkback_dests"] if p not in (one, phones)]

    valid = {
        "main": lambda v: (type(v) is int and v == NO_PAIR) or pair_ok(v),
        "main_b": lambda v: (type(v) is int and v == NO_PAIR) or pair_ok(v),
        "phones": lambda v: pairs_ok(v) and len(v) <= MAX_PHONES,
        "talkback_src": lambda v: (type(v) is int and v == NO_PAIR) or in_ok(v),
        "ext_src": ext_ok,
        "talkback_dests": pairs_ok,
        "dim_db": cut,
        "talkback_dim_db": cut,
        "talkback_gain": gain_ok,
        "recall_db": gain_ok,
        "encoder": encoder_ok,
    }
    for k, default in base.items():
        if k not in cr or not valid.get(k, lambda v, d=default: isinstance(v, type(d)))(cr[k]):
            cr[k] = list(default) if isinstance(default, list) else default

    # Reject overlaps between main, main_b and phones.
    main = cr["main"]
    if main != NO_PAIR and cr["main_b"] == main:
        cr["main_b"] = NO_PAIR
        cr["speaker_b"] = False
    if cr["main_b"] == NO_PAIR or main == NO_PAIR:
        cr["speaker_b"] = False
    reserved = {p for p in (main, cr["main_b"]) if p != NO_PAIR}
    dedup_phones = []
    for p in cr["phones"]:
        if p not in reserved and p not in dedup_phones:
            dedup_phones.append(p)
    cr["phones"] = dedup_phones[:MAX_PHONES]

    dedup_dests = []
    for p in cr["talkback_dests"]:
        if p not in dedup_dests:
            dedup_dests.append(p)
    cr["talkback_dests"] = dedup_dests

    cr["version"] = CR_VERSION
    return cr


upgrade_settings = sanitize


def load(st, phones, dev=None, max_in=None, max_pairs=None):
    """The control room of a state just read from disk: completed and sanitized against types,
    ranges, overlaps and optional device channel limits, with Talkback off (Talkback never
    survives a restart)."""
    if not isinstance(st.get("control_room"), dict):
        st["control_room"] = {}
    cr = sanitize(st["control_room"], phones=phones, dev=dev, max_in=max_in, max_pairs=max_pairs)
    cr["talkback"] = False
    st["control_room"] = cr
    return cr


def has_speaker_b(st):
    """Whether a Speaker B pair other than Main Out is assigned."""
    cr = control_room(st)
    return (0 <= cr["main"] < N_PAIRS and 0 <= cr["main_b"] < N_PAIRS
            and cr["main_b"] != cr["main"])


def toggle(st, key):
    cr = control_room(st)
    if key == "speaker_b" and not has_speaker_b(st):
        return cr[key]
    if key in ("dim", "mono", "ext_in") and cr["main"] == NO_PAIR:
        return cr[key]
    cr[key] = not cr[key]
    return cr[key]


def encoder_target(st, target):
    """The encoder target an ARC key stands for. With fewer than two Phones pairs the second
    Phones key is another first one: either selects the one pair, and both light up. A fader's
    key stands for its strip (see fader_key)."""
    if target not in ENCODER_TARGETS:
        return fader_key(st, target)
    return "phones" if target == "phones2" and len(control_room(st)["phones"]) < 2 else target


def fader_key(st, key):
    """The key of the strip that has the fader key ("in:3", "play:0", "out:2") names: of a
    stereo pair's right channel, the pair's. None if key is no fader at all."""
    try:
        kind, c = parse_key(key)
    except (AttributeError, ValueError):
        return None
    if kind == "out":
        return key if 0 <= c < N_PAIRS else None
    if kind not in ("in", "play") or not 0 <= c < (N_IN if kind == "in" else N_SRC - N_IN):
        return None
    return strip_key(kind, c - 1) if c % 2 and st["stereo"][kind][c // 2] else key


def is_wheel_target(v):
    """Whether v can be cr["encoder"]."""
    if v in ENCODER_TARGETS:
        return True
    try:
        kind, c = parse_key(v)
    except (AttributeError, ValueError):
        return False
    return (kind == "out" and 0 <= c < N_PAIRS) or (kind == "in" and 0 <= c < N_IN) or (
        kind == "play" and 0 <= c < N_SRC - N_IN)


def encoder_pair(st):
    """The output pair the ARC encoder turns while it is on Main Out or a Phones pair: Main
    Out, or the first or second Phones pair (Main Out if there is none)."""
    cr = control_room(st)
    if cr["encoder"] not in ENCODER_TARGETS:
        return cr["main"]
    i = ENCODER_TARGETS.index(encoder_target(st, cr["encoder"])) - 1
    return cr["phones"][i] if 0 <= i < len(cr["phones"]) else cr["main"]


def encoder_key(st):
    """The key of the fader the ARC encoder turns: an output master (Main Out, a Phones pair),
    or any fader a key pointed it at. None while it is on Main Out and none is assigned."""
    cr = control_room(st)
    if cr["encoder"] not in ENCODER_TARGETS:
        key = fader_key(st, cr["encoder"])
        if key is not None:
            return key
    pair = encoder_pair(st)
    return None if pair == NO_PAIR else strip_key("out", pair)


def step_volume(st, clicks):
    """Turn the encoder by clicks (+ = up). Returns the key of the fader changed and its new
    level (dB). An input's or a playback channel's fader is its level in the submix that is
    selected, as on screen."""
    key = encoder_key(st)
    if key is None:                 # no Main Out assigned
        return None, NEG_INF
    cur = get_strip_db(st, key)
    cur = FADER_MIN_DB if cur == NEG_INF else cur
    new = min(FADER_MAX_DB, cur + clicks * ENCODER_STEP_DB)
    set_strip_db(st, key, NEG_INF if new <= FADER_MIN_DB else new)
    return key, get_strip_db(st, key)


def talkback_linear_gain(cr):
    """Linear per-side gain for the mono talkback mic fed to both L and R of a stereo output.
    Applies constant-power pan compensation (-3.01 dB per side at 0.0 dB talkback_gain)."""
    gain_db = cr.get("talkback_gain", 0.0)
    if not is_num(gain_db) or gain_db < FADER_MIN_DB:
        return 0.0
    return db2lin(min(FADER_MAX_DB, gain_db)) * TALKBACK_PAN_LAW


def apply(st, gains, out_gains, talkback=True, cue=None):
    """Fold the control room switches into gains[out * N_SRC + src] and out_gains, in place.

    talkback=False leaves Talkback out, for the copy saved to disk. cue is the output pair
    whose submix plays on Main Out instead of its own (TotalMix's Cue), or None; it is never
    saved, so the window passes it."""
    cr = control_room(st)
    main = cr["main"]
    has_main = 0 <= main < N_PAIRS
    ml, mr = 2 * main, 2 * main + 1

    def row(o):
        return range(o * N_SRC, (o + 1) * N_SRC)

    if has_main and cue is not None and cue != main:
        for o, oc in ((ml, 2 * cue), (mr, 2 * cue + 1)):
            gains[o * N_SRC:(o + 1) * N_SRC] = gains[oc * N_SRC:(oc + 1) * N_SRC]

    if has_main and cr["ext_in"]:
        for o in (ml, mr):
            for i in row(o):
                gains[i] = 0.0
        src = min(cr["ext_src"], N_IN - 2)
        gains[ml * N_SRC + src] = 1.0
        gains[mr * N_SRC + src + 1] = 1.0

    if has_main and cr["mono"]:
        for il, ir in zip(row(ml), row(mr)):
            gains[il] = gains[ir] = 0.5 * (gains[il] + gains[ir])

    # Speaker B, as in TotalMix: the Main Out mix plays on either Main Out or the Speaker B
    # pair, and the other one is silent.
    active = main
    if has_main and has_speaker_b(st):
        b = cr["main_b"]
        on = cr["speaker_b"]
        for o, ob in ((ml, 2 * b), (mr, 2 * b + 1)):
            for i, ib in zip(row(o), row(ob)):
                gains[ib] = gains[i] if on else 0.0
                if on:
                    gains[i] = 0.0
        if on:
            out_gains[2 * b] = out_gains[ml]
            out_gains[2 * b + 1] = out_gains[mr]
            out_gains[ml] = out_gains[mr] = 0.0
            active = b
        else:
            out_gains[2 * b] = out_gains[2 * b + 1] = 0.0

    if has_main and cr["dim"]:
        f = db2lin(cr["dim_db"])
        out_gains[2 * active] *= f
        out_gains[2 * active + 1] *= f

    if talkback and cr["talkback"] and cr["talkback_src"] >= 0:
        f = db2lin(cr["talkback_dim_db"])
        src = min(cr["talkback_src"], N_IN - 1)
        tb_gain = talkback_linear_gain(cr)
        dests = set()
        for p in (*cr["phones"], *cr["talkback_dests"]):
            dests.add(active if (has_main and p == main) else p)
        for p in dests:
            for o in (2 * p, 2 * p + 1):
                for i in row(o):
                    gains[i] *= f
                gains[o * N_SRC + src] = tb_gain
    return gains, out_gains


def _atten_fx(db, delta_db):
    if db is None or db <= FX_MIN_DB:
        return None
    v = min(0.0, db + delta_db)
    return None if v <= FX_MIN_DB else round(v, 2)


def fx_return_gains(st, fx_ret, cue=None, talkback=True):
    """Effective per-output FX return levels (dB or None) after Cue, External In, output mutes,
    Speaker B routing and Talkback Dim. Does not mutate st or fx_ret."""
    n_out = len(fx_ret)
    n_pairs = n_out // 2
    eff = [None if (v is None or not is_num(v) or v <= FX_MIN_DB) else min(0.0, float(v))
           for v in fx_ret]
    raw_cr = st.get("control_room") if isinstance(st, dict) else None
    cr = {**default_control_room(), **raw_cr} if isinstance(raw_cr, dict) else default_control_room()
    main = cr["main"]
    has_main = 0 <= main < n_pairs
    ml, mr = 2 * main, 2 * main + 1

    if has_main and cue is not None and 0 <= cue < n_pairs and cue != main:
        eff[ml], eff[mr] = eff[2 * cue], eff[2 * cue + 1]

    if has_main and cr["ext_in"]:
        eff[ml] = eff[mr] = None

    outs = st.get("out") if isinstance(st, dict) else None
    if isinstance(outs, list):
        for p in range(min(n_pairs, len(outs))):
            if isinstance(outs[p], dict) and outs[p].get("mute"):
                eff[2 * p] = eff[2 * p + 1] = None

    active = main
    main_b = cr["main_b"]
    if has_main and 0 <= main_b < n_pairs and main_b != main:
        if cr["speaker_b"]:
            eff[2 * main_b], eff[2 * main_b + 1] = eff[ml], eff[mr]
            eff[ml] = eff[mr] = None
            active = main_b
        else:
            eff[2 * main_b] = eff[2 * main_b + 1] = None

    if talkback and cr["talkback"] and cr.get("talkback_src", 0) >= 0:
        dim_db = cr["talkback_dim_db"]
        dests = set()
        for p in (*cr["phones"], *cr["talkback_dests"]):
            dests.add(active if (has_main and p == main) else p)
        for p in dests:
            if 0 <= p < n_pairs:
                eff[2 * p] = _atten_fx(eff[2 * p], dim_db)
                eff[2 * p + 1] = _atten_fx(eff[2 * p + 1], dim_db)

    return eff
