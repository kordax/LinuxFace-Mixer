"""Client side of the shared-memory link to openface-mixer-engine (see engine/shm_layout.h)."""
import mmap
import os
import shutil
import struct
import subprocess
import time
from array import array
from pathlib import Path

from .config import CACHE_DIR, N_DEV_CMD
from .devices import DEFAULT
from .model import N_IN, N_OUT, N_PLAY, N_SRC

ENGINE_BINARY = "openface-mixer-engine"
SYSTEMCTL_TIMEOUT = 5
LOG_MAX_BYTES = 1024 * 1024

# Must match struct ofm_shm in engine/shm_layout.h (v19)
SHM_MAGIC = 0x584D464F
SHM_VERSION = 19
HDR_SIZE = 64
HDR_MAGIC, HDR_VERSION, HDR_N_SRC, HDR_N_OUT, HDR_HEARTBEAT, HDR_RATE, HDR_PID = 0, 1, 2, 3, 4, 5, 6
HDR_HW_STATE, HDR_HW_NODES, HDR_HW_LEVELS, HDR_SINK_LINKED, HDR_DEV_STATUS = 7, 8, 9, 10, 11
HDR_DEV_STATUS2, HDR_GUI_HEARTBEAT = 12, 13
HDR_EXIT_WHEN_IDLE = 14
HDR_METER_MODE = 15

# Meter mode bits (HDR_METER_MODE at offset 60, matching OFM_METER_* in shm_layout.h):
# bit 0: 1 = inputs post-FX (subid 1), 0 = inputs pre-FX (subid 4)
# bit 1: 1 = outputs pre-fader (subid 3), 0 = outputs post-fader (subid 5)
METER_IN_POST_FX = 1 << 0
METER_OUT_PRE_FADER = 1 << 1
METER_MODES = (
    ("In Post-FX / Out Pre-Fader", METER_IN_POST_FX | METER_OUT_PRE_FADER),
    ("In Post-FX / Out Post-Fader", METER_IN_POST_FX),
    ("In Pre-FX / Out Pre-Fader", METER_OUT_PRE_FADER),
    ("In Pre-FX / Out Post-Fader", 0),
)
HW_EV_REG = 0x01

OFF_GAIN = HDR_SIZE
OFF_OUT_GAIN = OFF_GAIN + N_OUT * N_SRC * 4
OFF_PEAK_SRC = OFF_OUT_GAIN + N_OUT * 4
OFF_PEAK_OUT = OFF_PEAK_SRC + N_SRC * 4
OFF_DEV_CONFIG = OFF_PEAK_OUT + N_OUT * 4
OFF_DEV_CMD = OFF_DEV_CONFIG + 4
OFF_RMS_SRC = OFF_DEV_CMD + N_DEV_CMD * 4      # the meter extras of version 8
OFF_RMS_OUT = OFF_RMS_SRC + N_SRC * 4
OFF_OVER_SRC = OFF_RMS_OUT + N_OUT * 4
OFF_OVER_OUT = OFF_OVER_SRC + N_SRC * 4
# the PipeWire block of version 9: pw_reload (the GUI's), pw_connected, pw_nodes, pw_linked
OFF_PW = OFF_OVER_OUT + N_OUT * 4
OFF_CAPTURE_GAIN = OFF_PW + 4 * 4
DESKTOP_PLAY_WORDS = (N_PLAY + 63) // 64
DESKTOP_CAPTURE_WORDS = (N_IN * 2 + 31) // 32
OFF_DESKTOP_LINKS = OFF_CAPTURE_GAIN + N_IN * 2 * 4

# Version 19 block (seqlocks, hardware telemetry, bidirectional event ring buffer)
OFF_MATRIX_SEQ = OFF_DESKTOP_LINKS + (DESKTOP_PLAY_WORDS + DESKTOP_CAPTURE_WORDS) * 4  # 91700
OFF_DEV_SEQ = OFF_MATRIX_SEQ + 4                                                        # 91704
OFF_HW_DSP_LOAD = OFF_DEV_SEQ + 4                                                       # 91708
OFF_HW_SYNC_STATUS = OFF_HW_DSP_LOAD + 4                                                # 91712
OFF_HW_EV_HEAD = OFF_HW_SYNC_STATUS + 4                                                 # 91716
OFF_HW_EV_TAIL = OFF_HW_EV_HEAD + 4                                                     # 91720
HW_EV_CAP = 4096
HW_EV_SIZE = 8                                  # struct <IHH: reg (u32), val (u16), flags (u16)
OFF_HW_EVENTS = OFF_HW_EV_TAIL + 4                                                      # 91724
OFF_HW_EV_OVERFLOW = OFF_HW_EVENTS + HW_EV_CAP * HW_EV_SIZE                             # 124492
SHM_SIZE = OFF_HW_EV_OVERFLOW + 4                                                       # 124496

# hw_state values (DFU_STATE_* in engine/digiface_usb.h)
HW_STATES = ("starting", "no-device", "no-access", "busy", "active", "no-nodes", "error",
             "wrong-driver", "no-reply")


def _rotate_log(path):
    """Rotate standalone engine log when it exceeds LOG_MAX_BYTES."""
    try:
        if path.exists() and path.stat().st_size > LOG_MAX_BYTES:
            try:
                path.replace(path.with_suffix(path.suffix + ".1"))
            except OSError:
                with open(path, "wb"):
                    pass
    except OSError:
        pass


class Engine:
    """The engine for one device: /dev/shm/<dev.shm_name>-<uid>, systemd unit dev.service."""

    def __init__(self, dev=DEFAULT):
        self.dev = dev
        self.path = f"/dev/shm/{dev.shm_name}-{os.getuid()}"
        self.m = None
        self._dev_id = None
        self._ino = None
        self._last_hb = None
        self._last_hb_time = 0.0
        self._started = False
        self._process = None

    def close(self):
        """Unmap the shared-memory segment and clear inode tracking."""
        if self.m is not None:
            try:
                self.m.close()
            except BufferError:
                pass
            self.m = None
        self._dev_id = None
        self._ino = None

    def _reap_process(self):
        if self._process is not None and self._process.poll() is not None:
            self._process = None

    def attach(self):
        """Map the shared-memory segment if its size, magic and version match SHM_VERSION.
        Reattaches automatically if the segment was unlinked and recreated externally."""
        if self.m is not None:
            try:
                st = os.stat(self.path)
            except OSError:
                self.close()
                return False
            if (st.st_dev, st.st_ino) == (self._dev_id, self._ino) and st.st_size >= SHM_SIZE:
                return True
            self.close()
        try:
            fd = os.open(self.path, os.O_RDWR)
        except OSError:
            return False
        try:
            st = os.fstat(fd)
            if st.st_size < SHM_SIZE:
                return False
            hdr = os.pread(fd, 8, 0)
            if len(hdr) < 8:
                return False
            magic, version = struct.unpack("<2I", hdr)
            if magic != SHM_MAGIC or version != SHM_VERSION:
                return False
            self.m = mmap.mmap(fd, SHM_SIZE)
            self._dev_id = st.st_dev
            self._ino = st.st_ino
        except (OSError, ValueError, struct.error):
            self.close()
            return False
        finally:
            os.close(fd)
        return True

    def outdated(self):
        """True if an engine with an older shared-memory layout is running (needs a restart)."""
        try:
            with open(self.path, "rb") as f:
                magic, version = struct.unpack("<2I", f.read(8))
        except (OSError, struct.error):
            return False
        return magic == SHM_MAGIC and version != SHM_VERSION

    def header(self):
        if self.attach():
            return struct.unpack_from("<16I", self.m, 0)
        try:        # an older engine's segment: its header still says who runs it
            with open(self.path, "rb") as f:
                return struct.unpack("<16I", f.read(HDR_SIZE))
        except (OSError, struct.error):
            return None

    @staticmethod
    def _pid_from_header(h):
        if not h or h[HDR_MAGIC] != SHM_MAGIC or not h[HDR_PID]:
            return 0
        try:  # /proc/<pid>/comm is truncated to 15 characters
            comm = Path(f"/proc/{h[HDR_PID]}/comm").read_text().strip()
        except OSError:
            return 0
        return h[HDR_PID] if comm == ENGINE_BINARY[:15] else 0

    def pid(self):
        """The process id of the engine that runs on the segment, whatever its layout version,
        or 0 if none does."""
        return self._pid_from_header(self.header())

    def pid_alive(self, h=None):
        if h is None:
            h = self.header()
        return bool(h and h[HDR_VERSION] == SHM_VERSION and self._pid_from_header(h))

    def status(self):
        """dict with the hardware mixer state and sample rate, or None if the engine isn't
        running."""
        self._reap_process()
        h = self.header()
        if not h or not self.pid_alive(h) or self.m is None:
            return None
        _reload, pw, made, linked = struct.unpack_from("<4I", self.m, OFF_PW)
        links = struct.unpack_from(
            f"<{DESKTOP_PLAY_WORDS + DESKTOP_CAPTURE_WORDS}I", self.m, OFF_DESKTOP_LINKS)
        dsp_load, sync_status = struct.unpack_from("<2I", self.m, OFF_HW_DSP_LOAD)
        now = time.monotonic()
        if h[HDR_HEARTBEAT] != self._last_hb:
            self._last_hb, self._last_hb_time = h[HDR_HEARTBEAT], now
        return {
            "processing": now - self._last_hb_time < 1.0,
            "rate": h[HDR_RATE],
            "sink_linked": bool(h[HDR_SINK_LINKED]),
            "pipewire": bool(pw), "pw_nodes": made, "pw_linked": linked,
            "desktop_play_links": links[:DESKTOP_PLAY_WORDS],
            "desktop_capture_links": links[DESKTOP_PLAY_WORDS:],
            "hw": HW_STATES[h[HDR_HW_STATE]] if h[HDR_HW_STATE] < len(HW_STATES) else "error",
            "hw_nodes": h[HDR_HW_NODES], "hw_levels": bool(h[HDR_HW_LEVELS]),
            "dev_status": h[HDR_DEV_STATUS], "dev_status2": h[HDR_DEV_STATUS2],
            "meter_mode": h[HDR_METER_MODE],
            "dsp_load": dsp_load, "sync_status": sync_status,
        }

    def _seq_begin(self, off):
        seq, = struct.unpack_from("<I", self.m, off)
        odd = (seq + (2 if seq & 1 else 1)) & 0xFFFFFFFF
        struct.pack_into("<I", self.m, off, odd)
        return odd

    def _seq_end(self, off, odd):
        struct.pack_into("<I", self.m, off, (odd + 1) & 0xFFFFFFFF)

    def write_matrix(self, gains, out_gains):
        """gains: array('f') of N_OUT * N_SRC, out-major (model.compute_matrix);
        out_gains: array('f') of N_OUT (model.compute_out_gains).
        Protected by the matrix_seq seqlock."""
        if self.attach():
            gbytes = gains.tobytes()
            obytes = out_gains.tobytes()
            odd = self._seq_begin(OFF_MATRIX_SEQ)
            try:
                self.m[OFF_GAIN:OFF_GAIN + len(gbytes)] = gbytes
                self.m[OFF_OUT_GAIN:OFF_OUT_GAIN + len(obytes)] = obytes
            finally:
                self._seq_end(OFF_MATRIX_SEQ, odd)

    def write_device(self, block):
        """block: (configuration word, command slots) from config.device_block(), or None.
        Protected by the dev_seq seqlock."""
        if block is not None and self.attach():
            config, cmds = block
            cmd_bytes = struct.pack(f"<{N_DEV_CMD}I", *cmds)
            cfg_bytes = struct.pack("<I", config)
            odd = self._seq_begin(OFF_DEV_SEQ)
            try:
                self.m[OFF_DEV_CMD:OFF_DEV_CMD + len(cmd_bytes)] = cmd_bytes
                self.m[OFF_DEV_CONFIG:OFF_DEV_CONFIG + 4] = cfg_bytes
            finally:
                self._seq_end(OFF_DEV_SEQ, odd)

    def write_capture_gain(self, slot, gain):
        if not isinstance(slot, int) or isinstance(slot, bool) or not (0 <= slot < N_IN * 2):
            raise ValueError(f"capture gain slot out of range: {slot!r}")
        if self.attach() and self.pid_alive():
            struct.pack_into("<f", self.m, OFF_CAPTURE_GAIN + slot * 4, gain)

    def read_hw_events(self):
        """Drain pending hardware register readback events from the SHM ring buffer
        (monotonic uint32 hw_ev_tail -> hw_ev_head, indexed with & 4095).
        Returns a list of (reg, val, flags) tuples."""
        if not self.attach():
            return []
        head, tail = struct.unpack_from("<2I", self.m, OFF_HW_EV_HEAD)
        if head == tail:
            return []
        count = (head - tail) & 0xFFFFFFFF
        if count > HW_EV_CAP:
            tail = (head - HW_EV_CAP) & 0xFFFFFFFF
            count = HW_EV_CAP
        events = []
        mask = HW_EV_CAP - 1
        for i in range(count):
            slot = (tail + i) & mask
            events.append(struct.unpack_from("<IHH", self.m, OFF_HW_EVENTS + slot * HW_EV_SIZE))
        struct.pack_into("<I", self.m, OFF_HW_EV_TAIL, head)
        return events

    def read_hw_telemetry(self):
        """Return (dsp_load, sync_status) from shared memory, or (0, 0) when not attached."""
        if not self.attach():
            return 0, 0
        return struct.unpack_from("<2I", self.m, OFF_HW_DSP_LOAD)

    def set_meter_mode(self, mode):
        """Set the header meter_mode word (bit 0: inputs post-FX vs pre-FX; bit 1: outputs
        pre-fader vs post-fader)."""
        mode = int(mode) & 0x3
        if self.attach():
            struct.pack_into("<I", self.m, 4 * HDR_METER_MODE, mode)
            return True
        return False

    def reload_sinks(self):
        """Tell the engine to read sinks.conf again (config.save_sinks wrote it)."""
        if self.attach():
            n, = struct.unpack_from("<I", self.m, OFF_PW)
            struct.pack_into("<I", self.m, OFF_PW, (n + 1) & 0xFFFFFFFF)

    def exit_when_idle(self, enabled):
        """Ask the running engine to exit when no desktop ports or playback links remain."""
        self._reap_process()
        if self.pid_alive():
            struct.pack_into("<I", self.m, 4 * HDR_EXIT_WHEN_IDLE, int(enabled))
        elif enabled and self._started:
            return self.stop()  # cancel an engine which has not published its segment yet
        return None

    def read_peaks(self):
        """Returns (source peaks, output peaks, source RMS, output RMS, source overs, output
        overs) as floats (levels linear, overs the consecutive full-scale samples counted) and
        resets the max-hold, or six Nones. Each call moves the GUI heartbeat: the engine reads
        the device's meters at the full rate only while someone keeps asking for them, so
        nothing else has to tell it."""
        if not self.attach():
            return (None,) * 6
        beat, = struct.unpack_from("<I", self.m, 4 * HDR_GUI_HEARTBEAT)
        struct.pack_into("<I", self.m, 4 * HDR_GUI_HEARTBEAT, (beat + 1) & 0xFFFFFFFF)
        got = tuple(array("f", self.m[off:off + n * 4]) for off, n in (
            (OFF_PEAK_SRC, N_SRC), (OFF_PEAK_OUT, N_OUT), (OFF_RMS_SRC, N_SRC),
            (OFF_RMS_OUT, N_OUT), (OFF_OVER_SRC, N_SRC), (OFF_OVER_OUT, N_OUT)))
        self.m[OFF_PEAK_SRC:OFF_PEAK_OUT + N_OUT * 4] = bytes((N_SRC + N_OUT) * 4)
        self.m[OFF_RMS_SRC:OFF_PW] = bytes(OFF_PW - OFF_RMS_SRC)
        return got

    # Process management
    @staticmethod
    def checkout_binary():
        """A checkout runs its own build, rather than a potentially older installed service."""
        root = Path(__file__).resolve().parent.parent
        return str(root / "engine" / ENGINE_BINARY) if (root / ".git").exists() else None

    @staticmethod
    def binary():
        return shutil.which(ENGINE_BINARY)

    def has_service(self):
        try:
            return subprocess.run(
                ["systemctl", "--user", "cat", self.dev.service],
                capture_output=True, timeout=SYSTEMCTL_TIMEOUT,
            ).returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    def set_login_start(self, enabled):
        """Enable or disable login startup without starting or stopping the current engine."""
        try:
            if not self.has_service():
                return ("Desktop Audio will not start at login: install the engine user service"
                        if enabled else None)
            action = "enable" if enabled else "disable"
            p = subprocess.run(["systemctl", "--user", action, self.dev.service],
                               capture_output=True, text=True, timeout=SYSTEMCTL_TIMEOUT)
            if p.returncode:
                return (f"Could not configure engine login startup: "
                        f"{p.stderr.strip() or self.dev.service}")
            if enabled:
                p = subprocess.run(["systemctl", "--user", "is-enabled", self.dev.service],
                                   capture_output=True, text=True, timeout=SYSTEMCTL_TIMEOUT)
                if p.returncode or p.stdout.strip() != "enabled":
                    detail = p.stderr.strip() or p.stdout.strip() or "unknown service state"
                    return (f"Desktop Audio will not start at login ({detail}): "
                            "install or update the engine user service")
        except (OSError, subprocess.SubprocessError) as e:
            return f"Could not configure engine login startup: {e}"
        return None

    def start(self):
        self._reap_process()
        b = self.checkout_binary()
        if b:
            if not Path(b).is_file() or not os.access(b, os.X_OK):
                return False, f"{b} not found or not executable - run 'make engine' first"
        elif self.has_service():
            try:
                p = subprocess.run(["systemctl", "--user", "start", self.dev.service],
                                   capture_output=True, text=True, timeout=SYSTEMCTL_TIMEOUT)
            except (OSError, subprocess.SubprocessError) as e:
                return False, f"Could not start engine: {e}"
            if p.returncode:
                return False, p.stderr.strip() or f"Could not start {self.dev.service}"
            self._started = True
            return True, "started via systemd"
        else:
            b = self.binary()
        if not b:
            return False, f"{ENGINE_BINARY} not found - run 'make install' or 'make' first"
        try:
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            log_path = CACHE_DIR / f"engine-{self.dev.key}.log"
            _rotate_log(log_path)
            with open(log_path, "ab") as log:
                self._process = subprocess.Popen([b, "--device", self.dev.key],
                                                 stdout=log, stderr=log,
                                                 stdin=subprocess.DEVNULL, start_new_session=True)
        except OSError as e:
            return False, f"Could not start engine: {e}"
        self._started = True
        return True, f"started {b}"

    def stop(self):
        self._reap_process()
        if self.has_service():
            try:
                p = subprocess.run(["systemctl", "--user", "stop", self.dev.service],
                                   capture_output=True, text=True, timeout=SYSTEMCTL_TIMEOUT)
            except (OSError, subprocess.SubprocessError) as e:
                return f"Could not stop engine service: {e}"
            if p.returncode:
                return p.stderr.strip() or f"Could not stop {self.dev.service}"
        pid = self.pid()    # may be a standalone engine, even when a service is installed
        if pid:
            try:
                os.kill(pid, 15)
            except ProcessLookupError:
                pass
            except OSError as e:
                return f"Could not stop engine: {e}"
        elif self._process is not None and self._process.poll() is None:
            try:
                self._process.terminate()
                try:
                    self._process.wait(timeout=1)
                except subprocess.SubprocessError:
                    pass
                self._reap_process()
            except ProcessLookupError:
                self._process = None
            except OSError as e:
                return f"Could not stop engine: {e}"
        return None
