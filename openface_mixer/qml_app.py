"""Qt Quick / QML application entry point for LinuxFace Mixer.

Reuses single-instance socket and flock logic from openface_mixer.app and tray menu
definitions from openface_mixer.tray while presenting the Qt 6.12 QML + QCanvasPainter UI.
"""
import ast
import ctypes
import ctypes.util
from dataclasses import dataclass, field
import inspect
import os
import subprocess
import sys
import time
from pathlib import Path

from PySide6.QtCore import Property, QEvent, QObject, QPoint, QTimer, QUrl, Qt, Signal, Slot
from PySide6.QtGui import QActionGroup, QCursor, QFontDatabase, QGuiApplication, QIcon, QWindow
from PySide6.QtNetwork import QLocalSocket
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import APP_ID, APP_NAME
from . import commands, config, tray
from .app import app_icon_path, listen, serve, socket_name, tell_running
from .devices import DEVICES, detect
from .gpu import configure_gpu_format, configure_quick_rhi
from .model import N_SLOTS
from .tray_icon import state_icon

QML_DIR = Path(__file__).parent / "qml"
MAIN_QML = QML_DIR / "Main.qml"
FONTS_DIR = Path(__file__).parent / "fonts"
FONT_FILES = ("Sora.ttf", "JetBrainsMono.ttf", "Michroma-Regular.ttf")

TRAY_RETRY_MS = 3000
TRAY_RETRIES = 40

_CINNAMON_INSETS_CACHE = {"ts": 0.0, "data": {}}


def _parse_cinnamon_panel_insets(enabled_out, height_out, screen_index=0):
    """Parse Cinnamon gsettings panels-enabled and panels-height into edge pixel insets."""
    insets = {"top": 0, "bottom": 0, "left": 0, "right": 0}
    try:
        enabled = ast.literal_eval(str(enabled_out).strip())
        heights = ast.literal_eval(str(height_out).strip())
    except (ValueError, SyntaxError):
        return insets
    if not isinstance(enabled, (list, tuple)) or not isinstance(heights, (list, tuple)):
        return insets
    height_map = {}
    for entry in heights:
        parts = str(entry).split(":")
        if len(parts) >= 2:
            try:
                height_map[parts[0]] = max(0, int(parts[1]))
            except ValueError:
                continue
    for entry in enabled:
        parts = str(entry).split(":")
        if len(parts) < 3:
            continue
        pid, mon_s, edge = parts[0], parts[1], parts[2].lower()
        try:
            mon_idx = int(mon_s)
        except ValueError:
            continue
        if mon_idx != int(screen_index) or edge not in insets:
            continue
        px = height_map.get(pid, 40)
        if px > insets[edge]:
            insets[edge] = px
    return insets


def _cinnamon_panel_insets(screen_index=0):
    """Query Cinnamon panel geometry so auto-hidden panels are excluded from popup placement."""
    desktop = (
        os.environ.get("XDG_CURRENT_DESKTOP", "")
        + " "
        + os.environ.get("DESKTOP_SESSION", "")
    ).lower()
    if "cinnamon" not in desktop:
        return {"top": 0, "bottom": 0, "left": 0, "right": 0}
    now = time.monotonic()
    idx = int(screen_index)
    if (now - _CINNAMON_INSETS_CACHE["ts"]) < 5.0 and idx in _CINNAMON_INSETS_CACHE["data"]:
        return dict(_CINNAMON_INSETS_CACHE["data"][idx])
    try:
        en = subprocess.run(
            ["gsettings", "get", "org.cinnamon", "panels-enabled"],
            capture_output=True, text=True, timeout=0.5, check=False,
        )
        ht = subprocess.run(
            ["gsettings", "get", "org.cinnamon", "panels-height"],
            capture_output=True, text=True, timeout=0.5, check=False,
        )
        if en.returncode == 0 and ht.returncode == 0:
            insets = _parse_cinnamon_panel_insets(en.stdout, ht.stdout, idx)
        else:
            insets = {"top": 0, "bottom": 0, "left": 0, "right": 0}
    except (OSError, subprocess.SubprocessError):
        insets = {"top": 0, "bottom": 0, "left": 0, "right": 0}
    if (now - _CINNAMON_INSETS_CACHE["ts"]) >= 5.0:
        _CINNAMON_INSETS_CACHE["data"] = {}
        _CINNAMON_INSETS_CACHE["ts"] = now
    _CINNAMON_INSETS_CACHE["data"][idx] = dict(insets)
    return insets


def is_running(dev, timeout_ms=300):
    """Return True if an instance is listening on dev's socket without sending show."""
    sock = QLocalSocket()
    sock.connectToServer(socket_name(dev))
    if not sock.waitForConnected(timeout_ms):
        return False
    sock.disconnectFromServer()
    return True


def register_bundled_fonts():
    """Register bundled Sora, JetBrains Mono, and Michroma font files."""
    loaded = []
    for filename in FONT_FILES:
        path = FONTS_DIR / filename
        if not path.is_file():
            continue
        font_id = QFontDatabase.addApplicationFont(str(path))
        if font_id >= 0:
            loaded.extend(QFontDatabase.applicationFontFamilies(font_id))
    return loaded


def _call_optional(obj, names, *args):
    """Invoke the first callable attribute found in names on obj."""
    if obj is None:
        return None
    for name in names:
        fn = getattr(obj, name, None)
        if callable(fn):
            return fn(*args)
    return None


def _get_optional(obj, names, default=None):
    """Return the first present attribute from names on obj."""
    if obj is None:
        return default
    for name in names:
        if hasattr(obj, name):
            val = getattr(obj, name)
            return val() if callable(val) else val
    return default


def _build_store(qml_store_mod, dev, stub_engine=False):
    """Construct MixerStore while accommodating optional stub_engine kwarg."""
    store_cls = qml_store_mod.MixerStore
    try:
        sig = inspect.signature(store_cls.__init__)
        params = sig.parameters
    except (TypeError, ValueError):
        params = {}
    kwargs = {}
    if "stub_engine" in params:
        kwargs["stub_engine"] = bool(stub_engine)
    elif "stub" in params:
        kwargs["stub"] = bool(stub_engine)
    return store_cls(dev, **kwargs)


def _wire_meter_bridge(qml_store_mod, qml_canvas_mod, store):
    """Register QML canvas types and bind the shared MeterBridge instance."""
    if hasattr(qml_canvas_mod, "register_gpu_types"):
        qml_canvas_mod.register_gpu_types()
    bridge = getattr(store, "meter_bridge", None)
    if bridge is None:
        bridge = getattr(store, "meterBridge", None)
    if bridge is None and hasattr(qml_store_mod, "MeterBridge"):
        try:
            bridge = qml_store_mod.MeterBridge(store)
        except TypeError:
            bridge = qml_store_mod.MeterBridge()
    if bridge is not None and hasattr(qml_canvas_mod, "bind_meter_bridge"):
        qml_canvas_mod.bind_meter_bridge(bridge)
    return bridge


class QmlTray(QObject):
    """System tray integration for the QML window using tray.py menu definitions."""

    def __init__(self, controller, parent=None):
        super().__init__(parent or controller)
        self.controller = controller
        self.icon = None
        self.menu = None
        self._shown = None
        self._icons = {}
        self._tries = 0
        self._retry = QTimer(self, interval=TRAY_RETRY_MS, timeout=self._look_again)
        self.apply()

    def visible(self):
        return self.icon is not None

    def apply(self):
        """Show or hide the tray icon according to ui.json and background mode."""
        self._tries = 0
        if not tray.wanted(config.load_ui().get("tray"), self.controller.background):
            self.remove()
        elif self.icon is None:
            self._retry.stop()
            self._look_again()
        self._sync_quit_on_close()

    def _look_again(self):
        if QSystemTrayIcon.isSystemTrayAvailable():
            self._retry.stop()
            self._create()
            self._sync_quit_on_close()
        elif self._tries < TRAY_RETRIES:
            self._tries += 1
            self._retry.start()
        else:
            self._retry.stop()

    def _sync_quit_on_close(self):
        QApplication.setQuitOnLastWindowClosed(not self.controller.hidesOnClose())

    def _create(self):
        self.menu = QMenu()
        self.menu.aboutToShow.connect(self.refresh)
        self.icon = QSystemTrayIcon(self)
        self.icon.setContextMenu(self.menu)
        self.icon.activated.connect(self._activated)
        self._shown = None
        self.refresh()
        self.icon.show()

    def remove(self):
        self._retry.stop()
        if self.icon is not None:
            self.icon.hide()
            self.icon.deleteLater()
            self.icon = None
        if self.menu is not None:
            self.menu.deleteLater()
            self.menu = None
        self._shown = None
        self._sync_quit_on_close()

    def _activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.controller.command("mini-mixer")
        elif reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.controller.command("show")

    def anchor_point(self):
        """Return global center of the tray icon, or cursor position when unavailable."""
        if self.icon is not None:
            geo = self.icon.geometry()
            if (geo is not None and not geo.isNull() and geo.isValid()
                    and geo.width() > 0 and geo.height() > 0):
                return geo.center()
        return QCursor.pos()

    def refresh_theme(self):
        """Rebuild cached icons when the active theme changes."""
        self._icons.clear()
        if self.icon is None:
            return
        self._shown = None
        self.refresh()

    def refresh(self):
        """Update tray menu, icon, and tooltip when store state changed."""
        if self.icon is None:
            return
        shown = self.controller.tray_view()
        if shown == self._shown:
            return
        items, state, tip = shown
        old = self._shown or (None, None, None)
        if items != old[0]:
            for sub in self.menu.findChildren(QMenu):
                sub.deleteLater()
            self.menu.clear()
            self._fill(self.menu, items)
        if state != old[1]:
            if state not in self._icons:
                self._icons[state] = state_icon(state)
            self.icon.setIcon(self._icons[state])
        if tip != old[2]:
            self.icon.setToolTip(tip)
        self._shown = shown

    def _fill(self, menu, items):
        group = None
        for item in items:
            if item.kind == "separator":
                menu.addSeparator()
            elif item.kind == "menu":
                sub = menu.addMenu(item.text)
                sub.setEnabled(item.enabled)
                self._fill(sub, item.children)
            else:
                action = menu.addAction(item.text)
                action.setEnabled(item.enabled)
                action.setCheckable(item.kind != "action")
                action.setChecked(item.checked)
                if item.kind == "radio":
                    group = group or QActionGroup(menu)
                    group.addAction(action)
                if item.command is not None:
                    action.triggered.connect(
                        lambda _on=False, cmd=item.command: self.controller.command(*cmd)
                    )


class _MiniDismissWatcher(QObject):
    """Reliable outside-click and focus-loss dismissal for the frameless QML Mini-Mixer.

    Combines WM/Qt events (WindowDeactivate, ApplicationState, other-window mouse press)
    with a lightweight X11 XQueryPointer button-edge poll active strictly while visible
    so clicking desktop wallpaper, non-focusing Cinnamon panels, or other apps always
    closes the popover without interfering with fader drags inside it.
    """

    _BTN_MASK = 0x0700  # X11 Button1Mask | Button2Mask | Button3Mask

    def __init__(self, app, parent=None):
        super().__init__(parent or app)
        self._app = app
        self._mini_win = None
        self._shown_at = 0.0
        self._ever_active = False
        self._prev_pressed = False
        self._dragging_inside = False
        self._app_filter_installed = False
        self._closed = False
        self._x11 = None
        self._x11_dpy = None
        self._x11_root = 0
        self._x11_attempted = False
        self._query_buttons_fn = None
        self._cursor_pos_fn = QCursor.pos

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(25)
        self._poll_timer.timeout.connect(self._poll_outside_click)

        if hasattr(self._app, "applicationStateChanged"):
            self._app.applicationStateChanged.connect(self._on_app_state_changed)

    def attach(self, mini_win):
        if self._mini_win is mini_win:
            return
        self._detach_window()
        self._mini_win = mini_win
        if mini_win is not None:
            try:
                mini_win.installEventFilter(self)
            except RuntimeError:
                self._mini_win = None
                return
            if not self._app_filter_installed:
                self._app.installEventFilter(self)
                self._app_filter_installed = True
            self.on_visibility_changed(bool(mini_win.isVisible()))

    def _detach_window(self):
        self._poll_timer.stop()
        if self._mini_win is not None:
            try:
                self._mini_win.removeEventFilter(self)
            except RuntimeError:
                pass
            self._mini_win = None

    def close(self):
        if self._closed:
            return
        self._closed = True
        self._detach_window()
        if self._app_filter_installed:
            try:
                self._app.removeEventFilter(self)
            except RuntimeError:
                pass
            self._app_filter_installed = False
        try:
            self._app.applicationStateChanged.disconnect(self._on_app_state_changed)
        except (TypeError, RuntimeError):
            pass
        if self._x11 is not None and self._x11_dpy:
            try:
                self._x11.XCloseDisplay(self._x11_dpy)
            except Exception:
                pass
        self._x11_dpy = None
        self._x11 = None

    def _ensure_x11(self):
        if self._x11_attempted:
            return self._x11_dpy is not None
        self._x11_attempted = True
        if QGuiApplication.platformName().lower() != "xcb":
            return False
        lib_name = ctypes.util.find_library("X11")
        if not lib_name:
            return False
        try:
            lib = ctypes.CDLL(lib_name)
            lib.XOpenDisplay.restype = ctypes.c_void_p
            lib.XOpenDisplay.argtypes = [ctypes.c_char_p]
            lib.XDefaultRootWindow.restype = ctypes.c_ulong
            lib.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
            lib.XQueryPointer.restype = ctypes.c_int
            lib.XQueryPointer.argtypes = [
                ctypes.c_void_p,
                ctypes.c_ulong,
                ctypes.POINTER(ctypes.c_ulong),
                ctypes.POINTER(ctypes.c_ulong),
                ctypes.POINTER(ctypes.c_int),
                ctypes.POINTER(ctypes.c_int),
                ctypes.POINTER(ctypes.c_int),
                ctypes.POINTER(ctypes.c_int),
                ctypes.POINTER(ctypes.c_uint),
            ]
            lib.XCloseDisplay.argtypes = [ctypes.c_void_p]
            dpy = lib.XOpenDisplay(None)
            if not dpy:
                return False
            self._x11 = lib
            self._x11_dpy = dpy
            self._x11_root = int(lib.XDefaultRootWindow(dpy))
            return True
        except OSError:
            return False

    def _query_buttons(self):
        if self._query_buttons_fn is not None:
            return bool(self._query_buttons_fn())
        if not self._ensure_x11():
            return None
        rw = ctypes.c_ulong()
        cw = ctypes.c_ulong()
        rx = ctypes.c_int()
        ry = ctypes.c_int()
        wx = ctypes.c_int()
        wy = ctypes.c_int()
        mask = ctypes.c_uint()
        ok = self._x11.XQueryPointer(
            self._x11_dpy,
            self._x11_root,
            ctypes.byref(rw),
            ctypes.byref(cw),
            ctypes.byref(rx),
            ctypes.byref(ry),
            ctypes.byref(wx),
            ctypes.byref(wy),
            ctypes.byref(mask),
        )
        if not ok:
            return None
        return bool(mask.value & self._BTN_MASK)

    def _is_mini_visible(self):
        if self._mini_win is None:
            return False
        try:
            return bool(self._mini_win.isVisible())
        except RuntimeError:
            self._mini_win = None
            return False

    def _dismiss(self):
        if self._mini_win is None:
            return
        self._poll_timer.stop()
        self._dragging_inside = False
        try:
            if self._mini_win.isVisible():
                self._mini_win.hide()
        except RuntimeError:
            self._mini_win = None

    def on_visibility_changed(self, visible):
        if visible:
            self._shown_at = time.monotonic()
            self._ever_active = False
            self._dragging_inside = False
            btn = self._query_buttons()
            self._prev_pressed = bool(btn) if btn is not None else False
            if self._query_buttons_fn is not None or self._ensure_x11():
                self._poll_timer.start()
        else:
            self._poll_timer.stop()
            self._dragging_inside = False
            self._prev_pressed = False

    def _poll_outside_click(self):
        if not self._is_mini_visible():
            self._poll_timer.stop()
            return
        pressed = self._query_buttons()
        if pressed is None:
            return
        if pressed and not self._prev_pressed:
            try:
                rect = self._mini_win.geometry()
            except RuntimeError:
                self._poll_timer.stop()
                return
            if rect.contains(self._cursor_pos_fn()):
                self._dragging_inside = True
            else:
                self._prev_pressed = True
                self._dismiss()
                return
        elif not pressed:
            self._dragging_inside = False
        self._prev_pressed = pressed

    def _on_app_state_changed(self, state):
        if state == Qt.ApplicationState.ApplicationActive:
            return
        if not self._is_mini_visible():
            return
        if self._ever_active or (time.monotonic() - self._shown_at) > 0.15:
            self._dismiss()

    def eventFilter(self, obj, event):
        if self._mini_win is None:
            return False
        etype = event.type()
        if obj is self._mini_win:
            if etype == QEvent.Type.WindowActivate:
                self._ever_active = True
            elif etype == QEvent.Type.WindowDeactivate:
                if self._is_mini_visible() and (
                    self._ever_active or (time.monotonic() - self._shown_at) > 0.15
                ):
                    self._dismiss()
        elif etype == QEvent.Type.MouseButtonPress and isinstance(obj, QWindow):
            if obj is not self._mini_win and self._is_mini_visible():
                self._dismiss()
        return False


class AppController(QObject):
    """Bridges Main.qml window lifecycle, shortcuts, single-instance commands, and tray."""

    showMainRequested = Signal()
    hideMainRequested = Signal()
    toggleSettingsRequested = Signal()
    toggleMiniMixerRequested = Signal(int, int)
    viewModeRequested = Signal(str)
    quitRequested = Signal()
    visibilityChanged = Signal(bool)

    def __init__(self, app, dev, store, meter_bridge=None, background=False, parent=None):
        super().__init__(parent or app)
        self.app = app
        self.dev = dev
        self.store = store
        self._meter_bridge = meter_bridge
        self._background = bool(background)
        self._quitting = False
        self._main_visible = False
        self._mini_visible = False
        self._mini_hidden_at = 0.0
        self._root_window = None
        self._mini_watcher = _MiniDismissWatcher(app, parent=self)
        self.tray = None
        self._connect_store_signals()
        self._sync_meter_activity()

    def attach_root_window(self, window):
        self._root_window = window
        self._main_visible = bool(window.isVisible()) if window is not None else False
        self._sync_meter_activity()

    def attach_tray(self, tray_obj):
        self.tray = tray_obj
        QApplication.setQuitOnLastWindowClosed(not self.hidesOnClose())

    def _connect_store_signals(self):
        for sig_name in (
            "dimOnChanged",
            "monoOnChanged",
            "speakerBOnChanged",
            "speakerBAvailableChanged",
            "mainMutedChanged",
            "mainPairChanged",
            "activeSlotChanged",
            "slotsListChanged",
            "engineRunningChanged",
            "hwStateChanged",
            "hwTextChanged",
            "sampleRateChanged",
            "dspLoadPctChanged",
            "dspVersionChanged",
        ):
            sig = getattr(self.store, sig_name, None)
            if sig is not None and hasattr(sig, "connect"):
                try:
                    sig.connect(self.refreshTray)
                except (TypeError, RuntimeError):
                    pass
        theme_sig = getattr(self.store, "themeKeyChanged", None)
        if theme_sig is not None and hasattr(theme_sig, "connect"):
            try:
                theme_sig.connect(self._on_theme_changed)
            except (TypeError, RuntimeError):
                pass
        tray_sig = getattr(self.store, "trayModeChanged", None)
        if tray_sig is not None and hasattr(tray_sig, "connect"):
            try:
                tray_sig.connect(self.applyTray)
            except (TypeError, RuntimeError):
                pass
        show_sig = getattr(self.store, "showMainRequested", None)
        if show_sig is not None and hasattr(show_sig, "connect"):
            try:
                show_sig.connect(self.showMain)
            except (TypeError, RuntimeError):
                pass

    def _on_theme_changed(self):
        if self.tray is not None:
            self.tray.refresh_theme()

    @Property(bool, constant=True)
    def background(self):
        return self._background

    @Property(bool, notify=visibilityChanged)
    def mainVisible(self):
        return self._main_visible

    def _sync_meter_activity(self):
        """Run MeterBridge strictly while either Main.qml or MiniMixer is visible."""
        active = bool(self._main_visible or self._mini_visible)
        bridge = self._meter_bridge
        if bridge is None:
            return
        if hasattr(bridge, "set_visibility"):
            bridge.set_visibility(main=self._main_visible, mini=self._mini_visible)
        elif hasattr(bridge, "set_active"):
            bridge.set_active(active)
        elif hasattr(bridge, "setActive"):
            bridge.setActive(active)
        elif hasattr(bridge, "start") and hasattr(bridge, "stop"):
            bridge.start() if active else bridge.stop()

    @Slot(result=bool)
    def hidesOnClose(self):
        tray_vis = self.tray is not None and self.tray.visible()
        return self._background or tray_vis

    @Slot(bool)
    def setWindowVisible(self, visible):
        visible = bool(visible)
        if self._main_visible != visible:
            self._main_visible = visible
            self.visibilityChanged.emit(visible)
        self._sync_meter_activity()
        self.refreshTray()

    @Slot(QObject)
    def registerMiniWindow(self, win):
        """Attach outside-click and focus-loss dismissal to MiniMixer.qml."""
        if win is not None:
            try:
                if hasattr(win, "setTransientParent"):
                    win.setTransientParent(None)
            except RuntimeError:
                pass
        self._mini_watcher.attach(win)

    @Slot(bool)
    def setMiniVisible(self, visible):
        new_vis = bool(visible)
        if self._mini_visible and not new_vis:
            self._mini_hidden_at = time.monotonic()
        self._mini_visible = new_vis
        self._mini_watcher.on_visibility_changed(new_vis)
        self._sync_meter_activity()

    @Slot(int, int, result="QVariantMap")
    def miniWorkArea(self, gx, gy):
        """Return usable workarea excluding OS and auto-hidden Cinnamon panels."""
        pt = QPoint(int(gx), int(gy))
        screens = QGuiApplication.screens()
        screen = QGuiApplication.screenAt(pt) if gx >= 0 and gy >= 0 else None
        if screen is None:
            screen = QGuiApplication.primaryScreen() or (screens[0] if screens else None)
        if screen is None:
            return {"x": 0, "y": 0, "width": 1920, "height": 1040}
        mon_idx = screens.index(screen) if screen in screens else 0
        geo = screen.geometry()
        avail = screen.availableGeometry()
        left = avail.left()
        top = avail.top()
        right = avail.left() + avail.width()
        bottom = avail.top() + avail.height()

        geo_left = geo.left()
        geo_top = geo.top()
        geo_right = geo.left() + geo.width()
        geo_bottom = geo.top() + geo.height()

        insets = _cinnamon_panel_insets(mon_idx)
        if insets["bottom"] > 0:
            bottom = min(bottom, geo_bottom - insets["bottom"])
        if insets["top"] > 0:
            top = max(top, geo_top + insets["top"])
        if insets["left"] > 0:
            left = max(left, geo_left + insets["left"])
        if insets["right"] > 0:
            right = min(right, geo_right - insets["right"])

        # Universal fallback for non-Cinnamon auto-hide docks when cursor is on the edge.
        if gx >= 0 and gy >= 0:
            if gy >= geo_bottom - 72 and bottom == geo_bottom:
                reserve = max(48, 2 * max(0, geo_bottom - gy))
                bottom = min(bottom, geo_bottom - reserve)
            elif gy <= geo_top + 72 and top == geo_top:
                reserve = max(48, 2 * max(0, gy - geo_top))
                top = max(top, geo_top + reserve)

        # Exclude tray icon geometry when reported by the desktop environment.
        if self.tray is not None and getattr(self.tray, "icon", None) is not None:
            try:
                tgeo = self.tray.icon.geometry()
                if tgeo is not None and tgeo.isValid() and tgeo.height() > 0:
                    if tgeo.center().y() >= geo_top + geo.height() * 0.5:
                        bottom = min(bottom, tgeo.top())
                    else:
                        top = max(top, tgeo.bottom() + 1)
            except RuntimeError:
                pass

        return {
            "x": int(left),
            "y": int(top),
            "width": int(max(1, right - left)),
            "height": int(max(1, bottom - top)),
        }

    @Slot("QVariant")
    def handleWindowClose(self, close):
        """Intercept ApplicationWindow.onClosing so closing hides to tray when active."""
        if self.hidesOnClose() and not self._quitting:
            _call_optional(self.store, ("save_now", "save", "flushSave"))
            if close is not None:
                try:
                    close.setProperty("accepted", False)
                except (AttributeError, TypeError):
                    pass
                try:
                    close.accepted = False
                except (AttributeError, TypeError):
                    pass
            if self._root_window is not None:
                self._root_window.hide()
            self.setWindowVisible(False)
            return
        self._prepare_shutdown()

    def _prepare_shutdown(self):
        self._mini_watcher.close()
        _call_optional(self.store, ("save_now", "save", "flushSave"))
        _call_optional(self.store, ("shutdown", "close", "stop"))
        if self._meter_bridge is not None:
            _call_optional(self._meter_bridge, ("set_active", "setActive"), False)
            _call_optional(self._meter_bridge, ("stop",))
        if self.tray is not None:
            self.tray.remove()

    @Slot()
    def showMain(self):
        self.showMainRequested.emit()
        self.refreshTray()

    @Slot()
    def hideMain(self):
        self.hideMainRequested.emit()

    @Slot()
    def toggleSettings(self):
        self.toggleSettingsRequested.emit()

    @Slot()
    def toggleMiniMixer(self):
        if not self._mini_visible and (time.monotonic() - self._mini_hidden_at) < 0.30:
            return
        anchor = self.tray.anchor_point() if self.tray is not None else QCursor.pos()
        self.toggleMiniMixerRequested.emit(int(anchor.x()), int(anchor.y()))

    @Slot()
    def refreshTray(self):
        if self.tray is not None:
            self.tray.refresh()

    @Slot()
    def applyTray(self):
        if self.tray is not None:
            self.tray.apply()
        QApplication.setQuitOnLastWindowClosed(not self.hidesOnClose())

    @Slot()
    def quitApp(self):
        if self._quitting:
            return
        self._quitting = True
        self._prepare_shutdown()
        self.quitRequested.emit()
        QApplication.quit()

    @Slot(str)
    @Slot(str, "QVariant")
    def command(self, name, slot=None):
        """Handle single-instance socket and tray menu commands."""
        if name == "show":
            self.showMain()
        elif name == "hide":
            self.hideMain()
        elif name == "mini-mixer":
            self.toggleMiniMixer()
        elif name == "quit":
            self.quitApp()
        elif name == "dim":
            _call_optional(self.store, ("toggleDim", "toggle_dim"))
        elif name == "mono":
            _call_optional(self.store, ("toggleMono", "toggle_mono"))
        elif name == "speaker-b":
            _call_optional(self.store, ("toggleSpeakerB", "toggle_speaker_b"))
        elif name == "mute-main":
            _call_optional(self.store, ("toggleMainMute", "toggleMuteMain", "toggle_mute_main"))
        elif name == "recall-main":
            _call_optional(self.store, ("recallMain", "recall_main"))
        elif name == "recall" and slot is not None:
            _call_optional(self.store, ("recallSlot", "recall_slot"), int(slot))
        self.refreshTray()

    def tray_view(self):
        """Return (menu_items, icon_state, tooltip) derived from store and tray.py."""
        main_available = bool(_get_optional(self.store, ("mainAvailable", "main_available"), True))
        spk_b_available = bool(
            _get_optional(self.store, ("speakerBAvailable", "speaker_b_available"), False)
        )
        dim = bool(_get_optional(self.store, ("dimOn", "dim", "mainDim"), False))
        mono = bool(_get_optional(self.store, ("monoOn", "mono", "mainMono"), False))
        spk_b = bool(_get_optional(self.store, ("speakerBOn", "speakerB", "speaker_b"), False))
        muted = bool(_get_optional(self.store, ("mainMuted", "main_muted"), False))
        active_slot = _get_optional(self.store, ("activeSlot", "active_slot"), None)
        if active_slot == -1:
            active_slot = None

        raw_names = _get_optional(self.store, ("slotNames", "slot_names"), None)
        if raw_names is None:
            slots_list = _get_optional(self.store, ("slotsList", "slots_list"), None)
            if isinstance(slots_list, (list, tuple)):
                raw_names = [
                    (s.get("name") if isinstance(s, dict) and s.get("filled") else None)
                    for s in slots_list
                ]
        if isinstance(raw_names, (list, tuple)):
            slot_names = [
                (str(n) if n not in (None, "") else None)
                for n in list(raw_names)[:N_SLOTS]
            ]
            while len(slot_names) < N_SLOTS:
                slot_names.append(None)
        else:
            slot_names = [None] * N_SLOTS

        status = _get_optional(self.store, ("engineStatus", "engine_status"), None)
        if not isinstance(status, dict):
            eng_up = bool(_get_optional(self.store, ("engineRunning",), False))
            if eng_up:
                status = {
                    "hw": str(_get_optional(self.store, ("hwState",), "active")),
                    "processing": True,
                    "rate": int(_get_optional(self.store, ("sampleRate",), 0) or 0),
                }
            else:
                status = None
        hw_text = str(_get_optional(self.store, ("hwText", "hw_text"), "") or "")
        from .model import decode_dsp_load
        # store.dspLoadPct is already normalized to 0..100 percent; never decode it twice.
        dsp_pct_prop = _get_optional(self.store, ("dspLoadPct",), None)
        if dsp_pct_prop is not None:
            try:
                dsp_pct = max(0.0, min(100.0, float(dsp_pct_prop)))
            except (TypeError, ValueError):
                dsp_pct = None
        else:
            raw_dsp = status.get("dsp_load") if isinstance(status, dict) else None
            if raw_dsp is None:
                raw_dsp = _get_optional(self.store, ("dspLoad", "dsp_load"), None)
            dsp_pct, dsp_vers = decode_dsp_load(raw_dsp)
            if dsp_pct == 0.0 and not bool(dsp_vers):
                dsp_pct = None
        if dsp_pct == 0.0 and not (
            (status is not None and status.get("hw") == "active")
            or bool(_get_optional(self.store, ("dspVersion",), 0))
        ):
            dsp_pct = None

        status_text = None
        if status is not None and status.get("processing") and status.get("hw") == "active":
            rate = status.get("rate")
            rate_s = f"{rate / 1000:g} kHz" if rate else "-"
            status_text = f"{rate_s} · {hw_text or 'Active'}"
            if dsp_pct is not None:
                status_text += f" · DSP {dsp_pct:.0f}%"
        elif status is None:
            status_text = "Engine stopped"

        items = tray.menu(
            self._main_visible,
            dim,
            muted,
            slot_names,
            active_slot,
            main_available,
            mono=mono,
            speaker_b=spk_b,
            speaker_b_available=spk_b_available,
            status_text=status_text,
        )
        icon_st = tray.icon_state(status, dim, muted)
        # tray.tooltip() invokes decode_dsp_load(), which treats floats in [0, 1] as 0..1
        # normalized fractions instead of percentages; pass integer percent 0..100.
        tip_dsp = int(round(dsp_pct)) if dsp_pct is not None else None
        tip = tray.tooltip(
            self.dev.name,
            status,
            hw_text or "Connecting...",
            dim,
            muted,
            dsp_load=tip_dsp,
        )
        return items, icon_st, tip


@dataclass
class QmlAppHandle:
    """Handle returned by create_qml_app() for tests and visual QA tooling."""

    app: QApplication
    engine: QQmlApplicationEngine
    store: object
    controller: AppController
    root_window: object
    meter_bridge: object
    tray: object
    dev: object
    errors: list = field(default_factory=list)

    def close(self):
        self.controller._quitting = True
        self.controller._prepare_shutdown()
        if self.root_window is not None:
            try:
                self.root_window.close()
            except RuntimeError:
                pass
        try:
            from . import qml_canvas
            if hasattr(qml_canvas, "clear_live_items"):
                qml_canvas.clear_live_items()
            elif hasattr(qml_canvas, "_LIVE_ITEMS"):
                qml_canvas._LIVE_ITEMS.clear()
        except Exception:
            pass
        for obj in (self.engine, self.tray, self.controller, self.store):
            if obj is not None and hasattr(obj, "deleteLater"):
                try:
                    obj.deleteLater()
                except RuntimeError:
                    pass


def _ensure_application(argv=None):
    """Create and configure QApplication once with GPU/RHI initialized beforehand."""
    existing = QApplication.instance()
    if existing is not None:
        return existing
    QQuickStyle.setStyle("Basic")
    gpu_enabled = config.load_gpu_accel()
    configure_gpu_format(gpu_enabled)
    configure_quick_rhi(gpu_enabled)
    if hasattr(QApplication, "setHighDpiScaleFactorRoundingPolicy"):
        QApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )
    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName(APP_NAME)
    app.setDesktopFileName(APP_ID)
    app.setWindowIcon(QIcon(str(app_icon_path())))
    return app


def create_qml_app(
    dev=None,
    *,
    background=False,
    show=True,
    stub_engine=False,
    app=None,
    use_tray=None,
    qml_path=None,
    argv=None,
):
    """Instantiate the full LinuxFace Mixer QML runtime for production, tests, or visual QA."""
    from . import qml_canvas, qml_store

    if app is None:
        app = _ensure_application(argv)
    if dev is None:
        dev = detect(config.load_device_choice())

    register_bundled_fonts()
    store = _build_store(qml_store, dev, stub_engine=stub_engine)
    meter_bridge = _wire_meter_bridge(qml_store, qml_canvas, store)
    controller = AppController(app, dev, store, meter_bridge=meter_bridge, background=background)

    engine = QQmlApplicationEngine()
    engine.addImportPath(str(QML_DIR))
    ctx = engine.rootContext()
    ctx.setContextProperty("store", store)
    ctx.setContextProperty("appController", controller)

    errors = []
    engine.warnings.connect(lambda warns: errors.extend(w.toString() for w in warns))

    target = Path(qml_path) if qml_path is not None else MAIN_QML
    engine.load(QUrl.fromLocalFile(str(target)))

    roots = engine.rootObjects()
    root_window = roots[0] if roots else None
    controller.attach_root_window(root_window)

    enable_tray = (not stub_engine) if use_tray is None else bool(use_tray)
    tray_obj = None
    if enable_tray:
        tray_obj = QmlTray(controller)
        controller.attach_tray(tray_obj)

    if root_window is not None:
        if show:
            root_window.show()
            root_window.raise_()
            root_window.requestActivate()
            controller.setWindowVisible(True)
        else:
            root_window.hide()
            controller.setWindowVisible(False)

    return QmlAppHandle(
        app=app,
        engine=engine,
        store=store,
        controller=controller,
        root_window=root_window,
        meter_bridge=meter_bridge,
        tray=tray_obj,
        dev=dev,
        errors=errors,
    )


def _parse_device(args):
    if "--device" in args:
        idx = args.index("--device")
        if idx + 1 >= len(args) or args[idx + 1] not in DEVICES:
            sys.exit(f"--device: one of {', '.join(DEVICES)}")
        return DEVICES[args[idx + 1]]
    return detect(config.load_device_choice())


def main(argv=None):
    """CLI entry point for LinuxFace Mixer QML."""
    raw_argv = list(sys.argv if argv is None else argv)
    args = raw_argv[1:]

    if "--legacy-widgets" in args:
        filtered = [raw_argv[0], *[a for a in args if a != "--legacy-widgets"]]
        sys.argv = filtered
        from . import app as legacy_app
        legacy_app.main()
        return

    app = _ensure_application(raw_argv)
    dev = _parse_device(args)

    if "--offscreen-test" in args:
        handle = create_qml_app(
            dev,
            background=False,
            show=True,
            stub_engine=True,
            app=app,
            use_tray=False,
        )
        app.processEvents()
        failed = handle.root_window is None or bool(handle.errors)
        for err in handle.errors:
            print(f"{APP_ID}: QML: {err}", file=sys.stderr)
        handle.close()
        sys.exit(1 if failed else 0)

    try:
        lines = commands.from_args(args)
    except ValueError as exc:
        sys.exit(f"{APP_ID}: {exc}")

    background_flag = "--background" in args
    show_flag = "--show" in args
    action_lines = [line for line in lines if line != "show"]

    if action_lines:
        if tell_running(dev, lines):
            sys.exit(0)
        sys.exit(f"{APP_ID}: the {dev.name} mixer is not running")

    if background_flag:
        if is_running(dev):
            sys.exit(0)
        background = True
        show = show_flag
    elif show_flag:
        if tell_running(dev, ["show"]):
            sys.exit(0)
        background = config.load_start_in_tray()
        show = True
    else:
        if is_running(dev):
            tell_running(dev, ["show"])
            sys.exit(0)
        start_in_tray = config.load_start_in_tray()
        background = start_in_tray
        show = not start_in_tray

    while True:
        server = listen(app, dev)
        if server is None:
            if not (background and not show):
                tell_running(dev, ["show"])
            sys.exit(0)

        config.save_device_choice(dev)
        handle = create_qml_app(
            dev,
            background=background,
            show=show,
            stub_engine=False,
            app=app,
            use_tray=True,
        )
        if handle.root_window is None:
            server.close()
            for err in handle.errors:
                print(f"{APP_ID}: QML: {err}", file=sys.stderr)
            sys.exit(1)

        switch_target = {"key": None}

        def _on_device_switch(new_key):
            if new_key in DEVICES and new_key != dev.key:
                switch_target["key"] = new_key
                handle.controller._quitting = True
                app.exit(0)

        handle.store.deviceSwitchRequested.connect(_on_device_switch)
        serve(server, lambda cmd, slot: handle.controller.command(cmd, slot))
        code = app.exec()
        server.close()
        server.deleteLater()
        handle.close()
        if switch_target["key"]:
            dev = DEVICES[switch_target["key"]]
            background = False
            show = True
            continue
        sys.exit(code)


if __name__ == "__main__":
    main()
