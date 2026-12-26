"""Optional GPU acceleration (OpenGL 4.x / QOpenGLWidget) with seamless offscreen fallback.

When running on a real X11/Wayland display with GPU acceleration enabled, Qt 6 renders
GpuCanvas widgets (VU bridge needles, OLED display, rotary encoders, EQ/Dynamics curves)
through QOpenGLWidget with 4x MSAA and double-buffered swap. Under offscreen/headless test
runs or when disabled in Settings, GpuCanvas transparently uses plain QWidget so zero GLX
errors or context failures can happen.
"""
import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QWidget

try:
    from PySide6.QtGui import QOffscreenSurface, QOpenGLContext, QSurfaceFormat
    from PySide6.QtOpenGLWidgets import QOpenGLWidget
    _HAS_GL = True
except ImportError:
    QOffscreenSurface = None
    QOpenGLContext = None
    QSurfaceFormat = None
    QOpenGLWidget = None
    _HAS_GL = False

try:
    from PySide6.QtCanvasPainter import QCanvasPainterItem, QCanvasPainterItemRenderer
    _HAS_CANVAS_PAINTER = True
except ImportError:
    QCanvasPainterItem = None
    QCanvasPainterItemRenderer = None
    _HAS_CANVAS_PAINTER = False

try:
    from PySide6.QtQuick import QQuickWindow, QSGRendererInterface
    _HAS_QUICK = True
except ImportError:
    QQuickWindow = None
    QSGRendererInterface = None
    _HAS_QUICK = False

_GL_CONFIGURED = False
_GL_ENABLED = True
_RENDERER_CACHE = None


def is_offscreen_platform():
    """Return True when running without a live display server or under Qt offscreen QPA."""
    qpa = os.environ.get("QT_QPA_PLATFORM", "").lower()
    if "offscreen" in qpa or "minimal" in qpa:
        return True
    if not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
        return True
    return False


def configure_gpu_format(enabled=True):
    """Configure default OpenGL QSurfaceFormat before QApplication is constructed."""
    global _GL_CONFIGURED, _GL_ENABLED, _RENDERER_CACHE
    _GL_ENABLED = bool(enabled)
    _RENDERER_CACHE = None
    if not _GL_ENABLED or not _HAS_GL or is_offscreen_platform():
        _GL_CONFIGURED = False
        return False
    try:
        fmt = QSurfaceFormat()
        fmt.setRenderableType(QSurfaceFormat.RenderableType.OpenGL)
        fmt.setSamples(4)
        fmt.setSwapBehavior(QSurfaceFormat.SwapBehavior.DoubleBuffer)
        fmt.setSwapInterval(1)
        QSurfaceFormat.setDefaultFormat(fmt)
        QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)
        _GL_CONFIGURED = True
        return True
    except Exception:
        _GL_CONFIGURED = False
        return False


def has_canvas_painter():
    """Return True if PySide6.QtCanvasPainter (from PySide6-Addons 6.12+) is installed."""
    return _HAS_CANVAS_PAINTER


def can_use_canvas_painter():
    """Return True when QCanvasPainterItem can safely create a QRhi surface."""
    return bool(_GL_ENABLED and _HAS_CANVAS_PAINTER and _HAS_GL and not is_offscreen_platform())


def configure_quick_rhi(enabled=True):
    """Configure Qt Quick RHI backend (OpenGL on live displays, software offscreen)."""
    if not _HAS_QUICK:
        return False
    if enabled and _HAS_GL and not is_offscreen_platform():
        os.environ.setdefault("QSG_RENDER_LOOP", "basic")
        try:
            QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.OpenGL)
            return True
        except Exception:
            return False
    try:
        QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Software)
        return True
    except Exception:
        return False


def gpu_active():
    """Return True when QOpenGLWidget GPU acceleration should be used for canvases."""
    return bool(_GL_ENABLED and _HAS_GL and not is_offscreen_platform())


def gpu_renderer_label():
    """Return a concise human-readable description of the active graphics backend."""
    global _RENDERER_CACHE
    if _RENDERER_CACHE is not None:
        return _RENDERER_CACHE
    if not _GL_ENABLED:
        _RENDERER_CACHE = "Software raster (disabled in Settings)"
        return _RENDERER_CACHE
    if not _HAS_GL:
        _RENDERER_CACHE = "Software raster (QtOpenGLWidgets unavailable)"
        return _RENDERER_CACHE
    if is_offscreen_platform():
        _RENDERER_CACHE = "Software raster (offscreen)"
        return _RENDERER_CACHE
    try:
        ctx = QOpenGLContext()
        if not ctx.create():
            _RENDERER_CACHE = "Software raster (OpenGL context unavailable)"
            return _RENDERER_CACHE
        surf = QOffscreenSurface()
        surf.setFormat(ctx.format())
        surf.create()
        if surf.isValid() and ctx.makeCurrent(surf):
            try:
                fn = ctx.functions()
                gl_ver = fn.glGetString(0x1F02) or ""
                gl_ren = fn.glGetString(0x1F01) or ""
                if isinstance(gl_ver, bytes):
                    gl_ver = gl_ver.decode("utf-8", "replace")
                if isinstance(gl_ren, bytes):
                    gl_ren = gl_ren.decode("utf-8", "replace")
                short_ver = " ".join(gl_ver.split()[:1]) or "OpenGL"
                short_ren = gl_ren.split("/")[0].strip() or "GPU"
                _RENDERER_CACHE = f"OpenGL {short_ver} - {short_ren}"
            finally:
                ctx.doneCurrent()
                surf.destroy()
            return _RENDERER_CACHE
    except Exception:
        pass
    _RENDERER_CACHE = "OpenGL GPU (driver active)"
    return _RENDERER_CACHE


def make_gpu_canvas_base():
    """Return QOpenGLWidget when GPU rendering is active, else plain QWidget."""
    return QOpenGLWidget if gpu_active() else QWidget


class GpuCanvas(QWidget):
    """Lightweight base canvas that mounts an internal QOpenGLWidget when GPU mode is active
    and falls back to direct QWidget painting offscreen or when disabled."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._gl_child = None
        if gpu_active():
            try:
                glw = _ForwardedGLWidget(self)
                glw.setUpdateBehavior(QOpenGLWidget.UpdateBehavior.PartialUpdate)
                self._gl_child = glw
            except Exception:
                self._gl_child = None
        if self._gl_child is None:
            self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)

    def _paint_on_painter(self, p, width, height):
        """Override in subclasses to render on QPainter (GPU OpenGL or software)."""

    def update(self, *args):
        if self._gl_child is not None:
            self._gl_child.update()
        else:
            super().update(*args)

    def resizeEvent(self, e):
        if self._gl_child is not None:
            self._gl_child.setGeometry(0, 0, self.width(), self.height())
        super().resizeEvent(e)

    def paintEvent(self, e):
        if self._gl_child is not None:
            return
        from PySide6.QtGui import QPainter
        p = QPainter(self)
        try:
            self._paint_on_painter(p, self.width(), self.height())
        finally:
            p.end()


if _HAS_GL:
    class _ForwardedGLWidget(QOpenGLWidget):
        """Forwards Qt paintEvent straight to owner._paint_on_painter under OpenGL MSAA."""

        def __init__(self, owner):
            super().__init__(owner)
            self._owner = owner
            self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
            self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        def paintEvent(self, e):
            from PySide6.QtGui import QPainter
            p = QPainter(self)
            try:
                self._owner._paint_on_painter(p, self.width(), self.height())
            finally:
                p.end()
else:
    _ForwardedGLWidget = None
