"""Tests for the 7 switchable themes, unified toggleable workspace panels,
Horizontal Blade Mode, Always-in-Tray real-time Mini-Mixer, HiDPI scales,
and non-destructive UCX II first-launch adoption.
"""
import os
import unittest
from unittest import mock

from openface_mixer import config, control_room
from openface_mixer.devices import DEVICES
from tests.test_controls import WindowCase

try:
    from openface_mixer import theme
except ImportError:
    theme = None

os.environ["QT_QPA_PLATFORM"] = "offscreen"


@unittest.skipUnless(theme is not None, "needs PySide6")
class ThemesAndPanelsTest(WindowCase):
    device = "ucx2"

    def test_default_theme_is_obsidian_vector_and_all_7_switch_live(self):
        self.assertEqual(theme.DEFAULT_THEME, "obsidian_vector")
        self.assertEqual(len(theme.THEMES), 7)
        expected_keys = (
            "obsidian_vector",
            "ucx2_faceplate",
            "copper_analog",
            "cacao_espresso",
            "horizontal_blade",
            "switchpoint_ghost",
            "focus_inspector",
        )
        self.assertEqual(tuple(theme.THEMES.keys()), expected_keys)
        for key in expected_keys:
            with self.subTest(theme=key):
                self.w.set_theme(key, apply_defaults=True)
                self.settle()
                self.assertEqual(self.w.active_theme, key)
                self.assertEqual(theme.current().key, key)
                self.assertEqual(self.w.theme_combo.currentData(), key)
                self.assertEqual(self.w.settings.theme_combo.currentData(), key)
                self.assertEqual(config.load_theme(), key)
        # Restore default theme
        self.w.set_theme("obsidian_vector", apply_defaults=True)
        self.settle()

    def test_all_5_unified_panels_toggle_independently_in_every_theme(self):
        self.w.show()
        self.settle()
        for key in ("obsidian_vector", "ucx2_faceplate", "cacao_espresso"):
            self.w.set_theme(key, apply_defaults=True)
            self.settle()
            for pkey in config.PANEL_KEYS:
                self.w.set_panel_visible(pkey, True)
                self.settle()
                self.assertTrue(self.w.panel_state[pkey])
                if pkey == "rail":
                    self.assertTrue(self.w.left_rail.isVisible())
                elif pkey == "faceplate":
                    self.assertTrue(self.w.faceplate.isVisible())
                elif pkey == "inspector":
                    self.assertTrue(self.w.inspector.isVisible())
                elif pkey == "monitor_dock":
                    self.assertTrue(self.w.monitor_dock.isVisible())
                elif pkey == "blade":
                    self.assertTrue(self.w.row_in.blade_mode)
                self.w.set_panel_visible(pkey, False)
                self.settle()
                self.assertFalse(self.w.panel_state[pkey])
        self.w.set_theme("obsidian_vector", apply_defaults=True)

    def test_panel_controls_mutate_real_ucx2_state(self):
        self.w.show()
        self.w.set_panel_visible("faceplate", True)
        self.w.set_panel_visible("inspector", True)
        self.w.set_panel_visible("monitor_dock", True)
        self.settle()
        # Focus input 0 via faceplate
        self.w.focus_strip_key("in:0")
        self.assertEqual(self.w._focused_key, "in:0")
        # Toggle dim and mono via commands
        cr = control_room.control_room(self.w.st)
        before_dim = cr["dim"]
        self.w.command("dim")
        self.assertEqual(cr["dim"], not before_dim)
        before_mono = cr.get("mono", False)
        self.w.command("mono")
        self.assertEqual(cr.get("mono", False), not before_mono)
        # Restore
        self.w.command("dim")
        self.w.command("mono")

    def test_mini_mixer_keeps_live_meters_running_while_main_hidden(self):
        self.w.hide()
        self.settle()
        self.assertFalse(self.w._meter_timer.isActive())
        self.w.command("mini-mixer")
        self.settle()
        self.assertTrue(self.w.mini_mixer.isVisible())
        self.assertTrue(self.w._meter_timer.isActive())
        self.assertEqual(self.w._meter_timer.interval(), 33)
        src = [0.25] * 72
        out = [0.5] * 36
        self.w.mini_mixer.update_meters(src, out, src, out)
        self.w.mini_mixer.update_telemetry(
            {"processing": True, "rate": 48000, "hw": "active", "hw_nodes": 12},
            (0.32, 0),
        )
        self.w.command("mini-mixer")
        self.settle()
        self.assertFalse(self.w.mini_mixer.isVisible())
        self.assertFalse(self.w._meter_timer.isActive())

    def test_ui_scales_include_required_hidpi_steps(self):
        for s in (0.5, 0.75, 1.0, 1.25, 1.5):
            self.assertIn(s, config.UI_SCALES)

    def test_non_destructive_ucx2_first_launch_defers_push_until_adoption(self):
        from openface_mixer import app
        ucx2 = DEVICES["ucx2"]
        with mock.patch.object(config.state_file(ucx2).__class__, "exists", return_value=False), \
                mock.patch.object(app.MainWindow, "ensure_engine"), \
                mock.patch.object(app.MainWindow, "push_matrix") as push_spy, \
                mock.patch.object(app.Engine, "status", return_value=None):
            w = app.MainWindow(ucx2)
            self.addCleanup(w.deleteLater)
            self.assertFalse(w.st["hw"]["hw_edited"])
            push_spy.assert_not_called()
            # Simulate incoming hardware readback event (e.g. PH 7 vol = -8.5 dB)
            with mock.patch.object(w.engine, "read_hw_events",
                                   return_value=[(0x0680, (-85) & 0xFFFF)]):
                self.assertTrue(w._apply_hw_events())
            self.assertTrue(w.st["hw"]["hw_edited"])
            self.assertAlmostEqual(w.st["out"][3]["gain"], -8.5, places=1)
            w.close()


if __name__ == "__main__":
    unittest.main()
