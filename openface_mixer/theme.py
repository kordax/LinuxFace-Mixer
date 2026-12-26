"""Colours, fonts, the 7-theme design system, UI scale, and the application stylesheet.

Scaling: every fixed size in the GUI goes through px(), which multiplies by the UI scale
chosen in the settings panel and rounds to whole pixels. The widgets are laid out larger or
smaller instead of being rasterised and stretched (what QT_SCALE_FACTOR does), so text and
lines stay sharp at every scale."""
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
import sys

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPainter, QPalette, QPen
from PySide6.QtWidgets import QGroupBox, QWidget


@dataclass(frozen=True)
class ThemeSpec:
    key: str
    label: str
    bg: str
    bg_elev: str
    panel: str
    well: str
    card: str
    ink: str
    ink_deep: str
    hair: str
    hair_strong: str
    text: str
    soft: str
    dim: str
    muted: str
    accent: str
    accent_alt: str
    accent_ink: str
    danger: str
    warn: str
    ok: str
    mute: str
    solo: str
    kind_in: str
    kind_play: str
    kind_out: str
    meter_low: str
    meter_mid: str
    meter_high: str
    meter_clip: str
    meter_bg: str
    cap_top: str
    cap_mid: str
    cap_bot: str
    knob_top: str
    knob_bot: str
    radius_sm: int
    radius_md: int
    radius_lg: int
    default_panels: dict
    layout_mode: str = "obsidian_3row"
    strip_style: str = "obsidian_tint"
    fader_style: str = "obsidian_bevel"


DEFAULT_THEME = "obsidian_vector"

THEMES = OrderedDict([
    ("obsidian_vector", ThemeSpec(
        key="obsidian_vector",
        label="Obsidian Vector",
        bg="#0b0d10",
        bg_elev="#101318",
        panel="#13161b",
        well="#1a1e25",
        card="#20252e",
        ink="rgba(16,19,24,0.72)",
        ink_deep="rgba(11,13,16,0.95)",
        hair="rgba(236,234,226,0.08)",
        hair_strong="rgba(236,234,226,0.17)",
        text="#eceae2",
        soft="#c2c0b7",
        dim="#9e9d95",
        muted="#8a8981",
        accent="#e5c279",
        accent_alt="#6aa2e8",
        accent_ink="#0b0d10",
        danger="#e55b50",
        warn="#e2aa48",
        ok="#58c982",
        mute="#e2aa48",
        solo="#e55b50",
        kind_in="#6aa2e8",
        kind_play="#9e84dc",
        kind_out="#e5c279",
        meter_low="#2d7a55",
        meter_mid="#58c982",
        meter_high="#e2aa48",
        meter_clip="#e55b50",
        meter_bg="#07090c",
        cap_top="#464d59",
        cap_mid="#262b33",
        cap_bot="#191d24",
        knob_top="#303642",
        knob_bot="#161a21",
        radius_sm=3,
        radius_md=6,
        radius_lg=10,
        default_panels={
            "rail": False, "faceplate": False, "inspector": False,
            "monitor_dock": False, "blade": False,
        },
        layout_mode="obsidian_3row",
        strip_style="obsidian_tint",
        fader_style="obsidian_bevel",
    )),
    ("ucx2_faceplate", ThemeSpec(
        key="ucx2_faceplate",
        label="RME UCX II Half-Rack Faceplate",
        bg="#12161c",
        bg_elev="#0d1015",
        panel="#202731",
        well="#090d12",
        card="#1b212a",
        ink="rgba(13,16,21,0.74)",
        ink_deep="rgba(9,13,18,0.96)",
        hair="rgba(232,238,245,0.10)",
        hair_strong="rgba(232,238,245,0.20)",
        text="#e8eef5",
        soft="#b8c4d2",
        dim="#9aa8b8",
        muted="#8b9cb0",
        accent="#4db8ff",
        accent_alt="#f0b849",
        accent_ink="#090d12",
        danger="#ff5c5c",
        warn="#f0b849",
        ok="#4cd98c",
        mute="#f0b849",
        solo="#ff5c5c",
        kind_in="#4db8ff",
        kind_play="#8aa8f5",
        kind_out="#f0b849",
        meter_low="#25855a",
        meter_mid="#4cd98c",
        meter_high="#f0b849",
        meter_clip="#ff5c5c",
        meter_bg="#06090d",
        cap_top="#4b5869",
        cap_mid="#28313d",
        cap_bot="#171c24",
        knob_top="#364252",
        knob_bot="#141921",
        radius_sm=3,
        radius_md=6,
        radius_lg=8,
        default_panels={
            "rail": False, "faceplate": True, "inspector": False,
            "monitor_dock": False, "blade": False,
        },
        layout_mode="faceplate_3col",
        strip_style="aluminum",
        fader_style="aluminum",
    )),
    ("copper_analog", ThemeSpec(
        key="copper_analog",
        label="Copper Analog Hybrid",
        bg="#17110e",
        bg_elev="#110c09",
        panel="#221915",
        well="#19120e",
        card="#33251e",
        ink="rgba(23,17,14,0.72)",
        ink_deep="rgba(17,12,9,0.95)",
        hair="rgba(241,188,150,0.14)",
        hair_strong="rgba(241,188,150,0.28)",
        text="#faeee6",
        soft="#e2cbbd",
        dim="#cdb4a4",
        muted="#9e8475",
        accent="#f1bc96",
        accent_alt="#d98a5f",
        accent_ink="#17110e",
        danger="#d95b48",
        warn="#f5cf8b",
        ok="#c0d9ac",
        mute="#f5cf8b",
        solo="#d95b48",
        kind_in="#c0d9ac",
        kind_play="#f5cf8b",
        kind_out="#f1bc96",
        meter_low="#6b9154",
        meter_mid="#c0d9ac",
        meter_high="#f5cf8b",
        meter_clip="#d95b48",
        meter_bg="#100b08",
        cap_top="#634a3c",
        cap_mid="#3a2a21",
        cap_bot="#211712",
        knob_top="#4d382c",
        knob_bot="#1b130f",
        radius_sm=4,
        radius_md=8,
        radius_lg=12,
        default_panels={
            "rail": False, "faceplate": False, "inspector": False,
            "monitor_dock": True, "blade": False,
        },
        layout_mode="copper_console",
        strip_style="copper_analog",
        fader_style="copper_sculpted",
    )),
    ("cacao_espresso", ThemeSpec(
        key="cacao_espresso",
        label="Cacao Espresso & Honey Gold",
        bg="#12100d",
        bg_elev="#0e0c09",
        panel="#1a1713",
        well="#0e0c09",
        card="#26211a",
        ink="rgba(18,16,13,0.72)",
        ink_deep="rgba(14,12,9,0.95)",
        hair="rgba(229,194,121,0.12)",
        hair_strong="rgba(229,194,121,0.26)",
        text="#f7f1e4",
        soft="#d7cab4",
        dim="#bfb29b",
        muted="#9b8e78",
        accent="#e5c279",
        accent_alt="#f0ce8e",
        accent_ink="#12100d",
        danger="#ef6a5b",
        warn="#f0ce8e",
        ok="#bddba7",
        mute="#f0ce8e",
        solo="#ef6a5b",
        kind_in="#bddba7",
        kind_play="#c7b6e8",
        kind_out="#e5c279",
        meter_low="#658754",
        meter_mid="#bddba7",
        meter_high="#f0ce8e",
        meter_clip="#ef6a5b",
        meter_bg="#0a0806",
        cap_top="#54493a",
        cap_mid="#302920",
        cap_bot="#1a1611",
        knob_top="#40372b",
        knob_bot="#15120e",
        radius_sm=6,
        radius_md=10,
        radius_lg=16,
        default_panels={
            "rail": False, "faceplate": False, "inspector": False,
            "monitor_dock": True, "blade": False,
        },
        layout_mode="cacao_deck",
        strip_style="cacao_pill",
        fader_style="cacao_tall",
    )),
    ("horizontal_blade", ThemeSpec(
        key="horizontal_blade",
        label="Horizontal Blade Rack",
        bg="#0d0f11",
        bg_elev="#0f1215",
        panel="#131619",
        well="#0b0d0f",
        card="#1a1e23",
        ink="rgba(15,18,21,0.74)",
        ink_deep="rgba(11,13,15,0.96)",
        hair="rgba(232,226,210,0.085)",
        hair_strong="rgba(232,226,210,0.18)",
        text="#e8e2d2",
        soft="#ccc6b6",
        dim="#b3ae9f",
        muted="#949085",
        accent="#d9a74a",
        accent_alt="#78c88c",
        accent_ink="#0d0f11",
        danger="#f07860",
        warn="#d9a74a",
        ok="#78c88c",
        mute="#d9a74a",
        solo="#f07860",
        kind_in="#78c88c",
        kind_play="#8eb4cc",
        kind_out="#d9a74a",
        meter_low="#3b7a52",
        meter_mid="#78c88c",
        meter_high="#d9a74a",
        meter_clip="#f07860",
        meter_bg="#080a0c",
        cap_top="#464b52",
        cap_mid="#24292f",
        cap_bot="#16191d",
        knob_top="#31373f",
        knob_bot="#14171b",
        radius_sm=2,
        radius_md=4,
        radius_lg=6,
        default_panels={
            "rail": False, "faceplate": False, "inspector": False,
            "monitor_dock": False, "blade": True,
        },
        layout_mode="blade_rack",
        strip_style="blade",
        fader_style="blade_horiz",
    )),
    ("switchpoint_ghost", ThemeSpec(
        key="switchpoint_ghost",
        label="Switchpoint Ghost Rail",
        bg="#0e1011",
        bg_elev="#0a0c0d",
        panel="#14171a",
        well="#090b0c",
        card="#1c2024",
        ink="rgba(14,16,17,0.74)",
        ink_deep="rgba(10,12,13,0.95)",
        hair="rgba(232,226,210,0.10)",
        hair_strong="rgba(232,226,210,0.20)",
        text="#e8e2d2",
        soft="#c8c2b2",
        dim="#b0ab9d",
        muted="#9a968a",
        accent="#d9a74a",
        accent_alt="#e8e2d2",
        accent_ink="#0e1011",
        danger="#f07860",
        warn="#d9a74a",
        ok="#78c88c",
        mute="#d9a74a",
        solo="#f07860",
        kind_in="#78c88c",
        kind_play="#8eb4cc",
        kind_out="#d9a74a",
        meter_low="#3b7a52",
        meter_mid="#78c88c",
        meter_high="#d9a74a",
        meter_clip="#f07860",
        meter_bg="#07090a",
        cap_top="#484d52",
        cap_mid="#262a2e",
        cap_bot="#171a1d",
        knob_top="#34393e",
        knob_bot="#141719",
        radius_sm=4,
        radius_md=8,
        radius_lg=12,
        default_panels={
            "rail": True, "faceplate": False, "inspector": False,
            "monitor_dock": False, "blade": False,
        },
        layout_mode="ghost_rail",
        strip_style="ghost_glass",
        fader_style="ghost_bone",
    )),
    ("focus_inspector", ThemeSpec(
        key="focus_inspector",
        label="Focus Strip & DSP Inspector",
        bg="#111316",
        bg_elev="#15181d",
        panel="#181b20",
        well="#0d0f12",
        card="#1f242c",
        ink="rgba(17,19,22,0.72)",
        ink_deep="rgba(13,15,18,0.95)",
        hair="rgba(255,255,255,0.08)",
        hair_strong="rgba(255,255,255,0.18)",
        text="#eef1f5",
        soft="#c4ccd8",
        dim="#a1aab8",
        muted="#8b95a8",
        accent="#f0b866",
        accent_alt="#7fd4a8",
        accent_ink="#111316",
        danger="#f07167",
        warn="#eab452",
        ok="#58c98a",
        mute="#eab452",
        solo="#f07167",
        kind_in="#7fd4a8",
        kind_play="#b39dff",
        kind_out="#f0b866",
        meter_low="#2d7a55",
        meter_mid="#58c98a",
        meter_high="#eab452",
        meter_clip="#f07167",
        meter_bg="#090b0e",
        cap_top="#4a515e",
        cap_mid="#282d36",
        cap_bot="#191c22",
        knob_top="#363d4a",
        knob_bot="#16191f",
        radius_sm=3,
        radius_md=6,
        radius_lg=10,
        default_panels={
            "rail": False, "faceplate": False, "inspector": True,
            "monitor_dock": False, "blade": False,
        },
        layout_mode="focus_split",
        strip_style="focus_bar",
        fader_style="focus_slim",
    )),
])

_CURRENT = THEMES[DEFAULT_THEME]

BG = QColor(_CURRENT.bg)
PANEL = QColor(_CURRENT.panel)
INK = _CURRENT.ink
INK_DEEP = _CURRENT.ink_deep
HAIR = _CURRENT.hair
HAIR_STRONG = _CURRENT.hair_strong
CYAN = QColor(_CURRENT.accent)
RED = QColor(_CURRENT.danger)
TEAL = QColor(_CURRENT.accent_alt)
WARN = QColor(_CURRENT.warn)
ACCENT = CYAN                # selection / submix target (mutated in place with CYAN)
MUTE = QColor(_CURRENT.mute)
SOLO = QColor(_CURRENT.solo)
TEXT = QColor(_CURRENT.text)
SOFT = QColor(_CURRENT.soft)
DIM = QColor(_CURRENT.dim)
MUTED = _CURRENT.muted
KIND_COLOR = {
    "in": QColor(_CURRENT.kind_in),
    "play": QColor(_CURRENT.kind_play),
    "out": QColor(_CURRENT.kind_out),
}
GROUP_COLOR = {
    1: QColor(_CURRENT.danger),
    2: QColor(_CURRENT.warn),
    3: QColor(_CURRENT.kind_in),
    4: QColor(_CURRENT.kind_play),
}

# the channel colour palette offered in the strip menu (TotalMix has a similar set)
CHANNEL_COLORS = (
    ("Red", "#ff2a4f"), ("Orange", "#ff7a2a"), ("Amber", "#ffb020"), ("Lime", "#b8e03a"),
    ("Green", "#56e39f"), ("Teal", "#2ad4ff"), ("Blue", "#4d8dff"), ("Violet", "#a77bff"),
    ("Pink", "#ff7ad9"), ("Grey", "#9cb0b8"),
)
# channel icons: (menu section, ((file name in icons/, menu label), ...)), in menu order
CHANNEL_ICONS = (
    ("Instruments", (
        ("guitar", "Guitar"), ("bass", "Bass"), ("upright-bass", "Upright bass"),
        ("ukulele", "Ukulele"), ("violin", "Violin"), ("harp", "Harp"), ("piano", "Keyboard"),
        ("keyboard-music", "Synth"), ("accordion", "Accordion"), ("drum", "Drums"),
        ("bongos", "Percussion"), ("trumpet", "Trumpet"), ("saxophone", "Sax"),
        ("flute", "Flute"), ("harmonica", "Harmonica"), ("mic-vocal", "Vocal"),
        ("mic", "Microphone"), ("music", "Music"),
    )),
    ("Studio", (
        ("circle-dot", "Record"), ("sliders-horizontal", "DAW"), ("amp", "Amp"),
        ("monitor-speaker", "Monitors"), ("headphones", "Headphones"),
        ("speaker", "Speakers"), ("volume-2", "Level"), ("megaphone", "Talkback"),
        ("metronome", "Click"), ("microphone-2", "Podcast"), ("broadcast", "Stream"),
        ("webcam", "Webcam"), ("vinyl", "Turntable"), ("cassette-tape", "Tape"),
        ("audio-waveform", "Waveform"), ("audio-lines", "Audio"), ("cable", "Line"),
        ("usb", "USB"), ("zap", "FX"),
    )),
    ("Devices", (
        ("laptop", "Computer"), ("monitor", "Desktop"), ("phone", "Phone"), ("tv", "TV"),
        ("radio", "Radio"), ("video", "Video"), ("film", "Film"), ("gamepad-2", "Game"),
        ("disc-3", "Disc"), ("star", "Star"),
    )),
)
ICON_DIR = Path(__file__).parent / "icons"
FONT_DIR = Path(__file__).parent / "fonts"
SANS = "Sora"
MONO = "JetBrains Mono"
MONO_STACK = "'JetBrains Mono', 'Noto Sans Mono', 'DejaVu Sans Mono', monospace"
DISPLAY = "Michroma"

SCALE = 1.0
QWIDGETSIZE_MAX = 16777215
_icon_cache = {}
_font_cache = {}
_color_cache = {}


def cached_color(spec_hex, alpha=255):
    """Cached QColor lookup for high-frequency paintEvents."""
    key = (spec_hex, alpha)
    col = _color_cache.get(key)
    if col is None:
        col = QColor.fromString(spec_hex)
        if alpha != 255:
            col.setAlpha(alpha)
        if len(_color_cache) > 256:
            _color_cache.clear()
        _color_cache[key] = col
    return col


def current() -> ThemeSpec:
    """Return the active ThemeSpec."""
    return _CURRENT


def theme_key(key) -> str:
    """Validate and normalize a theme key against THEMES, falling back to DEFAULT_THEME."""
    return key if isinstance(key, str) and key in THEMES else DEFAULT_THEME


def theme_list():
    """Return [(key, label), ...] for all registered themes in display order."""
    return [(spec.key, spec.label) for spec in THEMES.values()]


def hex_rgba(hex_color, alpha):
    """Build a QSS rgba(r,g,b,a) string from a hex color (or QColor) and alpha in [0, 1]."""
    col = hex_color if isinstance(hex_color, QColor) else QColor(hex_color)
    a = float(alpha)
    if a > 1.0:
        a = min(1.0, a / 255.0)
    a = max(0.0, min(1.0, a))
    a_str = f"{a:.3f}".rstrip("0").rstrip(".") or "0"
    return f"rgba({col.red()},{col.green()},{col.blue()},{a_str})"


def accent_rgba(alpha):
    """Build a QSS rgba(...) string from the active theme's accent color."""
    return hex_rgba(_CURRENT.accent, alpha)


def _clear_widget_caches():
    """Drop cached pixmaps if openface_mixer.widgets has already been imported."""
    widgets_mod = sys.modules.get("openface_mixer.widgets")
    if widgets_mod is None:
        return
    for cls_name, attrs in (
        ("Meter", ("_bar_cache", "_seg_cache")),
        ("Fader", ("_cap_cache", "_bg_cache")),
        ("Knob", ("_body_cache",)),
    ):
        cls = getattr(widgets_mod, cls_name, None)
        if cls is None:
            continue
        for attr in attrs:
            cache = getattr(cls, attr, None)
            if isinstance(cache, dict):
                cache.clear()


def _set_color(target: QColor, hex_str: str):
    c = QColor.fromString(hex_str)
    target.setRgb(c.red(), c.green(), c.blue(), c.alpha())


def set_theme(key) -> ThemeSpec:
    """Switch the active theme, mutating module-level QColor instances in place so existing
    imports (e.g. `from .theme import CYAN`) reflect the new palette immediately."""
    global _CURRENT, INK, INK_DEEP, HAIR, HAIR_STRONG, MUTED
    spec = THEMES[theme_key(key)]
    _CURRENT = spec
    _set_color(BG, spec.bg)
    _set_color(PANEL, spec.panel)
    _set_color(CYAN, spec.accent)
    _set_color(RED, spec.danger)
    _set_color(TEAL, spec.accent_alt)
    _set_color(WARN, spec.warn)
    _set_color(MUTE, spec.mute)
    _set_color(SOLO, spec.solo)
    _set_color(TEXT, spec.text)
    _set_color(SOFT, spec.soft)
    _set_color(DIM, spec.dim)
    _set_color(KIND_COLOR["in"], spec.kind_in)
    _set_color(KIND_COLOR["play"], spec.kind_play)
    _set_color(KIND_COLOR["out"], spec.kind_out)
    _set_color(GROUP_COLOR[1], spec.danger)
    _set_color(GROUP_COLOR[2], spec.warn)
    _set_color(GROUP_COLOR[3], spec.kind_in)
    _set_color(GROUP_COLOR[4], spec.kind_play)
    INK = spec.ink
    INK_DEEP = spec.ink_deep
    HAIR = spec.hair
    HAIR_STRONG = spec.hair_strong
    MUTED = spec.muted
    _icon_cache.clear()
    _font_cache.clear()
    _color_cache.clear()
    _clear_widget_caches()
    return spec


def set_scale(scale):
    global SCALE
    SCALE = float(scale)
    _font_cache.clear()
    _clear_widget_caches()


def px(n):
    """n logical pixels at 100%, scaled and rounded to whole pixels."""
    return max(1, int(round(n * SCALE))) if n else 0


def caption_html(text, color=None):
    """Wide-tracked small caps label, as the dashboard's panel titles."""
    return (f"<span style='color:{(color or DIM).name()};font-size:{px(9)}px;font-weight:600;"
            f"letter-spacing:{px(2.4)}px'>{text.upper()}</span>")


def font(family=SANS, size=12, weight=QFont.Normal):
    """A font in scaled pixels with light hinting, cached per (family, size, weight, SCALE)."""
    key = (family, size, int(weight) if not isinstance(weight, int) else weight, SCALE)
    f = _font_cache.get(key)
    if f is not None:
        return f
    f = QFont(family)
    f.setPixelSize(px(size))
    f.setWeight(weight)
    f.setHintingPreference(QFont.PreferVerticalHinting)
    f.setStyleStrategy(QFont.PreferAntialias)
    if len(_font_cache) > 128:
        _font_cache.clear()
    _font_cache[key] = f
    return f


def key_label(text):
    """A dim 'key' label for a settings row, the value beside it in the normal text colour."""
    from PySide6.QtWidgets import QLabel
    lbl = QLabel(text)
    lbl.setObjectName("key")
    return lbl


def _saved_folds():
    from .config import load_ui
    raw = load_ui().get("section_folds")
    return {k: v for k, v in raw.items() if isinstance(v, bool)} if isinstance(raw, dict) else {}


class Section(QGroupBox):
    """A sidebar section: a box whose title is painted as a wide-tracked accent caption, so it
    reads as a heading over the section's muted labels (QSS can't track letters). Unless
    collapsible is False, clicking the heading folds the section down to it, as a strip row
    folds; the mark at the right points down while it is open and right while it is folded.
    Which sections are folded is remembered by title in ui.json; folded=True is how a
    section starts until it has been opened."""

    fold_changed = Signal(bool)

    def __init__(self, title="", parent=None, collapsible=True, folded=False):
        super().__init__("", parent)
        self._title = title.upper()
        self._foldable = bool(title) and collapsible
        self._collapsed = self._foldable and _saved_folds().get(self._title, folded)
        self._applied = False        # a saved fold is applied at the first show, once filled
        self._hidden = []            # the widgets the fold hid, shown again when it opens
        self._over_head = False
        if self._foldable:
            self.setMouseTracking(True)

    def title_text(self):
        return self._title

    @property
    def collapsed(self):
        return self._collapsed

    def set_foldable(self, on):
        """Whether a click on the heading folds the section. The settings window's tabs keep
        every section open: a tab is short enough to read at once."""
        if not on:
            self._collapsed = False
            if self._applied:
                self._applied = False
                for w in self._hidden:
                    w.show()
                self._hidden = []
                self.setMaximumHeight(QWIDGETSIZE_MAX)
            self.unsetCursor()
        self._foldable = bool(on) and bool(self._title)
        self.setMouseTracking(self._foldable)
        self.update()

    def set_collapsed(self, on):
        on = bool(on) and self._foldable
        if self._applied and on == self._collapsed:
            return
        self._collapsed = on
        self._applied = True
        if on:
            self._hidden = [w for w in self.findChildren(
                QWidget, options=Qt.FindDirectChildrenOnly) if not w.isHidden()]
            for w in self._hidden:
                w.hide()
            self.setMaximumHeight(px(30))
        else:
            for w in self._hidden:
                w.show()
            self._hidden = []
            self.setMaximumHeight(QWIDGETSIZE_MAX)
        self.updateGeometry()
        self.update()

    def showEvent(self, e):
        super().showEvent(e)
        if self._collapsed and not self._applied:
            self.set_collapsed(True)

    def _in_head(self, pos):
        return self._foldable and pos.y() < px(30)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self._in_head(e.position()):
            self.set_collapsed(not self._collapsed)
            from .config import save_ui
            save_ui(section_folds={**_saved_folds(), self._title: self._collapsed})
            self.fold_changed.emit(self._collapsed)
        else:
            super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        over = self._in_head(e.position())
        if over != self._over_head:
            self._over_head = over
            self.setCursor(Qt.PointingHandCursor if over else Qt.ArrowCursor)
            self.update()
        super().mouseMoveEvent(e)

    def leaveEvent(self, e):
        if self._over_head:
            self._over_head = False
            self.unsetCursor()
            self.update()
        super().leaveEvent(e)

    def paintEvent(self, e):
        super().paintEvent(e)
        if not self._title:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        f = font(SANS, 9, QFont.Bold)
        f.setLetterSpacing(QFont.AbsoluteSpacing, px(2.2))
        p.setFont(f)
        p.setPen(ACCENT)
        p.drawText(QRectF(px(14), px(9), self.width() - px(48), px(14)),
                   Qt.AlignLeft | Qt.AlignVCenter, self._title)
        if not self._foldable:
            return
        # the fold mark, drawn as on a strip row's title
        p.setPen(QPen(TEXT if self._over_head else DIM, max(1.0, px(1.5)),
                      Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        x, y, a, b = self.width() - px(16), px(16), px(3), px(1.5)
        p.drawPolyline(
            [QPointF(x - b, y - a), QPointF(x + b, y), QPointF(x - b, y + a)] if self._collapsed
            else [QPointF(x - a, y - b), QPointF(x, y + b), QPointF(x + a, y - b)])


def app_dpr(dpr=None):
    """Device pixel ratio for rasterising crisp HiDPI pixmaps."""
    if dpr is not None:
        return max(1.0, float(dpr))
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance()
    if app is None:
        return 1.0
    try:
        return max(1.0, float(app.devicePixelRatio()))
    except (AttributeError, RuntimeError):
        return 1.0


def icon_pixmap(name, color, size, dpr=None):
    """The channel icon `name` (see CHANNEL_ICONS) drawn in `color` at size x size logical
    pixels (rasterised at devicePixelRatio), or None if it is unknown or SVG support is missing
    (python3-pyside6.qtsvg on Debian)."""
    from PySide6.QtGui import QPixmap
    try:
        from PySide6.QtSvg import QSvgRenderer
    except ImportError:
        return None
    color = QColor(color).name()
    ratio = round(app_dpr(dpr), 2)
    key = (name, color, size, ratio)
    if key in _icon_cache:
        return _icon_cache[key]
    try:
        svg = (ICON_DIR / f"{name}.svg").read_text()
    except OSError:
        return None
    phys = max(1, int(round(size * ratio)))
    pm = QPixmap(phys, phys)
    pm.setDevicePixelRatio(ratio)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(svg.replace("currentColor", color).encode()).render(p, QRectF(0, 0, size, size))
    p.end()
    if len(_icon_cache) > 512:
        _icon_cache.clear()
    _icon_cache[key] = pm
    return pm


def load_fonts():
    """Registers the bundled fonts (SIL Open Font License, see fonts/OFL-*.txt)."""
    for f in sorted(FONT_DIR.glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(f))


def compact_boxes(panel):
    """Tight margins in the settings panel's boxes (titles sit inside them, see QGroupBox)."""
    from PySide6.QtWidgets import QGridLayout
    for box in panel.findChildren(QGroupBox):
        lay = box.layout()
        if lay is None:
            continue
        lay.setContentsMargins(px(14), px(2), px(14), px(14))
        if isinstance(lay, QGridLayout):
            lay.setHorizontalSpacing(px(6))
            if box.objectName() == "ports":
                lay.setVerticalSpacing(px(2))
            else:
                lay.setVerticalSpacing(px(4))
                lay.setColumnMinimumWidth(0, px(96))   # values line up across the sections
        else:
            lay.setSpacing(px(4))


def apply_theme(app, scale=1.0, theme_key=None):
    if theme_key is not None:
        set_theme(theme_key)
    set_scale(scale)
    load_fonts()
    _clear_widget_caches()
    spec = current()
    app.setStyle("Fusion")
    pal = QPalette()
    for role, col in [
        (QPalette.Window, BG), (QPalette.WindowText, TEXT),
        (QPalette.Base, QColor(spec.well)), (QPalette.AlternateBase, PANEL),
        (QPalette.Text, TEXT), (QPalette.Button, PANEL),
        (QPalette.ButtonText, TEXT), (QPalette.Highlight, ACCENT),
        (QPalette.HighlightedText, QColor(spec.accent_ink)),
        (QPalette.ToolTipBase, PANEL), (QPalette.ToolTipText, TEXT),
        (QPalette.PlaceholderText, DIM),
    ]:
        pal.setColor(role, col)
    app.setPalette(pal)
    app.setFont(font(SANS, 12))
    app.setStyleSheet(stylesheet())


def stylesheet():
    spec = current()
    c = spec.accent
    ca = spec.accent_alt
    ci = spec.accent_ink
    r = spec.danger
    ok = spec.ok
    t = spec.text
    d = spec.dim
    s = spec.soft
    m = spec.muted
    bg = spec.bg
    bg_elev = spec.bg_elev
    panel = spec.panel
    well = spec.well
    card = spec.card
    hair = spec.hair
    hair_s = spec.hair_strong
    ink = spec.ink
    ink_deep = spec.ink_deep

    a08 = accent_rgba(0.08)
    a12 = accent_rgba(0.12)
    a15 = accent_rgba(0.15)
    a16 = accent_rgba(0.16)
    a18 = accent_rgba(0.18)
    a20 = accent_rgba(0.20)
    a25 = accent_rgba(0.25)
    a26 = accent_rgba(0.26)
    a35 = accent_rgba(0.35)
    a45 = accent_rgba(0.45)
    a50 = accent_rgba(0.50)
    a80 = accent_rgba(0.80)
    r07 = hex_rgba(r, 0.07)
    r08 = hex_rgba(r, 0.08)
    r18 = hex_rgba(r, 0.18)
    ok18 = hex_rgba(ok, 0.18)
    t04 = hex_rgba(t, 0.04)
    t08 = hex_rgba(t, 0.08)
    t09 = hex_rgba(t, 0.09)
    t12 = hex_rgba(t, 0.12)
    t14 = hex_rgba(t, 0.14)
    panel96 = hex_rgba(panel, 0.96)
    card72 = hex_rgba(card, 0.72)

    p = px
    r_sm = p(spec.radius_sm)
    r_md = p(spec.radius_md)
    r_lg = p(spec.radius_lg)
    r_pill = p(min(11, max(spec.radius_md + 2, 6)))

    return f"""
        QMainWindow, QStackedWidget > QWidget {{ background:{bg}; }}
        QScrollArea, QScrollArea > QWidget > QWidget {{ background:transparent; }}
        QFrame#edge {{ background:qlineargradient(x1:0,x2:1,stop:0 transparent,stop:0.25 {c},
                      stop:0.75 {ca},stop:1 transparent); max-height:1px; min-height:1px; }}
        QToolTip {{ background:{panel}; color:{t}; border:1px solid {hair_s};
                   padding:{p(5)}px {p(8)}px; border-radius:{r_md}px; }}
        QMenu {{ background:{ink_deep}; border:1px solid {hair_s};
                border-radius:{r_md}px; padding:{p(6)}px; }}
        QMenu::item {{ padding:{p(5)}px {p(18)}px; border-radius:{r_sm}px; color:{s}; }}
        QMenu::item:selected {{ background:{a12}; color:{t}; }}
        QMenu::item:disabled {{ background:transparent; color:{m}; }}
        QMenu::separator {{ height:1px; background:{hair}; margin:{p(4)}px {p(6)}px; }}
        QMenu::icon {{ margin-left:{p(6)}px; }}
        QPushButton {{ background:transparent; color:{t}; border:1px solid {hair_s};
                      border-radius:{r_pill}px; padding:{p(3)}px {p(12)}px; }}
        QPushButton:hover {{ border-color:{a50}; color:{t}; }}
        QPushButton:pressed {{ background:{a08}; }}
        /* keyboard focus (buttons only take focus from Tab, see MainWindow.tab_focus_only) */
        QPushButton:focus, QToolButton:focus {{ border-color:{a80}; }}
        QPushButton:disabled {{ color:{m}; border-color:{hair}; }}
        QPushButton:checked {{ background:{c}; color:{ci}; border-color:{c}; font-weight:600; }}
        QPushButton:checked:hover {{ background:{t}; border-color:{t}; color:{ci}; }}
        QPushButton::menu-indicator {{ width:0; }}
        /* the top bar: every control 11 px and the same height, quiet selected states */
        QWidget#topbar QPushButton, QWidget#topbar QComboBox {{ font-size:{p(11)}px; }}
        QWidget#topbar QComboBox {{ padding:{p(3)}px {p(8)}px; border-radius:{r_pill}px;
                                   background:{ink}; }}
        QWidget#topbar QComboBox::drop-down {{ width:{p(16)}px; }}
        QPushButton#gear {{ padding:{p(3)}px {p(6)}px; }}
        QPushButton#gear:checked {{ background:{a12}; border-color:{a45}; color:{c}; }}
        QPushButton#gear:checked:hover {{ background:{a20}; color:{t}; }}
        /* Flat global rules for high-frequency channel strip children (zero per-widget QSS) */
        QToolButton#stripSolo, QToolButton#stripMute, QToolButton#stripCue,
        QToolButton#stripStereo, QToolButton#stripSettings {{
            background:{well}; color:{d}; border:1px solid {hair};
            border-radius:{r_sm}px; padding:0;
        }}
        QToolButton#stripSolo:hover, QToolButton#stripMute:hover, QToolButton#stripCue:hover,
        QToolButton#stripStereo:hover, QToolButton#stripSettings:hover {{
            background:{card}; color:{t}; border-color:{hair_s};
        }}
        QToolButton#stripSolo:pressed, QToolButton#stripMute:pressed, QToolButton#stripCue:pressed,
        QToolButton#stripStereo:pressed {{ background:{panel}; }}
        QToolButton#stripSolo:focus, QToolButton#stripMute:focus, QToolButton#stripCue:focus,
        QToolButton#stripStereo:focus {{ border-color:{a80}; }}
        QToolButton#stripSolo:checked {{ background:{spec.solo}; color:{ci}; border-color:{spec.solo}; }}
        QToolButton#stripMute:checked {{ background:{spec.mute}; color:{ci}; border-color:{spec.mute}; }}
        QToolButton#stripMute[groupMuted="true"]:!checked {{ border-color:{spec.mute}; color:{spec.mute}; }}
        QToolButton#stripCue:checked {{ background:{spec.warn}; color:{ci}; border-color:{spec.warn}; }}
        QToolButton#stripStereo:checked {{ background:{t}; color:{ci}; border-color:{t}; }}
        QToolButton#stripSettings[active="true"] {{ color:{r}; }}
        QToolButton#stripSolo:disabled, QToolButton#stripMute:disabled,
        QToolButton#stripCue:disabled, QToolButton#stripStereo:disabled {{
            color:{m}; border-color:{hair};
        }}
        QLabel#stripLcd {{
            background:{hex_rgba(well, 0.88)}; color:{s}; border:1px solid {hair};
            border-radius:{r_sm}px; font-family:{MONO_STACK}; font-size:{p(8)}px; padding:0;
        }}
        QLabel#stripLcd[hot="true"] {{
            background:{r}; color:#ffffff; border-color:{r};
        }}
        QLabel#stripPanText {{ color:{d}; background:transparent; border:none; }}
        QLabel#stripBadge {{ color:{c}; background:transparent; border:none; }}
        QToolButton#stripDest {{
            background:{well}; color:{s}; border:1px solid {hair};
            border-radius:{r_sm}px; padding:0 {p(4)}px; font-size:{p(9)}px;
        }}
        QToolButton#stripDest[active="true"] {{ color:{ok}; }}
        /* Prototype shell framing */
        QFrame#obsidianRowCard {{
            background:{panel}; border:1px solid {hair}; border-radius:{r_md}px;
        }}
        QFrame#rightCrRail {{
            background:{bg_elev}; border-left:1px solid {hair_s};
        }}
        QFrame#copperBridge {{
            background:{panel}; border:1px solid {hair_s}; border-radius:{r_md}px;
        }}
        QFrame#copperArmrest {{
            background:qlineargradient(y1:0,y2:1,stop:0 {card},stop:1 {bg_elev});
            border-top:2px solid {hair_s}; border-radius:{r_md}px;
        }}
        QFrame#cacaoFloatingDock {{
            background:qlineargradient(y1:0,y2:1,stop:0 {card},stop:1 {panel});
            border:1px solid {hair_s}; border-radius:{p(18)}px;
        }}
        QFrame#bladeColHead {{
            background:{bg_elev}; border-bottom:1px solid {hair_s};
        }}
        QLineEdit#bladeSearch {{
            background:{well}; border:1px solid {hair_s}; border-radius:{r_md}px;
            padding:{p(2)}px {p(8)}px; font-family:{MONO_STACK}; font-size:{p(10)}px; color:{t};
        }}
        QPushButton#ghostSubmixPill {{
            background:{t04}; border:1px solid {hair}; border-radius:{p(12)}px;
            padding:{p(3)}px {p(10)}px; font-size:{p(10)}px; color:{s};
        }}
        QPushButton#ghostSubmixPill:hover {{ border-color:{hair_s}; color:{t}; }}
        QPushButton#ghostSubmixPill:checked {{
            background:{a16}; border-color:{c}; color:{c}; font-weight:600;
        }}
        QPushButton#copperSubmixPill {{
            background:{well}; border:1px solid {hair}; border-radius:{r_sm}px;
            padding:{p(3)}px {p(6)}px; font-size:{p(9)}px; font-weight:600; color:{d};
        }}
        QPushButton#copperSubmixPill:hover {{ border-color:{c}; color:{t}; }}
        QPushButton#copperSubmixPill:checked {{
            background:{a20}; border-color:{c}; color:{t};
        }}
        QPushButton#bankTab {{
            background:{well}; border:1px solid {hair}; border-radius:{r_sm}px;
            padding:{p(3)}px {p(10)}px; font-size:{p(10)}px; font-weight:600; color:{d};
        }}
        QPushButton#bankTab:hover {{ color:{t}; border-color:{hair_s}; }}
        QPushButton#bankTab:checked {{
            background:{a16}; border-color:{c}; color:{c};
        }}
        QWidget#segment {{ background:{ink}; border:1px solid {hair};
                          border-radius:{r_pill}px; }}
        QPushButton#segbtn {{ background:transparent; border:none; border-radius:{r_md}px;
                             padding:{p(2)}px {p(14)}px; color:{d}; font-weight:500; }}
        QPushButton#segbtn:hover {{ color:{t}; }}
        QPushButton#segbtn:checked {{ background:{t09}; color:{t}; font-weight:500; }}
        QPushButton#segbtn:checked:hover {{ background:{t12}; color:{t}; }}
        QPushButton#segbtn:pressed {{ background:{t14}; }}
        QPushButton#slot {{ background:transparent; border:1px solid {hair};
                           border-radius:{r_pill}px; padding:0; color:{m};
                           font-family:{MONO_STACK}; font-size:{p(9)}px;
                           min-width:{p(22)}px; max-width:{p(22)}px;
                           min-height:{p(22)}px; max-height:{p(22)}px; }}
        QPushButton#slot[filled="true"] {{ color:{t}; border-color:{hair_s}; }}
        QPushButton#slot[active="true"] {{ color:{c}; border-color:{c}; font-weight:700; }}
        QPushButton#slot:hover {{ border-color:{c}; }}
        QPushButton#slot:pressed {{ background:{a16}; }}
        QPushButton#store:checked {{ background:{r}; border-color:{r}; color:{ci}; }}
        QLabel#lcd {{ background:{well}; color:{s}; border:1px solid {hair};
                     border-radius:{r_pill}px; padding:{p(4)}px {p(14)}px;
                     font-family:{MONO_STACK}; font-size:{p(10)}px; }}
        QLabel#caption {{ color:{d}; font-size:{p(9)}px; font-weight:600; }}
        QLabel#toast {{ background:{panel96}; color:{t}; border:1px solid {hair_s};
                       border-radius:{r_lg}px; padding:{p(6)}px {p(16)}px; font-size:{p(12)}px; }}
        QLabel#empty {{ color:{d}; font-size:{p(12)}px; }}
        QLabel#key {{ color:{d}; }}
        QLabel#hint {{ color:{m}; font-size:{p(10)}px; }}
        QLabel#note {{ color:{s}; background:{r07}; border-left:{p(2)}px solid {r};
                      border-radius:{r_sm}px; padding:{p(6)}px {p(8)}px; }}
        QComboBox {{ background:{t04}; border:1px solid {hair};
                    border-radius:{r_md}px; padding:{p(3)}px {p(8)}px; color:{t}; }}
        QComboBox:hover, QComboBox:focus {{ border-color:{a50}; }}
        QComboBox:disabled {{ color:{m}; }}
        QComboBox::drop-down {{ border:none; width:{p(18)}px; }}
        QComboBox QAbstractItemView {{ background:{panel}; border:1px solid {hair_s};
                                      selection-background-color:{a15};
                                      selection-color:{t}; outline:0; padding:{p(4)}px; }}
        QFrame#sidebar {{ background:{bg}; }}
        QToolButton#sidebarclose {{ background:transparent; border:none; color:{d};
                                   font-size:{p(16)}px; padding:0; border-radius:{p(12)}px;
                                   min-width:{p(24)}px; min-height:{p(24)}px; }}
        QToolButton#sidebarclose:pressed {{ background:{t08}; }}
        QToolButton#sidebarclose:hover {{ color:{t}; }}
        QGroupBox {{ background:transparent; border:none; border-top:1px solid {hair};
                    border-radius:0; margin-top:0; padding-top:{p(28)}px; }}
        QGroupBox::title {{ height:0; }}
        /* the settings window: tabs down the left, a status strip along the bottom */
        QFrame#settingstabs {{ background:{bg_elev}; border-right:1px solid {hair_s}; }}
        QPushButton#settingstab {{ background:transparent; border:none; border-radius:{r_md}px;
                                  padding:{p(7)}px {p(10)}px; text-align:left; color:{s};
                                  font-size:{p(12)}px; }}
        QPushButton#settingstab:hover {{ color:{t}; }}
        QPushButton#settingstab:focus {{ border:1px solid {a80};
                                        padding:{p(6)}px {p(9)}px; }}
        QPushButton#settingstab:checked {{ background:{a12}; color:{t}; font-weight:500; }}
        QPushButton#settingstab:checked:hover {{ background:{a18}; }}
        QFrame#settingsstrip {{ background:{well}; border-top:1px solid {hair}; }}
        QFrame#sidebar QFrame#settingsstrip QLabel {{ color:{s}; }}
        QFrame#sidebar QLabel#pagetitle {{ color:{t}; font-size:{p(15)}px; font-weight:600; }}
        QFrame#sidebar QLabel {{ font-size:{p(11)}px; }}
        QFrame#sidebar QComboBox, QFrame#sidebar QCheckBox, QFrame#sidebar QPushButton,
        QFrame#sidebar QDoubleSpinBox {{ font-size:{p(11)}px; }}
        QFrame#sidebar QDoubleSpinBox {{ padding:{p(1)}px 0; }}
        QFrame#sidebar QDoubleSpinBox::up-button, QFrame#sidebar QDoubleSpinBox::down-button {{
            width:0; border:none; }}
        QFrame#sidebar QLabel#head {{ color:{t}; }}
        QGroupBox QPushButton {{ padding:{p(3)}px {p(10)}px; border-radius:{r_md}px; }}
        QGroupBox QPushButton:checked {{ background:{a16}; border-color:{c};
                                         color:{c}; font-weight:500; }}
        QGroupBox QPushButton:checked:hover {{ background:{a26}; color:{t}; }}
        QGroupBox QComboBox {{ padding:{p(2)}px {p(2)}px {p(2)}px {p(7)}px; }}
        QGroupBox QComboBox::drop-down {{ width:{p(12)}px; }}
        QGroupBox#ports QLabel, QGroupBox#ports QComboBox {{ font-size:{p(10)}px; }}
        QGroupBox#ports QComboBox {{ padding:{p(1)}px {p(1)}px {p(1)}px {p(6)}px; }}
        /* Desktop Audio: a card per device, edited in place */
        QFrame#deviceCard {{ background:{card72}; border:1px solid {hair};
                            border-radius:{r_md}px; }}
        QFrame#destinations {{ background:{panel}; border:1px solid {hair_s};
                              border-radius:{r_md}px; }}
        QFrame#destinations QLabel {{ color:{t}; font-weight:600; font-size:{p(11)}px; }}
        QFrame#destinations QPushButton {{ padding:{p(3)}px {p(10)}px; border-radius:{r_md}px;
                                          text-align:left; }}
        QFrame#destinations QPushButton:checked {{ background:{a16};
                                                  border-color:{c}; color:{c}; font-weight:500; }}
        QFrame#deviceCard:hover {{ border-color:{hair_s}; }}
        QFrame#deviceCard[off="true"] QLineEdit#deviceName {{ color:{m}; }}
        QLineEdit#deviceName {{ background:transparent; border:1px solid transparent;
                               font-weight:600; padding:{p(2)}px {p(4)}px; }}
        QLineEdit#deviceName:hover {{ border-color:{hair}; }}
        QLineEdit#deviceName:focus {{ border-color:{a50}; background:{t04}; }}
        QToolButton#removeDevice {{ background:transparent; border:none; color:{d};
                                   font-size:{p(14)}px; padding:0; border-radius:{r_sm}px;
                                   min-width:{p(20)}px; min-height:{p(20)}px; }}
        QToolButton#removeDevice:hover {{ color:{r}; background:{r08}; }}
        QPushButton#addChannel {{ border:none; color:{d}; padding:{p(1)}px {p(2)}px;
                                 font-size:{p(10)}px; }}
        QPushButton#addChannel:hover {{ color:{c}; }}
        QPushButton#addDevice {{ color:{c}; border-color:{a35}; padding:{p(5)}px {p(14)}px;
                                 min-height:{p(26)}px; }}
        QPushButton#addDevice:hover {{ background:{a08}; border-color:{c}; }}
        QCheckBox {{ spacing:{p(6)}px; }}
        QCheckBox::indicator {{ width:{p(12)}px; height:{p(12)}px; border:1px solid {hair_s};
                               border-radius:{r_sm}px; background:{t04}; }}
        QCheckBox::indicator:hover {{ border-color:{a50}; }}
        QCheckBox::indicator:checked {{ background:{c}; border-color:{c}; }}
        QCheckBox::indicator:disabled {{ border-color:{hair}; background:transparent; }}
        QDoubleSpinBox, QLineEdit {{ background:{t04}; border:1px solid {hair};
                      border-radius:{r_md}px; padding:{p(2)}px {p(6)}px; color:{t}; }}
        QDoubleSpinBox:focus, QLineEdit:focus {{ border-color:{a50}; }}
        QScrollBar:horizontal {{ background:transparent; height:{p(6)}px; margin:{p(2)}px 0 0 0; }}
        QScrollBar::handle:horizontal {{ background:{a25}; border-radius:{r_sm}px;
                                        min-width:{p(40)}px; }}
        QScrollBar::handle:horizontal:hover {{ background:{c}; }}
        QScrollBar:vertical {{ background:transparent; width:{p(6)}px; }}
        QScrollBar::handle:vertical {{ background:{a25}; border-radius:{r_sm}px;
                                      min-height:{p(40)}px; }}
        QScrollBar::handle:vertical:hover {{ background:{c}; }}
        QScrollBar::add-line, QScrollBar::sub-line {{ width:0; height:0; }}
        QScrollBar::add-page, QScrollBar::sub-page {{ background:none; }}

        /* Unified workspace panels: Ghost Rail, Faceplate Deck, DSP Inspector, Monitor Dock, Blade */
        QFrame#leftRail {{ background:{bg_elev}; border-right:1px solid {hair}; }}
        QPushButton#railNav {{ background:transparent; color:{s}; border:1px solid transparent;
                              border-radius:{r_md}px; padding:{p(6)}px {p(10)}px;
                              text-align:left; font-size:{p(11)}px; }}
        QPushButton#railNav:hover {{ background:{t08}; color:{t}; }}
        QPushButton#railNav:checked {{ background:{a16}; border-color:{a45}; color:{c};
                                      font-weight:600; }}
        QPushButton#railToggle {{ background:{well}; color:{d}; border:1px solid {hair};
                                 border-radius:{r_sm}px; padding:{p(3)}px {p(6)}px;
                                 font-size:{p(10)}px; }}
        QPushButton#railToggle:hover {{ border-color:{a50}; color:{t}; }}
        QFrame#railStatusDock {{ background:{well}; border:1px solid {hair};
                                border-radius:{r_md}px; }}

        QFrame#faceplateDeck {{ background:{panel}; border:1px solid {hair_s};
                               border-radius:{r_md}px; }}
        QPushButton#fpKey {{ background:{card}; color:{s}; border:1px solid {hair_s};
                            border-radius:{r_sm}px; padding:{p(3)}px {p(9)}px;
                            font-family:{MONO_STACK}; font-size:{p(10)}px; }}
        QPushButton#fpKey:hover {{ border-color:{a50}; color:{t}; }}
        QPushButton#fpKey:checked {{ background:{c}; border-color:{c}; color:{ci};
                                    font-weight:600; }}
        QPushButton#fpLed {{ background:{well}; color:{d}; border:1px solid {hair};
                            border-radius:{r_sm}px; padding:{p(2)}px {p(8)}px;
                            font-family:{MONO_STACK}; font-size:{p(9)}px; }}
        QPushButton#fpLed:hover {{ border-color:{hair_s}; color:{t}; }}
        QPushButton#fpLed:checked {{ background:{ok18}; border-color:{ok}; color:{ok};
                                    font-weight:600; }}

        QFrame#inspectorDock {{ background:{bg_elev}; border-left:1px solid {hair_s}; }}
        QPushButton#inspTab {{ background:transparent; color:{d}; border:1px solid transparent;
                              border-radius:{r_sm}px; padding:{p(4)}px {p(10)}px;
                              font-size:{p(10)}px; font-weight:600; }}
        QPushButton#inspTab:hover {{ background:{t08}; color:{t}; }}
        QPushButton#inspTab:checked {{ background:{a16}; border-color:{c}; color:{c}; }}

        QFrame#monitorDock {{ background:{panel}; border:1px solid {hair_s};
                             border-radius:{r_lg}px; }}
        QPushButton#dockKey {{ background:{card}; color:{s}; border:1px solid {hair_s};
                              border-radius:{r_sm}px; padding:{p(3)}px {p(7)}px;
                              font-size:{p(10)}px; font-weight:600; }}
        QPushButton#dockKey:hover {{ border-color:{a50}; color:{t}; }}
        QPushButton#dockKey:checked {{ background:{c}; border-color:{c}; color:{ci}; }}
        QPushButton#dockKey[danger="true"]:checked {{ background:{r18}; border-color:{r};
                                                     color:{r}; }}

        QFrame#miniMixer {{ background:{panel}; border-bottom:1px solid {hair_s};
                           border-radius:{r_sm}px; }}
        QPushButton#miniKey {{ background:{well}; color:{s}; border:1px solid {hair};
                              border-radius:{r_sm}px; padding:{p(2)}px {p(7)}px;
                              font-family:{MONO_STACK}; font-size:{p(9)}px; font-weight:600; }}
        QPushButton#miniKey:hover {{ border-color:{a50}; color:{t}; }}
        QPushButton#miniKey:checked {{ background:{a18}; border-color:{c}; color:{c}; }}
        QPushButton#miniSlot {{ background:{well}; color:{m}; border:1px solid {hair};
                               border-radius:{r_sm}px; padding:0; font-family:{MONO_STACK};
                               font-size:{p(9)}px; min-width:{p(20)}px; min-height:{p(20)}px; }}
        QPushButton#miniSlot[filled="true"] {{ color:{t}; border-color:{hair_s}; }}
        QPushButton#miniSlot[active="true"] {{ background:{a16}; color:{c}; border-color:{c};
                                              font-weight:700; }}
        QPushButton#miniSlot:hover {{ border-color:{c}; color:{t}; }}
    """
