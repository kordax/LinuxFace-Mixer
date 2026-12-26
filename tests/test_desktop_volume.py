"""Desktop sink controls use asynchronous pactl and never touch the real sound server."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from tests.test_controls import QApplication

if QApplication:
    from PySide6.QtTest import QTest
    from openface_mixer.desktop_volume import DesktopVolume
    from openface_mixer.model import NEG_INF


@unittest.skipUnless(QApplication, "needs PySide6")
class DesktopVolumeTest(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.state = root / "state.json"
        self.state.write_text(json.dumps({
            "name": "ofm_sink_test", "volume": {"front-left": {"value": 65536},
                                                "front-right": {"value": 65536}},
            "mute": False,
        }))
        pactl = root / "pactl"
        pactl.write_text("""#!/usr/bin/python3
import json, os, sys
from pathlib import Path
p = Path(os.environ["OFM_TEST_SINK"])
s = json.loads(p.read_text())
args = sys.argv[1:]
if args[:3] == ["-f", "json", "list"]:
    print(json.dumps([s]))
elif args[0] == "set-sink-volume":
    for channel in s["volume"].values():
        channel["value"] = int(args[2])
    p.write_text(json.dumps(s))
elif args[0] == "set-sink-mute":
    s["mute"] = args[2] == "1"
    p.write_text(json.dumps(s))
else:
    sys.exit(1)
""")
        pactl.chmod(0o755)
        self.env = mock.patch.dict(os.environ, {"PATH": str(root), "OFM_TEST_SINK": str(self.state)})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.volume = DesktopVolume()
        self.addCleanup(self.close_volume)
        self.volume.watch(["ofm_sink_test"])
        self.wait_for(lambda: "ofm_sink_test" in self.volume.values)

    def close_volume(self):
        self.volume.stop()
        self.wait_for(lambda: self.volume.current is None)
        self.volume.deleteLater()

    def wait_for(self, condition):
        for _ in range(250):
            if condition():
                return
            QTest.qWait(20)
        self.fail("Timed out waiting for desktop volume")

    def test_async_volume_mute_external_change_and_zero(self):
        name = "ofm_sink_test"
        self.volume.set_volume(name, -6.0)
        self.volume.set_volume(name, -12.0)
        self.volume.set_mute(name, True)
        self.wait_for(lambda: self.volume.current is None and not self.volume.pending)
        state = json.loads(self.state.read_text())
        self.assertEqual([x["value"] for x in state["volume"].values()],
                         [round(65536 * 10 ** (-12 / 60))] * 2)
        self.assertTrue(state["mute"])
        self.assertAlmostEqual(self.volume.values[name][0], -12.0, places=2)
        state["mute"] = False
        self.state.write_text(json.dumps(state))
        self.volume.poll()
        self.wait_for(lambda: self.volume.current is None)
        self.assertFalse(self.volume.values[name][1])
        self.volume.set_volume(name, NEG_INF)
        self.wait_for(lambda: self.volume.current is None and not self.volume.pending)
        self.assertEqual(self.volume.values[name][0], NEG_INF)

    def test_command_error_is_reported_and_failed_poll_disables_device(self):
        errors = []
        self.volume.error.connect(errors.append)
        pactl = self.state.parent / "pactl"
        pactl.write_text("#!/usr/bin/python3\nimport sys\n"
                         "print('test failure', file=sys.stderr)\nsys.exit(1)\n")
        self.volume.set_volume("ofm_sink_test", -6)
        self.wait_for(lambda: self.volume.current is None)
        self.assertTrue(any("test failure" in message for message in errors))
        self.assertNotIn("ofm_sink_test", self.volume.values)

    def test_pause_and_resume_control_polling(self):
        self.assertTrue(self.volume.timer.isActive())
        self.volume.pause()
        self.assertFalse(self.volume.timer.isActive())
        self.assertFalse(self.volume._poll_debounce.isActive())
        with mock.patch.object(self.volume, "_start") as start:
            self.volume.poll()
            start.assert_not_called()
        self.volume.resume()
        self.assertTrue(self.volume.timer.isActive())
        self.wait_for(lambda: self.volume.current is None)

    def test_empty_volume_dict_does_not_wipe_other_sinks(self):
        sinks = [
            {"name": "sink_empty", "volume": {}, "mute": False},
            {"name": "sink_good", "volume": {"front-left": {"value": 65536}}, "mute": True},
        ]
        pactl = self.state.parent / "pactl"
        pactl.write_text(f"#!/usr/bin/python3\nimport json\nprint({json.dumps(json.dumps(sinks))})\n")
        errors = []
        self.volume.error.connect(errors.append)
        self.volume.watch(["sink_empty", "sink_good"])
        self.wait_for(lambda: self.volume.current is None)
        self.assertEqual(errors, [])
        self.assertNotIn("sink_empty", self.volume.values)
        self.assertIn("sink_good", self.volume.values)
        self.assertAlmostEqual(self.volume.values["sink_good"][0], 0.0, places=2)
        self.assertTrue(self.volume.values["sink_good"][1])

    def test_pending_commands_run_fifo_and_coalesce_followup_poll(self):
        log_file = self.state.parent / "cmd_log.txt"
        pactl = self.state.parent / "pactl"
        pactl.write_text(f"""#!/usr/bin/python3
import json, sys, time
from pathlib import Path
with open({str(log_file)!r}, "a") as f:
    f.write(" ".join(sys.argv[1:]) + "\\n")
if sys.argv[1:4] == ["-f", "json", "list"]:
    print(json.dumps([
        {{"name": "s1", "volume": {{"fl": {{"value": 65536}}}}, "mute": False}},
        {{"name": "s2", "volume": {{"fl": {{"value": 65536}}}}, "mute": False}},
    ]))
else:
    time.sleep(0.03)
""")
        self.volume.watch(["s1", "s2"])
        self.wait_for(lambda: self.volume.current is None)
        log_file.write_text("")
        # First command starts immediately; next three queue in FIFO order
        self.volume.set_volume("s1", -6.0)
        self.volume.set_mute("s1", True)
        self.volume.set_volume("s2", -12.0)
        self.volume.set_mute("s2", True)
        self.wait_for(lambda: self.volume.current is None and not self.volume.pending)
        # Immediately after sets finish, follow-up poll is debounced, not yet spawned
        lines = log_file.read_text().splitlines()
        self.assertEqual([line.split()[:2] for line in lines], [
            ["set-sink-volume", "s1"],
            ["set-sink-mute", "s1"],
            ["set-sink-volume", "s2"],
            ["set-sink-mute", "s2"],
        ])
        self.assertTrue(self.volume._poll_debounce.isActive())
        # Wait for the single coalesced follow-up poll to run
        self.wait_for(lambda: not self.volume._poll_debounce.isActive()
                      and self.volume.current is None
                      and len(log_file.read_text().splitlines()) >= 5)
        all_lines = log_file.read_text().splitlines()
        self.assertEqual(all_lines[-1], "-f json list sinks")
        self.assertEqual(len(all_lines), 5)

    def test_failed_to_start_stops_timer_and_emits_single_error(self):
        errors = []
        self.volume.error.connect(errors.append)
        (self.state.parent / "pactl").unlink()
        self.volume.poll()
        self.wait_for(lambda: not self.volume.timer.isActive())
        self.assertEqual(len(errors), 1)
        self.assertIn("unavailable", errors[0].lower())
        self.assertEqual(self.volume.values, {})
        # Further polls do nothing once unavailable
        self.volume.poll()
        QTest.qWait(40)
        self.assertEqual(len(errors), 1)
