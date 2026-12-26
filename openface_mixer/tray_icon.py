"""The system tray icon (tray.py says what it shows): a sign that a mixer started without a
window is running, the way back to its window, and Dim, the main out mute, the presets and Quit.

QSystemTrayIcon is a StatusNotifierItem on KDE Plasma and most other desktops, which draw the
icon, the tooltip and the menu. Where there is no tray (GNOME without an extension) no icon is
made and the app behaves as it does without one.
"""
from pathlib import Path

from PySide6.QtCore import QObject, QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QActionGroup, QColor, QCursor, QIcon, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import theme, tray
from .config import load_ui

_ICON_DIR = Path(__file__).parent
APP_ICON = _ICON_DIR / "linuxface-mixer.svg"
FALLBACK_ICON = _ICON_DIR / "openface-mixer.svg"
SIZES = (16, 22, 24, 32, 48, 64)          # panel icon sizes at 1x and 2x
RETRY_MS, RETRIES = 3000, 40              # the tray may come up after the app: look again for
                                          # two minutes, then run without an icon


def app_icon_path():
    """Return linuxface-mixer.svg when present, falling back to openface-mixer.svg."""
    return APP_ICON if APP_ICON.is_file() else FALLBACK_ICON


def _badge_color(state):
    """Resolve dot badge color dynamically from the active theme for ON state."""
    if state == tray.ON:
        return theme.CYAN
    return None


def _draw_warning_triangle(p, size):
    """Draw a crisp amber/yellow warning triangle badge with dark exclamation mark."""
    d = max(10.0, round(size * 0.48))
    pad = max(0.5, size * 0.02)
    x0 = size - d - pad
    y0 = size - d - pad
    cx = x0 + d * 0.5
    top = QPointF(cx, y0 + d * 0.04)
    br = QPointF(x0 + d - d * 0.04, y0 + d - d * 0.06)
    bl = QPointF(x0 + d * 0.04, y0 + d - d * 0.06)
    tri = QPolygonF([top, br, bl])

    # Dark rounded outer stroke creates clean separation from the base icon at any panel size.
    outline_w = max(2.2, d * 0.22)
    p.setPen(QPen(QColor("#14120e"), outline_w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(QColor("#f0b849"))
    p.drawPolygon(tri)

    # Inner crisp amber fill.
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#f5c451"))
    p.drawPolygon(tri)

    # Crisp dark exclamation mark ('!').
    ink = QColor("#14120e")
    stem_w = max(1.3, d * 0.145)
    p.setPen(QPen(ink, stem_w, Qt.SolidLine, Qt.RoundCap))
    p.drawLine(QPointF(cx, y0 + d * 0.34), QPointF(cx, y0 + d * 0.63))
    dot_r = max(0.75, d * 0.085)
    p.setPen(Qt.NoPen)
    p.setBrush(ink)
    p.drawEllipse(QPointF(cx, y0 + d * 0.79), dot_r, dot_r)


def state_icon(state):
    """Return one consistent app icon for every state, adding a yellow warning triangle when
    the engine is off/faulted and a small cyan dot when Dim or Main Mute is active."""
    app_icon = QIcon(str(app_icon_path()))
    badge = _badge_color(state)
    is_warn = state in (tray.OFF, tray.FAULT)
    icon = QIcon()
    for size in SIZES:
        pm = app_icon.pixmap(QSize(size, size), QIcon.Normal)
        if is_warn or badge is not None:
            p = QPainter(pm)
            p.setRenderHint(QPainter.Antialiasing)
            if is_warn:
                _draw_warning_triangle(p, float(size))
            else:
                d = max(5.0, round(size * 0.28))
                pad = max(0.5, size * 0.03)
                box = QRectF(size - d - pad, size - d - pad, d, d)
                outline_w = max(1.6, d * 0.28)
                p.setPen(QPen(QColor("#14120e"), outline_w))
                p.setBrush(badge)
                p.drawEllipse(box)
            p.end()
        icon.addPixmap(pm)
    return icon


class Tray(QObject):
    """The window's tray icon, there or not as the Tray icon setting says. The window calls
    apply() when the setting changes and refresh() when anything the icon shows may have."""

    def __init__(self, window):
        super().__init__(window)
        self.w = window
        self.icon = self.menu = None
        self._shown = None                  # (menu, state, tooltip) on the icon now
        self._icons = {}
        self._tries = 0
        self._retry = QTimer(self, interval=RETRY_MS, timeout=self._look_again)
        self.apply()

    def visible(self):
        return self.icon is not None

    def apply(self):
        """Show or remove the icon as the setting says."""
        self._tries = 0
        if not tray.wanted(load_ui().get("tray"), self.w.background):
            self.remove()
        elif self.icon is None:
            self._retry.stop()
            self._look_again()
        self._quit_on_close()

    def _look_again(self):
        if QSystemTrayIcon.isSystemTrayAvailable():
            self._retry.stop()
            self._create()
            self._quit_on_close()
        elif self._tries < RETRIES:
            self._tries += 1
            self._retry.start()
        else:
            self._retry.stop()

    def _quit_on_close(self):
        # with the icon there, hiding the window (or closing the tray menu) must not end the app
        QApplication.setQuitOnLastWindowClosed(not self.w.hides_on_close())

    def _create(self):
        self.menu = QMenu(self.w)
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
            self.menu.deleteLater()
            self.icon = self.menu = None
            self._shown = None
        self._quit_on_close()

    def _activated(self, reason):
        if reason == QSystemTrayIcon.Trigger:       # left click
            self.w.command("mini-mixer")
        elif reason == QSystemTrayIcon.DoubleClick:
            self.w.command("show")

    def anchor_point(self):
        """Global center of the tray icon, or cursor position if geometry is empty (Linux/SNI)."""
        if self.icon is not None:
            geo = self.icon.geometry()
            if (geo is not None and not geo.isNull() and geo.isValid()
                    and geo.width() > 0 and geo.height() > 0):
                return geo.center()
        return QCursor.pos()

    def refresh_theme(self):
        """Drop cached state icons and rebuild immediately for the active theme."""
        self._icons.clear()
        if self.icon is None:
            return
        self._shown = None
        self.refresh()

    def refresh(self):
        """Bring the menu, the icon and the tooltip up to date; cheap when nothing changed."""
        if self.icon is None:
            return
        shown = self.w.tray_view()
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
        for it in items:
            if it.kind == "separator":
                menu.addSeparator()
            elif it.kind == "menu":
                sub = menu.addMenu(it.text)
                sub.setEnabled(it.enabled)
                self._fill(sub, it.children)
            else:
                a = menu.addAction(it.text)
                a.setEnabled(it.enabled)
                a.setCheckable(it.kind != "action")
                a.setChecked(it.checked)
                if it.kind == "radio":
                    group = group or QActionGroup(menu)
                    group.addAction(a)
                if it.command is not None:
                    a.triggered.connect(lambda _on=False, cmd=it.command: self.w.command(*cmd))
