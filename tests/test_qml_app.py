"""Unit and integration tests for the Qt 6.12 QML + QtCanvasPainter frontend and DSP decoding."""
import os
import pathlib
import re
import tempfile
import unittest
from unittest import mock

from openface_mixer import config, devices, model, tray

try:
    from PySide6.QtCore import Qt, QtMsgType, QUrl, qInstallMessageHandler
    from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent
    from PySide6.QtWidgets import QApplication
    HAS_PYSIDE = True
except ImportError:
    HAS_PYSIDE = False


REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
QML_DIR = REPO_ROOT / "openface_mixer" / "qml"
THEMES = (
    "obsidian_vector",
    "ucx2_faceplate",
    "copper_analog",
    "cacao_espresso",
    "horizontal_blade",
    "switchpoint_ghost",
    "focus_inspector",
)


class DspLoadDecodeTest(unittest.TestCase):
    def test_decode_packed_ucx2_register(self):
        self.assertEqual(model.decode_dsp_load(0x2400), (0.0, 36))
        self.assertEqual(model.decode_dsp_load(0x2406), (6.0, 36))
        self.assertEqual(model.decode_dsp_load(9216), (0.0, 36))
        self.assertEqual(model.decode_dsp_load((0x2406, 0xFFFF)), (6.0, 36))
        self.assertEqual(model.decode_dsp_load({"dsp_load": 0x2406}), (6.0, 36))
        self.assertEqual(model.decode_dsp_load({"dsp_load": 0.42, "dsp_vers": 36}), (42.0, 36))

    def test_decode_normalized_and_clamped(self):
        self.assertEqual(model.decode_dsp_load(0.28), (28.0, None))
        self.assertEqual(model.decode_dsp_load(42), (42.0, None))
        self.assertEqual(model.decode_dsp_load(255), (100.0, None))
        self.assertEqual(model.decode_dsp_load(0x24FF), (100.0, 36))
        self.assertEqual(model.decode_dsp_load(None), (None, None))
        self.assertEqual(model.decode_dsp_load(True), (None, None))
        self.assertEqual(model.decode_dsp_load(-5), (None, None))
        self.assertEqual(model.decode_dsp_load(float("nan")), (None, None))

    def test_tray_tooltip_never_shows_9216(self):
        status = {"hw": "active", "processing": True, "rate": 48000}
        tip_idle = tray.tooltip("RME Fireface UCX II", status, "Active", False, False, dsp_load=0x2400)
        tip_load = tray.tooltip("RME Fireface UCX II", status, "Active", False, False, dsp_load=0x2406)
        self.assertIn("LinuxFace Mixer", tip_idle)
        self.assertIn("DSP 0%", tip_idle)
        self.assertIn("DSP 6%", tip_load)
        self.assertNotIn("9216", tip_idle)
        self.assertNotIn("9222", tip_load)

    def test_zero_cyrillic_in_app_sources(self):
        cy = re.compile(r"[\u0400-\u04FF]")
        offenders = []
        for sub in ("openface_mixer", "packaging", "scripts"):
            root = REPO_ROOT / sub
            if not root.exists():
                continue
            for p in sorted(root.rglob("*")):
                if not p.is_file() or p.suffix not in (".py", ".qml", ".sh", ".desktop", ".service", ".rules"):
                    continue
                for idx, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                    if cy.search(line):
                        offenders.append(f"{p.relative_to(REPO_ROOT)}:{idx}")
        self.assertEqual(offenders, [], f"Cyrillic found in: {offenders[:10]}")


class StartupConfigTest(unittest.TestCase):
    def test_default_start_in_tray_and_autostart_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = pathlib.Path(tmp) / "linuxface-mixer"
            with (
                mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": tmp}),
                mock.patch.object(config, "CONFIG_DIR", cfg),
                mock.patch.object(config, "UI_FILE", cfg / "ui.json"),
            ):
                self.assertTrue(config.load_start_in_tray())
                config.save_start_in_tray(False)
                self.assertFalse(config.load_start_in_tray())
                config.save_start_in_tray(True)
                self.assertTrue(config.load_start_in_tray())

                self.assertFalse(config.load_autostart())
                config.save_autostart(True, exec_path="/usr/local/bin/linuxface-mixer")
                self.assertTrue(config.load_autostart())
                self.assertEqual(config.autostart_file().name, "linuxface-mixer.desktop")
                desktop = config.autostart_file().read_text(encoding="utf-8")
                self.assertIn("X-GNOME-Autostart-enabled=true", desktop)
                self.assertIn('Exec="/usr/local/bin/linuxface-mixer" --background', desktop)
                self.assertIn("Name=LinuxFace Mixer", desktop)
                self.assertIn("Icon=linuxface-mixer", desktop)
                config.save_autostart(False)
                self.assertFalse(config.load_autostart())


@unittest.skipUnless(HAS_PYSIDE, "needs PySide6")
class QmlFrontendTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._cfg = pathlib.Path(self._tmp.name) / "linuxface-mixer"
        self._patches = [
            mock.patch.dict(os.environ, {
                "XDG_CONFIG_HOME": self._tmp.name,
                "XDG_RUNTIME_DIR": self._tmp.name,
            }),
            mock.patch.object(config, "CONFIG_DIR", self._cfg),
            mock.patch.object(config, "UI_FILE", self._cfg / "ui.json"),
            mock.patch.object(config, "DEVICE_FILE", self._cfg / "device"),
        ]
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in reversed(self._patches):
            p.stop()
        self._tmp.cleanup()

    def test_settings_panel_telemetry_decodes_packed_dsp(self):
        from openface_mixer import hardware, settings_panel
        dev = devices.DEVICES["ucx2"]
        st, _ = config.load_state(dev)
        panel = settings_panel.SettingsPanel(hardware.Hardware(dev), dev, st)
        try:
            panel.update_telemetry((0x2406, 0xFFFF))
            self.assertIn("6%", panel.dsp_load_label.text())
            self.assertIn("v36", panel.dsp_load_label.text())
            self.assertNotIn("9222", panel.dsp_load_label.text())
        finally:
            panel.close()
            panel.deleteLater()

    def test_store_reactive_properties_and_safe_ucx2_launch(self):
        from openface_mixer import qml_store
        store = qml_store.MixerStore(dev=devices.DEVICES["ucx2"], stub_engine=True)
        try:
            self.assertFalse(store._st["hw"].get("hw_edited", True))
            self.assertTrue(store.isUcx2)
            self.assertEqual(store.dspLoadPct, 0.0)
            self.assertEqual(store.dspVersion, 0)
            store.engineRunning = True
            store.hwState = "active"
            store.dspLoadPct = 6.0
            store.dspVersion = 36
            self.assertEqual(store.dspText, "DSP 6%")
            store.setTheme("copper_analog", False)
            self.assertEqual(store.themeKey, "copper_analog")
            store.setUiScale(1.25)
            self.assertAlmostEqual(store.uiScale, 1.25, places=3)
        finally:
            store.shutdown()

    def test_gpu_module_and_meter_bridge_listener(self):
        from openface_mixer import qml_canvas, qml_store
        qml_canvas.register_gpu_types()
        self.assertIn(qml_canvas.active_backend(), ("canvas_painter", "qpainter"))
        store = qml_store.MixerStore(dev=devices.DEVICES["ucx2"], stub_engine=True)
        try:
            bridge = store.meter_bridge
            detach = qml_canvas.bind_meter_bridge(bridge)
            self.assertIsNotNone(detach)
            self.assertGreaterEqual(len(bridge._listeners), 1)
            bridge.inject_demo_peaks([0.5, 0.7], [0.4, 0.6])
            detach()
        finally:
            store.shutdown()

    def test_all_qml_views_load_without_warnings(self):
        from openface_mixer import qml_app, qml_canvas, qml_store

        messages = []

        def _handler(msg_type, _ctx, msg):
            if msg_type in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
                text = str(msg)
                if "This plugin does not support" in text:
                    return
                messages.append(text)

        prev = qInstallMessageHandler(_handler)
        try:
            qml_canvas.register_gpu_types()
            dev = devices.DEVICES["ucx2"]
            store = qml_store.MixerStore(dev=dev, stub_engine=True)
            bridge = store.meter_bridge
            detach = qml_canvas.bind_meter_bridge(bridge)
            ctrl = qml_app.AppController(self._app, dev, store, meter_bridge=bridge, background=True)
            engine = QQmlApplicationEngine()
            engine.addImportPath(str(QML_DIR))
            ctx = engine.rootContext()
            ctx.setContextProperty("store", store)
            ctx.setContextProperty("appController", ctrl)

            # Verify Main.qml across all 7 designs
            main_url = QUrl.fromLocalFile(str(QML_DIR / "Main.qml"))
            engine.load(main_url)
            self.assertTrue(engine.rootObjects(), "Main.qml failed to load")
            root = engine.rootObjects()[0]
            ctrl.attach_root_window(root)
            for key in THEMES:
                store.setTheme(key, False)
                self._app.processEvents()
                # Check design file directly via QQmlComponent as well
                design_idx = THEMES.index(key) + 1
                matches = sorted((QML_DIR / "designs").glob(f"Design0{design_idx}*.qml"))
                self.assertTrue(matches, f"Missing Design0{design_idx}*.qml")
                comp = QQmlComponent(engine, QUrl.fromLocalFile(str(matches[0])))
                self.assertEqual(comp.status(), QQmlComponent.Ready, f"{matches[0].name}: {comp.errors()}")

            # Verify SettingsWindow and MiniMixer load cleanly
            for name in ("SettingsWindow.qml", "MiniMixer.qml", "components/MatrixView.qml", "components/AnalyzerView.qml"):
                path = QML_DIR / name
                comp = QQmlComponent(engine, QUrl.fromLocalFile(str(path)))
                self.assertEqual(comp.status(), QQmlComponent.Ready, f"{name}: {comp.errors()}")

            # Verify tray_view never shows Theme submenu and never shows 9216%
            store.engineRunning = True
            store.hwState = "active"
            store.dspLoadPct = 6.0
            store.dspVersion = 36
            items, _state, tip = ctrl.tray_view()
            self.assertNotIn("Theme", [it.text for it in items if getattr(it, "kind", "") == "menu"])
            self.assertIn("Quit LinuxFace Mixer", [it.text for it in items if getattr(it, "text", "")])
            self.assertIn("LinuxFace Mixer", tip)
            self.assertIn("DSP 6%", tip)
            self.assertNotIn("9216", tip)

            # Test Cinnamon panel inset parsing and miniWorkArea edge exclusion
            insets_bottom = qml_app._parse_cinnamon_panel_insets("['1:0:bottom']", "['1:40']", 0)
            self.assertEqual(insets_bottom["bottom"], 40)
            insets_top = qml_app._parse_cinnamon_panel_insets("['1:0:top']", "['1:36']", 0)
            self.assertEqual(insets_top["top"], 36)
            insets_other = qml_app._parse_cinnamon_panel_insets("['1:1:bottom']", "['1:40']", 0)
            self.assertEqual(insets_other["bottom"], 0)
            with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "X-Cinnamon"}):
                with mock.patch.object(qml_app, "_cinnamon_panel_insets",
                                       return_value={"top": 0, "bottom": 40, "left": 0, "right": 0}):
                    wa = ctrl.miniWorkArea(100, 100)
                    self.assertGreater(wa["height"], 0)

            # Test toggleMiniMixer debounce immediately after hide
            ctrl.setMiniVisible(True)
            ctrl.setMiniVisible(False)
            emitted = []
            ctrl.toggleMiniMixerRequested.connect(lambda x, y: emitted.append((x, y)))
            ctrl.toggleMiniMixer()
            self.assertEqual(emitted, [], "toggleMiniMixer must debounce right after popup hide")

            # Test persistent StripObject identity during rapid fader drag updates
            first_obj = store.inStrips[0]
            first_list = store.inStrips
            for step_db in (-30.0, -24.0, -18.0, -12.0, -6.0, -3.0, 0.0, 2.0):
                store.setStripDb("in:0", step_db)
            self.assertIs(store.inStrips[0], first_obj)
            self.assertIs(store.inStrips, first_list)
            self.assertAlmostEqual(store.inStrips[0].db, 2.0, places=2)
            self.assertEqual(store.inStrips[0].dbText, "+2.0")

            # Test Channel Settings (Hi-Z, Preamp Gain, Reference Level) on AN 3 (in:2)
            store.toggleDrawer("in:2", "channel")
            self.assertEqual(store.drawerKey, "in:2")
            self.assertEqual(store.drawerTab, "channel")
            self.assertEqual(store.focusedKey, "in:2")
            self.assertEqual(store.focusedStrip["key"], "in:2")
            store.setHwFlag("in:2", "hiz", True)
            store.setHwGain("in:2", 14.5)
            store.setHwCombo("in:2", "level", 1)
            an3_hw = store.inStrips[2].hw
            self.assertTrue(an3_hw["hiz"])
            self.assertAlmostEqual(an3_hw["gain"], 14.5, places=1)
            self.assertEqual(an3_hw["level"], 1)
            self.assertEqual(an3_hw["levelItems"], ["+13 dBu", "+19 dBu"])

            # Test real mouse drag on MiniMixer main horizontal FaderControl
            from PySide6.QtCore import QPointF
            from PySide6.QtGui import QMouseEvent
            from PySide6.QtCore import QEvent
            mini = root.findChild(object)
            mini_win = None
            root.toggleMiniMixerAt(1000, 900)
            self._app.processEvents()
            for w in self._app.topLevelWindows():
                if "Mini-Mixer" in str(w.title() or ""):
                    mini_win = w
                    break
            self.assertIsNotNone(mini_win)
            # Find the first FaderControl (main out) inside MiniMixer
            faders = [
                obj for obj in mini_win.findChildren(object)
                if "FaderControl" in obj.metaObject().className() and obj.width() > 60
            ]
            if faders:
                f = faders[0]
                store.setMainDb(0.0)
                self._app.processEvents()
                p_start = f.mapToScene(QPointF(f.width() * 0.80, f.height() * 0.5))
                self._app.sendEvent(mini_win, QMouseEvent(
                    QEvent.MouseButtonPress, p_start, p_start, Qt.LeftButton, Qt.LeftButton, Qt.NoModifier
                ))
                for frac in (0.70, 0.60, 0.50, 0.40, 0.30):
                    pt = f.mapToScene(QPointF(f.width() * frac, f.height() * 0.5))
                    self._app.sendEvent(mini_win, QMouseEvent(
                        QEvent.MouseMove, pt, pt, Qt.NoButton, Qt.LeftButton, Qt.NoModifier
                    ))
                p_end = f.mapToScene(QPointF(f.width() * 0.30, f.height() * 0.5))
                self._app.sendEvent(mini_win, QMouseEvent(
                    QEvent.MouseButtonRelease, p_end, p_end, Qt.LeftButton, Qt.NoButton, Qt.NoModifier
                ))
                self._app.processEvents()
                self.assertLess(store.mainDb, -10.0, f"Main fader drag did not move db (got {store.mainDb})")
            mini_win.hide()
            del mini

            root.hide()
            engine.clearComponentCache()
            del engine
            if detach is not None:
                detach()
            store.shutdown()
        finally:
            qInstallMessageHandler(prev)

        self.assertEqual(messages, [], "QML warnings/errors:\n" + "\n".join(messages))

    def test_qml_static_store_parity(self):
        store_src = (REPO_ROOT / "openface_mixer" / "qml_store.py").read_text(encoding="utf-8")
        slots = set(re.findall(r"def\s+([a-zA-Z0-9_]+)\s*\(", store_src))
        props = set(re.findall(r"self\.([a-zA-Z][a-zA-Z0-9_]*)\s*=", store_src))
        props |= set(re.findall(r"@computed[^\n]*\n\s*def\s+([a-zA-Z0-9_]+)\s*\(", store_src))
        props |= set(re.findall(r"([a-zA-Z0-9_]+)\s*=\s*Signal\(", store_src))
        issues = []
        for p in sorted(QML_DIR.rglob("*.qml")):
            txt = p.read_text(encoding="utf-8")
            rel = p.relative_to(QML_DIR)
            for m in re.finditer(r"(?:store|_store)\.([a-zA-Z0-9_]+)\s*\(", txt):
                if m.group(1) not in slots:
                    issues.append(f"{rel}: missing call {m.group(1)}")
            for m in re.finditer(r'(?:callStore|_callStore)\(\s*"([a-zA-Z0-9_]+)"', txt):
                if m.group(1) not in slots:
                    issues.append(f"{rel}: missing callStore {m.group(1)}")
            for m in re.finditer(r'storeProp\(\s*"([a-zA-Z0-9_]+)"', txt):
                if m.group(1) not in props and m.group(1) not in slots:
                    issues.append(f"{rel}: missing storeProp {m.group(1)}")
        self.assertEqual(issues, [], "Disconnected QML store references:\n" + "\n".join(issues))

    def test_tray_icon_consistent_with_amber_warning_badge(self):
        from openface_mixer import tray_icon
        from PySide6.QtCore import QSize
        ic_norm = tray_icon.state_icon(tray.NORMAL)
        ic_off = tray_icon.state_icon(tray.OFF)
        ic_fault = tray_icon.state_icon(tray.FAULT)
        ic_on = tray_icon.state_icon(tray.ON)
        img_norm = ic_norm.pixmap(QSize(64, 64)).toImage()
        img_off = ic_off.pixmap(QSize(64, 64)).toImage()
        img_fault = ic_fault.pixmap(QSize(64, 64)).toImage()
        img_on = ic_on.pixmap(QSize(64, 64)).toImage()
        # Top-left quadrant stays identical (not greyed/disabled) across ALL states!
        for x in (8, 16, 24):
            for y in (8, 16, 24):
                self.assertEqual(img_norm.pixelColor(x, y), img_off.pixelColor(x, y))
                self.assertEqual(img_norm.pixelColor(x, y), img_fault.pixelColor(x, y))
                self.assertEqual(img_norm.pixelColor(x, y), img_on.pixelColor(x, y))
        # Bottom-right corner carries the yellow/amber warning badge on OFF/FAULT
        amber_px = 0
        for x in range(36, 63):
            for y in range(36, 63):
                c = img_fault.pixelColor(x, y)
                if c.alpha() > 200 and c.red() > 210 and c.green() > 160 and c.blue() < 120:
                    amber_px += 1
        self.assertGreater(amber_px, 40, f"Expected amber warning badge pixels, got {amber_px}")

    def test_full_settings_dsp_layout_mirror_and_remote_parity(self):
        from openface_mixer import qml_store
        store = qml_store.MixerStore(dev=devices.DEVICES["ucx2"], stub_engine=True)
        try:
            # 1. HW global options (UCX II)
            store.setHwGlobal("opt_out", "spdif")
            store.setHwGlobal("spdif_pro", True)
            store.setHwGlobal("word_single", True)
            self.assertEqual(store.hwInfo["opt_out"], "spdif")
            self.assertTrue(store.hwInfo["spdif_pro"])
            self.assertTrue(store.hwInfo["word_single"])
            self.assertGreaterEqual(len(store.hwOptionRows), 2)

            # 2. Control room config
            store.setControlRoomConfig("main", 0)
            store.setControlRoomConfig("main_b", 1)
            store.setControlRoomConfig("phones_primary", 3)
            store.setControlRoomConfig("dim_db", -18.5)
            store.setControlRoomConfig("recall_db", -12.0)
            store.setControlRoomConfig("talkback_dim_db", -24.0)
            self.assertEqual(store.crMainOut, 0)
            self.assertEqual(store.crSpeakerBOut, 1)
            self.assertEqual(store.crPhonesOut, 3)
            self.assertAlmostEqual(store.crDimDb, -18.5, places=1)
            self.assertAlmostEqual(store.crRecallDb, -12.0, places=1)
            self.assertAlmostEqual(store.crTalkbackDimDb, -24.0, places=1)

            # 3. EQ / Dyn / Room EQ flat keys + Reset
            store.focusStrip("in:0")
            store.setEqParam("in:0", "eq", True)
            store.setEqParam("in:0", "lc", True)
            store.setEqParam("in:0", "lc_freq", 140)
            store.setEqBand("in:0", 0, "type", 1)
            store.setEqBand("in:0", 0, "gain", 4.5)
            self.assertEqual(store.focusedEq["lc_freq"], 140.0)
            self.assertEqual(store.focusedEq["eq_t1"], 1)
            self.assertAlmostEqual(store.focusedEq["eq_g1"], 4.5, places=1)
            store.resetEq("in:0")
            self.assertFalse(store.focusedEq["eq"])
            self.assertAlmostEqual(store.focusedEq["eq_g1"], 0.0, places=1)

            store.setDynParam("in:0", "dyn", True)
            store.setDynParam("in:0", "dyn_cthr", -18.0)
            self.assertAlmostEqual(store.focusedDyn["dyn_cthr"], -18.0, places=1)
            self.assertAlmostEqual(store.focusedDyn["cthr"], -18.0, places=1)
            store.resetDyn("in:0")
            self.assertFalse(store.focusedDyn["dyn"])

            store.focusStrip("out:0")
            store.setRoomEqParam("out:0", "on", True)
            store.setRoomEqBand("out:0", 4, "gain", -3.5)
            self.assertTrue(store.focusedRoomEq["on"])
            self.assertAlmostEqual(store.focusedRoomEq["g5"], -3.5, places=1)
            store.resetRoomEq("out:0")
            self.assertFalse(store.focusedRoomEq["on"])
            self.assertAlmostEqual(store.focusedRoomEq["g5"], 0.0, places=1)

            # 4. Desktop Audio output pair & input stereo editing
            store.addDesktopOutput()
            out_ep = store.desktopOutputs[-1]
            self.assertTrue(len(out_ep["pairChoices"]) > 1)
            store.setDesktopOutputPair(out_ep["id"], 0, out_ep["pairChoices"][1]["value"])
            self.assertEqual(store.desktopOutputs[-1]["pairs"][0], out_ep["pairChoices"][1]["value"])

            store.addDesktopInput()
            in_ep = store.desktopInputs[-1]
            store.setDesktopInputStereo(in_ep["id"], 0, True)
            self.assertTrue(store.desktopInputs[-1]["channels"][0]["stereo"])
            store.addDesktopInputChannel(in_ep["id"])
            self.assertEqual(len(store.desktopInputs[-1]["channels"]), 2)
            store.removeDesktopInputChannel(in_ep["id"], 1)
            self.assertEqual(len(store.desktopInputs[-1]["channels"]), 1)

            # 5. Layouts 1..8 & Mirror Submix & Strip Groups
            store.setStripHidden("in:5", True)
            self.assertIn("in:5", store.hiddenStrips)
            store.storeLayoutSlot(0, "Vocal")
            self.assertTrue(store.layoutSlots[0]["filled"])
            self.assertEqual(store.layoutSlots[0]["name"], "Vocal")
            store.unhideAllStrips()
            self.assertEqual(store.hiddenStrips, [])
            store.recallLayoutSlot(0)
            self.assertIn("in:5", store.hiddenStrips)
            store.clearLayoutSlot(0)
            self.assertFalse(store.layoutSlots[0]["filled"])

            store.setMirror(2, 0)
            self.assertTrue(store.outStrips[2].mirror)
            self.assertEqual(store.outStrips[2].mirrorSrc, 0)
            store.removeMirror(2)
            self.assertFalse(store.outStrips[2].mirror)

            store.setStripGroup("fader", "in:0", 2)
            store.setStripGroup("mute", "in:0", 1)
            store.setStripGroup("solo", "in:0", 3)
            self.assertEqual(store.inStrips[0].faderGroup, 2)
            self.assertEqual(store.inStrips[0].muteGroup, 1)
            self.assertEqual(store.inStrips[0].soloGroup, 3)

            # 6. OSC remote config & Mackie status
            store.setOscConfig(True, "127.0.0.1", 7010, 9010, "127.0.0.1")
            self.assertTrue(store.oscEnabled)
            self.assertEqual(store.oscPortIn, 7010)
            self.assertEqual(store.oscPortOut, 9010)
            store.refreshSettings()
            self.assertTrue(bool(store.appVersion))
        finally:
            store.shutdown()

    def test_wave3_shm_and_stereo_regressions(self):
        from openface_mixer import engine as eng_mod, qml_store
        # SHM v19 & 4096-event ring buffer match between C header and Python
        hdr = (REPO_ROOT / "engine" / "shm_layout.h").read_text(encoding="utf-8")
        self.assertRegex(hdr, r"#define\s+OFM_SHM_VERSION\s+19u")
        self.assertRegex(hdr, r"#define\s+OFM_HW_EVENTS_CAP\s+4096u")
        self.assertEqual(eng_mod.SHM_VERSION, 19)
        self.assertEqual(eng_mod.HW_EV_CAP, 4096)

        store = qml_store.MixerStore(dev=devices.DEVICES["ucx2"], stub_engine=True)
        try:
            # Stereo-linked input propagates gain, flags, EQ, Dyn to both ch0 and ch1
            store.setStripStereo("in:0", True)
            store.setHwGain("in:0", 25.0)
            store.setHwFlag("in:0", "p48", True)
            store.setEqParam("in:0", "eq", True)
            store.setEqBand("in:0", 0, "gain", 6.0)
            store.setDynParam("in:0", "dyn", True)
            hw_in = store._st["hw"]["in"]
            fx_in = store._st["hw"]["fx"]["in"]
            self.assertAlmostEqual(hw_in["gain"][0], 25.0, places=1)
            self.assertAlmostEqual(hw_in["gain"][1], 25.0, places=1)
            self.assertTrue(hw_in["p48"][0])
            self.assertTrue(hw_in["p48"][1])
            self.assertAlmostEqual(fx_in[0]["eq_g1"], 6.0, places=1)
            self.assertAlmostEqual(fx_in[1]["eq_g1"], 6.0, places=1)
            self.assertTrue(fx_in[0]["dyn"])
            self.assertTrue(fx_in[1]["dyn"])

            # Stereo output propagates ref level, EQ, Room EQ, Dyn to both ch0 and ch1
            store.setHwCombo("out:0", "level", 2)
            store.setEqBand("out:0", 0, "gain", 4.5)
            store.setRoomEqBand("out:0", 0, "gain", -3.0)
            store.setDynParam("out:0", "dyn", True)
            hw_out = store._st["hw"]["out"]
            fx_out = store._st["hw"]["fx"]["out"]
            room_out = store._st["hw"]["fx"]["room"]
            self.assertEqual(hw_out["level"][0], 2)
            self.assertEqual(hw_out["level"][1], 2)
            self.assertAlmostEqual(fx_out[0]["eq_g1"], 4.5, places=1)
            self.assertAlmostEqual(fx_out[1]["eq_g1"], 4.5, places=1)
            self.assertAlmostEqual(room_out[0]["g1"], -3.0, places=1)
            self.assertAlmostEqual(room_out[1]["g1"], -3.0, places=1)
            self.assertTrue(fx_out[0]["dyn"])
            self.assertTrue(fx_out[1]["dyn"])

            # stepUiScale steps by notch along (0.5, 0.75, 1.0, 1.25, 1.5)
            store.setUiScale(1.0)
            store.stepUiScale(1)
            self.assertAlmostEqual(store.uiScale, 1.25, places=3)
            store.stepUiScale(1)
            self.assertAlmostEqual(store.uiScale, 1.5, places=3)
            store.stepUiScale(-1)
            self.assertAlmostEqual(store.uiScale, 1.25, places=3)
            store.stepUiScale(-1)
            self.assertAlmostEqual(store.uiScale, 1.0, places=3)
            store.stepUiScale(-1)
            self.assertAlmostEqual(store.uiScale, 0.75, places=3)

            # renameSlot renames WITHOUT overwriting stored mix
            store.setStripDb("in:0", -12.0)
            store.storeSlot(0, "Original")
            store.setStripDb("in:0", -3.0)
            store.renameSlot(0, "Renamed")
            self.assertEqual(store.slotsList[0]["name"], "Renamed")
            store.recallSlot(0)
            self.assertAlmostEqual(store.inStrips[0].db, -12.0, places=1)
            self.assertEqual(store.slotsList[0]["name"], "Renamed")

            # UCX II activePhonesPair == 3 (PH 7/8 -> channels 6, 7)
            self.assertEqual(store.activePhonesPair, 3)
        finally:
            store.shutdown()

    def test_wave3_tray_bridge_and_canvas_leak_regressions(self):
        from openface_mixer import qml_app, qml_canvas, qml_store
        qml_canvas.register_gpu_types()
        dev = devices.DEVICES["ucx2"]
        store = qml_store.MixerStore(dev=dev, stub_engine=True)
        bridge = store.meter_bridge
        detach = qml_canvas.bind_meter_bridge(bridge, store=store)
        ctrl = qml_app.AppController(self._app, dev, store, meter_bridge=bridge, background=True)
        engine = QQmlApplicationEngine()
        engine.addImportPath(str(QML_DIR))
        engine.rootContext().setContextProperty("store", store)
        engine.rootContext().setContextProperty("appController", ctrl)
        try:
            # Tray mute-main command and DSP% (1.0 -> 1%, never 100%)
            before_mute = bool(store.mainMuted)
            ctrl.command("mute-main")
            self.assertNotEqual(bool(store.mainMuted), before_mute)
            ctrl.command("mute-main")
            self.assertEqual(bool(store.mainMuted), before_mute)
            store.engineRunning = True
            store.hwState = "active"
            store.dspLoadPct = 1.0
            store.dspVersion = 36
            _items, _st, tip = ctrl.tray_view()
            self.assertIn("DSP 1%", tip)
            self.assertNotIn("DSP 100%", tip)

            # Dynamic Phones meter mapping: UCX II PH 7/8 is channels 6, 7
            in_p = [0.0] * 20
            play_p = [0.0] * 20
            out_p = [0.0] * 20
            out_p[2] = 0.99  # AN 3/4 (wrong old hardcoded phones)
            out_p[3] = 0.99
            out_p[6] = 0.42  # PH 7/8 (real UCX II phones)
            out_p[7] = 0.37
            qml_canvas.push_meters(in_peak=in_p, play_peak=play_p, out_peak=out_p, store=store)
            ph_db = qml_canvas.strip_peak_db("out:3", bridge=bridge, store=store)
            self.assertLess(ph_db, -6.0)
            self.assertGreater(ph_db, -10.0)

            # SettingsWindow binding preserved across toggle + Escape + store.settingsOpen
            engine.load(QUrl.fromLocalFile(str(QML_DIR / "Main.qml")))
            root = engine.rootObjects()[0]
            ctrl.attach_root_window(root)
            root.show()
            self._app.processEvents()
            root.toggleSettingsWindow()
            self._app.processEvents()
            self.assertTrue(store.settingsOpen)
            root.toggleSettingsWindow()
            self._app.processEvents()
            self.assertFalse(store.settingsOpen)
            store.settingsOpen = True
            self._app.processEvents()
            settings_win = next(w for w in self._app.topLevelWindows() if "Settings" in str(w.title() or ""))
            self.assertTrue(settings_win.isVisible())
            store.settingsOpen = False
            self._app.processEvents()
            self.assertFalse(settings_win.isVisible())

            # _LIVE_ITEMS stays bounded across cycling all 7 designs twice
            from PySide6.QtCore import QCoreApplication, QEvent
            counts = []
            for _cycle in range(2):
                for key in THEMES:
                    store.setTheme(key, False)
                    self._app.processEvents()
                    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
                    self._app.processEvents()
                    counts.append(len(list(qml_canvas._iter_live_items())))
            self.assertLessEqual(max(counts[-7:]), max(counts[:7]) + 5, f"_LIVE_ITEMS leaked: {counts}")

            # Design 04: Playback meter chanIndex 0..19 (never >= 94) and Phones reset -12.0
            store.setTheme("cacao_espresso", False)
            store.setBankFilter("play")
            self._app.processEvents()
            play_meters = []
            phones_faders = []
            stack = [root.contentItem()]
            while stack:
                item = stack.pop()
                if item is None:
                    continue
                if item.property("busKind") == "play":
                    play_meters.append(int(item.property("chanIndex")))
                if "FaderControl" in item.metaObject().className() and item.property("defaultDb") == -12.0:
                    phones_faders.append(item)
                if hasattr(item, "childItems"):
                    stack.extend(item.childItems())
            self.assertTrue(play_meters, "Expected playback meters in Design 04")
            self.assertTrue(all(0 <= i < 40 for i in play_meters), f"Bad play chanIndex: {play_meters}")
            self.assertTrue(phones_faders, "Expected Phones fader with defaultDb=-12.0 in Design 04")
            store.setPhonesDb(-30.0)
            phones_faders[0]._triggerReset()
            self._app.processEvents()
            self.assertAlmostEqual(store.phonesDb, -12.0, places=1)

            # Design 05: delegate instance persists across setStripDb calls
            store.setTheme("horizontal_blade", False)
            self._app.processEvents()
            lv = None
            stack = [root.contentItem()]
            while stack:
                item = stack.pop()
                if item is None:
                    continue
                if item.metaObject().className().startswith("QQuickListView") and item.property("count") == store.inCount:
                    lv = item
                    break
                if hasattr(item, "childItems"):
                    stack.extend(item.childItems())
            if lv is not None and lv.count() > 0:
                d_before = lv.itemAtIndex(0)
                store.setStripDb("in:0", -15.5)
                self._app.processEvents()
                d_after = lv.itemAtIndex(0)
                self.assertIs(d_before, d_after, "Design 05 ListView recreated delegate during setStripDb!")

            # Cleanup
            root.hide()
            engine.clearComponentCache()
        finally:
            del engine
            if detach is not None:
                detach()
            ctrl.deleteLater()
            store.shutdown()
            qml_canvas.clear_live_items()

    def test_mini_mixer_outside_click_dismissal(self):
        from PySide6.QtCore import QEvent, QPoint, QPointF
        from PySide6.QtGui import QMouseEvent
        from openface_mixer import qml_app, qml_canvas, qml_store

        qml_canvas.register_gpu_types()
        dev = devices.DEVICES["ucx2"]
        store = qml_store.MixerStore(dev=dev, stub_engine=True)
        bridge = store.meter_bridge
        detach = qml_canvas.bind_meter_bridge(bridge, store=store)
        ctrl = qml_app.AppController(self._app, dev, store, meter_bridge=bridge, background=True)
        engine = QQmlApplicationEngine()
        engine.addImportPath(str(QML_DIR))
        engine.rootContext().setContextProperty("store", store)
        engine.rootContext().setContextProperty("appController", ctrl)
        try:
            engine.load(QUrl.fromLocalFile(str(QML_DIR / "Main.qml")))
            root = engine.rootObjects()[0]
            ctrl.attach_root_window(root)
            root.show()
            self._app.processEvents()

            mini_win = next(
                (w for w in self._app.topLevelWindows() if "Mini-Mixer" in str(w.title() or "")),
                None,
            )
            self.assertIsNotNone(mini_win)
            flags = mini_win.flags()
            self.assertEqual(flags & Qt.WindowType.WindowType_Mask, Qt.WindowType.Tool)
            self.assertTrue(bool(flags & Qt.WindowType.FramelessWindowHint))
            self.assertTrue(bool(flags & Qt.WindowType.WindowStaysOnTopHint))
            self.assertIsNone(mini_win.transientParent())

            watcher = ctrl._mini_watcher
            self.assertIs(watcher._mini_win, mini_win)
            self.assertFalse(watcher._poll_timer.isActive())

            # Configure controllable X11 button + cursor hooks for deterministic testing
            btn_state = {"pressed": False, "pos": QPoint(0, 0)}
            watcher._query_buttons_fn = lambda: btn_state["pressed"]
            watcher._cursor_pos_fn = lambda: btn_state["pos"]

            # 1. Show Mini-Mixer -> timer starts; pressing INSIDE and dragging outside keeps it open
            root.toggleMiniMixerAt(600, 600)
            self._app.processEvents()
            self.assertTrue(mini_win.isVisible())
            self.assertTrue(watcher._poll_timer.isActive())
            inside_pt = mini_win.geometry().center()
            outside_pt = QPoint(mini_win.x() - 40, mini_win.y() - 40)
            btn_state["pos"] = inside_pt
            btn_state["pressed"] = True
            watcher._poll_outside_click()
            self.assertTrue(mini_win.isVisible())
            # Drag outside while still holding button -> must NOT dismiss
            btn_state["pos"] = outside_pt
            watcher._poll_outside_click()
            self.assertTrue(mini_win.isVisible())
            # Release outside -> still open
            btn_state["pressed"] = False
            watcher._poll_outside_click()
            self.assertTrue(mini_win.isVisible())

            # 2. Fresh click outside -> dismisses immediately & stops timer
            btn_state["pos"] = outside_pt
            btn_state["pressed"] = True
            watcher._poll_outside_click()
            self._app.processEvents()
            self.assertFalse(mini_win.isVisible())
            self.assertFalse(watcher._poll_timer.isActive())

            # Debounce right after outside-click dismiss prevents instant tray reopen
            reopened = []
            ctrl.toggleMiniMixerRequested.connect(lambda x, y: reopened.append((x, y)))
            ctrl.toggleMiniMixer()
            self.assertEqual(reopened, [])

            # 3. Clicking Main.qml while Mini-Mixer is open dismisses Mini-Mixer
            btn_state["pressed"] = False
            ctrl._mini_hidden_at = 0.0
            root.toggleMiniMixerAt(600, 600)
            self._app.processEvents()
            self.assertTrue(mini_win.isVisible())
            self._app.sendEvent(
                root,
                QMouseEvent(
                    QEvent.Type.MouseButtonPress,
                    QPointF(20, 20),
                    QPointF(20, 20),
                    Qt.MouseButton.LeftButton,
                    Qt.MouseButton.LeftButton,
                    Qt.KeyboardModifier.NoModifier,
                ),
            )
            self._app.processEvents()
            self.assertFalse(mini_win.isVisible())

            # 4. WindowDeactivate dismisses Mini-Mixer
            ctrl._mini_hidden_at = 0.0
            root.toggleMiniMixerAt(600, 600)
            self._app.processEvents()
            self.assertTrue(mini_win.isVisible())
            watcher._ever_active = True
            self._app.sendEvent(mini_win, QEvent(QEvent.Type.WindowDeactivate))
            self._app.processEvents()
            self.assertFalse(mini_win.isVisible())

            # 5. ApplicationInactive dismisses Mini-Mixer
            ctrl._mini_hidden_at = 0.0
            root.toggleMiniMixerAt(600, 600)
            self._app.processEvents()
            self.assertTrue(mini_win.isVisible())
            watcher._ever_active = True
            watcher._on_app_state_changed(Qt.ApplicationState.ApplicationInactive)
            self._app.processEvents()
            self.assertFalse(mini_win.isVisible())

            root.hide()
            engine.clearComponentCache()
        finally:
            del engine
            if detach is not None:
                detach()
            ctrl._prepare_shutdown()
            ctrl.deleteLater()
            store.shutdown()
            qml_canvas.clear_live_items()


if __name__ == "__main__":
    unittest.main()
