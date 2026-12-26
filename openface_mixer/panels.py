"""Unified, theme-aware, toggleable workspace panels for LinuxFace Mixer.

Provides four composable panels that work identically across all 7 themes in theme.py
and gracefully adapt to every supported RME device (UCX II, Digiface USB, Fireface
400/800/802/UFX family, HDSPe PCIe):

- LeftNavRail: Switchpoint-inspired left navigation rail with workspace views,
  unified panel toggles, submix quick-select, and live telemetry dock.
- HardwareFaceplateDeck: RME Fireface UCX II Half-Rack anodized faceplate deck with
  interactive combo/TRS jacks, 30 fps signal halo rings, hardware LED pills, recessed
  OLED display, and backlit quick keys.
- ChannelInspectorDock: Deep right-docked inspector with Channel, EQ, Dynamics, and
  Room EQ tabs wired directly to the live mixer state and DSP FX panels.
- MonitorDockBar: Floating bottom monitor console bar with Main Out meter/fader/mute,
  Control Room keys, Phones quick level, active preset pill, and quick shortcuts.
"""
import time
from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor, QFont, QLinearGradient, QPainter, QPen, QPixmap, QRadialGradient,
)
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QPushButton, QScrollArea, QSizePolicy, QSlider, QSpinBox, QStackedWidget,
    QToolButton, QVBoxLayout, QWidget,
)

from . import control_room, fx
from . import fireface400 as ff400
from . import fireface800 as ff800
from . import fireface802 as ff802
from . import theme, ucx2, ufx, ufx2, ufx3, ufxplus
from .channel_settings import supports_width
from .devices import UFX_INPUT_DEVICES
from .fx_panels import DynamicsPanel, EqPanel, LevelKnob, RoomEqPanel
from .model import (
    FADER_MAX_DB, FADER_MIN_DB, NEG_INF, db2pos, fmt_db, get_strip_db, lin2db,
    parse_key, pos2db, set_strip_db, strip_channels, strip_color, strip_key,
    strip_submix,
)
from .theme import (
    DISPLAY, KIND_COLOR, MONO, SANS, accent_rgba, app_dpr, font,
    hex_rgba, icon_pixmap, key_label, px,
)
from .wheel import Wheel
from .widgets import Meter


# ================================================================== shared helpers

def _short_device_name(dev):
    if dev is None:
        return "No Device"
    return getattr(dev, "name", "Device").replace("RME ", "")


def _format_rate(rate):
    if not rate:
        return "- kHz"
    return f"{rate / 1000:g} kHz"


def _parse_dsp_load(status, tel=None):
    """Extract (dsp_pct_or_None, sync_status_or_None) from telemetry or engine status."""
    load = sync_status = None
    if isinstance(tel, (tuple, list)):
        if len(tel) >= 1:
            load = tel[0]
        if len(tel) >= 2:
            sync_status = tel[1]
    elif isinstance(tel, dict):
        load = tel.get("dsp_load", tel.get("load"))
        sync_status = tel.get("sync_status")
    if load is None and isinstance(status, dict):
        raw = status.get("dsp_load")
        if raw:
            load = raw
        if sync_status is None:
            sync_status = status.get("sync_status")
    if load is None:
        return None, sync_status
    try:
        val = float(load)
    except (TypeError, ValueError):
        return None, sync_status
    pct = val * 100.0 if isinstance(load, float) and 0.0 <= val <= 1.0 else val
    pct = max(0.0, min(100.0, pct))
    return pct, sync_status


def _clock_label(dev, st, status=None):
    """Return a concise clock source label for the active device."""
    hw = st.get("hw") if isinstance(st, dict) else None
    proto = getattr(dev, "proto", None) if dev is not None else None
    if isinstance(hw, dict) and "clock" in hw:
        key = hw.get("clock")
        sources = getattr(proto, "CLOCK_SOURCES", ()) if proto is not None else ()
        for entry in sources:
            if len(entry) >= 2 and entry[0] == key:
                return entry[1]
        if isinstance(key, str) and key:
            return key.replace("_", " ").title()
    if isinstance(status, dict) and status.get("hw") == "active":
        return "Internal"
    return "-"


def _hw_state_info(status):
    """Return (label, tone_key) where tone_key is 'ok', 'warn', 'danger', or 'muted'."""
    if not isinstance(status, dict):
        return "Engine stopped", "danger"
    hw = status.get("hw")
    mapping = {
        "active": ("HW Active", "ok"),
        "starting": ("Connecting...", "warn"),
        "no-device": ("No device", "danger"),
        "no-access": ("No access", "danger"),
        "busy": ("Device busy", "warn"),
        "no-nodes": ("Routes full", "warn"),
        "no-reply": ("No reply", "warn"),
        "wrong-driver": ("Wrong driver", "danger"),
        "error": ("HW error", "danger"),
    }
    return mapping.get(hw, ("Offline", "muted"))


def _brand_pixmap(size, dpr=None):
    """Load the LinuxFace Mixer SVG mark at crisp HiDPI resolution, falling back gracefully."""
    ratio = round(app_dpr(dpr), 2)
    here = Path(__file__).parent
    try:
        from PySide6.QtSvg import QSvgRenderer
        for fname in ("linuxface-mixer.svg", "openface-mixer.svg"):
            svg_path = here / fname
            if svg_path.is_file():
                phys = max(1, int(round(size * ratio)))
                pm = QPixmap(phys, phys)
                pm.setDevicePixelRatio(ratio)
                pm.fill(Qt.transparent)
                p = QPainter(pm)
                p.setRenderHint(QPainter.Antialiasing)
                QSvgRenderer(str(svg_path)).render(p, QRectF(0, 0, size, size))
                p.end()
                return pm
    except Exception:
        pass
    spec = theme.current()
    return icon_pixmap("audio-waveform", spec.accent, size, dpr=ratio)


def _embedded_fx_style():
    """Theme-aware QSS for EqPanel / DynamicsPanel / RoomEqPanel embedded inside the dock."""
    spec = theme.current()
    return (
        f"QWidget#fxpanel{{background:transparent;border:none}}"
        f"QFrame#fxbox{{background:{spec.card};border:1px solid {spec.hair};"
        f"border-radius:{px(spec.radius_md)}px}}"
        f"QFrame#fxbox QPushButton{{background:{spec.well};color:{spec.soft};"
        f"border:1px solid {spec.hair_strong};border-radius:{px(spec.radius_sm)}px;"
        f"padding:{px(2)}px {px(8)}px;font-size:{px(10)}px;font-weight:600}}"
        f"QFrame#fxbox QPushButton:hover{{border-color:{accent_rgba(0.5)};color:{spec.text}}}"
        f"QFrame#fxbox QPushButton:checked{{background:{spec.accent};color:{spec.accent_ink};"
        f"border-color:{spec.accent}}}"
        f"QFrame#fxbox QComboBox{{font-size:{px(10)}px;padding:{px(2)}px {px(5)}px}}"
    )


def _peak_color(db, spec):
    if db >= -0.5:
        return QColor(spec.meter_clip)
    if db >= -6.0:
        return QColor(spec.meter_high)
    if db >= -18.0:
        return QColor(spec.meter_mid)
    return QColor(spec.meter_low)


def _meter_frac(lin, floor_db=-72.0):
    db = lin2db(lin)
    if db == NEG_INF or db < floor_db:
        return 0.0
    return db2pos(min(0.0, db)) / db2pos(0.0)


def _set_checked_quiet(btn, checked):
    if btn.isChecked() == bool(checked):
        return
    btn.blockSignals(True)
    btn.setChecked(bool(checked))
    btn.blockSignals(False)


class _NoWheelDoubleSpinBox(QDoubleSpinBox):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setKeyboardTracking(False)

    def wheelEvent(self, e):
        e.ignore()


class _NoWheelSpinBox(QSpinBox):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setKeyboardTracking(False)

    def wheelEvent(self, e):
        e.ignore()


class _EmbeddedCloseFilter(QWidget):
    """Prevents Esc/Ctrl+W close events from hiding embedded FX panels inside the dock."""

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Close:
            event.ignore()
            return True
        return False


# ================================================================== custom sub-widgets

class _StatusDot(QWidget):
    """Crisp circular LED indicator rendered with the active theme's status palette."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._tone = "muted"
        self.setFixedSize(px(10), px(10))

    def set_tone(self, tone):
        if tone != self._tone:
            self._tone = tone
            self.update()

    def paintEvent(self, e):
        spec = theme.current()
        col = QColor({
            "ok": spec.ok,
            "warn": spec.warn,
            "danger": spec.danger,
            "accent": spec.accent,
        }.get(self._tone, spec.muted))
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        cx, cy = self.width() / 2.0, self.height() / 2.0
        r = min(self.width(), self.height()) * 0.34
        glow = QRadialGradient(cx, cy, r * 1.9)
        c_glow = QColor(col)
        c_glow.setAlpha(110)
        glow.setColorAt(0.0, c_glow)
        c_end = QColor(col)
        c_end.setAlpha(0)
        glow.setColorAt(1.0, c_end)
        p.setPen(Qt.NoPen)
        p.setBrush(glow)
        p.drawEllipse(QPointF(cx, cy), r * 1.9, r * 1.9)
        p.setBrush(col)
        p.drawEllipse(QPointF(cx, cy), r, r)


class _DockFader(QWidget):
    """Compact horizontal audio-taper fader styled dynamically from theme.current()."""
    changed = Signal(float)

    def __init__(self, parent=None, min_db=FADER_MIN_DB, max_db=FADER_MAX_DB):
        super().__init__(parent)
        self.min_db = float(min_db)
        self.max_db = float(max_db)
        self._pos = db2pos(0.0)
        self._drag = None
        self._wheel = Wheel()
        self.setFixedHeight(px(22))
        self.setMinimumWidth(px(88))
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setToolTip("Drag or scroll to adjust level (Shift/Ctrl: fine, double-click: 0 dB)")

    def db(self):
        if self._pos < 0.001:
            return NEG_INF
        v = pos2db(self._pos)
        return NEG_INF if v == NEG_INF or v < self.min_db - 1e-6 else min(self.max_db, v)

    def set_db(self, db):
        p = 0.0 if db is None or db == NEG_INF else max(0.0, min(1.0, db2pos(db)))
        if abs(p - self._pos) > 1e-5:
            self._pos = p
            self.update()

    def _set_pos(self, p):
        p = max(0.0, min(1.0, p))
        if p < 0.001:
            p = 0.0
        if abs(p - self._pos) > 1e-5:
            self._pos = p
            self.update()
            self.changed.emit(self.db())

    def _track_x(self):
        pad = float(px(8))
        return pad, max(pad + 1.0, float(self.width()) - pad)

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            super().mousePressEvent(e)
            return
        if e.modifiers() & Qt.AltModifier:
            self._set_pos(db2pos(0.0))
            return
        x0, x1 = self._track_x()
        frac = max(0.0, min(1.0, (e.position().x() - x0) / max(1.0, x1 - x0)))
        self._set_pos(frac)
        self._drag = (e.position().x(), self._pos)

    def mouseMoveEvent(self, e):
        if self._drag is None:
            return
        x0, x1 = self._track_x()
        scale = 0.2 if e.modifiers() & (Qt.ShiftModifier | Qt.ControlModifier) else 1.0
        dx = e.position().x() - self._drag[0]
        self._set_pos(self._drag[1] + dx / max(1.0, x1 - x0) * scale)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag = None
        else:
            super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._set_pos(db2pos(0.0))
        else:
            super().mouseDoubleClickEvent(e)

    def wheelEvent(self, e):
        n = self._wheel.steps(e)
        if n:
            fine = bool(e.modifiers() & (Qt.ShiftModifier | Qt.ControlModifier))
            cur = self.db()
            step = n * (0.5 if fine else 1.5)
            nxt = (self.min_db if step > 0 else NEG_INF) if cur == NEG_INF else cur + step
            nxt = NEG_INF if nxt < self.min_db else min(self.max_db, nxt)
            self._set_pos(0.0 if nxt == NEG_INF else db2pos(nxt))

    def keyPressEvent(self, e):
        fine = bool(e.modifiers() & (Qt.ShiftModifier | Qt.ControlModifier))
        step = 0.5 if fine else 1.5
        if e.key() in (Qt.Key_Right, Qt.Key_Up):
            cur = self.db()
            nxt = self.min_db if cur == NEG_INF else min(self.max_db, cur + step)
            self._set_pos(db2pos(nxt))
        elif e.key() in (Qt.Key_Left, Qt.Key_Down):
            cur = self.db()
            nxt = NEG_INF if cur == NEG_INF or cur - step < self.min_db else cur - step
            self._set_pos(0.0 if nxt == NEG_INF else db2pos(nxt))
        elif e.key() == Qt.Key_Home:
            self._set_pos(db2pos(0.0))
        elif e.key() == Qt.Key_End:
            self._set_pos(0.0)
        else:
            super().keyPressEvent(e)

    def paintEvent(self, e):
        spec = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        x0, x1 = self._track_x()
        span = max(1.0, x1 - x0)
        cy = self.height() / 2.0
        track_h = max(3.0, float(px(4)))

        # Recessed groove
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(spec.well))
        p.drawRoundedRect(QRectF(x0, cy - track_h / 2.0, span, track_h), track_h / 2.0, track_h / 2.0)

        # Unity 0 dB tick mark
        zx = x0 + db2pos(0.0) * span
        p.setPen(QPen(QColor(spec.dim), 1))
        p.drawLine(QPointF(zx, cy - px(6)), QPointF(zx, cy + px(6)))

        # Active fill up to thumb
        kx = x0 + self._pos * span
        if kx > x0 + 0.5:
            fill_col = QColor(spec.accent if self.isEnabled() else spec.muted)
            p.setPen(Qt.NoPen)
            p.setBrush(fill_col)
            p.drawRoundedRect(QRectF(x0, cy - track_h / 2.0, kx - x0, track_h),
                              track_h / 2.0, track_h / 2.0)

        # Metallic fader cap
        cw, ch = float(px(12)), float(px(14))
        cap = QRectF(kx - cw / 2.0, cy - ch / 2.0, cw, ch)
        grad = QLinearGradient(cap.topLeft(), cap.bottomLeft())
        grad.setColorAt(0.0, QColor(spec.cap_top))
        grad.setColorAt(0.5, QColor(spec.cap_mid))
        grad.setColorAt(1.0, QColor(spec.cap_bot))
        p.setBrush(grad)
        border = QColor(spec.accent) if self.hasFocus() else QColor(spec.soft)
        border.setAlpha(210 if self.hasFocus() else 90)
        p.setPen(QPen(border, 1))
        p.drawRoundedRect(cap, px(2), px(2))

        # Center hairline on cap
        p.setPen(QPen(QColor(spec.accent if self.isEnabled() else spec.muted), max(1.0, px(1.5))))
        p.drawLine(QPointF(kx, cap.top() + px(3)), QPointF(kx, cap.bottom() - px(3)))


# ================================================================== 1. LeftNavRail

class LeftNavRail(QFrame):
    """Switchpoint-inspired left navigation rail with vertical accent spine,
    workspace views, unified panel toggles, submix quick-select, and status dock."""
    view_requested = Signal(int)
    panel_toggled = Signal(str, bool)
    submix_requested = Signal(int)
    fx_requested = Signal()
    settings_requested = Signal()

    def __init__(self, win, parent=None):
        super().__init__(parent)
        self.win = win
        self.setObjectName("leftRail")
        self.setFixedWidth(px(208))
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._syncing = False
        self._submix_btns = {}
        self._caption_labels = []
        self._telemetry_values = {}
        self._last_status = None
        self._last_tel = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(px(12), px(12), px(10), px(10))
        lay.setSpacing(px(8))

        # Brand header
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(px(8))
        self._logo = QLabel()
        self._logo.setFixedSize(px(22), px(22))
        self._logo.setAlignment(Qt.AlignCenter)
        head.addWidget(self._logo)

        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(0)
        self._brand_lbl = QLabel("LINUXFACE MIXER")
        bf = font(DISPLAY, 9, QFont.Bold)
        bf.setLetterSpacing(QFont.AbsoluteSpacing, px(0.4))
        self._brand_lbl.setFont(bf)
        title_col.addWidget(self._brand_lbl)

        self._dev_lbl = QLabel(_short_device_name(getattr(win, "dev", None)))
        self._dev_lbl.setFont(font(SANS, 9))
        self._dev_lbl.setWordWrap(False)
        title_col.addWidget(self._dev_lbl)
        head.addLayout(title_col, 1)
        lay.addLayout(head)

        # Workspace view section
        lay.addWidget(self._make_caption("WORKSPACE"))
        view_box = QVBoxLayout()
        view_box.setContentsMargins(0, 0, 0, 0)
        view_box.setSpacing(px(3))
        self.view_btns = []
        for idx, title in enumerate(("Mixer", "Matrix")):
            b = QPushButton(title)
            b.setObjectName("railNav")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, n=idx: self._on_view_clicked(n))
            view_box.addWidget(b)
            self.view_btns.append(b)
        lay.addLayout(view_box)

        # Unified panels section
        lay.addWidget(self._make_caption("PANELS"))
        pgrid = QGridLayout()
        pgrid.setContentsMargins(0, 0, 0, 0)
        pgrid.setHorizontalSpacing(px(4))
        pgrid.setVerticalSpacing(px(4))
        self.panel_btns = {}
        panel_specs = (
            ("faceplate", "Faceplate", 0, 0),
            ("inspector", "DSP Inspector", 0, 1),
            ("monitor_dock", "Monitor Dock", 1, 0),
            ("blade", "Blade Mode", 1, 1),
            ("fx", "FX Unit", 2, 0),
            ("settings", "Settings", 2, 1),
        )
        for key, label, r, c in panel_specs:
            b = QPushButton(label)
            b.setObjectName("railToggle")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            if key == "fx":
                b.clicked.connect(self._on_fx_clicked)
            elif key == "settings":
                b.clicked.connect(self._on_settings_clicked)
            else:
                b.toggled.connect(lambda on, k=key: self._on_panel_toggled(k, on))
            pgrid.addWidget(b, r, c)
            self.panel_btns[key] = b
        lay.addLayout(pgrid)

        # Submix quick-select section
        lay.addWidget(self._make_caption("SUBMIXES"))
        self._submix_scroll = QScrollArea()
        self._submix_scroll.setWidgetResizable(True)
        self._submix_scroll.setFrameShape(QFrame.NoFrame)
        self._submix_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._submix_holder = QWidget()
        self._submix_lay = QVBoxLayout(self._submix_holder)
        self._submix_lay.setContentsMargins(0, 0, px(2), 0)
        self._submix_lay.setSpacing(px(2))
        self._submix_lay.addStretch(1)
        self._submix_scroll.setWidget(self._submix_holder)
        lay.addWidget(self._submix_scroll, 1)

        # Bottom live status dock
        self.status_dock = QFrame()
        self.status_dock.setObjectName("railStatusDock")
        sd = QVBoxLayout(self.status_dock)
        sd.setContentsMargins(px(8), px(7), px(8), px(7))
        sd.setSpacing(px(4))

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(px(6))
        self._status_dot = _StatusDot()
        top_row.addWidget(self._status_dot)
        self._hw_state_lbl = QLabel("Connecting...")
        self._hw_state_lbl.setFont(font(SANS, 10, QFont.DemiBold))
        top_row.addWidget(self._hw_state_lbl, 1)
        self._bus_badge = QLabel("")
        self._bus_badge.setFont(font(MONO, 8, QFont.Bold))
        self._bus_badge.setAlignment(Qt.AlignCenter)
        top_row.addWidget(self._bus_badge)
        sd.addLayout(top_row)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(px(6))
        grid.setVerticalSpacing(px(2))
        for r, (k, cap) in enumerate((("rate", "Rate"), ("clock", "Clock"), ("dsp", "DSP"))):
            kl = QLabel(cap)
            kl.setObjectName("key")
            kl.setFont(font(SANS, 9))
            vl = QLabel("-")
            vl.setFont(font(MONO, 9))
            vl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            grid.addWidget(kl, r, 0)
            grid.addWidget(vl, r, 1)
            self._telemetry_values[k] = vl
        sd.addLayout(grid)
        lay.addWidget(self.status_dock)

        self.refresh_theme()
        self.refresh_submixes()
        self.sync_state()

    def _make_caption(self, text):
        lbl = QLabel(text)
        f = font(SANS, 8, QFont.Bold)
        f.setLetterSpacing(QFont.AbsoluteSpacing, px(2.0))
        lbl.setFont(f)
        self._caption_labels.append(lbl)
        return lbl

    def _on_view_clicked(self, idx):
        if not self._syncing:
            self.view_requested.emit(idx)

    def _on_panel_toggled(self, key, checked):
        if not self._syncing:
            self.panel_toggled.emit(key, bool(checked))

    def _on_fx_clicked(self):
        if not self._syncing:
            self.fx_requested.emit()

    def _on_settings_clicked(self):
        if not self._syncing:
            self.settings_requested.emit()

    def _bus_text(self):
        dev = getattr(self.win, "dev", None)
        if dev is None:
            return "-"
        bus = getattr(dev, "bus", "") or ""
        if bus == "USB" and getattr(dev, "usb_card", ""):
            return "USB CC"
        return bus or "HW"

    def paintEvent(self, e):
        super().paintEvent(e)
        spec = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, False)
        spine_w = max(2, px(3))
        grad = QLinearGradient(0, 0, 0, self.height())
        c0 = QColor(spec.accent)
        c1 = QColor(spec.accent_alt)
        c2 = QColor(spec.accent)
        c2.setAlpha(45)
        grad.setColorAt(0.0, c0)
        grad.setColorAt(0.55, c1)
        grad.setColorAt(1.0, c2)
        p.fillRect(QRectF(0, 0, spine_w, self.height()), grad)

    def refresh_submixes(self):
        """Rebuild the scrollable submix quick-select buttons from active output pairs."""
        while self._submix_lay.count():
            item = self._submix_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self._submix_btns.clear()

        dev = getattr(self.win, "dev", None)
        st = getattr(self.win, "st", None)
        if dev is None or not isinstance(st, dict):
            self._submix_lay.addStretch(1)
            return

        if hasattr(self.win, "out_pairs"):
            pairs = list(self.win.out_pairs())
        else:
            mode = getattr(self.win, "mode", 1)
            pairs = [c // 2 for c in dev.channels("out", mode) if c % 2 == 0]

        cr = control_room.control_room(st)
        selected = st.get("selected")
        for pair in pairs:
            if hasattr(self.win, "label"):
                title = self.win.label("out", 2 * pair, True)
            else:
                title = dev.pair_label("out", 2 * pair, getattr(self.win, "mode", 1))
            tag = ""
            if pair == cr.get("main"):
                tag = "  MAIN"
            elif pair == cr.get("main_b"):
                tag = "  SPK B"
            elif pair in (cr.get("phones") or ()):
                tag = "  PH"
            btn = QPushButton(f"{title}{tag}")
            btn.setObjectName("railNav")
            btn.setCheckable(True)
            btn.setChecked(pair == selected)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedHeight(px(26))
            btn.clicked.connect(lambda _=False, p=pair: self._on_submix_clicked(p))
            self._submix_lay.addWidget(btn)
            self._submix_btns[pair] = btn
        self._submix_lay.addStretch(1)

    def _on_submix_clicked(self, pair):
        if not self._syncing:
            self.submix_requested.emit(pair)

    def _query_panel_visible(self, key):
        for attr in ("is_panel_visible", "panel_visible"):
            fn = getattr(self.win, attr, None)
            if callable(fn):
                try:
                    return bool(fn(key))
                except Exception:
                    pass
        for dict_attr in ("panel_state", "_panel_state", "panels_state"):
            d = getattr(self.win, dict_attr, None)
            if isinstance(d, dict) and key in d:
                return bool(d[key])
        widget_map = {
            "faceplate": ("faceplate", "faceplate_deck"),
            "inspector": ("inspector", "inspector_dock"),
            "monitor_dock": ("monitor_dock", "monitor_bar"),
        }
        for attr in widget_map.get(key, ()):
            w = getattr(self.win, attr, None)
            if w is not None and hasattr(w, "isVisible"):
                return bool(w.isVisible())
        if key == "blade":
            return bool(getattr(self.win, "blade_mode", False))
        return False

    def sync_state(self):
        """Sync active view, panel toggle states, submix selection, and device metadata."""
        self._syncing = True
        try:
            dev = getattr(self.win, "dev", None)
            self._dev_lbl.setText(_short_device_name(dev))
            self._bus_badge.setText(self._bus_text())

            tabs = getattr(self.win, "tabs", None)
            cur_tab = tabs.currentIndex() if tabs is not None else 0
            for idx, b in enumerate(self.view_btns):
                _set_checked_quiet(b, idx == cur_tab)

            has_fx = dev is not None and (dev.fx is not None or dev.key in UFX_INPUT_DEVICES)
            fx_toggle = self.panel_btns["fx"]
            fx_toggle.setEnabled(has_fx)
            fx_btn = getattr(self.win, "fx_btn", None)
            _set_checked_quiet(fx_toggle, bool(fx_btn.isChecked()) if fx_btn is not None else False)

            settings_btn = getattr(self.win, "settings_btn", None)
            _set_checked_quiet(
                self.panel_btns["settings"],
                bool(settings_btn.isChecked()) if settings_btn is not None else False,
            )

            for key in ("faceplate", "inspector", "monitor_dock", "blade"):
                _set_checked_quiet(self.panel_btns[key], self._query_panel_visible(key))

            st = getattr(self.win, "st", None)
            selected = st.get("selected") if isinstance(st, dict) else None
            for pair, b in self._submix_btns.items():
                _set_checked_quiet(b, pair == selected)

            status = getattr(self.win, "engine_status", self._last_status)
            self.update_telemetry(status, self._last_tel)
        finally:
            self._syncing = False

    def update_telemetry(self, status, tel=None):
        """Update bottom hardware telemetry dock."""
        self._last_status = status
        if tel is not None:
            self._last_tel = tel
        label, tone = _hw_state_info(status)
        self._status_dot.set_tone(tone)
        self._hw_state_lbl.setText(label)

        rate = (status.get("rate") if isinstance(status, dict) else None) or getattr(self.win, "rate", 0)
        self._telemetry_values["rate"].setText(_format_rate(rate))

        dev = getattr(self.win, "dev", None)
        st = getattr(self.win, "st", None)
        self._telemetry_values["clock"].setText(_clock_label(dev, st, status))

        pct, _sync = _parse_dsp_load(status, self._last_tel if tel is None else tel)
        spec = theme.current()
        if pct is None:
            self._telemetry_values["dsp"].setText("-")
            self._telemetry_values["dsp"].setStyleSheet(f"color:{spec.dim}")
        else:
            col = spec.danger if pct >= 85 else spec.warn if pct >= 65 else spec.ok
            self._telemetry_values["dsp"].setText(f"{pct:.0f}%")
            self._telemetry_values["dsp"].setStyleSheet(f"color:{col};font-weight:600")

    def refresh_theme(self):
        spec = theme.current()
        pm = _brand_pixmap(px(20), self.devicePixelRatioF())
        if pm is not None:
            self._logo.setPixmap(pm)
        self._brand_lbl.setStyleSheet(f"color:{spec.text}")
        self._dev_lbl.setStyleSheet(f"color:{spec.dim}")
        for lbl in self._caption_labels:
            lbl.setStyleSheet(f"color:{spec.muted};margin-top:{px(4)}px")
        self._hw_state_lbl.setStyleSheet(f"color:{spec.text}")
        self._bus_badge.setStyleSheet(
            f"background:{accent_rgba(0.14)};color:{spec.accent};"
            f"border:1px solid {accent_rgba(0.35)};border-radius:{px(spec.radius_sm)}px;"
            f"padding:{px(1)}px {px(5)}px"
        )
        for k in ("rate", "clock"):
            self._telemetry_values[k].setStyleSheet(f"color:{spec.soft}")
        self.update_telemetry(self._last_status, self._last_tel)
        self._status_dot.update()
        self.update()


# ================================================================== 2. HardwareFaceplateDeck

class _JackWidget(QWidget):
    """Interactive front-panel XLR combo / TRS / optical jack with live 30 fps peak halo ring."""
    clicked = Signal(str)

    def __init__(self, strip_key_str, label, jack_kind="combo", parent=None):
        super().__init__(parent)
        self.strip_key = strip_key_str
        self.label = label
        self.jack_kind = jack_kind   # "combo", "trs", "digital"
        self.gain_text = ""
        self._peak = 0.0
        self._focused = False
        self._hover = False
        self.setFixedSize(px(76), px(78))
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(f"Click to focus {label} in the DSP Inspector")

    def set_meta(self, strip_key_str, label, jack_kind, gain_text=""):
        self.strip_key = strip_key_str
        self.label = label
        self.jack_kind = jack_kind
        self.gain_text = gain_text
        self.setToolTip(f"Click to focus {label} in the DSP Inspector")
        self.update()

    def set_focused(self, on):
        if self._focused != bool(on):
            self._focused = bool(on)
            self.update()

    def set_peak(self, lin, fall=0.88):
        v = max(float(lin), self._peak * fall)
        if v < 1e-4:
            v = 0.0
        if abs(v - self._peak) > 0.002 or (v == 0.0 and self._peak != 0.0):
            self._peak = v
            self.update()

    def enterEvent(self, e):
        self._hover = True
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._hover = False
        self.update()
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit(self.strip_key)
        else:
            super().mousePressEvent(e)

    def paintEvent(self, e):
        spec = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        cx = w / 2.0
        cy = float(px(36))
        r_outer = float(px(21))

        # Top channel label
        p.setFont(font(MONO, 8, QFont.Bold))
        p.setPen(QColor(spec.accent if self._focused else spec.soft))
        p.drawText(QRectF(0, 0, w, px(13)), Qt.AlignCenter, self.label)

        # Outer signal halo ring
        frac = _meter_frac(self._peak)
        db = lin2db(self._peak)
        if frac > 0.01:
            halo_col = _peak_color(db, spec)
            glow = QRadialGradient(cx, cy, r_outer + px(5))
            c_in = QColor(halo_col)
            c_in.setAlpha(int(65 + 150 * frac))
            c_out = QColor(halo_col)
            c_out.setAlpha(0)
            glow.setColorAt(0.65, c_in)
            glow.setColorAt(1.0, c_out)
            p.setPen(Qt.NoPen)
            p.setBrush(glow)
            p.drawEllipse(QPointF(cx, cy), r_outer + px(5), r_outer + px(5))

            ring_rect = QRectF(cx - r_outer, cy - r_outer, 2 * r_outer, 2 * r_outer)
            p.setPen(QPen(halo_col, max(1.5, float(px(2.4))), Qt.SolidLine, Qt.RoundCap))
            p.drawArc(ring_rect, 225 * 16, int(-270 * frac * 16))

        # Metallic bezel socket body
        bezel = QLinearGradient(cx, cy - r_outer, cx, cy + r_outer)
        bezel.setColorAt(0.0, QColor(spec.cap_top))
        bezel.setColorAt(0.5, QColor(spec.cap_mid))
        bezel.setColorAt(1.0, QColor(spec.cap_bot))
        ring_pen = QColor(spec.accent) if self._focused else QColor(spec.soft if self._hover else spec.muted)
        ring_pen.setAlpha(230 if self._focused else 150 if self._hover else 75)
        p.setPen(QPen(ring_pen, max(1.0, float(px(1.5 if self._focused else 1.0)))))
        p.setBrush(bezel)
        p.drawEllipse(QPointF(cx, cy), r_outer - px(2), r_outer - px(2))

        # Recessed cavity
        r_inner = r_outer - px(6)
        p.setPen(QPen(QColor(0, 0, 0, 140), 1))
        p.setBrush(QColor(spec.well))
        p.drawEllipse(QPointF(cx, cy), r_inner, r_inner)

        if self.jack_kind == "combo":
            # Neutrik combo XLR 3-pin + central TRS hole
            pin_col = QColor(spec.dim)
            pin_col.setAlpha(190)
            p.setPen(Qt.NoPen)
            p.setBrush(pin_col)
            for dx, dy in ((-px(5), -px(4)), (px(5), -px(4)), (0, px(6))):
                p.drawEllipse(QPointF(cx + dx, cy + dy), px(1.8), px(1.8))
            p.setBrush(QColor(spec.meter_bg))
            p.setPen(QPen(QColor(spec.muted), 1))
            p.drawEllipse(QPointF(cx, cy + px(0.5)), px(4.5), px(4.5))
        elif self.jack_kind == "trs":
            # 1/4" TRS socket with brushed nut ring
            p.setPen(QPen(QColor(spec.soft), max(1.0, float(px(1.5)))))
            p.setBrush(QColor(spec.meter_bg))
            p.drawEllipse(QPointF(cx, cy), px(6.5), px(6.5))
        else:
            # Digital optical/coax socket
            p.setPen(QPen(QColor(spec.accent_alt), 1))
            p.setBrush(QColor(spec.meter_bg))
            s = px(9)
            p.drawRoundedRect(QRectF(cx - s / 2.0, cy - s / 2.0, s, s), px(2), px(2))

        # Bottom gain / readout text
        if self.gain_text:
            p.setFont(font(MONO, 8))
            p.setPen(QColor(spec.dim))
            p.drawText(QRectF(0, px(61), w, px(14)), Qt.AlignCenter, self.gain_text)


class _OledDisplay(QWidget):
    """Recessed OLED screen showing Main Out live stereo meters, focused strip info,
    sample rate, clock source, DSP load %, and active preset slot."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._device_title = "FIREFACE"
        self._rate_text = "48 kHz"
        self._clock_text = "Internal"
        self._dsp_text = "DSP -"
        self._slot_text = "-"
        self._focus_name = "MAIN OUT"
        self._focus_level = "0.0 dB"
        self._focus_color = None
        self._peaks = [0.0, 0.0]
        self._rms = [0.0, 0.0]
        self._holds = [(0.0, 0.0), (0.0, 0.0)]
        self._last_t = time.monotonic()
        self.setMinimumWidth(px(260))
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_meta(self, device_title, rate_text, clock_text, dsp_text, slot_text):
        self._device_title = device_title
        self._rate_text = rate_text
        self._clock_text = clock_text
        self._dsp_text = dsp_text
        self._slot_text = slot_text
        self.update()

    def set_focus(self, name, level_text, color=None):
        self._focus_name = name or "-"
        self._focus_level = level_text or ""
        self._focus_color = QColor(color) if color else None
        self.update()

    def push_main(self, peaks, rms=None):
        now = time.monotonic()
        dt = max(0.005, min(0.2, now - self._last_t))
        self._last_t = now
        fall = 10 ** (-26.0 * dt / 20.0)
        changed = False
        for i in range(2):
            pk = float(peaks[i]) if peaks and i < len(peaks) else 0.0
            nv = max(pk, self._peaks[i] * fall)
            if nv < 1e-4:
                nv = 0.0
            if abs(nv - self._peaks[i]) > 0.002 or (nv == 0.0 and self._peaks[i] != 0.0):
                changed = True
            self._peaks[i] = nv
            if nv >= self._holds[i][0] or now - self._holds[i][1] > 1.5:
                if abs(nv - self._holds[i][0]) > 0.002:
                    changed = True
                self._holds[i] = (nv, now)
            rv = float(rms[i]) if rms and i < len(rms) else 0.0
            nrv = max(rv, self._rms[i] * fall)
            if nrv < 1e-4:
                nrv = 0.0
            if abs(nrv - self._rms[i]) > 0.002:
                changed = True
            self._rms[i] = nrv
        if changed:
            self.update()

    def paintEvent(self, e):
        spec = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = float(self.width()), float(self.height())
        r = float(px(spec.radius_md))

        # Recessed OLED bezel & dark glass well
        p.setPen(QPen(QColor(spec.hair_strong), 1))
        p.setBrush(QColor(spec.well))
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0), r, r)

        # Subtle top glass reflection
        gloss = QLinearGradient(0, 0, 0, h * 0.35)
        gloss.setColorAt(0.0, QColor(255, 255, 255, 14))
        gloss.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(gloss)
        p.drawRoundedRect(QRectF(1.5, 1.5, w - 3.0, h * 0.35), r, r)

        pad = float(px(10))
        # Row 1: telemetry strip (Rate | Clock | DSP | Preset)
        p.setFont(font(MONO, 8, QFont.Bold))
        p.setPen(QColor(spec.accent))
        p.drawText(QRectF(pad, px(6), w * 0.45, px(14)),
                   Qt.AlignLeft | Qt.AlignVCenter, self._device_title)

        right_info = f"{self._rate_text}  {self._clock_text}  {self._dsp_text}"
        p.setFont(font(MONO, 8))
        p.setPen(QColor(spec.soft))
        slot_w = float(px(30))
        p.drawText(QRectF(pad, px(6), w - 2 * pad - slot_w - px(4), px(14)),
                   Qt.AlignRight | Qt.AlignVCenter, right_info)

        # Preset slot pill
        slot_rect = QRectF(w - pad - slot_w, px(6), slot_w, px(14))
        p.setPen(QPen(QColor(spec.accent), 1))
        p.setBrush(QColor(spec.card))
        p.drawRoundedRect(slot_rect, px(3), px(3))
        p.setFont(font(MONO, 8, QFont.Bold))
        p.setPen(QColor(spec.accent))
        p.drawText(slot_rect, Qt.AlignCenter, self._slot_text)

        # Divider line
        p.setPen(QPen(QColor(spec.hair), 1))
        p.drawLine(QPointF(pad, px(24)), QPointF(w - pad, px(24)))

        # Row 2: focused channel name + level dB
        focus_col = self._focus_color or QColor(spec.text)
        p.setFont(font(SANS, 11, QFont.DemiBold))
        p.setPen(focus_col)
        p.drawText(QRectF(pad, px(28), (w - 2 * pad) * 0.62, px(20)),
                   Qt.AlignLeft | Qt.AlignVCenter, self._focus_name)

        p.setFont(font(MONO, 12, QFont.Bold))
        p.setPen(QColor(spec.text))
        p.drawText(QRectF(pad, px(28), w - 2 * pad, px(20)),
                   Qt.AlignRight | Qt.AlignVCenter, self._focus_level)

        # Row 3: stereo Main Out horizontal peak/RMS meter
        bar_x = pad + float(px(16))
        bar_w = max(20.0, w - bar_x - pad)
        bar_h = float(px(6))
        y_top = h - float(px(30))

        p.setFont(font(MONO, 7))
        for idx, ch_lbl in enumerate(("L", "R")):
            by = y_top + idx * (bar_h + float(px(4)))
            p.setPen(QColor(spec.dim))
            p.drawText(QRectF(pad, by - 1, px(12), bar_h + 2),
                       Qt.AlignLeft | Qt.AlignVCenter, ch_lbl)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(spec.meter_bg))
            p.drawRoundedRect(QRectF(bar_x, by, bar_w, bar_h), px(2), px(2))

            grad = QLinearGradient(bar_x, 0, bar_x + bar_w, 0)
            grad.setColorAt(0.0, QColor(spec.meter_low))
            grad.setColorAt(0.55, QColor(spec.meter_mid))
            grad.setColorAt(0.84, QColor(spec.meter_high))
            grad.setColorAt(1.0, QColor(spec.meter_clip))

            pk_frac = _meter_frac(self._peaks[idx])
            if pk_frac > 0.0:
                rms_frac = min(pk_frac, _meter_frac(self._rms[idx]))
                if rms_frac > 0.0:
                    p.setOpacity(0.45)
                    p.setBrush(grad)
                    p.drawRoundedRect(QRectF(bar_x, by, bar_w * pk_frac, bar_h), px(2), px(2))
                    p.setOpacity(1.0)
                    p.drawRoundedRect(QRectF(bar_x, by, bar_w * rms_frac, bar_h), px(2), px(2))
                else:
                    p.setBrush(grad)
                    p.drawRoundedRect(QRectF(bar_x, by, bar_w * pk_frac, bar_h), px(2), px(2))

            hold_frac = _meter_frac(self._holds[idx][0])
            if hold_frac > 0.01:
                hx = bar_x + bar_w * hold_frac
                p.setPen(QPen(QColor(spec.text), max(1.0, float(px(1.5)))))
                p.drawLine(QPointF(hx, by), QPointF(hx, by + bar_h))

        # Mini dB scale under the bars
        scale_y = y_top + 2 * bar_h + float(px(6))
        p.setFont(font(MONO, 7))
        p.setPen(QColor(spec.muted))
        for db_mark in (-40, -20, -12, -6, 0):
            f = db2pos(float(db_mark)) / db2pos(0.0)
            mx = bar_x + f * bar_w
            p.drawText(QRectF(mx - px(12), scale_y, px(24), px(10)),
                       Qt.AlignCenter, str(db_mark))


class HardwareFaceplateDeck(QFrame):
    """RME Fireface UCX II Half-Rack anodized faceplate deck (gracefully adapts to all devices)."""
    channel_focused = Signal(str)
    close_requested = Signal()
    control_changed = Signal()
    recall_requested = Signal()
    phones_requested = Signal()

    def __init__(self, win, parent=None):
        super().__init__(parent)
        self.win = win
        self.setObjectName("faceplateDeck")
        self.setFixedHeight(px(114))
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._syncing = False
        self._focused_key = None
        self._jacks = []         # [(channel_idx, _JackWidget, {pill_name: QPushButton})]
        self._last_status = None
        self._last_tel = None

        lay = QHBoxLayout(self)
        lay.setContentsMargins(px(10), px(5), px(10), px(5))
        lay.setSpacing(px(10))

        # Left half: up to 4 interactive front jacks + hardware LED pills
        self._jacks_box = QHBoxLayout()
        self._jacks_box.setContentsMargins(0, 0, 0, 0)
        self._jacks_box.setSpacing(px(6))
        lay.addLayout(self._jacks_box)

        # Center: recessed OLED display
        self.oled = _OledDisplay()
        lay.addWidget(self.oled, 1)

        # Right: backlit hardware quick keys + close button
        right_wrap = QHBoxLayout()
        right_wrap.setContentsMargins(0, 0, 0, 0)
        right_wrap.setSpacing(px(6))

        keys_grid = QGridLayout()
        keys_grid.setContentsMargins(0, 0, 0, 0)
        keys_grid.setHorizontalSpacing(px(5))
        keys_grid.setVerticalSpacing(px(5))

        self.phones_key = self._make_fp_key("PH 7/8", checkable=False)
        self.phones_key.setToolTip("Select Headphones submix")
        self.phones_key.clicked.connect(self._on_phones_clicked)

        self.dim_key = self._make_fp_key("DIM", checkable=True)
        self.dim_key.setToolTip("Dim Main Out")
        self.dim_key.toggled.connect(lambda on: self._toggle_cr("dim", on))

        self.mono_key = self._make_fp_key("MONO", checkable=True)
        self.mono_key.setToolTip("Sum Main Out to Mono")
        self.mono_key.toggled.connect(lambda on: self._toggle_cr("mono", on))

        self.spkb_key = self._make_fp_key("SPK B", checkable=True)
        self.spkb_key.setToolTip("Switch to Speaker B")
        self.spkb_key.toggled.connect(lambda on: self._toggle_cr("speaker_b", on))

        self.recall_key = self._make_fp_key("RECALL", checkable=False)
        self.recall_key.setToolTip("Recall stored Main Out listening level")
        self.recall_key.clicked.connect(self._on_recall_clicked)

        keys_grid.addWidget(self.phones_key, 0, 0)
        keys_grid.addWidget(self.dim_key, 0, 1)
        keys_grid.addWidget(self.mono_key, 0, 2)
        keys_grid.addWidget(self.spkb_key, 1, 0)
        keys_grid.addWidget(self.recall_key, 1, 1, 1, 2)
        right_wrap.addLayout(keys_grid)

        close_col = QVBoxLayout()
        close_col.setContentsMargins(0, 0, 0, 0)
        self.close_btn = QToolButton()
        self.close_btn.setObjectName("sidebarclose")
        self.close_btn.setText("×")
        self.close_btn.setCursor(Qt.PointingHandCursor)
        self.close_btn.setToolTip("Hide Hardware Faceplate Deck")
        self.close_btn.clicked.connect(self.close_requested.emit)
        close_col.addWidget(self.close_btn, 0, Qt.AlignTop | Qt.AlignRight)
        close_col.addStretch(1)
        right_wrap.addLayout(close_col)

        lay.addLayout(right_wrap)

        self._build_jacks()
        self.refresh_theme()
        self.sync_state()

    @staticmethod
    def _make_fp_key(text, checkable=True):
        b = QPushButton(text)
        b.setObjectName("fpKey")
        b.setCheckable(checkable)
        b.setCursor(Qt.PointingHandCursor)
        b.setMinimumWidth(px(58))
        b.setFixedHeight(px(30))
        return b

    def paintEvent(self, e):
        super().paintEvent(e)
        spec = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        # Subtle anodized top bevel sheen
        sheen = QLinearGradient(0, 0, 0, px(20))
        c0 = QColor(255, 255, 255, 14)
        c1 = QColor(255, 255, 255, 0)
        sheen.setColorAt(0.0, c0)
        sheen.setColorAt(1.0, c1)
        p.setPen(Qt.NoPen)
        p.setBrush(sheen)
        p.drawRoundedRect(QRectF(1, 1, self.width() - 2, px(20)),
                          px(spec.radius_md), px(spec.radius_md))

    def _clear_jacks(self):
        while self._jacks_box.count():
            item = self._jacks_box.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self._jacks.clear()

    def _jack_kind_for(self, dev, ch):
        proto = getattr(dev, "proto", None) if dev is not None else None
        if proto is ucx2:
            return "combo" if ch in ucx2.MIC_INPUTS else "trs"
        if proto is ff400:
            return "combo" if ch in ff400.MIC_INPUTS else "trs"
        if proto is ff800:
            return "combo" if ch in ff800.P48_INPUTS else "trs"
        if proto is ff802:
            return "combo" if ff802.N_LINE_IN <= ch < ff802.N_LINE_IN + ff802.N_MIC_IN else "trs"
        if proto in (ufx, ufx2, ufx3, ufxplus):
            return "combo" if ch in proto.MIC_INPUTS else "trs"
        return "digital"

    def _jack_capabilities(self, dev, ch):
        """Return list of (pill_key, label) hardware toggles supported on input channel ch."""
        proto = getattr(dev, "proto", None) if dev is not None else None
        caps = []
        if proto is ucx2:
            if ch in ucx2.MIC_INPUTS:
                caps.append(("p48", "48V"))
            if ch in ucx2.HIZ_INPUTS:
                caps.append(("hiz", "Hi-Z"))
            if ch in ucx2.AUTOSET_INPUTS:
                caps.append(("autoset", "AUTO"))
        elif proto is ff400:
            if ch in ff400.MIC_INPUTS:
                caps.append(("p48", "48V"))
            if ch in ff400.INST_INPUTS:
                caps.append(("inst", "Hi-Z"))
        elif proto is ff800:
            if ch in ff800.P48_INPUTS:
                caps.append(("p48", "48V"))
        elif proto is ff802:
            if ff802.N_LINE_IN <= ch < ff802.N_LINE_IN + ff802.N_MIC_IN:
                caps.append(("p48", "48V"))
                caps.append(("inst", "Hi-Z"))
        elif proto in (ufx, ufx2, ufx3, ufxplus):
            if ch in proto.MIC_INPUTS:
                caps.append(("p48", "48V"))
                caps.append(("hiz", "Hi-Z"))
                caps.append(("autoset", "AUTO"))
        return caps

    def _build_jacks(self):
        self._clear_jacks()
        dev = getattr(self.win, "dev", None)
        if dev is None:
            return
        mode = getattr(self.win, "mode", 1)
        chans = list(dev.channels("in", mode))[:4]
        for ch in chans:
            col_w = QWidget()
            col = QVBoxLayout(col_w)
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(px(3))
            lbl = dev.chan_label("in", ch, mode)
            key = strip_key("in", ch)
            jack = _JackWidget(key, lbl, self._jack_kind_for(dev, ch))
            jack.clicked.connect(self._on_jack_clicked)
            col.addWidget(jack, 0, Qt.AlignHCenter)

            pill_row = QHBoxLayout()
            pill_row.setContentsMargins(0, 0, 0, 0)
            pill_row.setSpacing(px(3))
            pills = {}
            caps = self._jack_capabilities(dev, ch)
            if caps:
                for pkey, plabel in caps:
                    btn = QPushButton(plabel)
                    btn.setObjectName("fpLed")
                    btn.setCheckable(True)
                    btn.setCursor(Qt.PointingHandCursor)
                    btn.setFixedHeight(px(20))
                    btn.toggled.connect(
                        lambda on, c=ch, k=pkey: self._on_hw_pill_toggled(c, k, on)
                    )
                    pill_row.addWidget(btn)
                    pills[pkey] = btn
            else:
                tag = QLabel("DIG" if dev.key == "digiface" or dev.family == "hdspe" else "LINE")
                tag.setFont(font(MONO, 8))
                tag.setAlignment(Qt.AlignCenter)
                tag.setFixedHeight(px(20))
                tag.setStyleSheet(f"color:{theme.current().muted}")
                pill_row.addWidget(tag)
            col.addLayout(pill_row)
            self._jacks_box.addWidget(col_w)
            self._jacks.append((ch, jack, pills))

    def _on_jack_clicked(self, key):
        self._focused_key = key
        for _ch, jw, _pills in self._jacks:
            jw.set_focused(jw.strip_key == key)
        self.channel_focused.emit(key)

    def _hw_pill_ref(self, dev, st, ch, pkey):
        """Return (target_list, index) for a front-panel LED pill, or (None, -1)."""
        hw = st.get("hw") if isinstance(st, dict) else None
        proto = getattr(dev, "proto", None) if dev is not None else None
        if not isinstance(hw, dict) or proto is None:
            return None, -1
        if proto is ucx2:
            part = hw.get("in")
            if not isinstance(part, dict):
                return None, -1
            if pkey == "p48" and ch in ucx2.MIC_INPUTS:
                return part.get("p48"), ucx2.MIC_INPUTS.index(ch)
            if pkey == "hiz" and ch in ucx2.HIZ_INPUTS:
                return part.get("hiz"), ucx2.HIZ_INPUTS.index(ch)
            if pkey == "autoset" and ch in ucx2.AUTOSET_INPUTS:
                return part.get("autoset"), ucx2.AUTOSET_INPUTS.index(ch)
        elif proto is ff400:
            if pkey == "p48" and ch in ff400.MIC_INPUTS:
                return hw.get("p48"), ff400.MIC_INPUTS.index(ch)
            if pkey == "inst" and ch in ff400.INST_INPUTS:
                return hw.get("inst"), ff400.INST_INPUTS.index(ch)
        elif proto is ff800:
            if pkey == "p48" and ch in ff800.P48_INPUTS:
                return hw.get("p48"), ff800.P48_INPUTS.index(ch)
        elif proto is ff802:
            part = hw.get("in")
            if isinstance(part, dict) and ff802.N_LINE_IN <= ch < ff802.N_LINE_IN + ff802.N_MIC_IN:
                m = ch - ff802.N_LINE_IN
                if pkey in ("p48", "inst"):
                    return part.get(pkey), m
        elif proto in (ufx, ufx2, ufx3, ufxplus):
            part = hw.get("in")
            if isinstance(part, dict) and ch in proto.MIC_INPUTS:
                m = proto.MIC_INPUTS.index(ch)
                if pkey in ("p48", "hiz", "autoset"):
                    return part.get(pkey), m
        return None, -1

    def _on_hw_pill_toggled(self, ch, pkey, on):
        if self._syncing:
            return
        dev = getattr(self.win, "dev", None)
        st = getattr(self.win, "st", None)
        if dev is None or not isinstance(st, dict):
            return
        proto = getattr(dev, "proto", None)
        if proto is ff802 and pkey == "inst":
            m = ch - ff802.N_LINE_IN
            if 0 <= m < ff802.N_MIC_IN:
                ff802.set_inst(st["hw"], [m], bool(on))
        else:
            vals, idx = self._hw_pill_ref(dev, st, ch, pkey)
            if vals is None or not (0 <= idx < len(vals)):
                return
            vals[idx] = bool(on)
            if proto is ufxplus and pkey == "hiz":
                st["hw"]["in"]["gain"][ch] = ufxplus.mic_gain(st["hw"]["in"]["gain"][ch], bool(on))
            if getattr(dev, "family", None) == "former":
                st["hw"]["edited"] = True
        if hasattr(self.win, "push_matrix"):
            self.win.push_matrix()
        if hasattr(self.win, "refresh_settings_buttons"):
            self.win.refresh_settings_buttons()
        self.sync_state()
        self.control_changed.emit()

    def _gain_text_for(self, dev, st, ch):
        hw = st.get("hw") if isinstance(st, dict) else None
        proto = getattr(dev, "proto", None) if dev is not None else None
        if not isinstance(hw, dict) or proto is None:
            return ""
        if proto is ucx2 and ch < ucx2.N_ANALOG_IN:
            g = hw.get("in", {}).get("gain", [])
            if ch < len(g):
                return f"+{g[ch]:.0f}dB" if g[ch] == int(g[ch]) else f"+{g[ch]:.1f}dB"
        elif proto is ff400:
            if ch in ff400.MIC_INPUTS:
                g = hw.get("mic_gain", [])
                i = ff400.MIC_INPUTS.index(ch)
                if i < len(g):
                    return f"+{g[i]}dB"
            elif ch in ff400.INST_INPUTS:
                g = hw.get("line_gain", [])
                i = ff400.INST_INPUTS.index(ch)
                if i < len(g):
                    return f"+{g[i] / 2:.1f}dB"
        elif proto in (ufx, ufx2, ufx3, ufxplus):
            g = hw.get("in", {}).get("gain", [])
            if proto is ufx and ch in ufx.MIC_INPUTS:
                i = ufx.MIC_INPUTS.index(ch)
                if i < len(g):
                    return f"+{g[i]:.1f}dB"
            elif proto is not ufx and ch < len(g):
                return f"+{g[ch]:.1f}dB"
        return ""

    def _toggle_cr(self, key, on):
        if self._syncing:
            return
        st = getattr(self.win, "st", None)
        if not isinstance(st, dict):
            return
        cr = control_room.control_room(st)
        if cr.get(key) != bool(on):
            control_room.toggle(st, key)
        if hasattr(self.win, "push_matrix"):
            self.win.push_matrix()
        self.sync_state()
        self.control_changed.emit()

    def _on_recall_clicked(self):
        if hasattr(self.win, "recall_main"):
            self.win.recall_main()
        self.sync_state()
        self.recall_requested.emit()

    def _on_phones_clicked(self):
        st = getattr(self.win, "st", None)
        if isinstance(st, dict):
            cr = control_room.control_room(st)
            phones = cr.get("phones") or []
            if phones and hasattr(self.win, "select_out"):
                self.win.select_out(phones[0], by_pair=True, reset_strips=True)
        self.phones_requested.emit()

    def set_focus(self, strip_key_str, name, level_text):
        """Highlight the focused channel on the OLED and matching front jack."""
        self._focused_key = strip_key_str
        col = None
        if isinstance(strip_key_str, str):
            try:
                kind, _c = parse_key(strip_key_str)
                st = getattr(self.win, "st", None)
                custom = strip_color(st, strip_key_str) if isinstance(st, dict) else None
                col = QColor(custom) if custom else KIND_COLOR.get(kind)
            except (AttributeError, ValueError):
                pass
        for _ch, jw, _pills in self._jacks:
            jw.set_focused(jw.strip_key == strip_key_str)
        self.oled.set_focus(name, level_text, col)

    def update_meters(self, in_peaks, main_peaks, rms=None):
        """Update 30 fps jack signal halo rings and center OLED stereo Main Out meter."""
        if in_peaks is not None:
            for ch, jw, _pills in self._jacks:
                pk = float(in_peaks[ch]) if ch < len(in_peaks) else 0.0
                jw.set_peak(pk)
        if main_peaks is not None:
            self.oled.push_main(main_peaks, rms=rms)

    def sync_state(self):
        """Sync front jack pills, OLED metadata, and control room keys from win.st."""
        self._syncing = True
        try:
            dev = getattr(self.win, "dev", None)
            st = getattr(self.win, "st", None)
            if dev is None or not isinstance(st, dict):
                return
            mode = getattr(self.win, "mode", 1)
            for ch, jw, pills in self._jacks:
                lbl = dev.chan_label("in", ch, mode)
                jw.set_meta(strip_key("in", ch), lbl, self._jack_kind_for(dev, ch),
                            self._gain_text_for(dev, st, ch))
                for pkey, btn in pills.items():
                    vals, idx = self._hw_pill_ref(dev, st, ch, pkey)
                    val = bool(vals[idx]) if vals is not None and 0 <= idx < len(vals) else False
                    _set_checked_quiet(btn, val)
                if getattr(dev, "proto", None) is ff802 and "p48" in pills and "inst" in pills:
                    pills["p48"].setEnabled(not pills["inst"].isChecked())

            cr = control_room.control_room(st)
            has_main = cr["main"] != control_room.NO_PAIR
            self.dim_key.setEnabled(has_main)
            self.mono_key.setEnabled(has_main)
            self.recall_key.setEnabled(has_main)
            self.spkb_key.setEnabled(control_room.has_speaker_b(st))
            _set_checked_quiet(self.dim_key, cr["dim"])
            _set_checked_quiet(self.mono_key, cr["mono"])
            _set_checked_quiet(self.spkb_key, cr["speaker_b"])

            phones = cr.get("phones") or []
            if phones:
                p_pair = phones[0]
                p_lbl = (self.win.label("out", 2 * p_pair, True)
                         if hasattr(self.win, "label")
                         else dev.pair_label("out", 2 * p_pair, mode))
                self.phones_key.setText(p_lbl)
                self.phones_key.setEnabled(True)
            else:
                self.phones_key.setText("PHONES")
                self.phones_key.setEnabled(False)

            if self._focused_key is None and has_main:
                m_pair = cr["main"]
                m_lbl = (self.win.label("out", 2 * m_pair, True)
                         if hasattr(self.win, "label")
                         else dev.pair_label("out", 2 * m_pair, mode))
                m_db = get_strip_db(st, strip_key("out", m_pair))
                self.oled.set_focus(f"MAIN  {m_lbl}", f"{fmt_db(m_db)} dB", KIND_COLOR["out"])

            status = getattr(self.win, "engine_status", self._last_status)
            self.update_telemetry(status, self._last_tel)
        finally:
            self._syncing = False

    def update_telemetry(self, status, tel=None):
        """Refresh rate, clock, DSP load %, and preset slot on the center OLED."""
        self._last_status = status
        if tel is not None:
            self._last_tel = tel
        dev = getattr(self.win, "dev", None)
        st = getattr(self.win, "st", None)
        rate = (status.get("rate") if isinstance(status, dict) else None) or getattr(self.win, "rate", 0)
        pct, _sync = _parse_dsp_load(status, self._last_tel if tel is None else tel)
        dsp_txt = f"DSP {pct:.0f}%" if pct is not None else "DSP -"
        slot = st.get("active_slot") if isinstance(st, dict) else None
        slot_txt = f"S{int(slot) + 1}" if isinstance(slot, int) and 0 <= slot < 8 else "-"
        self.oled.set_meta(
            _short_device_name(dev).upper(),
            _format_rate(rate),
            _clock_label(dev, st, status),
            dsp_txt,
            slot_txt,
        )

    def refresh_theme(self):
        self.oled.update()
        for _ch, jw, _pills in self._jacks:
            jw.update()
        self.update()


# ================================================================== 3. ChannelInspectorDock

class ChannelInspectorDock(QFrame):
    """Deep right-docked inspector for the focused strip (Channel, EQ, Dynamics, Room EQ)."""
    changed = Signal()
    close_requested = Signal()
    popout_requested = Signal(str, str)

    TAB_NAMES = ("channel", "eq", "dyn", "room")

    def __init__(self, win, parent=None):
        super().__init__(parent)
        self.win = win
        self.setObjectName("inspectorDock")
        self.setFixedWidth(px(364))
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._syncing = False
        self._strip_key = None
        self._kind = None
        self._channels = []
        self._title = ""
        self._active_tab = "channel"
        self._eq_panel = None
        self._dyn_panel = None
        self._room_panel = None
        self._channel_controls = {}
        self._close_filter = _EmbeddedCloseFilter(self)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(px(10), px(10), px(10), px(10))
        lay.setSpacing(px(8))

        # Header
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(px(8))

        self._color_bar = QFrame()
        self._color_bar.setFixedSize(px(4), px(30))
        head.addWidget(self._color_bar)

        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(px(1))
        self._name_lbl = QLabel("No Channel Selected")
        self._name_lbl.setFont(font(SANS, 12, QFont.Bold))
        title_col.addWidget(self._name_lbl)
        self._kind_lbl = QLabel("Click any strip or faceplate jack")
        self._kind_lbl.setFont(font(MONO, 9))
        title_col.addWidget(self._kind_lbl)
        head.addLayout(title_col, 1)

        self.popout_btn = QToolButton()
        self.popout_btn.setObjectName("sidebarclose")
        self.popout_btn.setText("↗")
        self.popout_btn.setCursor(Qt.PointingHandCursor)
        self.popout_btn.setToolTip("Pop out active inspector view")
        self.popout_btn.clicked.connect(self._on_popout)
        head.addWidget(self.popout_btn)

        self.close_btn = QToolButton()
        self.close_btn.setObjectName("sidebarclose")
        self.close_btn.setText("×")
        self.close_btn.setCursor(Qt.PointingHandCursor)
        self.close_btn.setToolTip("Close DSP Inspector")
        self.close_btn.clicked.connect(self.close_requested.emit)
        head.addWidget(self.close_btn)
        lay.addLayout(head)

        # Sub-tab bar
        tab_row = QHBoxLayout()
        tab_row.setContentsMargins(0, 0, 0, 0)
        tab_row.setSpacing(px(4))
        self.tab_btns = {}
        for key, label in (("channel", "Channel"), ("eq", "EQ"), ("dyn", "Dyn"), ("room", "Room EQ")):
            b = QPushButton(label)
            b.setObjectName("inspTab")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self._select_tab(k))
            tab_row.addWidget(b, 1)
            self.tab_btns[key] = b
        lay.addLayout(tab_row)

        # Stacked content pages
        self.stack = QStackedWidget()
        # Page 0: Channel controls scroll area
        self._chan_scroll = QScrollArea()
        self._chan_scroll.setWidgetResizable(True)
        self._chan_scroll.setFrameShape(QFrame.NoFrame)
        self._chan_holder = QWidget()
        self._chan_lay = QVBoxLayout(self._chan_holder)
        self._chan_lay.setContentsMargins(0, px(2), px(4), px(4))
        self._chan_lay.setSpacing(px(8))
        self._chan_scroll.setWidget(self._chan_holder)
        self.stack.addWidget(self._chan_scroll)

        # Pages 1..3: EQ, Dyn, Room EQ containers
        self._fx_holders = {}
        for key in ("eq", "dyn", "room"):
            page = QWidget()
            pl = QVBoxLayout(page)
            pl.setContentsMargins(0, 0, 0, 0)
            pl.setSpacing(0)
            self.stack.addWidget(page)
            self._fx_holders[key] = (page, pl)

        lay.addWidget(self.stack, 1)

        self._select_tab("channel")
        self._build_empty_channel()
        self.refresh_theme()

    def _clear_layout(self, layout):
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
            elif item.layout() is not None:
                self._clear_layout(item.layout())

    def _build_empty_channel(self):
        self._clear_layout(self._chan_lay)
        self._channel_controls.clear()
        lbl = QLabel("Select an input, playback, or output strip to inspect its hardware "
                     "preamp, routing, and DSP controls.")
        lbl.setObjectName("empty")
        lbl.setWordWrap(True)
        lbl.setAlignment(Qt.AlignCenter)
        self._chan_lay.addStretch(1)
        self._chan_lay.addWidget(lbl)
        self._chan_lay.addStretch(2)

    def _on_popout(self):
        if self._strip_key:
            self.popout_requested.emit(self._strip_key, self._active_tab)

    def _select_tab(self, tab_key):
        if isinstance(tab_key, int):
            tab_key = self.TAB_NAMES[max(0, min(len(self.TAB_NAMES) - 1, tab_key))]
        if tab_key not in self.tab_btns:
            tab_key = "channel"
        if not self.tab_btns[tab_key].isEnabled():
            tab_key = "channel"
        self._active_tab = tab_key
        for k, b in self.tab_btns.items():
            _set_checked_quiet(b, k == tab_key)
        self.stack.setCurrentIndex(self.TAB_NAMES.index(tab_key))

    def _resolve_strip(self, strip):
        """Accept a Strip widget, a strip key string ('in:0', 'out:3', etc.), or None."""
        if strip is None:
            return None, None, [], ""
        st = getattr(self.win, "st", None)
        dev = getattr(self.win, "dev", None)
        if not isinstance(strip, str):
            return strip.key, strip.kind, list(strip.channels), strip.name

        strips = getattr(self.win, "strips", {}) or {}
        if strip in strips:
            s = strips[strip]
            return s.key, s.kind, list(s.channels), s.name
        if isinstance(st, dict):
            fk = control_room.fader_key(st, strip)
            if fk and fk in strips:
                s = strips[fk]
                return s.key, s.kind, list(s.channels), s.name
        try:
            kind, c = parse_key(strip)
        except (AttributeError, ValueError):
            return None, None, [], ""
        mode = getattr(self.win, "mode", 1)
        if kind == "out":
            chans = [2 * c, 2 * c + 1]
            name = (self.win.label("out", 2 * c, True) if hasattr(self.win, "label")
                    else dev.pair_label("out", 2 * c, mode) if dev is not None else strip)
            return strip_key("out", c), "out", chans, name
        chans = strip_channels(st, kind, c) if isinstance(st, dict) else [c]
        name = (self.win.label(kind, chans[0], len(chans) == 2) if hasattr(self.win, "label")
                else dev.pair_label(kind, chans[0], mode) if (dev is not None and len(chans) == 2)
                else dev.chan_label(kind, chans[0], mode) if dev is not None else strip)
        return strip_key(kind, chans[0]), kind, chans, name

    def set_strip(self, strip, tab=None):
        """Focus the inspector on `strip` (Strip instance or strip key string) and optional tab."""
        key, kind, chans, title = self._resolve_strip(strip)
        self._strip_key = key
        self._kind = kind
        self._channels = chans
        self._title = title

        dev = getattr(self.win, "dev", None)
        has_fx = dev is not None and dev.fx is not None
        eq_ok = bool(key and has_fx and kind in ("in", "out"))
        dyn_ok = eq_ok
        room_ok = bool(key and has_fx and getattr(dev.fx, "room_eq", False) and kind == "out")

        self.tab_btns["eq"].setVisible(has_fx)
        self.tab_btns["dyn"].setVisible(has_fx)
        self.tab_btns["eq"].setEnabled(eq_ok)
        self.tab_btns["dyn"].setEnabled(dyn_ok)
        self.tab_btns["room"].setVisible(bool(has_fx and getattr(dev.fx, "room_eq", False)))
        self.tab_btns["room"].setEnabled(room_ok)
        self.popout_btn.setEnabled(bool(key))

        self._update_header()
        self._rebuild_channel_tab()
        self._rebuild_fx_tabs(eq_ok, dyn_ok, room_ok)

        target_tab = tab if tab is not None else self._active_tab
        self._select_tab(target_tab)
        self.refresh_theme()

    def _update_header(self):
        spec = theme.current()
        if not self._strip_key or not self._kind:
            self._name_lbl.setText("No Channel Selected")
            self._kind_lbl.setText("Click any strip or faceplate jack")
            self._color_bar.setStyleSheet(
                f"background:{spec.muted};border-radius:{px(2)}px"
            )
            return
        st = getattr(self.win, "st", None)
        custom = strip_color(st, self._strip_key) if isinstance(st, dict) else None
        col = QColor(custom) if custom else KIND_COLOR.get(self._kind, QColor(spec.accent))
        self._color_bar.setStyleSheet(f"background:{col.name()};border-radius:{px(2)}px")
        self._name_lbl.setText(self._title)
        kind_tag = {"in": "INPUT", "play": "PLAYBACK", "out": "OUTPUT"}.get(self._kind, "")
        ch_tag = "STEREO" if len(self._channels) == 2 else "MONO"
        self._kind_lbl.setText(f"{kind_tag}  |  {ch_tag}  |  {self._strip_key}")

    def _emit_change(self, hw_edited=False):
        dev = getattr(self.win, "dev", None)
        st = getattr(self.win, "st", None)
        if hw_edited and dev is not None and getattr(dev, "family", None) == "former" and isinstance(st, dict):
            st["hw"]["edited"] = True
        if hasattr(self.win, "push_matrix"):
            self.win.push_matrix()
        if hasattr(self.win, "refresh_settings_buttons"):
            self.win.refresh_settings_buttons()
        if hasattr(self.win, "sync_strips"):
            self.win.sync_strips()
        self.changed.emit()

    def _emit_fx_change(self):
        if hasattr(self.win, "fx_changed"):
            self.win.fx_changed()
        elif hasattr(self.win, "push_matrix"):
            self.win.push_matrix()
        # Keep any open floating FX panels for the same strip in sync
        fx_panels = getattr(self.win, "fx_panels", None)
        if isinstance(fx_panels, dict):
            for (_which, skey), panel in fx_panels.items():
                if skey == self._strip_key and hasattr(panel, "refresh"):
                    panel.refresh()
        self.changed.emit()

    def _rebuild_fx_tabs(self, eq_ok, dyn_ok, room_ok):
        self._eq_panel = None
        self._dyn_panel = None
        self._room_panel = None
        for k, (_page, pl) in self._fx_holders.items():
            self._clear_layout(pl)

        dev = getattr(self.win, "dev", None)
        st = getattr(self.win, "st", None)
        if dev is None or not isinstance(st, dict) or dev.fx is None or not self._strip_key:
            for k, msg in (
                ("eq", "Hardware EQ is not supported on this interface."),
                ("dyn", "Hardware Dynamics is not supported on this interface."),
                ("room", "Room EQ is not supported on this interface."),
            ):
                lbl = QLabel(msg)
                lbl.setObjectName("empty")
                lbl.setWordWrap(True)
                lbl.setAlignment(Qt.AlignCenter)
                self._fx_holders[k][1].addWidget(lbl)
            return

        fxs = st.get("hw", {}).get("fx")
        model = dev.fx
        rate_fn = lambda: getattr(self.win, "rate", 48000) or 48000  # noqa: E731

        if eq_ok and isinstance(fxs, dict):
            eqp = EqPanel(self._title, fxs, model, self._kind, self._channels, self, rate_fn=rate_fn)
            eqp.setWindowFlags(Qt.Widget)
            eqp.installEventFilter(self._close_filter)
            eqp.setStyleSheet(_embedded_fx_style())
            eqp.layout().setContentsMargins(px(2), px(2), px(2), px(2))
            eqp.presets_btn.hide()
            eqp.changed.connect(self._emit_fx_change)
            self._fx_holders["eq"][1].addWidget(eqp)
            self._eq_panel = eqp
        else:
            lbl = QLabel("EQ is available on hardware inputs and outputs.")
            lbl.setObjectName("empty")
            lbl.setWordWrap(True)
            lbl.setAlignment(Qt.AlignCenter)
            self._fx_holders["eq"][1].addWidget(lbl)

        if dyn_ok and isinstance(fxs, dict):
            dynp = DynamicsPanel(self._title, fxs, model, self._kind, self._channels, self)
            dynp.setWindowFlags(Qt.Widget)
            dynp.installEventFilter(self._close_filter)
            dynp.setStyleSheet(_embedded_fx_style())
            dynp.layout().setContentsMargins(px(2), px(2), px(2), px(2))
            dynp.presets_btn.hide()
            dynp.changed.connect(self._emit_fx_change)
            self._fx_holders["dyn"][1].addWidget(dynp)
            self._dyn_panel = dynp
        else:
            lbl = QLabel("Dynamics is available on hardware inputs and outputs.")
            lbl.setObjectName("empty")
            lbl.setWordWrap(True)
            lbl.setAlignment(Qt.AlignCenter)
            self._fx_holders["dyn"][1].addWidget(lbl)

        if room_ok and isinstance(fxs, dict):
            rmp = RoomEqPanel(self._title, fxs, model, self._channels, self, rate_fn=rate_fn)
            rmp.setWindowFlags(Qt.Widget)
            rmp.installEventFilter(self._close_filter)
            rmp.setStyleSheet(_embedded_fx_style())
            rmp.layout().setContentsMargins(px(4), px(4), px(4), px(4))
            rmp.presets_btn.hide()
            rmp.changed.connect(self._emit_fx_change)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.NoFrame)
            scroll.setWidget(rmp)
            self._fx_holders["room"][1].addWidget(scroll)
            self._room_panel = rmp
        else:
            lbl = QLabel("Room EQ is available on supported output channels.")
            lbl.setObjectName("empty")
            lbl.setWordWrap(True)
            lbl.setAlignment(Qt.AlignCenter)
            self._fx_holders["room"][1].addWidget(lbl)

    def _card(self, title):
        spec = theme.current()
        frame = QFrame()
        frame.setStyleSheet(
            f"QFrame{{background:{spec.card};border:1px solid {spec.hair};"
            f"border-radius:{px(spec.radius_md)}px}}"
            f"QFrame QLabel, QFrame QCheckBox{{background:transparent;border:none}}"
        )
        vl = QVBoxLayout(frame)
        vl.setContentsMargins(px(10), px(8), px(10), px(9))
        vl.setSpacing(px(6))
        cap = QLabel(title.upper())
        f = font(SANS, 8, QFont.Bold)
        f.setLetterSpacing(QFont.AbsoluteSpacing, px(1.8))
        cap.setFont(f)
        cap.setStyleSheet(f"color:{spec.accent};background:transparent;border:none")
        vl.addWidget(cap)
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(px(8))
        grid.setVerticalSpacing(px(6))
        grid.setColumnStretch(1, 1)
        vl.addLayout(grid)
        return frame, grid, vl

    def _rebuild_channel_tab(self):
        self._clear_layout(self._chan_lay)
        self._channel_controls.clear()
        if not self._strip_key or not self._kind:
            self._build_empty_channel()
            return
        dev = getattr(self.win, "dev", None)
        st = getattr(self.win, "st", None)
        if dev is None or not isinstance(st, dict):
            self._build_empty_channel()
            return

        # 1. Mix / Level / Routing card
        mix_card, mg, _ = self._card("Mix & Routing")
        r = 0

        # Level fader + readout
        cur_db = get_strip_db(st, self._strip_key)
        mg.addWidget(key_label("Level"), r, 0)
        lvl_row = QHBoxLayout()
        lvl_row.setSpacing(px(6))
        fader = _DockFader()
        fader.set_db(cur_db)
        lvl_lbl = QLabel(f"{fmt_db(cur_db)} dB")
        lvl_lbl.setFont(font(MONO, 9))
        lvl_lbl.setFixedWidth(px(54))
        lvl_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

        def on_level(db):
            if self._syncing:
                return
            set_strip_db(st, self._strip_key, db)
            lvl_lbl.setText(f"{fmt_db(db)} dB")
            self._emit_change()

        fader.changed.connect(on_level)
        lvl_row.addWidget(fader, 1)
        lvl_row.addWidget(lvl_lbl)
        mg.addLayout(lvl_row, r, 1)
        self._channel_controls["level"] = (fader, lvl_lbl)
        r += 1

        # Pan for inputs and playback
        if self._kind in ("in", "play"):
            sub = strip_submix(st, self._strip_key)
            cur_pan = float(st["sends"][self._kind][self._channels[0]][sub][1])
            mg.addWidget(key_label("Pan"), r, 0)
            pan_row = QHBoxLayout()
            pan_row.setSpacing(px(6))
            pan_sl = QSlider(Qt.Horizontal)
            pan_sl.setRange(-100, 100)
            pan_sl.setValue(int(round(cur_pan * 100)))
            pan_lbl = QLabel(self._fmt_pan(cur_pan))
            pan_lbl.setFont(font(MONO, 9))
            pan_lbl.setFixedWidth(px(40))
            pan_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

            def on_pan(val):
                if self._syncing:
                    return
                p_val = round(val / 100.0, 3)
                sub_now = strip_submix(st, self._strip_key)
                for c in self._channels:
                    st["sends"][self._kind][c][sub_now][1] = p_val
                pan_lbl.setText(self._fmt_pan(p_val))
                self._emit_change()

            pan_sl.valueChanged.connect(on_pan)
            pan_row.addWidget(pan_sl, 1)
            pan_row.addWidget(pan_lbl)
            mg.addLayout(pan_row, r, 1)
            self._channel_controls["pan"] = (pan_sl, pan_lbl)
            r += 1

        # Quick Mute / Solo / Stereo Link row
        btn_row = QHBoxLayout()
        btn_row.setSpacing(px(6))
        mute_btn = QPushButton("Mute")
        mute_btn.setObjectName("dockKey")
        mute_btn.setProperty("danger", "true")
        mute_btn.setCheckable(True)
        mute_btn.setCursor(Qt.PointingHandCursor)
        is_muted = (bool(st["out"][self._channels[0] // 2]["mute"])
                    if self._kind == "out" else bool(st["mute"][self._kind][self._channels[0]]))
        mute_btn.setChecked(is_muted)

        def on_mute(on):
            if self._syncing:
                return
            if self._kind == "out":
                st["out"][self._channels[0] // 2]["mute"] = bool(on)
            else:
                for c in self._channels:
                    st["mute"][self._kind][c] = bool(on)
            self._emit_change()

        mute_btn.toggled.connect(on_mute)
        btn_row.addWidget(mute_btn)
        self._channel_controls["mute"] = mute_btn

        if self._kind in ("in", "play"):
            solo_btn = QPushButton("Solo")
            solo_btn.setObjectName("dockKey")
            solo_btn.setCheckable(True)
            solo_btn.setCursor(Qt.PointingHandCursor)
            solo_btn.setChecked(bool(st["solo"][self._kind][self._channels[0]]))

            def on_solo(on):
                if self._syncing:
                    return
                for c in self._channels:
                    st["solo"][self._kind][c] = bool(on)
                self._emit_change()

            solo_btn.toggled.connect(on_solo)
            btn_row.addWidget(solo_btn)
            self._channel_controls["solo"] = solo_btn

            # Stereo Link toggle
            mode = getattr(self.win, "mode", 1)
            present = set(dev.channels(self._kind, mode))
            base = (self._channels[0] // 2) * 2
            pair_avail = {base, base + 1} <= present
            st_btn = QPushButton("Stereo Link")
            st_btn.setObjectName("dockKey")
            st_btn.setCheckable(True)
            st_btn.setCursor(Qt.PointingHandCursor)
            st_btn.setEnabled(pair_avail)
            st_btn.setChecked(len(self._channels) == 2)

            def on_stereo(on):
                if self._syncing:
                    return
                if hasattr(self.win, "toggle_stereo"):
                    self.win.toggle_stereo(self._kind, base, bool(on))
                    # Re-resolve this strip on next event loop tick after rebuild
                    from PySide6.QtCore import QTimer
                    QTimer.singleShot(20, lambda k=strip_key(self._kind, base): self.set_strip(k))

            st_btn.toggled.connect(on_stereo)
            btn_row.addWidget(st_btn)
            self._channel_controls["stereo"] = st_btn

        mg.addLayout(btn_row, r, 0, 1, 2)
        r += 1

        # Stereo Width (for linked input / playback strips when supported)
        if self._kind in ("in", "play") and len(self._channels) == 2 and supports_width(dev):
            pair_idx = self._channels[0] // 2
            w_key = "input_width" if self._kind == "in" else "play_width"
            widths = st.get(w_key)
            if isinstance(widths, list) and pair_idx < len(widths):
                mg.addWidget(key_label("Width"), r, 0)
                w_row = QHBoxLayout()
                w_row.setSpacing(px(6))
                w_sl = QSlider(Qt.Horizontal)
                w_sl.setRange(-100, 100)
                w_sl.setValue(int(round(widths[pair_idx] * 100)))
                w_lbl = QLabel(f"{widths[pair_idx]:.2f}")
                w_lbl.setFont(font(MONO, 9))
                w_lbl.setFixedWidth(px(40))
                w_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

                def on_width(val, wl=widths, pi=pair_idx, lbl=w_lbl):
                    if self._syncing:
                        return
                    fv = round(val / 100.0, 2)
                    wl[pi] = fv
                    lbl.setText(f"{fv:.2f}")
                    self._emit_change()

                w_sl.valueChanged.connect(on_width)
                w_row.addWidget(w_sl, 1)
                w_row.addWidget(w_lbl)
                mg.addLayout(w_row, r, 1)
                self._channel_controls["width"] = (w_sl, w_lbl, widths, pair_idx)
                r += 1

        self._chan_lay.addWidget(mix_card)

        # 2. Hardware Preamp / Output Settings card (protocol-aware)
        hw = st.get("hw") if isinstance(st, dict) else None
        proto = getattr(dev, "proto", None)
        if self._kind in ("in", "out") and isinstance(hw, dict) and proto is not None:
            hw_card, hg, _ = self._card("Hardware Settings" if self._kind == "in" else "Output Settings")
            hr = self._populate_hw_grid(hg, dev, proto, hw)
            if hr > 0:
                self._chan_lay.addWidget(hw_card)
            else:
                hw_card.deleteLater()
        elif self._kind in ("in", "out") and proto is None:
            hint = QLabel("No per-channel hardware preamp settings on this interface.")
            hint.setObjectName("hint")
            hint.setWordWrap(True)
            self._chan_lay.addWidget(hint)

        # 3. FX Send / FX Return card
        if isinstance(hw, dict):
            if dev.fx is not None and isinstance(hw.get("fx"), dict):
                fx_card, _fg, fvl = self._card("FX Bus")
                f = hw["fx"]
                values = f["ret"] if self._kind == "out" else f["send"][self._kind]
                eff_ch = fx.effect_channels(self._kind, self._channels)
                knob_lbl = "FX Return" if self._kind == "out" else "FX Send"
                knob = LevelKnob(knob_lbl, values[eff_ch[0]])

                def on_fx_lvl(_v, vals=values, chs=eff_ch, kb=knob):
                    if self._syncing:
                        return
                    lv = kb.level()
                    for c in chs:
                        vals[c] = lv
                    self._emit_fx_change()

                knob.changed.connect(on_fx_lvl)
                row_fx = QHBoxLayout()
                row_fx.addWidget(knob)
                row_fx.addStretch(1)
                fvl.addLayout(row_fx)
                self._channel_controls["fx_level"] = (knob, values, eff_ch)
                self._chan_lay.addWidget(fx_card)
            elif proto in (ufx2, ufx3, ufxplus) and self._kind in ("in", "out"):
                key_name = "output_fx_return" if self._kind == "out" else "input_fx_send"
                if key_name in hw:
                    fx_card, _fg, fvl = self._card("FX Bus")
                    values = hw[key_name]
                    knob_lbl = "FX Return" if self._kind == "out" else "FX Send"
                    knob = LevelKnob(knob_lbl, values[self._channels[0]])

                    def on_ufx_lvl(_v, vals=values, chs=list(self._channels), kb=knob):
                        if self._syncing:
                            return
                        lv = fx.FX_MIN_DB if kb.level() is None else kb.level()
                        for c in chs:
                            vals[c] = lv
                        self._emit_change()

                    knob.changed.connect(on_ufx_lvl)
                    row_fx = QHBoxLayout()
                    row_fx.addWidget(knob)
                    row_fx.addStretch(1)
                    fvl.addLayout(row_fx)
                    self._channel_controls["fx_level"] = (knob, values, list(self._channels))
                    self._chan_lay.addWidget(fx_card)

        self._chan_lay.addStretch(1)

    @staticmethod
    def _fmt_pan(p):
        if abs(p) < 0.01:
            return "C"
        side = "L" if p < 0 else "R"
        return f"{side}{int(round(abs(p) * 100))}"

    def _add_hw_check(self, grid, row, label, values, indices, tip="", enabled=True, on_extra=None):
        box = QCheckBox(label)
        box.setChecked(bool(values[indices[0]]))
        box.setEnabled(enabled)
        if tip:
            box.setToolTip(tip)

        def on_toggle(on):
            if self._syncing:
                return
            for i in indices:
                values[i] = bool(on)
            if on_extra is not None:
                on_extra(bool(on))
            self._emit_change(hw_edited=True)

        box.toggled.connect(on_toggle)
        grid.addWidget(box, row, 0, 1, 2)
        self._channel_controls[f"chk:{label}:{row}"] = ("check", box, values, list(indices))
        return row + 1, box

    def _add_hw_combo(self, grid, row, label, items, values, indices):
        grid.addWidget(key_label(label), row, 0)
        combo = QComboBox()
        combo.addItems(list(items))
        combo.setCurrentIndex(max(0, min(len(items) - 1, int(values[indices[0]]))))

        def on_idx(i):
            if self._syncing:
                return
            for idx in indices:
                values[idx] = int(i)
            self._emit_change(hw_edited=True)

        combo.currentIndexChanged.connect(on_idx)
        grid.addWidget(combo, row, 1)
        self._channel_controls[f"cmb:{label}:{row}"] = ("combo", combo, values, list(indices))
        return row + 1, combo

    def _add_hw_gain(self, grid, row, values, indices, maximum, step=0.5, scale=1, normalize=None):
        grid.addWidget(key_label("Gain"), row, 0)
        spin = _NoWheelDoubleSpinBox()
        spin.setRange(0.0, float(maximum))
        spin.setSingleStep(float(step))
        spin.setDecimals(1 if step < 1 else 0)
        spin.setSuffix(" dB")
        spin.setValue(values[indices[0]] / scale)

        def on_val(v):
            if self._syncing:
                return
            if normalize is not None:
                v = normalize(v)
                spin.blockSignals(True)
                spin.setValue(v)
                spin.blockSignals(False)
            stored = round(v * scale) if scale != 1 else round(v, 1)
            for idx in indices:
                values[idx] = stored
            self._emit_change(hw_edited=True)

        spin.valueChanged.connect(on_val)
        grid.addWidget(spin, row, 1)
        self._channel_controls[f"gain:{row}"] = ("gain", spin, values, list(indices), scale)
        return row + 1, spin

    def _add_hw_balance(self, grid, row, values, indices):
        grid.addWidget(key_label("Balance"), row, 0)
        holder = QHBoxLayout()
        holder.setSpacing(px(6))
        val = max(-100, min(100, int(round(values[indices[0]]))))
        sl = QSlider(Qt.Horizontal)
        sl.setRange(-100, 100)
        sl.setValue(val)
        spin = _NoWheelSpinBox()
        spin.setRange(-100, 100)
        spin.setValue(val)

        def on_bal(v):
            if self._syncing:
                return
            v = max(-100, min(100, int(v)))
            if sl.value() != v:
                sl.blockSignals(True)
                sl.setValue(v)
                sl.blockSignals(False)
            if spin.value() != v:
                spin.blockSignals(True)
                spin.setValue(v)
                spin.blockSignals(False)
            for idx in indices:
                values[idx] = v
            self._emit_change(hw_edited=True)

        sl.valueChanged.connect(on_bal)
        spin.valueChanged.connect(on_bal)
        holder.addWidget(sl, 1)
        holder.addWidget(spin)
        grid.addLayout(holder, row, 1)
        self._channel_controls[f"bal:{row}"] = ("balance", sl, spin, values, list(indices))
        return row + 1

    def _add_phase(self, grid, row, part):
        if "phase" not in part:
            return row
        sides = ("L", "R") if len(self._channels) == 2 else ("",)
        for c, side in zip(self._channels, sides):
            if 0 <= c < len(part["phase"]):
                row, _ = self._add_hw_check(
                    grid, row, f"Phase invert {side}".strip(), part["phase"], [c]
                )
        return row

    @staticmethod
    def _ucx2_indices(values, channels, total, phones_only=False):
        n = len(values)
        if n == total:
            return [c for c in channels if 0 <= c < n]
        if n == total // 2:
            return list(dict.fromkeys(c // 2 for c in channels if 0 <= c // 2 < n))
        if phones_only:
            phones = getattr(ucx2, "PHONES_PAIRS", (3,))
            if n == 2 * len(phones):
                chans = [2 * p + s for p in phones for s in (0, 1)]
                return [chans.index(c) for c in channels if c in chans]
            if n == len(phones):
                return list(dict.fromkeys(phones.index(c // 2) for c in channels
                                          if c // 2 in phones))
        return [c for c in channels if 0 <= c < n]

    def _populate_hw_grid(self, grid, dev, proto, hw):
        row = 0
        chans = self._channels
        kind = self._kind

        if proto is ucx2:
            part = hw.get("in" if kind == "in" else "out", {})
            if kind == "in":
                analog = [c for c in chans if c < ucx2.N_ANALOG_IN]
                if analog:
                    step = 1.0 if analog[0] in ucx2.MIC_INPUTS else 0.5
                    row, _ = self._add_hw_gain(
                        grid, row, part["gain"], analog, ucx2.gain_max(analog[0]), step=step
                    )
                mic = [ucx2.MIC_INPUTS.index(c) for c in chans if c in ucx2.MIC_INPUTS]
                if mic:
                    row, _ = self._add_hw_check(grid, row, "48V phantom power", part["p48"], mic)
                hiz = [ucx2.HIZ_INPUTS.index(c) for c in chans if c in ucx2.HIZ_INPUTS]
                if hiz:
                    row, _ = self._add_hw_check(grid, row, "Hi-Z (instrument)", part["hiz"], hiz)
                auto = [ucx2.AUTOSET_INPUTS.index(c) for c in chans if c in ucx2.AUTOSET_INPUTS]
                if auto:
                    row, _ = self._add_hw_check(
                        grid, row, "AutoSet", part["autoset"], auto,
                        tip="Automatically lowers preamp gain before clipping"
                    )
                lvl = [ucx2.LEVEL_INPUTS.index(c) for c in chans if c in ucx2.LEVEL_INPUTS]
                if lvl:
                    row, _ = self._add_hw_combo(grid, row, "Ref Level", ucx2.IN_LEVELS, part["level"], lvl)
                row = self._add_phase(grid, row, part)
                if "ms_proc" in part:
                    idxs = self._ucx2_indices(part["ms_proc"], chans, ucx2.N_IN)
                    if idxs:
                        row, _ = self._add_hw_check(
                            grid, row, "M/S Proc", part["ms_proc"], idxs,
                            enabled=len(chans) == 2,
                            tip="Mid/Side decoding for a stereo-linked input pair"
                        )
            else:
                analog = [c for c in chans if c < ucx2.N_LINE_OUT + 2]
                if analog:
                    items = ucx2.OUT_LEVELS if analog[0] < ucx2.N_LINE_OUT else ucx2.PHONES_LEVELS
                    row, _ = self._add_hw_combo(grid, row, "Ref Level", items, part["level"], analog)
                if "balance" in part:
                    idxs = self._ucx2_indices(part["balance"], chans, ucx2.N_OUT)
                    if idxs:
                        row = self._add_hw_balance(grid, row, part["balance"], idxs)
                row = self._add_phase(grid, row, part)
                if "mono" in part:
                    idxs = self._ucx2_indices(part["mono"], chans, ucx2.N_OUT)
                    if idxs:
                        row, _ = self._add_hw_check(grid, row, "Mono", part["mono"], idxs)
                if "loopback" in part:
                    idxs = self._ucx2_indices(part["loopback"], chans, ucx2.N_OUT)
                    if idxs:
                        row, _ = self._add_hw_check(grid, row, "Loopback", part["loopback"], idxs)
                if "crossfeed" in part:
                    cf_allowed = getattr(ucx2, "CROSSFEED_OUTPUTS", None)
                    cf_chans = [c for c in chans if c in cf_allowed] if cf_allowed is not None else chans
                    idxs = self._ucx2_indices(part["crossfeed"], cf_chans, ucx2.N_OUT,
                                              phones_only=cf_allowed is None)
                    if idxs:
                        items = getattr(ucx2, "CROSSFEED_LEVELS", ("Off", "1", "2", "3", "4", "5"))
                        row, _ = self._add_hw_combo(grid, row, "Crossfeed", items, part["crossfeed"], idxs)
            return row

        if proto is ff802:
            part = hw.get("in" if kind == "in" else "out", {})
            row = self._add_phase(grid, row, part)
            line = [c for c in chans if c < ff802.N_LINE_IN]
            mic = [c - ff802.N_LINE_IN for c in chans
                   if ff802.N_LINE_IN <= c < ff802.N_LINE_IN + ff802.N_MIC_IN]
            if kind == "in" and line:
                row, _ = self._add_hw_combo(grid, row, "Ref Level", ff802.IN_LEVELS, part["level"], line)
                row, _ = self._add_hw_gain(grid, row, part["gain"], line, ff802.LINE_GAIN_MAX_DB)
            if kind == "in" and mic:
                row, p48_box = self._add_hw_check(grid, row, "48V phantom power", part["p48"], mic)
                inst_on = any(part["inst"][m] for m in mic)
                p48_box.setEnabled(not inst_on)
                inst = QCheckBox("Inst (Hi-Z)")
                inst.setChecked(inst_on)
                inst.setToolTip("Instrument input (switches 48V off)")

                def on_inst(on, mlist=mic, pbox=p48_box):
                    if self._syncing:
                        return
                    ff802.set_inst(hw, mlist, bool(on))
                    if on:
                        pbox.blockSignals(True)
                        pbox.setChecked(False)
                        pbox.blockSignals(False)
                    pbox.setEnabled(not on)
                    self._emit_change(hw_edited=True)

                inst.toggled.connect(on_inst)
                grid.addWidget(inst, row, 0, 1, 2)
                row += 1
            if kind == "out" and line:
                row, _ = self._add_hw_combo(grid, row, "Ref Level", ff802.OUT_LEVELS, part["level"], line)
            return row

        if proto is ff400 and kind == "in":
            mic = [ff400.MIC_INPUTS.index(c) for c in chans if c in ff400.MIC_INPUTS]
            inst = [ff400.INST_INPUTS.index(c) for c in chans if c in ff400.INST_INPUTS]
            if mic:
                row, _ = self._add_hw_check(grid, row, "48V phantom power", hw["p48"], mic)
                row, _ = self._add_hw_gain(grid, row, hw["mic_gain"], mic, ff400.MIC_GAIN_MAX, step=1)
            if inst:
                row, _ = self._add_hw_check(grid, row, "Hi-Z (Instrument)", hw["inst"], inst)
                row, _ = self._add_hw_check(grid, row, "Pad", hw["pad"], inst)
                row, _ = self._add_hw_gain(grid, row, hw["line_gain"], inst, ff400.LINE_GAIN_MAX / 2, scale=2)
            return row

        if proto is ff800 and kind == "in":
            for c in chans:
                name = ff800.chan_label("in", c)
                if c in ff800.P48_INPUTS:
                    p = ff800.P48_INPUTS.index(c)
                    row, _ = self._add_hw_check(grid, row, f"{name} 48V phantom power", hw["p48"], [p])
                if c == ff800.INST_IN:
                    for key_n, lbl_n in (("drive", "Drive (+25 dB)"), ("limiter", "Limiter"),
                                         ("speaker_emu", "Speaker emulation")):
                        box = QCheckBox(lbl_n)
                        box.setChecked(bool(hw.get(key_n)))

                        def on_flag(on, k=key_n):
                            if self._syncing:
                                return
                            hw[k] = bool(on)
                            self._emit_change(hw_edited=True)

                        box.toggled.connect(on_flag)
                        grid.addWidget(box, row, 0, 1, 2)
                        row += 1
            return row

        if proto in (ufx, ufx2, ufx3, ufxplus):
            part = hw.get("in" if kind == "in" else "out", {})
            row = self._add_phase(grid, row, part)
            if kind == "in":
                line = [c for c in chans if c < proto.N_LINE_IN]
                mic = [proto.MIC_INPUTS.index(c) for c in chans if c in proto.MIC_INPUTS]
                analog = [c for c in chans if c < proto.N_ANALOG_IN]
                if line:
                    row, _ = self._add_hw_combo(grid, row, "Ref Level", proto.IN_LEVELS, part["level"], line)
                gain_spin = None
                if proto is ufx and mic:
                    row, gain_spin = self._add_hw_gain(grid, row, part["gain"], mic, proto.MIC_GAIN_MAX_DB)
                elif proto is not ufx and analog:
                    maximum = (proto.MIC_GAIN_MAX_DB if analog[0] in proto.MIC_INPUTS
                               else proto.LINE_GAIN_MAX_DB)
                    norm = ((lambda v: proto.mic_gain(v, any(part["hiz"][m] for m in mic)))
                            if proto is ufxplus and mic else None)
                    row, gain_spin = self._add_hw_gain(grid, row, part["gain"], analog, maximum, normalize=norm)
                if mic:
                    row, _ = self._add_hw_check(grid, row, "48V phantom power", part["p48"], mic)

                    def on_hiz_extra(on):
                        if proto is ufxplus and analog:
                            for c in analog:
                                part["gain"][c] = proto.mic_gain(part["gain"][c], on)
                            if gain_spin is not None:
                                gain_spin.blockSignals(True)
                                gain_spin.setValue(part["gain"][analog[0]])
                                gain_spin.blockSignals(False)

                    row, _ = self._add_hw_check(
                        grid, row, "Hi-Z (instrument)", part["hiz"], mic, on_extra=on_hiz_extra
                    )
                    row, _ = self._add_hw_check(grid, row, "AutoSet", part["autoset"], mic)
            else:
                max_out = len(ufx3.ANALOG_OUTPUTS) if proto is ufx3 else proto.N_LINE_OUT + 4
                for c in [c for c in chans if c < max_out]:
                    levels = (proto.OUT_LEVELS_XLR if c < 2 else
                              proto.OUT_LEVELS if c < proto.N_LINE_OUT else proto.PHONES_LEVELS)
                    row, _ = self._add_hw_combo(
                        grid, row, f"{proto.chan_label('out', c)} level", levels, part["level"], [c]
                    )
            return row

        return row

    def sync_state(self):
        """Refresh all inspector controls and embedded FX panels from win.st."""
        if not self._strip_key or not self._kind:
            return
        st = getattr(self.win, "st", None)
        if not isinstance(st, dict):
            return
        self._syncing = True
        try:
            self._update_header()
            if "level" in self._channel_controls:
                fader, lbl = self._channel_controls["level"]
                db = get_strip_db(st, self._strip_key)
                fader.set_db(db)
                lbl.setText(f"{fmt_db(db)} dB")
            if "pan" in self._channel_controls and self._kind in ("in", "play"):
                sl, lbl = self._channel_controls["pan"]
                sub = strip_submix(st, self._strip_key)
                pv = float(st["sends"][self._kind][self._channels[0]][sub][1])
                sl.setValue(int(round(pv * 100)))
                lbl.setText(self._fmt_pan(pv))
            if "mute" in self._channel_controls:
                muted = (bool(st["out"][self._channels[0] // 2]["mute"])
                         if self._kind == "out" else bool(st["mute"][self._kind][self._channels[0]]))
                _set_checked_quiet(self._channel_controls["mute"], muted)
            if "solo" in self._channel_controls and self._kind in ("in", "play"):
                _set_checked_quiet(
                    self._channel_controls["solo"], bool(st["solo"][self._kind][self._channels[0]])
                )
            if "width" in self._channel_controls:
                sl, lbl, widths, pi = self._channel_controls["width"]
                sl.setValue(int(round(widths[pi] * 100)))
                lbl.setText(f"{widths[pi]:.2f}")
            if "fx_level" in self._channel_controls:
                knob, values, chs = self._channel_controls["fx_level"]
                lv = values[chs[0]]
                knob.set_value(fx.FX_MIN_DB if lv is None else lv)
            for k, entry in self._channel_controls.items():
                if not isinstance(entry, tuple) or not entry:
                    continue
                tag = entry[0]
                if tag == "check":
                    _, box, values, indices = entry
                    _set_checked_quiet(box, bool(values[indices[0]]))
                elif tag == "combo":
                    _, combo, values, indices = entry
                    idx = max(0, min(combo.count() - 1, int(values[indices[0]])))
                    combo.blockSignals(True)
                    combo.setCurrentIndex(idx)
                    combo.blockSignals(False)
                elif tag == "gain":
                    _, spin, values, indices, scale = entry
                    spin.blockSignals(True)
                    spin.setValue(values[indices[0]] / scale)
                    spin.blockSignals(False)
                elif tag == "balance":
                    _, sl, spin, values, indices = entry
                    v = max(-100, min(100, int(round(values[indices[0]]))))
                    sl.blockSignals(True)
                    sl.setValue(v)
                    sl.blockSignals(False)
                    spin.blockSignals(True)
                    spin.setValue(v)
                    spin.blockSignals(False)

            if self._eq_panel is not None:
                self._eq_panel.refresh()
            if self._dyn_panel is not None:
                self._dyn_panel.refresh()
            if self._room_panel is not None:
                self._room_panel.refresh()
        finally:
            self._syncing = False

    def update_dyn_level(self, src_peaks, out_peaks=None):
        """Update the embedded Dynamics transfer curve dot at 30 fps.

        Supports both (src_peaks, out_peaks) arrays from MainWindow.update_meters()
        and a single scalar peak_lin (or None).
        """
        if self._dyn_panel is None:
            return
        if out_peaks is None and (src_peaks is None or isinstance(src_peaks, (int, float))):
            self._dyn_panel.curve.set_level(src_peaks)
            return
        peaks = src_peaks if self._kind == "in" else out_peaks
        if peaks is None or not self._channels:
            self._dyn_panel.curve.set_level(None)
            return
        vals = [peaks[c] for c in self._channels if c < len(peaks)]
        self._dyn_panel.curve.set_level(max(vals) if vals else None)

    def refresh_theme(self):
        spec = theme.current()
        self._name_lbl.setStyleSheet(f"color:{spec.text}")
        self._kind_lbl.setStyleSheet(f"color:{spec.dim}")
        self._update_header()
        fx_qss = _embedded_fx_style()
        for panel in (self._eq_panel, self._dyn_panel, self._room_panel):
            if panel is not None:
                panel.setStyleSheet(fx_qss)
                panel.update()
        # Rebuild channel cards so card borders/backgrounds pick up the new theme immediately
        if self._strip_key:
            self._rebuild_channel_tab()
        self.update()


# ================================================================== 4. MonitorDockBar

class MonitorDockBar(QFrame):
    """Floating bottom monitor console bar with Main Out meter/fader/mute, Control Room keys,
    Phones quick fader, active preset pill, and workspace shortcut buttons."""
    control_changed = Signal()
    recall_requested = Signal()
    fx_requested = Signal()
    matrix_requested = Signal()
    settings_requested = Signal()
    close_requested = Signal()

    def __init__(self, win, parent=None):
        super().__init__(parent)
        self.win = win
        self.setObjectName("monitorDock")
        self.setFixedHeight(px(54))
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._syncing = False
        self._last_meter = time.monotonic()

        lay = QHBoxLayout(self)
        lay.setContentsMargins(px(10), px(5), px(8), px(5))
        lay.setSpacing(px(7))

        # Left: MAIN OUT meter + horizontal fader + tabular dB readout + MUTE
        left = QHBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(px(6))

        main_col = QVBoxLayout()
        main_col.setContentsMargins(0, 0, 0, 0)
        main_col.setSpacing(px(2))
        self._main_title = QLabel("MAIN OUT")
        f_lbl = font(SANS, 8, QFont.Bold)
        f_lbl.setLetterSpacing(QFont.AbsoluteSpacing, px(1.6))
        self._main_title.setFont(f_lbl)
        main_col.addWidget(self._main_title)

        self.main_meter = Meter(2)
        self.main_meter.set_horizontal(True)
        self.main_meter.setFixedWidth(px(94))
        main_col.addWidget(self.main_meter)
        left.addLayout(main_col)

        self.main_fader = _DockFader()
        self.main_fader.setMinimumWidth(px(70))
        self.main_fader.setMaximumWidth(px(116))
        self.main_fader.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.main_fader.changed.connect(self._on_main_fader)
        left.addWidget(self.main_fader)

        self.main_db_lbl = QLabel("0.0 dB")
        self.main_db_lbl.setFont(font(MONO, 10, QFont.Bold))
        self.main_db_lbl.setFixedWidth(px(52))
        self.main_db_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        left.addWidget(self.main_db_lbl)

        self.mute_btn = QPushButton("MUTE")
        self.mute_btn.setObjectName("dockKey")
        self.mute_btn.setProperty("danger", "true")
        self.mute_btn.setCheckable(True)
        self.mute_btn.setCursor(Qt.PointingHandCursor)
        self.mute_btn.toggled.connect(self._on_main_mute)
        left.addWidget(self.mute_btn)

        lay.addLayout(left)
        lay.addWidget(self._vsep())

        # Center: tactile Control Room keys
        center = QHBoxLayout()
        center.setContentsMargins(0, 0, 0, 0)
        center.setSpacing(px(4))
        self.cr_btns = {}
        for key, title, danger in (
            ("dim", "DIM", False),
            ("mono", "MONO", False),
            ("speaker_b", "SPK B", False),
            ("talkback", "TB", True),
            ("ext_in", "EXT IN", False),
        ):
            b = QPushButton(title)
            b.setObjectName("dockKey")
            if danger:
                b.setProperty("danger", "true")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.toggled.connect(lambda on, k=key: self._on_cr_toggled(k, on))
            center.addWidget(b)
            self.cr_btns[key] = b

        self.recall_btn = QPushButton("RECALL")
        self.recall_btn.setObjectName("dockKey")
        self.recall_btn.setCursor(Qt.PointingHandCursor)
        self.recall_btn.setToolTip("Recall stored Main Out listening level")
        self.recall_btn.clicked.connect(self._on_recall)
        center.addWidget(self.recall_btn)

        lay.addLayout(center)
        lay.addStretch(1)

        # Right: Phones quick slider + preset slot pill + quick FX / Matrix / Settings + close
        self._phones_wrap = QWidget()
        pw = QHBoxLayout(self._phones_wrap)
        pw.setContentsMargins(0, 0, 0, 0)
        pw.setSpacing(px(5))
        self._phones_lbl = QLabel("PHONES")
        self._phones_lbl.setFont(f_lbl)
        pw.addWidget(self._phones_lbl)
        self.phones_meter = Meter(2)
        self.phones_meter.set_horizontal(True)
        self.phones_meter.setFixedWidth(px(44))
        pw.addWidget(self.phones_meter)
        self.phones_fader = _DockFader()
        self.phones_fader.setMinimumWidth(px(54))
        self.phones_fader.setMaximumWidth(px(84))
        self.phones_fader.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.phones_fader.changed.connect(self._on_phones_fader)
        pw.addWidget(self.phones_fader)
        self.phones_db_lbl = QLabel("0.0 dB")
        self.phones_db_lbl.setFont(font(MONO, 9))
        self.phones_db_lbl.setFixedWidth(px(48))
        self.phones_db_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        pw.addWidget(self.phones_db_lbl)
        lay.addWidget(self._phones_wrap)

        lay.addWidget(self._vsep())

        self.preset_pill = QLabel("-")
        self.preset_pill.setFont(font(MONO, 9, QFont.Bold))
        self.preset_pill.setAlignment(Qt.AlignCenter)
        self.preset_pill.setFixedSize(px(30), px(24))
        self.preset_pill.setToolTip("Active preset slot")
        lay.addWidget(self.preset_pill)

        self.fx_btn = QPushButton("FX")
        self.fx_btn.setObjectName("dockKey")
        self.fx_btn.setCheckable(True)
        self.fx_btn.setCursor(Qt.PointingHandCursor)
        self.fx_btn.clicked.connect(self._on_fx)
        lay.addWidget(self.fx_btn)

        self.matrix_btn = QPushButton("Matrix")
        self.matrix_btn.setObjectName("dockKey")
        self.matrix_btn.setCheckable(True)
        self.matrix_btn.setCursor(Qt.PointingHandCursor)
        self.matrix_btn.clicked.connect(self._on_matrix)
        lay.addWidget(self.matrix_btn)

        self.settings_btn = QPushButton("Settings")
        self.settings_btn.setObjectName("dockKey")
        self.settings_btn.setCheckable(True)
        self.settings_btn.setCursor(Qt.PointingHandCursor)
        self.settings_btn.clicked.connect(self._on_settings)
        lay.addWidget(self.settings_btn)

        self.close_btn = QToolButton()
        self.close_btn.setObjectName("sidebarclose")
        self.close_btn.setText("×")
        self.close_btn.setCursor(Qt.PointingHandCursor)
        self.close_btn.setToolTip("Hide Monitor Dock")
        self.close_btn.clicked.connect(self.close_requested.emit)
        lay.addWidget(self.close_btn)

        self.refresh_theme()
        self.sync_state()

    @staticmethod
    def _vsep():
        sep = QFrame()
        sep.setFixedWidth(1)
        sep.setFixedHeight(px(28))
        sep.setObjectName("dockSep")
        return sep

    def _on_main_fader(self, db):
        if self._syncing:
            return
        st = getattr(self.win, "st", None)
        if not isinstance(st, dict):
            return
        cr = control_room.control_room(st)
        pair = cr["main"]
        if pair == control_room.NO_PAIR:
            return
        key = strip_key("out", pair)
        old = get_strip_db(st, key)
        set_strip_db(st, key, db)
        self.main_db_lbl.setText(f"{fmt_db(db)} dB")
        if hasattr(self.win, "out_moved"):
            self.win.out_moved(key, old, db)
        elif hasattr(self.win, "push_matrix"):
            self.win.push_matrix()
        self.control_changed.emit()

    def _on_main_mute(self, on):
        if self._syncing:
            return
        st = getattr(self.win, "st", None)
        if not isinstance(st, dict):
            return
        cr = control_room.control_room(st)
        pair = cr["main"]
        if pair == control_room.NO_PAIR:
            return
        if hasattr(self.win, "set_out_mute"):
            self.win.set_out_mute(pair, bool(on))
        else:
            st["out"][pair]["mute"] = bool(on)
            if hasattr(self.win, "push_matrix"):
                self.win.push_matrix()
        if hasattr(self.win, "sync_strips"):
            self.win.sync_strips()
        self.control_changed.emit()

    def _on_phones_fader(self, db):
        if self._syncing:
            return
        st = getattr(self.win, "st", None)
        if not isinstance(st, dict):
            return
        cr = control_room.control_room(st)
        phones = cr.get("phones") or []
        if not phones:
            return
        key = strip_key("out", phones[0])
        old = get_strip_db(st, key)
        set_strip_db(st, key, db)
        self.phones_db_lbl.setText(f"{fmt_db(db)} dB")
        if hasattr(self.win, "out_moved"):
            self.win.out_moved(key, old, db)
        elif hasattr(self.win, "push_matrix"):
            self.win.push_matrix()
        self.control_changed.emit()

    def _on_cr_toggled(self, key, on):
        if self._syncing:
            return
        st = getattr(self.win, "st", None)
        if not isinstance(st, dict):
            return
        cr = control_room.control_room(st)
        if cr.get(key) != bool(on):
            control_room.toggle(st, key)
        if hasattr(self.win, "push_matrix"):
            self.win.push_matrix()
        self.sync_state()
        self.control_changed.emit()

    def _on_recall(self):
        if hasattr(self.win, "recall_main"):
            self.win.recall_main()
        self.sync_state()
        self.recall_requested.emit()

    def _on_fx(self):
        if not self._syncing:
            self.fx_requested.emit()

    def _on_matrix(self):
        if not self._syncing:
            self.matrix_requested.emit()

    def _on_settings(self):
        if not self._syncing:
            self.settings_requested.emit()

    def update_meters(self, main_peaks, phones_peaks=None, rms_main=None, rms_phones=None):
        """Update Main Out and optional Phones horizontal meters at 30 fps."""
        now = time.monotonic()
        dt = max(0.005, min(0.2, now - self._last_meter))
        self._last_meter = now
        if main_peaks is not None and len(main_peaks) >= 2:
            self.main_meter.push(
                [float(main_peaks[0]), float(main_peaks[1])],
                dt,
                rms=[float(rms_main[0]), float(rms_main[1])] if rms_main and len(rms_main) >= 2 else None,
                now=now,
            )
        if phones_peaks is not None and len(phones_peaks) >= 2 and self._phones_wrap.isVisible():
            self.phones_meter.push(
                [float(phones_peaks[0]), float(phones_peaks[1])],
                dt,
                rms=[float(rms_phones[0]), float(rms_phones[1])] if rms_phones and len(rms_phones) >= 2 else None,
                now=now,
            )

    def sync_state(self):
        """Sync Main Out level/mute, Control Room switches, Phones level, preset slot, and shortcuts."""
        self._syncing = True
        try:
            dev = getattr(self.win, "dev", None)
            st = getattr(self.win, "st", None)
            if not isinstance(st, dict):
                return
            cr = control_room.control_room(st)
            main_pair = cr["main"]
            has_main = main_pair != control_room.NO_PAIR and 0 <= main_pair < len(st.get("out", []))

            self.main_fader.setEnabled(has_main)
            self.mute_btn.setEnabled(has_main)
            self.recall_btn.setEnabled(has_main)
            if has_main:
                m_db = get_strip_db(st, strip_key("out", main_pair))
                self.main_fader.set_db(m_db)
                self.main_db_lbl.setText(f"{fmt_db(m_db)} dB")
                _set_checked_quiet(self.mute_btn, bool(st["out"][main_pair]["mute"]))
            else:
                self.main_fader.set_db(NEG_INF)
                self.main_db_lbl.setText("- dB")
                _set_checked_quiet(self.mute_btn, False)

            for key, btn in self.cr_btns.items():
                if key == "speaker_b":
                    btn.setEnabled(control_room.has_speaker_b(st))
                elif key in ("dim", "mono", "ext_in"):
                    btn.setEnabled(has_main)
                else:
                    btn.setEnabled(True)
                _set_checked_quiet(btn, bool(cr.get(key, False)))

            phones = cr.get("phones") or []
            has_phones = bool(phones and 0 <= phones[0] < len(st.get("out", [])))
            self._phones_wrap.setVisible(has_phones)
            if has_phones:
                p_pair = phones[0]
                p_db = get_strip_db(st, strip_key("out", p_pair))
                self.phones_fader.set_db(p_db)
                self.phones_db_lbl.setText(f"{fmt_db(p_db)} dB")
                if dev is not None:
                    p_lbl = (self.win.label("out", 2 * p_pair, True)
                             if hasattr(self.win, "label")
                             else dev.pair_label("out", 2 * p_pair, getattr(self.win, "mode", 1)))
                    self._phones_lbl.setText(p_lbl)

            slot = st.get("active_slot")
            self.preset_pill.setText(f"P{int(slot) + 1}" if isinstance(slot, int) and 0 <= slot < 8 else "-")

            has_fx = dev is not None and (dev.fx is not None or dev.key in UFX_INPUT_DEVICES)
            self.fx_btn.setVisible(has_fx)
            win_fx = getattr(self.win, "fx_btn", None)
            _set_checked_quiet(self.fx_btn, bool(win_fx.isChecked()) if win_fx is not None else False)

            tabs = getattr(self.win, "tabs", None)
            _set_checked_quiet(self.matrix_btn, bool(tabs.currentIndex() == 1) if tabs is not None else False)

            win_settings = getattr(self.win, "settings_btn", None)
            _set_checked_quiet(
                self.settings_btn,
                bool(win_settings.isChecked()) if win_settings is not None else False,
            )
        finally:
            self._syncing = False

    def refresh_theme(self):
        spec = theme.current()
        self._main_title.setStyleSheet(f"color:{spec.accent}")
        self.main_db_lbl.setStyleSheet(f"color:{spec.text}")
        self._phones_lbl.setStyleSheet(f"color:{spec.dim}")
        self.phones_db_lbl.setStyleSheet(f"color:{spec.soft}")
        self.preset_pill.setStyleSheet(
            f"background:{spec.well};color:{spec.accent};border:1px solid {accent_rgba(0.4)};"
            f"border-radius:{px(spec.radius_sm)}px"
        )
        for sep in self.findChildren(QFrame, "dockSep"):
            sep.setStyleSheet(f"background:{hex_rgba(spec.text, 0.12)}")
        self.main_meter.update()
        self.phones_meter.update()
        self.main_fader.update()
        self.phones_fader.update()
        self.update()
