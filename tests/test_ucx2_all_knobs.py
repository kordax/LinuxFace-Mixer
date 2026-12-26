"""End-to-end headless Qt verification of every RME Fireface UCX II control, knob, popup,
FX panel, Room EQ, Control Room, Matrix, Snapshot, SHM readback sync, and UI performance cache.

Runs offscreen (QT_QPA_PLATFORM=offscreen) and is skipped when PySide6 is absent.
"""
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ["QT_QPA_PLATFORM"] = "offscreen"
try:
    from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
    from PySide6.QtGui import (
        QColor, QIcon, QMouseEvent, QPixmap, QWheelEvent,
    )
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import (
        QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QLabel,
        QMenu, QPushButton, QSlider, QSpinBox,
    )
except ImportError:
    QApplication = None

from tests.test_controls import WindowCase


def _mouse_event(kind, pos, button, buttons, modifiers=None):
    if modifiers is None:
        modifiers = Qt.NoModifier
    pt = QPointF(pos)
    return QMouseEvent(kind, pt, pt, button, buttons, modifiers)


def _wheel_event(pos, delta_y, modifiers=None):
    if modifiers is None:
        modifiers = Qt.NoModifier
    pt = QPointF(pos)
    return QWheelEvent(pt, pt, QPoint(0, 0), QPoint(0, delta_y),
                       Qt.NoButton, modifiers, Qt.NoScrollPhase, False)


@unittest.skipUnless(QApplication, "needs PySide6")
class UCX2AllKnobsTest(WindowCase):
    device = "ucx2"

    def setUp(self):
        from openface_mixer import control_room, fx
        self.st = self.w.st
        self.cr = control_room.control_room(self.st)
        # Ensure clean baseline between tests
        for panel in list(self.w.fx_panels.values()):
            panel.close()
        self.settle()
        self.w.tabs.setCurrentIndex(0)
        self.cr.update(main=0, main_b=control_room.NO_PAIR, phones=[3],
                       dim=False, mono=False, speaker_b=False,
                       talkback=False, ext_in=False, encoder="main")
        self.w.cue = None
        self.st["trim"] = False
        self.st["hidden"] = []
        self.st["selected"] = 0
        self.st["hw"] = self.w.dev.proto.default_settings()
        self.st["hw"]["fx"] = fx.default_settings(self.w.dev.fx)
        for out in self.st["out"]:
            out["gain"] = 0.0
            out["mute"] = False
        for kind in ("in", "play"):
            self.st["mute"][kind][:] = [False] * len(self.st["mute"][kind])
            self.st["solo"][kind][:] = [False] * len(self.st["solo"][kind])
            self.st["stereo"][kind][:] = [True] * len(self.st["stereo"][kind])
        self.st["names"].clear()
        self.st["colors"].clear()
        self.st["icons"].clear()
        self.st["groups"].clear()
        self.st["input_width"][:] = [1.0] * len(self.st["input_width"])
        self.st["play_width"][:] = [1.0] * len(self.st["play_width"])
        self.w.rebuild_all()
        self.w.refresh_control_mixer()
        self.w.select_out(0, by_pair=True)
        self.settle()

    # ------------------------------------------------------------------ branding & runtime dir
    def test_linuxface_mixer_branding_icon_and_runtime_dir(self):
        from openface_mixer import APP_ID, APP_NAME, app
        self.assertEqual(APP_NAME, "LinuxFace Mixer")
        self.assertEqual(APP_ID, "linuxface-mixer")
        icon_path = app.app_icon_path()
        self.assertEqual(icon_path.name, "linuxface-mixer.svg")
        self.assertTrue(icon_path.is_file())
        pm = QPixmap(str(icon_path))
        self.assertFalse(pm.isNull())
        self.assertGreater(pm.width(), 0)
        icon = QIcon(str(icon_path))
        self.assertFalse(icon.isNull())
        wordmark = app.brand_wordmark_html()
        self.assertIn("LINUXFACE", wordmark)
        self.assertIn("MIXER", wordmark)

        with tempfile.TemporaryDirectory() as td:
            with mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": td}):
                rdir = app.runtime_dir()
                self.assertEqual(rdir, Path(td) / APP_ID)
                mode = stat.S_IMODE(rdir.stat().st_mode)
                self.assertEqual(mode, 0o700)
                sock = app.socket_name(self.w.dev)
                self.assertTrue(sock.startswith(str(rdir)))
            # When XDG_RUNTIME_DIR is unset, falls back to private XDG_CACHE_HOME/linuxface-mixer/run
            env = {k: v for k, v in os.environ.items() if k != "XDG_RUNTIME_DIR"}
            env["XDG_CACHE_HOME"] = str(Path(td) / "cache")
            with mock.patch.dict(os.environ, env, clear=True):
                rdir2 = app.runtime_dir()
                self.assertEqual(rdir2, Path(td) / "cache" / APP_ID / "run")
                self.assertEqual(stat.S_IMODE(rdir2.stat().st_mode), 0o700)

    # ------------------------------------------------------------------ fader & pan knob
    def test_fader_mouse_buttons_modifiers_floor_and_typing(self):
        from openface_mixer import model as m
        from openface_mixer.widgets import LevelEdit
        strip = self.w.strips["in:0"]
        fader = strip.fader
        fader.resize(36, 160)
        fader.move_to(-10.0)
        self.assertAlmostEqual(fader.db(), -10.0, places=1)

        # Right and middle clicks must not start drag or reset fader
        center = QPoint(fader.width() // 2, fader.height() // 2)
        for btn in (Qt.RightButton, Qt.MiddleButton):
            fader.mousePressEvent(_mouse_event(QEvent.MouseButtonPress, center, btn, btn))
            self.assertFalse(fader.is_dragging())
            fader.mouseMoveEvent(_mouse_event(QEvent.MouseMove, center - QPoint(0, 40),
                                              Qt.NoButton, btn))
            fader.mouseDoubleClickEvent(_mouse_event(QEvent.MouseButtonDblClick, center, btn, btn))
            self.assertAlmostEqual(fader.db(), -10.0, places=1)

        # Left-click drag moves the fader; Ctrl and Shift both engage fine drag
        fader.mousePressEvent(_mouse_event(QEvent.MouseButtonPress, center,
                                           Qt.LeftButton, Qt.LeftButton))
        self.assertTrue(fader.is_dragging())
        fader.mouseMoveEvent(_mouse_event(QEvent.MouseMove, center - QPoint(0, 30),
                                          Qt.NoButton, Qt.LeftButton))
        coarse = fader.db()
        fader.mouseReleaseEvent(_mouse_event(QEvent.MouseButtonRelease, center - QPoint(0, 30),
                                             Qt.LeftButton, Qt.NoButton))
        self.assertFalse(fader.is_dragging())
        self.assertGreater(coarse, -10.0)

        for mod in (Qt.ControlModifier, Qt.ShiftModifier):
            fader.move_to(-10.0)
            fader.mousePressEvent(_mouse_event(QEvent.MouseButtonPress, center,
                                               Qt.LeftButton, Qt.LeftButton))
            fader.mouseMoveEvent(_mouse_event(QEvent.MouseMove, center - QPoint(0, 30),
                                              Qt.NoButton, Qt.LeftButton, mod))
            fine = fader.db()
            fader.mouseReleaseEvent(_mouse_event(QEvent.MouseButtonRelease, center - QPoint(0, 30),
                                                 Qt.LeftButton, Qt.NoButton, mod))
            self.assertGreater(fine, -10.0)
            self.assertLess(fine, coarse)

        # Wheel and keyboard fine steps (Ctrl and Shift)
        fader.move_to(-10.0)
        fader.wheelEvent(_wheel_event(center, 120, Qt.ShiftModifier))
        self.assertAlmostEqual(fader.db(), -9.5, places=1)
        fader.wheelEvent(_wheel_event(center, -120, Qt.ControlModifier))
        self.assertAlmostEqual(fader.db(), -10.0, places=1)
        QTest.keyClick(fader, Qt.Key_Up, Qt.ShiftModifier)
        self.assertAlmostEqual(fader.db(), -9.5, places=1)

        # -80.0 dB floor round-trips cleanly and End snaps to NEG_INF
        fader.move_to(m.FADER_MIN_DB)
        self.assertAlmostEqual(fader.db(), -80.0, places=1)
        QTest.keyClick(fader, Qt.Key_End)
        self.assertEqual(fader.db(), m.NEG_INF)
        QTest.keyClick(fader, Qt.Key_Home)
        self.assertAlmostEqual(fader.db(), 0.0, places=1)

        # Double-click and Alt-click reset to 0 dB
        fader.move_to(-18.0)
        fader.mouseDoubleClickEvent(_mouse_event(QEvent.MouseButtonDblClick, center,
                                                 Qt.LeftButton, Qt.LeftButton))
        self.assertAlmostEqual(fader.db(), 0.0, places=1)
        fader.move_to(-24.0)
        fader.mousePressEvent(_mouse_event(QEvent.MouseButtonPress, center,
                                           Qt.LeftButton, Qt.LeftButton, Qt.AltModifier))
        self.assertAlmostEqual(fader.db(), 0.0, places=1)

        # Enter opens LevelEdit for direct numeric typing
        fader.setFocus()
        QTest.keyClick(fader, Qt.Key_Return)
        edit = strip.findChild(LevelEdit)
        self.assertIsNotNone(edit)
        edit.setText("-15.5")
        QTest.keyClick(edit, Qt.Key_Return)
        self.assertAlmostEqual(fader.db(), -15.5, places=1)

    def test_pan_knob_buttons_fine_modifiers_and_numeric_typing(self):
        from openface_mixer.widgets import LevelEdit, parse_pan
        strip = self.w.strips["in:0"]
        knob = strip.pan
        knob.set_value(0.0)
        center = QPoint(knob.width() // 2, knob.height() // 2)

        # Parse pan helper covers all studio notations
        self.assertEqual(parse_pan("C"), 0.0)
        self.assertAlmostEqual(parse_pan("L32"), -0.5, places=2)
        self.assertAlmostEqual(parse_pan("R64"), 1.0, places=2)
        self.assertAlmostEqual(parse_pan("-16"), -0.25, places=2)

        # Right and middle clicks are ignored
        for btn in (Qt.RightButton, Qt.MiddleButton):
            knob.mousePressEvent(_mouse_event(QEvent.MouseButtonPress, center, btn, btn))
            knob.mouseMoveEvent(_mouse_event(QEvent.MouseMove, center - QPoint(0, 30),
                                             Qt.NoButton, btn))
            knob.mouseDoubleClickEvent(_mouse_event(QEvent.MouseButtonDblClick, center, btn, btn))
            self.assertAlmostEqual(knob.value, 0.0, places=3)

        # Left-click drag + double-click reset
        knob.mousePressEvent(_mouse_event(QEvent.MouseButtonPress, center,
                                          Qt.LeftButton, Qt.LeftButton))
        knob.mouseMoveEvent(_mouse_event(QEvent.MouseMove, center - QPoint(0, 40),
                                         Qt.NoButton, Qt.LeftButton))
        knob.mouseReleaseEvent(_mouse_event(QEvent.MouseButtonRelease, center - QPoint(0, 40),
                                            Qt.LeftButton, Qt.NoButton))
        self.assertGreater(knob.value, 0.2)
        knob.mouseDoubleClickEvent(_mouse_event(QEvent.MouseButtonDblClick, center,
                                                Qt.LeftButton, Qt.LeftButton))
        self.assertAlmostEqual(knob.value, 0.0, places=3)

        # Fine step on wheel and keys with Ctrl / Shift
        knob.wheelEvent(_wheel_event(center, 120, Qt.ShiftModifier))
        self.assertAlmostEqual(knob.value, 1 / 64, places=3)
        knob.wheelEvent(_wheel_event(center, -120, Qt.ControlModifier))
        self.assertAlmostEqual(knob.value, 0.0, places=3)
        QTest.keyClick(knob, Qt.Key_Right, Qt.ShiftModifier)
        self.assertAlmostEqual(knob.value, 1 / 64, places=3)
        QTest.keyClick(knob, Qt.Key_Home)
        self.assertAlmostEqual(knob.value, 0.0, places=3)

        # Enter on Knob opens LevelEdit for pan typing
        knob.setFocus()
        QTest.keyClick(knob, Qt.Key_Return)
        edit = strip.findChild(LevelEdit)
        self.assertIsNotNone(edit)
        edit.setText("L32")
        QTest.keyClick(edit, Qt.Key_Return)
        self.assertAlmostEqual(knob.value, -0.5, places=2)

        # Double-click pan_text opens LevelEdit too
        strip.pan_text.mouseDoubleClickEvent(
            _mouse_event(QEvent.MouseButtonDblClick, QPoint(4, 4),
                         Qt.LeftButton, Qt.LeftButton))
        edit2 = strip.findChild(LevelEdit)
        self.assertIsNotNone(edit2)
        edit2.setText("R16")
        QTest.keyClick(edit2, Qt.Key_Return)
        self.assertAlmostEqual(knob.value, 0.25, places=2)

    def test_mute_solo_stereo_link_unlink_and_width(self):
        from openface_mixer import model as m
        from openface_mixer.channel_settings import ChannelSettings
        from openface_mixer.fx_panels import ValueKnob

        strip = self.w.strips["in:0"]
        strip.fader.move_to(-6.0)
        strip.pan.set_value(0.5)
        strip.pan.changed.emit(0.5)
        strip.mute.click()
        self.assertTrue(self.st["mute"]["in"][0] and self.st["mute"]["in"][1])
        strip.mute.click()
        self.assertFalse(self.st["mute"]["in"][0] or self.st["mute"]["in"][1])
        strip.solo.click()
        self.assertTrue(self.st["solo"]["in"][0] and self.st["solo"]["in"][1])
        strip.solo.click()
        self.assertFalse(self.st["solo"]["in"][0] or self.st["solo"]["in"][1])

        # Stereo Width knob is exposed in UCX II ChannelSettings and affects compute_matrix
        popup = ChannelSettings(self.w.dev, self.st["hw"], "in", [0, 1], "AN 1/2",
                                self.w, mix=self.st)
        self.addCleanup(popup.deleteLater)
        width_knobs = [k for k in popup.findChildren(ValueKnob) if k.label == "Width"]
        self.assertEqual(len(width_knobs), 1)
        wk = width_knobs[0]
        wk.set_value(0.0)
        wk.changed.emit(0.0)
        self.assertAlmostEqual(self.st["input_width"][0], 0.0, places=2)
        gains = m.compute_matrix(self.st, input_width=True, playback_width=True)
        # With width=0.0 (mono sum), AN 1 feeds both Out 1 (L) and Out 2 (R) equally
        self.assertGreater(gains[0 * m.N_SRC + 0], 0.0)
        self.assertGreater(gains[1 * m.N_SRC + 0], 0.0)

        # Unlink stereo pair preserves individual channel levels and re-linking restores pair
        self.w.toggle_stereo("in", 0, False)
        self.settle()
        self.assertFalse(self.st["stereo"]["in"][0])
        self.assertIn("in:0", self.w.strips)
        self.assertIn("in:1", self.w.strips)
        self.w.toggle_stereo("in", 0, True)
        self.settle()
        self.assertTrue(self.st["stereo"]["in"][0])

    # ------------------------------------------------------------------ UCX II channel settings
    def test_ucx2_input_channel_settings_all_controls_and_safety(self):
        from openface_mixer.channel_settings import ChannelSettings
        from openface_mixer.fx_panels import LevelKnob

        # Mic 1/2 stereo pair: step=1.0, keyboardTracking=False, wheel ignored, 48V, Autoset,
        # Phase L/R, M/S Proc, FX Send, L/R mismatch notice, HTML escaping, popup clamping
        self.st["hw"]["in"]["gain"][0] = 12.0
        self.st["hw"]["in"]["gain"][1] = 24.0   # intentional L/R mismatch
        popup = ChannelSettings(self.w.dev, self.st["hw"], "in", [0, 1],
                                "Mic <1&2>", self.w, mix=self.st)
        self.addCleanup(popup.deleteLater)

        # Escaped HTML in title
        title_labels = [lbl.text() for lbl in popup.findChildren(QLabel)]
        self.assertTrue(any("&lt;1&amp;2&gt;" in t for t in title_labels))

        # L/R mismatch notice visible
        self.assertIsNotNone(popup._mismatch_label)
        self.assertFalse(popup._mismatch_label.isHidden())
        self.assertIn("Gain", popup._mismatch_label.text())

        # Preamp Gain spinbox safety: step=1.0, keyboardTracking=False, wheel ignored
        gain = popup.findChild(QDoubleSpinBox)
        self.assertIsNotNone(gain)
        self.assertEqual(gain.singleStep(), 1.0)
        self.assertFalse(gain.keyboardTracking())
        before = gain.value()
        gain.wheelEvent(_wheel_event(QPoint(5, 5), 120))
        self.assertEqual(gain.value(), before)
        gain.setValue(35.0)
        self.assertEqual(self.st["hw"]["in"]["gain"][:2], [35.0, 35.0])
        self.assertTrue(popup._mismatch_label.isHidden())

        boxes = {b.text(): b for b in popup.findChildren(QCheckBox)}
        for name in ("Phase invert L", "Phase invert R", "48V phantom power",
                     "Autoset", "M/S Proc"):
            self.assertIn(name, boxes)
        boxes["Phase invert L"].click()
        boxes["Phase invert R"].click()
        boxes["48V phantom power"].click()
        boxes["Autoset"].click()
        self.assertTrue(boxes["M/S Proc"].isEnabled())
        boxes["M/S Proc"].click()
        hw_in = self.st["hw"]["in"]
        self.assertEqual(hw_in["phase"][:2], [True, True])
        self.assertEqual(hw_in["p48"][:2], [True, True])
        self.assertEqual(hw_in["autoset"][:2], [True, True])
        self.assertEqual(hw_in["ms_proc"][:2], [True, True])

        # FX Send knob (stereo input pair sends via left channel per fx.effect_channels)
        fx_send = popup.findChild(LevelKnob)
        self.assertIsNotNone(fx_send)
        fx_send.set_value(-12.0)
        fx_send.changed.emit(-12.0)
        self.assertEqual(self.st["hw"]["fx"]["send"]["in"][0], -12.0)

        # Popup clamping keeps off-screen position inside available screen geometry
        screen = popup.screen().availableGeometry()
        popup.move(screen.right() + 400, screen.bottom() + 400)
        popup.show()
        self.settle()
        geo = popup.frameGeometry()
        self.assertLessEqual(geo.right(), screen.right() + 2)
        self.assertLessEqual(geo.bottom(), screen.bottom() + 2)
        popup.close()

        # Mono channel disables M/S Proc
        mono_popup = ChannelSettings(self.w.dev, self.st["hw"], "in", [0], "AN 1", self.w)
        self.addCleanup(mono_popup.deleteLater)
        mono_boxes = {b.text(): b for b in mono_popup.findChildren(QCheckBox)}
        self.assertFalse(mono_boxes["M/S Proc"].isEnabled())

        # Instrument AN 3/4: Hi-Z, RefLevel (+13/+19 dBu), Autoset, step=0.5, max 24 dB
        inst_popup = ChannelSettings(self.w.dev, self.st["hw"], "in", [2, 3], "AN 3/4", self.w)
        self.addCleanup(inst_popup.deleteLater)
        inst_gain = inst_popup.findChild(QDoubleSpinBox)
        self.assertEqual(inst_gain.singleStep(), 0.5)
        self.assertEqual(inst_gain.maximum(), 24.0)
        inst_boxes = {b.text(): b for b in inst_popup.findChildren(QCheckBox)}
        inst_boxes["Hi-Z (instrument)"].click()
        inst_boxes["Autoset"].click()
        self.assertEqual(hw_in["hiz"], [True, True])
        self.assertEqual(hw_in["autoset"][2:4], [True, True])
        level_combo = inst_popup.findChild(QComboBox)
        self.assertIsNotNone(level_combo)
        level_combo.setCurrentIndex(1)
        self.assertEqual(hw_in["level"][:2], [1, 1])

    def test_ucx2_output_channel_settings_all_controls(self):
        from openface_mixer.channel_settings import ChannelSettings
        from openface_mixer.fx_panels import LevelKnob

        # Line Out AN 1/2: Level (+4/+13/+19), Phase L/R, Balance, Loopback, Mono, Crossfeed,
        # FX Return, Room EQ button
        popup = ChannelSettings(self.w.dev, self.st["hw"], "out", [0, 1], "AN 1/2", self.w)
        self.addCleanup(popup.deleteLater)
        hw_out = self.st["hw"]["out"]

        combos = popup.findChildren(QComboBox)
        level_combo = next(c for c in combos if c.itemText(0) == "+4 dBu")
        cf_combo = next(c for c in combos if c.itemText(0) == "Off")
        level_combo.setCurrentIndex(2)
        self.assertEqual(hw_out["level"][:2], [2, 2])
        cf_combo.setCurrentIndex(3)
        self.assertEqual(hw_out["crossfeed"][:2], [3, 3])

        slider = popup.findChild(QSlider)
        spin = popup.findChild(QSpinBox)
        self.assertIsNotNone(slider)
        self.assertIsNotNone(spin)
        slider.setValue(-40)
        self.assertEqual(spin.value(), -40)
        self.assertEqual(hw_out["balance"][:2], [-40, -40])
        spin.setValue(25)
        self.assertEqual(slider.value(), 25)
        self.assertEqual(hw_out["balance"][:2], [25, 25])
        # Double-click balance slider centres to 0
        slider.mouseDoubleClickEvent(
            _mouse_event(QEvent.MouseButtonDblClick, QPoint(10, 5),
                         Qt.LeftButton, Qt.LeftButton))
        self.assertEqual(hw_out["balance"][:2], [0, 0])

        boxes = {b.text(): b for b in popup.findChildren(QCheckBox)}
        boxes["Phase invert L"].click()
        boxes["Phase invert R"].click()
        boxes["Loopback"].click()
        boxes["Mono"].click()
        self.assertEqual(hw_out["phase"][:2], [True, True])
        self.assertEqual(hw_out["loopback"][:2], [True, True])
        self.assertEqual(hw_out["mono"][:2], [True, True])

        fx_ret = popup.findChild(LevelKnob)
        self.assertIsNotNone(fx_ret)
        fx_ret.set_value(-8.5)
        fx_ret.changed.emit(-8.5)
        self.assertEqual(self.st["hw"]["fx"]["ret"][:2], [-8.5, -8.5])

        room_btn = next(b for b in popup.findChildren(QPushButton) if "Room EQ" in b.text())
        opened = []
        popup.room_eq_requested.connect(lambda: opened.append(True))
        room_btn.click()
        self.assertEqual(opened, [True])

        # Phones PH 7/8: Low/High level + Crossfeed
        ph_popup = ChannelSettings(self.w.dev, self.st["hw"], "out", [6, 7], "PH 7/8", self.w)
        self.addCleanup(ph_popup.deleteLater)
        ph_combos = ph_popup.findChildren(QComboBox)
        ph_level = next(c for c in ph_combos if c.itemText(0) == "Low")
        ph_level.setCurrentIndex(1)
        self.assertEqual(hw_out["level"][6:8], [1, 1])

    # ------------------------------------------------------------------ strip FX & global FX
    def test_strip_eq_dynamics_valueknob_and_global_fx(self):
        strip = self.w.strips["in:0"]
        strip.eq_btn.click()
        self.settle()
        eq = self.w.fx_panels[("eq", strip.key)]
        self.assertTrue(eq.isVisible())

        # Low Cut on/freq/slope
        eq.switches["lc"].click()
        self.assertTrue(self.st["hw"]["fx"]["in"][0]["lc"])
        eq.knobs["lc_freq"].set_value(100.0)
        eq.knobs["lc_freq"].changed.emit(100.0)
        eq.combos["lc_slope"].setCurrentIndex(2)
        self.assertEqual(self.st["hw"]["fx"]["in"][0]["lc_slope"], 2)

        # 3-band EQ on + Band 1 High Pass disables Gain knob
        eq.switches["eq"].click()
        self.assertTrue(eq.knobs["eq_g1"].isEnabled())
        hp_idx = next(i for i, n in enumerate(self.w.dev.fx.eq_types[0]) if "Pass" in n)
        eq.combos["eq_t1"].setCurrentIndex(hp_idx)
        self.assertFalse(eq.knobs["eq_g1"].isEnabled())
        eq.combos["eq_t1"].setCurrentIndex(0)
        self.assertTrue(eq.knobs["eq_g1"].isEnabled())

        # ValueKnob ignores middle/right buttons; Alt-click and double-click reset to default
        g1 = eq.knobs["eq_g1"]
        g1.set_value(6.0)
        g1.changed.emit(6.0)
        center = QPoint(g1.width() // 2, g1.height() // 2)
        for btn in (Qt.MiddleButton, Qt.RightButton):
            g1.mousePressEvent(_mouse_event(QEvent.MouseButtonPress, center, btn, btn))
            g1.mouseDoubleClickEvent(_mouse_event(QEvent.MouseButtonDblClick, center, btn, btn))
            self.assertAlmostEqual(g1.value, 6.0, places=2)
        g1.mousePressEvent(_mouse_event(QEvent.MouseButtonPress, center,
                                        Qt.LeftButton, Qt.LeftButton, Qt.AltModifier))
        self.assertAlmostEqual(g1.value, g1.default, places=2)

        # Shift / Ctrl fine step on ValueKnob wheel
        g1.set_value(0.0)
        g1.wheelEvent(_wheel_event(center, 120, Qt.ShiftModifier))
        fine_val = g1.value
        g1.set_value(0.0)
        g1.wheelEvent(_wheel_event(center, 120, Qt.NoModifier))
        self.assertGreater(g1.value, fine_val)
        eq.close()

        # Dynamics and Auto Level
        strip.dyn_btn.click()
        self.settle()
        dyn = self.w.fx_panels[("dyn", strip.key)]
        dyn.switches["dyn"].click()
        dyn.knobs["dyn_gain"].set_value(4.5)
        dyn.knobs["dyn_gain"].changed.emit(4.5)
        dyn.switches["al"].click()
        dyn.knobs["al_maxgain"].set_value(9.0)
        dyn.knobs["al_maxgain"].changed.emit(9.0)
        ch = self.st["hw"]["fx"]["in"][0]
        self.assertTrue(ch["dyn"] and ch["al"])
        self.assertAlmostEqual(ch["dyn_gain"], 4.5, places=1)
        self.assertAlmostEqual(ch["al_maxgain"], 9.0, places=1)
        dyn.close()

        # Global FX: Reverb & Echo
        self.w.fx_btn.click()
        self.settle()
        unit = self.w.fx_panels[("unit", "")]
        unit.rv_on.click()
        self.assertTrue(self.st["hw"]["fx"]["reverb"]["on"])
        unit.knobs[("reverb", "time")].set_value(2.4)
        unit.knobs[("reverb", "time")].changed.emit(2.4)
        self.assertAlmostEqual(self.st["hw"]["fx"]["reverb"]["time"], 2.4, places=1)
        unit.ec_on.click()
        self.assertTrue(self.st["hw"]["fx"]["echo"]["on"])
        unit.knobs[("echo", "feedback")].set_value(45.0)
        unit.knobs[("echo", "feedback")].changed.emit(45.0)
        self.assertEqual(self.st["hw"]["fx"]["echo"]["feedback"], 45)
        self.w.fx_btn.click()
        self.settle()

    # ------------------------------------------------------------------ Room EQ L/R + precision
    def test_room_eq_lr_independent_delay_volcal_pass_reset_presets_rename(self):
        strip = self.w.strips["out:0"]
        self.w.open_fx_panel(strip, "room")
        self.settle()
        panel = self.w.fx_panels[("room", "out:0")]
        self.assertTrue(panel.isVisible())
        self.assertEqual(set(panel.channel_btns), {"left", "right", "linked"})
        self.assertEqual(panel.channel_mode, "linked")

        # Delay 0.01 ms precision and formatting; VolCal 0.01 dB precision
        delay_k = panel.knobs["delay"]
        vol_k = panel.knobs["volcal"]
        self.assertAlmostEqual(delay_k.step, 0.01, places=4)
        self.assertAlmostEqual(vol_k.step, 0.01, places=4)
        delay_k.set_value(1.25)
        delay_k.changed.emit(1.25)
        self.assertEqual(delay_k.fmt(1.25), "1.25")
        vol_k.set_value(-1.75)
        vol_k.changed.emit(-1.75)
        self.assertEqual(vol_k.fmt(-1.75), "-1.75")
        rooms = self.st["hw"]["fx"]["room"]
        self.assertAlmostEqual(rooms[0]["delay"], 1.25, places=2)
        self.assertAlmostEqual(rooms[1]["delay"], 1.25, places=2)
        self.assertAlmostEqual(rooms[0]["volcal"], -1.75, places=2)
        self.assertAlmostEqual(rooms[1]["volcal"], -1.75, places=2)

        # Independent Left vs Right calibration
        panel.set_channel_mode("right")
        delay_k.set_value(2.34)
        delay_k.changed.emit(2.34)
        vol_k.set_value(-0.55)
        vol_k.changed.emit(-0.55)
        self.assertAlmostEqual(rooms[0]["delay"], 1.25, places=2)
        self.assertAlmostEqual(rooms[1]["delay"], 2.34, places=2)
        self.assertAlmostEqual(rooms[0]["volcal"], -1.75, places=2)
        self.assertAlmostEqual(rooms[1]["volcal"], -0.55, places=2)

        panel.set_channel_mode("left")
        self.assertAlmostEqual(delay_k.value, 1.25, places=2)
        self.assertAlmostEqual(vol_k.value, -1.75, places=2)

        # Band 1, 8, 9 Gain disabled when set to High Pass or Low Pass
        panel.on.setChecked(True)
        for band, types in ((1, self.w.dev.fx.eq_types[0]),
                            (8, self.w.dev.fx.eq_types[1]),
                            (9, self.w.dev.fx.eq_types[1])):
            pass_idx = next(i for i, n in enumerate(types) if "Pass" in n)
            panel.combos[f"t{band}"].setCurrentIndex(pass_idx)
            self.assertFalse(panel.knobs[f"g{band}"].isEnabled())
            panel.combos[f"t{band}"].setCurrentIndex(0)
            self.assertTrue(panel.knobs[f"g{band}"].isEnabled())

        # Presets store -> reset -> recall -> delete
        with mock.patch("openface_mixer.app.QInputDialog.getText",
                        return_value=("Desk L", True)), \
                mock.patch("openface_mixer.app.ask", return_value=True):
            self.w.store_room_eq_preset(("room", "out:0"))
            panel.reset_btn.click()
            self.assertAlmostEqual(rooms[0]["delay"], 0.0, places=2)
            self.assertAlmostEqual(rooms[1]["delay"], 2.34, places=2)   # Right untouched!
            self.w.recall_room_eq_preset(("room", "out:0"), "Desk L")
            self.assertAlmostEqual(rooms[0]["delay"], 1.25, places=2)
            self.assertAlmostEqual(rooms[0]["volcal"], -1.75, places=2)
            self.w.delete_room_eq_preset(("room", "out:0"), "Desk L")

        # Renaming strip updates Room EQ window title
        self.st["names"]["out:0"] = "Nearfields"
        self.st["custom_names"] = True
        self.w.rebuild_all()
        self.assertIn("Nearfields", panel.windowTitle())
        panel.close()

    # ------------------------------------------------------------------ Control Room & Capture
    def test_control_room_dim_mono_speaker_b_talkback_cue_recall_and_sync(self):
        from openface_mixer import control_room, model as m

        # Setup Speaker B on pair 1
        self.cr["main_b"] = 1
        self.w.control.refresh()
        self.w.refresh_control_mixer()

        # Non-overlapping assignments: pair 0 (Main) disabled in main_b and phones; pair 1 disabled in main
        main_combo = self.w.control.combos["main"]
        b_combo = self.w.control.combos["main_b"]
        self.assertFalse(b_combo.model().item(b_combo.findData(0)).isEnabled())
        self.assertFalse(main_combo.model().item(main_combo.findData(1)).isEnabled())

        # Clicking Speaker B strip selects Main's submix (0), not Speaker B's muted pair (1)
        self.w.select_out(2, by_pair=True)
        sp_b = next(s for s in self.w.control_strips if s.name == "Speaker B")
        sp_b.destination.click()
        self.assertEqual(self.st["selected"], 0)

        # Dim, Mono, Speaker B, Talkback toggles + Recall
        for key in ("dim", "mono", "speaker_b", "talkback"):
            self.w.control.buttons[key].click()
            self.assertTrue(self.cr[key])
        self.cr["recall_db"] = -14.0
        self.w.control.recall_btn.click()
        self.assertAlmostEqual(self.st["out"][0]["gain"], -14.0, places=1)

        # Cue passes cue=pair into UCX II device_words
        with mock.patch.object(self.w.dev, "device_words", wraps=self.w.dev.device_words) as dw:
            self.w.set_cue(3, True)
            self.assertEqual(self.w.cue, 3)
            self.assertTrue(any(call.kwargs.get("cue") == 3 for call in dw.call_args_list))
            self.w.set_cue(3, False)

        # Color, icon, and meter prefs sync to control_strips
        out0 = self.w.strips["out:0"]
        main_strip = next(s for s in self.w.control_strips if s.name == "Main Out")
        self.w.set_color(out0, "#e5c279")
        self.assertEqual(main_strip.color, QColor("#e5c279"))
        self.w.set_icon(out0, "speakers")
        self.assertEqual(main_strip.icon, "speakers")
        self.w.apply_meter_prefs()

        # Clearing Main Out to NO_PAIR clears dim, mono, ext_in
        self.cr["ext_in"] = True
        none_idx = main_combo.findData(control_room.NO_PAIR)
        main_combo.setCurrentIndex(none_idx)
        main_combo.activated.emit(none_idx)
        self.assertEqual(self.cr["main"], control_room.NO_PAIR)
        self.assertFalse(self.cr["dim"])
        self.assertFalse(self.cr["mono"])
        self.assertFalse(self.cr["ext_in"])

        # Unchecking Cntrl Rm hides control_mixer but keeps Desktop Audio playback/capture visible
        self.st["desktop_endpoints"] = [
            {"id": "desk1", "name": "Desktop", "layout": "stereo",
             "pairs": [0], "inputs": [{"ch": 0, "stereo": False}], "enabled": True}
        ]
        self.w.refresh_control_mixer()
        box = self.w.settings.show_boxes[m.CONTROL_ROOM_VIEW]
        box.setChecked(False)
        self.assertTrue(self.w.control_mixer.isHidden())
        self.assertFalse(self.w.control_playback.isHidden())
        self.assertFalse(self.w.control_capture.isHidden())
        box.setChecked(True)

        # Desktop Capture strip context menu omits bogus hardware group/FX/sends actions
        from openface_mixer import app
        self.assertTrue(self.w.control_capture_strips)
        cap_strip = self.w.control_capture_strips[0]
        seen_actions = []

        class CaptureMenu(QMenu):
            def exec(self, *_args, **_kwargs):
                seen_actions.extend(a.text() for a in self.actions() if a.text())
                return None

        with mock.patch.object(app, "QMenu", CaptureMenu):
            self.w.strip_menu(cap_strip, QPoint(0, 0), control=cap_strip, capture=True)
        for forbidden in ("Fader group", "Solo group", "Copy sends", "Clear sends…", "EQ…"):
            self.assertNotIn(forbidden, seen_actions)

    # ------------------------------------------------------------------ Matrix & Snapshots
    def test_matrix_crosspoints_and_snapshots(self):
        from openface_mixer import model as m
        self.w.tabs.setCurrentIndex(1)
        self.settle()
        mx = self.w.matrix
        mx.resize(800, 400)
        mx.rebuild()
        # Wheel at a crosspoint cell drops down to -80 dB floor and then off
        col_i = 0
        row_i = 0
        cell = mx._rect(col_i, row_i).center()
        mx._set(col_i, row_i, -79.0)
        mx.wheelEvent(_wheel_event(cell, -120, Qt.ControlModifier))
        self.assertAlmostEqual(self.st["sends"]["in"][0][0][0], -80.0, places=1)
        mx.wheelEvent(_wheel_event(cell, -120, Qt.ControlModifier))
        self.assertIsNone(self.st["sends"]["in"][0][0][0])

        # Mute, solo, and mirror visual paint path runs cleanly without errors
        self.st["mute"]["in"][0] = True
        self.st["solo"]["in"][2] = True
        m.set_mirror(self.st, 1, 0)
        mx.grab()
        m.remove_mirror(self.st, 1)
        self.w.tabs.setCurrentIndex(0)

        # Snapshot store & recall
        self.st["out"][0]["gain"] = -9.5
        with mock.patch("openface_mixer.app.QInputDialog.getText",
                        return_value=("UCX Snapshot", True)):
            self.w.store_slot(0)
        self.assertEqual(self.w.presets.name(0), "UCX Snapshot")
        self.st["out"][0]["gain"] = -2.0
        self.w.recall_slot(0)
        self.assertAlmostEqual(self.st["out"][0]["gain"], -9.5, places=1)

    # ------------------------------------------------------------------ SHM readback & perf
    def test_shm_readback_sync_telemetry_meter_mode_rate_and_qss_cache(self):
        from openface_mixer import engine, ucx2

        # Warm up engine_up state
        active_status = {
            "hw": "active", "processing": True, "rate": 48000,
            "hw_nodes": 4, "hw_levels": True, "dev_status": 0x00, "dev_status2": 0,
            "pipewire": True, "pw_nodes": 2, "pw_linked": 2,
        }
        self.w._engine_up = True
        self.w.rate = 48000

        # Build realistic UCX II SHM readback events:
        # Mic 1 gain = 30.0 dB, Mic 1 48V = on, Out 1 vol = -12.0 dB, Out 1 mute = on,
        # Out 1 balance = -20, Out 1 crossfeed = 3, Room 0 volcal = -1.50 dB, DSP load = 37%
        def addr(ch, off):
            return (ch << 6) | off

        events = [
            (addr(0, ucx2.IN_GAIN), 300, engine.HW_EV_REG),
            (addr(0, ucx2.IN_48V_LEVEL), 1, engine.HW_EV_REG),
            (addr(ucx2.OUT_CH + 0, ucx2.OUT_VOL), (-120) & 0xFFFF, engine.HW_EV_REG),
            (addr(ucx2.OUT_CH + 0, ucx2.OUT_MUTE), 1, engine.HW_EV_REG),
            (addr(ucx2.OUT_CH + 0, ucx2.OUT_BALANCE), (-20) & 0xFFFF, engine.HW_EV_REG),
            (addr(ucx2.OUT_CH + 0, ucx2.OUT_CROSSFEED), 3, engine.HW_EV_REG),
            (addr(ucx2.OUT_CH + 0, ucx2.OUT_VOLCAL), (-150) & 0xFFFF, engine.HW_EV_REG),
            (ucx2.REG_DSP_LOAD, 37, engine.HW_EV_REG),
        ]
        # Poll engine with mocked SHM readback and verify ZERO echo writes to hardware!
        with mock.patch.object(self.w.engine, "status", return_value=active_status), \
                mock.patch.object(self.w.engine, "read_hw_events", return_value=events), \
                mock.patch.object(self.w.engine, "read_hw_telemetry", return_value=(37, 0)), \
                mock.patch.object(self.w.engine, "write_matrix") as wm, \
                mock.patch.object(self.w.engine, "write_device") as wd:
            self.w.poll_engine()
            wm.assert_not_called()
            wd.assert_not_called()

        self.assertAlmostEqual(self.st["hw"]["in"]["gain"][0], 30.0, places=1)
        self.assertTrue(self.st["hw"]["in"]["p48"][0])
        self.assertAlmostEqual(self.st["out"][0]["gain"], -12.0, places=1)
        self.assertTrue(self.st["out"][0]["mute"])
        self.assertEqual(self.st["hw"]["out"]["balance"][0], -20)
        self.assertEqual(self.st["hw"]["out"]["crossfeed"][0], 3)
        self.assertFalse(self.st["hw"]["out"]["loopback"][0])
        self.assertAlmostEqual(self.st["hw"]["fx"]["room"][0]["volcal"], -1.50, places=2)
        self.assertAlmostEqual(self.w.strips["out:0"].fader.db(), -12.0, places=1)
        self.assertTrue(self.w.strips["out:0"].mute.isChecked())
        self.assertIn("37%", self.w.settings.dsp_load_label.text())

        # Unchanged readback event (returns (False, ...)) must not trigger schedule_save
        noop_events = [(addr(0, ucx2.IN_48V_LEVEL), 1, engine.HW_EV_REG)]
        with mock.patch.object(self.w.engine, "read_hw_events", return_value=noop_events), \
                mock.patch.object(self.w, "schedule_save") as sched:
            self.assertFalse(self.w._apply_hw_events())
            sched.assert_not_called()

        # Rate change within same speed mode (48000 -> 44100 Hz) still updates w.rate
        rate_status = {**active_status, "rate": 44100}
        with mock.patch.object(self.w.engine, "status", return_value=rate_status), \
                mock.patch.object(self.w.engine, "read_hw_events", return_value=[]), \
                mock.patch.object(self.w.engine, "read_hw_telemetry", return_value=(12, 0)):
            self.w.poll_engine()
        self.assertEqual(self.w.rate, 44100)

        # SettingsPanel clock edit sets clock_edited = True
        self.assertFalse(self.st["hw"]["clock_edited"])
        idx = self.w.settings.ff_clock.findData("spdif")
        self.w.settings.ff_clock.setCurrentIndex(idx)
        self.w.settings.ff_clock.activated.emit(idx)
        self.assertTrue(self.st["hw"]["clock_edited"])
        self.assertEqual(self.st["hw"]["clock"], "spdif")

        # Meter mode selector calls engine.set_meter_mode()
        combo = self.w.settings.meter_mode_combo
        self.assertIsNotNone(combo)
        with mock.patch.object(self.w.engine, "set_meter_mode") as smm:
            combo.setCurrentIndex(2)
            combo.activated.emit(2)
            smm.assert_called_once_with(combo.itemData(2))

        # QSS state caching: dragging a fader emits ZERO redundant setStyleSheet() calls
        strip = self.w.strips["in:0"]
        strip.set_fader(-12.0)
        with mock.patch.object(strip, "setStyleSheet") as strip_qss, \
                mock.patch.object(strip.value, "setStyleSheet") as val_qss, \
                mock.patch.object(strip.settings_btn, "setStyleSheet") as set_qss:
            for db in (-11.0, -10.0, -9.0, -8.0, -7.0):
                self.w.move_fader(strip, db)
            strip_qss.assert_not_called()
            val_qss.assert_not_called()
            set_qss.assert_not_called()


if __name__ == "__main__":
    unittest.main()
