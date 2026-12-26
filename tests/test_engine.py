import os
import re
import struct
import subprocess
import tempfile
import unittest
from array import array
from pathlib import Path
from unittest import mock

from openface_mixer import engine, model as m
from openface_mixer.config import N_DEV_CMD
from openface_mixer.devices import DEVICES

LAYOUT = (Path(__file__).resolve().parent.parent / "engine" / "shm_layout.h").read_text()


class SharedMemoryTest(unittest.TestCase):
    """The GUI's side of engine/shm_layout.h (v19), on a file standing in for the segment."""

    def segment(self, version=engine.SHM_VERSION, magic=engine.SHM_MAGIC, pid=0):
        f = tempfile.NamedTemporaryFile()
        self.addCleanup(f.close)
        hdr = struct.pack("<7I", magic, version, 0, 0, 0, 0, pid)
        f.write(hdr.ljust(engine.SHM_SIZE, b"\0"))
        f.flush()
        e = engine.Engine(DEVICES["digiface"])
        e.path = f.name
        self.addCleanup(e.close)
        return e

    def test_version_matches_the_engine(self):
        version = int(re.search(r"#define OFM_SHM_VERSION (\d+)", LAYOUT).group(1))
        self.assertEqual(engine.SHM_VERSION, 19)
        self.assertEqual(engine.SHM_VERSION, version)
        cap = int(re.search(r"#define OFM_HW_EVENTS_CAP (\d+)u", LAYOUT).group(1))
        self.assertEqual(engine.HW_EV_CAP, 4096)
        self.assertEqual(engine.HW_EV_CAP, cap)
        body = re.search(r"struct ofm_shm \{(.*?)\n\};", LAYOUT, re.S).group(1)
        fields = re.findall(r"^\tuint32_t (\w+)", body, re.M)
        self.assertEqual(fields.index("gui_heartbeat"), engine.HDR_GUI_HEARTBEAT)
        self.assertEqual(fields.index("dev_status2"), engine.HDR_DEV_STATUS2)
        self.assertEqual(fields.index("exit_when_idle"), engine.HDR_EXIT_WHEN_IDLE)
        self.assertEqual(fields.index("meter_mode"), engine.HDR_METER_MODE)
        self.assertEqual(
            (engine.OFF_GAIN, engine.OFF_OUT_GAIN, engine.OFF_PEAK_SRC, engine.OFF_PEAK_OUT,
             engine.OFF_DEV_CONFIG, engine.OFF_DEV_CMD, engine.OFF_RMS_SRC, engine.OFF_RMS_OUT,
             engine.OFF_OVER_SRC, engine.OFF_OVER_OUT, engine.OFF_PW, engine.OFF_CAPTURE_GAIN,
             engine.OFF_DESKTOP_LINKS, engine.OFF_MATRIX_SEQ, engine.OFF_DEV_SEQ,
             engine.OFF_HW_DSP_LOAD, engine.OFF_HW_SYNC_STATUS, engine.OFF_HW_EV_HEAD,
             engine.OFF_HW_EV_TAIL, engine.OFF_HW_EVENTS, engine.OFF_HW_EV_OVERFLOW,
             engine.SHM_SIZE),
            (64, 70752, 71128, 71880, 72256, 72260, 88644, 89396, 89772, 90524,
             90900, 90916, 91668, 91700, 91704, 91708, 91712, 91716, 91720, 91724,
             124492, 124496),
        )
        # the meter extras, in this order after the command slots
        self.assertEqual(re.findall(r"^\tfloat (\w+)\[", body, re.M)[-4:],
                         ["rms_src", "rms_out", "over_src", "over_out"])

    def test_reading_the_meters_moves_the_heartbeat(self):
        e = self.segment()
        peak = engine.OFF_PEAK_SRC + 4 * 3
        self.assertTrue(e.attach())
        struct.pack_into("<f", e.m, peak, 0.5)
        struct.pack_into("<f", e.m, engine.OFF_RMS_SRC + 4 * 3, 0.25)
        struct.pack_into("<f", e.m, engine.OFF_RMS_OUT + 4 * 35, 0.125)
        struct.pack_into("<f", e.m, engine.OFF_OVER_OUT + 4 * 35, 3.0)
        src, out, rms_src, rms_out, over_src, over_out = e.read_peaks()
        self.assertEqual((src[3], rms_src[3], rms_out[35], over_out[35]), (0.5, 0.25, 0.125, 3))
        self.assertEqual((len(src), len(out), len(rms_src), len(rms_out), len(over_src),
                          len(over_out)), (188, 94, 188, 94, 188, 94))
        self.assertEqual(e.header()[engine.HDR_GUI_HEARTBEAT], 1)
        src, _out, rms_src, rms_out, _over_src, over_out = e.read_peaks()
        self.assertEqual((src[3], rms_src[3], rms_out[35], over_out[35]), (0, 0, 0, 0))  # reset
        self.assertEqual(e.header()[engine.HDR_GUI_HEARTBEAT], 2)
        struct.pack_into("<I", e.m, 4 * engine.HDR_GUI_HEARTBEAT, 0xFFFFFFFF)
        e.read_peaks()
        self.assertEqual(e.header()[engine.HDR_GUI_HEARTBEAT], 0)      # wraps, never overflows
        # nothing else in the header is the GUI's to write
        self.assertEqual(e.header()[:engine.HDR_GUI_HEARTBEAT],
                         (engine.SHM_MAGIC, engine.SHM_VERSION) + (0,) * 11)

    def test_seqlock_on_write_matrix_and_write_device(self):
        e = self.segment()
        self.assertTrue(e.attach())
        gains = array("f", [0.0] * (m.N_OUT * m.N_SRC))
        gains[0] = 0.5
        out_gains = array("f", [1.0] * m.N_OUT)
        e.write_matrix(gains, out_gains)
        self.assertEqual(struct.unpack_from("<I", e.m, engine.OFF_MATRIX_SEQ)[0], 2)
        self.assertEqual(struct.unpack_from("<f", e.m, engine.OFF_GAIN)[0], 0.5)
        self.assertEqual(struct.unpack_from("<f", e.m, engine.OFF_OUT_GAIN)[0], 1.0)
        # Crash recovery from odd seq advances to next even seq
        struct.pack_into("<I", e.m, engine.OFF_MATRIX_SEQ, 3)
        e.write_matrix(gains, out_gains)
        self.assertEqual(struct.unpack_from("<I", e.m, engine.OFF_MATRIX_SEQ)[0], 6)

        cmds = [0x12345678] + [0] * (N_DEV_CMD - 1)
        e.write_device((0x2040, cmds))
        self.assertEqual(struct.unpack_from("<I", e.m, engine.OFF_DEV_SEQ)[0], 2)
        self.assertEqual(struct.unpack_from("<I", e.m, engine.OFF_DEV_CONFIG)[0], 0x2040)
        self.assertEqual(struct.unpack_from("<I", e.m, engine.OFF_DEV_CMD)[0], 0x12345678)

        # Exception during mmap write must still close the seqlock to an even value
        real_m = e.m

        class FaultyBuffer(bytearray):
            def __setitem__(self, key, value):
                raise OSError("injected write failure")

        buf = FaultyBuffer(real_m[:])
        with mock.patch.object(e, "attach", return_value=True):
            e.m = buf
            with self.assertRaises(OSError):
                e.write_matrix(gains, out_gains)
            self.assertEqual(struct.unpack_from("<I", buf, engine.OFF_MATRIX_SEQ)[0], 8)
            with self.assertRaises(OSError):
                e.write_device((0x2040, cmds))
            self.assertEqual(struct.unpack_from("<I", buf, engine.OFF_DEV_SEQ)[0], 4)
            e.m = real_m

    def test_hw_events_telemetry_and_meter_mode(self):
        e = self.segment()
        self.assertTrue(e.attach())
        self.assertEqual(e.read_hw_events(), [])
        # Push 3 events into slots 4094, 4095, 0 (wrap across 4096 boundary)
        struct.pack_into("<2I", e.m, engine.OFF_HW_EV_HEAD, 4097, 4094)
        for idx, ev in ((4094, (0x3064, 3, 1)), (4095, (0x3080, 0x2406, 1)), (0, (0x0500, 0xFFAB, 1))):
            struct.pack_into("<IHH", e.m, engine.OFF_HW_EVENTS + idx * engine.HW_EV_SIZE, *ev)
        self.assertEqual(e.read_hw_events(),
                         [(0x3064, 3, 1), (0x3080, 0x2406, 1), (0x0500, 0xFFAB, 1)])
        self.assertEqual(struct.unpack_from("<I", e.m, engine.OFF_HW_EV_TAIL)[0], 4097)
        self.assertEqual(e.read_hw_events(), [])

        struct.pack_into("<2I", e.m, engine.OFF_HW_DSP_LOAD, 0x2406, 0xFFFF)
        self.assertEqual(e.read_hw_telemetry(), (0x2406, 0xFFFF))

        mode = engine.METER_IN_POST_FX | engine.METER_OUT_PRE_FADER
        self.assertTrue(e.set_meter_mode(mode))
        self.assertEqual(e.header()[engine.HDR_METER_MODE], mode)

    def test_attach_validates_magic_version_and_reattaches_on_recreate(self):
        bad_magic = self.segment(magic=0x12345678)
        self.assertFalse(bad_magic.attach())
        bad_ver = self.segment(version=engine.SHM_VERSION - 1)
        self.assertFalse(bad_ver.attach())

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "shm"
            p.write_bytes(struct.pack("<2I", engine.SHM_MAGIC, engine.SHM_VERSION).ljust(
                engine.SHM_SIZE, b"\0"))
            e = engine.Engine(DEVICES["digiface"])
            e.path = str(p)
            self.addCleanup(e.close)
            self.assertTrue(e.attach())
            old_ino = e._ino
            struct.pack_into("<I", e.m, engine.OFF_HW_DSP_LOAD, 111)
            # Recreate file at same path with a new inode
            p2 = Path(tmp) / "shm.new"
            data = bytearray(engine.SHM_SIZE)
            struct.pack_into("<2I", data, 0, engine.SHM_MAGIC, engine.SHM_VERSION)
            struct.pack_into("<I", data, engine.OFF_HW_DSP_LOAD, 222)
            p2.write_bytes(data)
            os.replace(p2, p)
            self.assertEqual(e.read_hw_telemetry(), (222, 0))
            self.assertNotEqual(e._ino, old_ino)
            e.close()
            self.assertIsNone(e.m)

    def test_status_reads_header_once_and_guards_none(self):
        e = self.segment(pid=4321)
        self.assertTrue(e.attach())
        with mock.patch.object(engine.Path, "read_text", return_value="openface-mixer-\n"), \
                mock.patch.object(e, "header", wraps=e.header) as hdr:
            s = e.status()
            self.assertIsNotNone(s)
            self.assertEqual(hdr.call_count, 1)
        # Missing segment: pid_alive() must return False without crashing
        missing = engine.Engine(DEVICES["digiface"])
        missing.path = "/nonexistent/openface-mixer-test-shm"
        self.assertFalse(missing.pid_alive())
        self.assertIsNone(missing.status())

    def test_pipewire_block(self):
        """The engine's PipeWire status, and the GUI's word that has it read sinks.conf."""
        e = self.segment()
        self.assertTrue(e.attach())
        struct.pack_into("<3I", e.m, engine.OFF_PW + 4, 1, 3, 2)
        struct.pack_into("<8I", e.m, engine.OFF_DESKTOP_LINKS, 1, 2, 4, 8, 16, 32, 64, 128)
        with mock.patch.object(e, "pid_alive", return_value=True):
            s = e.status()
        self.assertEqual((s["pipewire"], s["pw_nodes"], s["pw_linked"]), (True, 3, 2))
        self.assertEqual(s["desktop_play_links"], (1, 2))
        self.assertEqual(s["desktop_capture_links"], (4, 8, 16, 32, 64, 128))
        e.reload_sinks()
        e.reload_sinks()
        self.assertEqual(struct.unpack_from("<4I", e.m, engine.OFF_PW), (2, 1, 3, 2))
        e.read_peaks()                  # zeroes the meters up to the block, not the block
        self.assertEqual(struct.unpack_from("<4I", e.m, engine.OFF_PW), (2, 1, 3, 2))
        struct.pack_into("<I", e.m, engine.OFF_PW, 0xFFFFFFFF)
        e.reload_sinks()
        self.assertEqual(struct.unpack_from("<I", e.m, engine.OFF_PW), (0,))

    def test_capture_gain_is_written_to_its_independent_slot_and_validated(self):
        e = self.segment()
        with mock.patch.object(e, "pid_alive", return_value=True):
            e.write_capture_gain(5, 0.25)
            for bad_slot in (-1, m.N_IN * 2, m.N_IN * 2 + 5, True, "5"):
                with self.assertRaises(ValueError):
                    e.write_capture_gain(bad_slot, 0.25)
        self.assertEqual(struct.unpack_from("<f", e.m, engine.OFF_CAPTURE_GAIN + 5 * 4)[0], 0.25)

    def test_exit_request_can_be_cancelled_by_reattaching(self):
        e = self.segment()
        self.assertTrue(e.attach())
        with mock.patch.object(e, "pid_alive", return_value=True):
            e.exit_when_idle(True)
            self.assertEqual(e.header()[engine.HDR_EXIT_WHEN_IDLE], 1)
            e.exit_when_idle(False)
            self.assertEqual(e.header()[engine.HDR_EXIT_WHEN_IDLE], 0)

    def test_exit_cancels_engine_still_starting(self):
        e = self.segment()
        e._started = True
        e._process = mock.Mock()
        e._process.poll.return_value = None
        with mock.patch.object(e, "has_service", return_value=False):
            self.assertIsNone(e.exit_when_idle(True))
        e._process.terminate.assert_called_once_with()

    def test_an_engine_from_another_version(self):
        """During an update one side is older for a moment: attach() refuses the mismatched
        version so the GUI never writes into a differently laid out segment."""
        for version in (engine.SHM_VERSION - 1, engine.SHM_VERSION + 1):
            e = self.segment(version)
            self.assertTrue(e.outdated())
            self.assertFalse(e.attach())
            self.assertIsNone(e.status())
            self.assertFalse(e.pid_alive())
            self.assertEqual(e.read_peaks(), (None,) * 6)
            self.assertEqual(e.header()[engine.HDR_GUI_HEARTBEAT], 0)
            self.assertEqual(Path(e.path).stat().st_size, engine.SHM_SIZE)
        self.assertFalse(self.segment().outdated())

    def test_stop_ends_an_engine_of_another_version_too(self):
        """Without systemd the window stops the engine by the process id in the segment. An
        older engine has to go as well: the new one does not start beside it."""
        for version in (engine.SHM_VERSION - 1, engine.SHM_VERSION):
            e = self.segment(version, pid=4321)
            with mock.patch.object(e, "has_service", return_value=False), \
                    mock.patch.object(engine.os, "kill") as kill:
                with mock.patch.object(engine.Path, "read_text", return_value="openface-mixer-\n"):
                    self.assertEqual(e.pid_alive(), version == engine.SHM_VERSION)
                    e.stop()
                kill.assert_called_once_with(4321, 15)
                # the number belongs to another program by now, or to nobody: left alone
                with mock.patch.object(engine.Path, "read_text", return_value="bash\n"):
                    e.stop()
                with mock.patch.object(engine.Path, "read_text", side_effect=FileNotFoundError):
                    e.stop()
                    self.assertFalse(e.pid_alive())
                # a clean shutdown zeroes HDR_PID
                with open(e.path, "r+b") as f:
                    f.seek(4 * engine.HDR_PID)
                    f.write(struct.pack("<I", 0))
                e.stop()
                kill.assert_called_once_with(4321, 15)

    def test_stop_ends_an_older_engine_with_a_smaller_segment(self):
        """Version 7 had no meter extras: its segment is too small to map, but its header
        still names the engine to stop."""
        f = tempfile.NamedTemporaryFile()
        self.addCleanup(f.close)
        f.write(struct.pack("<7I", engine.SHM_MAGIC, 7, 0, 0, 0, 0, 4321).ljust(27396, b"\0"))
        f.flush()
        e = engine.Engine(DEVICES["digiface"])
        e.path = f.name
        with mock.patch.object(e, "has_service", return_value=False), \
                mock.patch.object(engine.os, "kill") as kill, \
                mock.patch.object(engine.Path, "read_text", return_value="openface-mixer-\n"):
            self.assertTrue(e.outdated())
            self.assertFalse(e.attach())
            self.assertIsNone(e.status())
            e.stop()
        kill.assert_called_once_with(4321, 15)
        self.assertEqual(Path(f.name).stat().st_size, 27396)    # the GUI wrote nothing to it

    def test_stop_also_ends_a_standalone_engine_when_a_service_exists(self):
        e = self.segment(engine.SHM_VERSION - 1, pid=4321)
        with mock.patch.object(e, "has_service", return_value=True), \
                mock.patch.object(engine.subprocess, "run",
                                  return_value=mock.Mock(returncode=0)) as run, \
                mock.patch.object(engine.os, "kill") as kill, \
                mock.patch.object(engine.Path, "read_text", return_value="openface-mixer-\n"):
            e.stop()
        run.assert_called_once()
        self.assertEqual(run.call_args.kwargs.get("timeout"), engine.SYSTEMCTL_TIMEOUT)
        kill.assert_called_once_with(4321, 15)

    def test_stop_reports_service_and_signal_failures(self):
        e = self.segment()
        with mock.patch.object(e, "has_service", return_value=True), \
                mock.patch.object(engine.subprocess, "run",
                                  return_value=mock.Mock(returncode=1, stderr="access denied")):
            self.assertEqual(e.stop(), "access denied")
        with mock.patch.object(e, "has_service", return_value=True), \
                mock.patch.object(engine.subprocess, "run",
                                  side_effect=subprocess.TimeoutExpired("systemctl", 5)):
            self.assertIn("timed out", e.stop())
        with mock.patch.object(e, "has_service", return_value=False), \
                mock.patch.object(e, "pid", return_value=4321), \
                mock.patch.object(engine.os, "kill", side_effect=PermissionError("denied")):
            self.assertIn("denied", e.stop())


class ServiceTest(unittest.TestCase):
    """The app starts engines on demand and configures per-device login startup."""

    def run_recorded(self, call):
        calls = []

        def run(cmd, **kw):
            self.assertEqual(kw.get("timeout"), engine.SYSTEMCTL_TIMEOUT)
            calls.append(cmd)
            return mock.Mock(returncode=0, stdout="enabled\n", stderr="")
        with mock.patch.object(engine.subprocess, "run", run):
            call()
        return [c[2:] for c in calls if c[:2] == ["systemctl", "--user"]]

    def test_start_uses_the_service_only_when_the_app_starts(self):
        for key, unit in (("digiface", "openface-mixer-engine.service"),
                          ("ff802", "openface-mixer-engine@ff802.service")):
            e = engine.Engine(DEVICES[key])
            with mock.patch.object(e, "checkout_binary", return_value=None):
                self.assertEqual(self.run_recorded(e.start), [["cat", unit], ["start", unit]])

    def test_systemctl_oserror_and_timeout_handled(self):
        e = engine.Engine(DEVICES["digiface"])
        for err in (FileNotFoundError("systemctl"), subprocess.TimeoutExpired("systemctl", 5)):
            with self.subTest(err=type(err).__name__):
                with mock.patch.object(engine.subprocess, "run", side_effect=err):
                    self.assertFalse(e.has_service())
                with mock.patch.object(e, "has_service", return_value=True), \
                        mock.patch.object(engine.subprocess, "run", side_effect=err):
                    self.assertIsNotNone(e.set_login_start(True))
                    with mock.patch.object(e, "checkout_binary", return_value=None):
                        ok, msg = e.start()
                        self.assertFalse(ok)
                        self.assertIn("Could not start engine", msg)

    def test_login_start_enables_and_disables_without_stopping(self):
        for key in ("digiface", "ff802"):
            e = engine.Engine(DEVICES[key])
            self.assertEqual(self.run_recorded(lambda: e.set_login_start(True)),
                             [["cat", e.dev.service], ["enable", e.dev.service],
                              ["is-enabled", e.dev.service]])
            self.assertEqual(self.run_recorded(lambda: e.set_login_start(False)),
                             [["cat", e.dev.service], ["disable", e.dev.service]])

    def test_login_start_reports_missing_service_and_failures(self):
        e = engine.Engine(DEVICES["digiface"])
        with mock.patch.object(e, "has_service", return_value=False):
            self.assertIn("will not start at login", e.set_login_start(True))
            self.assertIsNone(e.set_login_start(False))
        with mock.patch.object(e, "has_service", return_value=True), \
                mock.patch.object(engine.subprocess, "run",
                                  return_value=mock.Mock(returncode=1, stderr="access denied")):
            self.assertIn("access denied", e.set_login_start(True))
        with mock.patch.object(e, "has_service", side_effect=FileNotFoundError("systemctl")):
            self.assertIn("systemctl", e.set_login_start(True))

    def test_login_start_reports_static_and_runtime_only_services(self):
        e = engine.Engine(DEVICES["ufxfw"])
        for state in ("static", "enabled-runtime"):
            with self.subTest(state=state), \
                    mock.patch.object(e, "has_service", return_value=True), \
                    mock.patch.object(engine.subprocess, "run", side_effect=[
                        mock.Mock(returncode=0, stderr=""),
                        mock.Mock(returncode=0, stdout=state + "\n", stderr=""),
                    ]):
                self.assertIn("will not start at login", e.set_login_start(True))

    def test_checkout_starts_its_built_engine_and_rotates_large_log(self):
        e = engine.Engine(DEVICES["ufxfw"])
        with tempfile.TemporaryDirectory() as tmp:
            binary_path = Path(tmp) / "engine"
            binary_path.touch(mode=0o755)
            log = Path(tmp) / "engine-ufxfw.log"
            log.write_bytes(b"x" * (engine.LOG_MAX_BYTES + 10))
            self._check_checkout_start(e, str(binary_path), tmp)
            self.assertTrue((Path(tmp) / "engine-ufxfw.log.1").exists())
            self.assertEqual(log.stat().st_size, 0)

    def _check_checkout_start(self, e, path, tmp):
        with mock.patch.object(e, "checkout_binary", return_value=path) as binary, \
                mock.patch.object(e, "has_service", return_value=True), \
                mock.patch.object(engine.subprocess, "Popen") as start, \
                mock.patch.object(engine, "CACHE_DIR", Path(tmp)):
            ok, _ = e.start()
        self.assertTrue(ok)
        binary.assert_called_once_with()
        self.assertEqual(start.call_args.args[0],
                         [path, "--device", "ufxfw"])


if __name__ == "__main__":
    unittest.main()
