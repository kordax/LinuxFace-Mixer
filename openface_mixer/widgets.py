"""Custom-painted mixer controls: meter, fader, pan knob, channel strip and strip row.

All sizes go through theme.px(), so the strips are laid out at the chosen UI scale.
All colours are read dynamically from theme.current() so switching themes updates every
control cleanly."""
import html
import math
import time

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QLinearGradient, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractButton, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QSizePolicy,
    QToolButton, QVBoxLayout, QWidget,
)

from . import theme
from .fx import FX_MIN_DB
from .model import (
    FADER_MAX_DB, FADER_MIN_DB, NEG_INF, db2pos, fmt_db, lin2db, parse_db, pos2db,
)
from .theme import (
    GROUP_COLOR, KIND_COLOR, MONO, MONO_STACK, MUTE, RED, SANS, SOLO, WARN,
    caption_html, font, icon_pixmap, px,
)
from .wheel import Wheel

QWIDGETSIZE_MAX = 16777215      # Qt's "no maximum size"


def _qcolor(color, alpha=255):
    """Build a QColor from a hex string or QColor with an optional 0..255 alpha."""
    col = QColor(color)
    if alpha != 255:
        col.setAlpha(alpha)
    return col


def _clear_layout_keep_widgets(layout):
    """Remove all items from a layout tree without deleting any child widgets."""
    while layout.count():
        item = layout.takeAt(0)
        sub = item.layout()
        if sub is not None:
            _clear_layout_keep_widgets(sub)
            sub.deleteLater()


def _replace_layout(widget, new_layout):
    """Swap widget's layout safely while keeping all child widgets alive."""
    old = widget.layout()
    if old is not None:
        _clear_layout_keep_widgets(old)
        QWidget().setLayout(old)
    widget.setLayout(new_layout)


class Meter(QWidget):
    """Peak bars with a hold line and clip lights. Where the device reports RMS the bar is lit
    up to the RMS level and dimmed above it, up to the peak, as TotalMix draws RMS inside the
    peak. The viewer's meter options (config.load_meter_prefs) are set on the class."""
    FLOOR_DB = -80.0
    hold_s = 1.5            # how long the hold line stays at a peak
    show_rms = True         # draw the RMS level where the device reports one
    over_count = 1          # full-scale samples in a row that light the clip light, where the
                            # device counts them (push's overs); elsewhere one sample does
    peak_changed = Signal(float)   # max peak (dBFS) since last reset
    _bar_cache = {}         # (theme_key, bar_w, height, dpr) -> QPixmap of lit gradient bar
    _seg_cache = {}         # (theme_key, width, height, step, dpr) -> QPixmap of segment overlay

    def __init__(self, channels=1, parent=None):
        super().__init__(parent)
        self.levels = [0.0] * channels
        self.rms = None                       # RMS levels, while the device reports them
        self.holds = [(0.0, 0.0)] * channels  # (level, time)
        self.clip = [False] * channels
        self.max_peak = 0.0
        self._shown_peak = None
        self.bar = px(4)                      # bar width; one pixel gap between bars
        self.horizontal = None
        self.setAttribute(Qt.WA_OpaquePaintEvent, True)
        self.set_horizontal(False)
        self.setToolTip("Click to reset peak / clip")

    @classmethod
    def _lit_bar_pixmap(cls, b, h, dpr):
        spec = theme.current()
        key = (spec.key, b, h, dpr)
        pm = cls._bar_cache.get(key)
        if pm is not None:
            return pm
        if len(cls._bar_cache) > 64:
            cls._bar_cache.clear()
        pw, ph = max(1, int(round(b * dpr))), max(1, int(round(h * dpr)))
        pm = QPixmap(pw, ph)
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        grad = QLinearGradient(0, 0, 0, h)
        grad.setColorAt(0.0, QColor(spec.meter_clip))
        grad.setColorAt(0.08, QColor(spec.meter_high))
        grad.setColorAt(0.28, QColor(spec.meter_mid))
        grad.setColorAt(1.0, QColor(spec.meter_low))
        p.fillRect(QRectF(0, 0, b, h), grad)
        p.end()
        cls._bar_cache[key] = pm
        return pm

    @classmethod
    def _seg_pixmap(cls, width, h, step, dpr):
        spec = theme.current()
        key = (spec.key, width, h, step, dpr)
        pm = cls._seg_cache.get(key)
        if pm is not None:
            return pm
        if len(cls._seg_cache) > 64:
            cls._seg_cache.clear()
        pw, ph = max(1, int(round(width * dpr))), max(1, int(round(h * dpr)))
        pm = QPixmap(pw, ph)
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setPen(QPen(_qcolor(spec.meter_bg, 125), 1))
        for y in range(h - step, 0, -step):
            p.drawLine(0, y, width, y)
        p.end()
        cls._seg_cache[key] = pm
        return pm

    def set_horizontal(self, on):
        """Upright beside the fader, or on its side under the name of a folded strip / blade."""
        on = bool(on)
        if on == self.horizontal:
            return
        self.horizontal = on
        across = (self.bar + 1) * len(self.levels) + 1
        self.setMinimumSize(0, 0)
        self.setMaximumSize(QWIDGETSIZE_MAX, QWIDGETSIZE_MAX)
        if on:
            self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            self.setFixedHeight(across)
        else:
            self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Preferred)
            self.setFixedWidth(across)
            self.setMinimumHeight(px(26))
        self.updateGeometry()
        self.update()

    def push(self, peaks, dt, rms=None, overs=None, *, now=None, fall=None, floor=None):
        """peaks (and rms, if the device reports it) are linear levels per channel, overs the
        full-scale samples in a row the device counted, if it counts them."""
        if now is None:
            now = time.monotonic()
        if fall is None:
            fall = 10 ** (-26.0 * dt / 20.0)  # 26 dB/s release
        if floor is None:
            floor = 10 ** (self.FLOOR_DB / 20.0)
        before = (self.levels[:], self.rms, [h[0] for h in self.holds], self.clip[:])
        for i, p in enumerate(peaks):
            v = max(p, self.levels[i] * fall)
            v = v if v >= floor else 0.0    # below the scale: drawn as empty anyway
            self.levels[i] = v
            if v >= self.holds[i][0] or now - self.holds[i][1] > self.hold_s:
                self.holds[i] = (v, now)
            if p >= 0.999 and (overs is None or self.over_count <= 1
                               or overs[i] >= self.over_count):
                self.clip[i] = True
            self.max_peak = max(self.max_peak, p)
        if rms is not None:
            old = self.rms or [0.0] * len(peaks)
            self.rms = [v if v >= floor else 0.0
                        for v in (max(r, o * fall) for r, o in zip(rms, old))]
        shown = round(lin2db(self.max_peak), 1) if self.max_peak > 1e-4 else None  # floor -80 dB
        if shown != self._shown_peak:
            self._shown_peak = shown
            self.peak_changed.emit(NEG_INF if shown is None else shown)
        # ~80 meters at 30 fps: repaint only the ones whose picture changed (silent ones don't)
        if (self.levels, self.rms, [h[0] for h in self.holds], self.clip) != before:
            self.update()

    def reset_peak(self):
        """Clear the clip LEDs, the peak readout and the hold line, as a click in TotalMix does.
        The next meter update shows whatever is playing now, so a channel only goes red again
        if it clips again."""
        self.clip = [False] * len(self.clip)
        self.holds = [(0.0, 0.0)] * len(self.holds)
        self.max_peak = 0.0
        self._shown_peak = None
        self.peak_changed.emit(NEG_INF)
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.reset_peak()
        else:
            super().mousePressEvent(e)

    def _frac(self, lin):
        db = lin2db(lin)
        if db == NEG_INF or db < self.FLOOR_DB:
            return 0.0
        # same shape as the fader scale so meter and fader read alike
        return db2pos(min(0.0, db)) / db2pos(0.0)

    def paintEvent(self, e):
        spec = theme.current()
        p = QPainter(self)
        width, height = self.width(), self.height()
        p.fillRect(0, 0, width, height, QColor(spec.panel))
        if self.horizontal:     # drawn upright and turned: the clip lights are at the right end
            p.translate(width, 0)
            p.rotate(90)
            width, height = height, width
        b = self.bar
        clip_h = px(3)
        top, h = clip_h + px(2), height - clip_h - px(4)
        if h <= 0 or b <= 0:
            return
        dpr = round(max(1.0, float(self.devicePixelRatioF())), 2)
        bar_pm = self._lit_bar_pixmap(b, h, dpr)
        meter_bg = QColor(spec.meter_bg)
        hold_col = QColor(spec.text)
        clip_on = QColor(spec.meter_clip)
        clip_off = _qcolor(spec.well, 185)
        rms = self.rms if self.show_rms else None
        for i, lv in enumerate(self.levels):
            x = 1 + i * (b + 1)
            p.fillRect(QRectF(x, top, b, h), meter_bg)
            fh = self._frac(lv) * h
            if fh > 0.0:
                if rms:                 # lit up to the RMS level, dimmed above it to the peak
                    y_off = h - fh
                    p.setOpacity(0.4)
                    p.drawPixmap(QRectF(x, top + y_off, b, fh), bar_pm,
                                 QRectF(0.0, y_off * dpr, b * dpr, fh * dpr))
                    p.setOpacity(1.0)
                    fh = min(fh, self._frac(rms[i]) * h)
                if fh > 0.0:
                    y_off = h - fh
                    p.drawPixmap(QRectF(x, top + y_off, b, fh), bar_pm,
                                 QRectF(0.0, y_off * dpr, b * dpr, fh * dpr))
            hf = self._frac(self.holds[i][0]) * h
            if hf > 0:
                p.fillRect(QRectF(x, top + h - hf, b, max(1.0, px(1.5))), hold_col)
            p.fillRect(QRectF(x, 0, b, clip_h), clip_on if self.clip[i] else clip_off)
        # cached faint segment lines for a hardware feel
        p.drawPixmap(0, top, self._seg_pixmap(width, h, max(1, px(3)), dpr))


class LevelEdit(QLineEdit):
    """A value typed in place, over a rect of parent (a strip's readouts, a matrix cell, a knob's
    value). Enter hands the text to on_enter, which returns False to keep typing (not a
    number); Esc or a click elsewhere leaves the value alone. Either key gives the keyboard
    back to owner."""

    def __init__(self, parent, rect, text, on_enter, owner=None):
        super().__init__(text, parent)
        self.on_enter, self.owner = on_enter, owner or parent
        self.setAlignment(Qt.AlignCenter)
        self.setContextMenuPolicy(Qt.PreventContextMenu)   # a right-click that opens it stops here
        spec = theme.current()
        self.setStyleSheet(
            f"background:{spec.well};color:{spec.text};"
            f"border:1px solid {spec.accent};"
            f"border-radius:{px(spec.radius_sm)}px;padding:0;"
            f"font-family:{MONO_STACK};font-size:{px(9)}px")
        self.setGeometry(rect)
        self.selectAll()
        self.show()
        self.setFocus()

    def event(self, e):
        # while typing, Esc belongs to the editor, not to a shortcut of the window
        if e.type() == QEvent.ShortcutOverride and e.key() == Qt.Key_Escape:
            e.accept()
            return True
        return super().event(e)

    def keyPressEvent(self, e):
        enter = e.key() in (Qt.Key_Return, Qt.Key_Enter)
        if enter and self.on_enter(self.text()) is False:
            self.selectAll()
        elif enter or e.key() == Qt.Key_Escape:
            self.owner.setFocus()
            self._end()
        else:
            super().keyPressEvent(e)

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        self._end()

    def _end(self):
        self.hide()
        self.deleteLater()


def parse_pan(text):
    """Parse a typed pan value ("C", "L32", "R64", "-32", "+16", "-0.5", "0") to [-1.0, 1.0]."""
    t = text.strip().lower().replace(",", ".").replace("−", "-")
    if not t:
        return None
    if t in ("c", "center", "centre"):
        return 0.0
    sign = None
    if t.startswith(("l", "<")):
        sign, t = -1.0, t[1:].strip()
    elif t.startswith("r"):
        sign, t = 1.0, t[1:].strip()
    elif t.endswith(">"):
        sign, t = 1.0, t[:-1].strip()
    try:
        val = float(t)
    except ValueError:
        return None
    if not math.isfinite(val):
        return None
    if sign is not None:
        if val < 0:
            return None
        v = sign * (val if (val <= 1.0 and "." in t) else val / 64.0)
    elif "." in t and abs(val) <= 1.0:
        v = val
    else:
        v = val / 64.0
    v = max(-1.0, min(1.0, v))
    return 0.0 if abs(v) < 1e-6 else round(v, 4)


class Fader(QWidget):
    changed = Signal(float)
    released = Signal()
    type_requested = Signal()      # Enter: type the level (the strip shows the editor)
    SCALE = (6, 0, -5, -10, -15, -20, -30, -40, -60)

    def __init__(self, parent=None, compact=False, min_db=FADER_MIN_DB, max_db=FADER_MAX_DB,
                 scale=None, min_is_off=False, horizontal=False):
        super().__init__(parent)
        self.compact = compact
        self.min_db = float(min_db)
        self.max_db = float(max_db)
        self.min_is_off = bool(min_is_off)
        self._scale = tuple(scale) if scale is not None else self.SCALE
        self._custom_range = (
            self.min_db != FADER_MIN_DB or self.max_db != FADER_MAX_DB or self.min_is_off)
        self._lo_pos = db2pos(self.min_db)
        self._hi_pos = db2pos(self.max_db)
        self.pos = self._db2pos(min(0.0, self.max_db))
        self.horizontal = None
        self._drag = None
        self._wheel = Wheel()
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)    # arrow keys move the fader that was clicked
        self.setToolTip("Drag, scroll or use the arrow keys · Ctrl / Shift = fine\n"
                        "Double-click, Alt-click or Home = 0 dB · End = -∞ · Enter = type a level")
        self.set_horizontal(horizontal)

    def set_horizontal(self, on):
        """Switch between vertical console fader and horizontal blade fader."""
        on = bool(on)
        if on == self.horizontal:
            return
        self.horizontal = on
        self.setMinimumSize(0, 0)
        self.setMaximumSize(QWIDGETSIZE_MAX, QWIDGETSIZE_MAX)
        if on:
            self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            self.setFixedHeight(px(22))
            self.setMinimumWidth(px(80))
            self.setMaximumWidth(QWIDGETSIZE_MAX)
        else:
            self.setMinimumHeight(px(26))
            self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
            self.setFixedWidth(px(24 if self.compact else 34))
        self.updateGeometry()
        self.update()

    def _db2pos(self, db):
        if db is None or db == NEG_INF:
            return 0.0
        if self.min_is_off:
            if db <= self.min_db:
                return 0.0
        elif db < self.min_db:
            return 0.0
        if db >= self.max_db:
            return 1.0
        if not self._custom_range:
            return db2pos(db)
        span = max(1e-9, self._hi_pos - self._lo_pos)
        return max(0.0, min(1.0, (db2pos(db) - self._lo_pos) / span))

    def _pos2db(self, p):
        if not self._custom_range:
            if p < 0.001:
                return NEG_INF
            db = pos2db(p)
            return NEG_INF if db == NEG_INF or db < self.min_db - 1e-6 else min(self.max_db, db)
        if p <= 0.0005:
            return NEG_INF
        raw_p = self._lo_pos + p * (self._hi_pos - self._lo_pos)
        db = pos2db(raw_p)
        if db == NEG_INF or (db <= self.min_db + 1e-6 if self.min_is_off else db < self.min_db - 1e-6):
            return NEG_INF
        return min(self.max_db, db)

    def db(self):
        return self._pos2db(self.pos)

    def set_db(self, db):
        p = self._db2pos(db)
        if p != self.pos:
            self.pos = p
            self.update()

    def is_dragging(self):
        return self._drag is not None

    def _track(self):
        if self.horizontal:
            return float(px(12)), float(self.width() - px(12))
        margin = min(px(12), max(px(7), int(self.height() * 0.22)))
        return float(margin), float(max(margin + 1, self.height() - margin))

    def _set_pos(self, p):
        p = max(0.0, min(1.0, p))
        if self._pos2db(p) == NEG_INF:
            p = 0.0
        if p != self.pos:
            self.pos = p
            self.update()
            self.changed.emit(self.db())

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            super().mousePressEvent(e)
            return
        if e.modifiers() & Qt.AltModifier:
            self._set_pos(self._db2pos(min(0.0, self.max_db)))
            return
        coord = e.position().x() if self.horizontal else e.position().y()
        self._drag = (coord, self.pos)

    def mouseMoveEvent(self, e):
        if self._drag is None:
            return
        scale = 0.15 if e.modifiers() & (Qt.ControlModifier | Qt.ShiftModifier) else 1.0
        if self.horizontal:
            left, right = self._track()
            dx = e.position().x() - self._drag[0]
            self._set_pos(self._drag[1] + dx / max(1.0, right - left) * scale)
        else:
            top, bot = self._track()
            dy = self._drag[0] - e.position().y()
            self._set_pos(self._drag[1] + dy / max(1.0, bot - top) * scale)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self._drag is not None:
            self._drag = None
            self.released.emit()
        else:
            super().mouseReleaseEvent(e)

    def dragged_from_off(self):
        """True during a drag that started at -∞."""
        return self._drag is not None and self._drag[1] == self._db2pos(NEG_INF)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._set_pos(self._db2pos(min(0.0, self.max_db)))
        else:
            super().mouseDoubleClickEvent(e)

    def wheelEvent(self, e):
        n = self._wheel.steps(e)
        if n:
            fine = bool(e.modifiers() & (Qt.ControlModifier | Qt.ShiftModifier))
            self.step(n * (0.5 if fine else 1.0))

    def keyPressEvent(self, e):
        fine = bool(e.modifiers() & (Qt.ControlModifier | Qt.ShiftModifier))
        delta = 0.5 if fine else 1.0
        steps = {Qt.Key_Up: delta, Qt.Key_Down: -delta,
                 Qt.Key_PageUp: 6.0, Qt.Key_PageDown: -6.0}
        if self.horizontal:
            steps[Qt.Key_Right] = delta
            steps[Qt.Key_Left] = -delta
        if e.key() in steps:
            self.step(steps[e.key()])
        elif e.key() == Qt.Key_Home:
            self._set_pos(self._db2pos(min(0.0, self.max_db)))
        elif e.key() == Qt.Key_End:
            self._set_pos(self._db2pos(NEG_INF))
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.type_requested.emit()
        else:
            super().keyPressEvent(e)

    def focusInEvent(self, e):
        super().focusInEvent(e)
        self.update()

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        self.update()

    def step(self, step):
        """Move by step dB (from -∞, a step up lands on the bottom of the scale)."""
        db = self.db()
        if db == NEG_INF:
            if step > 0:
                db = self.min_db + (abs(step) if self.min_is_off else 0.0)
            else:
                db = NEG_INF
        else:
            db = db + step
        self.move_to(db)

    def move_to(self, db):
        """Go to db, kept to the fader's range, as a drag there would (emits changed)."""
        if db is None or db == NEG_INF or (db <= self.min_db if self.min_is_off else db < self.min_db):
            clamped = NEG_INF
        else:
            clamped = min(self.max_db, db)
        self._set_pos(self._db2pos(clamped))

    def _paint_horizontal(self, p, spec):
        left, right = self._track()
        span = max(1.0, right - left)
        cy = self.height() / 2.0
        # subtle scale ticks along the track
        last_x = None
        for db in self._scale:
            tx = left + self._db2pos(db) * span
            if last_x is not None and abs(tx - last_x) < px(10) and db != 0:
                continue
            last_x = tx
            if db == 0:
                p.setPen(QPen(QColor(spec.text), 1))
                tick = px(5)
            else:
                p.setPen(QPen(_qcolor(spec.muted, 130), 1))
                tick = px(3)
            p.drawLine(QPointF(tx, cy - tick), QPointF(tx, cy + tick))
        # horizontal groove
        gh = px(3)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(spec.well))
        p.drawRoundedRect(
            QRectF(left - px(4), cy - gh / 2, span + px(8), gh), gh / 2, gh / 2)
        x = left + self.pos * span
        if self.pos > 0:
            p.setBrush(_qcolor(spec.accent, 95))
            p.drawRoundedRect(
                QRectF(left - px(4), cy - gh / 2, x - left + px(4), gh), gh / 2, gh / 2)
        # vertical machined cap
        cw, ch = px(18), px(16)
        cap = QRectF(x - cw / 2, cy - ch / 2, cw, ch)
        p.setBrush(QColor(0, 0, 0, 90))
        p.drawRoundedRect(cap.translated(0, px(1)), px(3), px(3))
        g = QLinearGradient(cap.topLeft(), cap.topRight())
        if self.isEnabled():
            g.setColorAt(0.0, QColor(spec.cap_top))
            g.setColorAt(0.5, QColor(spec.cap_mid))
            g.setColorAt(1.0, QColor(spec.cap_bot))
        else:
            g.setColorAt(0.0, QColor(spec.well))
            g.setColorAt(1.0, QColor(spec.bg))
        p.setBrush(g)
        p.setPen(QPen(_qcolor(spec.text, 36), 1))
        p.drawRoundedRect(cap, px(3), px(3))
        p.setPen(QPen(_qcolor(spec.text, 18), 1))
        for dx in (-px(5), px(5)):
            p.drawLine(QPointF(x + dx, cap.top() + px(3)), QPointF(x + dx, cap.bottom() - px(3)))
        p.setPen(QPen(QColor(spec.accent), max(1.0, px(1.5))))
        p.drawLine(QPointF(x, cap.top() + px(2)), QPointF(x, cap.bottom() - px(2)))
        if self.hasFocus():
            p.setPen(QPen(_qcolor(spec.accent, 210), 1))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(cap.adjusted(-px(2), -px(2), px(2), px(2)), px(4), px(4))

    def _paint_vertical(self, p, spec):
        top, bot = self._track()
        tx = px(7 if self.compact else 9)   # track centre
        # printed scale between fader and meter, as in Pro Tools
        p.setFont(font(SANS, 7 if self.compact else 8, QFont.Medium))
        last = None
        zero_col = QColor(spec.text)
        muted_col = QColor(spec.muted)
        for db in self._scale:
            y = bot - self._db2pos(db) * (bot - top)
            if last is not None and y - last < px(10) and db != 0:
                continue   # short fader: drop marks that would overlap
            last = y
            p.setPen(zero_col if db == 0 else muted_col)
            scale_x = tx + px(6 if self.compact else 9)
            scale_width = self.width() - scale_x if self.compact else px(15)
            p.drawText(QRectF(scale_x, y - px(6), scale_width, px(12)),
                       Qt.AlignRight | Qt.AlignVCenter,
                       str(abs(db)))
        # groove
        gw = px(3)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(spec.well))
        p.drawRoundedRect(QRectF(tx - gw / 2, top - px(4), gw, bot - top + px(8)), gw / 2, gw / 2)
        y = bot - self.pos * (bot - top)
        if self.pos > 0:
            p.setBrush(_qcolor(spec.accent, 95))
            p.drawRoundedRect(QRectF(tx - gw / 2, y, gw, bot - y + px(4)), gw / 2, gw / 2)
        # cap: machined surface with accent index line
        cw = px(10 if self.compact else 16)
        ch = min(px(24), max(px(13), int(self.height() * 0.40)))
        cap = QRectF(tx - cw / 2, y - ch / 2, cw, ch)
        p.setBrush(QColor(0, 0, 0, 90))
        p.drawRoundedRect(cap.translated(0, px(2)), px(3), px(3))
        g = QLinearGradient(cap.topLeft(), cap.bottomLeft())
        if self.isEnabled():
            g.setColorAt(0.0, QColor(spec.cap_top))
            g.setColorAt(0.5, QColor(spec.cap_mid))
            g.setColorAt(1.0, QColor(spec.cap_bot))
        else:
            g.setColorAt(0.0, QColor(spec.well))
            g.setColorAt(1.0, QColor(spec.bg))
        p.setBrush(g)
        p.setPen(QPen(_qcolor(spec.text, 36), 1))
        p.drawRoundedRect(cap, px(3), px(3))
        p.setPen(QPen(_qcolor(spec.text, 18), 1))
        for dy in (-px(7), -px(4), px(4), px(7)):
            p.drawLine(QPointF(cap.left() + px(4), y + dy), QPointF(cap.right() - px(4), y + dy))
        p.setPen(QPen(QColor(spec.accent), max(1.0, px(1.5))))
        p.drawLine(QPointF(cap.left() + px(2), y), QPointF(cap.right() - px(2), y))
        if self.hasFocus():       # the keys act on this fader
            p.setPen(QPen(_qcolor(spec.accent, 210), 1))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(cap.adjusted(-px(2), -px(2), px(2), px(2)), px(4), px(4))

    def paintEvent(self, e):
        spec = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.horizontal:
            self._paint_horizontal(p, spec)
        else:
            self._paint_vertical(p, spec)


class Knob(QWidget):
    """Small pan knob: dark dial, light pointer, accent arc from centre."""
    changed = Signal(float)
    text_changed = Signal(str)
    type_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.value = 0.0
        self.setFixedSize(px(26), px(26))
        self._drag = None
        self._wheel = Wheel()
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.set_value(0.0)

    def set_value(self, v):
        self.value = v
        self.setToolTip(f"Pan {self.text()} · drag, scroll or Left/Right (Ctrl/Shift: fine) · "
                        "double-click, Alt-click or Home: centre · Enter: type")
        self.text_changed.emit(self.text())
        self.update()

    def text(self):
        v = round(self.value * 64)
        return "C" if v == 0 else (f"L{-v}" if v < 0 else f"R{v}")

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            super().mousePressEvent(e)
            return
        if e.modifiers() & Qt.AltModifier:
            self.set_value(0.0)
            self.changed.emit(0.0)
            return
        self._drag = (e.position(), self.value)

    def mouseMoveEvent(self, e):
        if self._drag is None:
            return
        d = (e.position().x() - self._drag[0].x()) - (e.position().y() - self._drag[0].y())
        scale = 0.25 if e.modifiers() & (Qt.ControlModifier | Qt.ShiftModifier) else 1.0
        v = max(-1.0, min(1.0, self._drag[1] + d / px(80) * scale))
        if abs(v) < 0.02:
            v = 0.0
        if v != self.value:
            self.set_value(v)
            self.changed.emit(v)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag = None
        else:
            super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.set_value(0.0)
            self.changed.emit(0.0)
        else:
            super().mouseDoubleClickEvent(e)

    def wheelEvent(self, e):
        n = self._wheel.steps(e)
        if n:
            fine = bool(e.modifiers() & (Qt.ControlModifier | Qt.ShiftModifier))
            self.nudge(n, fine=fine)

    def keyPressEvent(self, e):
        fine = bool(e.modifiers() & (Qt.ControlModifier | Qt.ShiftModifier))
        if e.key() in (Qt.Key_Right, Qt.Key_Up):
            self.nudge(1, fine=fine)
        elif e.key() in (Qt.Key_Left, Qt.Key_Down):
            self.nudge(-1, fine=fine)
        elif e.key() == Qt.Key_Home:
            self.set_value(0.0)
            self.changed.emit(0.0)
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.type_requested.emit()
        else:
            super().keyPressEvent(e)

    def focusInEvent(self, e):
        super().focusInEvent(e)
        self.update()

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        self.update()

    def nudge(self, n, fine=False):
        step = 1 / 64 if fine else 1 / 32
        v = max(-1.0, min(1.0, self.value + n * step))
        if abs(v) < 1e-6:
            v = 0.0
        self.set_value(v)
        self.changed.emit(v)

    def paintEvent(self, e):
        spec = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QPointF(self.width() / 2, self.height() / 2)
        r = px(11)
        ring = QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r)
        p.setPen(QPen(QColor(spec.well), px(2), Qt.SolidLine, Qt.RoundCap))
        p.drawArc(ring, 225 * 16, -270 * 16)
        if self.value:
            p.setPen(QPen(QColor(spec.accent), px(2), Qt.SolidLine, Qt.RoundCap))
            p.drawArc(ring, 90 * 16, int(-self.value * 135 * 16))
        br = px(8)
        body = QRectF(c.x() - br, c.y() - br, 2 * br, 2 * br)
        g = QLinearGradient(body.topLeft(), body.bottomLeft())
        g.setColorAt(0, QColor(spec.knob_top))
        g.setColorAt(1, QColor(spec.knob_bot))
        p.setBrush(g)
        p.setPen(QPen(_qcolor(spec.accent, 210) if self.hasFocus() else _qcolor(spec.text, 40),
                      1))
        p.drawEllipse(body)
        a = math.radians(90 - self.value * 135)
        p.setPen(QPen(QColor(spec.text), px(2), Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(c.x() + px(3) * math.cos(a), c.y() - px(3) * math.sin(a)),
                   QPointF(c.x() + px(7) * math.cos(a), c.y() - px(7) * math.sin(a)))


def small_button_style(color=None, fg=None):
    """QSS for square strip buttons (S / M / Cue / ST / FX), built from active theme tokens."""
    spec = theme.current()
    col = color if color is not None else spec.accent
    ink = fg if fg is not None else spec.accent_ink
    r = px(spec.radius_sm)
    return (
        f"QToolButton{{background:{spec.well};color:{spec.dim};"
        f"border:1px solid {spec.hair};border-radius:{r}px}}"
        f"QToolButton:hover{{background:{spec.card};color:{spec.text};"
        f"border-color:{spec.hair_strong}}}"
        f"QToolButton:pressed{{background:{spec.panel}}}"
        f"QToolButton:focus{{border-color:{theme.accent_rgba(0.8)}}}"
        f"QToolButton:checked{{background:{col};color:{ink};border-color:{col}}}"
        f"QToolButton:checked:pressed{{background:{spec.text};color:{spec.accent_ink}}}"
        f"QToolButton:disabled{{color:{spec.muted};border-color:{spec.hair}}}")


def small_button(text, color=None, fg=None, tip="", width=26):
    """The square strip buttons (S / M / ST): quiet when off, filled with their colour when on."""
    b = QToolButton()
    b.setText(text)
    b.setCheckable(True)
    b.setFixedSize(QSize(px(width), px(20)))
    b.setToolTip(tip)
    b.setCursor(Qt.PointingHandCursor)
    b.setFont(font(SANS, 9, QFont.DemiBold))
    b.setStyleSheet(small_button_style(color, fg))
    return b


def fx_button_style(on, opened=False):
    """EQ / D: quiet when the effect is off, lit when it is on (they are not toggles: a click
    opens the panel, another closes it). opened: the panel is showing, so the button has a
    white edge."""
    spec = theme.current()
    r = px(spec.radius_sm)
    lit = (f"background:{spec.accent};color:{spec.accent_ink};border-color:{spec.accent};"
           if on else "")
    if opened:
        lit += "border-color:#f5f8fa;" + ("" if on else f"color:#f5f8fa;background:{spec.card};")
    return (f"QToolButton{{background:{spec.well};color:{spec.dim};border:1px solid "
            f"{spec.hair};border-radius:{r}px;{lit}}}"
            f"QToolButton:hover{{border-color:{spec.hair_strong};color:{spec.text}}}"
            f"QToolButton:focus{{border-color:{theme.accent_rgba(0.8)}}}")


def fx_button(text, tip):
    b = QToolButton()
    b.setText(text)
    b.setFixedSize(QSize(px(26), px(18)))
    b.setToolTip(f"{tip} - click to open or close (lit while on)")
    b.setCursor(Qt.PointingHandCursor)
    b.setFont(font(SANS, 9, QFont.DemiBold))
    return b


def label_style(col, sel):
    """Channel name tag: dark tag, light text, a bar in the channel's colour underneath; the
    selected submix flips to light surface with dark ink."""
    spec = theme.current()
    r = px(spec.radius_sm)
    base = (f"border:none;border-radius:{r}px;padding:0 {px(2)}px;"
            f"border-bottom:{px(2)}px solid {col.name()};")
    if sel:
        return base + f"background:{spec.text};color:{spec.accent_ink};"
    return base + f"background:{spec.well};color:{spec.text};"


def lcd_style(bg=None, fg=None):
    spec = theme.current()
    bg_val = bg if bg is not None else theme.hex_rgba(spec.well, 0.88)
    fg_val = fg if fg is not None else spec.soft
    return (f"background:{bg_val};color:{fg_val};border:1px solid {spec.hair};"
            f"border-radius:{px(spec.radius_sm)}px;"
            f"font-family:{MONO_STACK};font-size:{px(8)}px;padding:0")


def lcd_label(text=""):
    l = QLabel(text)
    l.setAlignment(Qt.AlignCenter)
    l.setFixedHeight(px(15))
    l.setMinimumWidth(0)
    l.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
    l.setStyleSheet(lcd_style())
    return l


class NameTag(QPushButton):
    """The strip's name tag; double-click renames the channel."""
    double_clicked = Signal()

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.double_clicked.emit()
        else:
            super().mouseDoubleClickEvent(e)


LEVEL_TIP = "Fader level (dB) · double-click to type a level"


class Strip(QFrame):
    """One mixer channel strip (mono or stereo), compact like a Pro Tools mix window strip:
    name tag, pan, solo/mute/stereo, fader with the scale beside its meter, and the level and
    peak readouts at the bottom. Supports switching to Horizontal Blade Mode.

    key identifies the strip in the model ("in:0", "play:2", "out:16"); see model.strip_key().
    """
    WIDTH = 68                           # wide enough for "AN 11/12" beside the settings button
    FX_WIDTH = WIDTH + 16                # with the FX send fader beside the meter
    FOLDED = 42                          # height of a folded strip: its name tag over its meter
    BLADE_HEIGHT = 46                    # height of a horizontal rack blade strip
    BLADE_MIN_WIDTH = 460
    clicked = Signal()
    flags_changed = Signal()             # folded: its solo, mute or clip mark changed
    rename_requested = Signal()
    context_requested = Signal(object)   # global QPoint, for the right-click menu
    settings_requested = Signal(object)  # global QPoint below the settings button
    eq_requested = Signal()              # the EQ button (TotalMix FX: Low Cut and EQ)
    dyn_requested = Signal()             # the D button (Dynamics and Auto Level)

    def __init__(self, key, title, channels, kind, show_pan=True, show_stereo=False,
                 show_solo=False, show_settings=False, standard=None, color=None, icon=None,
                 show_fx=False, show_cue=False, parent=None, name_badge=None):
        super().__init__(parent)
        self.key = key
        self.name = title                    # shown name (custom or standard), unshortened
        self.standard = standard or title    # the standard name, e.g. "AD1 3/4"
        self.kind = kind
        self.channels = channels
        self.group = 0
        self.color = QColor(color) if color else None   # the channel's own colour, if given
        self.icon = icon                                # icon name (theme.CHANNEL_ICONS) or None
        self._with_settings = bool(show_settings)
        self._show_pan = bool(show_pan)
        self._show_solo = bool(show_solo)
        self._show_cue = bool(show_cue)
        self._show_stereo = bool(show_stereo)
        self._show_fx = bool(show_fx)
        self._selected = False
        self.folded = False
        self.blade_mode = False
        self.clipped = False                 # the peak readout is red (until the meter is clicked)
        self._flags = None                   # (solo, mute, clipped) as a folded strip shows them
        self._peak_hot = False               # cached QSS state for peak readout
        self._settings_active = None         # cached QSS state for settings button
        self._fx_btn_state = {"eq": None, "dyn": None}
        self._icon_state = None
        self._strip_style_key = None
        self._put_away = []
        self.width_px = px(self.WIDTH)
        self.setObjectName("strip")

        spec = theme.current()

        self.title = NameTag(self)
        self.title.setFixedHeight(px(20))
        self.title.setFont(font(SANS, 10, QFont.DemiBold))
        self.title.setCursor(Qt.PointingHandCursor if kind == "out" else Qt.ArrowCursor)
        self.title.clicked.connect(self.clicked.emit)
        self.title.double_clicked.connect(self.rename_requested.emit)
        self.name_badge = None
        if name_badge:
            self.name_badge = QLabel(name_badge, self)
            self.name_badge.setAlignment(Qt.AlignCenter)
            self.name_badge.setFixedWidth(px(12))
            self.name_badge.setFont(font(SANS, 10, QFont.Bold))
            self.name_badge.setStyleSheet(f"color:{spec.accent}")

        # channel settings (TotalMix's wrench): phase, level, 48V, ... where the device has them
        self.settings_btn = QToolButton(self)
        self.settings_btn.setText("⚙")
        self.settings_btn.setFixedSize(QSize(px(14), px(20)))
        self.settings_btn.setCursor(Qt.PointingHandCursor)
        self.settings_btn.setToolTip("Channel settings")
        self.settings_btn.clicked.connect(lambda: self.settings_requested.emit(
            self.settings_btn.mapToGlobal(self.settings_btn.rect().bottomLeft())))
        self.set_settings_active(False)
        self.settings_btn.setVisible(self._with_settings)

        # pan knob with its value beside it, as Pro Tools shows "<64" / "64>"
        self.pan = Knob(self)
        self.pan_text = QLabel(self.pan.text(), self)
        self.pan_text.setFont(font(MONO, 8))
        self.pan_text.setStyleSheet(f"color:{spec.dim}")
        self.pan_text.setCursor(Qt.PointingHandCursor)
        self.pan_text.setToolTip("Pan position · double-click to type")
        self.pan.text_changed.connect(self.pan_text.setText)
        self.pan.type_requested.connect(self.type_pan)
        if not self._show_pan:
            self.pan.hide()
            self.pan_text.hide()

        w = 17 if self._show_solo else 26   # three buttons have to fit the strip width
        self.solo = small_button("S", SOLO.name(), spec.accent_ink, width=w,
                                 tip="Solo in the current submix (solo-in-place)")
        self.solo.setParent(self)
        self.solo.setVisible(self._show_solo)
        self.mute = small_button("M", MUTE.name(), spec.accent_ink, tip="Mute", width=w)
        self.mute.setParent(self)
        self._mute_style = self.mute.styleSheet()
        self._group_muted = 0
        # an output's Cue: its submix plays on Main Out (TotalMix's Cue)
        self.cue = small_button("Cue", WARN.name(), spec.accent_ink, width=w,
                                tip="Hear this output's submix on Main Out")
        self.cue.setParent(self)
        self.cue.setVisible(self._show_cue)
        self.stereo = small_button("ST", spec.text, spec.accent_ink,
                                   tip="Stereo-link this channel pair", width=w)
        self.stereo.setParent(self)
        self.stereo.setVisible(self._show_stereo)

        # TotalMix FX: EQ and D open the strip's effect panels and light while an effect is on
        self.eq_btn = fx_button("EQ", "Low Cut and EQ")
        self.eq_btn.setParent(self)
        self.eq_btn.clicked.connect(self.eq_requested.emit)
        self.dyn_btn = fx_button("D", "Dynamics and Auto Level")
        self.dyn_btn.setParent(self)
        self.dyn_btn.clicked.connect(self.dyn_requested.emit)
        if not self._show_fx:
            self.eq_btn.hide()
            self.dyn_btn.hide()
        self.set_fx_active(False, False)

        self.fader = Fader(self)
        self.fader.setContextMenuPolicy(Qt.CustomContextMenu)
        self.fader.customContextMenuRequested.connect(
            lambda pos: self.context_requested.emit(self.fader.mapToGlobal(pos)))
        self.meter = Meter(len(channels), self)

        self.value = lcd_label("0.0")
        self.value.setParent(self)
        self.value.setToolTip(LEVEL_TIP)
        self._limited = ""
        self.peak = lcd_label("-∞")
        self.peak.setParent(self)
        self.peak.setToolTip("Peak level (dBFS) · click to reset peak / clip")
        self.peak.setCursor(Qt.PointingHandCursor)

        self.destination = QToolButton(self)
        self.destination.setFont(font(SANS, 9))
        self.destination.setCursor(Qt.PointingHandCursor)
        self.destination.setToolTip("Choose the output this strip controls")
        self.destination.hide()
        self._destination = None
        self.fx_level_box = None

        self._mid = None
        self._rebuild_layout()

        self.fader.changed.connect(lambda db: self.value.setText(fmt_db(db)))
        self.fader.type_requested.connect(self.type_level)
        self.meter.peak_changed.connect(self._show_peak)
        for b in (self.solo, self.mute, self.cue):
            b.toggled.connect(lambda _on: self.show_flags())
        self._set_title()
        self.set_selected(False)

    def _is_blade_active(self):
        return self.blade_mode and not self.folded

    def _rebuild_fx_level_box(self):
        if self.fx_level_box is None:
            return
        if self._is_blade_active():
            lay = QHBoxLayout()
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(px(3))
            self.fx_fader.set_horizontal(True)
            self.fx_fader.setMinimumWidth(px(48))
            self.fx_fader.setMaximumWidth(px(72))
            lay.addWidget(self.fx_enable, 0, Qt.AlignVCenter)
            lay.addWidget(self.fx_fader, 0, Qt.AlignVCenter)
            _replace_layout(self.fx_level_box, lay)
        else:
            lay = QVBoxLayout()
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(px(2))
            self.fx_fader.set_horizontal(False)
            self.fx_fader.setFixedHeight(px(80))
            lay.addStretch()
            lay.addWidget(self.fx_enable, 0, Qt.AlignHCenter)
            lay.addWidget(self.fx_fader, 0, Qt.AlignHCenter)
            lay.addStretch()
            _replace_layout(self.fx_level_box, lay)

    def _rebuild_layout(self):
        """Build either the horizontal rack blade layout or the vertical console layout
        without destroying or recreating any child widgets."""
        if self._is_blade_active():
            self._build_blade_layout()
        else:
            self._build_vertical_layout()

    def _build_vertical_layout(self):
        self.setMinimumSize(0, 0)
        self.setMaximumSize(QWIDGETSIZE_MAX, QWIDGETSIZE_MAX)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Preferred)
        self.setFixedWidth(self.width_px)
        if self.folded:
            self.setMinimumHeight(px(self.FOLDED))
            self.setMaximumHeight(px(self.FOLDED))

        self.title.setMinimumWidth(0)
        self.title.setMaximumWidth(QWIDGETSIZE_MAX)
        self.title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.title.setFixedHeight(px(20))

        self.pan_text.setMinimumWidth(0)
        self.pan_text.setMaximumWidth(QWIDGETSIZE_MAX)
        self.pan_text.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)

        for lbl in (self.value, self.peak):
            lbl.setMinimumWidth(0)
            lbl.setMaximumWidth(QWIDGETSIZE_MAX)
            lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            lbl.setFixedHeight(px(15))

        self.destination.setMinimumWidth(0)
        self.destination.setMaximumWidth(QWIDGETSIZE_MAX)

        self.fader.set_horizontal(False)
        self.meter.set_horizontal(self.folded)
        sp_st = self.stereo.sizePolicy()
        sp_st.setRetainSizeWhenHidden(False)
        self.stereo.setSizePolicy(sp_st)
        if self.fx_level_box is not None:
            self._rebuild_fx_level_box()

        lay = QVBoxLayout()
        hm = 1 if theme.SCALE < 0.7 else px(3)
        lay.setContentsMargins(hm, px(4), hm, px(4))
        lay.setSpacing(px(3))

        title_row = QHBoxLayout()
        title_row.setSpacing(1)
        if self.name_badge is not None:
            title_row.addWidget(self.name_badge)
        title_row.addWidget(self.title, 1)
        title_row.addWidget(self.settings_btn)
        lay.addLayout(title_row)

        if self._show_pan:
            knob_row = QHBoxLayout()
            knob_row.setSpacing(px(2))
            knob_row.addStretch()
            knob_row.addWidget(self.pan)
            knob_row.addWidget(self.pan_text)
            knob_row.addStretch()
            lay.addLayout(knob_row)

        btns = QHBoxLayout()
        btns.setSpacing(px(2))
        btns.addStretch()
        btns.addWidget(self.solo)
        btns.addWidget(self.mute)
        btns.addWidget(self.cue)
        btns.addWidget(self.stereo)
        btns.addStretch()
        lay.addLayout(btns)

        if self._show_fx:
            fx_row = QHBoxLayout()
            fx_row.setSpacing(px(2))
            fx_row.addStretch()
            fx_row.addWidget(self.eq_btn)
            fx_row.addWidget(self.dyn_btn)
            fx_row.addStretch()
            lay.addLayout(fx_row)

        self._mid = mid = QHBoxLayout()
        mid.setSpacing(1)
        mid.setContentsMargins(0, 0, 0, 0)
        mid.addStretch()
        mid.addWidget(self.fader)
        mid.addWidget(self.meter)
        mid.addStretch()
        if self.fx_level_box is not None:
            mid.addWidget(self.fx_level_box)
        mid.setStretchFactor(self.meter, int(self.folded))
        lay.addLayout(mid, 1)

        readouts = QHBoxLayout()
        readouts.setSpacing(px(2))
        readouts.addWidget(self.value)
        readouts.addWidget(self.peak)
        lay.addLayout(readouts)

        lay.addWidget(self.destination)
        _replace_layout(self, lay)

    def _build_blade_layout(self):
        self.setMinimumSize(px(self.BLADE_MIN_WIDTH), px(self.BLADE_HEIGHT))
        self.setMaximumSize(QWIDGETSIZE_MAX, px(self.BLADE_HEIGHT))
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFixedHeight(px(self.BLADE_HEIGHT))

        self.title.setMinimumWidth(px(74))
        self.title.setMaximumWidth(px(116))
        self.title.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.title.setFixedHeight(px(22))

        self.pan_text.setFixedWidth(px(26))
        self.pan_text.setAlignment(Qt.AlignCenter)

        for lbl in (self.value, self.peak):
            lbl.setFixedWidth(px(40))
            lbl.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            lbl.setFixedHeight(px(16))

        self.destination.setMinimumWidth(0)
        self.destination.setMaximumWidth(px(88))

        self.fader.set_horizontal(True)
        self.meter.set_horizontal(True)
        self.meter.setMinimumWidth(px(56))
        sp_st = self.stereo.sizePolicy()
        sp_st.setRetainSizeWhenHidden(True)
        self.stereo.setSizePolicy(sp_st)
        if self.fx_level_box is not None:
            self._rebuild_fx_level_box()

        lay = QHBoxLayout()
        lay.setContentsMargins(px(8), px(4), px(8), px(4))
        lay.setSpacing(px(6))

        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(px(2))
        if self.name_badge is not None:
            title_row.addWidget(self.name_badge, 0, Qt.AlignVCenter)
        title_row.addWidget(self.title, 1, Qt.AlignVCenter)
        title_row.addWidget(self.settings_btn, 0, Qt.AlignVCenter)
        lay.addLayout(title_row)

        if self._show_fx:
            fx_row = QHBoxLayout()
            fx_row.setContentsMargins(0, 0, 0, 0)
            fx_row.setSpacing(px(2))
            fx_row.addWidget(self.eq_btn, 0, Qt.AlignVCenter)
            fx_row.addWidget(self.dyn_btn, 0, Qt.AlignVCenter)
            lay.addLayout(fx_row)

        btns = QHBoxLayout()
        btns.setContentsMargins(0, 0, 0, 0)
        btns.setSpacing(px(2))
        btns.addWidget(self.solo, 0, Qt.AlignVCenter)
        btns.addWidget(self.mute, 0, Qt.AlignVCenter)
        btns.addWidget(self.cue, 0, Qt.AlignVCenter)
        btns.addWidget(self.stereo, 0, Qt.AlignVCenter)
        lay.addLayout(btns)

        if self._show_pan:
            knob_row = QHBoxLayout()
            knob_row.setContentsMargins(0, 0, 0, 0)
            knob_row.setSpacing(px(2))
            knob_row.addWidget(self.pan, 0, Qt.AlignVCenter)
            knob_row.addWidget(self.pan_text, 0, Qt.AlignVCenter)
            lay.addLayout(knob_row)

        self._mid = mid = QHBoxLayout()
        mid.setContentsMargins(0, 0, 0, 0)
        mid.setSpacing(px(6))
        mid.addWidget(self.fader, 3, Qt.AlignVCenter)
        mid.addWidget(self.meter, 2, Qt.AlignVCenter)
        if self.fx_level_box is not None:
            mid.addWidget(self.fx_level_box, 0, Qt.AlignVCenter)
        lay.addLayout(mid, 1)

        readouts = QVBoxLayout()
        readouts.setContentsMargins(0, 0, 0, 0)
        readouts.setSpacing(px(2))
        readouts.addWidget(self.value)
        readouts.addWidget(self.peak)
        lay.addLayout(readouts)

        lay.addWidget(self.destination, 0, Qt.AlignVCenter)
        _replace_layout(self, lay)

    def set_blade_mode(self, on):
        """Toggle between horizontal rack blade layout and vertical console strip layout."""
        on = bool(on)
        if on == self.blade_mode:
            return
        self.blade_mode = on
        self._rebuild_layout()
        self._set_title()
        if self._destination is not None:
            name, _enabled = self._destination
            self.destination.setText(self.destination.fontMetrics().elidedText(
                name, Qt.ElideRight, self._dest_elide_width()))
        self.updateGeometry()
        self.update()

    def add_fx_level(self):
        spec = theme.current()
        self.width_px = px(self.FX_WIDTH)
        self.fx_level_box = QWidget(self)
        self.fx_enable = small_button("FX", spec.accent, spec.accent_ink, width=24,
                                      tip="Enable FX send / return")
        self.fx_enable.setParent(self.fx_level_box)
        self.fx_fader = Fader(self.fx_level_box, compact=True, min_db=FX_MIN_DB, max_db=0.0,
                              scale=(0, -5, -10, -20, -30, -40, -60), min_is_off=True)
        self.fx_fader.setToolTip("FX send / return level")
        self.fx_fader.type_requested.connect(self.type_fx_level)
        self._rebuild_fx_level_box()
        if not self._is_blade_active():
            self.setFixedWidth(self.width_px)
        self._mid.addWidget(self.fx_level_box, 0,
                            Qt.AlignVCenter if self._is_blade_active() else Qt.Alignment())
        if self.folded:
            self.fx_level_box.hide()
            self._put_away.append(self.fx_level_box)
        self._set_title()

    def _dest_elide_width(self):
        return px(80) if self._is_blade_active() else self.width_px - px(16)

    def set_destination(self, name, enabled):
        if self._destination == (name, enabled):
            return
        self._destination = (name, enabled)
        spec = theme.current()
        f = self.destination.font()
        f.setBold(enabled)
        self.destination.setFont(f)
        self.destination.setStyleSheet(f"QToolButton{{color:{spec.ok}}}" if enabled else "")
        self.destination.setText(self.destination.fontMetrics().elidedText(
            name, Qt.ElideRight, self._dest_elide_width()))
        self.destination.setToolTip(f"Output: {name} · choose destinations and routing")
        self.destination.setAccessibleName(f"{self.name} output: {name}")

    def type_fx_level(self):
        def enter(text):
            db = parse_db(text)
            if db is None:
                return False
            self.fx_fader.move_to(db)

        rect = QRect(self.fx_fader.mapTo(self, QPoint()), self.fx_fader.size())
        if rect.width() < px(52):
            rect.setLeft(max(0, rect.right() - px(52) + 1))
        LevelEdit(self, rect, fmt_db(self.fx_fader.db()), enter, self.fx_fader)

    def _set_title(self):
        """Shorten a long (custom) name to fit the tag beside its icon; the tooltip has it in
        full."""
        if self._is_blade_active():
            width = px(106)
        else:
            with_settings = self._with_settings and not self.folded
            width = self.width_px - px(10) - (px(15) if with_settings else 0)
            if self.name_badge is not None:
                width -= self.name_badge.width() + 1
        if self.icon:
            width -= px(16)
        # A name that doesn't fit is set a size smaller before it is shortened, so pair names
        # like "ADAT 13/14" stay whole.
        normal = font(SANS, 10, QFont.DemiBold)
        chosen = normal
        if QFontMetrics(normal).horizontalAdvance(self.name) > width:
            chosen = font(SANS, 9, QFont.DemiBold)
        if self.title.font() != chosen:
            self.title.setFont(chosen)
        self.title.setText(QFontMetrics(chosen).elidedText(self.name, Qt.ElideRight, width))
        name = self.name if self.name == self.standard else f"{self.name} ({self.standard})"
        action = ("Click to edit this output's submix · " if self.kind == "out" else
                  "Click to unfold the row · " if self.folded else "")
        self.title.setToolTip(f"{name}\n{action}Double-click to rename · right-click for more")
        # names for screen readers (Orca reads these through AT-SPI)
        self.title.setAccessibleName(self.name)
        self.fader.setAccessibleName(f"{self.name} fader")
        self.pan.setAccessibleName(f"{self.name} pan")
        self.solo.setAccessibleName(f"Solo {self.name}")
        self.mute.setAccessibleName(f"Mute {self.name}")
        self.cue.setAccessibleName(f"Cue {self.name}")
        self.stereo.setAccessibleName(f"Stereo-link {self.name}")
        self.settings_btn.setAccessibleName(f"{self.name} settings")
        self.eq_btn.setAccessibleName(f"{self.name} EQ")
        self.dyn_btn.setAccessibleName(f"{self.name} dynamics")

    def _show_peak(self, db):
        self.peak.setText(fmt_db(db) if db != NEG_INF else "-∞")
        hot = db != NEG_INF and db >= -0.05
        if hot != self._peak_hot:
            self._peak_hot = hot
            spec = theme.current()
            self.peak.setStyleSheet(lcd_style(spec.danger, "#ffffff") if hot else lcd_style())
        if hot != self.clipped:
            self.clipped = hot
            self.show_flags()

    def set_folded(self, on):
        """Folded (see Row), the strip is its name tag over its meter laid on its side; the
        controls are put away."""
        on = bool(on)
        if on == self.folded:
            return
        self.folded = on
        if on:
            for edit in self.findChildren(LevelEdit):   # a level being typed: left as it was
                edit._end()
            self._put_away = [w for w in (
                self.settings_btn, self.pan, self.pan_text, self.solo, self.mute, self.cue,
                self.stereo, self.eq_btn, self.dyn_btn, self.fader, self.value, self.peak,
                self.destination, self.fx_level_box)
                if w is not None and not w.isHidden()]
        for w in self._put_away:
            w.setVisible(not on)
        if self.blade_mode:
            self._rebuild_layout()
        else:
            self.meter.set_horizontal(on)
            self._mid.setStretchFactor(self.meter, int(on))
            self.setMinimumHeight(px(self.FOLDED) if on else 0)
            self.setMaximumHeight(px(self.FOLDED) if on else QWIDGETSIZE_MAX)
        self.title.setCursor(Qt.PointingHandCursor if on or self.kind == "out"
                             else Qt.ArrowCursor)
        self._set_title()
        if self._destination is not None:
            name, _enabled = self._destination
            self.destination.setText(self.destination.fontMetrics().elidedText(
                name, Qt.ElideRight, self._dest_elide_width()))
        self._flags = None
        self.show_flags()
        if not on:
            self.set_selected(self._selected)

    def show_flags(self):
        """A folded strip shows solo or clipping in red, cue in amber and mute by a dimmed name."""
        flags = (self.solo.isChecked() or self.cue.isChecked(), self.mute.isChecked(),
                 self.clipped)
        if self.folded and flags != self._flags:
            self._flags = flags
            self.set_selected(self._selected)
            self.flags_changed.emit()

    def set_group_muted(self, group):
        """Outline the mute button while mute group group (0: none) silences this channel in
        the submix being edited."""
        if group == self._group_muted:
            return
        self._group_muted = group
        self.mute.setStyleSheet(self._mute_style + (
            f"QToolButton:!checked{{border-color:{MUTE.name()};color:{MUTE.name()}}}" if group else ""))
        self.mute.setToolTip(f"Mute · muted in this submix by mute group {group}" if group
                             else "Mute")

    def set_settings_active(self, on):
        """Light the settings button while a channel setting (phase, 48V, ...) is on."""
        on = bool(on)
        if on == self._settings_active:
            return
        self._settings_active = on
        spec = theme.current()
        self.settings_btn.setStyleSheet(
            f"QToolButton{{background:{spec.well};border:1px solid {spec.hair};"
            f"border-radius:{px(spec.radius_sm)}px;font-size:{px(10)}px;"
            f"color:{spec.danger if on else spec.dim}}}"
            f"QToolButton:hover{{background:{spec.card};color:{spec.text}}}")

    def set_fx_active(self, eq, dyn, opened=()):
        """Light EQ and D while their effect is on. opened: those of "eq" and "dyn" whose panel
        is showing."""
        for which, b, on in (("eq", self.eq_btn, bool(eq)), ("dyn", self.dyn_btn, bool(dyn))):
            state = (on, which in opened)
            if state == self._fx_btn_state[which]:
                continue
            self._fx_btn_state[which] = state
            b.setProperty("on", on)
            b.setStyleSheet(fx_button_style(on, state[1]))

    def set_fader(self, db):
        self.fader.set_db(db)
        text = fmt_db(db)
        if text != self.value.text():
            self.value.setText(text)

    def mousePressEvent(self, e):
        # the peak readout is a plain label, so its clicks land here: reset like the meter does
        if (e.button() == Qt.LeftButton and self.peak.isVisible()
                and self.peak.geometry().contains(e.position().toPoint())):
            self.meter.reset_peak()
        else:
            super().mousePressEvent(e)

    def set_limited(self, why):
        """Mark the level readout, as a clipped peak, while the hardware can't play the level
        the fader shows (why: the tooltip saying so, "" when it can)."""
        if why != self._limited:
            self._limited = why
            spec = theme.current()
            self.value.setStyleSheet(lcd_style(spec.danger, "#ffffff") if why else lcd_style())
            self.value.setToolTip(why or LEVEL_TIP)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            pos = e.position().toPoint()
            if self.value.isVisible() and self.value.geometry().contains(pos):
                self.type_level()
                return
            if self.pan_text.isVisible() and self.pan_text.geometry().contains(pos):
                self.type_pan()
                return
        super().mouseDoubleClickEvent(e)

    def type_level(self):
        """Type the fader's level over the readouts; it is applied as a drag to it would be."""
        def enter(text):
            db = parse_db(text)
            if db is None:
                return False
            self.fader.move_to(db)

        rect = self.value.geometry() | self.peak.geometry()
        if rect.width() < px(52):
            rect.setLeft(max(0, rect.right() - px(52) + 1))
        LevelEdit(self, rect, self.value.text(), enter, self.fader)

    def type_pan(self):
        """Type the pan value over the pan knob and readout."""
        if not self.pan.isVisible():
            return

        def enter(text):
            v = parse_pan(text)
            if v is None:
                return False
            self.pan.set_value(v)
            self.pan.changed.emit(v)

        rect = self.pan.geometry() | self.pan_text.geometry()
        rect.setWidth(max(rect.width(), px(54)))
        LevelEdit(self, rect, self.pan.text(), enter, self.pan)

    def contextMenuEvent(self, e):
        self.context_requested.emit(e.globalPos())

    def set_group(self, group):
        group = group or 0
        if group == self.group:
            return
        self.group = group
        self.setToolTip(f"Fader group {self.group} (hold Shift to move this fader alone)"
                        if self.group else "")
        self.set_selected(self._selected)

    def set_color(self, color):
        """color: a QColor / "#rrggbb", or None for the row's default colour."""
        new = QColor(color) if color else None
        if new == self.color:
            return
        self.color = new
        self.set_selected(self._selected)

    def set_icon(self, icon):
        """icon: a name from theme.CHANNEL_ICONS, or None."""
        if icon == self.icon:
            return
        self.icon = icon
        self._set_title()
        self.set_selected(self._selected)

    def _apply_icon(self, sel):
        spec = theme.current()
        size = px(13)
        dpr = self.devicePixelRatioF()
        pm = (icon_pixmap(self.icon, spec.accent_ink if sel else spec.text, size, dpr=dpr)
              if self.icon else None)
        self.title.setIcon(QIcon(pm) if pm else QIcon())
        self.title.setIconSize(QSize(size, size))

    def tag_color(self):
        return self.color or KIND_COLOR[self.kind]

    def set_selected(self, sel):
        sel = bool(sel)
        self._selected = sel
        spec = theme.current()
        col = self.tag_color()
        icon_key = (spec.key, self.icon, sel)
        if icon_key != self._icon_state:
            self._icon_state = icon_key
            self._apply_icon(sel)
        fold_flags = ((self.clipped, self.solo.isChecked(), self.cue.isChecked(),
                       self.mute.isChecked()) if self.folded else None)
        style_key = (spec.key, sel, col.name(), self.group, self.folded, fold_flags)
        if style_key == self._strip_style_key:
            return
        self._strip_style_key = style_key
        # ink panel with a hairline edge; selected strip gets an accent edge
        border = theme.accent_rgba(0.65) if sel else spec.hair
        top_border = (f"border-top:{px(2)}px solid {GROUP_COLOR[self.group].name()};"
                      if self.group else "")
        tag = label_style(col, sel)
        if self.folded:
            if self.clipped or self.solo.isChecked() or self.cue.isChecked():
                border = (spec.danger if self.clipped else
                          spec.solo if self.solo.isChecked() else spec.warn)
            if self.mute.isChecked() and not sel:
                tag += f"color:{spec.muted};"
        self.setStyleSheet(
            f"QFrame#strip{{background:qlineargradient(y1:0,y2:1,stop:0 {spec.ink},"
            f"stop:0.7 {spec.ink_deep});border:1px solid {border};{top_border}"
            f"border-radius:{px(spec.radius_md)}px}}"
            f"QPushButton{{{tag}}}")

    def refresh_theme(self):
        """Re-apply active theme tokens to all sub-controls and repaint custom widgets."""
        spec = theme.current()
        peak_hot = bool(self._peak_hot)
        settings_active = bool(self._settings_active)
        fx_states = dict(self._fx_btn_state)

        self._strip_style_key = None
        self._peak_hot = None
        self._settings_active = None
        self._fx_btn_state = {"eq": None, "dyn": None}
        self._icon_state = None

        self.solo.setStyleSheet(small_button_style(SOLO.name(), spec.accent_ink))
        self._mute_style = small_button_style(MUTE.name(), spec.accent_ink)
        group_muted = self._group_muted
        self._group_muted = -1
        self.set_group_muted(group_muted)
        self.cue.setStyleSheet(small_button_style(WARN.name(), spec.accent_ink))
        self.stereo.setStyleSheet(small_button_style(spec.text, spec.accent_ink))
        if self.fx_level_box is not None:
            self.fx_enable.setStyleSheet(small_button_style(spec.accent, spec.accent_ink))
            self.fx_fader.update()

        self.set_settings_active(settings_active)
        eq_state = fx_states.get("eq") or (False, False)
        dyn_state = fx_states.get("dyn") or (False, False)
        opened = tuple(k for k, st in (("eq", eq_state), ("dyn", dyn_state)) if st[1])
        self.set_fx_active(eq_state[0], dyn_state[0], opened=opened)

        self.pan_text.setStyleSheet(f"color:{spec.dim}")
        if self.name_badge is not None:
            self.name_badge.setStyleSheet(f"color:{spec.accent}")
        self.value.setStyleSheet(
            lcd_style(spec.danger, "#ffffff") if self._limited else lcd_style())
        self._peak_hot = peak_hot
        self.peak.setStyleSheet(
            lcd_style(spec.danger, "#ffffff") if peak_hot else lcd_style())
        if self._destination is not None:
            name, enabled = self._destination
            self._destination = None
            self.set_destination(name, enabled)
        self._set_title()
        self.set_selected(self._selected)
        self.title.update()
        self.fader.update()
        self.meter.update()
        self.pan.update()
        self.update()


class RowTitle(QAbstractButton):
    """A row's title, and the button that folds the row (checked) or unfolds it: a mark that
    points down while the row is open and right while it is folded, a short bar in the row's
    colour and the title in tracked caps. Space and Enter work as a click."""

    def __init__(self, title, color, parent=None):
        super().__init__(parent)
        self.color = color
        self.setText(title.upper())
        f = font(SANS, 9, QFont.DemiBold)
        f.setLetterSpacing(QFont.AbsoluteSpacing, px(2.4))
        self.setFont(f)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover)          # repaint when the pointer comes and goes
        self.setAccessibleName(title)
        self.setToolTip("Fold or unfold this row (Space or Enter)")
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def sizeHint(self):
        return QSize(px(28) + self.fontMetrics().horizontalAdvance(self.text()), px(16))

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.click()
        else:
            super().keyPressEvent(e)

    def paintEvent(self, e):
        spec = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        y = self.height() / 2
        fg = QColor(spec.text) if self.underMouse() else QColor(spec.dim)
        p.setPen(QPen(fg, max(1.0, px(1.5)),
                      Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        x, a, b = px(6), px(3), px(1.5)         # the mark's centre, half its span and depth
        p.drawPolyline(
            [QPointF(x - b, y - a), QPointF(x + b, y), QPointF(x - b, y + a)] if self.isChecked()
            else [QPointF(x - a, y - b), QPointF(x, y + b), QPointF(x + a, y - b)])
        p.setPen(Qt.NoPen)
        p.setBrush(self.color)
        p.drawRoundedRect(QRectF(px(14), y - px(5), px(3), px(10)), px(1), px(1))
        p.setPen(fg)
        p.drawText(QRectF(px(25), 0, self.width(), self.height()), Qt.AlignVCenter, self.text())
        if self.hasFocus():
            p.setPen(QPen(_qcolor(spec.accent, 210), 1))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), px(3), px(3))


class Row(QWidget):
    """One row of strips under its title. A click on the title folds the row to its strips'
    names and meters, so the other rows get its height; another click unfolds it. Supports
    switching between horizontal strip rows and stacked Horizontal Blade Mode.

    An effects panel can be docked in the row, right of its strip: the strips after it move
    right and the row scrolls. A panel is a widget with a closed signal that deletes itself
    when it is closed (fx_panels.FxPanel)."""
    fold_changed = Signal()

    def __init__(self, kind, title, subtitle, color, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(px(4))
        self.kind = kind
        self.title = title
        self.folded = False
        self.blade_mode = False
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(px(8))
        self.fold_btn = RowTitle(title, color)
        self.fold_btn.toggled.connect(self.set_folded)
        head.addWidget(self.fold_btn)
        self.head = QLabel()                  # the hint beside the title
        self.head.setTextFormat(Qt.RichText)
        # cut off at the row's end when it is long: names never widen the window
        self.head.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.set_subtitle(subtitle)
        head.addWidget(self.head, 1)
        self.head_row = head                  # the window may add controls at its end
        lay.addLayout(head)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.content_row = QHBoxLayout()
        self.content_row.setContentsMargins(0, 0, 0, 0)
        self.content_row.setSpacing(px(4))
        self.content_row.addWidget(self.scroll, 1)
        lay.addLayout(self.content_row, 1)
        self.strips = []
        self.docks = {}             # docked panel -> key of the strip it is right of, or None
        self._stretch()

    def _use_vertical_stack(self):
        return self.blade_mode and not self.folded

    def _apply_scroll_policies(self):
        if self._use_vertical_stack():
            self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
            self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        else:
            self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)

    def set_subtitle(self, text):
        self._subtitle = text
        self._show_head()

    def _show_head(self):
        """The hint beside the title. A folded row names the strips in it that are soloed or
        have clipped, which may be scrolled out of view."""
        spec = theme.current()
        text = self._subtitle
        if self.folded:
            if self.kind != "out":
                text = "folded · click a name to unfold" if self.strips else "folded"
            for word, color, strips in (
                    ("Solo", SOLO, [s for s in self.strips if s.solo.isChecked()]),
                    ("Cue", WARN, [s for s in self.strips if s.cue.isChecked()]),
                    ("Clip", RED, [s for s in self.strips if s.clipped])):
                if strips:
                    names = ", ".join(html.escape(s.title.text()) for s in strips[:3])
                    more = f" +{len(strips) - 3}" if len(strips) > 3 else ""
                    text += (f"{'&nbsp;' * 5}{caption_html('■ ' + word, color)}&nbsp;"
                             f"<span style='color:{spec.text}'>{names}{more}</span>")
        self.head.setText(f"<span style='color:{spec.muted};font-size:{px(10)}px'>{text}</span>")

    def set_folded(self, on):
        on = bool(on)
        if on == self.folded:
            return
        self.folded = on
        self.fold_btn.setChecked(on)
        for panel in list(self.docks):      # a folded row has no room for a panel
            panel.close()
        for s in self.strips:
            s.set_folded(on)
        if self.blade_mode:
            self._apply_scroll_policies()
            self._rebuild_container(preserve_scroll=False)
        self._stretch()
        self._fit()
        self._show_head()
        self.fold_changed.emit()

    def set_blade_mode(self, on):
        """Switch between stacked Horizontal Blade Mode and horizontal vertical-strip layout."""
        on = bool(on)
        if on == self.blade_mode:
            return
        self.blade_mode = on
        self._apply_scroll_policies()
        for s in self.strips:
            s.set_blade_mode(on)
        self._rebuild_container(preserve_scroll=False)
        self._fit()

    def _stretch(self):
        """Open rows share the height that folded ones leave; inputs carry an extra control
        row (both pan and FX buttons) plus more channels, so give them a slight edge."""
        policy = QSizePolicy(QSizePolicy.Preferred,
                             QSizePolicy.Fixed if self.folded else QSizePolicy.Preferred)
        weight = 12 if self.kind == "in" else 10
        policy.setVerticalStretch(0 if self.folded else weight)
        self.setSizePolicy(policy)

    def _fit(self):
        """A folded row is as high as its folded strips, plus the scroll bar when they don't
        all fit."""
        if not self.folded:
            self.scroll.setMinimumHeight(0)
            self.scroll.setMaximumHeight(QWIDGETSIZE_MAX)
            return
        bar = self.scroll.horizontalScrollBar().sizeHint().height()
        inner = self.scroll.widget()
        wide = inner is not None and inner.sizeHint().width() > self.scroll.width()
        self.scroll.setFixedHeight(px(Strip.FOLDED) + (bar if wide else 0))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def dock(self, panel, key=None, first=False):
        """Put a panel in the row: right of the strip with that key, after the panels that are
        there (first: before them), or at the end of the row without a key. The row scrolls
        to show the panel and its strip."""
        # kept in the order they stand in, for set_strips() to put them back
        self.docks = {panel: key, **self.docks} if first else {**self.docks, panel: key}
        panel.closed.connect(lambda: self.docks.pop(panel, None))
        self._place(panel, first)
        panel.show()
        QTimer.singleShot(0, lambda: self.reveal(panel))    # once the row is laid out again

    def _place(self, panel, first=False):
        inner = self.scroll.widget()
        if inner is None:
            return
        lay = inner.layout()
        strip = next((s for s in self.strips if s.key == self.docks[panel]), None)
        if strip is None:
            at = max(0, lay.count() - 1)                    # before the stretch
        else:
            at = lay.indexOf(strip) + 1
            while (not first and at < lay.count()
                   and lay.itemAt(at).widget() is not None
                   and self.docks.get(lay.itemAt(at).widget()) == strip.key):
                at += 1
        lay.insertWidget(at, panel)

    def reveal(self, panel):
        """Scroll as far as it takes to show the panel and, before all, its strip (a panel
        without one: its leading edge)."""
        if panel not in self.docks:
            return
        first = next((s for s in self.strips if s.key == self.docks[panel]), panel)
        if self._use_vertical_stack():
            bar = self.scroll.verticalScrollBar()
            end = panel.y() + panel.height() + px(4) - self.scroll.viewport().height()
            bar.setValue(max(0, min(first.y() - px(4), max(bar.value(), end))))
        else:
            bar = self.scroll.horizontalScrollBar()
            end = panel.x() + panel.width() + px(4) - self.scroll.viewport().width()
            bar.setValue(min(first.x() - px(4), max(bar.value(), end)))

    def _rebuild_container(self, preserve_scroll=False):
        """Build the scroll area's inner container (QVBoxLayout in blade mode, QHBoxLayout
        otherwise) without destroying live strips or docked panels."""
        for panel in self.docks:            # the panels outlive the strips' container
            panel.setParent(self)
        for s in self.strips:               # live strips outlive container layout swaps
            s.setParent(self)
        vertical = self._use_vertical_stack()
        inner = QWidget()
        lay = QVBoxLayout(inner) if vertical else QHBoxLayout(inner)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(px(4))
        for s in self.strips:
            lay.addWidget(s)
        if not self.strips:                 # every channel of the row is hidden
            empty = QLabel(f"No {self.title.lower()} shown. Right-click here to show hidden "
                           "channels, or turn groups back on under Settings > Display.")
            empty.setObjectName("empty")
            empty.setAttribute(Qt.WA_TransparentForMouseEvents)   # right-click reaches the page
            lay.addSpacing(px(14))
            lay.addWidget(empty)
        lay.addStretch()
        bar = self.scroll.verticalScrollBar() if vertical else self.scroll.horizontalScrollBar()
        at = bar.value() if preserve_scroll else 0
        old = self.scroll.takeWidget()
        if old:
            old.deleteLater()
        self.scroll.setWidget(inner)
        keys = {s.key for s in self.strips} | {None}
        for panel, key in list(self.docks.items()):
            if key in keys:
                self._place(panel)
                panel.show()
            else:                           # its strip is gone
                panel.close()
        inner.adjustSize()                  # so the row can go back to where it was scrolled to
        if preserve_scroll:
            bar.setValue(at)

    def set_strips(self, strips):
        for s in strips:
            s.set_blade_mode(self.blade_mode)
            s.set_folded(self.folded)
            s.flags_changed.connect(self._show_head)
            if self.kind != "out":          # (an output's name selects its submix)
                s.clicked.connect(lambda: self.set_folded(False))
        self.strips = list(strips)
        self._apply_scroll_policies()
        self._rebuild_container(preserve_scroll=True)
        self._fit()
        self._show_head()

    def refresh_theme(self):
        """Re-apply active theme tokens to every strip and header control in the row."""
        for s in self.strips:
            s.refresh_theme()
        self._show_head()
        self.fold_btn.update()
        self.update()
