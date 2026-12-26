"""Reactive Qt 6.12 state store and 60 fps meter bridge for the LinuxFace Mixer QML frontend.

Uses PySide6.QtQmlFeatures (@auto_properties, @computed, @watch) so QML bindings track
mixer, control room, DSP, hardware, and UI state without legacy manual Q_PROPERTY boilerplate.
"""
import collections
import copy
import inspect
import json
import math
import os
import re
import threading
import time
from array import array
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Qt, Signal, Slot
from PySide6.QtQmlFeatures import Change, auto_properties, computed, watch

from . import (
    __version__,
    arc,
    config,
    control_room,
    devices,
    engine as engine_mod,
    fx as fxmod,
    gpu,
    hardware,
    mackie,
    model,
    osc_remote,
    presets as presets_mod,
    sinks,
    theme,
    tray,
)
from .control_panel import ArcLink
from .remote_link import RemoteLink
from .settings_panel import desktop_audio_status, hw_words

_METER_INTERVAL_MS = 16
_ENGINE_POLL_MS = 500
_HW_POLL_MS = 1500
_SAVE_DEBOUNCE_MS = 400
_TOAST_CLEAR_MS = 3500
_FX_KEYS_ALLOWED = (
    "reverb", "echo",
)
_INSPECTOR_TABS = ("channel", "eq", "dyn", "room", "fx")
_DRAWER_TABS = ("channel", "eq", "dyn", "room", "fx")
_VIEW_MODES = ("mixer", "matrix", "roomeq", "analyzer")
_BANK_FILTERS = ("all", "in", "play", "out")
_SETTINGS_TABS = ("interface", "control", "desktop", "view", "remote", "files", "about")
_CR_BOOL_KEYS = ("dim", "mono", "speaker_b", "talkback", "ext_in")
_CR_INT_KEYS = ("main", "main_b", "talkback_src", "ext_src")
_CR_FLOAT_KEYS = ("dim_db", "recall_db", "talkback_dim_db", "talkback_gain")


def _safe_float(val, default=0.0):
    if val is None or val == model.NEG_INF:
        return float(default)
    try:
        f = float(val)
    except (TypeError, ValueError):
        return float(default)
    return f if math.isfinite(f) else float(default)


def _strip_db_json(val):
    if val is None or val == model.NEG_INF:
        return model.FADER_MIN_DB
    return round(_safe_float(val, model.FADER_MIN_DB), 2)


def _is_db_off(val):
    if val is None or val == model.NEG_INF:
        return True
    try:
        f = float(val)
    except (TypeError, ValueError):
        return True
    return (not math.isfinite(f)) or f < model.FADER_MIN_DB


def _parse_pw_card_profiles(pactl_cards_out, card_name):
    """Return ordered list of non-pro, non-off available PipeWire profiles for card_name."""
    if not pactl_cards_out or not card_name:
        return []
    profiles = []
    for block in pactl_cards_out.split("\nCard #"):
        m = re.search(r"Name:\s*(alsa_card\.\S+)", block)
        if not m or m.group(1) != card_name:
            continue
        in_profiles = False
        for line in block.splitlines():
            stripped = line.strip()
            if stripped.startswith("Profiles:"):
                in_profiles = True
                continue
            if in_profiles:
                if stripped.startswith(("Active Profile:", "Ports:")):
                    break
                if "available: no" in stripped.lower():
                    continue
                pm = re.match(r"^([A-Za-z0-9_+:.@-]+):\s", stripped)
                if not pm:
                    continue
                pname = pm.group(1)
                if pname in ("pro-audio", "off"):
                    continue
                profiles.append(pname)
        break
    profiles.sort(key=lambda p: (0 if "+" in p else 1 if p.startswith("output:") else 2, p))
    return profiles


def _query_non_pro_profiles(card_name):
    if not card_name:
        return []
    out, err = hardware.run(["pactl", "list", "cards"], timeout=3)
    if err or not out:
        return []
    return _parse_pw_card_profiles(out, card_name)


def _endpoint_channels_set(layout, pairs):
    if layout == sinks.NO_OUTPUT:
        return set()
    if layout == "mono":
        return {int(p) for p in pairs}
    out = set()
    for p in pairs:
        pi = int(p)
        out.add(pi)
        out.add(pi + 1)
    return out


class MackieBridge(QObject):
    """Headless Mackie Control virtual ALSA MIDI bridge without QWidget dependencies."""

    _ACTIVE_POLL_MS = 10
    _IDLE_POLL_MS = 100
    _IDLE_AFTER_TICKS = 20
    _CALLBACK_QUEUE_MAX = 512

    statusChanged = Signal(str)
    focusChanged = Signal(str)
    _midiReady = Signal()

    def __init__(self, hardware_values, move_hardware, parent=None):
        super().__init__(parent)
        self.hardware_values = hardware_values
        self.move_hardware = move_hardware
        self.router = mackie.FocusRouter()
        self.midi_errors = (RuntimeError, OSError)
        self.ports = {}
        self.sent_hardware = {}
        self.pending_daw = {}
        self.hardware_binding = {}
        self.blocked_hardware = set()
        self.moving_hardware = False
        self._last_hw_values = None
        self._idle_ticks = 0
        self._callback_ports = set()
        self._cb_lock = threading.Lock()
        self._cb_queue = collections.deque(maxlen=self._CALLBACK_QUEUE_MAX)
        self._midiReady.connect(self._drain_callbacks, Qt.QueuedConnection)
        self._timer = QTimer(self, interval=self._IDLE_POLL_MS, timeout=self.poll)
        self.status = "Off"

    def _set_status(self, text):
        self.status = str(text)
        self.statusChanged.emit(self.status)

    @property
    def active(self):
        return bool(self.ports)

    def mark_dirty(self):
        self._last_hw_values = None
        if self._timer.isActive():
            self._set_active_pace()

    def _set_active_pace(self):
        self._idle_ticks = 0
        if self._timer.interval() != self._ACTIVE_POLL_MS:
            self._timer.setInterval(self._ACTIVE_POLL_MS)

    def _update_poll_pace(self, active):
        if active:
            self._set_active_pace()
        else:
            self._idle_ticks += 1
            if self._idle_ticks >= self._IDLE_AFTER_TICKS and self._timer.interval() != self._IDLE_POLL_MS:
                self._timer.setInterval(self._IDLE_POLL_MS)

    def _on_midi_callback(self, event, port_name):
        if not event:
            return
        message, _delta = event
        with self._cb_lock:
            was_empty = not self._cb_queue
            self._cb_queue.append((port_name, list(message)))
        if was_empty:
            try:
                self._midiReady.emit()
            except RuntimeError:
                pass

    def _drain_callbacks(self):
        had_midi = False
        while True:
            with self._cb_lock:
                if not self._cb_queue:
                    break
                name, message = self._cb_queue.popleft()
            if name not in self.ports:
                continue
            had_midi = True
            if name == "surface_in":
                self.surface_message(message)
            else:
                self.daw_message(message)
        if had_midi:
            self._set_active_pace()

    def start(self):
        if self.ports:
            return True
        try:
            import rtmidi
        except ImportError:
            self._set_status("Install python-rtmidi to enable controller sharing.")
            return False
        self.midi_errors = (rtmidi.RtMidiError, RuntimeError, OSError)
        try:
            for name, cls in (
                ("surface_in", rtmidi.MidiIn),
                ("surface_out", rtmidi.MidiOut),
                ("daw_in", rtmidi.MidiIn),
                ("daw_out", rtmidi.MidiOut),
            ):
                port = cls(rtmidi.API_LINUX_ALSA, f"Openface Mackie {os.getpid()}")
                self.ports[name] = port
                if isinstance(port, rtmidi.MidiIn):
                    port.ignore_types(sysex=False, timing=False, active_sense=False)
                port.open_virtual_port("Openface " + name.replace("_", " "))
                if isinstance(port, rtmidi.MidiIn) and hasattr(port, "set_callback"):
                    port.set_callback(self._on_midi_callback, data=name)
                    self._callback_ports.add(name)
        except (rtmidi.RtMidiError, OSError) as exc:
            self.stop()
            self._set_status(f"MIDI ports could not be opened: {exc}")
            return False
        self._idle_ticks = 0
        self._timer.setInterval(self._IDLE_POLL_MS)
        self._timer.start()
        self._set_status("Ports open; connect a surface and DAW.")
        self.sync_hardware(force=True)
        return True

    def stop(self):
        self._timer.stop()
        error = None
        if self.router.focus == "daw" and "daw_out" in self.ports:
            for note in self.router.held:
                try:
                    self.ports["daw_out"].send_message([0x90, note, 0])
                except self.midi_errors as exc:
                    error = f"Could not release DAW button: {exc}"
        for name, port in list(self.ports.items()):
            if name in self._callback_ports and hasattr(port, "cancel_callback"):
                try:
                    port.cancel_callback()
                except self.midi_errors:
                    pass
            try:
                port.delete()
            except Exception:
                pass
        self.ports.clear()
        self._callback_ports.clear()
        with self._cb_lock:
            self._cb_queue.clear()
        self.router = mackie.FocusRouter()
        self.sent_hardware.clear()
        self.pending_daw.clear()
        self.hardware_binding.clear()
        self.blocked_hardware.clear()
        self._last_hw_values = None
        self._idle_ticks = 0
        self.focusChanged.emit("hardware")
        self._set_status(error or "Off")

    def set_focus(self, wanted):
        target = "daw" if wanted == "daw" else "hardware"
        if not self.router.set_focus(target):
            self._set_status("Release all surface buttons and faders before switching focus.")
            return False
        self.sent_hardware.clear()
        self.pending_daw.clear()
        self.hardware_binding.clear()
        self.blocked_hardware.clear()
        self._last_hw_values = None
        self.focusChanged.emit(target)
        if target == "hardware":
            self._set_status("Hardware focus; playback sends follow the selected submix.")
            self.sync_hardware(force=True)
        else:
            self._set_status("DAW focus; faders wait for current DAW feedback before pickup.")
        return True

    def send(self, port, message):
        try:
            self.ports[port].send_message(message)
            return True
        except self.midi_errors as exc:
            self.stop()
            self._set_status(f"MIDI send failed: {exc}")
            return False

    def _sync_if_dirty(self):
        if not self.ports or self.router.focus != "hardware":
            return False
        values = list(self.hardware_values()[:mackie.FADER_COUNT])
        if values == self._last_hw_values:
            return False
        self.sync_hardware(force=False, values=values)
        return True

    def sync_hardware(self, force=False, values=None):
        if not self.ports or self.router.focus != "hardware":
            return
        if values is None:
            values = list(self.hardware_values()[:mackie.FADER_COUNT])
        if not force and values == self._last_hw_values:
            return
        self._last_hw_values = list(values)
        for channel in set(self.router.target) - set(range(len(values))):
            self.router.target.pop(channel)
            self.router.previous.pop(channel, None)
            self.router.picked_up.discard(channel)
            self.sent_hardware.pop(channel, None)
            self.hardware_binding.pop(channel, None)
            if 0x68 + channel in self.router.held:
                self.blocked_hardware.add(channel)
        for channel, (binding, db) in enumerate(values):
            if self.hardware_binding.get(channel) != binding:
                self.hardware_binding[channel] = binding
                self.router.target.pop(channel, None)
                self.router.previous.pop(channel, None)
                self.router.picked_up.discard(channel)
                self.sent_hardware.pop(channel, None)
                if 0x68 + channel in self.router.held:
                    self.blocked_hardware.add(channel)
            if channel in self.blocked_hardware:
                continue
            message = mackie.fader_message(channel, db)
            _, value = mackie.fader_position(message)
            self.router.set_target(channel, value, keep_pickup=self.moving_hardware)
            if 0x68 + channel in self.router.held:
                continue
            if force or self.sent_hardware.get(channel) != value:
                if not self.send("surface_out", message):
                    return
                self.sent_hardware[channel] = value

    def poll(self):
        had_midi = False
        for name in ("surface_in", "daw_in"):
            if name in self._callback_ports:
                continue
            for _ in range(256):
                if name not in self.ports:
                    return
                try:
                    item = self.ports[name].get_message()
                except self.midi_errors as exc:
                    self.stop()
                    self._set_status(f"MIDI receive failed: {exc}")
                    return
                if item is None:
                    break
                had_midi = True
                message, _delta = item
                if name == "surface_in":
                    self.surface_message(message)
                else:
                    self.daw_message(message)
        changed = False
        if not had_midi and self.ports and self.router.focus == "hardware":
            changed = self._sync_if_dirty()
        self._update_poll_pace(had_midi or changed)

    def surface_message(self, message):
        event = self.router.note(message)
        fader = mackie.fader_position(message)
        if self.router.focus == "daw":
            if (
                fader is None
                or (
                    self.router.accept_fader(*fader)
                    and abs(fader[1] - self.router.target[fader[0]]) > 1
                )
            ):
                self.send("daw_out", message)
            if event is not None and not event[1] and 0x68 <= event[0] <= 0x70:
                pending = self.pending_daw.pop(event[0] - 0x68, None)
                if pending is not None and self.ports:
                    self.send("surface_out", pending)
            return
        if event is not None and not event[1] and 0x68 <= event[0] < 0x70:
            self.blocked_hardware.discard(event[0] - 0x68)
            self.sync_hardware(force=True)
        if fader is not None:
            self._sync_if_dirty()
        if (
            fader is not None
            and self.router.accept_fader(*fader)
            and abs(fader[1] - self.router.target[fader[0]]) > 1
        ):
            ch = fader[0]
            self.moving_hardware = True
            try:
                self.move_hardware(ch, mackie.decode_fader(message)[1])
                after = list(self.hardware_values()[:mackie.FADER_COUNT])
                self._last_hw_values = after
                if ch < len(after) and self.hardware_binding.get(ch) == after[ch][0]:
                    msg = mackie.fader_message(ch, after[ch][1])
                    _, value = mackie.fader_position(msg)
                    self.router.set_target(ch, value, keep_pickup=True)
                    if 0x68 + ch not in self.router.held and self.sent_hardware.get(ch) != value:
                        if self.send("surface_out", msg):
                            self.sent_hardware[ch] = value
            finally:
                self.moving_hardware = False

    def daw_message(self, message):
        if self.router.focus != "daw":
            return
        fader = mackie.fader_position(message)
        if fader is not None:
            channel, value = fader
            previous = self.router.previous.get(channel)
            keep = previous is not None and abs(previous - value) <= mackie.PICKUP_DISTANCE
            self.router.set_target(channel, value, keep_pickup=keep)
            if 0x68 + channel in self.router.held:
                self.pending_daw[channel] = message
                return
        self.send("surface_out", message)


def _reason(exc):
    return getattr(exc, "strerror", None) or str(exc)


def _sanitize_for_qml(obj):
    if obj is None or isinstance(obj, (bool, int, str)):
        return obj
    if isinstance(obj, float):
        if math.isnan(obj):
            return 0.0
        if math.isinf(obj):
            return model.FADER_MAX_DB if obj > 0 else model.FADER_MIN_DB
        return obj
    if isinstance(obj, (list, tuple)):
        return [_sanitize_for_qml(x) for x in obj]
    if isinstance(obj, dict):
        return {str(k): _sanitize_for_qml(v) for k, v in obj.items()}
    return str(obj)


class MeterBridge(QObject):
    """High-rate 60 fps peak/RMS/over distributor with zero QML property thrashing.

    Canvas items register lightweight Python callables via register_listener(cb) and receive
    (src_peak, out_peak, src_rms, out_rms, src_over, out_over) directly on each tick.
    """

    peaksUpdated = Signal()

    def __init__(self, engine=None, parent=None):
        super().__init__(parent)
        self._engine = engine
        self._listeners = []
        self._visible_flags = {"main": False, "mini": False, "analyzer": False, "remote": False}
        self._last_peaks = (None,) * 6
        self._timer = QTimer(self)
        self._timer.setInterval(_METER_INTERVAL_MS)
        self._timer.timeout.connect(self._tick)

    def set_engine(self, engine):
        self._engine = engine

    def register_listener(self, cb):
        if callable(cb) and cb not in self._listeners:
            self._listeners.append(cb)

    def unregister_listener(self, cb):
        if cb in self._listeners:
            self._listeners.remove(cb)

    def is_active(self):
        return self._timer.isActive()

    def last_peaks(self):
        return self._last_peaks

    def set_visibility(self, main=None, mini=None, analyzer=None, remote=None):
        if main is not None:
            self._visible_flags["main"] = bool(main)
        if mini is not None:
            self._visible_flags["mini"] = bool(mini)
        if analyzer is not None:
            self._visible_flags["analyzer"] = bool(analyzer)
        if remote is not None:
            self._visible_flags["remote"] = bool(remote)
        self._update_timer()

    def start(self):
        self._visible_flags["main"] = True
        self._update_timer()

    def stop(self):
        for k in self._visible_flags:
            self._visible_flags[k] = False
        self._timer.stop()

    def _update_timer(self):
        want = any(self._visible_flags.values()) and self._engine is not None
        if want and not self._timer.isActive():
            self._timer.start()
        elif not want and self._timer.isActive():
            self._timer.stop()

    def _dispatch(self, peaks):
        self._last_peaks = peaks
        for cb in tuple(self._listeners):
            try:
                cb(*peaks)
            except Exception:
                pass
        self.peaksUpdated.emit()

    def _tick(self):
        if self._engine is None:
            return
        try:
            got = self._engine.read_peaks()
        except Exception:
            return
        if not got or got[0] is None:
            return
        self._dispatch(got)

    def reset_peaks(self):
        zeros_src = array("f", [0.0]) * model.N_SRC
        zeros_out = array("f", [0.0]) * model.N_OUT
        self._dispatch((zeros_src, zeros_out, zeros_src, zeros_out, zeros_src, zeros_out))

    def inject_demo_peaks(self, src, out, rms_src=None, rms_out=None, over_src=None, over_out=None):
        """Inject synthetic peak/RMS/over arrays for offline visual QA screenshots."""
        def _pad(seq, size):
            arr = array("f", [0.0]) * size
            if seq is not None:
                for i, v in enumerate(seq):
                    if i >= size:
                        break
                    arr[i] = max(0.0, float(v))
            return arr

        p_src = _pad(src, model.N_SRC)
        p_out = _pad(out, model.N_OUT)
        r_src = _pad(rms_src if rms_src is not None else [v * 0.72 for v in p_src], model.N_SRC)
        r_out = _pad(rms_out if rms_out is not None else [v * 0.72 for v in p_out], model.N_OUT)
        o_src = _pad(over_src, model.N_SRC)
        o_out = _pad(over_out, model.N_OUT)
        self._dispatch((p_src, p_out, r_src, r_out, o_src, o_out))


@auto_properties
class StripObject(QObject):
    """Persistent reactive strip model item so QML delegates survive mid-drag updates."""

    def __init__(self, data=None, parent=None):
        super().__init__(parent)
        self.key = ""
        self.kind = "in"
        self.index = 0
        self.channels = []
        self.meterIndices = []
        self.name = ""
        self.standardName = ""
        self.customName = ""
        self.group = ""
        self.stereo = False
        self.canStereo = False
        self.db = 0.0
        self.dbText = "0.0"
        self.pos = 0.0
        self.off = False
        self.pan = 0.0
        self.width = 1.0
        self.mute = False
        self.solo = False
        self.groupMuted = False
        self.faderGroup = 0
        self.soloGroup = 0
        self.muteGroup = 0
        self.color = ""
        self.icon = ""
        self.hidden = False
        self.selected = False
        self.focused = False
        self.submixPair = 0
        self.mirror = False
        self.mirrorSrc = -1
        self.isMain = False
        self.isSpeakerB = False
        self.isPhones = False
        self.isCue = False
        self.eqOn = False
        self.dynOn = False
        self.roomOn = False
        self.fxSendDb = -65.0
        self.fxSendOff = True
        self.hasSettings = False
        self.settingsActive = False
        self.hw = {}
        self._data = {}
        if data:
            self.update_from(data)

    def update_from(self, data):
        self._data = dict(data)
        for field_name, val in data.items():
            if not hasattr(self, field_name):
                continue
            cur = getattr(self, field_name)
            if cur != val:
                setattr(self, field_name, val)

    def to_dict(self):
        return dict(self._data)

    def __getitem__(self, key):
        return getattr(self, key)

    def get(self, key, default=None):
        return getattr(self, key, default)


@auto_properties
class MixerStore(QObject):
    """Reactive store backing LinuxFace Mixer Qt 6.12 QML views."""

    deviceSwitchRequested = Signal(str)
    peaksResetRequested = Signal()
    showMainRequested = Signal()
    _sysAudioReady = Signal(object)

    def __init__(self, dev=None, parent=None, stub_engine=False):
        super().__init__(parent)
        self._initializing = True
        self._stub_engine = bool(stub_engine)
        self._apply_theme_defaults = True
        self._shut_down = False

        if dev is None:
            saved_key = config.load_device_choice()
            dev = devices.detect(saved_key) if not self._stub_engine else (
                devices.DEVICES.get(saved_key) or devices.DEFAULT
            )
        self._dev = dev
        self._engine = None if self._stub_engine else engine_mod.Engine(dev)
        self._hw = hardware.Hardware(getattr(dev, "alsa_card", None) or getattr(dev, "usb_card", None))
        self._hw_async = None if self._stub_engine else hardware.AsyncRunner(maxsize=8, name="ofm-qml-hw")
        self._state_saver = None if self._stub_engine else config.AsyncStateSaver()
        self._meter_bridge = MeterBridge(self._engine, self)
        self._arc = None
        self._remote = None
        self._mackie_bridge = None
        self._osc_batching = False
        self._osc_batch_dirty = False
        self._osc_batch_selected = None
        self._talkback_pressed = None
        self._sync_status_text = ""
        self._pw_prev_profile = None
        self._pw_fallback_profile = None
        self._engine_due = 0.0
        self._restart_attempts = 0
        self._sysAudioReady.connect(self._on_sys_audio_ready, Qt.QueuedConnection)

        self._had_saved_state = config.state_file(dev).exists()
        self._st, self._load_problem = config.load_state(dev)
        if dev.key == "ucx2" and not self._had_saved_state and isinstance(self._st.get("hw"), dict):
            self._st["hw"]["hw_edited"] = False
        if dev.family == "hdspe" and isinstance(self._st.get("hw"), dict):
            self._hw.exact = self._st["hw"].get("card")

        self._presets = presets_mod.PresetBank(config.presets_file(dev))
        self._engine_status = None
        self._engine_up = False
        self._hw_active = False
        self._hw_seen = False
        self._last_telemetry = None
        self._mode = 1
        self._mix_clipboard = None
        self._fx_clipboard = None
        self._global_mutes = None
        self._global_solos = None
        self._last_meter_prefs = config.load_meter_prefs()
        self._ui_raw = config.load_ui()
        self._arc_keys = arc.assignment(self._ui_raw.get("arc_keys"))
        self._meter_mode = int(
            self._ui_raw.get(
                "meter_mode",
                engine_mod.METER_IN_POST_FX | engine_mod.METER_OUT_PRE_FADER,
            )
        ) & 0x3
        self._panel_prefs_state = {
            **{k: bool(v) for k, v in theme.current().default_panels.items()},
            **config.load_panel_prefs(self._ui_raw),
        }

        initial_theme = config.load_theme()
        theme.set_theme(initial_theme)
        initial_scale = float(config.load_ui_scale())
        theme.set_scale(initial_scale)

        cr = control_room.control_room(self._st, dev.phones_pair(1))
        initial_selected = int(self._st.get("selected", dev.phones_pair(1)))
        initial_phones_pair = int(cr["phones"][0]) if cr.get("phones") else int(dev.phones_pair(1))
        initial_main_pair = int(cr.get("main", control_room.NO_PAIR))
        raw_main_db = (
            model.get_strip_db(self._st, model.strip_key("out", initial_main_pair))
            if initial_main_pair >= 0 else model.NEG_INF
        )
        raw_phones_db = (
            model.get_strip_db(self._st, model.strip_key("out", initial_phones_pair))
            if initial_phones_pair >= 0 else model.NEG_INF
        )
        initial_main_db = _strip_db_json(raw_main_db)
        initial_phones_db = _strip_db_json(raw_phones_db)
        initial_active_slot = self._st.get("active_slot")
        if not isinstance(initial_active_slot, int) or initial_active_slot < 0:
            initial_active_slot = -1

        # Reactive properties (assigned directly in __init__ for @auto_properties)
        self.themeKey = str(initial_theme)
        self.uiScale = float(initial_scale)
        self.viewMode = "matrix" if self._st.get("tab") == 1 else "mixer"
        self.bankFilter = "all"
        self.searchQuery = ""
        self.selectedSubmix = initial_selected
        self.focusedKey = "in:0"
        self.inspectorOpen = bool(self._panel_prefs_state.get("inspector", False))
        self.inspectorTab = "channel"
        self.drawerKey = ""
        self.drawerTab = "eq"
        self.settingsOpen = False
        self.settingsTab = "interface"
        self.miniMixerOpen = False
        self.storeArmed = False
        self.activeSlot = int(initial_active_slot)
        self.trimOn = bool(self._st.get("trim", False))
        self.cuePair = -1
        self.dimOn = bool(cr.get("dim", False))
        self.monoOn = bool(cr.get("mono", False))
        self.speakerBOn = bool(cr.get("speaker_b", False))
        self.talkbackOn = bool(cr.get("talkback", False))
        self.extInOn = bool(cr.get("ext_in", False))
        self.mainMuted = bool(
            initial_main_pair >= 0 and self._st["out"][initial_main_pair]["mute"]
        )
        self.mainDb = float(initial_main_db)
        self.mainOff = bool(_is_db_off(raw_main_db))
        self.phonesDb = float(initial_phones_db)
        self.phonesOff = bool(_is_db_off(raw_phones_db))
        self.mainPair = initial_main_pair
        self.phonesPair = initial_phones_pair
        self.speakerBPair = int(cr.get("main_b", control_room.NO_PAIR))
        self.speakerBAvailable = bool(control_room.has_speaker_b(self._st))
        self.inCount = len(dev.channels("in", self._mode))
        self.playCount = len(dev.channels("play", self._mode))
        self.outCount = len(dev.channels("out", self._mode))
        self.mixFileOk = True
        self.lastFileStatus = ""
        self.sampleRate = 48000
        self.clockSource = str(
            self._st.get("hw", {}).get("clock", "internal")
            if isinstance(self._st.get("hw"), dict) else "internal"
        )
        self.dspLoadPct = 0.0
        self.dspVersion = 0
        self.hwState = "offline" if self._stub_engine else "starting"
        self.hwText = "Offline (stub)" if self._stub_engine else "Connecting..."
        self.hwRoutes = 0
        self.maxRoutes = int(dev.max_routes or 0)
        self.engineRunning = False
        self.engineError = ""
        self.deviceKey = str(dev.key)
        self.deviceName = str(dev.name)
        self.deviceShortName = str(dev.name.replace("RME ", ""))
        self.busLabel = str(dev.bus)
        self.appVersion = str(__version__)
        if self._stub_engine:
            self.gpuLabel = "Software raster (stub)"
        else:
            from PySide6.QtGui import QGuiApplication
            self.gpuLabel = (
                str(gpu.gpu_renderer_label())
                if QGuiApplication.instance() is not None
                else "Software raster (no display)"
            )
        self.startInTray = bool(config.load_start_in_tray(self._ui_raw))
        self.autostartEnabled = bool(config.load_autostart())
        self.gpuAccel = bool(config.load_gpu_accel(self._ui_raw))
        self.trayMode = str(tray.mode(self._ui_raw.get("tray")))
        self.customNames = bool(self._st.get("custom_names", True))
        self.meterRms = bool(self._last_meter_prefs["meter_rms"])
        self.peakHold = float(self._last_meter_prefs["peak_hold"])
        self.overSamples = int(self._last_meter_prefs["over_samples"])
        self.meterMode = int(self._meter_mode)
        self.pwRate = 0
        self.pwQuantum = 0
        self.proAudioAvailable = False
        self.proAudio = False
        self._pw_card_name = None
        self.hasWordSingle = bool(
            isinstance(self._st.get("hw"), dict) and "word_single" in self._st["hw"]
        )
        self.hwOptionRows = []
        self.outputPairs = []
        self.inputChannels = []
        self.crMainOut = initial_main_pair
        self.crSpeakerBOut = int(cr.get("main_b", control_room.NO_PAIR))
        self.crPhonesOut = initial_phones_pair
        self.crTalkbackSrc = int(cr.get("talkback_src", control_room.NO_PAIR))
        self.crExtSrc = int(cr.get("ext_src", control_room.NO_PAIR))
        self.crDimDb = float(cr.get("dim_db", -20.0))
        self.crRecallDb = float(cr.get("recall_db", -10.0))
        self.crTalkbackDimDb = float(cr.get("talkback_dim_db", -20.0))
        self.crTalkbackGain = float(cr.get("talkback_gain", 0.0))
        self.desktopAudioLabel = "Stub preview" if self._stub_engine else "Starting..."
        self.desktopAudioState = "muted" if self._stub_engine else "starting"
        self.desktopAudioNoteOut = ""
        self.desktopAudioNoteIn = ""
        rem = osc_remote.remote_settings(self._st)
        self.oscEnabled = bool(rem["enabled"])
        self.oscBindHost = str(rem["bind_host"])
        self.oscPortIn = int(rem["port"])
        self.oscPortOut = int(rem["out_port"])
        self.oscTargetHost = str(rem["host"])
        self.oscStatus = "Off"
        self.oscPeers = 0
        self.mackieEnabled = False
        self.mackieFocus = "hardware"
        self.mackieStatus = "Off"
        self.arcStatus = "Not connected"
        self.layoutSlots = []
        self.toastText = ""
        self.revision = 0

        self.inStrips = []
        self.playStrips = []
        self.outStrips = []
        self.allStrips = []
        self._strip_pool = {}
        self._strip_sigs = {"in": None, "play": None, "out": None}
        self._devices_built = False
        self._matrix_dirty = True
        self.submixList = []
        self.slotsList = []
        self.panelPrefs = dict(self._panel_prefs_state)
        self.themesList = [
            {"key": k, "label": lbl} for k, lbl in theme.theme_list()
        ]
        self.devicesList = []
        self.desktopOutputs = []
        self.desktopInputs = []
        self.matrixRows = []
        self.matrixCols = []
        self.focusedStrip = {}
        self.focusedEq = {}
        self.focusedDyn = {}
        self.focusedRoomEq = {}
        self.focusedFx = {}
        self.reverbUses = {}
        self.globalFx = {}
        self.hwInfo = {}
        self.muteGroupsActive = [False, False, False, False]
        self.soloGroupsActive = [False, False, False, False]
        self.hiddenStrips = []
        self.channelGroups = []

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(_SAVE_DEBOUNCE_MS)
        self._save_timer.timeout.connect(self._debounced_save)

        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.setInterval(_TOAST_CLEAR_MS)
        self._toast_timer.timeout.connect(self.clearToast)

        self._engine_timer = QTimer(self)
        self._engine_timer.setInterval(_ENGINE_POLL_MS)
        self._engine_timer.timeout.connect(self._poll_engine)

        self._hw_timer = QTimer(self)
        self._hw_timer.setInterval(_HW_POLL_MS)
        self._hw_timer.timeout.connect(self._poll_hw)

        self._restart_timer = QTimer(self)
        self._restart_timer.setSingleShot(True)
        self._restart_timer.setInterval(100)
        self._restart_timer.timeout.connect(self._poll_restart_engine)

        self._rebuild_all()
        self._initializing = False

        if not self._stub_engine:
            self._init_live_links()
            self._ensure_engine_running()
            self._refresh_system_audio()
            self._engine_timer.start()
            self._hw_timer.start()
            self._meter_bridge.set_visibility(main=True)

        if self._load_problem == "backup":
            self.showToast("Saved mix could not be read. Loaded backup copy.")
        elif self._load_problem == "reset":
            self.showToast("Saved mix was damaged. Reset missing data to defaults.")

    # ------------------------------------------------------------------ lifecycle & links
    @property
    def dev(self):
        return self._dev

    @property
    def st(self):
        return self._st

    @property
    def engine(self):
        return self._engine

    @property
    def presets(self):
        return self._presets

    @property
    def meter_bridge(self):
        return self._meter_bridge

    def _init_live_links(self):
        try:
            self._arc = ArcLink(self)
            self._arc.key.connect(self._on_arc_key)
            self._arc.encoder.connect(self._on_arc_encoder)
            self._arc.status_changed.connect(self._on_arc_status)
        except Exception:
            self._arc = None
        try:
            self._remote = RemoteLink(
                lambda: osc_remote.snapshot(
                    self._st,
                    self._dev,
                    self._mode,
                    [i for i, s in enumerate(self._presets.slots) if s is not None],
                    self._hw_active,
                ),
                parent=self,
                state_version=lambda: self.revision,
            )
            self._remote.received.connect(self._on_osc_message)
            self._remote.batch_begin.connect(self._on_osc_batch_begin)
            self._remote.batch_end.connect(self._on_osc_batch_end)
            self._remote.status_changed.connect(self._on_osc_status)
            self._meter_bridge.register_listener(self._feed_remote_peaks)
            self._apply_osc_link()
        except Exception:
            self._remote = None
        try:
            self._mackie_bridge = MackieBridge(self._mackie_values, self._mackie_move, self)
            self._mackie_bridge.statusChanged.connect(self._on_mackie_status)
            self._mackie_bridge.focusChanged.connect(self._on_mackie_focus)
        except Exception:
            self._mackie_bridge = None

    def _on_mackie_status(self, text):
        self.mackieStatus = str(text or "Off")
        if self._mackie_bridge is not None and not self._mackie_bridge.active and self.mackieEnabled:
            self.mackieEnabled = False

    def _on_mackie_focus(self, focus):
        self.mackieFocus = "daw" if focus == "daw" else "hardware"

    def _mackie_values(self):
        pair = model.submix_of(self._st, self._st["selected"])
        return [
            ((s.key, pair), self._st["sends"]["play"][s.channels[0]][pair][0])
            for s in self.playStrips[:mackie.FADER_COUNT]
        ]

    def _mackie_move(self, channel, db):
        if not (0 <= channel < len(self.playStrips)):
            return
        strip = self.playStrips[channel]
        clamped = model.fader_db(_safe_float(db, model.FADER_MIN_DB))
        val = None if clamped == model.NEG_INF else round(clamped, 2)
        pair = model.submix_of(self._st, self._st["selected"])
        self._mark_hw_edited()
        for c in strip.channels:
            self._st["sends"]["play"][c][pair][0] = val
        self._push_matrix(include_device=False, fast_key=strip.key)

    def _on_arc_status(self, text):
        self.arcStatus = str(text or "Not connected")
        if text == "connected":
            self._update_arc_leds()

    def _update_arc_leds(self):
        if self._arc is None:
            return
        slot = self._st.get("active_slot")
        if slot is not None and not (0 <= slot < len(self._presets.slots) and self._presets.slots[slot]):
            slot = None
        solo_groups = set()
        sg_map = self._st.get("solo_groups", {})
        for g in range(1, model.N_GROUPS + 1):
            chans = [
                (k, c)
                for sk, grp in sg_map.items()
                if grp == g and model.valid_key(sk)
                for k, idx in [model.parse_key(sk)]
                if k in ("in", "play")
                for c in model.strip_channels(self._st, k, idx)
            ]
            if chans and all(self._st["solo"][k][c] for k, c in chans):
                solo_groups.add(g)
        self._arc.set_leds([arc.key_lit(self._st, a, slot, solo_groups) for a in self._arc_keys])

    def _arc_wheel_name(self):
        key = control_room.encoder_key(self._st)
        if key is None:
            return "Main Out (none assigned)"
        kind, c = model.parse_key(key)
        if kind == "out":
            return self._strip_display_name(key, self._pair_label("out", c))
        is_st = c % 2 == 0 and bool(self._st["stereo"][kind][c // 2])
        return self._strip_display_name(key, self._standard_label(kind, c, pair=is_st))

    def _on_arc_key(self, key, pressed):
        if not (0 <= key < len(self._arc_keys)):
            return
        action = self._arc_keys[key]
        cr = control_room.control_room(self._st)
        if action == "talkback":
            if pressed:
                self._talkback_pressed = (time.monotonic(), not cr["talkback"])
                cr["talkback"] = not cr["talkback"]
            elif self._talkback_pressed:
                t, switched_on = self._talkback_pressed
                self._talkback_pressed = None
                if switched_on and (time.monotonic() - t) > arc.TALKBACK_HOLD_S:
                    cr["talkback"] = False
                else:
                    return
            else:
                return
            self._mark_hw_edited()
            self._push_matrix(include_device=True)
            return
        if not pressed or action == "none":
            return
        kind, _, n = action.partition(":")
        if kind == "snapshot" and n:
            slot = int(n) - 1
            if 0 <= slot < len(self._presets.slots) and self._presets.slots[slot]:
                self.recallSlot(slot)
            return
        if action in ("snapshot_next", "snapshot_prev"):
            slot = arc.step_slot(
                self._presets.slots,
                self._st.get("active_slot"),
                1 if action == "snapshot_next" else -1,
            )
            if slot is not None:
                self.recallSlot(slot)
            return
        if kind == "layout" and n:
            idx = int(n) - 1
            layouts = self._st.get("layouts", [])
            if 0 <= idx < len(layouts) and layouts[idx]:
                self.recallLayoutSlot(idx)
            return
        if kind in ("mute_group", "solo_group") and n:
            self.toggleGroup(kind.split("_")[0], int(n))
            return
        if action == "solo_off":
            for k in ("in", "play"):
                self._st["solo"][k][:] = [False] * len(self._st["solo"][k])
            self._mark_hw_edited()
            self._push_matrix(include_device=True)
            return
        if action in ("mix_next", "mix_prev"):
            pairs = [item["pair"] for item in self.submixList]
            if pairs:
                cur = pairs.index(self.selectedSubmix) if self.selectedSubmix in pairs else 0
                step = 1 if action == "mix_next" else -1
                self.selectSubmix(pairs[(cur + step) % len(pairs)])
            return
        if action == "trim":
            self.setTrim(not self.trimOn)
            self._update_arc_leds()
            return
        if action == "recall":
            self.recallMain()
            return
        if action == "mute_main":
            self.toggleMainMute()
            return
        if action == "show":
            self.showMainRequested.emit()
            return
        fader = arc.wheel_fader(action)
        if action in control_room.ENCODER_TARGETS or fader is not None:
            lit = action != "main" and arc.key_lit(self._st, action, None)
            cr["encoder"] = "main" if lit else (fader or action)
            self.showToast(f"ARC wheel: {self._arc_wheel_name()}")
            self._update_arc_leds()
            self._schedule_save()
            return
        if action in ("dim", "mono", "speaker_b", "ext_in"):
            self._mark_hw_edited()
            control_room.toggle(self._st, action)
            self._push_matrix(include_device=True)

    def _on_arc_encoder(self, clicks):
        key = control_room.encoder_key(self._st)
        if key is None:
            return
        old = model.get_strip_db(self._st, key)
        _key, db = control_room.step_volume(self._st, int(clicks))
        self._mark_hw_edited()
        changed_keys = [key]
        before = {k: model.get_strip_db(self._st, k) for k in model.group_members(self._st, key)}
        followed = model.group_follow(self._st, key, old, db)
        moved = {key: old}
        for k in followed:
            moved[k] = before[k]
            changed_keys.append(k)
        if self.trimOn:
            for k, was in moved.items():
                now = model.get_strip_db(self._st, k)
                model.trim_sends(self._st, k, was, now)
        fast = changed_keys[0] if len(changed_keys) == 1 else None
        self._push_matrix(include_device=False, fast_key=fast)

    def _on_osc_batch_begin(self):
        self._osc_batching = True
        self._osc_batch_dirty = False
        self._osc_batch_selected = None

    def _on_osc_batch_end(self):
        self._osc_batching = False
        if self._osc_batch_dirty:
            self._osc_batch_dirty = False
            sel, self._osc_batch_selected = self._osc_batch_selected, None
            if sel is not None and sel != self.selectedSubmix:
                self._st["selected"] = int(sel)
                self._st["strip_submix"] = {}
                self.selectedSubmix = int(sel)
            self._mark_hw_edited()
            self._push_matrix(include_device=True)

    def _on_osc_message(self, address, args):
        res = osc_remote.apply(self._st, self._dev, self._mode, address, args)
        if res.kind == "changed":
            if self._osc_batching:
                self._osc_batch_dirty = True
                if res.selected is not None:
                    self._osc_batch_selected = res.selected
                return
            if res.selected is not None and res.selected != self.selectedSubmix:
                self._st["selected"] = int(res.selected)
                self._st["strip_submix"] = {}
                self.selectedSubmix = int(res.selected)
            self._mark_hw_edited()
            self._push_matrix(include_device=True)
        elif res.kind == "stereo":
            kind, left, on = res.value
            self.setStripStereo(model.strip_key(kind, left), bool(on))
        elif res.kind == "recall":
            if 0 <= res.value < len(self._presets.slots) and self._presets.slots[res.value]:
                self.recallSlot(res.value)
        elif res.kind == "store":
            self.storeSlot(res.value, "")

    def _feed_remote_peaks(self, src, out, _rms_src, _rms_out, _over_src, _over_out):
        if self._remote is not None and self._remote.wants_levels() and src is not None and out is not None:
            self._remote.add_peaks("in", self._visible_channels("in"), src)
            self._remote.add_peaks("play", self._visible_channels("play"), src[model.N_IN:])
            self._remote.add_peaks("out", self._visible_channels("out"), out)

    def _on_osc_status(self, text):
        self.oscStatus = str(text or "Off")
        if self._remote is not None:
            self.oscPeers = int(len(self._remote.clients))
            self._meter_bridge.set_visibility(remote=self._remote.wants_levels())
        else:
            self.oscPeers = 0
            self._meter_bridge.set_visibility(remote=False)

    def _apply_osc_link(self):
        if self._remote is None:
            self.oscStatus = "Off"
            self.oscPeers = 0
            self._meter_bridge.set_visibility(remote=False)
            return
        self._remote.levels_on = bool(osc_remote.remote_settings(self._st).get("levels", True))
        if self.oscEnabled:
            ok = self._remote.start(self.oscPortIn, bind_host=self.oscBindHost)
            if ok:
                self._remote.set_target(self.oscTargetHost, self.oscPortOut)
        else:
            self._remote.stop()
            self.oscPeers = 0
        self._meter_bridge.set_visibility(remote=self._remote.wants_levels())

    def _sync_capture_gains(self):
        if self._stub_engine or self._engine is None:
            return
        for port in sinks.active_capture_ports(self._st.get("desktop_endpoints", [])):
            slot = sinks.capture_identity(port)
            db = self._st.get("desktop_capture_levels", {}).get(str(slot), 0.0)
            try:
                self._engine.write_capture_gain(slot, model.db2lin(db))
            except (ValueError, OSError):
                pass

    def _ensure_engine_running(self):
        if self._stub_engine or self._engine is None:
            return
        if self._engine.outdated():
            print(f"LinuxFace Mixer: engine SHM outdated for {self._dev.key}; restarting.", flush=True)
            self.restartEngine()
            return
        if not self._engine.pid_alive():
            self.save_now()
            ok, msg = self._engine.start()
            self.engineError = "" if ok else str(msg)
            self._engine_due = time.monotonic() + 1.5 if ok else 0.0
            return
        self._sync_sinks()
        self._engine.set_meter_mode(self.meterMode)
        self._sync_capture_gains()

    def _pw_card_key(self):
        return getattr(self._dev, "usb_card", None) or getattr(self._dev, "alsa_card", None)

    def _refresh_system_audio(self):
        if self._stub_engine or self._shut_down or self._hw_async is None:
            return
        card_key = self._pw_card_key()

        def _work():
            clk = hardware.pw_clock()
            card_name, profile, _has_in = hardware.pw_card_profile(card_key)
            non_pro = _query_non_pro_profiles(card_name) if card_name else []
            return (clk, card_name, profile, non_pro)

        def _done(result, err):
            if err is not None or result is None or self._shut_down:
                return
            try:
                self._sysAudioReady.emit(result)
            except RuntimeError:
                pass

        self._hw_async.submit(_work, callback=_done, key="sys_audio")

    def _on_sys_audio_ready(self, data):
        if self._shut_down or not data:
            return
        clk, card_name, profile, non_pro = data
        if isinstance(clk, dict):
            self.pwRate = int(clk.get(hardware.FORCE_RATE, 0) or 0)
            self.pwQuantum = int(clk.get(hardware.FORCE_QUANTUM, 0) or 0)
        self._pw_card_name = card_name
        self.proAudioAvailable = bool(card_name)
        self.proAudio = bool(profile == "pro-audio")
        if profile and profile not in ("pro-audio", "off"):
            self._pw_prev_profile = profile
        if non_pro:
            self._pw_fallback_profile = non_pro[0]

    def save_now(self):
        """Flush state immediately to disk (and wait for AsyncStateSaver if active)."""
        self._save_timer.stop()
        if self._state_saver is not None:
            self._state_saver.schedule(self._st, self._dev)
            self._state_saver.flush(timeout=5.0)
        elif not self._stub_engine:
            try:
                config.save_state(self._st, self._dev)
            except OSError:
                pass

    def shutdown(self):
        """Cleanly stop timers, flush AsyncStateSaver, and close hardware/network links."""
        if self._shut_down:
            return
        if self.cuePair >= 0:
            self.cuePair = -1
            if not self._stub_engine and self._engine is not None and self._hw_editable():
                try:
                    self._push_matrix(include_device=True)
                except Exception:
                    pass
        self._shut_down = True
        self._engine_timer.stop()
        self._hw_timer.stop()
        self._restart_timer.stop()
        self._toast_timer.stop()
        self._meter_bridge.stop()
        if self._save_timer.isActive():
            self.save_now()
        if self._state_saver is not None:
            self._state_saver.close(timeout=5.0)
            self._state_saver = None
        if self._hw_async is not None:
            self._hw_async.close(timeout=2.0)
            self._hw_async = None
        if self._arc is not None:
            try:
                self._arc.disconnect_port(restart_poll=False)
            except Exception:
                pass
            self._arc = None
        if self._remote is not None:
            try:
                self._remote.stop()
            except Exception:
                pass
            self._remote = None
        if self._mackie_bridge is not None:
            try:
                self._mackie_bridge.stop()
            except Exception:
                pass
            self._mackie_bridge = None
        if self._engine is not None:
            try:
                self._engine.close()
            except Exception:
                pass

    # ------------------------------------------------------------------ computed properties
    @computed("sampleRate")
    def rateText(self) -> str:
        return f"{self.sampleRate / 1000:g} kHz" if self.sampleRate else "- kHz"

    @computed("clockSource", "sampleRate", "hwInfo")
    def clockText(self) -> str:
        src_key = str(self.clockSource or "internal")
        label = src_key.replace("_", " ").title()
        sources = self.hwInfo.get("clockSources", ()) if isinstance(self.hwInfo, dict) else ()
        for item in sources:
            if isinstance(item, dict) and item.get("key") == src_key:
                label = str(item.get("label", label))
                break
        sync = str(self.hwInfo.get("syncStatus", "") if isinstance(self.hwInfo, dict) else "").strip()
        parts = [label]
        if self.sampleRate:
            parts.append(self.rateText)
        if sync and sync.lower() not in (label.lower(), "internal"):
            parts.append(sync)
        return " · ".join(parts)

    @computed("mainPair", "speakerBPair", "speakerBOn", "speakerBAvailable")
    def activeMainPair(self) -> int:
        if self.speakerBOn and self.speakerBAvailable and self.speakerBPair >= 0:
            return int(self.speakerBPair)
        return int(self.mainPair)

    @computed("crPhonesOut", "phonesPair", "deviceKey")
    def activePhonesPair(self) -> int:
        if self.crPhonesOut >= 0:
            return int(self.crPhonesOut)
        if self.phonesPair >= 0:
            return int(self.phonesPair)
        return int(self._dev.phones_pair(1))

    @computed("mainDb", "mainOff", "mainPair")
    def mainDbText(self) -> str:
        if self.mainPair < 0:
            return "None"
        return model.fmt_db(None if self.mainOff else self.mainDb)

    @computed("phonesDb", "phonesOff", "phonesPair")
    def phonesDbText(self) -> str:
        if self.phonesPair < 0:
            return "None"
        return model.fmt_db(None if self.phonesOff else self.phonesDb)

    @computed("selectedSubmix", "submixList", "revision")
    def activeSubmixName(self) -> str:
        for item in self.submixList:
            if item.get("pair") == self.selectedSubmix:
                return str(item.get("name", ""))
        return self._pair_label("out", self.selectedSubmix)

    @computed("dspLoadPct", "dspVersion", "engineRunning", "hwState")
    def dspText(self) -> str:
        if not self.engineRunning:
            return "Offline"
        pct = max(0.0, min(100.0, float(self.dspLoadPct or 0.0)))
        if self.dspVersion > 0 or pct > 0.0 or self.hwState == "active":
            return f"DSP {pct:.0f}%"
        return str(self.hwText or "Active")

    @computed("deviceKey")
    def isUcx2(self) -> bool:
        return self.deviceKey == "ucx2"

    @computed("deviceKey")
    def hasFx(self) -> bool:
        return self._dev.fx is not None

    @computed("deviceKey")
    def hasRoomEq(self) -> bool:
        return bool(self._dev.fx is not None and self._dev.fx.room_eq)

    @computed("engineRunning", "hwState")
    def statusTone(self) -> str:
        if not self.engineRunning:
            return "muted" if self._stub_engine else "error"
        if self.hwState == "active":
            return "ok"
        if self.hwState == "starting":
            return "muted"
        if self.hwState == "no-nodes":
            return "warn"
        return "error"

    # ------------------------------------------------------------------ watchers
    @watch("themeKey")
    def _on_theme_key(self, change: Change):
        if self._initializing:
            return
        key = theme.theme_key(change.new)
        theme.set_theme(key)
        try:
            config.save_theme(key)
        except OSError:
            pass
        if self._apply_theme_defaults:
            defaults = {k: bool(v) for k, v in theme.current().default_panels.items()}
            self._panel_prefs_state = dict(defaults)
            self.panelPrefs = dict(defaults)
            self.inspectorOpen = bool(defaults.get("inspector", False))
            try:
                config.save_panel_prefs(**defaults)
            except OSError:
                pass
        self._bump_revision()

    @watch("uiScale")
    def _on_ui_scale(self, change: Change):
        if self._initializing:
            return
        scale = max(config.UI_SCALE_MIN, min(config.UI_SCALE_MAX, _safe_float(change.new, 1.0)))
        theme.set_scale(scale)
        try:
            config.save_ui_scale(scale)
        except OSError:
            pass

    @watch("settingsOpen")
    def _on_settings_open(self, change: Change):
        if self._initializing or not change.new:
            return
        self._devices_built = False
        self._refresh_system_audio()
        self._refresh_devices_list()

    # ------------------------------------------------------------------ internal helpers
    def _refresh_devices_list(self):
        present = set() if self._stub_engine else devices.connected()
        new_devices = [
            {
                "key": d.key,
                "name": d.name,
                "bus": d.bus,
                "present": d.key in present,
                "current": d.key == self._dev.key,
            }
            for d in devices.DEVICES.values()
        ]
        if new_devices != self.devicesList:
            self.devicesList = new_devices
        self._devices_built = True

    def _bump_revision(self):
        self.revision = int(self.revision) + 1

    def _schedule_save(self):
        if self._stub_engine:
            return
        self._save_timer.start()

    def _debounced_save(self):
        if self._stub_engine:
            return
        if self._state_saver is not None:
            self._state_saver.schedule(self._st, self._dev)
        else:
            try:
                config.save_state(self._st, self._dev)
            except OSError:
                pass

    def _mark_hw_edited(self):
        if self._dev.key == "ucx2" and isinstance(self._st.get("hw"), dict):
            self._st["hw"]["hw_edited"] = True

    def _hw_editable(self):
        return not (
            self._dev.key == "ucx2"
            and isinstance(self._st.get("hw"), dict)
            and self._st["hw"].get("hw_edited") is False
        )

    def _cue_value(self):
        return None if self.cuePair < 0 else self.cuePair

    def _push_matrix(self, include_device=False, fast_key=None):
        if self._stub_engine or self._engine is None:
            if fast_key is not None:
                self._refresh_strip_fast(fast_key)
            else:
                self._rebuild_all()
            return
        if self._dev.key == "ucx2" and not self._hw_editable():
            if fast_key is not None:
                self._refresh_strip_fast(fast_key)
            else:
                self._rebuild_all()
            return
        use_width = bool(self._dev.supports_width)
        cue = self._cue_value()
        gains, out_gains = control_room.apply(
            self._st,
            model.compute_matrix(self._st, input_width=use_width, playback_width=use_width),
            model.compute_out_gains(self._st),
            cue=cue,
        )
        self._engine.write_matrix(gains, out_gains)
        if include_device:
            if cue is not None and "cue" in inspect.signature(type(self._dev).device_words).parameters:
                cfg, cmds = self._dev.device_words(self._st, cue=cue)
                block = (cfg, cmds + [0] * (config.N_DEV_CMD - len(cmds))) if (cfg or cmds) else None
            else:
                block = config.device_block(self._st, self._dev)
            self._engine.write_device(block)
        if self._remote is not None:
            self._remote.mark_dirty()
        if self._mackie_bridge is not None and self._mackie_bridge.active:
            self._mackie_bridge.mark_dirty()
        self._schedule_save()
        if fast_key is not None:
            self._refresh_strip_fast(fast_key)
        else:
            self._rebuild_all()

    def _refresh_strip_fast(self, key):
        """Lightweight single-strip refresh for high-rate fader, pan, and mute drags."""
        kind, idx, chans = self._find_strip_channels(key)
        if kind is None or not chans:
            self._rebuild_all()
            return
        is_stereo = (kind == "out") or (len(chans) > 1)
        d = self._build_strip_dict(kind, idx, chans, is_stereo)
        obj = self._strip_pool.get(d["key"])
        if obj is None:
            self._rebuild_all()
            return
        obj.update_from(d)
        if self.focusedKey == d["key"]:
            self.focusedStrip = d
        if kind == "out":
            if idx == self.mainPair:
                raw_main = self._st["out"][idx]["gain"]
                self.mainDb = float(_strip_db_json(raw_main))
                self.mainOff = bool(_is_db_off(raw_main))
                self.mainMuted = bool(self._st["out"][idx]["mute"])
            if idx == self.phonesPair:
                raw_ph = self._st["out"][idx]["gain"]
                self.phonesDb = float(_strip_db_json(raw_ph))
                self.phonesOff = bool(_is_db_off(raw_ph))
        self._matrix_dirty = True
        self._update_arc_leds()
        self._bump_revision()

    def _standard_label(self, kind, c, pair=False):
        if pair:
            return self._dev.pair_label(kind, c, self._mode)
        return self._dev.chan_label(kind, c, self._mode)

    def _pair_label(self, kind, pair):
        return self._dev.pair_label(kind, pair * 2, self._mode)

    def _strip_display_name(self, key, standard):
        return model.display_name(self._st, key, standard)

    def _visible_channels(self, kind):
        return list(self._dev.channels(kind, self._mode))

    def _is_group_hidden(self, kind, c):
        grp = self._dev.channel_group(kind, c, self._mode)
        return grp in self._st.get("hidden", ())

    def _build_strip_dict(self, kind, idx, chans, is_stereo):
        key = model.strip_key(kind, idx)
        if kind == "out":
            standard = self._pair_label("out", idx)
            raw_db = self._st["out"][idx]["gain"]
            db_val = _strip_db_json(raw_db)
            is_off = _is_db_off(raw_db)
            muted = bool(self._st["out"][idx]["mute"])
            soloed = False
            pan = 0.0
            width = 1.0
            submix_pair = idx
            group_muted = False
            solo_group = 0
            mute_group = 0
        else:
            standard = self._standard_label(kind, idx, pair=is_stereo)
            submix_pair = model.strip_submix(self._st, key)
            raw_db = self._st["sends"][kind][idx][submix_pair][0]
            db_val = _strip_db_json(raw_db)
            is_off = _is_db_off(raw_db)
            muted = bool(self._st["mute"][kind][idx])
            soloed = bool(self._st["solo"][kind][idx])
            pan = round(_safe_float(self._st["sends"][kind][idx][submix_pair][1], 0.0), 3)
            width_key = "input_width" if kind == "in" else "play_width"
            width = round(_safe_float(self._st.get(width_key, [1.0] * (model.N_IN // 2))[idx // 2], 1.0), 2)
            group_muted = (kind, idx, submix_pair) in self._cached_group_muted
            solo_group = int(self._st.get("solo_groups", {}).get(key, 0))
            mute_group = int(model.mute_group(self._st, key, submix_pair))

        fader_group = int(self._st.get("groups", {}).get(key, 0))
        color = model.strip_color(self._st, key) or ""
        icon = model.strip_icon(self._st, key) or ""
        hidden = model.strip_hidden(self._st, key) or self._is_group_hidden(
            "out" if kind == "out" else kind, chans[0]
        )
        name = self._strip_display_name(key, standard)
        hw_chan = chans[0]
        hw_dict = self._build_strip_hw_dict(kind, hw_chan)
        fx_send_db = self._get_fx_send_db(kind, hw_chan)
        eq_on = False
        dyn_on = False
        room_on = False
        if self._dev.fx is not None and isinstance(self._st.get("hw"), dict):
            fx_state = self._st["hw"].get("fx")
            if isinstance(fx_state, dict):
                if kind in ("in", "out") and hw_chan < len(fx_state.get(kind, ())):
                    eq_on = fxmod.eq_active(fx_state, kind, hw_chan)
                    dyn_on = fxmod.dyn_active(fx_state, kind, hw_chan)
                if kind == "out" and self._dev.fx.room_eq and hw_chan < len(fx_state.get("room", ())):
                    room_on = fxmod.room_active(fx_state, hw_chan)
        if kind == "out":
            grp_name = self._dev.channel_group("out", chans[0], self._mode)
            meter_indices = [idx * 2, idx * 2 + 1]
            is_mirror = key in self._st.get("mirror", {})
            mirror_src = int(self._st["mirror"].get(key, -1))
            is_main = (idx == self.mainPair)
            is_speaker_b = (idx == self.speakerBPair)
            is_phones = (idx in self._dev.phones_pairs or idx in control_room.control_room(self._st).get("phones", ()))
            is_cue = (idx == self.cuePair)
        else:
            grp_name = self._dev.channel_group(kind, chans[0], self._mode)
            base = 0 if kind == "in" else model.N_IN
            meter_indices = [base + c for c in chans]
            is_mirror = False
            mirror_src = -1
            is_main = False
            is_speaker_b = False
            is_phones = False
            is_cue = False

        return {
            "key": key,
            "kind": kind,
            "index": int(idx),
            "channels": [int(c) for c in chans],
            "meterIndices": meter_indices,
            "name": str(name),
            "standardName": str(standard),
            "customName": str(self._st.get("names", {}).get(key, "")),
            "group": str(grp_name),
            "stereo": bool(is_stereo),
            "canStereo": bool(kind != "out" and idx % 2 == 0),
            "db": float(db_val),
            "dbText": model.fmt_db(None if is_off else db_val),
            "pos": round(model.db2pos(None if is_off else db_val), 4),
            "off": bool(is_off),
            "pan": float(pan),
            "width": float(width),
            "mute": bool(muted),
            "solo": bool(soloed),
            "groupMuted": bool(group_muted),
            "faderGroup": fader_group,
            "soloGroup": solo_group,
            "muteGroup": mute_group,
            "color": color,
            "icon": icon,
            "hidden": bool(hidden),
            "selected": bool(kind == "out" and idx == self.selectedSubmix),
            "focused": bool(key == self.focusedKey),
            "submixPair": int(submix_pair),
            "mirror": bool(is_mirror),
            "mirrorSrc": mirror_src,
            "isMain": bool(is_main),
            "isSpeakerB": bool(is_speaker_b),
            "isPhones": bool(is_phones),
            "isCue": bool(is_cue),
            "eqOn": bool(eq_on),
            "dynOn": bool(dyn_on),
            "roomOn": bool(room_on),
            "fxSendDb": float(fx_send_db),
            "fxSendOff": bool(fx_send_db <= fxmod.FX_MIN_DB),
            "hasSettings": bool(self._dev.channel_has_settings(kind, hw_chan)) if kind != "play" else False,
            "settingsActive": bool(self._dev.channel_settings_active(self._st, kind, hw_chan)) if kind != "play" and isinstance(self._st.get("hw"), dict) else False,
            "hw": hw_dict,
        }

    def _build_strip_hw_dict(self, kind, ch):
        hw = self._st.get("hw")
        if not isinstance(hw, dict):
            return {}
        if self._dev.key == "ucx2":
            from . import ucx2
            if kind == "in":
                i = hw.get("in", {})
                return {
                    "hasPhase": True,
                    "phase": bool(i.get("phase", [])[ch]) if ch < len(i.get("phase", ())) else False,
                    "hasGain": ch < ucx2.N_ANALOG_IN,
                    "gain": float(i["gain"][ch]) if ch < len(i.get("gain", ())) else 0.0,
                    "gainMax": float(ucx2.gain_max(ch)) if ch < ucx2.N_ANALOG_IN else 0.0,
                    "hasP48": ch in ucx2.MIC_INPUTS,
                    "p48": bool(i["p48"][ucx2.MIC_INPUTS.index(ch)]) if ch in ucx2.MIC_INPUTS else False,
                    "hasHiz": ch in ucx2.HIZ_INPUTS,
                    "hiz": bool(i["hiz"][ucx2.HIZ_INPUTS.index(ch)]) if ch in ucx2.HIZ_INPUTS else False,
                    "hasAutoset": ch in ucx2.AUTOSET_INPUTS,
                    "autoset": bool(i["autoset"][ucx2.AUTOSET_INPUTS.index(ch)]) if ch in ucx2.AUTOSET_INPUTS else False,
                    "hasLevel": ch in ucx2.LEVEL_INPUTS,
                    "level": int(i["level"][ucx2.LEVEL_INPUTS.index(ch)]) if ch in ucx2.LEVEL_INPUTS else 0,
                    "levelItems": list(ucx2.IN_LEVELS) if ch in ucx2.LEVEL_INPUTS else [],
                    "hasMsProc": ch < len(i.get("ms_proc", ())),
                    "msProc": bool(i["ms_proc"][ch]) if ch < len(i.get("ms_proc", ())) else False,
                }
            if kind == "out":
                o = hw.get("out", {})
                return {
                    "hasPhase": True,
                    "phase": bool(o["phase"][ch]) if ch < len(o.get("phase", ())) else False,
                    "hasLevel": ch < ucx2.N_LINE_OUT + 2,
                    "level": int(o["level"][ch]) if ch < len(o.get("level", ())) else 0,
                    "levelItems": list(ucx2.OUT_LEVELS if ch < ucx2.N_LINE_OUT else ucx2.PHONES_LEVELS),
                    "hasBalance": ch < len(o.get("balance", ())),
                    "balance": int(o["balance"][ch]) if ch < len(o.get("balance", ())) else 0,
                    "hasLoopback": ch < len(o.get("loopback", ())),
                    "loopback": bool(o["loopback"][ch]) if ch < len(o.get("loopback", ())) else False,
                    "hasMono": ch < len(o.get("mono", ())),
                    "mono": bool(o["mono"][ch]) if ch < len(o.get("mono", ())) else False,
                    "hasCrossfeed": ch < len(o.get("crossfeed", ())),
                    "crossfeed": int(o["crossfeed"][ch]) if ch < len(o.get("crossfeed", ())) else 0,
                    "crossfeedItems": list(ucx2.CROSSFEED_LEVELS),
                }
        return {}

    def _get_fx_send_db(self, kind, ch):
        hw = self._st.get("hw")
        if not isinstance(hw, dict):
            return fxmod.FX_MIN_DB
        fx_state = hw.get("fx")
        if isinstance(fx_state, dict):
            if kind in ("in", "play"):
                arr = fx_state.get("send", {}).get(kind, [])
                if ch < len(arr) and arr[ch] is not None:
                    return _safe_float(arr[ch], fxmod.FX_MIN_DB)
            elif kind == "out":
                arr = fx_state.get("ret", [])
                if ch < len(arr) and arr[ch] is not None:
                    return _safe_float(arr[ch], fxmod.FX_MIN_DB)
        return fxmod.FX_MIN_DB

    def _build_kind_strips(self, kind):
        if kind == "out":
            chs = self._visible_channels("out")
            pairs = sorted({c // 2 for c in chs})
            return [self._build_strip_dict("out", p, [p * 2, p * 2 + 1], True) for p in pairs]
        chs = self._visible_channels(kind)
        ch_set = set(chs)
        strips = []
        i = 0
        while i < len(chs):
            c = chs[i]
            if c % 2 == 0 and (c + 1) in ch_set and self._st["stereo"][kind][c // 2]:
                strips.append(self._build_strip_dict(kind, c, [c, c + 1], True))
                i += 2
            else:
                strips.append(self._build_strip_dict(kind, c, [c], False))
                i += 1
        return strips

    def _resolve_fx_targets(self, key):
        if self._dev.fx is None or not isinstance(self._st.get("hw"), dict):
            return None, None, []
        fx_state = self._st["hw"].get("fx")
        if not isinstance(fx_state, dict):
            return None, None, []
        kind, _idx, chans = self._find_strip_channels(key)
        if kind not in ("in", "out") or not chans:
            return None, None, []
        eff = list(fxmod.effect_channels(kind, chans))
        if len(chans) > 1:
            for c in chans:
                if c not in eff:
                    eff.append(c)
        avail = len(fx_state.get(kind, ()))
        targets = [c for c in eff if 0 <= c < avail]
        if not targets:
            return None, None, []
        return fx_state, kind, targets

    def _resolve_fx_target(self, key):
        fx_state, kind, targets = self._resolve_fx_targets(key)
        if fx_state is None or not targets:
            return None, None, None
        return fx_state, kind, targets[0]

    def _build_eq_dict(self, key):
        m = self._dev.fx
        fx_state, kind, ch = self._resolve_fx_target(key)
        if fx_state is None:
            return {"available": False, "key": str(key)}
        d = fx_state[kind][ch]
        types1, types3 = m.eq_types
        return _sanitize_for_qml({
            "available": True,
            "key": key,
            "kind": kind,
            "ch": ch,
            "lc": bool(d.get("lc", False)),
            "lc_freq": float(d.get("lc_freq", 100)),
            "lc_slope": int(d.get("lc_slope", 1)),
            "slopes": list(fxmod.SLOPES),
            "eq": bool(d.get("eq", False)),
            "types1": list(types1),
            "types3": list(types3),
            "eq_t1": int(d.get("eq_t1", 0)),
            "eq_g1": float(d.get("eq_g1", 0.0)),
            "eq_f1": float(d.get("eq_f1", 100)),
            "eq_q1": float(d.get("eq_q1", 1.0)),
            "eq_g2": float(d.get("eq_g2", 0.0)),
            "eq_f2": float(d.get("eq_f2", 1000)),
            "eq_q2": float(d.get("eq_q2", 1.0)),
            "eq_t3": int(d.get("eq_t3", 0)),
            "eq_g3": float(d.get("eq_g3", 0.0)),
            "eq_f3": float(d.get("eq_f3", 10000)),
            "eq_q3": float(d.get("eq_q3", 1.0)),
            "bands": [
                {
                    "index": 0,
                    "type": int(d.get("eq_t1", 0)),
                    "gain": float(d.get("eq_g1", 0.0)),
                    "freq": float(d.get("eq_f1", 100)),
                    "q": float(d.get("eq_q1", 1.0)),
                    "types": list(types1),
                },
                {
                    "index": 1,
                    "type": 0,
                    "gain": float(d.get("eq_g2", 0.0)),
                    "freq": float(d.get("eq_f2", 1000)),
                    "q": float(d.get("eq_q2", 1.0)),
                    "types": ["Peak"],
                },
                {
                    "index": 2,
                    "type": int(d.get("eq_t3", 0)),
                    "gain": float(d.get("eq_g3", 0.0)),
                    "freq": float(d.get("eq_f3", 10000)),
                    "q": float(d.get("eq_q3", 1.0)),
                    "types": list(types3),
                },
            ],
        })

    def _build_dyn_dict(self, key):
        fx_state, kind, ch = self._resolve_fx_target(key)
        if fx_state is None:
            return {"available": False, "key": str(key)}
        d = fx_state[kind][ch]
        return _sanitize_for_qml({
            "available": True,
            "key": key,
            "kind": kind,
            "ch": ch,
            "dyn": bool(d.get("dyn", False)),
            "gain": float(d.get("dyn_gain", 0.0)),
            "attack": float(d.get("dyn_attack", 10)),
            "release": float(d.get("dyn_release", 100)),
            "cthr": float(d.get("dyn_cthr", -20.0)),
            "cratio": float(d.get("dyn_cratio", 2.0)),
            "ethr": float(d.get("dyn_ethr", -60.0)),
            "eratio": float(d.get("dyn_eratio", 1.0)),
            "dyn_gain": float(d.get("dyn_gain", 0.0)),
            "dyn_attack": float(d.get("dyn_attack", 10)),
            "dyn_release": float(d.get("dyn_release", 100)),
            "dyn_cthr": float(d.get("dyn_cthr", -20.0)),
            "dyn_cratio": float(d.get("dyn_cratio", 2.0)),
            "dyn_ethr": float(d.get("dyn_ethr", -60.0)),
            "dyn_eratio": float(d.get("dyn_eratio", 1.0)),
            "al": bool(d.get("al", False)),
            "al_maxgain": float(d.get("al_maxgain", 6.0)),
            "al_headroom": float(d.get("al_headroom", 6.0)),
            "al_rise": float(d.get("al_rise", 3.0)),
        })

    def _build_room_eq_dict(self, key):
        m = self._dev.fx
        if m is None or not m.room_eq:
            return {"available": False, "key": str(key)}
        fx_state, kind, ch = self._resolve_fx_target(key)
        if fx_state is None or kind != "out" or ch >= len(fx_state.get("room", ())):
            return {"available": False, "key": str(key)}
        room = fx_state["room"][ch]
        types1, types3 = m.eq_types
        bands = []
        flat = {}
        for b in range(1, fxmod.ROOM_BANDS + 1):
            has_type = b in fxmod.ROOM_TYPE_BANDS
            t_list = list(types1 if b == 1 else types3) if has_type else ["Peak"]
            gv = float(room.get(f"g{b}", 0.0))
            fv = float(room.get(f"f{b}", fxmod.ROOM_EQ_DEFAULT_FREQS[b - 1]))
            qv = float(room.get(f"q{b}", 1.0))
            tv = int(room.get(f"t{b}", 0)) if has_type else 0
            flat[f"g{b}"] = gv
            flat[f"f{b}"] = fv
            flat[f"q{b}"] = qv
            if has_type:
                flat[f"t{b}"] = tv
            bands.append({
                "index": b - 1,
                "band": b,
                "hasType": has_type,
                "type": tv,
                "types": t_list,
                "gain": gv,
                "freq": fv,
                "q": qv,
            })
        out = {
            "available": True,
            "key": key,
            "out": ch,
            "on": bool(room.get("on", False)),
            "delay": float(room.get("delay", 0.0)),
            "volcal": float(room.get("volcal", 0.0)),
            "bands": bands,
        }
        out.update(flat)
        return _sanitize_for_qml(out)

    def _build_global_fx_dict(self):
        m = self._dev.fx
        hw = self._st.get("hw")
        if m is None or not isinstance(hw, dict) or not isinstance(hw.get("fx"), dict):
            return {"available": False, "reverbUses": {}}
        fx_state = hw["fx"]
        reverb = dict(fx_state.get("reverb", {}))
        rtype = int(reverb.get("type", 1))
        rev_uses = {k: bool(fxmod.reverb_uses(rtype, k)) for k, *_ in fxmod.REVERB[1]}
        return _sanitize_for_qml({
            "available": True,
            "reverb": reverb,
            "echo": dict(fx_state.get("echo", {})),
            "reverbTypes": list(fxmod.REVERB_TYPES),
            "echoTypes": list(fxmod.ECHO_TYPES),
            "echoHighcuts": list(fxmod.ECHO_HIGHCUTS),
            "reverbUses": rev_uses,
        })

    def _build_desktop_lists(self):
        endpoints = self._st.get("desktop_endpoints", [])
        mono_in, stereo_in = sinks.capture_choices(self._dev)
        mono_choices = [
            {"value": int(ch), "label": sinks.input_label(self._dev, {"ch": int(ch), "stereo": bool(is_st)})}
            for ch, is_st in mono_in
        ]
        stereo_choices = [
            {"value": int(ch), "label": sinks.input_label(self._dev, {"ch": int(ch), "stereo": bool(is_st)})}
            for ch, is_st in stereo_in
        ]
        outputs = []
        inputs = []
        for ep in endpoints:
            if not isinstance(ep, dict):
                continue
            eid = str(ep.get("id", ""))
            name = str(ep.get("name", ""))
            layout = str(ep.get("layout", "stereo"))
            enabled = bool(ep.get("enabled", True))
            pairs = [int(p) for p in ep.get("pairs", [])]
            if layout != sinks.NO_OUTPUT:
                out_choices_raw = sinks.output_choices(self._dev, layout)
                pair_choices = [
                    {"value": int(ch), "label": sinks.output_label(self._dev, layout, ch)}
                    for ch in out_choices_raw
                ]
                slot_labels = list(sinks.LAYOUT_PAIR_LABELS.get(layout, ()))
                outputs.append({
                    "id": eid,
                    "name": name,
                    "layout": layout,
                    "layoutLabel": sinks.LAYOUT_NAMES.get(layout, layout),
                    "enabled": enabled,
                    "pairs": pairs,
                    "pairLabels": [sinks.output_label(self._dev, layout, p) for p in pairs],
                    "slotLabels": slot_labels,
                    "pairChoices": pair_choices,
                })
            ep_inputs = []
            for idx, port in enumerate(ep.get("inputs", [])):
                is_st = bool(port.get("stereo", False))
                ep_inputs.append({
                    "index": idx,
                    "ch": int(port.get("ch", 0)),
                    "stereo": is_st,
                    "label": sinks.input_label(self._dev, port),
                    "sourceChoices": stereo_choices if is_st else mono_choices,
                })
            if ep_inputs:
                inputs.append({
                    "id": eid,
                    "name": name,
                    "enabled": enabled,
                    "channels": ep_inputs,
                })
        return outputs, inputs

    def _build_matrix(self):
        cols = []
        out_pairs = sorted({c // 2 for c in self._visible_channels("out")})
        for p in out_pairs:
            key = model.strip_key("out", p)
            cols.append({
                "pair": int(p),
                "key": key,
                "name": self._strip_display_name(key, self._pair_label("out", p)),
                "selected": p == self.selectedSubmix,
            })
        rows = []
        for kind in ("in", "play"):
            base = 0 if kind == "in" else model.N_IN
            for c in self._visible_channels(kind):
                key = model.strip_key(kind, c)
                cells = []
                for p in out_pairs:
                    gdb, pan = self._st["sends"][kind][c][model.submix_of(self._st, p)]
                    is_off = _is_db_off(gdb)
                    cells.append({
                        "pair": int(p),
                        "db": float(_strip_db_json(gdb)),
                        "dbText": model.fmt_db(None if is_off else gdb),
                        "off": bool(is_off),
                        "pan": round(_safe_float(pan, 0.0), 3),
                    })
                rows.append({
                    "srcCh": int(base + c),
                    "kind": kind,
                    "ch": int(c),
                    "key": key,
                    "name": self._strip_display_name(key, self._standard_label(kind, c)),
                    "cells": cells,
                })
        return rows, cols

    def _build_hw_info(self):
        hw = self._st.get("hw") if isinstance(self._st.get("hw"), dict) else {}
        info = {
            "clock": str(hw.get("clock", "internal")),
            "opt_out": str(hw.get("opt_out", "adat")),
            "spdif_pro": bool(hw.get("spdif_pro", False)),
            "word_single": bool(hw.get("word_single", False)),
            "hw_edited": bool(hw.get("hw_edited", True)),
            "clock_edited": bool(hw.get("clock_edited", False)),
            "syncStatus": str(self._sync_status_text or ""),
        }
        for key, val in hw.items():
            if isinstance(val, (bool, int, float, str)):
                info[str(key)] = val
        proto = getattr(self._dev, "proto", None)
        if proto is not None and hasattr(proto, "CLOCK_SOURCES"):
            info["clockSources"] = [
                {"key": k, "label": lbl} for k, lbl, _ in proto.CLOCK_SOURCES
            ]
        else:
            info["clockSources"] = [{"key": "internal", "label": "Internal"}]
        return _sanitize_for_qml(info)

    def _build_hw_option_rows(self):
        hw = self._st.get("hw") if isinstance(self._st.get("hw"), dict) else {}
        proto = getattr(self._dev, "proto", None)
        if proto is None:
            return []
        rows_src = (
            getattr(proto, "FIREWIRE_OPTION_ROWS", getattr(proto, "OPTION_ROWS", ()))
            if self._dev.bus == "FireWire"
            else getattr(proto, "OPTION_ROWS", ())
        )
        out = []
        for label, key, items in rows_src:
            out.append({
                "label": str(label),
                "key": str(key),
                "value": hw.get(key),
                "items": [{"label": str(lbl), "value": val} for lbl, val in items],
            })
        return _sanitize_for_qml(out)

    def _sync_cr_props(self):
        cr = control_room.control_room(self._st, self._dev.phones_pair(1))
        main_p = int(cr.get("main", control_room.NO_PAIR))
        phones_list = cr.get("phones", [])
        phones_p = int(phones_list[0]) if phones_list else control_room.NO_PAIR
        self.mainPair = main_p
        self.phonesPair = phones_p
        self.speakerBPair = int(cr.get("main_b", control_room.NO_PAIR))
        self.speakerBAvailable = bool(control_room.has_speaker_b(self._st))
        self.crMainOut = main_p
        self.crSpeakerBOut = int(cr.get("main_b", control_room.NO_PAIR))
        self.crPhonesOut = phones_p
        self.crTalkbackSrc = int(cr.get("talkback_src", control_room.NO_PAIR))
        self.crExtSrc = int(cr.get("ext_src", control_room.NO_PAIR))
        self.crDimDb = float(cr.get("dim_db", -20.0))
        self.crRecallDb = float(cr.get("recall_db", -10.0))
        self.crTalkbackDimDb = float(cr.get("talkback_dim_db", -20.0))
        self.crTalkbackGain = float(cr.get("talkback_gain", 0.0))
        self.dimOn = bool(cr.get("dim", False))
        self.monoOn = bool(cr.get("mono", False))
        self.speakerBOn = bool(cr.get("speaker_b", False))
        self.talkbackOn = bool(cr.get("talkback", False))
        self.extInOn = bool(cr.get("ext_in", False))
        self.mainMuted = bool(main_p >= 0 and self._st["out"][main_p]["mute"])
        raw_main_db = (
            model.get_strip_db(self._st, model.strip_key("out", main_p))
            if main_p >= 0 else model.NEG_INF
        )
        raw_phones_db = (
            model.get_strip_db(self._st, model.strip_key("out", phones_p))
            if phones_p >= 0 else model.NEG_INF
        )
        self.mainDb = float(_strip_db_json(raw_main_db))
        self.mainOff = bool(_is_db_off(raw_main_db))
        self.phonesDb = float(_strip_db_json(raw_phones_db))
        self.phonesOff = bool(_is_db_off(raw_phones_db))
        self.inCount = len(self._dev.channels("in", self._mode))
        self.playCount = len(self._dev.channels("play", self._mode))
        self.outCount = len(self._dev.channels("out", self._mode))
        self.trimOn = bool(self._st.get("trim", False))
        self.customNames = bool(self._st.get("custom_names", True))
        slot = self._st.get("active_slot")
        self.activeSlot = int(slot) if isinstance(slot, int) and slot >= 0 else -1
        self.selectedSubmix = int(self._st.get("selected", self._dev.phones_pair(1)))

    def _sync_strip_objects(self, kind, dicts):
        """Update persistent StripObject instances in place without churning QML models."""
        objs = []
        for d in dicts:
            key = d["key"]
            obj = self._strip_pool.get(key)
            if obj is None:
                obj = StripObject(d, parent=self)
                self._strip_pool[key] = obj
            else:
                obj.update_from(d)
            objs.append(obj)
        sig = tuple((d["key"], d["hidden"], d["stereo"]) for d in dicts)
        changed = sig != self._strip_sigs[kind]
        if changed:
            self._strip_sigs[kind] = sig
        return objs, changed

    def _rebuild_all(self):
        self._sync_cr_props()
        self._cached_group_muted = model.muted_by_groups(self._st)

        in_dicts = self._build_kind_strips("in")
        play_dicts = self._build_kind_strips("play")
        out_dicts = self._build_kind_strips("out")

        in_objs, in_changed = self._sync_strip_objects("in", in_dicts)
        play_objs, play_changed = self._sync_strip_objects("play", play_dicts)
        out_objs, out_changed = self._sync_strip_objects("out", out_dicts)

        if in_changed:
            self.inStrips = in_objs
        if play_changed:
            self.playStrips = play_objs
        if out_changed:
            self.outStrips = out_objs
        if in_changed or play_changed or out_changed:
            self.allStrips = in_objs + play_objs + out_objs

        all_dicts = in_dicts + play_dicts + out_dicts
        by_key = {s["key"]: s for s in all_dicts}
        if self.focusedKey not in by_key and all_dicts:
            self.focusedKey = all_dicts[0]["key"]
        new_focused = dict(by_key.get(self.focusedKey, {}))
        if new_focused != self.focusedStrip:
            self.focusedStrip = new_focused
        new_eq = self._build_eq_dict(self.focusedKey)
        if new_eq != self.focusedEq:
            self.focusedEq = new_eq
        new_dyn = self._build_dyn_dict(self.focusedKey)
        if new_dyn != self.focusedDyn:
            self.focusedDyn = new_dyn
        new_room = self._build_room_eq_dict(self.focusedKey)
        if new_room != self.focusedRoomEq:
            self.focusedRoomEq = new_room
        new_gfx = self._build_global_fx_dict()
        if new_gfx != self.globalFx:
            self.globalFx = new_gfx
        if new_gfx != self.focusedFx:
            self.focusedFx = new_gfx
        new_rev_uses = dict(new_gfx.get("reverbUses", {}))
        if new_rev_uses != self.reverbUses:
            self.reverbUses = new_rev_uses

        submixes = []
        for s in out_dicts:
            submixes.append({
                "pair": s["index"],
                "key": s["key"],
                "name": s["name"],
                "selected": s["index"] == self.selectedSubmix,
                "isMain": s["isMain"],
                "isPhones": s["isPhones"],
                "isCue": s["isCue"],
                "mirror": s["mirror"],
                "mirrorSrc": s["mirrorSrc"],
            })
        if submixes != self.submixList:
            self.submixList = submixes

        slots = []
        for i in range(model.N_SLOTS):
            entry = self._presets.slots[i] if i < len(self._presets.slots) else None
            slots.append({
                "index": i,
                "filled": entry is not None,
                "name": str(entry["name"]) if entry else f"Slot {i + 1}",
                "active": i == self.activeSlot,
            })
        if slots != self.slotsList:
            self.slotsList = slots

        # Avoid scanning /sys/bus/usb and /dev/snd on every rebuild.
        if not self._devices_built:
            self._refresh_devices_list()

        d_out, d_in = self._build_desktop_lists()
        if d_out != self.desktopOutputs:
            self.desktopOutputs = d_out
        if d_in != self.desktopInputs:
            self.desktopInputs = d_in

        if self.viewMode == "matrix":
            m_rows, m_cols = self._build_matrix()
            if m_rows != self.matrixRows:
                self.matrixRows = m_rows
            if m_cols != self.matrixCols:
                self.matrixCols = m_cols
            self._matrix_dirty = False
        else:
            self._matrix_dirty = True

        new_hw = self._build_hw_info()
        if new_hw != self.hwInfo:
            self.hwInfo = new_hw
        new_opts = self._build_hw_option_rows()
        if new_opts != self.hwOptionRows:
            self.hwOptionRows = new_opts
        self.hasWordSingle = bool(
            isinstance(self._st.get("hw"), dict) and "word_single" in self._st["hw"]
        )
        self.clockSource = str(self.hwInfo.get("clock", "internal"))

        new_out_pairs = [
            {"value": int(p), "label": self._pair_label("out", p)}
            for p in sorted({c // 2 for c in self._visible_channels("out")})
        ]
        if new_out_pairs != self.outputPairs:
            self.outputPairs = new_out_pairs
        new_in_chs = [
            {"value": int(c), "label": self._standard_label("in", c)}
            for c in self._visible_channels("in")
        ]
        if new_in_chs != self.inputChannels:
            self.inputChannels = new_in_chs

        raw_layouts = self._st.get("layouts", [None] * model.N_SLOTS)
        new_layouts = [
            {
                "index": i,
                "filled": raw_layouts[i] is not None if i < len(raw_layouts) else False,
                "name": str(raw_layouts[i]["name"]) if (i < len(raw_layouts) and raw_layouts[i]) else f"Layout {i + 1}",
            }
            for i in range(model.N_SLOTS)
        ]
        if new_layouts != self.layoutSlots:
            self.layoutSlots = new_layouts

        self._sync_desktop_status()

        mg = self._st.get("mute_groups", [])
        new_mg = [bool(mg[i]["on"]) if i < len(mg) else False for i in range(model.N_GROUPS)]
        if new_mg != self.muteGroupsActive:
            self.muteGroupsActive = new_mg
        sg_map = self._st.get("solo_groups", {})
        new_sg = [
            any(
                self._st["solo"][k][idx]
                for sk, g in sg_map.items()
                if g == gnum
                for k, idx in [model.parse_key(sk)]
                if k in ("in", "play") and idx < len(self._st["solo"][k])
            )
            for gnum in range(1, model.N_GROUPS + 1)
        ]
        if new_sg != self.soloGroupsActive:
            self.soloGroupsActive = new_sg

        new_hidden = [str(k) for k in self._st.get("hidden_strips", ())]
        if new_hidden != self.hiddenStrips:
            self.hiddenStrips = new_hidden
        hidden_grps = set(self._st.get("hidden", ()))
        new_groups = [
            {"key": g, "label": devices.group_title(g), "visible": g not in hidden_grps}
            for g in self._dev.channel_groups()
        ]
        if new_groups != self.channelGroups:
            self.channelGroups = new_groups
        new_prefs = dict(self._panel_prefs_state)
        if new_prefs != self.panelPrefs:
            self.panelPrefs = new_prefs
        self._update_arc_leds()
        self._bump_revision()

    def _find_strip_channels(self, key):
        if not isinstance(key, str) or ":" not in key or not model.valid_key(key):
            return None, None, None
        kind, idx = model.parse_key(key)
        if kind == "out":
            return kind, idx, [idx * 2, idx * 2 + 1]
        return kind, idx, model.strip_channels(self._st, kind, idx)

    def _hw_event_protection(self):
        cr = control_room.control_room(self._st)
        protected_outputs = set()
        main_p = int(cr.get("main", control_room.NO_PAIR))
        main_b = int(cr.get("main_b", control_room.NO_PAIR))
        if main_p >= 0:
            if cr.get("speaker_b") and main_b >= 0 and main_b != main_p:
                protected_outputs.update((main_p, main_b))
            if cr.get("dim") or cr.get("mono") or cr.get("ext_in") or self.cuePair >= 0:
                protected_outputs.add(main_p)
                if main_b >= 0 and main_b != main_p:
                    protected_outputs.add(main_b)
        if cr.get("talkback"):
            for p in (*cr.get("phones", ()), *cr.get("talkback_dests", ())):
                if isinstance(p, int) and p >= 0:
                    protected_outputs.add(p)
            if main_p >= 0:
                protected_outputs.add(main_p)
            if main_b >= 0:
                protected_outputs.add(main_b)
        for p, o in enumerate(self._st.get("out", [])):
            if isinstance(o, dict) and o.get("mute"):
                protected_outputs.add(p)
        cr_attenuated = bool(
            cr.get("dim")
            or cr.get("speaker_b")
            or cr.get("mono")
            or cr.get("talkback")
            or cr.get("ext_in")
            or self.cuePair >= 0
        )
        return protected_outputs, cr_attenuated

    # ------------------------------------------------------------------ polling
    def _apply_hw_events(self):
        if self._engine is None:
            return False
        read_events = getattr(self._engine, "read_hw_events", None)
        proto = getattr(self._dev, "proto", None)
        apply_event = getattr(proto, "apply_hw_event", None) if proto is not None else None
        if read_events is None or apply_event is None:
            return False
        events = read_events()
        if not events:
            return False
        try:
            sig_params = list(inspect.signature(apply_event).parameters.values())
        except (TypeError, ValueError):
            sig_params = []
        param_names = {p.name for p in sig_params}
        has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig_params)
        positional_params = [
            p for p in sig_params
            if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
            and p.name not in ("protected_outputs", "cr_attenuated")
        ]
        first_name = positional_params[0].name if positional_params else "st"
        target = self._st["hw"] if first_name in ("s", "hw") else self._st
        extra_kw = {}
        if has_var_kw or "protected_outputs" in param_names or "cr_attenuated" in param_names:
            protected_outputs, cr_attenuated = self._hw_event_protection()
            if has_var_kw or "protected_outputs" in param_names:
                extra_kw["protected_outputs"] = protected_outputs
            if has_var_kw or "cr_attenuated" in param_names:
                extra_kw["cr_attenuated"] = cr_attenuated
        changed = False
        for ev in events:
            if len(positional_params) == 2:
                res = apply_event(target, ev, **extra_kw)
            else:
                if isinstance(ev, (tuple, list)) and len(ev) >= 2:
                    reg, val = ev[0], ev[1]
                else:
                    reg, val = (ev >> 16) & 0xFFFF, ev & 0xFFFF
                res = apply_event(target, reg, val, **extra_kw)
            if isinstance(res, tuple):
                ev_changed = bool(res[0])
                ev_kind = res[1] if len(res) > 1 else None
                ev_val = res[2] if len(res) > 2 else None
                if ev_kind == "dsp_load" and ev_val is not None:
                    self._last_telemetry = (ev_val, 0)
                    pct, vers = model.decode_dsp_load(ev_val)
                    if pct is not None:
                        self.dspLoadPct = float(pct)
                    if vers is not None:
                        self.dspVersion = int(vers)
                    # Telemetry words never count as user edits or trigger full rebuilds.
                    continue
            else:
                ev_changed = bool(res)
            if ev_changed:
                changed = True
        if changed:
            self._schedule_save()
            self._rebuild_all()
        return changed

    def _poll_engine(self):
        if self._stub_engine or self._engine is None:
            return
        try:
            s = self._engine.status()
        except Exception:
            s = None
        if self._engine_due:
            if s is None and time.monotonic() < self._engine_due:
                return
            self._engine_due = 0.0
        if s is not None and not self._engine_up:
            self._engine.set_meter_mode(self.meterMode)
            self._sync_capture_gains()
            if not (self._dev.key == "ucx2" and not self._hw_editable()):
                self._push_matrix(include_device=True)
        self._engine_up = s is not None
        self._engine_status = s
        self.engineRunning = s is not None
        if s is None:
            self.hwState = "error"
            self.hwText = "Engine stopped"
            self.hwRoutes = 0
            self.dspLoadPct = 0.0
            self._sync_status_text = ""
            return
        hw_st = str(s.get("hw", "error"))
        self.hwState = hw_st
        self.hwText = str(hw_words(self._dev, hw_st)[0])
        self.hwRoutes = int(s.get("hw_nodes", 0))
        rate = int(s.get("rate", 0))
        if rate and rate != self.sampleRate:
            self.sampleRate = rate
            new_mode = model.speed_mode(rate)
            if new_mode != self._mode:
                self._mode = new_mode
                self._rebuild_all()
        dsp_raw = s.get("dsp_load", 0)
        pct, vers = model.decode_dsp_load(dsp_raw)
        if pct is not None:
            self.dspLoadPct = float(pct)
        if vers is not None:
            self.dspVersion = int(vers)
        active = hw_st == "active"
        if active and not self._hw_seen:
            self._hw_seen = True
        self._hw_active = active
        if active:
            self._apply_hw_events()
        if self._dev.family == "latter" and active:
            proto = getattr(self._dev, "proto", None)
            if proto is not None:
                decode_fn = getattr(proto, "decode_usb_status", None)
                if callable(decode_fn):
                    try:
                        decoded = decode_fn(s.get("dev_status", 0))
                        if isinstance(decoded, dict):
                            sync_lbl = str(decoded.get("sync") or decoded.get("status") or "").strip()
                            if sync_lbl != self._sync_status_text:
                                self._sync_status_text = sync_lbl
                                self.hwInfo = self._build_hw_info()
                    except Exception:
                        pass
                if hasattr(proto, "config_ready") and not proto.config_ready(self._st["hw"]):
                    fn = getattr(proto, "follow_unit", None) or getattr(proto, "settings_from_usb_status", None)
                    if fn is not None and fn(self._st["hw"], s.get("dev_status", 0)):
                        self._rebuild_all()

    def _poll_hw(self):
        if self._stub_engine or not self.settingsOpen:
            return
        self._refresh_system_audio()

    # ------------------------------------------------------------------ navigation / UI slots
    @Slot(str)
    @Slot(str, bool)
    def setTheme(self, key, applyDefaults=True):
        self._apply_theme_defaults = bool(applyDefaults)
        norm = theme.theme_key(key)
        if norm == self.themeKey:
            if applyDefaults:
                defaults = {k: bool(v) for k, v in theme.current().default_panels.items()}
                self._panel_prefs_state = dict(defaults)
                self.panelPrefs = dict(defaults)
                self.inspectorOpen = bool(defaults.get("inspector", False))
                try:
                    config.save_panel_prefs(**defaults)
                except OSError:
                    pass
                self._bump_revision()
            return
        self.themeKey = norm

    @Slot(float)
    def setUiScale(self, scale):
        clamped = round(max(config.UI_SCALE_MIN, min(config.UI_SCALE_MAX, _safe_float(scale, 1.0))), 2)
        self.uiScale = float(clamped)

    @Slot(float)
    def stepUiScale(self, delta):
        d = _safe_float(delta, 0.0)
        if d == 0.0:
            return
        scales = list(config.UI_SCALES)
        cur = min(range(len(scales)), key=lambda i: abs(scales[i] - self.uiScale))
        step = int(round(d)) if abs(d) >= 1.0 else (1 if d > 0 else -1)
        nxt = max(0, min(len(scales) - 1, cur + step))
        if scales[nxt] != self.uiScale:
            self.setUiScale(scales[nxt])

    @Slot(str)
    def setViewMode(self, mode):
        m = str(mode)
        if m not in _VIEW_MODES:
            return
        self.viewMode = m
        self._st["tab"] = 1 if m == "matrix" else 0
        if m == "matrix" and self._matrix_dirty:
            m_rows, m_cols = self._build_matrix()
            self.matrixRows = m_rows
            self.matrixCols = m_cols
            self._matrix_dirty = False
        self._meter_bridge.set_visibility(analyzer=(m == "analyzer"))
        self._schedule_save()

    @Slot(str)
    def setBankFilter(self, f):
        val = str(f)
        if val in _BANK_FILTERS:
            self.bankFilter = val

    @Slot(str)
    def setSearchQuery(self, q):
        self.searchQuery = str(q or "")

    @Slot(str, bool)
    def setPanelPref(self, key, on):
        if key not in config.PANEL_KEYS:
            return
        state = bool(on)
        self._panel_prefs_state[key] = state
        self.panelPrefs = dict(self._panel_prefs_state)
        if key == "inspector":
            self.inspectorOpen = state
        try:
            config.save_panel_prefs(**{key: state})
        except OSError:
            pass
        self._bump_revision()

    @Slot()
    def resetPanelsToTheme(self):
        defaults = {k: bool(v) for k, v in theme.current().default_panels.items()}
        self._panel_prefs_state = dict(defaults)
        self.panelPrefs = dict(defaults)
        self.inspectorOpen = bool(defaults.get("inspector", False))
        try:
            config.save_panel_prefs(**defaults)
        except OSError:
            pass
        self._bump_revision()
        self.showToast("Panels reset to theme defaults.")

    @Slot(bool)
    def setStartInTray(self, on):
        val = bool(on)
        self.startInTray = val
        try:
            config.save_start_in_tray(val)
        except OSError:
            pass

    @Slot(bool)
    def setAutostartEnabled(self, on):
        val = bool(on)
        self.autostartEnabled = val
        try:
            config.save_autostart(val)
        except OSError as exc:
            self.showToast(f"Could not update autostart: {_reason(exc)}")

    @Slot(bool)
    def setGpuAccel(self, on):
        val = bool(on)
        self.gpuAccel = val
        try:
            config.save_gpu_accel(val)
        except OSError:
            pass
        self.showToast("Restart LinuxFace Mixer to apply graphics backend change.")

    @Slot(str)
    def setTrayMode(self, mode):
        val = tray.mode(mode)
        self.trayMode = val
        try:
            config.save_ui(tray=val)
        except OSError:
            pass

    @Slot(str)
    def setInspectorTab(self, tab):
        if tab in _INSPECTOR_TABS:
            self.inspectorTab = str(tab)

    @Slot(str)
    @Slot(str, str)
    def toggleDrawer(self, key, tab="eq"):
        k = str(key or "")
        t = str(tab or "eq")
        if t not in _DRAWER_TABS:
            t = "eq"
        if self.drawerKey == k and self.drawerTab == t:
            self.drawerKey = ""
            return
        self.drawerKey = k
        self.drawerTab = t
        if k:
            self.focusStrip(k)

    @Slot()
    def closeDrawer(self):
        self.drawerKey = ""

    @Slot(str)
    def focusStrip(self, key):
        k = str(key or "")
        if not model.valid_key(k):
            return
        prev = self.focusedKey
        self.focusedKey = k
        if prev and prev != k and prev in self._strip_pool:
            self._strip_pool[prev].focused = False
        found = False
        for s in self.allStrips:
            is_f = (s["key"] == k)
            if s.focused != is_f:
                s.focused = is_f
            if is_f:
                self.focusedStrip = s.to_dict() if hasattr(s, "to_dict") else dict(s)
                found = True
        if not found and k in self._strip_pool:
            obj = self._strip_pool[k]
            obj.focused = True
            self.focusedStrip = obj.to_dict()
        self.focusedEq = self._build_eq_dict(k)
        self.focusedDyn = self._build_dyn_dict(k)
        self.focusedRoomEq = self._build_room_eq_dict(k)
        self._bump_revision()

    @Slot()
    def focusPrevStrip(self):
        keys = [s["key"] for s in self.allStrips]
        if not keys:
            return
        idx = keys.index(self.focusedKey) if self.focusedKey in keys else 0
        self.focusStrip(keys[(idx - 1) % len(keys)])

    @Slot()
    def focusNextStrip(self):
        keys = [s["key"] for s in self.allStrips]
        if not keys:
            return
        idx = keys.index(self.focusedKey) if self.focusedKey in keys else -1
        self.focusStrip(keys[(idx + 1) % len(keys)])

    @Slot(str)
    def showToast(self, text):
        msg = str(text or "")
        self.toastText = msg
        if msg:
            self._toast_timer.start()
        else:
            self._toast_timer.stop()

    @Slot()
    def clearToast(self):
        self._toast_timer.stop()
        self.toastText = ""

    # ------------------------------------------------------------------ mixing slots
    @Slot(str, float)
    def setStripDb(self, key, db):
        kind, _idx, _chans = self._find_strip_channels(key)
        if kind is None:
            return
        self._mark_hw_edited()
        old_db = model.get_strip_db(self._st, key)
        raw = _safe_float(db, model.FADER_MIN_DB - 1.0)
        new_db = model.NEG_INF if raw < model.FADER_MIN_DB else min(model.FADER_MAX_DB, raw)
        model.set_strip_db(self._st, key, new_db)
        if self.trimOn and kind != "out":
            new_db = model.trim_sends(self._st, key, old_db, new_db)
        followed = {}
        if self._st.get("groups", {}).get(key):
            followed = model.group_follow(self._st, key, old_db, new_db)
        self._push_matrix(include_device=False, fast_key=None if followed else key)

    @Slot(str, float)
    def stepStripDb(self, key, delta):
        kind, _idx, _chans = self._find_strip_channels(key)
        if kind is None:
            return
        cur = model.get_strip_db(self._st, key)
        base = model.FADER_MIN_DB if cur == model.NEG_INF else cur
        nxt = min(model.FADER_MAX_DB, base + _safe_float(delta, 0.0))
        self.setStripDb(key, (model.FADER_MIN_DB - 1.0) if nxt < model.FADER_MIN_DB else nxt)

    @Slot(str, float)
    def setStripPan(self, key, pan):
        kind, _idx, chans = self._find_strip_channels(key)
        if kind not in ("in", "play"):
            return
        self._mark_hw_edited()
        val = max(-1.0, min(1.0, _safe_float(pan, 0.0)))
        pair = model.strip_submix(self._st, key)
        for c in chans:
            self._st["sends"][kind][c][pair][1] = round(val, 3)
        self._push_matrix(include_device=False, fast_key=key)

    @Slot(str, bool)
    def setStripMute(self, key, on):
        kind, idx, chans = self._find_strip_channels(key)
        if kind is None:
            return
        self._mark_hw_edited()
        val = bool(on)
        if kind == "out":
            self._st["out"][idx]["mute"] = val
        else:
            for c in chans:
                self._st["mute"][kind][c] = val
        self._push_matrix(include_device=True, fast_key=key)

    @Slot(str, bool)
    def setStripSolo(self, key, on):
        kind, _idx, chans = self._find_strip_channels(key)
        if kind not in ("in", "play"):
            return
        self._mark_hw_edited()
        val = bool(on)
        for c in chans:
            self._st["solo"][kind][c] = val
        self._push_matrix(include_device=True)

    @Slot(str, bool)
    def setStripStereo(self, key, on):
        kind, idx, _chans = self._find_strip_channels(key)
        if kind not in ("in", "play") or idx % 2 != 0:
            return
        self._mark_hw_edited()
        model.set_stereo(self._st, kind, idx, bool(on))
        self._push_matrix(include_device=True)

    @Slot(int, bool)
    def setStripCue(self, pair, on):
        p = int(pair)
        if not (0 <= p < model.N_PAIRS):
            return
        self._mark_hw_edited()
        self.cuePair = p if on else -1
        self._push_matrix(include_device=True)

    @Slot(str, float)
    def setStripWidth(self, key, width):
        kind, idx, _chans = self._find_strip_channels(key)
        if kind not in ("in", "play"):
            return
        self._mark_hw_edited()
        wkey = "input_width" if kind == "in" else "play_width"
        if idx // 2 < len(self._st.get(wkey, ())):
            self._st[wkey][idx // 2] = round(max(-1.0, min(1.0, _safe_float(width, 1.0))), 2)
        self._push_matrix(include_device=False, fast_key=key)

    @Slot(str, str)
    def setStripColor(self, key, hexColor):
        if not model.valid_key(key):
            return
        col = str(hexColor or "").strip()
        model.set_strip_color(self._st, key, col or None)
        self._schedule_save()
        self._rebuild_all()

    @Slot(str, str)
    def setStripName(self, key, name):
        if not model.valid_key(key):
            return
        clean = str(name or "").strip()
        if clean:
            self._st["names"][key] = clean
        else:
            self._st["names"].pop(key, None)
        self._schedule_save()
        self._rebuild_all()

    @Slot(str, str, int)
    def setStripGroup(self, kind, key, group):
        if not model.valid_key(key):
            return
        g = max(0, min(model.N_GROUPS, int(group)))
        if kind == "fader":
            if g:
                self._st["groups"][key] = g
            else:
                self._st["groups"].pop(key, None)
        elif kind == "solo":
            if not key.startswith("out:"):
                if g:
                    self._st["solo_groups"][key] = g
                else:
                    self._st["solo_groups"].pop(key, None)
        elif kind == "mute":
            if not key.startswith("out:"):
                pair = model.strip_submix(self._st, key)
                model.set_mute_group(self._st, key, pair, g)
        self._mark_hw_edited()
        self._push_matrix(include_device=True)

    @Slot(str, bool)
    def setStripHidden(self, key, hidden):
        if not model.valid_key(key):
            return
        model.set_strip_hidden(self._st, key, bool(hidden))
        self._schedule_save()
        self._rebuild_all()

    @Slot()
    def unhideAllStrips(self):
        self._st["hidden_strips"] = []
        self._st["hidden"] = []
        self._schedule_save()
        self._rebuild_all()
        self.showToast("All channels visible.")

    @Slot(int)
    def selectSubmix(self, pair):
        p = int(pair)
        if not (0 <= p < model.N_PAIRS):
            return
        self._mark_hw_edited()
        self._st["selected"] = p
        self._st["strip_submix"] = {}
        self.selectedSubmix = p
        self._push_matrix(include_device=False)

    @Slot(bool)
    def setTrim(self, on):
        val = bool(on)
        self._st["trim"] = val
        self.trimOn = val
        self._schedule_save()

    @Slot(str, int)
    def toggleGroup(self, kind, groupNum):
        g = int(groupNum)
        if not (1 <= g <= model.N_GROUPS):
            return
        if kind == "mute":
            grp = self._st["mute_groups"][g - 1]
            if grp["sends"]:
                grp["on"] = not grp["on"]
                self._mark_hw_edited()
                self._push_matrix(include_device=True)
        elif kind == "solo":
            members = [sk for sk, v in self._st.get("solo_groups", {}).items() if v == g]
            if not members:
                return
            any_on = any(
                self._st["solo"][k][idx]
                for sk in members
                for k, idx in [model.parse_key(sk)]
                if k in ("in", "play")
            )
            target = not any_on
            for sk in members:
                k, idx = model.parse_key(sk)
                if k in ("in", "play"):
                    for c in model.strip_channels(self._st, k, idx):
                        self._st["solo"][k][c] = target
            self._mark_hw_edited()
            self._push_matrix(include_device=True)

    @Slot(int)
    def copyMixFrom(self, pair):
        p = int(pair)
        if not (0 <= p < model.N_PAIRS):
            return
        self._mix_clipboard = (self._pair_label("out", p), p, model.copy_mix(self._st, p))
        self.showToast(f"Copied mix from {self._pair_label('out', p)}.")

    @Slot(int)
    def pasteMixTo(self, pair):
        p = int(pair)
        if not (0 <= p < model.N_PAIRS) or self._mix_clipboard is None:
            return
        self._mark_hw_edited()
        name, _src, data = self._mix_clipboard
        model.paste_mix(self._st, p, copy.deepcopy(data))
        self._push_matrix(include_device=False)
        self.showToast(f"Pasted mix from {name} to {self._pair_label('out', p)}.")

    @Slot(str)
    def clearSends(self, key):
        kind, idx, _chans = self._find_strip_channels(key)
        if kind not in ("in", "play"):
            return
        self._mark_hw_edited()
        model.clear_sends(self._st, kind, idx)
        self._push_matrix(include_device=False, fast_key=key)
        self.showToast("Channel sends cleared.")

    @Slot(int, int, float)
    def setMatrixCell(self, srcCh, outPair, db):
        s = int(srcCh)
        p = int(outPair)
        if not (0 <= s < model.N_SRC and 0 <= p < model.N_PAIRS):
            return
        self._mark_hw_edited()
        kind = "in" if s < model.N_IN else "play"
        c = s if kind == "in" else s - model.N_IN
        raw = _safe_float(db, model.FADER_MIN_DB - 1.0)
        val = None if raw < model.FADER_MIN_DB else round(min(model.FADER_MAX_DB, raw), 2)
        target_p = model.submix_of(self._st, p)
        left = c - (c % 2) if self._st["stereo"][kind][c // 2] else c
        for ch in model.strip_channels(self._st, kind, left):
            self._st["sends"][kind][ch][target_p][0] = val
        self._push_matrix(include_device=False)

    @Slot(int, int)
    def toggleMatrixCell(self, srcCh, outPair):
        s = int(srcCh)
        p = int(outPair)
        if not (0 <= s < model.N_SRC and 0 <= p < model.N_PAIRS):
            return
        kind = "in" if s < model.N_IN else "play"
        c = s if kind == "in" else s - model.N_IN
        target_p = model.submix_of(self._st, p)
        cur = self._st["sends"][kind][c][target_p][0]
        self.setMatrixCell(s, p, 0.0 if _is_db_off(cur) else (model.FADER_MIN_DB - 1.0))

    @Slot()
    def resetPeaks(self):
        self._meter_bridge.reset_peaks()
        self.peaksResetRequested.emit()

    # ------------------------------------------------------------------ control room slots
    @Slot(float)
    def setMainDb(self, db):
        if self.mainPair < 0:
            return
        self.setStripDb(model.strip_key("out", self.mainPair), db)

    @Slot(int)
    def stepMainDb(self, clicks):
        if self.mainPair < 0:
            return
        delta = int(clicks) * control_room.ENCODER_STEP_DB
        self.stepStripDb(model.strip_key("out", self.mainPair), delta)

    @Slot(float)
    def setPhonesDb(self, db):
        if self.phonesPair < 0:
            return
        self.setStripDb(model.strip_key("out", self.phonesPair), db)

    @Slot()
    def toggleMainMute(self):
        if self.mainPair < 0:
            return
        self.setStripMute(model.strip_key("out", self.mainPair), not self.mainMuted)

    @Slot()
    def toggleDim(self):
        self._mark_hw_edited()
        control_room.toggle(self._st, "dim")
        self._push_matrix(include_device=True)

    @Slot()
    def toggleMono(self):
        self._mark_hw_edited()
        control_room.toggle(self._st, "mono")
        self._push_matrix(include_device=True)

    @Slot()
    def toggleSpeakerB(self):
        self._mark_hw_edited()
        control_room.toggle(self._st, "speaker_b")
        self._push_matrix(include_device=True)

    @Slot()
    def toggleTalkback(self):
        self._mark_hw_edited()
        control_room.toggle(self._st, "talkback")
        self._push_matrix(include_device=True)

    @Slot()
    def toggleExtIn(self):
        self._mark_hw_edited()
        control_room.toggle(self._st, "ext_in")
        self._push_matrix(include_device=True)

    @Slot()
    def recallMain(self):
        if self.mainPair < 0:
            return
        cr = control_room.control_room(self._st)
        self.setMainDb(float(cr.get("recall_db", -10.0)))

    @Slot(str, "QVariant")
    def setControlRoomConfig(self, key, value):
        cr = control_room.control_room(self._st)
        k = str(key)
        if k in _CR_BOOL_KEYS:
            cr[k] = bool(value)
        elif k in _CR_INT_KEYS:
            try:
                cr[k] = int(value)
            except (TypeError, ValueError):
                return
        elif k in _CR_FLOAT_KEYS:
            cr[k] = _safe_float(value, cr.get(k, 0.0))
        elif k == "phones" and isinstance(value, (list, tuple)):
            cr["phones"] = [int(p) for p in value[:control_room.MAX_PHONES]]
        elif k == "phones_primary":
            try:
                p = int(value)
            except (TypeError, ValueError):
                return
            cr["phones"] = [p] if p >= 0 else []
        elif k == "encoder":
            cr["encoder"] = str(value)
        else:
            return
        self._st["control_room"] = control_room.sanitize(
            cr, phones=self._dev.phones_pair(1), dev=self._dev
        )
        self._mark_hw_edited()
        self._push_matrix(include_device=True)

    @Slot(int, int)
    def setMirror(self, pair, srcPair):
        p = int(pair)
        src = int(srcPair)
        if not (0 <= p < model.N_PAIRS) or not (0 <= src < model.N_PAIRS) or p == src:
            return
        self._mark_hw_edited()
        model.set_mirror(self._st, p, src)
        self._push_matrix(include_device=True)
        self.showToast(f"{self._pair_label('out', p)} mirrors {self._pair_label('out', src)}.")

    @Slot(int)
    def removeMirror(self, pair):
        p = int(pair)
        if not (0 <= p < model.N_PAIRS):
            return
        self._mark_hw_edited()
        model.remove_mirror(self._st, p)
        self._push_matrix(include_device=True)
        self.showToast(f"Mirror cleared for {self._pair_label('out', p)}.")

    @Slot(int)
    @Slot(int, str)
    def storeLayoutSlot(self, idx, name=""):
        i = int(idx)
        if not (0 <= i < model.N_SLOTS):
            return
        layouts = self._st.setdefault("layouts", [None] * model.N_SLOTS)
        while len(layouts) < model.N_SLOTS:
            layouts.append(None)
        old = layouts[i]
        label = str(name or "").strip() or (old["name"] if old else f"Layout {i + 1}")
        layouts[i] = model.extract_layout(self._st, label)
        self._schedule_save()
        self._rebuild_all()
        self.showToast(f"Stored layout {i + 1}: {label}")

    @Slot(int)
    def recallLayoutSlot(self, idx):
        i = int(idx)
        layouts = self._st.get("layouts", [])
        if not (0 <= i < len(layouts)) or layouts[i] is None:
            self.showToast(f"Layout {i + 1} is empty.")
            return
        model.apply_layout(self._st, layouts[i])
        self._schedule_save()
        self._rebuild_all()
        self.showToast(f"Recalled layout {i + 1}: {layouts[i]['name']}")

    @Slot(int)
    def clearLayoutSlot(self, idx):
        i = int(idx)
        layouts = self._st.get("layouts", [])
        if not (0 <= i < len(layouts)):
            return
        layouts[i] = None
        self._schedule_save()
        self._rebuild_all()
        self.showToast(f"Cleared layout {i + 1}.")

    # ------------------------------------------------------------------ presets / files slots
    def _save_previous_mix(self):
        try:
            config.atomic_write(
                config.previous_mix_file(self._dev),
                json.dumps(model.extract_mix(self._st)),
            )
        except OSError:
            pass

    @Slot(int)
    def slotClicked(self, idx):
        i = int(idx)
        if not (0 <= i < model.N_SLOTS):
            return
        if self.storeArmed:
            self.storeSlot(i, "")
            self.storeArmed = False
        elif self._presets.slots[i] is not None:
            self.recallSlot(i)

    @Slot(int)
    @Slot(int, str)
    def storeSlot(self, idx, name=""):
        i = int(idx)
        if not (0 <= i < model.N_SLOTS):
            return
        label = str(name or "").strip() or (
            self._presets.name(i) or f"Mix {i + 1}"
        )
        try:
            self._presets.store(i, label, model.extract_mix(self._st))
        except OSError as exc:
            self.showToast(f"Could not save preset: {_reason(exc)}")
            return
        self._st["active_slot"] = i
        self.storeArmed = False
        self._schedule_save()
        self._rebuild_all()
        self.showToast(f"Stored slot {i + 1}: {label}")

    @Slot(int, str)
    def renameSlot(self, idx, name):
        i = int(idx)
        if not (0 <= i < model.N_SLOTS):
            return
        if self._presets.slots[i] is None:
            self.showToast(f"Slot {i + 1} is empty.")
            return
        label = str(name or "").strip()
        if not label:
            return
        try:
            self._presets.rename(i, label)
        except OSError as exc:
            self.showToast(f"Could not rename preset: {_reason(exc)}")
            return
        self._rebuild_all()
        self.showToast(f"Renamed slot {i + 1}: {label}")

    @Slot(int)
    def recallSlot(self, idx):
        i = int(idx)
        if not (0 <= i < model.N_SLOTS):
            return
        slot = self._presets.slots[i]
        if slot is None:
            self.showToast(f"Slot {i + 1} is empty.")
            return
        self._save_previous_mix()
        try:
            model.apply_mix(self._st, slot["mix"])
        except ValueError as exc:
            self.showToast(f"Could not recall preset: {exc}")
            return
        self._st["active_slot"] = i
        self._mark_hw_edited()
        self._push_matrix(include_device=True)
        self.showToast(f"Recalled slot {i + 1}: {slot['name']}")

    @Slot(int)
    def clearSlot(self, idx):
        i = int(idx)
        if not (0 <= i < model.N_SLOTS):
            return
        try:
            self._presets.clear(i)
        except OSError as exc:
            self.showToast(f"Could not clear preset: {_reason(exc)}")
            return
        if self._st.get("active_slot") == i:
            self._st["active_slot"] = None
        self._rebuild_all()
        self.showToast(f"Cleared slot {i + 1}.")

    @Slot()
    def restorePreviousMix(self):
        path = config.previous_mix_file(self._dev)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            model.apply_mix(self._st, data)
        except (OSError, ValueError) as exc:
            msg = f"Could not restore previous mix: {_reason(exc)}"
            self.mixFileOk = False
            self.lastFileStatus = msg
            self.showToast(msg)
            return
        self._mark_hw_edited()
        self._push_matrix(include_device=True)
        msg = "Previous mix restored."
        self.mixFileOk = True
        self.lastFileStatus = msg
        self.showToast(msg)

    @Slot()
    def resetMixToDefault(self):
        self._save_previous_mix()
        fresh = model.extract_mix(model.default_state(self._dev.phones_pair(1)))
        model.apply_mix(self._st, fresh)
        self._st["active_slot"] = None
        self._mark_hw_edited()
        self._push_matrix(include_device=True)
        msg = "Mix reset to default."
        self.mixFileOk = True
        self.lastFileStatus = msg
        self.showToast(msg)

    @Slot(str, result=bool)
    def exportMixFile(self, path):
        p = Path(str(path or "").strip())
        if not p.name:
            msg = "Export failed: empty file path."
            self.mixFileOk = False
            self.lastFileStatus = msg
            self.showToast(msg)
            return False
        try:
            presets_mod.export_mix(p, p.stem, model.extract_mix(self._st))
        except OSError as exc:
            msg = f"Export failed: {_reason(exc)}"
            self.mixFileOk = False
            self.lastFileStatus = msg
            self.showToast(msg)
            return False
        msg = f"Exported mix to {p.name}."
        self.mixFileOk = True
        self.lastFileStatus = msg
        self.showToast(msg)
        return True

    @Slot(str, result=bool)
    def importMixFile(self, path):
        p = Path(str(path or "").strip())
        if not p.name:
            msg = "Import failed: empty file path."
            self.mixFileOk = False
            self.lastFileStatus = msg
            self.showToast(msg)
            return False
        try:
            name, mix = presets_mod.import_mix(p)
        except (OSError, ValueError) as exc:
            msg = f"Import failed: {_reason(exc)}"
            self.mixFileOk = False
            self.lastFileStatus = msg
            self.showToast(msg)
            return False
        self._save_previous_mix()
        model.apply_mix(self._st, mix)
        self._st["active_slot"] = None
        self._mark_hw_edited()
        self._push_matrix(include_device=True)
        msg = f"Imported mix: {name}"
        self.mixFileOk = True
        self.lastFileStatus = msg
        self.showToast(msg)
        return True

    @Slot(str, result=bool)
    def saveWorkspaceFile(self, path):
        p = Path(str(path or "").strip())
        if not p.name:
            msg = "Workspace save failed: empty file path."
            self.mixFileOk = False
            self.lastFileStatus = msg
            self.showToast(msg)
            return False
        try:
            ui_opts = config.load_meter_prefs()
            presets_mod.export_workspace(p, self._dev, self._st, self._presets.slots, ui_opts)
        except OSError as exc:
            msg = f"Workspace save failed: {_reason(exc)}"
            self.mixFileOk = False
            self.lastFileStatus = msg
            self.showToast(msg)
            return False
        msg = f"Saved workspace to {p.name}."
        self.mixFileOk = True
        self.lastFileStatus = msg
        self.showToast(msg)
        return True

    @Slot(str, result=bool)
    def loadWorkspaceFile(self, path):
        p = Path(str(path or "").strip())
        if not p.name:
            msg = "Workspace load failed: empty file path."
            self.mixFileOk = False
            self.lastFileStatus = msg
            self.showToast(msg)
            return False
        try:
            st_new, slots_new, _ui_new = presets_mod.import_workspace(p, self._dev)
        except (OSError, ValueError) as exc:
            msg = f"Workspace load failed: {_reason(exc)}"
            self.mixFileOk = False
            self.lastFileStatus = msg
            self.showToast(msg)
            return False
        keep_keys = ("sinks", "desktop_endpoints", "desktop_capture_levels", "remote")
        kept = {k: copy.deepcopy(self._st[k]) for k in keep_keys if k in self._st}
        self._st = st_new
        self._st.update(kept)
        self._presets.slots = slots_new
        try:
            self._presets.save()
        except OSError:
            pass
        self._mark_hw_edited()
        self._push_matrix(include_device=True)
        msg = f"Loaded workspace {p.name}."
        self.mixFileOk = True
        self.lastFileStatus = msg
        self.showToast(msg)
        return True

    # ------------------------------------------------------------------ hardware / FX slots
    @Slot(str, str, bool)
    def setHwFlag(self, key, flag, on):
        hw = self._st.get("hw")
        if not isinstance(hw, dict):
            return
        kind, _idx, chans = self._find_strip_channels(key)
        if kind not in ("in", "out") or not chans:
            return
        val = bool(on)
        f = str(flag)
        changed = False
        if self._dev.key == "ucx2":
            from . import ucx2
            target = hw.get(kind, {})
            if kind == "in":
                for ch in chans:
                    if f == "p48" and ch in ucx2.MIC_INPUTS:
                        target["p48"][ucx2.MIC_INPUTS.index(ch)] = val
                        changed = True
                    elif f == "hiz" and ch in ucx2.HIZ_INPUTS:
                        target["hiz"][ucx2.HIZ_INPUTS.index(ch)] = val
                        changed = True
                    elif f == "autoset" and ch in ucx2.AUTOSET_INPUTS:
                        target["autoset"][ucx2.AUTOSET_INPUTS.index(ch)] = val
                        changed = True
                    elif f in ("phase", "ms_proc") and ch < len(target.get(f, ())):
                        target[f][ch] = val
                        changed = True
            else:
                for ch in chans:
                    if f in ("phase", "loopback", "mono") and ch < len(target.get(f, ())):
                        target[f][ch] = val
                        changed = True
            if changed:
                self._mark_hw_edited()
                self._push_matrix(include_device=True)
            return
        target = hw.get(kind, {})
        if isinstance(target.get(f), list):
            for ch in chans:
                if ch < len(target[f]):
                    target[f][ch] = val
                    changed = True
            if changed:
                self._mark_hw_edited()
                self._push_matrix(include_device=True)

    @Slot(str, float)
    def setHwGain(self, key, gainDb):
        hw = self._st.get("hw")
        if not isinstance(hw, dict):
            return
        kind, _idx, chans = self._find_strip_channels(key)
        if kind != "in" or not chans:
            return
        changed = False
        if self._dev.key == "ucx2":
            from . import ucx2
            gains = hw["in"]["gain"]
            for ch in chans:
                if ch < ucx2.N_ANALOG_IN:
                    gains[ch] = round(max(0.0, min(ucx2.gain_max(ch), _safe_float(gainDb, 0.0))), 1)
                    changed = True
            if changed:
                self._mark_hw_edited()
                self._push_matrix(include_device=True)
            return
        gains = hw.get("in", {}).get("gain")
        if isinstance(gains, list):
            val = round(max(0.0, _safe_float(gainDb, 0.0)), 1)
            for ch in chans:
                if ch < len(gains):
                    gains[ch] = val
                    changed = True
            if changed:
                self._mark_hw_edited()
                self._push_matrix(include_device=True)

    @Slot(str, str, int)
    def setHwCombo(self, key, field, index):
        hw = self._st.get("hw")
        if not isinstance(hw, dict):
            return
        kind, _idx, chans = self._find_strip_channels(key)
        if kind not in ("in", "out") or not chans:
            return
        idx_val = int(index)
        f = str(field)
        changed = False
        if self._dev.key == "ucx2":
            from . import ucx2
            for ch in chans:
                if kind == "in" and f == "level" and ch in ucx2.LEVEL_INPUTS:
                    if 0 <= idx_val < len(ucx2.IN_LEVELS):
                        hw["in"]["level"][ucx2.LEVEL_INPUTS.index(ch)] = idx_val
                        changed = True
                elif kind == "out" and f == "level" and ch < ucx2.N_LINE_OUT + 2:
                    max_n = len(ucx2.OUT_LEVELS) if ch < ucx2.N_LINE_OUT else len(ucx2.PHONES_LEVELS)
                    if 0 <= idx_val < max_n:
                        hw["out"]["level"][ch] = idx_val
                        changed = True
                elif kind == "out" and f == "crossfeed" and ch < len(hw["out"].get("crossfeed", ())):
                    if 0 <= idx_val < len(ucx2.CROSSFEED_LEVELS):
                        hw["out"]["crossfeed"][ch] = idx_val
                        changed = True
            if changed:
                self._mark_hw_edited()
                self._push_matrix(include_device=True)
            return
        target = hw.get(kind, {})
        if isinstance(target.get(f), list):
            for ch in chans:
                if ch < len(target[f]):
                    target[f][ch] = idx_val
                    changed = True
            if changed:
                self._mark_hw_edited()
                self._push_matrix(include_device=True)

    @Slot(str, int)
    def setHwBalance(self, key, val):
        hw = self._st.get("hw")
        if not isinstance(hw, dict):
            return
        kind, _idx, chans = self._find_strip_channels(key)
        if kind != "out" or not chans:
            return
        bal = hw.get("out", {}).get("balance")
        if isinstance(bal, list):
            clamped = max(-100, min(100, int(val)))
            changed = False
            for ch in chans:
                if ch < len(bal):
                    bal[ch] = clamped
                    changed = True
            if changed:
                self._mark_hw_edited()
                self._push_matrix(include_device=True)

    @Slot(str, "QVariant")
    def setHwGlobal(self, field, value):
        hw = self._st.get("hw")
        if not isinstance(hw, dict):
            return
        f = str(field)
        valid_opt_keys = {row["key"] for row in self._build_hw_option_rows()}
        if f == "clock":
            hw["clock"] = str(value)
            hw["clock_edited"] = True
        elif f == "word_single":
            hw[f] = bool(value)
        elif f in valid_opt_keys or f in ("opt_out", "spdif_pro", "aes_pro"):
            cur = hw.get(f)
            if isinstance(cur, bool):
                if isinstance(value, str):
                    hw[f] = value.strip().lower() in ("1", "true", "yes", "on", "pro", "professional")
                else:
                    hw[f] = bool(value)
            elif isinstance(cur, int):
                hw[f] = int(value)
            else:
                hw[f] = value
        else:
            return
        if "edited" in hw or self._dev.bus == "FireWire":
            hw["edited"] = True
        if "clock_edited" in hw:
            hw["clock_edited"] = True
        self._mark_hw_edited()
        self._push_matrix(include_device=True)

    @Slot(str)
    def resetEq(self, key):
        fx_state, kind, targets = self._resolve_fx_targets(key)
        if fx_state is None or self._dev.fx is None:
            return
        defaults = fxmod.default_channel(self._dev.fx)
        for ch in targets:
            d = fx_state[kind][ch]
            for k, v in defaults.items():
                if k in ("lc", "lc_freq", "lc_slope", "eq") or k.startswith("eq_"):
                    d[k] = v
        self._mark_hw_edited()
        self._push_matrix(include_device=True)
        self.showToast("EQ reset to default.")

    @Slot(str)
    def resetDyn(self, key):
        fx_state, kind, targets = self._resolve_fx_targets(key)
        if fx_state is None or self._dev.fx is None:
            return
        defaults = fxmod.default_channel(self._dev.fx)
        for ch in targets:
            d = fx_state[kind][ch]
            for k, v in defaults.items():
                if k in ("dyn", "al") or k.startswith("dyn_") or k.startswith("al_"):
                    d[k] = v
        self._mark_hw_edited()
        self._push_matrix(include_device=True)
        self.showToast("Dynamics reset to default.")

    @Slot(str)
    def resetRoomEq(self, key):
        m = self._dev.fx
        if m is None or not m.room_eq:
            return
        fx_state, kind, targets = self._resolve_fx_targets(key)
        if fx_state is None or kind != "out":
            return
        rooms = fx_state.get("room", ())
        room_targets = [ch for ch in targets if ch < len(rooms)]
        if not room_targets:
            return
        for ch in room_targets:
            rooms[ch] = fxmod.default_room(m)
        self._mark_hw_edited()
        self._push_matrix(include_device=True)
        self.showToast("Room EQ reset to default.")

    @Slot(str, str, "QVariant")
    def setEqParam(self, key, field, value):
        fx_state, kind, targets = self._resolve_fx_targets(key)
        if fx_state is None:
            return
        f = str(field)
        d0 = fx_state[kind][targets[0]]
        if f in ("lc", "eq"):
            val = bool(value)
        elif f == "lc_freq":
            val = int(round(max(20, min(500, _safe_float(value, 100)))))
        elif f == "lc_slope":
            val = max(0, min(len(fxmod.SLOPES) - 1, int(value)))
        elif f in d0:
            val = _safe_float(value, d0[f])
        else:
            return
        for ch in targets:
            fx_state[kind][ch][f] = val
        self._mark_hw_edited()
        self._push_matrix(include_device=True)

    @Slot(str, int, str, float)
    def setEqBand(self, key, bandIdx, field, value):
        fx_state, kind, targets = self._resolve_fx_targets(key)
        if fx_state is None:
            return
        b = int(bandIdx) + 1
        if b not in (1, 2, 3):
            return
        f = str(field)
        prefix = {"type": "t", "gain": "g", "freq": "f", "q": "q"}.get(f)
        if prefix is None:
            return
        param_key = f"{prefix}{b}"
        m = self._dev.fx
        spec = next((p for p in m.params(fxmod.EQ) if p[0] == param_key), None)
        if spec is None:
            return
        _, _scale, lo, hi, _default = spec
        v = max(lo, min(hi, _safe_float(value, lo)))
        val = int(round(v)) if isinstance(lo, int) else round(v, 2)
        for ch in targets:
            fx_state[kind][ch][f"eq_{param_key}"] = val
        self._mark_hw_edited()
        self._push_matrix(include_device=True)

    @Slot(str, str, "QVariant")
    def setDynParam(self, key, field, value):
        fx_state, kind, targets = self._resolve_fx_targets(key)
        if fx_state is None:
            return
        f = str(field)
        if f in ("dyn", "al"):
            val = bool(value)
            for ch in targets:
                fx_state[kind][ch][f] = val
            self._mark_hw_edited()
            self._push_matrix(include_device=True)
            return
        m = self._dev.fx
        for sec, prefix in ((fxmod.DYNAMICS, "dyn"), (fxmod.AUTOLEVEL, "al")):
            short = f.removeprefix(f"{prefix}_")
            spec = next((p for p in m.params(sec) if p[0] == short), None)
            if spec is not None and (f == short or f.startswith(f"{prefix}_")):
                _, _scale, lo, hi, _default = spec
                v = max(lo, min(hi, _safe_float(value, lo)))
                val = int(round(v)) if isinstance(lo, int) else round(v, 2)
                for ch in targets:
                    fx_state[kind][ch][f"{prefix}_{short}"] = val
                self._mark_hw_edited()
                self._push_matrix(include_device=True)
                return

    @Slot(str, str, "QVariant")
    def setRoomEqParam(self, key, field, value):
        m = self._dev.fx
        if m is None or not m.room_eq:
            return
        fx_state, kind, targets = self._resolve_fx_targets(key)
        if fx_state is None or kind != "out":
            return
        rooms = fx_state.get("room", ())
        room_targets = [ch for ch in targets if ch < len(rooms)]
        if not room_targets:
            return
        f = str(field)
        if f == "on":
            val = bool(value)
        elif f == "delay":
            val = round(max(fxmod.ROOM_DELAY[2], min(fxmod.ROOM_DELAY[3], _safe_float(value, 0.0))), 2)
        elif f == "volcal":
            val = round(max(fxmod.VOLUME_CAL[2], min(fxmod.VOLUME_CAL[3], _safe_float(value, 0.0))), 2)
        else:
            return
        for ch in room_targets:
            rooms[ch][f] = val
        self._mark_hw_edited()
        self._push_matrix(include_device=True)

    @Slot(str, int, str, float)
    def setRoomEqBand(self, key, bandIdx, field, value):
        m = self._dev.fx
        if m is None or not m.room_eq:
            return
        fx_state, kind, targets = self._resolve_fx_targets(key)
        if fx_state is None or kind != "out":
            return
        rooms = fx_state.get("room", ())
        room_targets = [ch for ch in targets if ch < len(rooms)]
        if not room_targets:
            return
        b = int(bandIdx) + 1
        if not (1 <= b <= fxmod.ROOM_BANDS):
            return
        prefix = {"type": "t", "gain": "g", "freq": "f", "q": "q"}.get(str(field))
        if prefix is None:
            return
        param_key = f"{prefix}{b}"
        if prefix == "t" and b not in fxmod.ROOM_TYPE_BANDS:
            return
        _scale, lo, hi, _default = fxmod.room_param(m, param_key)
        v = max(lo, min(hi, _safe_float(value, lo)))
        val = int(round(v)) if isinstance(lo, int) else round(v, 2)
        for ch in room_targets:
            rooms[ch][param_key] = val
        self._mark_hw_edited()
        self._push_matrix(include_device=True)

    @Slot(str, str, "QVariant")
    def setFxUnit(self, unit, field, value):
        m = self._dev.fx
        if m is None or unit not in _FX_KEYS_ALLOWED:
            return
        hw = self._st.get("hw")
        if not isinstance(hw, dict) or not isinstance(hw.get("fx"), dict):
            return
        u = hw["fx"].get(unit)
        if not isinstance(u, dict):
            return
        f = str(field)
        if f == "on":
            u["on"] = bool(value)
        else:
            sec = fxmod.REVERB if unit == "reverb" else fxmod.ECHO
            spec = next((p for p in m.params(sec) if p[0] == f), None)
            if spec is None:
                return
            _, _scale, lo, hi, _default = spec
            v = max(lo, min(hi, _safe_float(value, lo)))
            u[f] = int(round(v)) if isinstance(lo, int) else round(v, 2)
        self._mark_hw_edited()
        self._push_matrix(include_device=True)

    @Slot(str, "QVariant")
    def setReverbParam(self, field, value):
        self.setFxUnit("reverb", field, value)

    @Slot(str, float)
    def setFxSend(self, key, db):
        if self._dev.fx is None or not isinstance(self._st.get("hw"), dict):
            return
        fx_state = self._st["hw"].get("fx")
        if not isinstance(fx_state, dict):
            return
        kind, _idx, chans = self._find_strip_channels(key)
        if kind is None or not chans:
            return
        raw = _safe_float(db, fxmod.FX_MIN_DB)
        val = None if raw <= fxmod.FX_MIN_DB else round(min(0.0, raw), 1)
        if kind in ("in", "play"):
            arr = fx_state.get("send", {}).get(kind)
            if isinstance(arr, list):
                for c in chans:
                    if c < len(arr):
                        arr[c] = val
        elif kind == "out":
            arr = fx_state.get("ret")
            if isinstance(arr, list):
                for c in chans:
                    if c < len(arr):
                        arr[c] = val
        self._mark_hw_edited()
        self._push_matrix(include_device=True)

    @Slot(str)
    def copyFx(self, key):
        fx_state, kind, ch = self._resolve_fx_target(key)
        if fx_state is None:
            return
        self._fx_clipboard = fxmod.copy_channel(fx_state, kind, ch)
        self.showToast("Copied channel FX.")

    @Slot(str)
    def pasteFx(self, key):
        if self._fx_clipboard is None:
            return
        fx_state, kind, targets = self._resolve_fx_targets(key)
        if fx_state is None:
            return
        fxmod.paste_channel(fx_state, kind, targets, self._fx_clipboard, self._dev.fx)
        self._mark_hw_edited()
        self._push_matrix(include_device=True)
        self.showToast("Pasted channel FX.")

    # ------------------------------------------------------------------ desktop audio / engine / device
    def _sync_sinks(self):
        if self._stub_engine:
            return
        try:
            if config.save_sinks(self._st, self._dev) and self._engine is not None:
                self._engine.reload_sinks()
            config.save_capture_levels(self._st, self._dev)
        except OSError:
            pass

    @Slot()
    def addDesktopOutput(self):
        eps = list(self._st.get("desktop_endpoints", []))
        pairs = sinks.playback_pairs(self._dev)
        if not pairs:
            return
        used = set()
        for ep in eps:
            if ep.get("enabled"):
                used.update(_endpoint_channels_set(ep.get("layout", sinks.NO_OUTPUT), ep.get("pairs", [])))
        chosen = next((p for p in pairs if not ({p, p + 1} & used)), None)
        if chosen is None:
            ep = sinks.new_endpoint(f"Output {len(eps) + 1}", "stereo", [pairs[0]], enabled=False)
            self.showToast("All output pairs are busy; new output added disabled.")
        else:
            ep = sinks.new_endpoint(f"Output {len(eps) + 1}", "stereo", [chosen], enabled=True)
        eps.append(ep)
        self._st["desktop_endpoints"] = sinks.checked_endpoints(eps, self._dev)
        self._sync_sinks()
        self._schedule_save()
        self._rebuild_all()

    @Slot()
    def addDesktopInput(self):
        mono, _stereo = sinks.capture_choices(self._dev)
        if not mono:
            return
        eps = list(self._st.get("desktop_endpoints", []))
        ch = mono[0][0]
        ep = sinks.new_endpoint(f"Input {len(eps) + 1}", sinks.NO_OUTPUT, [], inputs=[{"ch": ch, "stereo": False}])
        eps.append(ep)
        self._st["desktop_endpoints"] = sinks.checked_endpoints(eps, self._dev)
        self._sync_sinks()
        self._schedule_save()
        self._rebuild_all()

    def _next_free_choice(self, layout, used_chs):
        for ch in sinks.output_choices(self._dev, layout):
            if not (_endpoint_channels_set(layout, [ch]) & used_chs):
                return ch
        return None

    @Slot(str, str, "QVariant")
    def updateDesktopDevice(self, devId, field, value):
        eps = list(self._st.get("desktop_endpoints", []))
        ep = next((e for e in eps if e.get("id") == devId), None)
        if ep is None:
            return
        f = str(field)
        if f == "name":
            cleaned = sinks.clean_name(str(value or ""))
            if cleaned:
                ep["name"] = cleaned
        elif f == "enabled":
            want = bool(value)
            if want and ep.get("layout", sinks.NO_OUTPUT) != sinks.NO_OUTPUT:
                layout = ep["layout"]
                other_used = set()
                for other in eps:
                    if other is not ep and other.get("enabled"):
                        other_used.update(_endpoint_channels_set(other.get("layout", sinks.NO_OUTPUT), other.get("pairs", [])))
                new_pairs = []
                used_now = set(other_used)
                possible = True
                for p in ep.get("pairs", []):
                    need = _endpoint_channels_set(layout, [p])
                    if need & used_now:
                        alt = self._next_free_choice(layout, used_now)
                        if alt is None:
                            possible = False
                            break
                        new_pairs.append(alt)
                        used_now.update(_endpoint_channels_set(layout, [alt]))
                    else:
                        new_pairs.append(p)
                        used_now.update(need)
                if not possible:
                    ep["enabled"] = False
                    self.showToast("No free output pairs available.")
                else:
                    ep["pairs"] = new_pairs
                    ep["enabled"] = True
            else:
                ep["enabled"] = want
        elif f == "layout":
            code = str(value)
            if code in sinks.LAYOUT_NAMES:
                _name, count = sinks.LAYOUTS[sinks.LAYOUT_NAMES[code]]
                choices = sinks.output_choices(self._dev, code)
                if len(choices) >= count:
                    other_used = set()
                    for other in eps:
                        if other is not ep and other.get("enabled"):
                            other_used.update(_endpoint_channels_set(other.get("layout", sinks.NO_OUTPUT), other.get("pairs", [])))
                    picked = []
                    used_now = set(other_used)
                    for ch in choices:
                        need = _endpoint_channels_set(code, [ch])
                        if not (need & used_now):
                            picked.append(ch)
                            used_now.update(need)
                            if len(picked) == count:
                                break
                    ep["layout"] = code
                    if len(picked) == count:
                        ep["pairs"] = picked
                    else:
                        ep["pairs"] = choices[:count]
                        if ep.get("enabled"):
                            ep["enabled"] = False
                            self.showToast("Layout changed; disabled to avoid output pair collision.")
        else:
            return
        self._st["desktop_endpoints"] = sinks.checked_endpoints(eps, self._dev)
        self._sync_sinks()
        self._schedule_save()
        self._rebuild_all()

    @Slot(str, str)
    def removeDesktopSide(self, devId, side):
        eps = list(self._st.get("desktop_endpoints", []))
        ep = next((e for e in eps if e.get("id") == devId), None)
        if ep is None:
            return
        if side == "output":
            ep["layout"] = sinks.NO_OUTPUT
            ep["pairs"] = []
        elif side == "input":
            ep["inputs"] = []
        if ep["layout"] == sinks.NO_OUTPUT and not ep.get("inputs"):
            eps = [e for e in eps if e.get("id") != devId]
        self._st["desktop_endpoints"] = sinks.checked_endpoints(eps, self._dev)
        self._sync_sinks()
        self._schedule_save()
        self._rebuild_all()

    @Slot(str)
    def addDesktopInputChannel(self, devId):
        eps = list(self._st.get("desktop_endpoints", []))
        ep = next((e for e in eps if e.get("id") == devId), None)
        mono, _stereo = sinks.capture_choices(self._dev)
        if ep is None or not mono:
            return
        ep.setdefault("inputs", []).append({"ch": mono[0][0], "stereo": False})
        self._st["desktop_endpoints"] = sinks.checked_endpoints(eps, self._dev)
        self._sync_sinks()
        self._schedule_save()
        self._rebuild_all()

    @Slot(str, int, int)
    def setDesktopInputSource(self, devId, idx, ch):
        eps = list(self._st.get("desktop_endpoints", []))
        ep = next((e for e in eps if e.get("id") == devId), None)
        if ep is None:
            return
        inputs = ep.get("inputs", [])
        i = int(idx)
        if not (0 <= i < len(inputs)):
            return
        inputs[i]["ch"] = int(ch)
        self._st["desktop_endpoints"] = sinks.checked_endpoints(eps, self._dev)
        self._sync_sinks()
        self._schedule_save()
        self._rebuild_all()

    def _sync_desktop_status(self):
        if self._stub_engine:
            outs = self._st.get("desktop_endpoints", [])
            n_out = sum(1 for e in outs if e.get("enabled") and e.get("layout") != sinks.NO_OUTPUT)
            n_in = sum(1 for e in outs if e.get("enabled") and e.get("inputs"))
            self.desktopAudioLabel = "Stub preview"
            self.desktopAudioState = "ok"
            self.desktopAudioNoteOut = f"{n_out} active output device(s) in preview mode."
            self.desktopAudioNoteIn = f"{n_in} active input device(s) in preview mode."
            return
        val_html, tip = desktop_audio_status(self._dev, self._st, self._engine_status)
        plain = re.sub(r"<[^>]+>", "", val_html).replace("&nbsp;", " ").replace("●", "").strip()
        self.desktopAudioLabel = plain or "Unknown"
        low = plain.lower()
        if "linked" in low and "of" not in low:
            self.desktopAudioState = "ok"
        elif "none" in low or "unavailable" in low:
            self.desktopAudioState = "muted"
        else:
            self.desktopAudioState = "warn"
        self.desktopAudioNoteOut = str(tip or "").replace("—", "-")
        self.desktopAudioNoteIn = ""

    @Slot(str, int, int)
    def setDesktopOutputPair(self, devId, pairIdx, ch):
        eps = list(self._st.get("desktop_endpoints", []))
        ep = next((e for e in eps if e.get("id") == devId), None)
        if ep is None:
            return
        layout = ep.get("layout", sinks.NO_OUTPUT)
        pairs = list(ep.get("pairs", []))
        i = int(pairIdx)
        if not (0 <= i < len(pairs)):
            return
        new_ch = int(ch)
        if new_ch not in sinks.output_choices(self._dev, layout):
            return
        old_ch = pairs[i]
        if old_ch == new_ch:
            return
        if new_ch in pairs:
            j = pairs.index(new_ch)
            pairs[i], pairs[j] = pairs[j], pairs[i]
            ep["pairs"] = pairs
        else:
            pairs[i] = new_ch
            ep["pairs"] = pairs
            if ep.get("enabled"):
                target_chs = _endpoint_channels_set(layout, [new_ch])
                for other in eps:
                    if other is ep or not other.get("enabled"):
                        continue
                    o_layout = other.get("layout", sinks.NO_OUTPUT)
                    o_pairs = list(other.get("pairs", []))
                    o_choices = sinks.output_choices(self._dev, o_layout)
                    if not (_endpoint_channels_set(o_layout, o_pairs) & target_chs):
                        continue
                    # Gather channels occupied by everything except the slot being replaced.
                    for oi, op in enumerate(o_pairs):
                        if not (_endpoint_channels_set(o_layout, [op]) & target_chs):
                            continue
                        occupied = set(_endpoint_channels_set(layout, ep["pairs"]))
                        for e2 in eps:
                            if e2 is ep or not e2.get("enabled"):
                                continue
                            e2_layout = e2.get("layout", sinks.NO_OUTPUT)
                            for idx2, p2 in enumerate(e2.get("pairs", [])):
                                if e2 is other and idx2 == oi:
                                    continue
                                occupied.update(_endpoint_channels_set(e2_layout, [p2]))
                        if old_ch in o_choices and not (_endpoint_channels_set(o_layout, [old_ch]) & occupied):
                            o_pairs[oi] = old_ch
                        else:
                            alt = self._next_free_choice(o_layout, occupied)
                            if alt is not None:
                                o_pairs[oi] = alt
                            else:
                                other["enabled"] = False
                                self.showToast(f"Disabled {other.get('name', 'output')} to avoid collision.")
                                break
                    other["pairs"] = o_pairs
        self._st["desktop_endpoints"] = sinks.checked_endpoints(eps, self._dev)
        self._sync_sinks()
        self._schedule_save()
        self._rebuild_all()

    @Slot(str, int, bool)
    def setDesktopInputStereo(self, devId, idx, stereo):
        eps = list(self._st.get("desktop_endpoints", []))
        ep = next((e for e in eps if e.get("id") == devId), None)
        if ep is None:
            return
        inputs = ep.get("inputs", [])
        i = int(idx)
        if not (0 <= i < len(inputs)):
            return
        is_st = bool(stereo)
        inputs[i]["stereo"] = is_st
        mono_in, stereo_in = sinks.capture_choices(self._dev)
        valid_choices = [c for c, _ in (stereo_in if is_st else mono_in)]
        cur_ch = int(inputs[i].get("ch", 0))
        if valid_choices and cur_ch not in valid_choices:
            even_ch = cur_ch - (cur_ch % 2)
            inputs[i]["ch"] = even_ch if even_ch in valid_choices else valid_choices[0]
        self._st["desktop_endpoints"] = sinks.checked_endpoints(eps, self._dev)
        self._sync_sinks()
        self._schedule_save()
        self._rebuild_all()

    @Slot(str, int)
    def removeDesktopInputChannel(self, devId, idx):
        eps = list(self._st.get("desktop_endpoints", []))
        ep = next((e for e in eps if e.get("id") == devId), None)
        if ep is None:
            return
        inputs = list(ep.get("inputs", []))
        i = int(idx)
        if not (0 <= i < len(inputs)):
            return
        inputs.pop(i)
        ep["inputs"] = inputs
        if ep.get("layout") == sinks.NO_OUTPUT and not inputs:
            eps = [e for e in eps if e.get("id") != devId]
        self._st["desktop_endpoints"] = sinks.checked_endpoints(eps, self._dev)
        self._sync_sinks()
        self._schedule_save()
        self._rebuild_all()

    @Slot(int)
    def setPipeWireRate(self, rate):
        r = int(rate)
        self.pwRate = r
        if self._stub_engine:
            self.showToast(f"PipeWire sample rate preview: {r or 'Auto'}.")
            return
        err = hardware.set_pw_clock(hardware.FORCE_RATE, r)
        if err:
            self.showToast(f"Rate update failed: {err}")
        else:
            self.showToast(f"PipeWire sample rate: {'Auto' if r == 0 else f'{r / 1000:g} kHz'}.")

    @Slot(int)
    def setPipeWireQuantum(self, quantum):
        q = int(quantum)
        self.pwQuantum = q
        if self._stub_engine:
            self.showToast(f"PipeWire buffer preview: {q or 'Auto'}.")
            return
        err = hardware.set_pw_clock(hardware.FORCE_QUANTUM, q)
        if err:
            self.showToast(f"Buffer update failed: {err}")
        else:
            self.showToast(f"PipeWire buffer: {'Auto' if q == 0 else f'{q} samples'}.")

    @Slot(bool)
    def setProAudio(self, on):
        want = bool(on)
        if self._stub_engine or not self._pw_card_name:
            self.proAudio = want
            self.showToast("Pro Audio profile unavailable in stub mode.")
            return
        if want:
            target = "pro-audio"
        else:
            target = self._pw_prev_profile or self._pw_fallback_profile
            if not target:
                profiles = _query_non_pro_profiles(self._pw_card_name)
                if profiles:
                    target = self._pw_fallback_profile = profiles[0]
            if not target:
                self.showToast("No non-pro PipeWire profile available to restore.")
                return
        err = hardware.set_card_profile(self._pw_card_name, target)
        if err:
            self.showToast(f"Card profile failed: {err}")
            return
        self.proAudio = want
        self._refresh_system_audio()
        self.showToast(
            "Switched card profile to Pro Audio."
            if want else f"Switched card profile to {target}."
        )

    @Slot(bool, str, int, int, str)
    def setOscConfig(self, enabled, bindHost, portIn, portOut, targetHost):
        rem = osc_remote.remote_settings(self._st)
        en = bool(enabled)
        bhost = str(bindHost or osc_remote.DEFAULT_BIND_HOST).strip()
        if not osc_remote._valid_bind_host(bhost):
            bhost = osc_remote.DEFAULT_BIND_HOST
        pin = max(1024, min(65535, int(portIn)))
        pout = max(1, min(65535, int(portOut)))
        thost = str(targetHost or "").strip()
        rem["enabled"] = en
        rem["bind_host"] = bhost
        rem["port"] = pin
        rem["out_port"] = pout
        rem["host"] = thost
        self._st["remote"] = rem
        self.oscEnabled = en
        self.oscBindHost = bhost
        self.oscPortIn = pin
        self.oscPortOut = pout
        self.oscTargetHost = thost
        if not self._stub_engine:
            self._apply_osc_link()
        else:
            self.oscStatus = f"Preview: UDP {pin} ({bhost})" if en else "Off"
        self._schedule_save()
        self.showToast("OSC remote enabled." if en else "OSC remote disabled.")

    @Slot(bool)
    def setMackieEnabled(self, on):
        want = bool(on)
        if not want:
            if self._mackie_bridge is not None:
                self._mackie_bridge.stop()
            self.mackieEnabled = False
            self.mackieStatus = "Off"
            return
        if self._stub_engine or self._mackie_bridge is None:
            self.mackieEnabled = False
            self.mackieStatus = "Unavailable in stub mode."
            return
        ok = self._mackie_bridge.start()
        self.mackieEnabled = bool(ok)
        self.mackieStatus = self._mackie_bridge.status
        self.showToast("Mackie bridge enabled." if ok else self.mackieStatus)

    @Slot(str)
    def setMackieFocus(self, focus):
        f = "daw" if str(focus) == "daw" else "hardware"
        if self._mackie_bridge is None:
            self.mackieFocus = f
            self.mackieStatus = "Off"
            return
        if self._mackie_bridge.set_focus(f):
            self.mackieFocus = f
            self.mackieStatus = self._mackie_bridge.status
        else:
            self.showToast("Release active surface controls before switching focus.")

    @Slot()
    def refreshMackie(self):
        if self._mackie_bridge is not None and self.mackieEnabled:
            self._mackie_bridge.sync_hardware(force=True)
            self.mackieStatus = self._mackie_bridge.status
        else:
            self.mackieStatus = "Off"

    @Slot(int, int)
    def setPipeWireClock(self, rate, quantum):
        r = int(rate)
        q = int(quantum)
        self.pwRate = r
        self.pwQuantum = q
        if self._stub_engine:
            self.showToast("PipeWire clock unavailable in stub mode.")
            return
        err1 = hardware.set_pw_clock(hardware.FORCE_RATE, r)
        err2 = hardware.set_pw_clock(hardware.FORCE_QUANTUM, q)
        if err1 or err2:
            self.showToast(f"Clock update failed: {err1 or err2}")
        else:
            self.showToast(f"PipeWire clock set: {r} Hz / {q} samples.")

    @Slot(bool, float, int)
    def setMeterPrefs(self, rms, hold, overs):
        self.meterRms = bool(rms)
        self.peakHold = round(max(0.1, min(9.9, _safe_float(hold, config.PEAK_HOLD_DEFAULT))), 1)
        self.overSamples = max(1, min(10, int(overs)))
        try:
            config.save_ui(
                meter_rms=self.meterRms,
                peak_hold=self.peakHold,
                over_samples=self.overSamples,
            )
        except OSError:
            pass

    @Slot(int)
    def setMeterMode(self, mode):
        m = int(mode) & 0x3
        self.meterMode = m
        try:
            config.save_ui(meter_mode=m)
        except OSError:
            pass
        if self._engine is not None:
            self._engine.set_meter_mode(m)

    @Slot(str, bool)
    def setChannelGroupVisible(self, grp, on):
        g = str(grp)
        hidden = [x for x in self._st.get("hidden", ()) if x != g]
        if not on:
            hidden.append(g)
        self._st["hidden"] = hidden
        self._schedule_save()
        self._rebuild_all()

    @Slot(bool)
    def setCustomNames(self, on):
        val = bool(on)
        self._st["custom_names"] = val
        self.customNames = val
        self._schedule_save()
        self._rebuild_all()

    @Slot(str)
    def switchDevice(self, key):
        k = str(key)
        if k not in devices.DEVICES:
            return
        dev = devices.DEVICES[k]
        try:
            config.save_device_choice(dev)
        except OSError:
            pass
        self.deviceSwitchRequested.emit(k)
        self.showToast(f"Switching device to {dev.name}.")

    @Slot()
    def restartEngine(self):
        if self._stub_engine or self._engine is None:
            self.showToast("Engine restart skipped in stub mode.")
            return
        self.save_now()
        self.engineError = ""
        err = self._engine.stop()
        if err:
            self.engineError = str(err)
            self.showToast(f"Engine stop failed: {err}")
            return
        self._engine_up = False
        self.engineRunning = False
        self._restart_attempts = 0
        self._engine_due = time.monotonic() + 3.0
        self._restart_timer.start()

    def _poll_restart_engine(self):
        if self._shut_down or self._engine is None:
            return
        if self._engine.pid() and self._restart_attempts < 20:
            self._restart_attempts += 1
            self._restart_timer.start()
            return
        ok, msg = self._engine.start()
        self.engineError = "" if ok else str(msg)
        self._engine_due = time.monotonic() + 2.0 if ok else 0.0
        self.showToast("Engine restarted." if ok else f"Engine failed: {msg}")

    @Slot()
    def refreshSettings(self):
        self._refresh_system_audio()
        self._devices_built = False
        self._rebuild_all()

    @Slot()
    def refreshAll(self):
        self._rebuild_all()
