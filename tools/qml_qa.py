#!/usr/bin/env python3
"""Isolated GPU/offscreen verification, resize benchmark, and screenshot capture for LinuxFace Mixer QML.

Always runs with stub_engine=True and fully redirected temp config paths so live hardware
and the user's real ~/.config/linuxface-mixer are never touched.
"""
import argparse
import os
import pathlib
import statistics
import sys
import tempfile
import time

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _make_demo_peaks(n_in=20, n_play=10, n_out=10):
    from openface_mixer import model
    src = [0.0] * model.N_SRC
    out = [0.0] * model.N_OUT
    in_vals = [0.78, 0.71, 0.54, 0.42, 0.28, 0.19, 0.62, 0.58, 0.31, 0.24,
               0.48, 0.44, 0.35, 0.30, 0.15, 0.12, 0.22, 0.20, 0.08, 0.06]
    play_vals = [0.84, 0.80, 0.65, 0.60, 0.45, 0.40, 0.33, 0.29, 0.18, 0.14]
    out_vals = [0.86, 0.82, 0.52, 0.49, 0.34, 0.31, 0.72, 0.68, 0.21, 0.18]
    for i, v in enumerate(in_vals[:n_in]):
        src[i] = v
    for i, v in enumerate(play_vals[:n_play]):
        src[model.N_IN + i] = v
    for i, v in enumerate(out_vals[:n_out]):
        out[i] = v
    return src, out


def _pump(app, ms=120, bridge=None, demo=None):
    deadline = time.monotonic() + ms / 1000.0
    while time.monotonic() < deadline:
        if bridge is not None and demo is not None:
            bridge.inject_demo_peaks(demo[0], demo[1])
        app.processEvents()
        time.sleep(0.016)
    if bridge is not None and demo is not None:
        bridge.inject_demo_peaks(demo[0], demo[1])
    app.processEvents()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--capture", default="", help="Output directory for PNG screenshots")
    parser.add_argument("--bench", action="store_true", help="Run 80-step resize benchmark")
    parser.add_argument("--hidpi-only", action="store_true", help="Capture only hidpi_2x.png")
    args = parser.parse_args()

    os.environ.setdefault("QSG_RENDER_LOOP", "basic")

    with tempfile.TemporaryDirectory(prefix="linuxface-mixer-qa-") as tmp:
        tmp_path = pathlib.Path(tmp)
        cfg_dir = tmp_path / "xdg" / "linuxface-mixer"
        cfg_dir.mkdir(parents=True, exist_ok=True)
        rt_dir = tmp_path / "rt"
        rt_dir.mkdir(parents=True, exist_ok=True)
        os.environ["HOME"] = str(tmp_path)
        os.environ["XDG_CONFIG_HOME"] = str(tmp_path / "xdg")
        os.environ["XDG_RUNTIME_DIR"] = str(rt_dir)

        from PySide6.QtCore import QtMsgType, QUrl, qInstallMessageHandler
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQml import QQmlApplicationEngine
        from PySide6.QtWidgets import QApplication

        from openface_mixer import config, devices, gpu, qml_app, qml_canvas, qml_store

        config.CONFIG_DIR = cfg_dir
        config.UI_FILE = cfg_dir / "ui.json"
        config.DEVICE_FILE = cfg_dir / "device"

        warnings = []

        def _msg_handler(msg_type, _ctx, msg):
            if msg_type in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
                text = str(msg)
                if "This plugin does not support" in text:
                    return
                warnings.append(text)

        prev_handler = qInstallMessageHandler(_msg_handler)

        gpu_on = not gpu.is_offscreen_platform()
        gpu.configure_gpu_format(gpu_on)
        gpu.configure_quick_rhi(gpu_on)
        QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
            QGuiApplication.highDpiScaleFactorRoundingPolicy().PassThrough
        )

        app = QApplication.instance() or QApplication([])
        qml_app.register_bundled_fonts()
        backend = qml_canvas.register_gpu_types()
        print(f"platform={app.platformName()} backend={backend} gpu_on={gpu_on}")

        dev = devices.DEVICES["ucx2"]
        store = qml_store.MixerStore(dev=dev, stub_engine=True)
        # Seed realistic Desktop Audio endpoint matching user's screenshot
        store._st["desktop_endpoints"] = [
            {
                "id": "ep-main",
                "name": "Playback (Fireface UCX II)",
                "enabled": True,
                "layout": "stereo",
                "pairs": [0],
                "inputs": [{"ch": 0, "stereo": False}],
            }
        ]
        # Seed realistic live-looking mix & telemetry (decoded 0x2406 -> 6% on DSP v36)
        store.engineRunning = True
        store.hwState = "active"
        store.hwText = "Active"
        store.sampleRate = 48000
        store.clockSource = "internal"
        store.dspLoadPct = 6.0
        store.dspVersion = 36
        store.hwRoutes = 42
        store.gpuLabel = gpu.gpu_renderer_label() if gpu_on else "Software raster (offscreen)"
        store._rebuild_all()
        store.storeSlot(0, "Tracking")
        store.storeSlot(1, "Mix")
        store.activeSlot = 0
        # Give a few inputs musical fader levels so strips look alive
        store.setStripDb("in:0", -4.5)
        store.setStripDb("in:1", -2.0)
        store.setStripDb("in:2", -8.0)
        store.setStripDb("in:6", -6.0)
        store.setStripDb("play:0", 0.0)
        store.setStripDb("out:0", -12.0)
        store.setStripDb("out:6", -15.5)
        store.setMainDb(-12.0)
        store.setPhonesDb(-15.5)

        bridge = store.meter_bridge
        detach = qml_canvas.bind_meter_bridge(bridge)
        ctrl = qml_app.AppController(app, dev, store, meter_bridge=bridge, background=True)
        engine = QQmlApplicationEngine()
        qml_dir = REPO_ROOT / "openface_mixer" / "qml"
        engine.addImportPath(str(qml_dir))
        engine.rootContext().setContextProperty("store", store)
        engine.rootContext().setContextProperty("appController", ctrl)
        engine.load(QUrl.fromLocalFile(str(qml_dir / "Main.qml")))
        assert engine.rootObjects(), "Main.qml failed to load"
        root = engine.rootObjects()[0]
        ctrl.attach_root_window(root)
        demo = _make_demo_peaks()

        root.setWidth(1600)
        root.setHeight(960)
        root.show()
        _pump(app, 250, bridge, demo)

        if args.capture:
            out_dir = pathlib.Path(args.capture)
            out_dir.mkdir(parents=True, exist_ok=True)

            def _save(win, name, wait_ms=220):
                _pump(app, wait_ms, bridge, demo)
                img = win.grabWindow()
                dest = out_dir / name
                ok = img.save(str(dest), "PNG")
                print(f"captured {dest.name} ({img.width()}x{img.height()}) ok={ok}")

            if args.hidpi_only:
                store.setTheme("obsidian_vector", False)
                store.setUiScale(1.0)
                root.setWidth(1280)
                root.setHeight(768)
                _save(root, "hidpi_2x.png", 260)
            else:
                themes = [
                    ("01_obsidian_vector.png", "obsidian_vector"),
                    ("02_ucx2_faceplate.png", "ucx2_faceplate"),
                    ("03_copper_analog.png", "copper_analog"),
                    ("04_cacao_espresso.png", "cacao_espresso"),
                    ("05_horizontal_blade.png", "horizontal_blade"),
                    ("06_switchpoint_ghost.png", "switchpoint_ghost"),
                    ("07_focus_inspector.png", "focus_inspector"),
                ]
                for fname, key in themes:
                    store.setViewMode("mixer")
                    store.setTheme(key, False)
                    store.setUiScale(1.0)
                    root.setWidth(1600)
                    root.setHeight(960)
                    _save(root, fname, 280)

                # Analyzer & Matrix on default Obsidian theme
                store.setTheme("obsidian_vector", False)
                store.setViewMode("analyzer")
                _save(root, "09_analyzer.png", 260)
                store.setViewMode("matrix")
                _save(root, "10_matrix.png", 260)
                store.setViewMode("mixer")

                # Mini-Mixer
                mini = root.findChild(object, "")
                # Locate MiniMixer and SettingsWindow via topLevelWindows
                mini_win = None
                settings_win = None
                root.toggleMiniMixerAt(1400, 900)
                _pump(app, 200, bridge, demo)
                root.toggleSettingsWindow()
                _pump(app, 200, bridge, demo)
                for w in app.topLevelWindows():
                    t = str(w.title() or "")
                    if "Mini-Mixer" in t:
                        mini_win = w
                    elif "Settings" in t:
                        settings_win = w

                if mini_win is not None:
                    _save(mini_win, "08_mini_mixer.png", 220)
                    mini_win.hide()

                if settings_win is not None:
                    settings_win.setWidth(1040)
                    settings_win.setHeight(680)
                    for fname, tab, idx in [
                        ("11_settings_interface.png", "interface", 0),
                        ("12_settings_desktop_audio.png", "desktop", 2),
                        ("13_settings_view.png", "view", 3),
                    ]:
                        store.settingsTab = tab
                        settings_win.setProperty("activeTab", idx)
                        _save(settings_win, fname, 260)
                    settings_win.hide()

                # Scale sweep on Obsidian Vector
                store.setTheme("obsidian_vector", False)
                store.setViewMode("mixer")
                for fname, sc in [
                    ("scale_050.png", 0.5),
                    ("scale_075.png", 0.75),
                    ("scale_125.png", 1.25),
                    ("scale_150.png", 1.5),
                ]:
                    store.setUiScale(sc)
                    root.setWidth(1280)
                    root.setHeight(768)
                    _save(root, fname, 240)
                store.setUiScale(1.0)
                del mini

        if args.bench:
            store.setTheme("obsidian_vector", False)
            store.setViewMode("mixer")
            store.setUiScale(1.0)
            _pump(app, 200, bridge, demo)
            times = []
            steps = 80
            for i in range(steps):
                t = i / (steps - 1)
                frac = t * 2.0 if t < 0.5 else (1.0 - t) * 2.0
                w = int(round(1600 - (1600 - 880) * frac))
                h = int(round(960 - (960 - 640) * frac))
                t0 = time.perf_counter()
                root.setWidth(w)
                root.setHeight(h)
                app.processEvents()
                if gpu_on:
                    root.requestUpdate()
                    app.processEvents()
                times.append((time.perf_counter() - t0) * 1000.0)
            times_sorted = sorted(times)
            p95 = times_sorted[int(0.95 * (len(times_sorted) - 1))]
            print(
                f"resize_bench steps={steps} mean_ms={statistics.mean(times):.2f} "
                f"median_ms={statistics.median(times):.2f} p95_ms={p95:.2f} "
                f"max_ms={max(times):.2f}"
            )

        root.hide()
        engine.clearComponentCache()
        del engine
        if detach is not None:
            detach()
        store.shutdown()
        qInstallMessageHandler(prev_handler)

        print(f"qml_warnings={len(warnings)}")
        for w in warnings[:20]:
            print("  WARN:", w)
        if warnings:
            sys.exit(1)


if __name__ == "__main__":
    main()
