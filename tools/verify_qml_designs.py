#!/usr/bin/env python3
"""Live RTX 5090 OpenGL interactive test and full visual screenshot suite for LinuxFace Mixer QML.

Runs strictly against an isolated temporary HOME/XDG_CONFIG_HOME/XDG_RUNTIME_DIR with
stub_engine=True so live user config and RME Fireface UCX II hardware are never touched.
"""
import os
import pathlib
import shutil
import sys
import tempfile
import time
from unittest import mock

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

OUT_DIR = REPO_ROOT / "artifacts" / "verification" / "linuxface-v1"


def _pump(app, ms=120):
    end = time.monotonic() + ms / 1000.0
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


def _grab(win, name, app):
    _pump(app, 180)
    win.requestUpdate()
    _pump(app, 120)
    img = win.grabWindow()
    path = OUT_DIR / name
    img.save(str(path), "PNG")
    print(f"  saved {name} ({img.width()}x{img.height()})")
    return img


def _demo_peaks():
    in_p = [0.78, 0.72, 0.65, 0.44, 0.30, 0.22, 0.69, 0.60, 0.35, 0.29,
            0.55, 0.49, 0.41, 0.33, 0.19, 0.14, 0.28, 0.24, 0.12, 0.08]
    out_p = [0.86, 0.82, 0.61, 0.58, 0.44, 0.40, 0.73, 0.69, 0.28, 0.22]
    return in_p, out_p


def _inject(bridge, app):
    in_p, out_p = _demo_peaks()
    src = in_p + [0.0] * (94 - len(in_p)) + [0.62, 0.58, 0.0, 0.0, 0.48, 0.44, 0.66, 0.62, 0.31, 0.29]
    for _ in range(3):
        bridge.inject_demo_peaks(src, out_p)
        _pump(app, 30)


def _build_tray_contact_sheet():
    from PySide6.QtCore import QRect, QSize, Qt
    from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen
    from openface_mixer import tray, tray_icon

    w, h = 760, 210
    img = QImage(w, h, QImage.Format_ARGB32)
    img.fill(QColor("#14171c"))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setRenderHint(QPainter.TextAntialiasing, True)

    p.setPen(QColor("#e8e2d2"))
    f_title = QFont("Sora")
    f_title.setPixelSize(16)
    f_title.setBold(True)
    p.setFont(f_title)
    p.drawText(24, 34, "LinuxFace Mixer System Tray Icon States (Consistent Icon + Amber Warning Badge)")

    states = [
        (tray.NORMAL, "NORMAL", "Engine running"),
        (tray.ON, "ON", "Dim / Main mute"),
        (tray.OFF, "OFF", "Connecting"),
        (tray.FAULT, "FAULT", "Engine stopped"),
    ]
    f_lbl = QFont("JetBrains Mono")
    f_lbl.setPixelSize(12)
    f_lbl.setBold(True)
    f_sub = QFont("Sora")
    f_sub.setPixelSize(11)

    for idx, (st, title, sub) in enumerate(states):
        cx = 95 + idx * 185
        # Dark Cinnamon-like taskbar strip swatch
        bar = QRect(cx - 72, 58, 144, 90)
        p.setBrush(QColor("#20242b"))
        p.setPen(QPen(QColor("#323a47"), 1))
        p.drawRoundedRect(bar, 10, 10)

        ic = tray_icon.state_icon(st)
        # Draw 64x64 preview + 22x22 actual panel size beside it
        pm64 = ic.pixmap(QSize(64, 64))
        pm22 = ic.pixmap(QSize(22, 22))
        p.drawPixmap(cx - 48, 71, pm64)
        p.drawPixmap(cx + 30, 92, pm22)

        p.setFont(f_lbl)
        p.setPen(QColor("#e5c279") if st in (tray.OFF, tray.FAULT) else QColor("#eceae2"))
        p.drawText(QRect(cx - 80, 158, 160, 20), Qt.AlignHCenter, title)
        p.setFont(f_sub)
        p.setPen(QColor("#9e9d95"))
        p.drawText(QRect(cx - 80, 178, 160, 20), Qt.AlignHCenter, sub)

    p.end()
    out = OUT_DIR / "18_tray_icons_sheet.png"
    img.save(str(out), "PNG")
    print(f"  saved {out.name} ({img.width()}x{img.height()})")


def _walk_items(item):
    if item is None:
        return
    yield item
    if hasattr(item, "childItems"):
        for ch in item.childItems():
            yield from _walk_items(ch)


def _drag_vertical_fader(app, win, store, key="in:0"):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    faders = [
        o for o in _walk_items(win.contentItem())
        if o.isVisible()
        and o.property("capStyle") is not None
        and o.property("orientation") == "vertical"
        and o.height() > 100
    ]
    if not faders:
        print("  WARN: no visible vertical FaderControl found")
        return False
    f = faders[0]
    store.setStripDb(key, 0.0)
    _pump(app, 60)
    obj_before = store.inStrips[0]
    p0 = f.mapToScene(QPointF(f.width() * 0.5, f.height() * 0.25))
    app.sendEvent(win, QMouseEvent(QEvent.MouseButtonPress, p0, p0, Qt.LeftButton, Qt.LeftButton, Qt.NoModifier))
    for frac in (0.35, 0.48, 0.62, 0.74):
        pt = f.mapToScene(QPointF(f.width() * 0.5, f.height() * frac))
        app.sendEvent(win, QMouseEvent(QEvent.MouseMove, pt, pt, Qt.NoButton, Qt.LeftButton, Qt.NoModifier))
    p1 = f.mapToScene(QPointF(f.width() * 0.5, f.height() * 0.74))
    app.sendEvent(win, QMouseEvent(QEvent.MouseButtonRelease, p1, p1, Qt.LeftButton, Qt.NoButton, Qt.NoModifier))
    _pump(app, 60)
    db_after = store.inStrips[0].db
    same_obj = store.inStrips[0] is obj_before
    print(f"  fader drag check ({key}): 0.0 -> {db_after:.2f} dB, same_obj={same_obj}")
    return db_after < -5.0 and same_obj


def main():
    if (
        os.environ.get("LINUXFACE_ALLOW_VISIBLE_DISPLAY") != "1"
        and os.environ.get("LINUXFACE_HIDDEN_DISPLAY") != "1"
        and os.environ.get("QT_QPA_PLATFORM") != "offscreen"
    ):
        xvfb = shutil.which("xvfb-run")
        if xvfb:
            env = dict(os.environ)
            env["LINUXFACE_HIDDEN_DISPLAY"] = "1"
            env["QT_QPA_PLATFORM"] = "xcb"
            env["QSG_RENDER_LOOP"] = "basic"
            env.pop("DISPLAY", None)
            os.execvpe(
                xvfb,
                [xvfb, "-a", "-s", "-screen 0 1920x1080x24 +extension GLX", sys.executable, *sys.argv],
                env,
            )
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    os.environ.setdefault("QSG_RENDER_LOOP", "basic")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        cfg = pathlib.Path(tmp) / "linuxface-mixer"
        cfg.mkdir(parents=True, exist_ok=True)
        with (
            mock.patch.dict(os.environ, {
                "HOME": tmp,
                "XDG_CONFIG_HOME": tmp,
                "XDG_RUNTIME_DIR": tmp,
            }),
        ):
            from openface_mixer import config, devices, qml_app, qml_canvas
            with (
                mock.patch.object(config, "CONFIG_DIR", cfg),
                mock.patch.object(config, "UI_FILE", cfg / "ui.json"),
                mock.patch.object(config, "DEVICE_FILE", cfg / "device"),
            ):
                handle = qml_app.create_qml_app(
                    devices.DEVICES["ucx2"],
                    background=False,
                    show=True,
                    stub_engine=True,
                    use_tray=False,
                )
                app = handle.app
                store = handle.store
                root = handle.root_window
                bridge = handle.meter_bridge

                # Seed realistic studio session state (stub only)
                store.engineRunning = True
                store.hwState = "active"
                store.hwText = "Active"
                store.dspLoadPct = 6.0
                store.dspVersion = 36
                store.hwRoutes = 42
                store.setStripDb("in:0", -4.5)
                store.setStripDb("in:1", -2.0)
                store.setStripDb("in:2", -8.0)
                store.setHwFlag("in:2", "hiz", True)
                store.setHwGain("in:2", 12.5)
                store.setHwCombo("in:2", "level", 1)
                store.setStripDb("in:6", -6.0)
                store.setStripDb("out:0", -12.0)
                store.setStripDb("out:3", -15.5)
                store.storeSlot(0, "Tracking")
                store.storeSlot(1, "Mix")
                store.selectSubmix(3)
                store.addDesktopOutput()
                store.addDesktopInput()
                store.clearToast()

                root.resize(1600, 960)
                _pump(app, 250)
                backend = qml_canvas.active_backend()
                print(f"Backend: {backend}, Platform: {os.environ.get('QT_QPA_PLATFORM')}, GPU: {store.gpuLabel}, Errors: {len(handle.errors)}")
                if os.environ.get("LINUXFACE_ALLOW_VISIBLE_DISPLAY") == "1":
                    assert backend == "canvas_painter", f"Expected canvas_painter, got {backend}"

                # 1. Obsidian Vector + Channel + EQ Inspector (focus AN 3 with Hi-Z + gain)
                store.setTheme("obsidian_vector", True)
                store.closeDrawer()
                store.setViewMode("mixer")
                store.clearToast()
                _inject(bridge, app)
                _grab(root, "01_obsidian_vector.png", app)

                assert _drag_vertical_fader(app, root, store, "in:0"), "Obsidian vertical fader drag failed"
                store.setStripDb("in:0", -4.5)

                store.toggleDrawer("in:2", "channel")
                store.clearToast()
                _inject(bridge, app)
                _grab(root, "01_obsidian_channel.png", app)

                store.setEqParam("in:2", "eq", True)
                store.setEqParam("in:2", "lc", True)
                store.setEqParam("in:2", "lc_freq", 90)
                store.setEqBand("in:2", 0, "gain", 3.5)
                store.setEqBand("in:2", 1, "gain", -2.0)
                store.setEqBand("in:2", 2, "gain", 4.0)
                store.drawerTab = "eq"
                store.clearToast()
                _inject(bridge, app)
                _grab(root, "01_obsidian_eq.png", app)

                # 2. UCX II Half-Rack Faceplate
                store.closeDrawer()
                store.setTheme("ucx2_faceplate", True)
                store.focusStrip("in:0")
                store.clearToast()
                _inject(bridge, app)
                _grab(root, "02_ucx2_faceplate.png", app)

                store.toggleDrawer("in:2", "channel")
                store.clearToast()
                _inject(bridge, app)
                _grab(root, "02_ucx2_drawer.png", app)

                # 3. Copper Analog Hybrid
                store.closeDrawer()
                store.setTheme("copper_analog", True)
                store.focusStrip("in:2")
                store.clearToast()
                _inject(bridge, app)
                _grab(root, "03_copper_analog.png", app)

                # 4. Cacao Espresso & Honey Gold
                store.closeDrawer()
                store.setTheme("cacao_espresso", True)
                store.focusStrip("in:2")
                store.clearToast()
                _inject(bridge, app)
                _grab(root, "04_cacao_espresso.png", app)

                # Switch Cacao side deck to DSP tab
                store.toggleDrawer("in:2", "channel")
                store.clearToast()
                _pump(app, 100)
                for o in _walk_items(root.contentItem()):
                    if o.property("sideTab") is not None:
                        o.setProperty("sideTab", "dsp")
                _inject(bridge, app)
                _grab(root, "04_cacao_dsp.png", app)

                # 5. Horizontal Blade Rack
                store.closeDrawer()
                store.setTheme("horizontal_blade", True)
                store.clearToast()
                _inject(bridge, app)
                _grab(root, "05_horizontal_blade.png", app)

                store.toggleDrawer("in:2", "channel")
                store.clearToast()
                _inject(bridge, app)
                _grab(root, "05_blade_drawer.png", app)

                # 6. Switchpoint Ghost Rail
                store.closeDrawer()
                store.setTheme("switchpoint_ghost", True)
                store.clearToast()
                _inject(bridge, app)
                _grab(root, "06_switchpoint_ghost.png", app)

                store.toggleDrawer("in:2", "eq")
                store.clearToast()
                _inject(bridge, app)
                _grab(root, "06_ghost_drawer.png", app)

                # 7. Focus Inspector (+ Reverb/Echo DarkComboBox & DarkSlider shot)
                store.closeDrawer()
                store.setTheme("focus_inspector", True)
                store.focusStrip("in:2")
                store.clearToast()
                _inject(bridge, app)
                _grab(root, "07_focus_inspector.png", app)

                for o in _walk_items(root.contentItem()):
                    if o.property("activeTab") is not None and hasattr(o, "setProperty") and "DspInspectorPane" in o.metaObject().className():
                        o.setProperty("activeTab", "fx")
                _pump(app, 120)
                _grab(root, "07_focus_inspector_fx.png", app)

                # Scale 125% check on Obsidian Vector
                store.setTheme("obsidian_vector", True)
                store.setUiScale(1.25)
                store.closeDrawer()
                store.clearToast()
                _inject(bridge, app)
                _grab(root, "01_obsidian_scale_125.png", app)
                store.setUiScale(1.0)

                # 8. Mini-Mixer
                store.setTheme("obsidian_vector", True)
                store.clearToast()
                root.toggleMiniMixerAt(1600, 1030)
                _pump(app, 180)
                mini_win = next((w for w in app.topLevelWindows() if "Mini-Mixer" in str(w.title() or "")), None)
                if mini_win is not None:
                    _inject(bridge, app)
                    _grab(mini_win, "08_mini_mixer.png", app)
                    mini_win.hide()

                # 9. Analyzer & 10. Matrix
                store.setViewMode("analyzer")
                store.clearToast()
                _inject(bridge, app)
                _grab(root, "09_analyzer.png", app)

                store.setViewMode("matrix")
                store.clearToast()
                _pump(app, 150)
                _grab(root, "10_matrix.png", app)

                # 11..17. ALL 7 Settings tabs
                store.setViewMode("mixer")
                store.setHwGlobal("opt_out", "adat")
                store.setHwGlobal("spdif_pro", False)
                store.setOscConfig(False, "127.0.0.1", 7001, 9001, "")
                store.clearToast()
                store.settingsOpen = True
                _pump(app, 200)
                settings_win = next((w for w in app.topLevelWindows() if "Settings" in str(w.title() or "")), None)
                assert settings_win is not None, "Settings window not found"
                tab_shots = [
                    ("interface", "11_settings_interface.png"),
                    ("control", "12_settings_control.png"),
                    ("desktop", "13_settings_desktop.png"),
                    ("view", "14_settings_view.png"),
                    ("remote", "15_settings_remote.png"),
                    ("files", "16_settings_files.png"),
                    ("about", "17_settings_about.png"),
                ]
                for tkey, fname in tab_shots:
                    store.settingsTab = tkey
                    _pump(app, 160)
                    _grab(settings_win, fname, app)
                store.settingsOpen = False

                # 18. Tray icon contact sheet
                _build_tray_contact_sheet()

                print(f"Final QML warning/error count: {len(handle.errors)}")
                for e in handle.errors:
                    print("  QML:", e)
                handle.close()
                assert not handle.errors, f"Had {len(handle.errors)} QML warnings/errors!"


if __name__ == "__main__":
    main()
