"""Qt 6.12 QCanvasPainter RHI custom QML items with seamless QPainter offscreen fallback.

Registers 7 custom QML types under URI "LinuxFace.Gpu" version 1.0:
  - GpuMeterBar
  - GpuAnalogVuMeter
  - GpuUcx2Oled
  - GpuRotaryDial
  - GpuJackSocket
  - GpuCurveGraph
  - GpuDigiCheckAnalyzer

When gpu.can_use_canvas_painter() is True (real X11/Wayland display with QtCanvasPainter
and GPU acceleration enabled), types subclass QCanvasPainterItem and render natively
through Qt 6.12 RHI / OpenGL. Otherwise (offscreen tests, headless screenshot captures,
or GPU disabled), matching QQuickPaintedItem subclasses expose the exact same QML
properties, signals, and slots using the same shared drawing code.
"""
import math
import time
import weakref

from PySide6.QtCore import QPointF, QRectF, Qt, Property, Signal, Slot
from PySide6.QtGui import (
    QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen,
    QPolygonF, QRadialGradient,
)

from . import fx, gpu, theme

try:
    from shiboken6 import isValid as _shiboken_is_valid
except ImportError:
    _shiboken_is_valid = None

try:
    from PySide6.QtCanvasPainter import (
        QCanvasLinearGradient,
        QCanvasPainter,
        QCanvasPainterItem,
        QCanvasPainterItemRenderer,
        QCanvasRadialGradient,
    )
    _HAS_CP = True
except ImportError:
    QCanvasLinearGradient = None
    QCanvasPainter = None
    QCanvasPainterItem = None
    QCanvasPainterItemRenderer = None
    QCanvasRadialGradient = None
    _HAS_CP = False

try:
    from PySide6.QtQml import qmlRegisterType
    from PySide6.QtQuick import QQuickPaintedItem
    _HAS_QML = True
except ImportError:
    qmlRegisterType = None
    QQuickPaintedItem = None
    _HAS_QML = False

QML_URI = "LinuxFace.Gpu"
QML_MAJOR = 1
QML_MINOR = 0

METER_FLOOR_DB = -80.0
HOLD_SECONDS = 1.5

_REGISTERED_BACKEND = None
_LIVE_ITEMS = weakref.WeakSet()
_ACTIVE_BRIDGE = None
_ACTIVE_STORE = None
_BRIDGE_DETACH = None
_BRIDGE_GUARD_RESTORE = None
_LAST_FRAME = None
_REGISTERED_TYPES = {}
_FONT_CACHE = {}
_FONT_CACHE_MAX = 128
_NORM_STOPS_CACHE = {}
_NORM_STOPS_CACHE_MAX = 128
_QT_GRAD_CACHE = {}
_QT_GRAD_CACHE_MAX = 128
_VU_GEOM_CACHE = {}
_VU_GEOM_CACHE_MAX = 64


# ================================================================== color & math helpers
def _qc(value, alpha=None):
    """Parse a hex string or QColor safely, optionally overriding alpha (0..255 or 0..1)."""
    if isinstance(value, QColor):
        c = QColor(value)
    elif value:
        c = QColor(str(value))
        if not c.isValid():
            c = QColor("#888888")
    else:
        c = QColor("#000000")
    if alpha is not None:
        if isinstance(alpha, float) and alpha <= 1.0:
            c.setAlphaF(max(0.0, min(1.0, alpha)))
        else:
            c.setAlpha(max(0, min(255, int(alpha))))
    return c


def _mix_color(c0, c1, t):
    """Linearly interpolate two QColors."""
    t = max(0.0, min(1.0, float(t)))
    return QColor(
        round(c0.red() + (c1.red() - c0.red()) * t),
        round(c0.green() + (c1.green() - c0.green()) * t),
        round(c0.blue() + (c1.blue() - c0.blue()) * t),
        round(c0.alpha() + (c1.alpha() - c0.alpha()) * t),
    )


def _lin_to_db(val):
    v = float(val)
    if v <= 1e-6:
        return METER_FLOOR_DB
    return max(METER_FLOOR_DB, min(12.0, 20.0 * math.log10(v)))


def _db_to_frac(db, floor=METER_FLOOR_DB, ceil=0.0):
    span = max(1e-3, ceil - floor)
    return max(0.0, min(1.0, (float(db) - floor) / span))


def _meter_frac(lin, floor=METER_FLOOR_DB):
    """Perceptual dB-scaled meter fraction [0..1] (with a gentle top curve above -12 dB)."""
    db = _lin_to_db(lin)
    if db <= floor:
        return 0.0
    if db >= 0.0:
        return 1.0
    # Slight visual boost in the top 30 dB so studio mixes read cleanly.
    return max(0.0, min(1.0, (db - floor) / (0.0 - floor))) ** 1.15


def _level_color(db, low_col, mid_col, high_col, clip_col):
    if db >= -0.2:
        return _qc(clip_col)
    if db >= -6.0:
        return _mix_color(_qc(high_col), _qc(clip_col), (db + 6.0) / 5.8)
    if db >= -20.0:
        return _mix_color(_qc(mid_col), _qc(high_col), (db + 20.0) / 14.0)
    return _mix_color(_qc(low_col), _qc(mid_col), max(0.0, (db + 55.0) / 35.0))


def _meter_fall_factor(dt):
    return 10.0 ** (-26.0 * max(0.004, min(0.2, dt)) / 20.0)


def _make_font(size, bold=False, mono=False):
    family = theme.MONO if mono else theme.SANS
    px = max(6, int(round(size)))
    is_bold = bool(bold)
    key = (family, px, is_bold)
    cached = _FONT_CACHE.get(key)
    if cached is not None:
        return cached
    if len(_FONT_CACHE) >= _FONT_CACHE_MAX:
        _FONT_CACHE.clear()
    f = QFont(family)
    f.setPixelSize(px)
    f.setWeight(QFont.Weight.Bold if is_bold else QFont.Weight.Normal)
    f.setHintingPreference(QFont.HintingPreference.PreferVerticalHinting)
    f.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    _FONT_CACHE[key] = f
    return f


def _is_valid_item(item):
    if item is None:
        return False
    if _shiboken_is_valid is not None:
        try:
            return bool(_shiboken_is_valid(item))
        except Exception:
            return False
    return True


def _register_live_item(item):
    """Track a GPU item via weakref and remove it immediately on QObject::destroyed."""
    _LIVE_ITEMS.add(item)
    ref = weakref.ref(item)

    def _on_destroyed(_obj=None, r=ref):
        it = r()
        if it is not None:
            try:
                _LIVE_ITEMS.discard(it)
            except Exception:
                pass

    try:
        item.destroyed.connect(_on_destroyed)
    except Exception:
        pass


def _iter_live_items():
    for item in list(_LIVE_ITEMS):
        if not _is_valid_item(item):
            try:
                _LIVE_ITEMS.discard(item)
            except Exception:
                pass
            continue
        yield item


def clear_live_items():
    """Discard all tracked GPU items and reset cached frame state on device switch."""
    global _LAST_FRAME
    _LIVE_ITEMS.clear()
    _LAST_FRAME = None
    _VU_GEOM_CACHE.clear()
    _QT_GRAD_CACHE.clear()


def _stops_key(stops):
    return tuple((round(max(0.0, min(1.0, float(pos))), 4), col.rgba()) for pos, col in stops)


def _norm_stops_cached(stops):
    key = _stops_key(stops)
    cached = _NORM_STOPS_CACHE.get(key)
    if cached is not None:
        return cached
    norm = [(max(0.0, min(1.0, float(pos))), col) for pos, col in stops]
    norm.sort(key=lambda item: item[0])
    if norm and norm[0][0] > 0.0:
        norm.insert(0, (0.0, norm[0][1]))
    if norm and norm[-1][0] < 1.0:
        norm.append((1.0, norm[-1][1]))
    if len(_NORM_STOPS_CACHE) >= _NORM_STOPS_CACHE_MAX:
        _NORM_STOPS_CACHE.clear()
    _NORM_STOPS_CACHE[key] = norm
    return norm


def _safe_float(v, default=0.0):
    try:
        fv = float(v)
        return fv if math.isfinite(fv) else default
    except (TypeError, ValueError):
        return default


def _safe_seq_float(seq, idx, default=0.0):
    try:
        if seq is not None and 0 <= idx < len(seq):
            return _safe_float(seq[idx], default)
    except Exception:
        pass
    return default


# ================================================================== unified draw surface
class _CanvasSurface:
    """Thin adapter exposing unified vector primitives over Qt 6.12 QCanvasPainter."""

    is_gpu = True

    def __init__(self, p):
        self.p = p

    def save(self):
        self.p.save()

    def restore(self):
        self.p.restore()

    def translate(self, x, y):
        self.p.translate(float(x), float(y))

    def rotate(self, rad):
        self.p.rotate(float(rad))

    def set_clip_rect(self, x, y, w, h):
        self.p.setClipRect(float(x), float(y), max(0.0, float(w)), max(0.0, float(h)))

    def reset_clip(self):
        self.p.resetClipping()

    def _norm_stops(self, stops):
        return _norm_stops_cached(stops)

    def linear_grad(self, x0, y0, x1, y1, stops):
        g = QCanvasLinearGradient(float(x0), float(y0), float(x1), float(y1))
        for pos, col in self._norm_stops(stops):
            g.addColorStop(pos, col)
        return g

    def radial_grad(self, cx, cy, r_in, r_out, stops):
        g = QCanvasRadialGradient(
            float(cx), float(cy), max(0.0, float(r_in)), max(0.1, float(r_out)),
        )
        for pos, col in self._norm_stops(stops):
            g.addColorStop(pos, col)
        return g

    def fill_rect(self, x, y, w, h, fill):
        if w <= 0 or h <= 0 or fill is None:
            return
        self.p.beginPath()
        self.p.setFillStyle(fill)
        self.p.fillRect(float(x), float(y), float(w), float(h))

    def fill_rects(self, rects, fill):
        """Fill many disjoint rectangles in a single batched GPU path tessellation."""
        if not rects or fill is None:
            return
        self.p.beginPath()
        any_rect = False
        for x, y, w, h in rects:
            if w > 0 and h > 0:
                self.p.rect(float(x), float(y), float(w), float(h))
                any_rect = True
        if any_rect:
            self.p.setFillStyle(fill)
            self.p.fill()

    def round_rect(self, x, y, w, h, r, fill=None, stroke=None, lw=1.0):
        if w <= 0 or h <= 0:
            return
        rr = max(0.0, min(float(r), float(w) * 0.5, float(h) * 0.5))
        self.p.beginPath()
        self.p.roundRect(float(x), float(y), float(w), float(h), rr)
        if fill is not None:
            self.p.setFillStyle(fill)
            self.p.fill()
        if stroke is not None and lw > 0:
            self.p.setStrokeStyle(stroke)
            self.p.setLineWidth(float(lw))
            self.p.stroke()

    def circle(self, cx, cy, r, fill=None, stroke=None, lw=1.0):
        if r <= 0:
            return
        self.p.beginPath()
        self.p.circle(float(cx), float(cy), float(r))
        if fill is not None:
            self.p.setFillStyle(fill)
            self.p.fill()
        if stroke is not None and lw > 0:
            self.p.setStrokeStyle(stroke)
            self.p.setLineWidth(float(lw))
            self.p.stroke()

    def ellipse(self, cx, cy, rx, ry, fill=None, stroke=None, lw=1.0):
        if rx <= 0 or ry <= 0:
            return
        self.p.beginPath()
        self.p.ellipse(float(cx), float(cy), float(rx), float(ry))
        if fill is not None:
            self.p.setFillStyle(fill)
            self.p.fill()
        if stroke is not None and lw > 0:
            self.p.setStrokeStyle(stroke)
            self.p.setLineWidth(float(lw))
            self.p.stroke()

    def arc(self, cx, cy, r, a0, a1, stroke, lw=1.5, round_cap=True):
        if r <= 0 or abs(a1 - a0) < 1e-4 or stroke is None:
            return
        winding = (QCanvasPainter.PathWinding.ClockWise if a1 >= a0
                   else QCanvasPainter.PathWinding.CounterClockWise)
        self.p.beginPath()
        self.p.arc(float(cx), float(cy), float(r), float(a0), float(a1), winding)
        self.p.setStrokeStyle(stroke)
        self.p.setLineWidth(float(lw))
        self.p.setLineCap(
            QCanvasPainter.LineCap.Round if round_cap else QCanvasPainter.LineCap.Butt,
        )
        self.p.stroke()

    def line(self, x0, y0, x1, y1, color, lw=1.0, round_cap=False):
        if color is None or lw <= 0:
            return
        self.p.beginPath()
        self.p.moveTo(float(x0), float(y0))
        self.p.lineTo(float(x1), float(y1))
        self.p.setStrokeStyle(color)
        self.p.setLineWidth(float(lw))
        self.p.setLineCap(
            QCanvasPainter.LineCap.Round if round_cap else QCanvasPainter.LineCap.Butt,
        )
        self.p.stroke()

    def polyline(self, pts, color, lw=1.5, round_cap=True):
        if len(pts) < 2 or color is None or lw <= 0:
            return
        self.p.beginPath()
        self.p.moveTo(float(pts[0][0]), float(pts[0][1]))
        for x, y in pts[1:]:
            self.p.lineTo(float(x), float(y))
        self.p.setStrokeStyle(color)
        self.p.setLineWidth(float(lw))
        self.p.setLineCap(
            QCanvasPainter.LineCap.Round if round_cap else QCanvasPainter.LineCap.Butt,
        )
        self.p.setLineJoin(QCanvasPainter.LineJoin.Round)
        self.p.stroke()

    def polygon(self, pts, fill=None, stroke=None, lw=1.0):
        if len(pts) < 3:
            return
        self.p.beginPath()
        self.p.moveTo(float(pts[0][0]), float(pts[0][1]))
        for x, y in pts[1:]:
            self.p.lineTo(float(x), float(y))
        self.p.closePath()
        if fill is not None:
            self.p.setFillStyle(fill)
            self.p.fill()
        if stroke is not None and lw > 0:
            self.p.setStrokeStyle(stroke)
            self.p.setLineWidth(float(lw))
            self.p.setLineJoin(QCanvasPainter.LineJoin.Round)
            self.p.stroke()

    def draw_text(self, text, x, y, color, size=10, bold=False, mono=False,
                  align="center", valign="middle"):
        if not text:
            return
        self.p.setFont(_make_font(size, bold=bold, mono=mono))
        self.p.setFillStyle(color)
        align_map = {
            "left": QCanvasPainter.TextAlign.Left,
            "right": QCanvasPainter.TextAlign.Right,
            "center": QCanvasPainter.TextAlign.Center,
        }
        base_map = {
            "top": QCanvasPainter.TextBaseline.Top,
            "middle": QCanvasPainter.TextBaseline.Middle,
            "bottom": QCanvasPainter.TextBaseline.Bottom,
        }
        self.p.setTextAlign(align_map.get(align, QCanvasPainter.TextAlign.Center))
        self.p.setTextBaseline(base_map.get(valign, QCanvasPainter.TextBaseline.Middle))
        self.p.fillText(str(text), float(x), float(y))


class _QtSurface:
    """Matching unified vector primitive adapter over QPainter (offscreen fallback)."""

    is_gpu = False

    def __init__(self, p):
        self.p = p
        self.p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self.p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    def _brush(self, fill):
        if fill is None:
            return Qt.BrushStyle.NoBrush
        if isinstance(fill, QColor):
            return QBrush(fill)
        return QBrush(fill)

    def _pen(self, stroke, lw=1.0, round_cap=False, round_join=False):
        if stroke is None or lw <= 0:
            return Qt.PenStyle.NoPen
        cap = Qt.PenCapStyle.RoundCap if round_cap else Qt.PenCapStyle.FlatCap
        join = Qt.PenJoinStyle.RoundJoin if round_join else Qt.PenJoinStyle.MiterJoin
        pen = QPen(self._brush(stroke), float(lw), Qt.PenStyle.SolidLine, cap, join)
        return pen

    def save(self):
        self.p.save()

    def restore(self):
        self.p.restore()

    def translate(self, x, y):
        self.p.translate(float(x), float(y))

    def rotate(self, rad):
        self.p.rotate(math.degrees(float(rad)))

    def set_clip_rect(self, x, y, w, h):
        self.p.setClipRect(QRectF(float(x), float(y), max(0.0, float(w)), max(0.0, float(h))))

    def reset_clip(self):
        self.p.setClipping(False)

    def linear_grad(self, x0, y0, x1, y1, stops):
        fx0, fy0, fx1, fy1 = float(x0), float(y0), float(x1), float(y1)
        key = ("lin", round(fx0, 1), round(fy0, 1), round(fx1, 1), round(fy1, 1), _stops_key(stops))
        cached = _QT_GRAD_CACHE.get(key)
        if cached is not None:
            return cached
        g = QLinearGradient(fx0, fy0, fx1, fy1)
        for pos, col in stops:
            g.setColorAt(max(0.0, min(1.0, float(pos))), col)
        if len(_QT_GRAD_CACHE) >= _QT_GRAD_CACHE_MAX:
            _QT_GRAD_CACHE.clear()
        _QT_GRAD_CACHE[key] = g
        return g

    def radial_grad(self, cx, cy, r_in, r_out, stops):
        fcx, fcy = float(cx), float(cy)
        rin = max(0.0, float(r_in))
        rout = max(0.1, float(r_out))
        key = ("rad", round(fcx, 1), round(fcy, 1), round(rin, 1), round(rout, 1), _stops_key(stops))
        cached = _QT_GRAD_CACHE.get(key)
        if cached is not None:
            return cached
        g = QRadialGradient(fcx, fcy, rout)
        inner_t = max(0.0, min(0.99, rin / rout))
        for pos, col in stops:
            mapped = inner_t + max(0.0, min(1.0, float(pos))) * (1.0 - inner_t)
            g.setColorAt(max(0.0, min(1.0, mapped)), col)
        if len(_QT_GRAD_CACHE) >= _QT_GRAD_CACHE_MAX:
            _QT_GRAD_CACHE.clear()
        _QT_GRAD_CACHE[key] = g
        return g

    def fill_rect(self, x, y, w, h, fill):
        if w <= 0 or h <= 0 or fill is None:
            return
        self.p.fillRect(QRectF(float(x), float(y), float(w), float(h)), self._brush(fill))

    def fill_rects(self, rects, fill):
        """Fill many rectangles using a single resolved brush."""
        if not rects or fill is None:
            return
        brush = self._brush(fill)
        for x, y, w, h in rects:
            if w > 0 and h > 0:
                self.p.fillRect(QRectF(float(x), float(y), float(w), float(h)), brush)

    def round_rect(self, x, y, w, h, r, fill=None, stroke=None, lw=1.0):
        if w <= 0 or h <= 0:
            return
        rr = max(0.0, min(float(r), float(w) * 0.5, float(h) * 0.5))
        self.p.setBrush(self._brush(fill))
        self.p.setPen(self._pen(stroke, lw))
        self.p.drawRoundedRect(QRectF(float(x), float(y), float(w), float(h)), rr, rr)

    def circle(self, cx, cy, r, fill=None, stroke=None, lw=1.0):
        if r <= 0:
            return
        self.p.setBrush(self._brush(fill))
        self.p.setPen(self._pen(stroke, lw))
        self.p.drawEllipse(QPointF(float(cx), float(cy)), float(r), float(r))

    def ellipse(self, cx, cy, rx, ry, fill=None, stroke=None, lw=1.0):
        if rx <= 0 or ry <= 0:
            return
        self.p.setBrush(self._brush(fill))
        self.p.setPen(self._pen(stroke, lw))
        self.p.drawEllipse(QPointF(float(cx), float(cy)), float(rx), float(ry))

    def arc(self, cx, cy, r, a0, a1, stroke, lw=1.5, round_cap=True):
        if r <= 0 or abs(a1 - a0) < 1e-4 or stroke is None:
            return
        rect = QRectF(float(cx) - r, float(cy) - r, 2.0 * r, 2.0 * r)
        start_deg16 = round(-math.degrees(float(a0)) * 16.0)
        span_deg16 = round(-math.degrees(float(a1 - a0)) * 16.0)
        self.p.setBrush(Qt.BrushStyle.NoBrush)
        self.p.setPen(self._pen(stroke, lw, round_cap=round_cap))
        self.p.drawArc(rect, start_deg16, span_deg16)

    def line(self, x0, y0, x1, y1, color, lw=1.0, round_cap=False):
        if color is None or lw <= 0:
            return
        self.p.setPen(self._pen(color, lw, round_cap=round_cap))
        self.p.drawLine(QPointF(float(x0), float(y0)), QPointF(float(x1), float(y1)))

    def polyline(self, pts, color, lw=1.5, round_cap=True):
        if len(pts) < 2 or color is None or lw <= 0:
            return
        path = QPainterPath()
        path.moveTo(float(pts[0][0]), float(pts[0][1]))
        for x, y in pts[1:]:
            path.lineTo(float(x), float(y))
        self.p.setBrush(Qt.BrushStyle.NoBrush)
        self.p.setPen(self._pen(color, lw, round_cap=round_cap, round_join=True))
        self.p.drawPath(path)

    def polygon(self, pts, fill=None, stroke=None, lw=1.0):
        if len(pts) < 3:
            return
        poly = QPolygonF([QPointF(float(x), float(y)) for x, y in pts])
        self.p.setBrush(self._brush(fill))
        self.p.setPen(self._pen(stroke, lw, round_join=True))
        self.p.drawPolygon(poly)

    def draw_text(self, text, x, y, color, size=10, bold=False, mono=False,
                  align="center", valign="middle"):
        if not text:
            return
        f = _make_font(size, bold=bold, mono=mono)
        self.p.setFont(f)
        self.p.setPen(color)
        box_w = 800.0
        box_h = max(16.0, float(size) * 2.2)
        if align == "left":
            rx = float(x)
            hflag = Qt.AlignmentFlag.AlignLeft
        elif align == "right":
            rx = float(x) - box_w
            hflag = Qt.AlignmentFlag.AlignRight
        else:
            rx = float(x) - box_w * 0.5
            hflag = Qt.AlignmentFlag.AlignHCenter
        if valign == "top":
            ry = float(y)
            vflag = Qt.AlignmentFlag.AlignTop
        elif valign == "bottom":
            ry = float(y) - box_h
            vflag = Qt.AlignmentFlag.AlignBottom
        else:
            ry = float(y) - box_h * 0.5
            vflag = Qt.AlignmentFlag.AlignVCenter
        self.p.drawText(QRectF(rx, ry, box_w, box_h), int(hflag | vflag), str(text))


# ================================================================== shared paint routines
def _paint_meter_bar(s, w, h, st):
    """Draw GpuMeterBar across obsidian/aluminum/copper/cacao/blade/ghost/focus styles."""
    if w < 2 or h < 2:
        return
    channels = max(1, min(2, int(st["channels"])))
    horizontal = st["orientation"] == "horizontal"
    style = (st["styleName"] or "obsidian").lower()
    bg_col = _qc(st["bgColor"])
    low_col = _qc(st["lowColor"])
    mid_col = _qc(st["midColor"])
    high_col = _qc(st["highColor"])
    clip_col = _qc(st["clipColor"])
    hold_col = _qc(st["holdColor"])
    show_rms = bool(st["showRms"])
    peaks = st["peaks"]
    rms_vals = st["rms"]
    holds = st["holds"]
    clips = st["clips"]

    is_pill = style in ("cacao", "ghost")
    is_copper = style == "copper"
    is_wide = style in ("blade", "focus")
    is_segmented = (not is_pill) and (not is_wide)

    outer_r = (min(w, h) * 0.35) if is_pill else (3.0 if is_copper else 2.0)
    s.round_rect(0.0, 0.0, w, h, outer_r, fill=bg_col, stroke=_qc("#ffffff", 18), lw=0.75)

    pad = 1.5
    clip_thick = 0.0
    if is_segmented or is_copper:
        clip_thick = min(5.0, (w if horizontal else h) * 0.09)
    gap = 2.0 if (is_wide and channels > 1) else (1.5 if channels > 1 else 0.0)

    if horizontal:
        inner_x = pad
        inner_y = pad
        inner_w = max(1.0, w - 2.0 * pad - (clip_thick + 1.5 if clip_thick > 0 else 0.0))
        inner_h = max(1.0, h - 2.0 * pad)
        lane_h = max(1.0, (inner_h - gap * (channels - 1)) / channels)
        grad_geom = (inner_x, 0.0, inner_x + inner_w, 0.0)
        grad_stops = [(0.0, low_col), (0.62, mid_col), (0.86, high_col), (1.0, clip_col)]
    else:
        inner_x = pad
        inner_y = pad + (clip_thick + 1.5 if clip_thick > 0 else 0.0)
        inner_w = max(1.0, w - 2.0 * pad)
        inner_h = max(1.0, h - 2.0 * pad - (clip_thick + 1.5 if clip_thick > 0 else 0.0))
        lane_w = max(1.0, (inner_w - gap * (channels - 1)) / channels)
        grad_geom = (0.0, inner_y + inner_h, 0.0, inner_y)
        grad_stops = [(0.0, low_col), (0.62, mid_col), (0.86, high_col), (1.0, clip_col)]

    for ch in range(channels):
        pk = _meter_frac(peaks[ch])
        rv = _meter_frac(rms_vals[ch]) if show_rms else pk
        hv = _meter_frac(holds[ch])
        clipped = bool(clips[ch]) or bool(st["clipped"])

        if horizontal:
            lx = inner_x
            ly = inner_y + ch * (lane_h + gap)
            lw_box, lh_box = inner_w, lane_h
        else:
            lx = inner_x + ch * (lane_w + gap)
            ly = inner_y
            lw_box, lh_box = lane_w, inner_h

        lane_r = min(lw_box, lh_box) * (0.48 if is_pill else 0.25 if is_copper else 0.15)

        if is_pill:
            # Smooth recessed track + rounded pill fill.
            s.round_rect(lx, ly, lw_box, lh_box, lane_r, fill=_qc("#000000", 90))
            if pk > 0.005:
                s.save()
                if horizontal:
                    fill_len = max(lane_r, lw_box * pk)
                    s.set_clip_rect(lx, ly, fill_len, lh_box)
                else:
                    fill_len = max(lane_r, lh_box * pk)
                    s.set_clip_rect(lx, ly + lh_box - fill_len, lw_box, fill_len)
                s.round_rect(lx, ly, lw_box, lh_box, lane_r, fill=_qc("#ffffff", 95))
                s.round_rect(lx, ly, lw_box, lh_box, lane_r, fill=s.linear_grad(*grad_geom, grad_stops))
                s.restore()
            if show_rms and pk > rv + 0.01:
                s.save()
                if horizontal:
                    rms_x = lx + lw_box * rv
                    s.set_clip_rect(rms_x, ly, lw_box * (pk - rv), lh_box)
                else:
                    rms_y = ly + lh_box * (1.0 - pk)
                    s.set_clip_rect(lx, rms_y, lw_box, lh_box * (pk - rv))
                s.round_rect(lx, ly, lw_box, lh_box, lane_r, fill=_qc("#000000", 110))
                s.restore()
        elif is_wide:
            # Wide dual-lane peak + RMS + hold meter with crisp ruler ticks.
            s.round_rect(lx, ly, lw_box, lh_box, lane_r, fill=_qc("#05070a", 180))
            if pk > 0.004:
                if horizontal:
                    pw = lw_box * pk
                    s.fill_rect(lx, ly, pw, lh_box, s.linear_grad(*grad_geom, grad_stops))
                    if show_rms and rv < pk:
                        s.fill_rect(lx + lw_box * rv, ly, lw_box * (pk - rv), lh_box,
                                    _qc("#000000", 120))
                    if show_rms and rv > 0.004:
                        inset = lh_box * 0.22
                        s.fill_rect(lx, ly + inset, lw_box * rv, max(1.0, lh_box - 2.0 * inset),
                                    _qc("#ffffff", 55))
                else:
                    ph = lh_box * pk
                    s.fill_rect(lx, ly + lh_box - ph, lw_box, ph, s.linear_grad(*grad_geom, grad_stops))
                    if show_rms and rv < pk:
                        s.fill_rect(lx, ly + lh_box - ph, lw_box, lh_box * (pk - rv),
                                    _qc("#000000", 120))
                    if show_rms and rv > 0.004:
                        inset = lw_box * 0.22
                        rh = lh_box * rv
                        s.fill_rect(lx + inset, ly + lh_box - rh,
                                    max(1.0, lw_box - 2.0 * inset), rh, _qc("#ffffff", 55))
            # Subtle dB ticks (-6, -12, -24, -48).
            for db_tick in (-6.0, -12.0, -24.0, -48.0):
                tf = ((db_tick - METER_FLOOR_DB) / (0.0 - METER_FLOOR_DB)) ** 1.15
                if horizontal:
                    tx = lx + lw_box * tf
                    s.line(tx, ly, tx, ly + lh_box, _qc("#000000", 115), 1.0)
                else:
                    ty = ly + lh_box * (1.0 - tf)
                    s.line(lx, ty, lx + lw_box, ty, _qc("#000000", 115), 1.0)
        else:
            # Segmented LED bar: one filled gradient rect + unlit mask + batched slit dividers.
            step = 4.5 if is_copper else 3.6
            seg_gap = 1.4 if is_copper else 1.1
            total = inner_w if horizontal else inner_h
            n_segs = max(4, int(total // step))
            seg_stops = (
                (0.0, low_col),
                (0.42, mid_col),
                (0.78, high_col),
                (0.93, clip_col),
                (1.0, clip_col),
            )
            seg_grad = s.linear_grad(*grad_geom, seg_stops)
            unlit_alpha = 229 if is_copper else 235
            unlit_mask = _qc(bg_col, unlit_alpha)
            s.save()
            s.set_clip_rect(lx, ly, lw_box, lh_box)
            s.fill_rect(lx, ly, lw_box, lh_box, seg_grad)
            if pk <= 0.004:
                s.fill_rect(lx, ly, lw_box, lh_box, unlit_mask)
            elif horizontal:
                pw = lw_box * pk
                if pw < lw_box:
                    s.fill_rect(lx + pw, ly, lw_box - pw, lh_box, unlit_mask)
                if show_rms and rv < pk:
                    rx_dim = lx + lw_box * rv
                    s.fill_rect(rx_dim, ly, lw_box * (pk - rv), lh_box, _qc("#000000", 120))
            else:
                ph = lh_box * pk
                if ph < lh_box:
                    s.fill_rect(lx, ly, lw_box, lh_box - ph, unlit_mask)
                if show_rms and rv < pk:
                    s.fill_rect(lx, ly + lh_box - ph, lw_box, lh_box * (pk - rv),
                                _qc("#000000", 120))

            slits = []
            if horizontal:
                for i in range(1, n_segs):
                    slit_x = lx + i * step - seg_gap * 0.5
                    if slit_x < lx + lw_box:
                        slits.append((slit_x, ly, seg_gap, lh_box))
            else:
                for i in range(1, n_segs):
                    slit_y = ly + lh_box - i * step - seg_gap * 0.5
                    if slit_y + seg_gap > ly:
                        slits.append((lx, slit_y, lw_box, seg_gap))
            s.fill_rects(slits, bg_col)
            s.restore()

        # Peak hold line.
        if hv > 0.015:
            hc = _qc(clip_col) if hv > 0.96 else hold_col
            if horizontal:
                hx = lx + min(lw_box - 1.5, lw_box * hv)
                s.line(hx, ly, hx, ly + lh_box, hc, 1.8)
            else:
                hy = ly + max(1.0, lh_box * (1.0 - hv))
                s.line(lx, hy, lx + lw_box, hy, hc, 1.8)

        # Clip LED cap for segmented / copper styles.
        if clip_thick > 0:
            if horizontal:
                cx = inner_x + inner_w + 1.5
                cy, cw, chh = ly, clip_thick, lh_box
            else:
                cx, cy, cw, chh = lx, pad, lw_box, clip_thick
            cap_col = clip_col if clipped else _qc(clip_col, 32)
            s.round_rect(cx, cy, cw, chh, 1.2, fill=cap_col)
            if clipped:
                s.round_rect(cx, cy, cw, chh, 1.2, stroke=_qc("#ffffff", 110), lw=0.6)


def _vu_geometry(w, h):
    """Cache static VU dial geometry, tick endpoints, and label coordinates by size."""
    key = (round(float(w), 1), round(float(h), 1))
    cached = _VU_GEOM_CACHE.get(key)
    if cached is not None:
        return cached
    pad = 5.0
    fx, fy = pad, pad
    fw, fh = max(4.0, w - 2.0 * pad), max(4.0, h - 2.0 * pad)
    px = fx + fw * 0.5
    py = fy + fh * 1.36
    r_arc = min(fw * 0.51, fh * 1.09)
    a_min = -math.pi * 0.5 - 0.56
    a_max = -math.pi * 0.5 + 0.56
    a_zero = a_min + (a_max - a_min) * 0.72  # 0 VU sits ~72% across the dial
    font_sz = max(7.0, min(10.0, fh * 0.115))
    compact_labels = r_arc < 95.0
    # Pull labels inward away from the rim and bezel for clean contrast and breathing room.
    label_r = max(12.0, r_arc - max(18.0, font_sz * 2.15))
    marks_spec = (
        (-20, 0.00, "-20", False, True),
        (-10, 0.22, "-10", False, True),
        (-7, 0.36, "-7", False, False),
        (-5, 0.46, "-5", False, True),
        (-3, 0.58, "-3", False, False),
        (0, 0.72, "0", False, True),
        (1, 0.81, "+1", True, False),
        (2, 0.90, "+2", True, False),
        (3, 1.00, "+3", True, True),
    )
    ticks = []
    for _val, pos, txt, is_red, is_major in marks_spec:
        ang = a_min + (a_max - a_min) * pos
        ca, sa = math.cos(ang), math.sin(ang)
        r_in = r_arc - (7.0 if is_major else 4.8)
        r_out = r_arc + 3.2
        lw_tick = 1.65 if txt in ("-20", "0", "+3") else 1.15
        show_lbl = (not compact_labels) or is_major
        ticks.append((
            px + ca * r_in, py + sa * r_in,
            px + ca * r_out, py + sa * r_out,
            lw_tick, is_red, txt,
            px + ca * label_r, py + sa * label_r,
            show_lbl, txt in ("-20", "-10", "0", "+3"),
        ))
    geom = {
        "fx": fx, "fy": fy, "fw": fw, "fh": fh,
        "px": px, "py": py, "r_arc": r_arc,
        "a_min": a_min, "a_max": a_max, "a_zero": a_zero,
        "font_sz": font_sz, "ticks": tuple(ticks),
        "cap_r": min(fw, fh) * 0.145,
        "jx": fx + fw - 11.0, "jy": fy + 11.0, "jr": 4.6,
    }
    if len(_VU_GEOM_CACHE) >= _VU_GEOM_CACHE_MAX:
        _VU_GEOM_CACHE.clear()
    _VU_GEOM_CACHE[key] = geom
    return geom


def _paint_analog_vu(s, w, h, st):
    """Draw prototype 13 Copper Analog Hybrid backlit VU meter."""
    if w < 10 or h < 10:
        return
    accent = _qc(st["accentColor"])
    lamp = _qc(st["lampColor"])
    clip_col = _qc(st["clipColor"])
    label = st["label"] or "VU"
    clipped = bool(st["clipped"])
    vu_norm = max(0.0, min(1.0, float(st["needle"])))
    g = _vu_geometry(w, h)
    fx, fy, fw, fh = g["fx"], g["fy"], g["fw"], g["fh"]
    px, py, r_arc = g["px"], g["py"], g["r_arc"]
    a_min, a_max, a_zero = g["a_min"], g["a_max"], g["a_zero"]
    font_sz = g["font_sz"]

    # Outer copper/espresso bezel.
    bezel = s.linear_grad(0, 0, 0, h, ((0.0, _qc("#3c2b22")), (0.5, _qc("#241914")), (1.0, _qc("#150e0b"))))
    s.round_rect(0.5, 0.5, w - 1.0, h - 1.0, 9.0, fill=bezel, stroke=_qc(accent, 90), lw=1.2)

    # Warm backlit amber incandescent meter face.
    face_grad = s.radial_grad(
        fx + fw * 0.5, fy + fh * 0.42, fw * 0.05, max(fw, fh) * 0.72,
        (
            (0.0, _mix_color(lamp, _qc("#fff6df"), 0.58)),
            (0.45, _mix_color(lamp, _qc("#e3a458"), 0.35)),
            (0.85, _qc("#9c6334")),
            (1.0, _qc("#57341b")),
        ),
    )
    s.round_rect(fx, fy, fw, fh, 6.0, fill=face_grad, stroke=_qc("#0e0906", 200), lw=1.2)

    s.save()
    s.set_clip_rect(fx + 1.0, fy + 1.0, fw - 2.0, fh - 2.0)

    # Main black scale arc (-20..0) and red overload arc (0..+3).
    ink_dark = _qc("#160c07", 238)
    ink_red = _qc("#9c1510", 245)
    s.arc(px, py, r_arc, a_min, a_zero, ink_dark, 1.6, round_cap=False)
    s.arc(px, py, r_arc, a_zero, a_max, ink_red, 3.4, round_cap=False)
    s.arc(px, py, r_arc - 5.2, a_min, a_max, _qc("#1f120b", 115), 0.9, round_cap=False)

    # Cached scale ticks and high-contrast numbers positioned cleanly away from the rim.
    for x0, y0, x1, y1, lw_tick, is_red, txt, tx, ty, show_lbl, is_bold in g["ticks"]:
        t_col = ink_red if is_red else ink_dark
        s.line(x0, y0, x1, y1, t_col, lw_tick)
        if show_lbl:
            s.draw_text(txt, tx, ty, t_col, size=font_sz * 0.80, bold=is_bold, mono=True)

    # Small VU + optional channel label in the center belly (never duplicate "VU").
    has_sub = bool(label and label.strip().upper() != "VU")
    s.draw_text("VU", px, fy + fh * (0.64 if has_sub else 0.70), _qc("#24140d", 225), size=font_sz * 1.12, bold=True)
    if has_sub:
        s.draw_text(label, px, fy + fh * 0.79, _qc("#321c11", 215), size=font_sz * 0.78, bold=True, mono=True)

    # Moving needle with soft cast shadow.
    n_ang = a_min + (a_max - a_min) * vu_norm
    nca, nsa = math.cos(n_ang), math.sin(n_ang)
    n_tip = r_arc + 4.8
    n_base = r_arc * 0.22
    s.line(px + nca * n_base + 1.8, py + nsa * n_base + 2.2,
           px + nca * n_tip + 1.8, py + nsa * n_tip + 2.2,
           _qc("#1b0f08", 85), 2.4, round_cap=True)
    needle_col = _qc("#8f1d17") if vu_norm > 0.73 else _qc("#1c110b")
    s.line(px + nca * n_base, py + nsa * n_base,
           px + nca * n_tip, py + nsa * n_tip,
           needle_col, 1.9, round_cap=True)

    # Bottom pivot cap housing.
    cap_r = g["cap_r"]
    s.circle(px, fy + fh + 4.0, cap_r,
             fill=s.radial_grad(px, fy + fh, 2.0, cap_r,
                                ((0.0, _qc("#4f382b")), (1.0, _qc("#120c09")))),
             stroke=_qc(accent, 75), lw=1.0)

    # Soft top glass reflection sheen (subtle vertical fade, avoiding diagonal aliasing).
    sheen = s.linear_grad(
        fx, fy, fx, fy + fh * 0.45,
        ((0.0, _qc("#fff8e8", 24)), (0.55, _qc("#fff8e8", 6)), (1.0, _qc("#fff8e8", 0))),
    )
    s.fill_rect(fx, fy, fw, fh * 0.45, sheen)

    # Inner recessed frame shadow.
    s.round_rect(fx + 0.6, fy + 0.6, fw - 1.2, fh - 1.2, 5.5, stroke=_qc("#000000", 120), lw=1.8)
    s.restore()

    # Clickable ruby Clip Jewel in top-right corner.
    jx, jy, jr = g["jx"], g["jy"], g["jr"]
    if clipped:
        s.circle(jx, jy, jr + 4.5, fill=s.radial_grad(
            jx, jy, 1.0, jr + 4.5,
            ((0.0, _qc(clip_col, 210)), (1.0, _qc(clip_col, 0))),
        ))
    jewel_grad = s.radial_grad(
        jx - 1.4, jy - 1.4, 0.5, jr,
        ((0.0, _qc("#ffd4cc" if clipped else "#8f524a")),
         (0.6, clip_col if clipped else _qc("#4a1f1a")),
         (1.0, _qc("#240c0a"))),
    )
    s.circle(jx, jy, jr, fill=jewel_grad, stroke=_qc(accent, 130), lw=0.9)


def _paint_ucx2_oled(s, w, h, st):
    """Draw prototype 17 RME UCX II recessed dark OLED readout + stereo meters."""
    if w < 40 or h < 24:
        return
    accent = _qc(st["accentColor"])
    amber = _qc(st["amberColor"])
    danger = _qc(st["dangerColor"])

    # Outer milled recess bezel.
    s.round_rect(0.5, 0.5, w - 1.0, h - 1.0, 7.0,
                 fill=_qc("#070b10"), stroke=_qc("#ffffff", 48), lw=1.1)
    s.round_rect(2.5, 2.5, w - 5.0, h - 5.0, 5.5,
                 fill=s.linear_grad(0, 2, 0, h - 2,
                                    [(0.0, _qc("#0a121b")), (1.0, _qc("#04070b"))]),
                 stroke=_qc(accent, 55), lw=0.8)

    # Top status bar.
    bar_h = max(18.0, min(24.0, h * 0.22))
    s.fill_rect(3.0, 3.0, w - 6.0, bar_h, _qc(accent, 26))
    s.line(3.0, 3.0 + bar_h, w - 3.0, 3.0 + bar_h, _qc(accent, 85), 0.9)

    mode_tag = str(st["modeTag"] or "SUBMIX").upper()
    pill_w = max(44.0, len(mode_tag) * 6.8 + 12.0)
    s.round_rect(8.0, 3.0 + (bar_h - 14.0) * 0.5, pill_w, 14.0, 3.0,
                 fill=_qc(accent, 65), stroke=_qc(accent, 180), lw=0.7)
    s.draw_text(mode_tag, 8.0 + pill_w * 0.5, 3.0 + bar_h * 0.5,
                _qc("#e9f6ff"), size=8.5, bold=True, mono=True)

    meta_text = "   ".join(t for t in (st["rateText"], st["clockText"], st["dspText"]) if t)
    s.draw_text(meta_text, w - 10.0, 3.0 + bar_h * 0.5,
                _qc(accent, 220), size=9.0, bold=True, mono=True, align="right")

    # Content layout: left info/value, right stereo L/R OLED meter bridge.
    cy0 = 3.0 + bar_h + 6.0
    ch_h = max(10.0, h - cy0 - 7.0)
    meter_zone_w = max(46.0, min(92.0, w * 0.27))
    left_w = max(40.0, w - meter_zone_w - 22.0)

    # Channel name and sub label.
    s.draw_text(str(st["channelName"] or "MAIN OUT"), 12.0, cy0 + 8.0,
                _qc("#edf5ff"), size=max(10.0, min(14.0, ch_h * 0.20)),
                bold=True, align="left")
    if st["channelSub"]:
        s.draw_text(str(st["channelSub"]), 12.0, cy0 + 23.0,
                    _qc("#8fa8c2"), size=9.0, mono=True, align="left")

    # Large glowing tabular value.
    val_sz = max(20.0, min(32.0, ch_h * 0.46))
    val_y = cy0 + ch_h * 0.58
    val_str = str(st["valueText"] or "0.0")
    s.draw_text(val_str, 13.0, val_y + 1.0, _qc(accent, 65), size=val_sz, bold=True, mono=True, align="left")
    s.draw_text(val_str, 12.0, val_y, _qc("#f3f9ff"), size=val_sz, bold=True, mono=True, align="left")
    # Estimate monospace advance width generously (JetBrains Mono ~0.64em; avoid overlapping 'dB').
    est_w = sum(val_sz * (0.44 if ch in "., " else 0.64) for ch in val_str)
    unit_x = min(left_w, 18.0 + est_w)
    s.draw_text(str(st["unitText"] or "dB"), unit_x, val_y + val_sz * 0.14,
                _qc(accent, 220), size=max(9.0, val_sz * 0.36), bold=True, mono=True, align="left")

    # Status flag badges at bottom left.
    flags = st["flagsList"] or []
    fx_cur = 12.0
    fy_bot = h - 18.0
    tone_map = {"red": danger, "amber": amber, "cyan": accent, "green": _qc("#4cd98c")}
    for item in flags[:6]:
        if isinstance(item, dict):
            flabel = str(item.get("label", ""))
            tone = str(item.get("tone", "cyan")).lower()
        else:
            flabel = str(item)
            tone = "cyan"
        if not flabel:
            continue
        tcol = tone_map.get(tone, accent)
        bw = max(24.0, len(flabel) * 6.2 + 9.0)
        if fx_cur + bw > left_w + 8.0:
            break
        s.round_rect(fx_cur, fy_bot, bw, 13.0, 2.5,
                     fill=_qc(tcol, 48), stroke=_qc(tcol, 200), lw=0.7)
        s.draw_text(flabel, fx_cur + bw * 0.5, fy_bot + 6.5, tcol, size=8.0, bold=True, mono=True)
        fx_cur += bw + 4.0

    # Divider before stereo OLED bars.
    mx0 = w - meter_zone_w - 8.0
    s.line(mx0 - 6.0, cy0, mx0 - 6.0, h - 8.0, _qc(accent, 42), 0.9)

    # Stereo L/R segmented OLED bars + hold ticks.
    bar_gap = 6.0
    ruler_w = 18.0
    avail_w = max(14.0, meter_zone_w - ruler_w)
    bar_w = max(5.0, (avail_w - bar_gap) * 0.5)
    bar_top = cy0 + 2.0
    bar_h_tot = max(12.0, h - bar_top - 20.0)
    peaks = st["peaks"]
    rms_vals = st["rms"]
    holds = st["holds"]

    for i, ch_lbl in enumerate(("L", "R")):
        bx = mx0 + i * (bar_w + bar_gap)
        pk = _meter_frac(peaks[i])
        rv = _meter_frac(rms_vals[i])
        hv = _meter_frac(holds[i])
        s.round_rect(bx, bar_top, bar_w, bar_h_tot, 2.0, fill=_qc("#0d151f"))
        step = 3.5
        n_segs = max(5, int(bar_h_tot // step))
        for si in range(n_segs):
            fl = si / n_segs
            fh = (si + 1) / n_segs
            sy = bar_top + bar_h_tot - (si + 1) * step + 0.5
            sh = max(1.2, step - 1.1)
            sc = danger if fh > 0.92 else (amber if fh > 0.78 else accent if fh > 0.35 else _qc("#267ca8"))
            if pk >= fl + 0.005:
                c = QColor(sc)
                if rv < fl + 0.005:
                    c.setAlpha(125)
            else:
                c = _qc(sc, 24)
            s.round_rect(bx + 1.0, sy, max(2.0, bar_w - 2.0), sh, 0.7, fill=c)
        if hv > 0.02:
            hy = bar_top + bar_h_tot * (1.0 - hv)
            s.line(bx, hy, bx + bar_w, hy, danger if hv > 0.95 else _qc("#ffffff", 225), 1.5)
        s.draw_text(ch_lbl, bx + bar_w * 0.5, h - 11.0, _qc("#8fb2d4"), size=8.0, bold=True, mono=True)

    rx = mx0 + avail_w + 3.0
    for lbl, db_v in (("0", 0.0), ("-12", -12.0), ("-30", -30.0), ("-60", -60.0)):
        frac = ((db_v - METER_FLOOR_DB) / (0.0 - METER_FLOOR_DB)) ** 1.15
        ty = bar_top + bar_h_tot * (1.0 - frac)
        s.draw_text(lbl, rx, ty, _qc("#5e7b99"), size=7.2, mono=True, align="left")

    # Subtle diagonal glass reflection sheen.
    s.save()
    s.set_clip_rect(2.5, 2.5, w - 5.0, h - 5.0)
    s.polygon(
        [(0.0, 0.0), (w * 0.42, 0.0), (w * 0.14, h), (0.0, h)],
        fill=_qc("#ffffff", 11),
    )
    s.restore()


def _paint_rotary_dial(s, w, h, st):
    """Draw GpuRotaryDial across ucx2_encoder, cacao_master, copper_vintage, ghost_pan/strip_pan."""
    if w < 10 or h < 10:
        return
    cx, cy = w * 0.5, h * 0.5
    radius = min(w, h) * 0.46
    style = (st["styleName"] or "ucx2_encoder").lower()
    vmin = float(st["minValue"])
    vmax = float(st["maxValue"])
    val = float(st["value"])
    if st.get("logarithmic") and vmin > 0.0 and vmax > vmin:
        clamped_val = max(vmin, min(vmax, val))
        t = max(0.0, min(1.0, math.log(clamped_val / vmin) / math.log(vmax / vmin)))
    else:
        span = max(1e-6, vmax - vmin)
        t = max(0.0, min(1.0, (val - vmin) / span))
    bipolar = bool(st["bipolar"])
    disabled = bool(st["disabled"])
    accent = _qc(st["accentColor"], 90 if disabled else 255)
    ring_col = _qc(st["ringColor"])
    body_top = _qc(st["bodyTop"])
    body_bot = _qc(st["bodyBot"])
    text_col = _qc(st["textColor"], 110 if disabled else 255)

    # Sweep: 135 deg (bottom-left) clockwise to 405 deg (bottom-right).
    a_start = math.pi * 0.75
    a_end = math.pi * 2.25
    a_mid = (a_start + a_end) * 0.5
    a_val = a_start + (a_end - a_start) * t

    arc_r = radius * 0.90
    arc_lw = max(2.2, radius * (0.09 if style == "cacao_master" else 0.085))

    # Background arc track.
    s.arc(cx, cy, arc_r, a_start, a_end, ring_col, arc_lw, round_cap=True)

    # Active halo arc.
    if bipolar:
        if abs(a_val - a_mid) > 0.015:
            s.arc(cx, cy, arc_r, a_mid, a_val, _qc(accent, 65), arc_lw * 2.1, round_cap=True)
            s.arc(cx, cy, arc_r, a_mid, a_val, accent, arc_lw, round_cap=True)
        # Center detent dot.
        dx = cx + math.cos(a_mid) * arc_r
        dy = cy + math.sin(a_mid) * arc_r
        s.circle(dx, dy, max(1.3, arc_lw * 0.45), fill=text_col)
    elif t > 0.005:
        s.arc(cx, cy, arc_r, a_start, a_val, _qc(accent, 65), arc_lw * 2.1, round_cap=True)
        s.arc(cx, cy, arc_r, a_start, a_val, accent, arc_lw, round_cap=True)

    knob_r = radius * (0.74 if style in ("ucx2_encoder", "cacao_master") else 0.70)

    # Drop shadow under dial cap.
    s.circle(cx, cy + max(1.5, radius * 0.06), knob_r + 1.0, fill=_qc("#000000", 125))

    if style == "ucx2_encoder":
        # Knurled machined aluminum outer ring.
        s.circle(cx, cy, knob_r + 2.0,
                 fill=s.linear_grad(cx, cy - knob_r, cx, cy + knob_r,
                                    [(0.0, _qc("#5e6b7c")), (1.0, _qc("#1b212a"))]),
                 stroke=_qc("#000000", 180), lw=0.9)
        n_knurl = 24
        for i in range(n_knurl):
            ang = (2.0 * math.pi * i) / n_knurl
            r0 = knob_r - 1.5
            r1 = knob_r + 1.9
            s.line(cx + math.cos(ang) * r0, cy + math.sin(ang) * r0,
                   cx + math.cos(ang) * r1, cy + math.sin(ang) * r1,
                   _qc("#dce6f2", 90 if i % 2 == 0 else 38), 1.0)
        s.circle(cx, cy, knob_r * 0.80,
                 fill=s.radial_grad(cx - knob_r * 0.2, cy - knob_r * 0.24, 1.0, knob_r * 0.88,
                                    [(0.0, body_top), (1.0, body_bot)]),
                 stroke=_qc("#ffffff", 48), lw=0.8)
    elif style == "cacao_master":
        # Big honey-gold brushed master dial.
        rim = s.linear_grad(cx, cy - knob_r, cx, cy + knob_r,
                            [(0.0, _qc("#f3dca8")), (0.5, _qc(accent)), (1.0, _qc("#6b512a"))])
        s.circle(cx, cy, knob_r, fill=rim, stroke=_qc("#000000", 160), lw=1.0)
        s.circle(cx, cy, knob_r * 0.86,
                 fill=s.radial_grad(cx - knob_r * 0.2, cy - knob_r * 0.25, 1.0, knob_r * 0.9,
                                    [(0.0, body_top), (0.65, body_bot), (1.0, _qc("#0d0b08"))]),
                 stroke=_qc("#f3dca8", 75), lw=0.9)
    elif style == "copper_vintage":
        # Fluted bronze vintage cap with warm skirt ticks.
        s.circle(cx, cy, knob_r + 1.5, fill=_qc("#1a120e"), stroke=_qc(accent, 95), lw=1.0)
        for i in range(12):
            ang = (2.0 * math.pi * i) / 12.0 + a_val * 0.4
            s.line(cx + math.cos(ang) * (knob_r * 0.72), cy + math.sin(ang) * (knob_r * 0.72),
                   cx + math.cos(ang) * (knob_r + 0.8), cy + math.sin(ang) * (knob_r + 0.8),
                   _qc(accent, 110), 1.3)
        s.circle(cx, cy, knob_r * 0.74,
                 fill=s.linear_grad(cx, cy - knob_r, cx, cy + knob_r,
                                    [(0.0, body_top), (1.0, body_bot)]),
                 stroke=_qc(accent, 130), lw=0.9)
    else:
        # Clean ghost_pan / strip_pan knob body.
        s.circle(cx, cy, knob_r,
                 fill=s.linear_grad(cx, cy - knob_r, cx, cy + knob_r,
                                    [(0.0, body_top), (1.0, body_bot)]),
                 stroke=_qc("#ffffff", 46), lw=0.9)

    # Indicator notch / pointer line.
    p_inner = knob_r * (0.28 if style == "cacao_master" else 0.22)
    p_outer = knob_r * (0.76 if style == "cacao_master" else 0.82)
    ca, sa = math.cos(a_val), math.sin(a_val)
    if style == "cacao_master":
        s.circle(cx + ca * knob_r * 0.60, cy + sa * knob_r * 0.60,
                 max(2.0, knob_r * 0.11), fill=accent)
    else:
        s.line(cx + ca * p_inner, cy + sa * p_inner,
               cx + ca * p_outer, cy + sa * p_outer,
               accent if style == "ucx2_encoder" else text_col,
               max(1.8, radius * 0.08), round_cap=True)


def _paint_jack_socket(s, w, h, st):
    """Draw prototype 17 RME UCX II Neutrik combo XLR/TRS, 1/4 TRS, Phones, or Digital jack."""
    if w < 12 or h < 12:
        return
    cx, cy = w * 0.5, h * 0.5
    r_outer = min(w, h) * 0.42
    kind = (st["jackKind"] or "combo").lower()
    lvl = max(0.0, float(st["level"]))
    focused = bool(st["focused"])
    accent = _qc(st["accentColor"])
    low_col = _qc(st["lowColor"])
    high_col = _qc(st["highColor"])
    clip_col = _qc(st["clipColor"])

    frac = _meter_frac(lvl)
    db = _lin_to_db(lvl)
    if frac > 0.01:
        halo_col = _level_color(db, low_col, low_col, high_col, clip_col)
        s.circle(cx, cy, r_outer + 5.0,
                 fill=s.radial_grad(cx, cy, r_outer * 0.65, r_outer + 5.0,
                                    [(0.0, _qc(halo_col, int(75 + 150 * frac))),
                                     (1.0, _qc(halo_col, 0))]))
        s.arc(cx, cy, r_outer + 1.0, math.pi * 0.75, math.pi * 0.75 + math.pi * 1.5 * frac,
              halo_col, max(1.8, r_outer * 0.11), round_cap=True)

    # Outer bezel ring.
    bezel = s.linear_grad(cx, cy - r_outer, cx, cy + r_outer,
                          [(0.0, _qc("#58677a")), (0.5, _qc("#2a3441")), (1.0, _qc("#151b23"))])
    rim_col = accent if focused else _qc("#ffffff", 70)
    s.circle(cx, cy, r_outer - 1.5, fill=bezel, stroke=rim_col, lw=1.6 if focused else 1.0)

    r_in = r_outer * 0.74
    if kind == "combo":
        # Neutrik combo XLR/TRS: dark cavity, red release tab at top, 3 XLR pin holes, center TRS bore.
        s.circle(cx, cy, r_in, fill=_qc("#0b0f14"), stroke=_qc("#000000", 200), lw=1.2)
        # Locking release tab at 12 o'clock.
        tab_w = r_in * 0.56
        tab_h = r_in * 0.24
        s.round_rect(cx - tab_w * 0.5, cy - r_outer + 0.5, tab_w, tab_h, 1.5,
                     fill=_qc("#c93d35"), stroke=_qc("#000000", 160), lw=0.7)
        # 3 XLR pin sockets.
        pin_r = max(1.5, r_in * 0.13)
        for dx, dy in ((-r_in * 0.42, -r_in * 0.22), (r_in * 0.42, -r_in * 0.22), (0.0, r_in * 0.46)):
            s.circle(cx + dx, cy + dy, pin_r, fill=_qc("#020305"), stroke=_qc("#8a99ad", 150), lw=0.7)
        # Center 1/4" TRS bore.
        s.circle(cx, cy + r_in * 0.04, r_in * 0.34,
                 fill=_qc("#020305"), stroke=_qc("#9aa8ba", 170), lw=1.1)
    elif kind in ("trs", "phones"):
        # Hex-nut 1/4" TRS socket (warm gold rim tint for phones).
        pts = []
        r_hex = r_outer * 0.78
        for i in range(6):
            ang = math.radians(60 * i + 30)
            pts.append((cx + math.cos(ang) * r_hex, cy + math.sin(ang) * r_hex))
        nut_fill = s.linear_grad(cx, cy - r_hex, cx, cy + r_hex,
                                 [(0.0, _qc("#d4b47c") if kind == "phones" else _qc("#9aa8b8")),
                                  (0.5, _qc("#8b724a") if kind == "phones" else _qc("#5e6a78")),
                                  (1.0, _qc("#473923") if kind == "phones" else _qc("#303842"))])
        s.polygon(pts, fill=nut_fill, stroke=_qc("#000000", 165), lw=0.9)
        s.circle(cx, cy, r_in * 0.62, fill=_qc("#0a0e14"), stroke=_qc("#dce6f2", 120), lw=1.0)
        s.circle(cx, cy, r_in * 0.40, fill=_qc("#010203"))
    else:
        # Digital optical/coax socket.
        s.circle(cx, cy, r_in, fill=_qc("#090d12"), stroke=_qc(accent, 110), lw=0.9)
        sq = r_in * 1.1
        s.round_rect(cx - sq * 0.5, cy - sq * 0.5, sq, sq, 2.2,
                     fill=_qc("#020406"), stroke=_qc(accent, 190), lw=1.0)
        s.line(cx - sq * 0.34, cy, cx + sq * 0.34, cy, _qc(accent, 110), 1.0)


def _paint_curve_graph(s, w, h, st):
    """Draw EQ / 9-Band Room EQ / Dynamics transfer curve using real openface_mixer.fx math."""
    if w < 24 or h < 20:
        return
    kind = (st["graphKind"] or "eq").lower()
    accent = _qc(st["accentColor"])
    grid_col = _qc(st["gridColor"])
    text_col = _qc(st["textColor"])
    bg_col = _qc(st["bgColor"])
    rate = max(8000.0, float(st["sampleRate"] or 48000))
    params = st["params"] if isinstance(st["params"], dict) else {}
    live_db = _safe_float(st["liveLevelDb"], METER_FLOOR_DB)

    s.round_rect(0.5, 0.5, w - 1.0, h - 1.0, 6.0, fill=bg_col, stroke=grid_col, lw=1.0)
    ml, mr, mt, mb = 30.0, 10.0, 10.0, 18.0
    gw = max(10.0, w - ml - mr)
    gh = max(10.0, h - mt - mb)

    if kind == "dynamics":
        # Compressor / Expander input-output transfer curve (-60..0 dB).
        db_min, db_max = -60.0, 0.0

        def dx(v):
            return ml + max(0.0, min(1.0, (v - db_min) / (db_max - db_min))) * gw

        def dy(v):
            return mt + (1.0 - max(0.0, min(1.0, (v - db_min) / (db_max - db_min)))) * gh

        for v in (-60, -48, -36, -24, -12, 0):
            xx, yy = dx(v), dy(v)
            s.line(xx, mt, xx, mt + gh, grid_col, 0.8)
            s.line(ml, yy, ml + gw, yy, grid_col, 0.8)
            if v in (-60, -36, -12, 0):
                s.draw_text(str(v), xx, mt + gh + 9.0, text_col, size=8.0, mono=True)
            if v in (-48, -24, 0):
                s.draw_text(str(v), ml - 5.0, yy, text_col, size=8.0, mono=True, align="right")

        # 1:1 unity reference diagonal.
        s.line(dx(db_min), dy(db_min), dx(db_max), dy(db_max), _qc(text_col, 65), 1.0)

        # Normalize params with UCX II defaults so partial dicts still render cleanly.
        m_ucx = fx.MODELS["ucx2"]
        ch = fx.default_channel(m_ucx)
        ch["dyn"] = True
        for k, v in params.items():
            if k in ch and v is not None:
                ch[k] = float(v) if not isinstance(ch[k], bool) else bool(v)
        # Allow short keys (cthr/cratio/ethr/eratio/gain) too.
        for short in ("cthr", "cratio", "ethr", "eratio", "gain"):
            if short in params and params[short] is not None:
                ch[f"dyn_{short}"] = float(params[short])

        levels = [db_min + (db_max - db_min) * i / 72.0 for i in range(73)]
        out_db = fx.dynamics_curve(ch, levels)
        pts = [(dx(x), dy(y)) for x, y in zip(levels, out_db)]

        poly = [(dx(db_min), dy(db_min))] + pts + [(dx(db_max), dy(db_min))]
        s.save()
        s.set_clip_rect(ml, mt, gw, gh)
        s.polygon(poly, fill=s.linear_grad(0, mt, 0, mt + gh,
                                           [(0.0, _qc(accent, 68)), (1.0, _qc(accent, 8))]))
        s.polyline(pts, _qc(accent, 85), 4.0)
        s.polyline(pts, accent, 2.0)

        # Threshold handle markers.
        cthr = max(db_min, min(db_max, ch["dyn_cthr"]))
        ethr = max(db_min, min(db_max, ch["dyn_ethr"]))
        cy_c = fx.dynamics_curve(ch, [cthr])[0]
        cy_e = fx.dynamics_curve(ch, [ethr])[0]
        s.circle(dx(cthr), dy(cy_c), 4.0, fill=_qc("#f0b849"), stroke=_qc("#0b0d10"), lw=1.2)
        s.circle(dx(ethr), dy(cy_e), 4.0, fill=_qc("#4db8ff"), stroke=_qc("#0b0d10"), lw=1.2)

        # Live signal dot riding the transfer curve.
        if live_db > db_min + 0.5:
            lx_v = max(db_min, min(db_max, live_db))
            ly_v = fx.dynamics_curve(ch, [lx_v])[0]
            px_d, py_d = dx(lx_v), dy(ly_v)
            s.circle(px_d, py_d, 8.5, fill=s.radial_grad(
                px_d, py_d, 1.0, 8.5, [(0.0, _qc("#58c982", 210)), (1.0, _qc("#58c982", 0))]))
            s.circle(px_d, py_d, 4.2, fill=_qc("#58c982"), stroke=_qc("#ffffff"), lw=1.0)
        s.restore()
        return

    # Frequency response curve (3-band EQ or 9-band Room EQ).
    f_min, f_max = 20.0, 20000.0
    db_lim = 18.0
    log_min, log_max = math.log10(f_min), math.log10(f_max)

    def fx_x(freq):
        return ml + max(0.0, min(1.0, (math.log10(max(f_min, freq)) - log_min) / (log_max - log_min))) * gw

    def fx_y(db):
        return mt + (1.0 - max(-1.0, min(1.0, db / db_lim))) * 0.5 * gh

    for f_tick, flbl in ((50, "50"), (100, "100"), (200, "200"), (500, "500"),
                         (1000, "1k"), (2000, "2k"), (5000, "5k"), (10000, "10k")):
        xx = fx_x(f_tick)
        s.line(xx, mt, xx, mt + gh, grid_col, 0.8)
        s.draw_text(flbl, xx, mt + gh + 9.0, text_col, size=8.0, mono=True)

    for db_tick in (-12, -6, 0, 6, 12):
        yy = fx_y(db_tick)
        s.line(ml, yy, ml + gw, yy, _qc(text_col, 70) if db_tick == 0 else grid_col,
               1.0 if db_tick == 0 else 0.75)
        if db_tick in (-12, 0, 12):
            s.draw_text(f"{db_tick:+d}" if db_tick else "0", ml - 5.0, yy,
                        text_col, size=8.0, mono=True, align="right")

    m_ucx = fx.MODELS["ucx2"]
    n_pts = 96
    freqs = [10.0 ** (log_min + (log_max - log_min) * i / (n_pts - 1)) for i in range(n_pts)]
    band_dots = []

    if kind in ("roomeq", "room_eq"):
        room = fx.default_room(m_ucx)
        room["on"] = True
        bands_in = params.get("bands")
        if isinstance(bands_in, (list, tuple)):
            for i, bobj in enumerate(bands_in):
                if not isinstance(bobj, dict) or i >= fx.ROOM_BANDS:
                    continue
                b = int(bobj.get("band", i + 1))
                if not (1 <= b <= fx.ROOM_BANDS):
                    continue
                if "gain" in bobj and bobj["gain"] is not None:
                    room[f"g{b}"] = float(bobj["gain"])
                if "freq" in bobj and bobj["freq"] is not None:
                    room[f"f{b}"] = float(bobj["freq"])
                if "q" in bobj and bobj["q"] is not None:
                    room[f"q{b}"] = float(bobj["q"])
                if b in fx.ROOM_TYPE_BANDS and "type" in bobj and bobj["type"] is not None:
                    room[f"t{b}"] = int(round(float(bobj["type"])))
        for k, v in params.items():
            if k in room and v is not None:
                if isinstance(room[k], bool):
                    room[k] = bool(v)
                elif isinstance(room[k], int):
                    room[k] = int(round(float(v)))
                else:
                    room[k] = float(v)
        filters = fx.room_filters(room, m_ucx, rate=rate)
        palette = ("#6aa2e8", "#58c982", "#78d6a8", "#e5c279", "#f0b849",
                   "#e89756", "#d97a6c", "#b39dff", "#ff7ad9")
        for b in range(1, fx.ROOM_BANDS + 1):
            band_dots.append((room[f"f{b}"], room[f"g{b}"], palette[(b - 1) % len(palette)]))
    else:
        ch = fx.default_channel(m_ucx)
        ch["eq"] = True
        bands_in = params.get("bands")
        if isinstance(bands_in, (list, tuple)):
            for i, bobj in enumerate(bands_in):
                if not isinstance(bobj, dict) or i >= 3:
                    continue
                b = i + 1
                if "gain" in bobj and bobj["gain"] is not None:
                    ch[f"eq_g{b}"] = float(bobj["gain"])
                if "freq" in bobj and bobj["freq"] is not None:
                    ch[f"eq_f{b}"] = float(bobj["freq"])
                if "q" in bobj and bobj["q"] is not None:
                    ch[f"eq_q{b}"] = float(bobj["q"])
                if b in (1, 3) and "type" in bobj and bobj["type"] is not None:
                    ch[f"eq_t{b}"] = int(round(float(bobj["type"])))
        for k, v in params.items():
            if k in ch and v is not None:
                if isinstance(ch[k], bool):
                    ch[k] = bool(v)
                elif isinstance(ch[k], int):
                    ch[k] = int(round(float(v)))
                else:
                    ch[k] = float(v)
        filters = fx.eq_filters(ch, m_ucx, rate=rate)
        band_dots = [
            (ch["eq_f1"], ch["eq_g1"], "#4db8ff"),
            (ch["eq_f2"], ch["eq_g2"], "#58c982"),
            (ch["eq_f3"], ch["eq_g3"], "#f0b849"),
        ]

    mags = fx.response(filters, freqs, rate=rate) if filters else [0.0] * n_pts
    pts = [(fx_x(f), fx_y(m)) for f, m in zip(freqs, mags)]
    y0 = fx_y(0.0)
    poly = [(pts[0][0], y0)] + pts + [(pts[-1][0], y0)]

    s.save()
    s.set_clip_rect(ml, mt, gw, gh)
    s.polygon(poly, fill=s.linear_grad(0, mt, 0, mt + gh,
                                       [(0.0, _qc(accent, 75)),
                                        (0.5, _qc(accent, 28)),
                                        (1.0, _qc(accent, 8))]))
    s.polyline(pts, _qc(accent, 80), 4.2)
    s.polyline(pts, accent, 2.0)

    for bf, bg, bcol_hex in band_dots:
        bx, by = fx_x(bf), fx_y(bg)
        bcol = _qc(bcol_hex)
        s.circle(bx, by, 7.5, fill=s.radial_grad(
            bx, by, 1.0, 7.5, [(0.0, _qc(bcol, 150)), (1.0, _qc(bcol, 0))]))
        s.circle(bx, by, 3.8, fill=bcol, stroke=_qc("#0b0d10"), lw=1.1)
    s.restore()


def _paint_digicheck(s, w, h, st):
    """Draw RME DigiCheck-inspired multi-channel bridge, vectorscope, correlation, and HUD."""
    if w < 80 or h < 48:
        return
    accent = _qc(st["accentColor"])
    ok_col = _qc(st["okColor"])
    warn_col = _qc(st["warnColor"])
    clip_col = _qc(st["clipColor"])
    bg_col = _qc(st["bgColor"])
    text_col = _qc(st["textColor"])
    dim_col = _qc(st["dimColor"])

    s.round_rect(0.5, 0.5, w - 1.0, h - 1.0, 7.0,
                 fill=bg_col, stroke=_qc(accent, 70), lw=1.0)

    pad = 8.0
    hud_h = 20.0
    bridge_w = max(80.0, (w - 3.0 * pad) * 0.62)
    scope_x = pad + bridge_w + pad
    scope_w = max(60.0, w - scope_x - pad)
    top_y = pad + hud_h + 4.0
    body_h = max(30.0, h - top_y - pad)

    # Top HUD readout.
    max_db = float(st["maxPeakDb"])
    max_str = "-inf dBFS" if max_db <= METER_FLOOR_DB + 0.2 else f"{max_db:+.1f} dBFS"
    hud_col = clip_col if max_db >= -0.2 else (warn_col if max_db >= -6.0 else accent)
    s.draw_text("DIGICHECK", pad + 2.0, pad + hud_h * 0.45,
                accent, size=9.5, bold=True, mono=True, align="left")
    s.draw_text(f"PEAK {max_str}", pad + 92.0, pad + hud_h * 0.45,
                hud_col, size=9.5, bold=True, mono=True, align="left")
    meta = "   ".join(t for t in (st["rateText"], st["dspText"]) if t)
    s.draw_text(meta, w - pad - 2.0, pad + hud_h * 0.45,
                dim_col, size=9.0, mono=True, align="right")
    s.line(pad, top_y - 3.0, w - pad, top_y - 3.0, _qc(accent, 42), 0.9)

    # 1. Left: dynamic Inputs + Outputs peak/RMS bar bridge (batched draw calls + 1 gradient).
    s.round_rect(pad, top_y, bridge_w, body_h, 4.0,
                 fill=_qc("#05080c"), stroke=_qc("#ffffff", 22), lw=0.7)
    in_p, in_r, in_h = st["inPeaks"], st["inRms"], st["inHolds"]
    out_p, out_r, out_h = st["outPeaks"], st["outRms"], st["outHolds"]
    n_in = max(1, int(st.get("nIn", len(in_p) or 20)))
    n_out = max(1, int(st.get("nOut", len(out_p) or 20)))
    total_bars = n_in + n_out
    div_gap = 8.0
    bar_area_x = pad + 6.0
    bar_area_w = max(20.0, bridge_w - 12.0 - div_gap)
    bar_step = bar_area_w / total_bars
    bar_w = max(1.0, bar_step - (0.8 if total_bars > 36 else 1.6))
    bar_top = top_y + 14.0
    bar_h = max(14.0, body_h - 28.0)

    s.draw_text(f"IN 1-{n_in}", bar_area_x + 2.0, top_y + 7.5, dim_col, size=7.5, mono=True, align="left")
    out_start_x = bar_area_x + n_in * bar_step + div_gap
    s.draw_text(f"OUT 1-{n_out}", out_start_x, top_y + 7.5, accent, size=7.5, mono=True, align="left")

    bar_stops = ((0.0, _qc(ok_col, 190)), (0.65, ok_col), (0.86, warn_col), (1.0, clip_col))
    bg_rects = []
    lit_rects = []
    dim_rects = []
    hold_ticks = []
    lbl_step = 8 if total_bars > 44 else 4

    for i in range(total_bars):
        is_out = i >= n_in
        idx = i - n_in if is_out else i
        bx = (out_start_x + idx * bar_step) if is_out else (bar_area_x + idx * bar_step)
        pk = _meter_frac(_safe_seq_float(out_p if is_out else in_p, idx))
        rv = _meter_frac(_safe_seq_float(out_r if is_out else in_r, idx))
        hv = _meter_frac(_safe_seq_float(out_h if is_out else in_h, idx))

        bg_rects.append((bx, bar_top, bar_w, bar_h))
        if pk > 0.004:
            ph = bar_h * pk
            lit_rects.append((bx, bar_top + bar_h - ph, bar_w, ph))
            if rv < pk:
                dim_rects.append((bx, bar_top + bar_h - ph, bar_w, bar_h * (pk - rv)))
        if hv > 0.02:
            hold_ticks.append((bx, bar_top + bar_h * (1.0 - hv), clip_col if hv > 0.96 else text_col))
        if idx % lbl_step == 0:
            s.draw_text(str(idx + 1), bx + bar_w * 0.5, top_y + body_h - 6.5,
                        dim_col, size=6.8, mono=True)

    s.fill_rects(bg_rects, _qc("#111720"))
    if lit_rects:
        # One shared gradient applied once to all lit bars (avoids 30-40 allocs and reused-gradient issues).
        bar_grad = s.linear_grad(0.0, bar_top + bar_h, 0.0, bar_top, bar_stops)
        s.fill_rects(lit_rects, bar_grad)
    if dim_rects:
        s.fill_rects(dim_rects, _qc("#000000", 120))
    for bx, hy, hcol in hold_ticks:
        s.line(bx, hy, bx + bar_w, hy, hcol, 1.3)

    div_x = bar_area_x + n_in * bar_step + div_gap * 0.5
    s.line(div_x, bar_top, div_x, bar_top + bar_h, _qc("#ffffff", 40), 0.9)

    # 2. Right-top: Stereo Lissajous vectorscope / goniometer diamond + live L/R stats.
    corr_h = 26.0
    scope_h = max(32.0, body_h - corr_h - 6.0)
    s.round_rect(scope_x, top_y, scope_w, scope_h, 4.0,
                 fill=_qc("#04080a"), stroke=_qc("#ffffff", 22), lw=0.7)
    has_side_stats = scope_w >= 175.0
    diam_w = scope_w * 0.44 if has_side_stats else scope_w
    scx = scope_x + diam_w * 0.5
    scy = top_y + scope_h * 0.52
    sr = min(diam_w, scope_h) * 0.40
    diamond = [(scx, scy - sr), (scx + sr, scy), (scx, scy + sr), (scx - sr, scy)]
    s.polygon(diamond, fill=_qc("#07120e"), stroke=_qc(ok_col, 70), lw=0.9)
    s.line(scx - sr, scy, scx + sr, scy, _qc(ok_col, 35), 0.7)
    s.line(scx, scy - sr, scx, scy + sr, _qc(ok_col, 35), 0.7)
    s.draw_text("M", scx, scy - sr - 6.0, dim_col, size=6.8, mono=True)
    s.draw_text("S", scx + sr + 7.0, scy, dim_col, size=6.8, mono=True)
    s.draw_text("L", scx - sr * 0.65, scy - sr * 0.65, dim_col, size=6.6, mono=True)
    s.draw_text("R", scx + sr * 0.65, scy - sr * 0.65, dim_col, size=6.6, mono=True)

    # Phosphor trace decay trail.
    traces = st["traces"]
    n_tr = len(traces)
    for ti, pts_norm in enumerate(traces):
        if len(pts_norm) < 2:
            continue
        age_alpha = int(30 + 210 * ((ti + 1) / max(1, n_tr)) ** 1.7)
        pts = [(scx + px_n * sr * 0.92, scy - py_n * sr * 0.92) for px_n, py_n in pts_norm]
        s.polyline(pts, _qc(ok_col, age_alpha), 1.4 if ti == n_tr - 1 else 1.0)

    if has_side_stats:
        sx_t = scope_x + diam_w + 10.0
        s.line(sx_t - 6.0, top_y + 7.0, sx_t - 6.0, top_y + scope_h - 7.0, _qc("#ffffff", 22), 0.8)
        main_l_idx = int(st.get("mainLeftIdx", 0))
        main_r_idx = int(st.get("mainRightIdx", 1))
        l_db = _lin_to_db(_safe_seq_float(out_p, main_l_idx))
        r_db = _lin_to_db(_safe_seq_float(out_p, main_r_idx))
        lr_db = _lin_to_db(max(_safe_seq_float(out_r, main_l_idx), _safe_seq_float(out_r, main_r_idx)))
        l_str = "-inf" if l_db <= METER_FLOOR_DB + 0.2 else f"{l_db:+.1f}"
        r_str = "-inf" if r_db <= METER_FLOOR_DB + 0.2 else f"{r_db:+.1f}"
        rms_str = "-inf" if lr_db <= METER_FLOOR_DB + 0.2 else f"{lr_db:+.1f}"
        row_h = max(12.0, (scope_h - 10.0) / 3.0)
        rx_val = scope_x + scope_w - 10.0
        for ri, (lbl, val, col) in enumerate((
            ("MAIN L", f"{l_str} dB", clip_col if l_db >= -0.2 else text_col),
            ("MAIN R", f"{r_str} dB", clip_col if r_db >= -0.2 else text_col),
            ("RMS", f"{rms_str} dB", accent),
        )):
            ry = top_y + 5.0 + row_h * (ri + 0.5)
            s.draw_text(lbl, sx_t, ry, dim_col, size=7.6, mono=True, align="left")
            s.draw_text(val, rx_val, ry, col, size=8.4, bold=True, mono=True, align="right")

    # 3. Right-bottom: Stereo phase correlation meter (-1 .. 0 .. +1).
    cy_corr = top_y + scope_h + 6.0
    s.round_rect(scope_x, cy_corr, scope_w, corr_h, 4.0,
                 fill=_qc("#05080c"), stroke=_qc("#ffffff", 22), lw=0.7)
    bar_x0 = scope_x + 18.0
    bar_x1 = scope_x + scope_w - 18.0
    bar_mid = (bar_x0 + bar_x1) * 0.5
    bar_y = cy_corr + 10.0
    s.draw_text("-1", scope_x + 9.0, bar_y, clip_col, size=7.2, mono=True)
    s.draw_text("+1", scope_x + scope_w - 9.0, bar_y, ok_col, size=7.2, mono=True)
    s.round_rect(bar_x0, bar_y - 3.0, max(4.0, bar_x1 - bar_x0), 6.0, 2.5,
                 fill=s.linear_grad(bar_x0, 0, bar_x1, 0,
                                    [(0.0, _qc(clip_col, 95)),
                                     (0.5, _qc(warn_col, 95)),
                                     (1.0, _qc(ok_col, 95))]))
    corr = max(-1.0, min(1.0, float(st["correlation"])))
    cx_ind = bar_mid + corr * (bar_x1 - bar_x0) * 0.5
    ind_col = clip_col if corr < -0.2 else (warn_col if corr < 0.2 else ok_col)
    s.line(bar_mid, bar_y - 4.5, bar_mid, bar_y + 4.5, _qc("#ffffff", 95), 0.9)
    s.round_rect(cx_ind - 2.5, bar_y - 5.0, 5.0, 10.0, 1.5, fill=ind_col)
    s.draw_text(f"CORR {corr:+.2f}", scope_x + scope_w * 0.5, cy_corr + corr_h - 5.5,
                dim_col, size=7.0, mono=True)


# ================================================================== meter bridge helpers
def _read_channel_levels(bridge, kind, idx, channels=2):
    """Extract (peakL, peakR, rmsL, rmsR) from a flexible MeterBridge-like object."""
    if bridge is None:
        return (0.0, 0.0, 0.0, 0.0)
    for meth in ("channel_levels", "channelLevels"):
        fn = getattr(bridge, meth, None)
        if callable(fn):
            try:
                res = fn(kind, idx, channels)
                if isinstance(res, (tuple, list)) and len(res) >= 2:
                    pl = _safe_float(res[0])
                    pr = _safe_float(res[1]) if channels > 1 else pl
                    rl = _safe_float(res[2]) if len(res) >= 3 else 0.0
                    rr = _safe_float(res[3]) if len(res) >= 4 else (rl if channels <= 1 else 0.0)
                    return (pl, pr, rl, rr)
            except Exception:
                pass
    pk_arr = getattr(bridge, f"{kind}_peak", None)
    rm_arr = getattr(bridge, f"{kind}_rms", None)
    pl = _safe_seq_float(pk_arr, idx)
    pr = _safe_seq_float(pk_arr, idx + 1) if channels > 1 else pl
    rl = _safe_seq_float(rm_arr, idx)
    rr = _safe_seq_float(rm_arr, idx + 1) if channels > 1 else rl
    return (pl, pr, rl, rr)


def _to_int_pair(val):
    try:
        iv = int(val)
        return iv if iv >= -1 else -1
    except (TypeError, ValueError):
        return None


def _pair_channels(pair_idx):
    p = _to_int_pair(pair_idx)
    if p is None or p < 0:
        return (-1, -1)
    return (p * 2, p * 2 + 1)


def _pair_slice(peak_arr, rms_arr, pair_idx):
    p = _to_int_pair(pair_idx)
    if p is None or p < 0:
        return ((), ())
    base = p * 2
    p_slice = peak_arr[base:] if (peak_arr is not None and 0 <= base < len(peak_arr)) else ()
    r_slice = rms_arr[base:] if (rms_arr is not None and 0 <= base < len(rms_arr)) else ()
    return (p_slice, r_slice)


def _resolve_store(bridge=None):
    """Find the active MixerStore bound directly or exposed as bridge.parent()."""
    if _ACTIVE_STORE is not None and _is_valid_item(_ACTIVE_STORE):
        return _ACTIVE_STORE
    for cand_b in (bridge, _ACTIVE_BRIDGE):
        if cand_b is None or not _is_valid_item(cand_b):
            continue
        for attr in ("store", "_store"):
            st = getattr(cand_b, attr, None)
            if st is not None and _is_valid_item(st):
                return st
        parent_fn = getattr(cand_b, "parent", None)
        if callable(parent_fn):
            try:
                p = parent_fn()
                if p is not None and _is_valid_item(p) and any(
                    hasattr(p, a)
                    for a in ("activeMainPair", "crMainOut", "mainPair",
                              "activePhonesPair", "crPhonesOut", "phonesPair", "_dev", "dev")
                ):
                    return p
            except Exception:
                pass
    return None


def _resolve_dev_phones_pair(store):
    dev = getattr(store, "dev", None) or getattr(store, "_dev", None)
    if dev is None:
        return None
    mode = 1
    try:
        mode = max(1, int(getattr(store, "_mode", 1) or 1))
    except (TypeError, ValueError):
        mode = 1
    fn = getattr(dev, "phones_pair", None)
    if callable(fn):
        try:
            p = _to_int_pair(fn(mode))
            if p is not None and p >= 0:
                return p
        except Exception:
            pass
    for attr in ("phones_pairs", "phones"):
        val = getattr(dev, attr, None)
        if isinstance(val, (list, tuple)) and val:
            p = _to_int_pair(val[0])
            if p is not None:
                return p
        elif isinstance(val, int) and not isinstance(val, bool):
            return val if val >= -1 else -1
    return None


def _resolve_active_pairs(store=None):
    """Return (main_pair, phones_pair) from store active/CR/device metadata.

    Main switches to Speaker B when speakerBOn is True. Returns -1 when unassigned.
    """
    if store is None:
        return (0, -1)

    main_pair = None
    if hasattr(store, "activeMainPair"):
        raw = getattr(store, "activeMainPair", None)
        if raw is not None:
            main_pair = _to_int_pair(raw)
    if main_pair is None:
        spk_b_on = bool(getattr(store, "speakerBOn", False))
        spk_b_avail = bool(getattr(store, "speakerBAvailable", True))
        if spk_b_on and spk_b_avail:
            for attr in ("crSpeakerBOut", "speakerBPair"):
                if hasattr(store, attr):
                    cand = _to_int_pair(getattr(store, attr, None))
                    if cand is not None and cand >= 0:
                        main_pair = cand
                        break
        if main_pair is None:
            for attr in ("crMainOut", "mainPair"):
                if hasattr(store, attr):
                    cand = _to_int_pair(getattr(store, attr, None))
                    if cand is not None:
                        main_pair = cand
                        break
    if main_pair is None:
        main_pair = 0

    phones_pair = None
    if hasattr(store, "activePhonesPair"):
        raw = getattr(store, "activePhonesPair", None)
        if raw is not None:
            phones_pair = _to_int_pair(raw)
    if phones_pair is None:
        for attr in ("crPhonesOut", "phonesPair"):
            if hasattr(store, attr):
                cand = _to_int_pair(getattr(store, attr, None))
                if cand is not None:
                    phones_pair = cand
                    break
    if phones_pair is None:
        phones_pair = _resolve_dev_phones_pair(store)
    if phones_pair is None:
        phones_pair = -1

    return (main_pair, phones_pair)


def _resolve_device_counts(store=None):
    """Return (n_in, n_out) channel counts for the active device (default 20, 20)."""
    dev = None
    mode = 1
    if store is not None:
        dev = getattr(store, "dev", None) or getattr(store, "_dev", None)
        try:
            mode = max(1, int(getattr(store, "_mode", 1) or 1))
        except (TypeError, ValueError):
            mode = 1
    if dev is not None and callable(getattr(dev, "channels", None)):
        try:
            n_in = len(dev.channels("in", mode))
            n_out = len(dev.channels("out", mode))
            if n_in > 0 and n_out > 0:
                return (min(94, n_in), min(94, n_out))
        except Exception:
            pass
    return (20, 20)


def _parse_strip_key(key):
    if not key or not isinstance(key, str) or ":" not in key:
        return (None, -1)
    kind, _, idx_s = key.partition(":")
    try:
        idx = int(idx_s)
    except (TypeError, ValueError):
        return (None, -1)
    if kind not in ("in", "play", "out") or idx < 0:
        return (None, -1)
    return (kind, idx)


def strip_peak_db(key, bridge=None, store=None):
    """Return latest live peak dB for strip key ('in:N', 'play:N', 'out:N'), or METER_FLOOR_DB."""
    kind, idx = _parse_strip_key(key)
    if kind is None:
        return METER_FLOOR_DB
    frame = _LAST_FRAME
    b = bridge if bridge is not None else _ACTIVE_BRIDGE
    if b is not None and callable(getattr(b, "last_peaks", None)):
        try:
            got = b.last_peaks()
            if got and len(got) >= 2 and got[0] is not None:
                src_p, out_p = got[0], got[1]
                if src_p is not None and len(src_p) >= 94:
                    in_p = src_p[:94]
                    play_p = src_p[94:]
                else:
                    in_p = src_p or ()
                    play_p = ()
                frame = (in_p, (), play_p, (), out_p or (), ())
        except Exception:
            pass
    if frame is None:
        return METER_FLOOR_DB
    in_p, _in_r, play_p, _play_r, out_p, _out_r = frame
    if kind == "in":
        lin = _safe_seq_float(in_p, idx)
    elif kind == "play":
        lin = _safe_seq_float(play_p, idx)
    else:
        lin = max(_safe_seq_float(out_p, idx * 2), _safe_seq_float(out_p, idx * 2 + 1))
    return _lin_to_db(lin)


def focused_peak_db(store=None, bridge=None):
    """Return latest live peak dB for store.focusedKey (for DspInspectorPane)."""
    st = store if store is not None else _resolve_store(bridge)
    if st is None:
        return METER_FLOOR_DB
    return strip_peak_db(getattr(st, "focusedKey", ""), bridge=bridge, store=st)


def _side_to_bus(channel_side, main_pair=0, phones_pair=-1):
    s = (channel_side or "main_l").lower()
    ml, mr = _pair_channels(main_pair)
    pl, pr = _pair_channels(phones_pair)
    if s == "main_r":
        return ("out", mr)
    if s == "phones_l":
        return ("out", pl)
    if s == "phones_r":
        return ("out", pr)
    return ("out", ml)


def _install_bridge_visibility_guard(bridge):
    """Suspend MeterBridge analyzer flag while main is hidden so SHM polling stops in tray."""
    flags = getattr(bridge, "_visible_flags", None)
    orig_set_vis = getattr(bridge, "set_visibility", None)
    orig_update = getattr(bridge, "_update_timer", None)
    orig_stop = getattr(bridge, "stop", None)
    if not isinstance(flags, dict) or not callable(orig_set_vis) or not callable(orig_update):
        return None

    try:
        b_ref = weakref.ref(bridge)
    except TypeError:
        return None

    state = {"analyzer_wanted": bool(flags.get("analyzer", False))}

    def _guarded_update():
        b = b_ref()
        if b is None or not _is_valid_item(b):
            return
        if not b._visible_flags.get("main", False):
            if b._visible_flags.get("analyzer", False):
                state["analyzer_wanted"] = True
                b._visible_flags["analyzer"] = False
        want = bool(
            (b._visible_flags.get("main", False) or b._visible_flags.get("mini", False))
            and getattr(b, "_engine", None) is not None
        )
        timer = getattr(b, "_timer", None)
        if timer is None:
            return orig_update()
        if want and not timer.isActive():
            timer.start()
        elif not want and timer.isActive():
            timer.stop()

    def _guarded_set_visibility(main=None, mini=None, analyzer=None):
        b = b_ref()
        if b is None or not _is_valid_item(b):
            return
        if analyzer is not None:
            state["analyzer_wanted"] = bool(analyzer)
        if main is not None:
            b._visible_flags["main"] = bool(main)
        if mini is not None:
            b._visible_flags["mini"] = bool(mini)
        if b._visible_flags.get("main", False):
            b._visible_flags["analyzer"] = state["analyzer_wanted"]
        else:
            b._visible_flags["analyzer"] = False
        _guarded_update()

    def _guarded_stop():
        state["analyzer_wanted"] = False
        return orig_stop()

    bridge._update_timer = _guarded_update
    bridge.set_visibility = _guarded_set_visibility
    if callable(orig_stop):
        bridge.stop = _guarded_stop

    if not flags.get("main", False) and flags.get("analyzer", False):
        _guarded_update()

    def _restore():
        b = b_ref()
        if b is not None and _is_valid_item(b):
            try:
                b._update_timer = orig_update
                b.set_visibility = orig_set_vis
                if callable(orig_stop):
                    b.stop = orig_stop
            except Exception:
                pass

    return _restore


def _on_bridge_tick(*args):
    """Update all weakref-tracked live GPU items when MeterBridge emits a tick."""
    bridge = _ACTIVE_BRIDGE
    if bridge is None:
        return
    if args and isinstance(args[0], dict):
        d = args[0]
        push_meters(
            d.get("in_peak", ()), d.get("in_rms", ()),
            d.get("play_peak", ()), d.get("play_rms", ()),
            d.get("out_peak", ()), d.get("out_rms", ()),
        )
        return
    if len(args) >= 4:
        # MeterBridge listener signature: (src_peak, out_peak, src_rms, out_rms, src_over, out_over)
        src_p, out_p, src_r, out_r = args[0], args[1], args[2], args[3]
        if src_p is not None and len(src_p) >= 94:
            in_p = src_p[:94]
            play_p = src_p[94:]
        else:
            in_p = src_p or ()
            play_p = ()
        if src_r is not None and len(src_r) >= 94:
            in_r = src_r[:94]
            play_r = src_r[94:]
        else:
            in_r = src_r or ()
            play_r = ()
        push_meters(in_p, in_r, play_p, play_r, out_p or (), out_r or ())
        return
    in_p = getattr(bridge, "in_peak", ())
    in_r = getattr(bridge, "in_rms", ())
    play_p = getattr(bridge, "play_peak", ())
    play_r = getattr(bridge, "play_rms", ())
    out_p = getattr(bridge, "out_peak", ())
    out_r = getattr(bridge, "out_rms", ())
    if in_p or out_p or play_p:
        push_meters(in_p, in_r, play_p, play_r, out_p, out_r)
        return
    for item in _iter_live_items():
        try:
            win = item.window()
            if not item.isVisible() or win is None or not win.isVisible():
                continue
            item._sync_from_bridge(bridge)
        except Exception:
            pass


def bind_store(store):
    """Explicitly bind the active MixerStore for dynamic pair/device resolution."""
    global _ACTIVE_STORE
    _ACTIVE_STORE = store


def bind_meter_bridge(bridge, store=None):
    """Register a single listener on `bridge` that drives all live Gpu* items via weakrefs."""
    global _ACTIVE_BRIDGE, _ACTIVE_STORE, _BRIDGE_DETACH, _BRIDGE_GUARD_RESTORE
    if callable(_BRIDGE_DETACH):
        try:
            _BRIDGE_DETACH()
        except Exception:
            pass
    if callable(_BRIDGE_GUARD_RESTORE):
        try:
            _BRIDGE_GUARD_RESTORE()
        except Exception:
            pass
    _BRIDGE_DETACH = None
    _BRIDGE_GUARD_RESTORE = None
    _ACTIVE_BRIDGE = bridge
    _ACTIVE_STORE = store if store is not None else (_resolve_store(bridge) if bridge is not None else None)
    if bridge is None:
        return None

    _BRIDGE_GUARD_RESTORE = _install_bridge_visibility_guard(bridge)

    for sig_name in ("metersUpdated", "levelsUpdated", "updated"):
        sig = getattr(bridge, sig_name, None)
        if sig is not None and hasattr(sig, "connect"):
            try:
                sig.connect(_on_bridge_tick)
                def _detach(s=sig):
                    try:
                        s.disconnect(_on_bridge_tick)
                    except Exception:
                        pass
                _BRIDGE_DETACH = _detach
                return _detach
            except Exception:
                pass

    for meth_name in ("register_listener", "subscribe", "add_listener", "addListener"):
        fn = getattr(bridge, meth_name, None)
        if callable(fn):
            try:
                res = fn(_on_bridge_tick)
                if callable(res):
                    _BRIDGE_DETACH = res
                elif meth_name == "register_listener" and hasattr(bridge, "unregister_listener"):
                    def _detach_reg(b=bridge):
                        try:
                            b.unregister_listener(_on_bridge_tick)
                        except Exception:
                            pass
                    _BRIDGE_DETACH = _detach_reg
                return _BRIDGE_DETACH
            except Exception:
                pass
    return None


def push_meters(in_peak=(), in_rms=(), play_peak=(), play_rms=(), out_peak=(), out_rms=(), store=None):
    """Push one 60 fps meter frame straight to visible live GPU items with zero QML JS overhead."""
    global _LAST_FRAME
    _LAST_FRAME = (in_peak, in_rms, play_peak, play_rms, out_peak, out_rms)
    st = store if store is not None else _resolve_store(_ACTIVE_BRIDGE)
    main_pair, phones_pair = _resolve_active_pairs(st)
    main_l, main_r = _pair_channels(main_pair)
    main_slice = _pair_slice(out_peak, out_rms, main_pair)
    phones_slice = _pair_slice(out_peak, out_rms, phones_pair)
    dev_n_in, dev_n_out = _resolve_device_counts(st)
    buses = {
        "in": (in_peak, in_rms),
        "play": (play_peak, play_rms),
        "out": (out_peak, out_rms),
        "main": (out_peak, out_rms),
        "phones": phones_slice,
    }
    for item in _iter_live_items():
        try:
            win = item.window()
            if not item.isVisible() or win is None or not win.isVisible():
                continue
            kind_name = item._gpu_kind
            if kind_name == "meter":
                if item._bus_kind == "main" and item._chan_index == 0:
                    p_arr, r_arr = main_slice
                    idx = 0
                else:
                    p_arr, r_arr = buses.get(item._bus_kind, ((), ()))
                    idx = item._chan_index
                pl = _safe_seq_float(p_arr, idx)
                pr = _safe_seq_float(p_arr, idx + 1) if item._channels > 1 else pl
                rl = _safe_seq_float(r_arr, idx)
                rr = _safe_seq_float(r_arr, idx + 1) if item._channels > 1 else rl
                item.setLevels(pl, pr, rl, rr)
            elif kind_name == "vu":
                bk, bi = _side_to_bus(item._channel_side, main_pair, phones_pair)
                p_arr, _r = buses.get(bk, ((), ()))
                lin = _safe_seq_float(p_arr, bi)
                item.setLevel(lin, _lin_to_db(lin), lin >= 0.995)
            elif kind_name == "oled":
                item.setLevels(
                    _safe_seq_float(out_peak, main_l),
                    _safe_seq_float(out_peak, main_r),
                    _safe_seq_float(out_rms, main_l),
                    _safe_seq_float(out_rms, main_r),
                )
            elif kind_name == "jack":
                if item._bus_kind == "main" and item._chan_index == 0:
                    p_arr, _r = main_slice
                    idx = 0
                else:
                    p_arr, _r = buses.get(item._bus_kind, ((), ()))
                    idx = item._chan_index
                item.setLevel(_safe_seq_float(p_arr, idx))
            elif kind_name == "digicheck":
                if not item._n_in_explicit and item._n_in != dev_n_in:
                    item._resize_channels(dev_n_in, item._n_out)
                if not item._n_out_explicit and item._n_out != dev_n_out:
                    item._resize_channels(item._n_in, dev_n_out)
                item._set_main_channels(main_l, main_r)
                item.pushFrame(in_peak, in_rms, out_peak, out_rms)
        except Exception:
            pass


# ================================================================== type builder
def _build_classes(use_canvas_painter):
    """Build the 7 QML classes backed by either QCanvasPainterItem or QQuickPaintedItem."""
    if use_canvas_painter:
        BaseItem = QCanvasPainterItem

        class _GpuRenderer(QCanvasPainterItemRenderer):
            def __init__(self, paint_fn):
                super().__init__()
                self._paint_fn = paint_fn
                self._state = None
                self._w = 0.0
                self._h = 0.0

            def synchronize(self, item):
                super().synchronize(item)
                self._state = item._snapshot_state()
                self._w = float(item.width())
                self._h = float(item.height())

            def paint(self, painter):
                if self._state is None or self._w <= 0 or self._h <= 0:
                    return
                painter.save()
                self._paint_fn(_CanvasSurface(painter), self._w, self._h, self._state)
                painter.restore()

        class _DualBase(BaseItem):
            _paint_fn = None

            def __init__(self, parent=None):
                super().__init__(parent)
                self._renderer_ref = None
                self.setFillColor(QColor(0, 0, 0, 0))
                self.setAlphaBlending(True)
                self.setAcceptedMouseButtons(Qt.MouseButton.LeftButton)

            def createItemRenderer(self):
                r = _GpuRenderer(self._paint_fn)
                # Keep a strong Python reference so Shiboken never frees the renderer early.
                self._renderer_ref = r
                return r

            def _request_redraw(self):
                self.update()
    else:
        BaseItem = QQuickPaintedItem

        class _DualBase(BaseItem):
            _paint_fn = None

            def __init__(self, parent=None):
                super().__init__(parent)
                self.setRenderTarget(QQuickPaintedItem.RenderTarget.Image)
                self.setAntialiasing(True)
                self.setOpaquePainting(False)
                self.setFillColor(QColor(0, 0, 0, 0))
                self.setAcceptedMouseButtons(Qt.MouseButton.LeftButton)

            def paint(self, painter):
                w = float(self.width())
                h = float(self.height())
                if w <= 0 or h <= 0 or self._paint_fn is None:
                    return
                self._paint_fn(_QtSurface(painter), w, h, self._snapshot_state())

            def _request_redraw(self):
                self.update()

    # ============================================================ 1. GpuMeterBar
    class GpuMeterBar(_DualBase):
        _gpu_kind = "meter"
        _paint_fn = staticmethod(_paint_meter_bar)

        channelsChanged = Signal()
        orientationChanged = Signal()
        styleNameChanged = Signal()
        busKindChanged = Signal()
        chanIndexChanged = Signal()
        lowColorChanged = Signal()
        midColorChanged = Signal()
        highColorChanged = Signal()
        clipColorChanged = Signal()
        bgColorChanged = Signal()
        holdColorChanged = Signal()
        showRmsChanged = Signal()
        clippedChanged = Signal()
        peakDbChanged = Signal()
        clicked = Signal()

        def __init__(self, parent=None):
            super().__init__(parent)
            spec = theme.current()
            self._channels = 2
            self._orientation = "vertical"
            self._style_name = "obsidian"
            self._bus_kind = "in"
            self._chan_index = 0
            self._low_color = spec.meter_low
            self._mid_color = spec.meter_mid
            self._high_color = spec.meter_high
            self._clip_color = spec.meter_clip
            self._bg_color = spec.meter_bg
            self._hold_color = spec.text
            self._show_rms = True
            self._clipped = False
            self._peak_db = METER_FLOOR_DB
            self._peaks = [0.0, 0.0]
            self._rms = [0.0, 0.0]
            self._holds = [0.0, 0.0]
            self._hold_t = [0.0, 0.0]
            self._clips = [False, False]
            self._last_t = time.monotonic()
            self._last_drawn = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0, False, False)
            self._local_bridge = None
            _register_live_item(self)

        def _snapshot_state(self):
            return {
                "channels": self._channels,
                "orientation": self._orientation,
                "styleName": self._style_name,
                "lowColor": self._low_color,
                "midColor": self._mid_color,
                "highColor": self._high_color,
                "clipColor": self._clip_color,
                "bgColor": self._bg_color,
                "holdColor": self._hold_color,
                "showRms": self._show_rms,
                "clipped": self._clipped,
                "peaks": (self._peaks[0], self._peaks[1]),
                "rms": (self._rms[0], self._rms[1]),
                "holds": (self._holds[0], self._holds[1]),
                "clips": (self._clips[0], self._clips[1]),
            }

        def _sync_from_bridge(self, bridge):
            b = self._local_bridge or bridge
            if b is None:
                return
            pl, pr, rl, rr = _read_channel_levels(b, self._bus_kind, self._chan_index, self._channels)
            self.setLevels(pl, pr, rl, rr)

        def mousePressEvent(self, event):
            self.resetClip()
            self.clicked.emit()
            event.accept()

        @Slot(float, float, float, float)
        @Slot(float, float)
        @Slot(float)
        def setLevels(self, peakL, peakR=0.0, rmsL=0.0, rmsR=0.0):
            now = time.monotonic()
            dt = max(0.004, min(0.2, now - self._last_t))
            self._last_t = now
            fall = _meter_fall_factor(dt)
            in_p = (max(0.0, _safe_float(peakL)), max(0.0, _safe_float(peakR if self._channels > 1 else peakL)))
            in_r = (max(0.0, _safe_float(rmsL)), max(0.0, _safe_float(rmsR if self._channels > 1 else rmsL)))
            changed = False
            new_clip = self._clipped
            for i in range(2):
                np = max(in_p[i], self._peaks[i] * fall)
                if np < 1e-4:
                    np = 0.0
                self._peaks[i] = np
                nr = max(in_r[i], self._rms[i] * fall)
                if nr < 1e-4:
                    nr = 0.0
                self._rms[i] = nr
                if np >= self._holds[i] or now - self._hold_t[i] > HOLD_SECONDS:
                    self._holds[i] = np
                    self._hold_t[i] = now
                if in_p[i] >= 0.995 and not self._clips[i]:
                    self._clips[i] = True
                    new_clip = True
                    changed = True
            new_db = _lin_to_db(max(in_p[0], in_p[1]))
            if new_db > self._peak_db + 0.05:
                self._peak_db = new_db
                self.peakDbChanged.emit()
                changed = True
            if new_clip != self._clipped:
                self._clipped = new_clip
                self.clippedChanged.emit()
                changed = True
            cur = (
                self._peaks[0], self._peaks[1],
                self._rms[0], self._rms[1],
                self._holds[0], self._holds[1],
                self._clips[0], self._clips[1],
            )
            prev = self._last_drawn
            if not changed:
                for idx in range(6):
                    if abs(cur[idx] - prev[idx]) > 0.001 or (cur[idx] == 0.0 and prev[idx] != 0.0):
                        changed = True
                        break
                if not changed and (cur[6] != prev[6] or cur[7] != prev[7]):
                    changed = True
            if changed:
                self._last_drawn = cur
                self._request_redraw()

        @Slot(object)
        def setMeterBridge(self, bridge):
            self._local_bridge = bridge
            if bridge is not None:
                self._sync_from_bridge(bridge)

        @Slot(str, int, int)
        @Slot(str, int)
        def bindChannel(self, kind, idx, channels=2):
            self._bus_kind = str(kind or "in")
            self._chan_index = max(0, int(idx))
            self._channels = max(1, min(2, int(channels)))
            self.busKindChanged.emit()
            self.chanIndexChanged.emit()
            self.channelsChanged.emit()
            self._request_redraw()

        @Slot()
        def resetClip(self):
            self._clipped = False
            self._clips = [False, False]
            self._holds = [0.0, 0.0]
            self._hold_t = [0.0, 0.0]
            self._peak_db = METER_FLOOR_DB
            self._last_drawn = (
                self._peaks[0], self._peaks[1],
                self._rms[0], self._rms[1],
                0.0, 0.0, False, False,
            )
            self.clippedChanged.emit()
            self.peakDbChanged.emit()
            self._request_redraw()

        @Property(int, notify=channelsChanged)
        def channels(self): return self._channels
        @channels.setter
        def channels(self, v):
            v = max(1, min(2, int(v)))
            if v != self._channels:
                self._channels = v
                self.channelsChanged.emit()
                self._request_redraw()

        @Property(str, notify=orientationChanged)
        def orientation(self): return self._orientation
        @orientation.setter
        def orientation(self, v):
            v = str(v)
            if v != self._orientation:
                self._orientation = v
                self.orientationChanged.emit()
                self._request_redraw()

        @Property(str, notify=styleNameChanged)
        def styleName(self): return self._style_name
        @styleName.setter
        def styleName(self, v):
            v = str(v)
            if v != self._style_name:
                self._style_name = v
                self.styleNameChanged.emit()
                self._request_redraw()

        @Property(str, notify=busKindChanged)
        def busKind(self): return self._bus_kind
        @busKind.setter
        def busKind(self, v):
            v = str(v)
            if v != self._bus_kind:
                self._bus_kind = v
                self.busKindChanged.emit()

        @Property(int, notify=chanIndexChanged)
        def chanIndex(self): return self._chan_index
        @chanIndex.setter
        def chanIndex(self, v):
            v = max(0, int(v))
            if v != self._chan_index:
                self._chan_index = v
                self.chanIndexChanged.emit()

        @Property(str, notify=lowColorChanged)
        def lowColor(self): return self._low_color
        @lowColor.setter
        def lowColor(self, v):
            v = str(v)
            if v != self._low_color:
                self._low_color = v
                self.lowColorChanged.emit()
                self._request_redraw()

        @Property(str, notify=midColorChanged)
        def midColor(self): return self._mid_color
        @midColor.setter
        def midColor(self, v):
            v = str(v)
            if v != self._mid_color:
                self._mid_color = v
                self.midColorChanged.emit()
                self._request_redraw()

        @Property(str, notify=highColorChanged)
        def highColor(self): return self._high_color
        @highColor.setter
        def highColor(self, v):
            v = str(v)
            if v != self._high_color:
                self._high_color = v
                self.highColorChanged.emit()
                self._request_redraw()

        @Property(str, notify=clipColorChanged)
        def clipColor(self): return self._clip_color
        @clipColor.setter
        def clipColor(self, v):
            v = str(v)
            if v != self._clip_color:
                self._clip_color = v
                self.clipColorChanged.emit()
                self._request_redraw()

        @Property(str, notify=bgColorChanged)
        def bgColor(self): return self._bg_color
        @bgColor.setter
        def bgColor(self, v):
            v = str(v)
            if v != self._bg_color:
                self._bg_color = v
                self.bgColorChanged.emit()
                self._request_redraw()

        @Property(str, notify=holdColorChanged)
        def holdColor(self): return self._hold_color
        @holdColor.setter
        def holdColor(self, v):
            v = str(v)
            if v != self._hold_color:
                self._hold_color = v
                self.holdColorChanged.emit()
                self._request_redraw()

        @Property(bool, notify=showRmsChanged)
        def showRms(self): return self._show_rms
        @showRms.setter
        def showRms(self, v):
            v = bool(v)
            if v != self._show_rms:
                self._show_rms = v
                self.showRmsChanged.emit()
                self._request_redraw()

        @Property(bool, notify=clippedChanged)
        def clipped(self): return self._clipped
        @clipped.setter
        def clipped(self, v):
            v = bool(v)
            if v != self._clipped:
                self._clipped = v
                self._clips = [v, v]
                self.clippedChanged.emit()
                self._request_redraw()

        @Property(float, notify=peakDbChanged)
        def peakDb(self): return self._peak_db
        @peakDb.setter
        def peakDb(self, v):
            v = _safe_float(v, METER_FLOOR_DB)
            if abs(v - self._peak_db) > 0.01:
                self._peak_db = v
                self.peakDbChanged.emit()

    # ============================================================ 2. GpuAnalogVuMeter
    class GpuAnalogVuMeter(_DualBase):
        _gpu_kind = "vu"
        _paint_fn = staticmethod(_paint_analog_vu)

        labelChanged = Signal()
        channelSideChanged = Signal()
        levelLinearChanged = Signal()
        peakDbChanged = Signal()
        clippedChanged = Signal()
        accentColorChanged = Signal()
        lampColorChanged = Signal()
        clipColorChanged = Signal()
        clicked = Signal()

        def __init__(self, parent=None):
            super().__init__(parent)
            self._label = "MAIN L"
            self._channel_side = "main_l"
            self._level_linear = 0.0
            self._needle = 0.0
            self._peak_db = METER_FLOOR_DB
            self._clipped = False
            self._accent_color = "#f1bc96"
            self._lamp_color = "#f5cf8b"
            self._clip_color = "#d95b48"
            self._last_t = time.monotonic()
            self._last_drawn_needle = 0.0
            self._last_drawn_clip = False
            _register_live_item(self)

        def _snapshot_state(self):
            return {
                "label": self._label,
                "needle": self._needle,
                "clipped": self._clipped,
                "accentColor": self._accent_color,
                "lampColor": self._lamp_color,
                "clipColor": self._clip_color,
            }

        def _sync_from_bridge(self, bridge):
            main_pair, phones_pair = _resolve_active_pairs(_resolve_store(bridge))
            bk, bi = _side_to_bus(self._channel_side, main_pair, phones_pair)
            pl, _pr, _rl, _rr = _read_channel_levels(bridge, bk, bi, 1)
            self.setLevel(pl, _lin_to_db(pl), pl >= 0.995)

        def _apply_ballistics(self, lin):
            now = time.monotonic()
            dt = max(0.004, min(0.25, now - self._last_t))
            self._last_t = now
            db = _lin_to_db(lin)
            # Map -23..+3 VU (0 VU at -12 dBFS nominal, +3 VU near 0 dBFS) onto [0..1].
            target = max(0.0, min(1.0, (db + 35.0) / 38.0))
            if target > self._needle:
                alpha = 1.0 - math.exp(-dt * 14.0)
            else:
                alpha = 1.0 - math.exp(-dt * 5.2)
            self._needle += (target - self._needle) * alpha
            if abs(target - self._needle) < 0.002:
                self._needle = target

        def mousePressEvent(self, event):
            self.resetClip()
            self.clicked.emit()
            event.accept()

        @Slot(float, float, bool)
        @Slot(float)
        def setLevel(self, lin, peakDb=METER_FLOOR_DB, clipped=False):
            lv = max(0.0, _safe_float(lin))
            was_clipped = self._clipped
            self._level_linear = lv
            self._apply_ballistics(lv)
            pdb = _safe_float(peakDb, _lin_to_db(lv))
            if pdb > self._peak_db:
                self._peak_db = pdb
                self.peakDbChanged.emit()
            if clipped and not self._clipped:
                self._clipped = True
                self.clippedChanged.emit()
            needle_moved = (
                abs(self._needle - self._last_drawn_needle) > 0.002
                or (self._needle == 0.0 and self._last_drawn_needle != 0.0)
            )
            clip_changed = self._clipped != self._last_drawn_clip or (clipped and not was_clipped)
            if needle_moved or clip_changed:
                self._last_drawn_needle = self._needle
                self._last_drawn_clip = self._clipped
                self.levelLinearChanged.emit()
                self._request_redraw()

        @Slot()
        def resetClip(self):
            self._clipped = False
            self._peak_db = METER_FLOOR_DB
            self._last_drawn_clip = False
            self.clippedChanged.emit()
            self.peakDbChanged.emit()
            self._request_redraw()

        @Property(str, notify=labelChanged)
        def label(self): return self._label
        @label.setter
        def label(self, v):
            v = str(v)
            if v != self._label:
                self._label = v
                self.labelChanged.emit()
                self._request_redraw()

        @Property(str, notify=channelSideChanged)
        def channelSide(self): return self._channel_side
        @channelSide.setter
        def channelSide(self, v):
            v = str(v)
            if v != self._channel_side:
                self._channel_side = v
                self.channelSideChanged.emit()

        @Property(float, notify=levelLinearChanged)
        def levelLinear(self): return self._level_linear
        @levelLinear.setter
        def levelLinear(self, v):
            lv = max(0.0, _safe_float(v))
            self._level_linear = lv
            self._needle = max(0.0, min(1.0, (_lin_to_db(lv) + 35.0) / 38.0))
            if lv >= 0.995 and not self._clipped:
                self._clipped = True
                self.clippedChanged.emit()
            self.levelLinearChanged.emit()
            self._request_redraw()

        @Property(float, notify=peakDbChanged)
        def peakDb(self): return self._peak_db
        @peakDb.setter
        def peakDb(self, v):
            v = _safe_float(v, METER_FLOOR_DB)
            if abs(v - self._peak_db) > 0.01:
                self._peak_db = v
                self.peakDbChanged.emit()

        @Property(bool, notify=clippedChanged)
        def clipped(self): return self._clipped
        @clipped.setter
        def clipped(self, v):
            v = bool(v)
            if v != self._clipped:
                self._clipped = v
                self.clippedChanged.emit()
                self._request_redraw()

        @Property(str, notify=accentColorChanged)
        def accentColor(self): return self._accent_color
        @accentColor.setter
        def accentColor(self, v):
            v = str(v)
            if v != self._accent_color:
                self._accent_color = v
                self.accentColorChanged.emit()
                self._request_redraw()

        @Property(str, notify=lampColorChanged)
        def lampColor(self): return self._lamp_color
        @lampColor.setter
        def lampColor(self, v):
            v = str(v)
            if v != self._lamp_color:
                self._lamp_color = v
                self.lampColorChanged.emit()
                self._request_redraw()

        @Property(str, notify=clipColorChanged)
        def clipColor(self): return self._clip_color
        @clipColor.setter
        def clipColor(self, v):
            v = str(v)
            if v != self._clip_color:
                self._clip_color = v
                self.clipColorChanged.emit()
                self._request_redraw()

    # ============================================================ 3. GpuUcx2Oled
    class GpuUcx2Oled(_DualBase):
        _gpu_kind = "oled"
        _paint_fn = staticmethod(_paint_ucx2_oled)

        channelNameChanged = Signal()
        channelSubChanged = Signal()
        valueTextChanged = Signal()
        unitTextChanged = Signal()
        modeTagChanged = Signal()
        rateTextChanged = Signal()
        clockTextChanged = Signal()
        dspTextChanged = Signal()
        flagsListChanged = Signal()
        levelLChanged = Signal()
        levelRChanged = Signal()
        rmsLChanged = Signal()
        rmsRChanged = Signal()
        accentColorChanged = Signal()
        amberColorChanged = Signal()
        dangerColorChanged = Signal()

        def __init__(self, parent=None):
            super().__init__(parent)
            self._channel_name = "MAIN OUT"
            self._channel_sub = "AN 1/2"
            self._value_text = "0.0"
            self._unit_text = "dB"
            self._mode_tag = "SUBMIX"
            self._rate_text = "48 kHz"
            self._clock_text = "INT"
            self._dsp_text = "DSP 12%"
            self._flags_list = []
            self._peaks = [0.0, 0.0]
            self._rms = [0.0, 0.0]
            self._holds = [0.0, 0.0]
            self._hold_t = [0.0, 0.0]
            self._accent_color = "#4db8ff"
            self._amber_color = "#f0b849"
            self._danger_color = "#ff5c5c"
            self._last_t = time.monotonic()
            self._last_drawn = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
            _register_live_item(self)

        def _snapshot_state(self):
            return {
                "channelName": self._channel_name,
                "channelSub": self._channel_sub,
                "valueText": self._value_text,
                "unitText": self._unit_text,
                "modeTag": self._mode_tag,
                "rateText": self._rate_text,
                "clockText": self._clock_text,
                "dspText": self._dsp_text,
                "flagsList": list(self._flags_list),
                "peaks": (self._peaks[0], self._peaks[1]),
                "rms": (self._rms[0], self._rms[1]),
                "holds": (self._holds[0], self._holds[1]),
                "accentColor": self._accent_color,
                "amberColor": self._amber_color,
                "dangerColor": self._danger_color,
            }

        def _sync_from_bridge(self, bridge):
            main_pair, _phones_pair = _resolve_active_pairs(_resolve_store(bridge))
            ml, _mr = _pair_channels(main_pair)
            if ml < 0:
                self.setLevels(0.0, 0.0, 0.0, 0.0)
                return
            pl, pr, rl, rr = _read_channel_levels(bridge, "out", ml, 2)
            self.setLevels(pl, pr, rl, rr)

        @Slot(float, float, float, float)
        @Slot(float, float)
        def setLevels(self, peakL, peakR=0.0, rmsL=0.0, rmsR=0.0):
            now = time.monotonic()
            dt = max(0.004, min(0.2, now - self._last_t))
            self._last_t = now
            fall = _meter_fall_factor(dt)
            in_p = (max(0.0, _safe_float(peakL)), max(0.0, _safe_float(peakR)))
            in_r = (max(0.0, _safe_float(rmsL)), max(0.0, _safe_float(rmsR)))
            for i in range(2):
                np = max(in_p[i], self._peaks[i] * fall)
                nr = max(in_r[i], self._rms[i] * fall)
                if np < 1e-4:
                    np = 0.0
                if nr < 1e-4:
                    nr = 0.0
                self._peaks[i] = np
                self._rms[i] = nr
                if np >= self._holds[i] or now - self._hold_t[i] > HOLD_SECONDS:
                    self._holds[i] = np
                    self._hold_t[i] = now
            cur = (
                self._peaks[0], self._peaks[1],
                self._rms[0], self._rms[1],
                self._holds[0], self._holds[1],
            )
            prev = self._last_drawn
            changed = any(
                abs(cur[i] - prev[i]) > 0.002 or (cur[i] == 0.0 and prev[i] != 0.0)
                for i in range(6)
            )
            if changed:
                self._last_drawn = cur
                self._request_redraw()

        @Slot()
        def resetClip(self):
            self._holds = [0.0, 0.0]
            self._hold_t = [0.0, 0.0]
            self._last_drawn = (self._peaks[0], self._peaks[1], self._rms[0], self._rms[1], 0.0, 0.0)
            self._request_redraw()

        @Property(str, notify=channelNameChanged)
        def channelName(self): return self._channel_name
        @channelName.setter
        def channelName(self, v):
            v = str(v)
            if v != self._channel_name:
                self._channel_name = v
                self.channelNameChanged.emit()
                self._request_redraw()

        @Property(str, notify=channelSubChanged)
        def channelSub(self): return self._channel_sub
        @channelSub.setter
        def channelSub(self, v):
            v = str(v)
            if v != self._channel_sub:
                self._channel_sub = v
                self.channelSubChanged.emit()
                self._request_redraw()

        @Property(str, notify=valueTextChanged)
        def valueText(self): return self._value_text
        @valueText.setter
        def valueText(self, v):
            v = str(v)
            if v != self._value_text:
                self._value_text = v
                self.valueTextChanged.emit()
                self._request_redraw()

        @Property(str, notify=unitTextChanged)
        def unitText(self): return self._unit_text
        @unitText.setter
        def unitText(self, v):
            v = str(v)
            if v != self._unit_text:
                self._unit_text = v
                self.unitTextChanged.emit()
                self._request_redraw()

        @Property(str, notify=modeTagChanged)
        def modeTag(self): return self._mode_tag
        @modeTag.setter
        def modeTag(self, v):
            v = str(v)
            if v != self._mode_tag:
                self._mode_tag = v
                self.modeTagChanged.emit()
                self._request_redraw()

        @Property(str, notify=rateTextChanged)
        def rateText(self): return self._rate_text
        @rateText.setter
        def rateText(self, v):
            v = str(v)
            if v != self._rate_text:
                self._rate_text = v
                self.rateTextChanged.emit()
                self._request_redraw()

        @Property(str, notify=clockTextChanged)
        def clockText(self): return self._clock_text
        @clockText.setter
        def clockText(self, v):
            v = str(v)
            if v != self._clock_text:
                self._clock_text = v
                self.clockTextChanged.emit()
                self._request_redraw()

        @Property(str, notify=dspTextChanged)
        def dspText(self): return self._dsp_text
        @dspText.setter
        def dspText(self, v):
            v = str(v)
            if v != self._dsp_text:
                self._dsp_text = v
                self.dspTextChanged.emit()
                self._request_redraw()

        @Property("QVariantList", notify=flagsListChanged)
        def flagsList(self): return self._flags_list
        @flagsList.setter
        def flagsList(self, v):
            self._flags_list = list(v) if isinstance(v, (list, tuple)) else []
            self.flagsListChanged.emit()
            self._request_redraw()

        @Property(float, notify=levelLChanged)
        def levelL(self): return self._peaks[0]
        @levelL.setter
        def levelL(self, v):
            v = max(0.0, _safe_float(v))
            self._peaks[0] = v
            self._holds[0] = max(self._holds[0], v)
            self.levelLChanged.emit()
            self._request_redraw()

        @Property(float, notify=levelRChanged)
        def levelR(self): return self._peaks[1]
        @levelR.setter
        def levelR(self, v):
            v = max(0.0, _safe_float(v))
            self._peaks[1] = v
            self._holds[1] = max(self._holds[1], v)
            self.levelRChanged.emit()
            self._request_redraw()

        @Property(float, notify=rmsLChanged)
        def rmsL(self): return self._rms[0]
        @rmsL.setter
        def rmsL(self, v):
            self._rms[0] = max(0.0, _safe_float(v))
            self.rmsLChanged.emit()
            self._request_redraw()

        @Property(float, notify=rmsRChanged)
        def rmsR(self): return self._rms[1]
        @rmsR.setter
        def rmsR(self, v):
            self._rms[1] = max(0.0, _safe_float(v))
            self.rmsRChanged.emit()
            self._request_redraw()

        @Property(str, notify=accentColorChanged)
        def accentColor(self): return self._accent_color
        @accentColor.setter
        def accentColor(self, v):
            v = str(v)
            if v != self._accent_color:
                self._accent_color = v
                self.accentColorChanged.emit()
                self._request_redraw()

        @Property(str, notify=amberColorChanged)
        def amberColor(self): return self._amber_color
        @amberColor.setter
        def amberColor(self, v):
            v = str(v)
            if v != self._amber_color:
                self._amber_color = v
                self.amberColorChanged.emit()
                self._request_redraw()

        @Property(str, notify=dangerColorChanged)
        def dangerColor(self): return self._danger_color
        @dangerColor.setter
        def dangerColor(self, v):
            v = str(v)
            if v != self._danger_color:
                self._danger_color = v
                self.dangerColorChanged.emit()
                self._request_redraw()

    # ============================================================ 4. GpuRotaryDial
    class GpuRotaryDial(_DualBase):
        _gpu_kind = "dial"
        _paint_fn = staticmethod(_paint_rotary_dial)

        styleNameChanged = Signal()
        valueChanged = Signal()
        minValueChanged = Signal()
        maxValueChanged = Signal()
        defaultValueChanged = Signal()
        bipolarChanged = Signal()
        logarithmicChanged = Signal()
        accentColorChanged = Signal()
        ringColorChanged = Signal()
        bodyTopChanged = Signal()
        bodyBotChanged = Signal()
        textColorChanged = Signal()
        disabledChanged = Signal()

        def __init__(self, parent=None):
            super().__init__(parent)
            spec = theme.current()
            self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            self._style_name = "ucx2_encoder"
            self._value = 0.0
            self._min_value = 0.0
            self._max_value = 1.0
            self._default_value = 0.0
            self._bipolar = False
            self._logarithmic = False
            self._accent_color = spec.accent
            self._ring_color = "#222933"
            self._body_top = spec.knob_top
            self._body_bot = spec.knob_bot
            self._text_color = spec.text
            self._disabled = False

        def _snapshot_state(self):
            return {
                "styleName": self._style_name,
                "value": self._value,
                "minValue": self._min_value,
                "maxValue": self._max_value,
                "defaultValue": self._default_value,
                "bipolar": self._bipolar,
                "logarithmic": self._logarithmic,
                "accentColor": self._accent_color,
                "ringColor": self._ring_color,
                "bodyTop": self._body_top,
                "bodyBot": self._body_bot,
                "textColor": self._text_color,
                "disabled": self._disabled,
            }

        @Property(str, notify=styleNameChanged)
        def styleName(self): return self._style_name
        @styleName.setter
        def styleName(self, v):
            v = str(v)
            if v != self._style_name:
                self._style_name = v
                self.styleNameChanged.emit()
                self._request_redraw()

        @Property(float, notify=valueChanged)
        def value(self): return self._value
        @value.setter
        def value(self, v):
            v = _safe_float(v)
            if abs(v - self._value) > 1e-5:
                self._value = v
                self.valueChanged.emit()
                self._request_redraw()

        @Property(float, notify=minValueChanged)
        def minValue(self): return self._min_value
        @minValue.setter
        def minValue(self, v):
            v = _safe_float(v)
            if v != self._min_value:
                self._min_value = v
                self.minValueChanged.emit()
                self._request_redraw()

        @Property(float, notify=maxValueChanged)
        def maxValue(self): return self._max_value
        @maxValue.setter
        def maxValue(self, v):
            v = _safe_float(v, 1.0)
            if v != self._max_value:
                self._max_value = v
                self.maxValueChanged.emit()
                self._request_redraw()

        @Property(float, notify=defaultValueChanged)
        def defaultValue(self): return self._default_value
        @defaultValue.setter
        def defaultValue(self, v):
            v = _safe_float(v)
            if v != self._default_value:
                self._default_value = v
                self.defaultValueChanged.emit()

        @Property(bool, notify=bipolarChanged)
        def bipolar(self): return self._bipolar
        @bipolar.setter
        def bipolar(self, v):
            v = bool(v)
            if v != self._bipolar:
                self._bipolar = v
                self.bipolarChanged.emit()
                self._request_redraw()

        @Property(bool, notify=logarithmicChanged)
        def logarithmic(self): return self._logarithmic
        @logarithmic.setter
        def logarithmic(self, v):
            v = bool(v)
            if v != self._logarithmic:
                self._logarithmic = v
                self.logarithmicChanged.emit()
                self._request_redraw()

        @Property(str, notify=accentColorChanged)
        def accentColor(self): return self._accent_color
        @accentColor.setter
        def accentColor(self, v):
            v = str(v)
            if v != self._accent_color:
                self._accent_color = v
                self.accentColorChanged.emit()
                self._request_redraw()

        @Property(str, notify=ringColorChanged)
        def ringColor(self): return self._ring_color
        @ringColor.setter
        def ringColor(self, v):
            v = str(v)
            if v != self._ring_color:
                self._ring_color = v
                self.ringColorChanged.emit()
                self._request_redraw()

        @Property(str, notify=bodyTopChanged)
        def bodyTop(self): return self._body_top
        @bodyTop.setter
        def bodyTop(self, v):
            v = str(v)
            if v != self._body_top:
                self._body_top = v
                self.bodyTopChanged.emit()
                self._request_redraw()

        @Property(str, notify=bodyBotChanged)
        def bodyBot(self): return self._body_bot
        @bodyBot.setter
        def bodyBot(self, v):
            v = str(v)
            if v != self._body_bot:
                self._body_bot = v
                self.bodyBotChanged.emit()
                self._request_redraw()

        @Property(str, notify=textColorChanged)
        def textColor(self): return self._text_color
        @textColor.setter
        def textColor(self, v):
            v = str(v)
            if v != self._text_color:
                self._text_color = v
                self.textColorChanged.emit()
                self._request_redraw()

        @Property(bool, notify=disabledChanged)
        def disabled(self): return self._disabled
        @disabled.setter
        def disabled(self, v):
            v = bool(v)
            if v != self._disabled:
                self._disabled = v
                self.disabledChanged.emit()
                self._request_redraw()

    # ============================================================ 5. GpuJackSocket
    class GpuJackSocket(_DualBase):
        _gpu_kind = "jack"
        _paint_fn = staticmethod(_paint_jack_socket)

        jackKindChanged = Signal()
        levelChanged = Signal()
        focusedChanged = Signal()
        accentColorChanged = Signal()
        lowColorChanged = Signal()
        highColorChanged = Signal()
        clipColorChanged = Signal()
        busKindChanged = Signal()
        chanIndexChanged = Signal()

        def __init__(self, parent=None):
            super().__init__(parent)
            self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            self._jack_kind = "combo"
            self._level = 0.0
            self._focused = False
            self._accent_color = "#4db8ff"
            self._low_color = "#4cd98c"
            self._high_color = "#f0b849"
            self._clip_color = "#ff5c5c"
            self._bus_kind = "in"
            self._chan_index = 0
            _register_live_item(self)

        def _snapshot_state(self):
            return {
                "jackKind": self._jack_kind,
                "level": self._level,
                "focused": self._focused,
                "accentColor": self._accent_color,
                "lowColor": self._low_color,
                "highColor": self._high_color,
                "clipColor": self._clip_color,
            }

        def _sync_from_bridge(self, bridge):
            pl, _pr, _rl, _rr = _read_channel_levels(bridge, self._bus_kind, self._chan_index, 1)
            self.setLevel(pl)

        @Slot(float)
        def setLevel(self, level):
            lv = max(0.0, _safe_float(level))
            nv = max(lv, self._level * 0.88)
            if nv < 1e-4:
                nv = 0.0
            if abs(nv - self._level) > 0.002 or (nv == 0.0 and self._level != 0.0):
                self._level = nv
                self.levelChanged.emit()
                self._request_redraw()

        @Slot(str, int)
        def bindChannel(self, kind, idx):
            self._bus_kind = str(kind or "in")
            self._chan_index = max(0, int(idx))
            self.busKindChanged.emit()
            self.chanIndexChanged.emit()

        @Property(str, notify=jackKindChanged)
        def jackKind(self): return self._jack_kind
        @jackKind.setter
        def jackKind(self, v):
            v = str(v)
            if v != self._jack_kind:
                self._jack_kind = v
                self.jackKindChanged.emit()
                self._request_redraw()

        @Property(float, notify=levelChanged)
        def level(self): return self._level
        @level.setter
        def level(self, v):
            lv = max(0.0, _safe_float(v))
            if abs(lv - self._level) > 0.001:
                self._level = lv
                self.levelChanged.emit()
                self._request_redraw()

        @Property(bool, notify=focusedChanged)
        def focused(self): return self._focused
        @focused.setter
        def focused(self, v):
            v = bool(v)
            if v != self._focused:
                self._focused = v
                self.focusedChanged.emit()
                self._request_redraw()

        @Property(str, notify=accentColorChanged)
        def accentColor(self): return self._accent_color
        @accentColor.setter
        def accentColor(self, v):
            v = str(v)
            if v != self._accent_color:
                self._accent_color = v
                self.accentColorChanged.emit()
                self._request_redraw()

        @Property(str, notify=lowColorChanged)
        def lowColor(self): return self._low_color
        @lowColor.setter
        def lowColor(self, v):
            v = str(v)
            if v != self._low_color:
                self._low_color = v
                self.lowColorChanged.emit()
                self._request_redraw()

        @Property(str, notify=highColorChanged)
        def highColor(self): return self._high_color
        @highColor.setter
        def highColor(self, v):
            v = str(v)
            if v != self._high_color:
                self._high_color = v
                self.highColorChanged.emit()
                self._request_redraw()

        @Property(str, notify=clipColorChanged)
        def clipColor(self): return self._clip_color
        @clipColor.setter
        def clipColor(self, v):
            v = str(v)
            if v != self._clip_color:
                self._clip_color = v
                self.clipColorChanged.emit()
                self._request_redraw()

        @Property(str, notify=busKindChanged)
        def busKind(self): return self._bus_kind
        @busKind.setter
        def busKind(self, v):
            v = str(v)
            if v != self._bus_kind:
                self._bus_kind = v
                self.busKindChanged.emit()

        @Property(int, notify=chanIndexChanged)
        def chanIndex(self): return self._chan_index
        @chanIndex.setter
        def chanIndex(self, v):
            v = max(0, int(v))
            if v != self._chan_index:
                self._chan_index = v
                self.chanIndexChanged.emit()

    # ============================================================ 6. GpuCurveGraph
    class GpuCurveGraph(_DualBase):
        _gpu_kind = "curve"
        _paint_fn = staticmethod(_paint_curve_graph)

        graphKindChanged = Signal()
        paramsChanged = Signal()
        accentColorChanged = Signal()
        gridColorChanged = Signal()
        textColorChanged = Signal()
        bgColorChanged = Signal()
        sampleRateChanged = Signal()
        liveLevelDbChanged = Signal()

        def __init__(self, parent=None):
            super().__init__(parent)
            spec = theme.current()
            self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            self._graph_kind = "eq"
            self._params = {}
            self._accent_color = spec.accent
            self._grid_color = "#262c36"
            self._text_color = spec.dim
            self._bg_color = spec.well
            self._sample_rate = 48000
            self._live_level_db = METER_FLOOR_DB

        def _snapshot_state(self):
            return {
                "graphKind": self._graph_kind,
                "params": dict(self._params),
                "accentColor": self._accent_color,
                "gridColor": self._grid_color,
                "textColor": self._text_color,
                "bgColor": self._bg_color,
                "sampleRate": self._sample_rate,
                "liveLevelDb": self._live_level_db,
            }

        @Property(str, notify=graphKindChanged)
        def graphKind(self): return self._graph_kind
        @graphKind.setter
        def graphKind(self, v):
            v = str(v)
            if v != self._graph_kind:
                self._graph_kind = v
                self.graphKindChanged.emit()
                self._request_redraw()

        @Property("QVariantMap", notify=paramsChanged)
        def params(self): return self._params
        @params.setter
        def params(self, v):
            self._params = dict(v) if isinstance(v, dict) else {}
            self.paramsChanged.emit()
            self._request_redraw()

        @Property(str, notify=accentColorChanged)
        def accentColor(self): return self._accent_color
        @accentColor.setter
        def accentColor(self, v):
            v = str(v)
            if v != self._accent_color:
                self._accent_color = v
                self.accentColorChanged.emit()
                self._request_redraw()

        @Property(str, notify=gridColorChanged)
        def gridColor(self): return self._grid_color
        @gridColor.setter
        def gridColor(self, v):
            v = str(v)
            if v != self._grid_color:
                self._grid_color = v
                self.gridColorChanged.emit()
                self._request_redraw()

        @Property(str, notify=textColorChanged)
        def textColor(self): return self._text_color
        @textColor.setter
        def textColor(self, v):
            v = str(v)
            if v != self._text_color:
                self._text_color = v
                self.textColorChanged.emit()
                self._request_redraw()

        @Property(str, notify=bgColorChanged)
        def bgColor(self): return self._bg_color
        @bgColor.setter
        def bgColor(self, v):
            v = str(v)
            if v != self._bg_color:
                self._bg_color = v
                self.bgColorChanged.emit()
                self._request_redraw()

        @Property(int, notify=sampleRateChanged)
        def sampleRate(self): return self._sample_rate
        @sampleRate.setter
        def sampleRate(self, v):
            v = max(8000, int(v))
            if v != self._sample_rate:
                self._sample_rate = v
                self.sampleRateChanged.emit()
                self._request_redraw()

        @Property(float, notify=liveLevelDbChanged)
        def liveLevelDb(self): return self._live_level_db
        @liveLevelDb.setter
        def liveLevelDb(self, v):
            v = _safe_float(v, METER_FLOOR_DB)
            if abs(v - self._live_level_db) > 0.1:
                self._live_level_db = v
                self.liveLevelDbChanged.emit()
                self._request_redraw()

    # ============================================================ 7. GpuDigiCheckAnalyzer
    class GpuDigiCheckAnalyzer(_DualBase):
        _gpu_kind = "digicheck"
        _paint_fn = staticmethod(_paint_digicheck)

        accentColorChanged = Signal()
        okColorChanged = Signal()
        warnColorChanged = Signal()
        clipColorChanged = Signal()
        bgColorChanged = Signal()
        textColorChanged = Signal()
        dimColorChanged = Signal()
        rateTextChanged = Signal()
        dspTextChanged = Signal()
        nInChanged = Signal()
        nOutChanged = Signal()

        def __init__(self, parent=None):
            super().__init__(parent)
            spec = theme.current()
            self.setAcceptedMouseButtons(Qt.MouseButton.LeftButton)
            self._accent_color = spec.accent
            self._ok_color = spec.ok
            self._warn_color = spec.warn
            self._clip_color = spec.danger
            self._bg_color = spec.well
            self._text_color = spec.text
            self._dim_color = spec.dim
            self._rate_text = "48 kHz"
            self._dsp_text = "DSP 12%"
            init_in, init_out = _resolve_device_counts(_resolve_store(_ACTIVE_BRIDGE))
            self._n_in = init_in
            self._n_out = init_out
            self._n_in_explicit = False
            self._n_out_explicit = False
            self._main_l_idx = 0
            self._main_r_idx = 1
            self._in_peaks = [0.0] * self._n_in
            self._in_rms = [0.0] * self._n_in
            self._in_holds = [0.0] * self._n_in
            self._in_hold_t = [0.0] * self._n_in
            self._out_peaks = [0.0] * self._n_out
            self._out_rms = [0.0] * self._n_out
            self._out_holds = [0.0] * self._n_out
            self._out_hold_t = [0.0] * self._n_out
            self._max_peak_db = METER_FLOOR_DB
            self._correlation = 0.0
            self._phase = 0.0
            self._traces = []
            self._last_t = time.monotonic()
            self._last_drawn_in = (0.0,) * self._n_in
            self._last_drawn_in_r = (0.0,) * self._n_in
            self._last_drawn_in_h = (0.0,) * self._n_in
            self._last_drawn_out = (0.0,) * self._n_out
            self._last_drawn_out_r = (0.0,) * self._n_out
            self._last_drawn_out_h = (0.0,) * self._n_out
            self._last_drawn_max_db = METER_FLOOR_DB
            self._last_drawn_corr = 0.0
            self._last_drawn_trace_count = 0
            _register_live_item(self)

        def _resize_channels(self, new_in, new_out):
            ni = max(1, min(94, int(new_in)))
            no = max(1, min(94, int(new_out)))
            if ni == self._n_in and no == self._n_out:
                return
            def _fit(seq, n):
                if len(seq) >= n:
                    return list(seq[:n])
                return list(seq) + [0.0] * (n - len(seq))
            in_changed = ni != self._n_in
            out_changed = no != self._n_out
            self._n_in = ni
            self._n_out = no
            self._in_peaks = _fit(self._in_peaks, ni)
            self._in_rms = _fit(self._in_rms, ni)
            self._in_holds = _fit(self._in_holds, ni)
            self._in_hold_t = _fit(self._in_hold_t, ni)
            self._out_peaks = _fit(self._out_peaks, no)
            self._out_rms = _fit(self._out_rms, no)
            self._out_holds = _fit(self._out_holds, no)
            self._out_hold_t = _fit(self._out_hold_t, no)
            self._last_drawn_in = (0.0,) * ni
            self._last_drawn_in_r = (0.0,) * ni
            self._last_drawn_in_h = (0.0,) * ni
            self._last_drawn_out = (0.0,) * no
            self._last_drawn_out_r = (0.0,) * no
            self._last_drawn_out_h = (0.0,) * no
            if in_changed:
                self.nInChanged.emit()
            if out_changed:
                self.nOutChanged.emit()
            self._request_redraw()

        def _set_main_channels(self, main_l, main_r):
            self._main_l_idx = int(main_l)
            self._main_r_idx = int(main_r)

        def _snapshot_state(self):
            return {
                "accentColor": self._accent_color,
                "okColor": self._ok_color,
                "warnColor": self._warn_color,
                "clipColor": self._clip_color,
                "bgColor": self._bg_color,
                "textColor": self._text_color,
                "dimColor": self._dim_color,
                "rateText": self._rate_text,
                "dspText": self._dsp_text,
                "nIn": self._n_in,
                "nOut": self._n_out,
                "mainLeftIdx": self._main_l_idx,
                "mainRightIdx": self._main_r_idx,
                "inPeaks": tuple(self._in_peaks),
                "inRms": tuple(self._in_rms),
                "inHolds": tuple(self._in_holds),
                "outPeaks": tuple(self._out_peaks),
                "outRms": tuple(self._out_rms),
                "outHolds": tuple(self._out_holds),
                "maxPeakDb": self._max_peak_db,
                "correlation": self._correlation,
                "traces": [tuple(tr) for tr in self._traces],
            }

        def _sync_from_bridge(self, bridge):
            st = _resolve_store(bridge)
            main_pair, _phones_pair = _resolve_active_pairs(st)
            ml, mr = _pair_channels(main_pair)
            self._set_main_channels(ml, mr)
            in_p = getattr(bridge, "in_peak", ())
            in_r = getattr(bridge, "in_rms", ())
            out_p = getattr(bridge, "out_peak", ())
            out_r = getattr(bridge, "out_rms", ())
            self.pushFrame(in_p, in_r, out_p, out_r)

        def mousePressEvent(self, event):
            self.resetPeak()
            event.accept()

        @Slot()
        def resetPeak(self):
            self._max_peak_db = METER_FLOOR_DB
            self._in_holds = [0.0] * self._n_in
            self._in_hold_t = [0.0] * self._n_in
            self._out_holds = [0.0] * self._n_out
            self._out_hold_t = [0.0] * self._n_out
            self._traces.clear()
            self._last_drawn_in_h = (0.0,) * self._n_in
            self._last_drawn_out_h = (0.0,) * self._n_out
            self._last_drawn_max_db = METER_FLOOR_DB
            self._last_drawn_trace_count = 0
            self._request_redraw()

        @Slot("QVariantList", "QVariantList", "QVariantList", "QVariantList")
        def pushFrame(self, inPeaks, inRms, outPeaks, outRms):
            now = time.monotonic()
            dt = max(0.004, min(0.2, now - self._last_t))
            self._last_t = now
            fall = _meter_fall_factor(dt)

            frame_max = 0.0
            for i in range(self._n_in):
                pk = max(0.0, _safe_seq_float(inPeaks, i))
                rm = max(0.0, _safe_seq_float(inRms, i))
                frame_max = max(frame_max, pk)
                np = max(pk, self._in_peaks[i] * fall)
                nr = max(rm, self._in_rms[i] * fall)
                self._in_peaks[i] = 0.0 if np < 1e-4 else np
                self._in_rms[i] = 0.0 if nr < 1e-4 else nr
                if np >= self._in_holds[i] or now - self._in_hold_t[i] > HOLD_SECONDS:
                    self._in_holds[i] = np
                    self._in_hold_t[i] = now

            for i in range(self._n_out):
                pk = max(0.0, _safe_seq_float(outPeaks, i))
                rm = max(0.0, _safe_seq_float(outRms, i))
                frame_max = max(frame_max, pk)
                np = max(pk, self._out_peaks[i] * fall)
                nr = max(rm, self._out_rms[i] * fall)
                self._out_peaks[i] = 0.0 if np < 1e-4 else np
                self._out_rms[i] = 0.0 if nr < 1e-4 else nr
                if np >= self._out_holds[i] or now - self._out_hold_t[i] > HOLD_SECONDS:
                    self._out_holds[i] = np
                    self._out_hold_t[i] = now

            db_max = _lin_to_db(frame_max)
            if db_max > self._max_peak_db:
                self._max_peak_db = db_max

            # Synthesize smooth stereo Lissajous trace and correlation from active Main Out L/R.
            amp_l = min(1.0, _safe_seq_float(self._out_peaks, self._main_l_idx))
            amp_r = min(1.0, _safe_seq_float(self._out_peaks, self._main_r_idx))
            trace_changed = False
            if amp_l < 0.005 and amp_r < 0.005:
                # Gently decay existing phosphor traces during silence.
                if self._traces:
                    self._traces.pop(0)
                    trace_changed = True
                self._correlation *= 0.85
                if abs(self._correlation) < 1e-3:
                    self._correlation = 0.0
            else:
                self._phase += dt * 4.5
                diff = abs(amp_l - amp_r) / max(0.02, amp_l + amp_r)
                target_corr = max(-1.0, min(1.0, 1.0 - diff * 1.4 - 0.15 * abs(math.sin(self._phase * 0.7))))
                self._correlation += (target_corr - self._correlation) * 0.25
                phi = 0.35 + 0.55 * (1.0 - max(0.0, self._correlation))
                pts = []
                for k in range(28):
                    a = self._phase + k * (2.0 * math.pi / 27.0)
                    l_s = amp_l * math.sin(a)
                    r_s = amp_r * math.sin(a + phi)
                    mid = (l_s + r_s) * 0.7071
                    side = (r_s - l_s) * 0.7071
                    pts.append((side, mid))
                self._traces.append(pts)
                if len(self._traces) > 7:
                    self._traces.pop(0)
                trace_changed = True

            def _seq_changed(cur, prev):
                for a, b in zip(cur, prev):
                    if abs(a - b) > 0.001 or (a == 0.0 and b != 0.0):
                        return True
                return False

            changed = (
                trace_changed
                or len(self._traces) != self._last_drawn_trace_count
                or abs(self._max_peak_db - self._last_drawn_max_db) > 0.05
                or abs(self._correlation - self._last_drawn_corr) > 0.002
                or (self._correlation == 0.0 and self._last_drawn_corr != 0.0)
                or _seq_changed(self._in_peaks, self._last_drawn_in)
                or _seq_changed(self._in_rms, self._last_drawn_in_r)
                or _seq_changed(self._in_holds, self._last_drawn_in_h)
                or _seq_changed(self._out_peaks, self._last_drawn_out)
                or _seq_changed(self._out_rms, self._last_drawn_out_r)
                or _seq_changed(self._out_holds, self._last_drawn_out_h)
            )
            if changed:
                self._last_drawn_in = tuple(self._in_peaks)
                self._last_drawn_in_r = tuple(self._in_rms)
                self._last_drawn_in_h = tuple(self._in_holds)
                self._last_drawn_out = tuple(self._out_peaks)
                self._last_drawn_out_r = tuple(self._out_rms)
                self._last_drawn_out_h = tuple(self._out_holds)
                self._last_drawn_max_db = self._max_peak_db
                self._last_drawn_corr = self._correlation
                self._last_drawn_trace_count = len(self._traces)
                self._request_redraw()

        @Property(int, notify=nInChanged)
        def nIn(self): return self._n_in
        @nIn.setter
        def nIn(self, v):
            self._n_in_explicit = True
            self._resize_channels(v, self._n_out)

        @Property(int, notify=nOutChanged)
        def nOut(self): return self._n_out
        @nOut.setter
        def nOut(self, v):
            self._n_out_explicit = True
            self._resize_channels(self._n_in, v)

        @Property(str, notify=accentColorChanged)
        def accentColor(self): return self._accent_color
        @accentColor.setter
        def accentColor(self, v):
            v = str(v)
            if v != self._accent_color:
                self._accent_color = v
                self.accentColorChanged.emit()
                self._request_redraw()

        @Property(str, notify=okColorChanged)
        def okColor(self): return self._ok_color
        @okColor.setter
        def okColor(self, v):
            v = str(v)
            if v != self._ok_color:
                self._ok_color = v
                self.okColorChanged.emit()
                self._request_redraw()

        @Property(str, notify=warnColorChanged)
        def warnColor(self): return self._warn_color
        @warnColor.setter
        def warnColor(self, v):
            v = str(v)
            if v != self._warn_color:
                self._warn_color = v
                self.warnColorChanged.emit()
                self._request_redraw()

        @Property(str, notify=clipColorChanged)
        def clipColor(self): return self._clip_color
        @clipColor.setter
        def clipColor(self, v):
            v = str(v)
            if v != self._clip_color:
                self._clip_color = v
                self.clipColorChanged.emit()
                self._request_redraw()

        @Property(str, notify=bgColorChanged)
        def bgColor(self): return self._bg_color
        @bgColor.setter
        def bgColor(self, v):
            v = str(v)
            if v != self._bg_color:
                self._bg_color = v
                self.bgColorChanged.emit()
                self._request_redraw()

        @Property(str, notify=textColorChanged)
        def textColor(self): return self._text_color
        @textColor.setter
        def textColor(self, v):
            v = str(v)
            if v != self._text_color:
                self._text_color = v
                self.textColorChanged.emit()
                self._request_redraw()

        @Property(str, notify=dimColorChanged)
        def dimColor(self): return self._dim_color
        @dimColor.setter
        def dimColor(self, v):
            v = str(v)
            if v != self._dim_color:
                self._dim_color = v
                self.dimColorChanged.emit()
                self._request_redraw()

        @Property(str, notify=rateTextChanged)
        def rateText(self): return self._rate_text
        @rateText.setter
        def rateText(self, v):
            v = str(v)
            if v != self._rate_text:
                self._rate_text = v
                self.rateTextChanged.emit()
                self._request_redraw()

        @Property(str, notify=dspTextChanged)
        def dspText(self): return self._dsp_text
        @dspText.setter
        def dspText(self, v):
            v = str(v)
            if v != self._dsp_text:
                self._dsp_text = v
                self.dspTextChanged.emit()
                self._request_redraw()

    return {
        "GpuMeterBar": GpuMeterBar,
        "GpuAnalogVuMeter": GpuAnalogVuMeter,
        "GpuUcx2Oled": GpuUcx2Oled,
        "GpuRotaryDial": GpuRotaryDial,
        "GpuJackSocket": GpuJackSocket,
        "GpuCurveGraph": GpuCurveGraph,
        "GpuDigiCheckAnalyzer": GpuDigiCheckAnalyzer,
    }


def active_backend():
    """Return 'canvas_painter' or 'qpainter' after register_gpu_types(), else None."""
    return _REGISTERED_BACKEND


def registered_types():
    """Return a dict mapping QML type names to registered Python classes."""
    return dict(_REGISTERED_TYPES)


def register_gpu_types():
    """Idempotently register all 7 LinuxFace.Gpu 1.0 custom QML types."""
    global _REGISTERED_BACKEND, _REGISTERED_TYPES
    if _REGISTERED_BACKEND is not None:
        return _REGISTERED_BACKEND
    if not _HAS_QML:
        raise RuntimeError("PySide6.QtQml / QtQuick unavailable; cannot register LinuxFace.Gpu")

    use_cp = bool(_HAS_CP and gpu.can_use_canvas_painter())
    classes = _build_classes(use_cp)
    for name, cls in classes.items():
        qmlRegisterType(cls, QML_URI, QML_MAJOR, QML_MINOR, name)
    _REGISTERED_TYPES = classes
    _REGISTERED_BACKEND = "canvas_painter" if use_cp else "qpainter"
    return _REGISTERED_BACKEND
