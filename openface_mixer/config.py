"""Where things live on disk, and loading/saving the mixer state.

Each device has its own state, matrix and presets: the Digiface's in the config directory itself
(where they always were), other devices' in a subdirectory named after the device key.
"""
import copy
import fcntl
import json
import math
import os
import shutil
import struct
import threading
import time
from pathlib import Path

from . import APP_ID
from . import control_room, sinks
from .devices import DEFAULT, DEVICES, UFX_INPUT_DEVICES
from .model import (
    clear_sends_outside, compute_matrix, compute_out_gains, is_index, is_num, upgrade_state,
)

LEGACY_APP_ID = "openface-mixer"
LEGACY_APP_IDS = ("linuxmix", "openface-mixer")


def default_config_dir(base=None, app_id=None, legacy_app_id=None):
    """Resolve the user config directory while preserving existing mixes across app renames.

    Rule: use <base>/<app_id> (e.g. ~/.config/linuxface-mixer) unless it does not exist yet
    and a legacy config dir (~/.config/linuxmix, then ~/.config/openface-mixer) already exists,
    in which case keep using the existing legacy directory seamlessly so user mixes are kept.
    """
    root = Path(base) if base is not None else Path(
        os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    )
    aid = APP_ID if app_id is None else app_id
    preferred = root / aid
    if preferred.exists():
        return preferred
    candidates = (legacy_app_id,) if legacy_app_id is not None else LEGACY_APP_IDS
    for cand in candidates:
        if cand and cand != aid:
            legacy = root / cand
            if legacy.exists():
                return legacy
    return preferred


CONFIG_DIR = default_config_dir()
CACHE_DIR = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / APP_ID

MATRIX_MAGIC = 0x354D464F                   # "OFM5", see engine/matrix_file.c
DEVICE_MAGIC = 0x3244464F                   # "OFD2": device settings block after the gains
N_DEV_CMD = 4096                            # OFM_N_DEV_CMD in engine/shm_layout.h
DEVICE_FILE = CONFIG_DIR / "device"         # key of the device the GUI opened last
UI_FILE = CONFIG_DIR / "ui.json"            # UI scale, shared by all devices
# what reading and parsing a missing, unreadable or damaged JSON file can raise
BAD_FILE = (OSError, ValueError, RecursionError)

UI_SCALE_DEFAULT = 1.0
UI_SCALE_MIN, UI_SCALE_MAX = 0.5, 3.0
UI_SCALES = (0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0)
PEAK_HOLD_DEFAULT = 1.5
PEAK_HOLDS = (0.5, 1.0, 1.5, 2.0, 3.0, 5.0, 9.9)   # seconds, offered in the settings
PANEL_KEYS = ("rail", "faceplate", "inspector", "monitor_dock", "blade")


def device_dir(dev=DEFAULT):
    return CONFIG_DIR / dev.config_subdir if dev.config_subdir else CONFIG_DIR


def state_file(dev=DEFAULT):
    return device_dir(dev) / "state.json"         # full GUI state (mix + UI bits)


def matrix_file(dev=DEFAULT):
    return device_dir(dev) / "matrix.bin"         # gains, read by the engine at startup


def sinks_file(dev=DEFAULT):
    return device_dir(dev) / "sinks.conf"         # selected ports for the aggregate virtual sink


def presets_file(dev=DEFAULT):
    return device_dir(dev) / "presets.json"       # the 8 snapshot slots


def channel_fx_presets_file():
    return CONFIG_DIR / "channel-fx-presets.json"  # shared across supported interfaces


def previous_mix_file(dev=DEFAULT):
    return device_dir(dev) / "previous-mix.json"  # the mix before the last recall, import or reset


def backup_file(path):
    return path.with_suffix(path.suffix + ".bak")


def _fsync_dir(directory):
    try:
        dir_fd = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(dir_fd)
    except OSError:
        pass
    finally:
        os.close(dir_fd)


def _unique_tmp(path):
    return path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")


def atomic_write(path, data, keep_backup=False):
    """Write data to path so that a crash or power cut leaves either the old file or the new
    one, never a part of one: to a unique temporary file, synced to disk, then renamed over
    path, followed by fsync on the parent directory.
    When keep_backup is True, the existing target is copied atomically to backup_file(path)
    before replacing path, so there is zero window where path is missing."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = _unique_tmp(path)
    bak_tmp = None
    try:
        with open(tmp, "w" if isinstance(data, str) else "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if keep_backup and path.exists():
            bak = backup_file(path)
            bak_tmp = _unique_tmp(bak)
            old_bytes = path.read_bytes()
            with open(bak_tmp, "wb") as bf:
                bf.write(old_bytes)
                bf.flush()
                os.fsync(bf.fileno())
            bak_tmp.replace(bak)
            bak_tmp = None
        tmp.replace(path)
        _fsync_dir(path.parent)
    except OSError:
        tmp.unlink(missing_ok=True)
        if bak_tmp is not None:
            bak_tmp.unlink(missing_ok=True)
        raise


def _read_state(path, phones, strict):
    """The state in path, or None if it can't be read (strict: or its mix is damaged)."""
    try:
        return upgrade_state(json.loads(path.read_text()), phones, strict)
    except BAD_FILE:
        return None


def load_state(dev=DEFAULT):
    """(state, problem). The state comes from state.json or, if that can't be read or its mix
    is damaged, from state.json.bak, the save before it. With no usable backup, what can be
    kept of state.json is repaired and the rest is the default mix. problem is None, or
    "backup" or "reset" for those two cases, so the window can say what happened."""
    phones = dev.phones_pair(1)
    path = state_file(dev)
    bak = backup_file(path)
    problem = None
    st = _read_state(path, phones, True)
    if st is None:
        st = _read_state(bak, phones, True)
        if st is not None:
            problem = "backup"
            try:
                bak.replace(path)   # or the next save would keep the damaged file as the backup
            except OSError:
                pass
        else:
            problem = "reset" if path.exists() else None
            st = _read_state(path, phones, False) or upgrade_state(None, phones)
    return ready_state(st, dev), problem


def ready_state(st, dev=DEFAULT):
    """A state read with upgrade_state, finished for dev: the control room and the device
    settings checked, and no sends on channels the device doesn't have."""
    control_room.load(st, dev.phones_pair(1))
    dev.upgrade_settings(st)
    st["sinks"] = sinks.checked(st.get("sinks"), dev)
    if not isinstance(st.get("desktop_endpoints"), list):
        if st.get("desktop_playback") or st.get("desktop_capture"):     # an earlier preview's
            st["desktop_endpoints"] = sinks.migrate_playback(st.get("desktop_playback"), dev)
        else:   # a mix from before Desktop Audio, or a new one: the sinks and sources it had
            st["desktop_endpoints"] = sinks.migrate_sinks(st.get("sinks"), dev)
    legacy_capture = sinks.checked_capture_ports(st.get("desktop_capture"), dev)
    if legacy_capture and not any(isinstance(endpoint, dict) and "inputs" in endpoint
                                  for endpoint in st["desktop_endpoints"]):
        if not st["desktop_endpoints"]:
            endpoint = sinks.new_endpoint(
                "Openface Mixer", "stereo", [sinks.default_pair(dev)], enabled=False)
            endpoint["inputs"] = legacy_capture
            st["desktop_endpoints"] = [endpoint]
        else:
            st["desktop_endpoints"][0] = {
                **st["desktop_endpoints"][0],
                "inputs": st["desktop_endpoints"][0].get("inputs", []) + legacy_capture,
            }
    st["desktop_endpoints"] = sinks.checked_endpoints(st["desktop_endpoints"], dev)
    st.pop("desktop_playback", None)
    st.pop("desktop_capture", None)
    st["desktop_capture_levels"] = sinks.checked_capture_levels(st.get("desktop_capture_levels"))
    if dev.key not in UFX_INPUT_DEVICES:
        st["strip_submix"] = {}
        st["send_levels"] = {}
    clear_sends_outside(st, dev.all_channels)
    return st


def device_block(st, dev=DEFAULT):
    """The device settings words for the engine (shared memory and matrix.bin): the
    configuration word and N_DEV_CMD command slots (0 = unused). None if the device has none."""
    config, cmds = dev.device_words(st)
    if not config and not cmds:
        return None
    if len(cmds) > N_DEV_CMD:
        raise ValueError(f"{len(cmds)} device commands, the engine takes {N_DEV_CMD}")
    return config, cmds + [0] * (N_DEV_CMD - len(cmds))


def matrix_file_bytes(st, dev=DEFAULT):
    """matrix.bin: magic, gain matrix, output gains (all little-endian), then for devices with
    settings "OFD2", the configuration word, the number of command slots and the slots. Solo is left out, so an
    engine started without the GUI never comes up with channels soloed."""
    use_width = dev.key in UFX_INPUT_DEVICES or getattr(dev, "supports_width", False)
    gains, out_gains = control_room.apply(st, compute_matrix(
        st, solo=False, input_width=use_width,
        playback_width=use_width),
                                          compute_out_gains(st), talkback=False)
    data = struct.pack("<I", MATRIX_MAGIC) + gains.tobytes() + out_gains.tobytes()
    no_solo = {k: [False] * len(v) for k, v in st["solo"].items()}   # FX sends follow solo too
    block = device_block({**st, "solo": no_solo}, dev)
    if block is not None:
        config, cmds = block
        data += struct.pack(f"<III{N_DEV_CMD}I", DEVICE_MAGIC, config, N_DEV_CMD, *cmds)
    return data


def save_state(st, dev=DEFAULT):
    atomic_write(state_file(dev), json.dumps({k: v for k, v in st.items() if k != "solo"}),
                 keep_backup=True)
    atomic_write(matrix_file(dev), matrix_file_bytes(st, dev))


class AsyncStateSaver:
    """Single background daemon thread that coalesces pending state saves so os.fsync()
    never stalls the Qt main thread."""

    def __init__(self, saver=None, on_error=None, name="ofm-state-saver"):
        self._saver = saver or save_state
        self._on_error = on_error
        self._cond = threading.Condition()
        self._pending = {}
        self._busy = False
        self._closed = False
        self._thread = threading.Thread(target=self._loop, name=name, daemon=True)
        self._thread.start()

    def schedule(self, st, dev=DEFAULT):
        """Snapshot st and queue a save for dev; newer saves for the same device coalesce."""
        snap = copy.deepcopy(st)
        key = getattr(dev, "key", id(dev))
        with self._cond:
            if self._closed:
                return False
            self._pending[key] = (snap, dev)
            self._cond.notify()
            return True

    def flush(self, timeout=None):
        """Block until all currently scheduled saves have finished. Returns True if idle."""
        deadline = None if timeout is None else time.monotonic() + timeout
        with self._cond:
            while self._pending or self._busy:
                if deadline is not None:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        return False
                    self._cond.wait(remaining)
                else:
                    self._cond.wait()
            return True

    def close(self, timeout=5.0):
        """Flush pending saves and stop the background daemon thread."""
        self.flush(timeout=timeout)
        with self._cond:
            self._closed = True
            self._cond.notify_all()
        self._thread.join(timeout)

    def _loop(self):
        while True:
            with self._cond:
                while not self._pending and not self._closed:
                    self._cond.wait()
                if not self._pending and self._closed:
                    return
                key = next(iter(self._pending))
                snap, dev = self._pending.pop(key)
                self._busy = True
            try:
                self._saver(snap, dev)
            except Exception as exc:
                if self._on_error is not None:
                    try:
                        self._on_error(exc)
                    except Exception:
                        pass
            finally:
                with self._cond:
                    self._busy = False
                    if not self._pending:
                        self._cond.notify_all()


def save_sinks(st, dev=DEFAULT):
    """Write sinks.conf for the engine if the list changed. Returns True if it was written
    (the engine is then told to read it, Engine.reload_sinks)."""
    text = sinks.file_text(st["sinks"], dev, desktop_endpoints=st.get("desktop_endpoints"))
    path = sinks_file(dev)
    try:
        if path.read_text() == text:
            return False
    except (OSError, ValueError):
        pass
    atomic_write(path, text)
    return True


def save_capture_levels(st, dev=DEFAULT):
    text = sinks.capture_levels_text(
        dev, st["desktop_endpoints"], st["desktop_capture_levels"])
    path = device_dir(dev) / "capture-levels.conf"
    try:
        if path.read_text() == text:
            return
    except (OSError, UnicodeDecodeError):
        pass
    atomic_write(path, text)


def load_ui():
    """ui.json: the UI scale, the window size, whether the settings sidebar is open, the
    Updates section's two choices, the meter options and the ARC USB keys."""
    try:
        ui = json.loads(UI_FILE.read_text())
    except BAD_FILE:
        return {}
    return ui if isinstance(ui, dict) else {}


def save_ui(**changes):
    UI_FILE.parent.mkdir(parents=True, exist_ok=True)
    lock_path = UI_FILE.with_name(f".{UI_FILE.name}.lock")
    with open(lock_path, "a+") as lock_f:
        fcntl.flock(lock_f.fileno(), fcntl.LOCK_EX)
        try:
            atomic_write(UI_FILE, json.dumps({**load_ui(), **changes}))
        finally:
            fcntl.flock(lock_f.fileno(), fcntl.LOCK_UN)


def load_window():
    """(size, settings window open) of the last window, so the app reopens as it was left.
    Size is None when there is none saved. The settings window starts closed until it has
    been left open ("sidebar", the slide-out panel it replaced, is no longer read: that one
    was open from the start)."""
    ui = load_ui()
    size = ui.get("window")
    if not (isinstance(size, list) and len(size) == 2 and all(isinstance(v, int) and v > 0
                                                              for v in size)):
        size = None
    return size, ui.get("settings_open") is True


def save_window(width, height, settings_open):
    save_ui(window=[int(width), int(height)], settings_open=bool(settings_open))


def load_update_prefs():
    """(check for updates at startup, the key of the channel updates follow: "releases",
    "latest" or a preview's, see updater.CHANNELS). Saved with save_ui(update_check=...,
    update_channel=...); a preview's old key is its new one, and a channel that isn't (or is no
    longer) listed is "releases"."""
    from .updater import CHANNELS, RENAMED      # updater imports this module
    ui = load_ui()
    chosen = ui.get("update_channel")
    chosen = RENAMED.get(chosen, chosen) if isinstance(chosen, str) else chosen
    known = any(chosen == key for key, *_rest in CHANNELS)
    return ui.get("update_check") is not False, chosen if known else "releases"


def load_meter_prefs(ui=None):
    """The viewer's meter options from ui.json (or the dict ui): RMS shown, the peak hold
    time in seconds (0.1 to 9.9, as in TotalMix) and the full-scale samples in a row that
    count as an over (1 to 10). Saved with save_ui(meter_rms=..., peak_hold=...,
    over_samples=...); a missing or damaged value is its default."""
    ui = load_ui() if ui is None else ui
    hold, over = ui.get("peak_hold"), ui.get("over_samples")
    return {
        "meter_rms": ui.get("meter_rms") is not False,
        "peak_hold": round(min(9.9, max(0.1, hold)), 1) if is_num(hold) else PEAK_HOLD_DEFAULT,
        "over_samples": over if is_index(over, 11) and over else 1,
    }


def load_ui_scale():
    """The saved UI scale (1.0 = the desktop's own scale). It is applied by laying the widgets
    out larger (theme.px), not through QT_SCALE_FACTOR, so nothing is rasterised and stretched."""
    try:
        scale = float(load_ui()["scale"])
    except (ValueError, TypeError, KeyError):
        return UI_SCALE_DEFAULT
    if not math.isfinite(scale):
        return UI_SCALE_DEFAULT
    return max(UI_SCALE_MIN, min(UI_SCALE_MAX, scale))


def save_ui_scale(scale):
    scale = max(UI_SCALE_MIN, min(UI_SCALE_MAX, float(scale)))
    save_ui(scale=scale)


def load_theme():
    """Return the saved UI theme key validated against theme.THEMES."""
    from . import theme
    return theme.theme_key(load_ui().get("theme"))


def save_theme(key):
    """Persist a validated UI theme key to ui.json."""
    from . import theme
    save_ui(theme=theme.theme_key(key))


def load_panel_prefs(ui=None):
    """Return saved boolean workspace panel overrides from ui.json['panels']."""
    raw = (load_ui() if ui is None else ui).get("panels")
    if not isinstance(raw, dict):
        return {}
    return {k: bool(v) for k, v in raw.items() if k in PANEL_KEYS and isinstance(v, bool)}


def save_panel_prefs(**changes):
    """Merge valid PANEL_KEYS boolean overrides into ui.json['panels']."""
    updates = {k: bool(v) for k, v in changes.items() if k in PANEL_KEYS and isinstance(v, bool)}
    if not updates:
        return
    save_ui(panels={**load_panel_prefs(), **updates})


def load_start_in_tray(ui=None):
    """Whether plain `linuxface-mixer` launches minimized in the system tray (default: True)."""
    data = load_ui() if ui is None else ui
    return data.get("start_in_tray") is not False


def save_start_in_tray(on):
    save_ui(start_in_tray=bool(on))


def load_gpu_accel(ui=None):
    """Whether OpenGL GPU canvas acceleration is enabled (default: True)."""
    data = load_ui() if ui is None else ui
    return data.get("gpu_accel") is not False


def save_gpu_accel(on):
    save_ui(gpu_accel=bool(on))


def autostart_file():
    """Path to the Cinnamon/XDG autostart desktop entry for LinuxFace Mixer."""
    root = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return root / "autostart" / f"{APP_ID}.desktop"


def load_autostart():
    """Return True if LinuxFace Mixer is enabled in XDG/Cinnamon autostart."""
    path = autostart_file()
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return False
    enabled = True
    hidden = False
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("X-GNOME-Autostart-enabled="):
            enabled = line.split("=", 1)[1].strip().lower() not in ("false", "0", "no")
        elif line.startswith("Hidden="):
            hidden = line.split("=", 1)[1].strip().lower() in ("true", "1", "yes")
    return enabled and not hidden


def _resolve_app_exec(exec_path=None):
    if exec_path:
        return str(exec_path)
    local_bin = Path.home() / ".local" / "bin" / APP_ID
    if local_bin.is_file() and os.access(local_bin, os.X_OK):
        return str(local_bin)
    found = shutil.which(APP_ID)
    if found:
        return found
    return f"/usr/bin/{APP_ID}"


def save_autostart(enabled, exec_path=None):
    """Enable or disable the Cinnamon/XDG autostart desktop entry atomically."""
    path = autostart_file()
    stale = path.parent / "linuxmix.desktop"
    if stale != path:
        stale.unlink(missing_ok=True)
    if enabled:
        exe = _resolve_app_exec(exec_path)
        content = (
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=LinuxFace Mixer\n"
            "GenericName=RME Audio Interface Mixer\n"
            "Comment=Start LinuxFace Mixer in the system tray for RME audio interfaces\n"
            f'Exec="{exe}" --background\n'
            f"TryExec={exe}\n"
            "Icon=linuxface-mixer\n"
            "Terminal=false\n"
            "X-GNOME-Autostart-enabled=true\n"
            "X-GNOME-Autostart-Delay=2\n"
            "Categories=AudioVideo;Audio;Mixer;\n"
        )
        atomic_write(path, content)
    else:
        if path.exists():
            try:
                text = path.read_text(encoding="utf-8")
            except OSError:
                text = ""
            if "X-GNOME-Autostart-enabled=" in text:
                lines = [
                    "X-GNOME-Autostart-enabled=false"
                    if l.strip().startswith("X-GNOME-Autostart-enabled=") else l
                    for l in text.splitlines()
                ]
                atomic_write(path, "\n".join(lines) + "\n")
            else:
                path.unlink(missing_ok=True)


def load_device_choice():
    try:
        key = DEVICE_FILE.read_text().strip()
    except (OSError, ValueError):       # ValueError: damaged, not text
        return None
    return key if key in DEVICES else None


def save_device_choice(dev):
    atomic_write(DEVICE_FILE, dev.key + "\n")
