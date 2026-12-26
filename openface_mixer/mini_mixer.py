"""Real-time tray Mini-Mixer popover: compact Main Out, Phones, live input activity,
Control Room switches, presets, and live hardware telemetry right from the system tray."""
import time

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QIcon, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QSlider,
    QVBoxLayout, QWidget,
)

from . import APP_NAME, control_room, theme
from .model import (
    N_SLOTS, NEG_INF, db2pos, decode_dsp_load, fmt_db, get_strip_db, lin2db, pos2db,
    set_strip_db, strip_key,
)
from .tray_icon import app_icon_path

SLIDER_MIN_DB = -65.0
SLIDER_MAX_DB = 6.0
SLIDER_STEPS = 1000
_LO_POS = db2pos(SLIDER_MIN_DB)
_HI_POS = db2pos(SLIDER_MAX_DB)


def _db_to_slider(db):
    if db is None or db == NEG_INF or db <= SLIDER_MIN_DB:
        return 0
    if db >= SLIDER_MAX_DB:
        return SLIDER_STEPS
    span = max(1e-9, _HI_POS - _LO_POS)
    frac = max(0.0, min(1.0, (db2pos(db) - _LO_POS) / span))
    return max(1, int(round(frac * SLIDER_STEPS)))


def _slider_to_db(val):
    if val <= 0:
        return NEG_INF
    frac = min(1.0, val / SLIDER_STEPS)
    raw_p = _LO_POS + frac * (_HI_POS - _LO_POS)
    db = pos2db(raw_p)
    if db == NEG_INF or db <= SLIDER_MIN_DB:
        return NEG_INF
    return round(min(SLIDER_MAX_DB, db), 1)


def _fmt_readout(db):
    if db is None or db == NEG_INF:
        return "-∞ dB"
    return f"{fmt_db(db)} dB"


def _parse_dsp_load(tel):
    """Extract DSP load percentage (0..100) from engine telemetry tuple, dict, or number."""
    pct, _vers = decode_dsp_load(tel)
    return pct


class _MiniStereoMeter(QWidget):
    """Self-contained custom-painted horizontal peak/RMS/hold meter for the Mini-Mixer."""
    FLOOR_DB = -80.0
    HOLD_S = 1.5

    def __init__(self, channels=2, bar_height=4, parent=None):
        super().__init__(parent)
        self._channels = max(1, int(channels))
        self._bar_h = max(3, int(bar_height))
        self.levels = [0.0] * self._channels
        self.rms = None
        self.holds = [(0.0, 0.0)] * self._channels
        self.clip = [False] * self._channels
        self.setAttribute(Qt.WA_OpaquePaintEvent, True)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Click to reset peak and clip hold")
        self._update_height()

    def _update_height(self):
        bh = theme.px(self._bar_h)
        gap = max(1, theme.px(1))
        pad = max(1, theme.px(2))
        total = pad * 2 + self._channels * bh + (self._channels - 1) * gap
        self.setFixedHeight(total)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def push(self, peaks, dt, rms=None, *, now=None, fall=None, floor=None):
        """Feed linear peak (and optional RMS) levels for each channel."""
        if not peaks:
            return
        if now is None:
            now = time.monotonic()
        if fall is None:
            fall = 10.0 ** (-26.0 * dt / 20.0)
        if floor is None:
            floor = 10.0 ** (self.FLOOR_DB / 20.0)
        before = (self.levels[:], self.rms[:] if self.rms else None,
                  [h[0] for h in self.holds], self.clip[:])
        n = min(self._channels, len(peaks))
        for i in range(n):
            p = float(peaks[i]) if peaks[i] is not None else 0.0
            v = max(p, self.levels[i] * fall)
            v = v if v >= floor else 0.0
            self.levels[i] = v
            if v >= self.holds[i][0] or now - self.holds[i][1] > self.HOLD_S:
                self.holds[i] = (v, now)
            if p >= 0.999:
                self.clip[i] = True
        if rms is not None and len(rms) >= n:
            old = self.rms or [0.0] * self._channels
            new_rms = list(old)
            for i in range(n):
                r = float(rms[i]) if rms[i] is not None else 0.0
                rv = max(r, old[i] * fall)
                new_rms[i] = rv if rv >= floor else 0.0
            self.rms = new_rms
        after = (self.levels, self.rms, [h[0] for h in self.holds], self.clip)
        if after != before:
            self.update()

    def clear_levels(self):
        self.levels = [0.0] * self._channels
        self.rms = None
        self.holds = [(0.0, 0.0)] * self._channels
        self.clip = [False] * self._channels
        self.update()

    def reset_peak(self):
        self.holds = [(0.0, 0.0)] * self._channels
        self.clip = [False] * self._channels
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.reset_peak()
        else:
            super().mousePressEvent(e)

    def refresh_theme(self):
        self._update_height()
        self.update()

    def _frac(self, lin):
        db = lin2db(lin)
        if db == NEG_INF or db < self.FLOOR_DB:
            return 0.0
        return max(0.0, min(1.0, db2pos(min(0.0, db)) / db2pos(0.0)))

    def paintEvent(self, e):
        spec = theme.current()
        p = QPainter(self)
        w, h = self.width(), self.height()
        bg_col = QColor(spec.meter_bg)
        p.fillRect(0, 0, w, h, bg_col)
        if w <= 6 or h <= 2:
            p.end()
            return

        pad = max(1, theme.px(2))
        gap = max(1, theme.px(1))
        clip_w = max(3, theme.px(4))
        clip_gap = max(1, theme.px(2))
        bar_x = float(pad)
        bar_w = float(max(1, w - pad * 2 - clip_w - clip_gap))
        clip_x = bar_x + bar_w + clip_gap
        bh = float(max(2, (h - pad * 2 - (self._channels - 1) * gap) / self._channels))

        grad = QLinearGradient(bar_x, 0.0, bar_x + bar_w, 0.0)
        grad.setColorAt(0.0, QColor(spec.meter_low))
        grad.setColorAt(0.58, QColor(spec.meter_mid))
        grad.setColorAt(0.84, QColor(spec.meter_high))
        grad.setColorAt(1.0, QColor(spec.meter_clip))

        trough = QColor(spec.well)
        trough.setAlpha(135)
        clip_off = QColor(spec.well)
        clip_on = QColor(spec.meter_clip)
        hold_col = QColor(spec.text)
        hold_col.setAlpha(230)
        seg_col = QColor(spec.meter_bg)
        seg_col.setAlpha(130)

        for i in range(self._channels):
            y = pad + i * (bh + gap)
            p.fillRect(QRectF(bar_x, y, bar_w, bh), trough)
            fw = self._frac(self.levels[i]) * bar_w
            if fw > 0.0:
                if self.rms is not None:
                    p.setOpacity(0.42)
                    p.fillRect(QRectF(bar_x, y, fw, bh), grad)
                    p.setOpacity(1.0)
                    rw = min(fw, self._frac(self.rms[i]) * bar_w)
                    if rw > 0.0:
                        p.fillRect(QRectF(bar_x, y, rw, bh), grad)
                else:
                    p.fillRect(QRectF(bar_x, y, fw, bh), grad)
            hw = self._frac(self.holds[i][0]) * bar_w
            if hw > 0.0:
                tick_w = max(1.0, float(theme.px(1)))
                hx = min(bar_x + bar_w - tick_w, bar_x + hw - tick_w)
                p.fillRect(QRectF(max(bar_x, hx), y, tick_w, bh), hold_col)
            p.fillRect(QRectF(clip_x, y, clip_w, bh), clip_on if self.clip[i] else clip_off)

        # Subtle hardware segmentation lines
        step = max(4, theme.px(6))
        p.setPen(QPen(seg_col, 1))
        sx = int(bar_x) + step
        end_x = int(bar_x + bar_w)
        while sx < end_x:
            p.drawLine(sx, pad, sx, h - pad)
            sx += step
        p.end()


class _MiniFaderSlider(QSlider):
    """Horizontal slider that resets to 0.0 dB on double-click."""
    reset_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(Qt.Horizontal, parent)
        self.setRange(0, SLIDER_STEPS)
        self.setSingleStep(10)
        self.setPageStep(50)
        self.setCursor(Qt.PointingHandCursor)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.reset_requested.emit()
            e.accept()
            return
        super().mouseDoubleClickEvent(e)


class MiniMixerPopup(QFrame):
    """Frameless, real-time themed system tray popover for LinuxFace Mixer."""
    visibility_changed = Signal(bool)

    def __init__(self, window, parent=None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint)
        self.win = window
        self.setObjectName("miniMixer")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._shown = False
        self._syncing = False
        self._last_meter = time.monotonic()
        self._last_status = None
        self._last_tel = None
        self._input_chans = []
        self._slot_props = {}

        self._build_ui()
        self.refresh_theme()
        self.sync_state()

    def _build_ui(self):
        p = theme.px
        self.setFixedWidth(p(352))
        root = QVBoxLayout(self)
        root.setContentsMargins(p(10), p(8), p(10), p(8))
        root.setSpacing(p(6))

        # 1. Header: icon + device short name + live status dot + rate + clock + DSP load
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(p(6))

        self.icon_label = QLabel()
        self.icon_label.setFixedSize(p(18), p(18))
        self._refresh_app_icon()
        head.addWidget(self.icon_label)

        self.dev_label = QLabel(self._short_dev_name())
        self.dev_label.setObjectName("miniTitle")
        self.dev_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        head.addWidget(self.dev_label, 1)

        self.status_dot = QLabel()
        self.status_dot.setObjectName("miniStatusDot")
        self.status_dot.setFixedSize(p(8), p(8))
        head.addWidget(self.status_dot)

        self.rate_pill = QLabel("- kHz")
        self.rate_pill.setObjectName("miniPill")
        head.addWidget(self.rate_pill)

        self.clock_label = QLabel("Offline")
        self.clock_label.setObjectName("miniClock")
        head.addWidget(self.clock_label)

        self.dsp_pill = QLabel("DSP -")
        self.dsp_pill.setObjectName("miniPill")
        head.addWidget(self.dsp_pill)

        root.addLayout(head)
        root.addWidget(self._divider())

        # 2. Main Out section
        main_box, self.main_sub, self.main_db, self.main_meter, self.main_slider, main_btns = (
            self._build_output_block("MAIN OUT", with_cue=False))
        self.main_mute = main_btns["mute"]
        self.main_slider.valueChanged.connect(self._on_main_slider)
        self.main_slider.reset_requested.connect(self._reset_main_gain)
        self.main_mute.toggled.connect(self._on_main_mute)
        root.addWidget(main_box)

        # 3. Phones section
        ph_box, self.phones_sub, self.phones_db, self.phones_meter, self.phones_slider, ph_btns = (
            self._build_output_block("PHONES", with_cue=True))
        self.phones_cue = ph_btns["cue"]
        self.phones_mute = ph_btns["mute"]
        self.phones_slider.valueChanged.connect(self._on_phones_slider)
        self.phones_slider.reset_requested.connect(self._reset_phones_gain)
        self.phones_cue.toggled.connect(self._on_phones_cue)
        self.phones_mute.toggled.connect(self._on_phones_mute)
        root.addWidget(ph_box)

        root.addWidget(self._divider())

        # 4. Live Input Activity Strip (4 live input bars)
        in_head = QHBoxLayout()
        in_head.setContentsMargins(0, 0, 0, 0)
        in_cap = QLabel("INPUT ACTIVITY")
        in_cap.setObjectName("miniCaption")
        in_head.addWidget(in_cap)
        in_head.addStretch(1)
        root.addLayout(in_head)

        in_row = QHBoxLayout()
        in_row.setContentsMargins(0, 0, 0, 0)
        in_row.setSpacing(p(6))
        self.input_tiles = []
        for i in range(4):
            tile = QFrame()
            tile.setObjectName("miniInputTile")
            tl = QVBoxLayout(tile)
            tl.setContentsMargins(p(6), p(4), p(6), p(5))
            tl.setSpacing(p(3))
            lbl = QLabel(f"AN {i + 1}")
            lbl.setObjectName("miniInputLabel")
            lbl.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            meter = _MiniStereoMeter(channels=1, bar_height=5)
            tl.addWidget(lbl)
            tl.addWidget(meter)
            in_row.addWidget(tile, 1)
            self.input_tiles.append((tile, lbl, meter))
        root.addLayout(in_row)

        root.addWidget(self._divider())

        # 5. Control Room quick row: DIM, MONO, SPK B, TB, RECALL
        cr_row = QHBoxLayout()
        cr_row.setContentsMargins(0, 0, 0, 0)
        cr_row.setSpacing(p(4))
        self.cr_btns = {}
        for key, text, checkable, tip in (
            ("dim", "DIM", True, "Dim Main Out"),
            ("mono", "MONO", True, "Sum Main Out to Mono"),
            ("speaker_b", "SPK B", True, "Switch to Speaker B"),
            ("talkback", "TB", True, "Toggle Talkback"),
            ("recall", "RECALL", False, "Recall stored Main Out listening level"),
        ):
            b = QPushButton(text)
            b.setObjectName("miniKey")
            b.setCheckable(checkable)
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(tip)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            if key == "recall":
                b.clicked.connect(self._on_recall)
            else:
                b.clicked.connect(lambda _checked=False, k=key: self._toggle_cr(k))
            cr_row.addWidget(b, 1)
            self.cr_btns[key] = b
        root.addLayout(cr_row)

        # 6. Presets strip: compact 1..8 pills
        pre_row = QHBoxLayout()
        pre_row.setContentsMargins(0, 0, 0, 0)
        pre_row.setSpacing(p(4))
        pre_cap = QLabel("PRESETS")
        pre_cap.setObjectName("miniCaption")
        pre_row.addWidget(pre_cap)
        pre_row.addSpacing(p(4))
        self.slot_btns = []
        for i in range(N_SLOTS):
            b = QPushButton(str(i + 1))
            b.setObjectName("miniSlot")
            b.setCursor(Qt.PointingHandCursor)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            b.clicked.connect(lambda _checked=False, n=i: self._on_preset(n))
            pre_row.addWidget(b, 1)
            self.slot_btns.append(b)
        root.addLayout(pre_row)

        root.addWidget(self._divider())

        # 7. Footer: Open LinuxFace Mixer + Quit
        foot = QHBoxLayout()
        foot.setContentsMargins(0, 0, 0, 0)
        foot.setSpacing(p(6))
        self.open_btn = QPushButton(f"Open {APP_NAME}")
        self.open_btn.setObjectName("miniFooterPrimary")
        self.open_btn.setCursor(Qt.PointingHandCursor)
        self.open_btn.clicked.connect(self._on_open_app)
        foot.addWidget(self.open_btn, 1)

        self.quit_btn = QPushButton("Quit")
        self.quit_btn.setObjectName("miniFooterQuit")
        self.quit_btn.setCursor(Qt.PointingHandCursor)
        self.quit_btn.clicked.connect(self._on_quit)
        foot.addWidget(self.quit_btn)
        root.addLayout(foot)

    def _build_output_block(self, title, with_cue=False):
        p = theme.px
        box = QFrame()
        box.setObjectName("miniOutputCard")
        lay = QVBoxLayout(box)
        lay.setContentsMargins(p(7), p(5), p(7), p(5))
        lay.setSpacing(p(3))

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(p(5))
        cap = QLabel(title)
        cap.setObjectName("miniCaption")
        top.addWidget(cap)

        sub = QLabel("")
        sub.setObjectName("miniSub")
        top.addWidget(sub)
        top.addStretch(1)

        db_lbl = QLabel("0.0 dB")
        db_lbl.setObjectName("miniDb")
        db_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        top.addWidget(db_lbl)

        btns = {}
        if with_cue:
            cue = QPushButton("CUE")
            cue.setObjectName("miniKey")
            cue.setCheckable(True)
            cue.setCursor(Qt.PointingHandCursor)
            cue.setToolTip("Cue Phones submix on Main Out")
            top.addWidget(cue)
            btns["cue"] = cue

        mute = QPushButton("MUTE")
        mute.setObjectName("miniKey")
        mute.setProperty("danger", "true")
        mute.setCheckable(True)
        mute.setCursor(Qt.PointingHandCursor)
        mute.setToolTip(f"Mute {title.title()}")
        top.addWidget(mute)
        btns["mute"] = mute

        lay.addLayout(top)

        meter = _MiniStereoMeter(channels=2, bar_height=4)
        lay.addWidget(meter)

        slider = _MiniFaderSlider()
        lay.addWidget(slider)

        return box, sub, db_lbl, meter, slider, btns

    @staticmethod
    def _divider():
        line = QFrame()
        line.setObjectName("miniDivider")
        line.setFrameShape(QFrame.HLine)
        line.setFixedHeight(1)
        return line

    def _short_dev_name(self):
        dev = getattr(self.win, "dev", None)
        name = getattr(dev, "name", "") if dev is not None else ""
        return name.replace("RME ", "") or APP_NAME

    def _refresh_app_icon(self):
        sz = theme.px(18)
        icon = QIcon(str(app_icon_path()))
        self.icon_label.setPixmap(icon.pixmap(QSize(sz, sz)))

    # Public API
    def toggle_at(self, global_pos=None):
        """Show anchored near global_pos (or the tray icon), or hide if already open."""
        if self.isVisible():
            self.hide()
            return
        self.sync_state()
        self.adjustSize()
        pos = global_pos
        if pos is None:
            tray_obj = getattr(self.win, "tray", None)
            if tray_obj is not None and hasattr(tray_obj, "anchor_point"):
                pos = tray_obj.anchor_point()
            else:
                pos = QCursor.pos()
        if not isinstance(pos, QPoint):
            pos = QCursor.pos()
        self._place_near(pos)
        self.show()
        self.raise_()
        self.activateWindow()

    def _place_near(self, pos):
        w = max(self.width(), self.sizeHint().width())
        h = max(self.height(), self.sizeHint().height())
        screen = QApplication.screenAt(pos) or self.screen() or QApplication.primaryScreen()
        if screen is None:
            self.move(pos)
            return
        geo = screen.availableGeometry()
        margin = theme.px(8)
        gap = theme.px(10)
        x = pos.x() - w // 2
        if pos.y() >= geo.center().y():
            y = pos.y() - h - gap
        else:
            y = pos.y() + gap
        max_x = max(geo.left(), geo.right() - w - margin + 1)
        max_y = max(geo.top(), geo.bottom() - h - margin + 1)
        x = max(geo.left() + margin, min(x, max_x))
        y = max(geo.top() + margin, min(y, max_y))
        self.move(x, y)

    def showEvent(self, e):
        super().showEvent(e)
        self._last_meter = time.monotonic()
        self.sync_state()
        if not self._shown:
            self._shown = True
            self.visibility_changed.emit(True)

    def hideEvent(self, e):
        super().hideEvent(e)
        if self._shown:
            self._shown = False
            self.visibility_changed.emit(False)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.hide()
            e.accept()
            return
        super().keyPressEvent(e)

    def sync_state(self):
        """Pull current control room, main/phones gains & mutes, inputs, presets, and status."""
        st = getattr(self.win, "st", None)
        if not isinstance(st, dict):
            return
        self._syncing = True
        try:
            self.dev_label.setText(self._short_dev_name())
            cr = control_room.control_room(st)

            # Main Out
            main_pair = cr["main"]
            main_ok = main_pair != control_room.NO_PAIR
            self.main_slider.setEnabled(main_ok)
            self.main_mute.setEnabled(main_ok)
            if main_ok:
                self.main_sub.setText(self._out_label(main_pair))
                db = get_strip_db(st, strip_key("out", main_pair))
                if not self.main_slider.isSliderDown():
                    self.main_slider.setValue(_db_to_slider(db))
                self.main_db.setText(_fmt_readout(db))
                self.main_mute.setChecked(bool(st["out"][main_pair]["mute"]))
            else:
                self.main_sub.setText("Not assigned")
                self.main_db.setText("-")
                self.main_slider.setValue(0)
                self.main_mute.setChecked(False)
                self.main_meter.clear_levels()

            # Phones
            phones_list = cr.get("phones") or []
            ph_pair = phones_list[0] if phones_list else control_room.NO_PAIR
            ph_ok = ph_pair != control_room.NO_PAIR
            self.phones_slider.setEnabled(ph_ok)
            self.phones_mute.setEnabled(ph_ok)
            self.phones_cue.setEnabled(ph_ok and main_ok and ph_pair != main_pair)
            if ph_ok:
                self.phones_sub.setText(self._out_label(ph_pair))
                db = get_strip_db(st, strip_key("out", ph_pair))
                if not self.phones_slider.isSliderDown():
                    self.phones_slider.setValue(_db_to_slider(db))
                self.phones_db.setText(_fmt_readout(db))
                self.phones_mute.setChecked(bool(st["out"][ph_pair]["mute"]))
                self.phones_cue.setChecked(getattr(self.win, "cue", None) == ph_pair)
            else:
                self.phones_sub.setText("Not assigned")
                self.phones_db.setText("-")
                self.phones_slider.setValue(0)
                self.phones_mute.setChecked(False)
                self.phones_cue.setChecked(False)
                self.phones_meter.clear_levels()

            # Input Activity channel labels (first 4 device inputs)
            self._input_chans = self._resolve_input_channels()
            for i, (tile, lbl, meter) in enumerate(self.input_tiles):
                if i < len(self._input_chans):
                    ch = self._input_chans[i]
                    tile.setEnabled(True)
                    lbl.setText(self._in_label(ch))
                else:
                    tile.setEnabled(False)
                    lbl.setText("-")
                    meter.clear_levels()

            # Control Room quick row
            spk_b_ok = control_room.has_speaker_b(st)
            self.cr_btns["dim"].setEnabled(main_ok)
            self.cr_btns["dim"].setChecked(bool(main_ok and cr["dim"]))
            self.cr_btns["mono"].setEnabled(main_ok)
            self.cr_btns["mono"].setChecked(bool(main_ok and cr["mono"]))
            self.cr_btns["speaker_b"].setEnabled(spk_b_ok)
            self.cr_btns["speaker_b"].setChecked(bool(spk_b_ok and cr["speaker_b"]))
            self.cr_btns["talkback"].setEnabled(True)
            self.cr_btns["talkback"].setChecked(bool(cr["talkback"]))
            self.cr_btns["recall"].setEnabled(main_ok)

            # Presets 1..8
            presets = getattr(self.win, "presets", None)
            active_slot = st.get("active_slot")
            for i, b in enumerate(self.slot_btns):
                name = presets.name(i) if presets is not None else None
                filled = name is not None
                active = filled and i == active_slot
                b.setEnabled(filled)
                b.setToolTip(f"Preset {i + 1}: {name}" if filled else f"Slot {i + 1} (empty)")
                state_key = (filled, active)
                if self._slot_props.get(i) != state_key:
                    self._slot_props[i] = state_key
                    b.setProperty("filled", "true" if filled else "false")
                    b.setProperty("active", "true" if active else "false")
                    b.style().unpolish(b)
                    b.style().polish(b)

            # Telemetry / status snapshot
            status = getattr(self.win, "engine_status", self._last_status)
            tel = self._last_tel if self._last_tel is not None else getattr(self.win, "hw_telemetry", None)
            self.update_telemetry(status, tel)
        finally:
            self._syncing = False

    def update_meters(self, src_peaks, out_peaks, rms_src=None, rms_out=None):
        """Push live linear peak/RMS levels to Main Out, Phones, and the 4 Input bars."""
        now = time.monotonic()
        dt = max(0.001, min(0.25, now - self._last_meter))
        self._last_meter = now
        fall = 10.0 ** (-26.0 * dt / 20.0)
        floor = 10.0 ** (_MiniStereoMeter.FLOOR_DB / 20.0)

        st = getattr(self.win, "st", None)
        cr = control_room.control_room(st) if isinstance(st, dict) else {}

        # Main Out (follows active Speaker B when engaged)
        if out_peaks is not None:
            main_pair = cr.get("main", control_room.NO_PAIR)
            if (main_pair != control_room.NO_PAIR and cr.get("speaker_b")
                    and isinstance(st, dict) and control_room.has_speaker_b(st)):
                main_pair = cr["main_b"]
            if main_pair != control_room.NO_PAIR and 2 * main_pair + 1 < len(out_peaks):
                l_idx, r_idx = 2 * main_pair, 2 * main_pair + 1
                rms_pair = (
                    [rms_out[l_idx], rms_out[r_idx]]
                    if rms_out is not None and r_idx < len(rms_out) else None
                )
                self.main_meter.push([out_peaks[l_idx], out_peaks[r_idx]], dt, rms_pair,
                                     now=now, fall=fall, floor=floor)

            phones_list = cr.get("phones") or []
            if phones_list:
                ph_pair = phones_list[0]
                if ph_pair != control_room.NO_PAIR and 2 * ph_pair + 1 < len(out_peaks):
                    l_idx, r_idx = 2 * ph_pair, 2 * ph_pair + 1
                    rms_pair = (
                        [rms_out[l_idx], rms_out[r_idx]]
                        if rms_out is not None and r_idx < len(rms_out) else None
                    )
                    self.phones_meter.push([out_peaks[l_idx], out_peaks[r_idx]], dt, rms_pair,
                                           now=now, fall=fall, floor=floor)

        # 4 Input Activity bars
        if src_peaks is not None:
            chans = self._input_chans or self._resolve_input_channels()
            for i, (_tile, _lbl, meter) in enumerate(self.input_tiles):
                if i < len(chans):
                    ch = chans[i]
                    if 0 <= ch < len(src_peaks):
                        rms_in = (
                            [rms_src[ch]]
                            if rms_src is not None and ch < len(rms_src) else None
                        )
                        meter.push([src_peaks[ch]], dt, rms_in, now=now, fall=fall, floor=floor)

    def update_telemetry(self, status, tel=None):
        """Update Sample Rate pill, Clock label, DSP Load % pill, and live status dot."""
        self._last_status = status
        if tel is not None or status is None or (isinstance(status, dict) and status.get("hw") != "active"):
            self._last_tel = tel
        spec = theme.current()

        if status is None:
            dot_col = spec.danger
            rate_text = "- kHz"
            clock_text = "Stopped"
            dot_tip = "Engine stopped"
        elif not status.get("processing", True):
            dot_col = spec.danger
            rate_text = "- kHz"
            clock_text = "No reply"
            dot_tip = "Engine not responding"
        else:
            hw = status.get("hw", "offline")
            rate = status.get("rate", 0)
            rate_text = f"{rate / 1000:g} kHz" if rate else "- kHz"
            if hw == "active":
                dot_col = spec.ok
                clock_text = self._resolve_clock_label(status)
                dot_tip = f"Hardware mixer active ({rate_text})"
            elif hw == "starting":
                dot_col = spec.warn
                clock_text = "Starting"
                dot_tip = "Connecting to hardware mixer"
            else:
                dot_col = spec.danger
                clock_text = "Offline"
                dot_tip = f"Hardware mixer: {hw}"

        self.rate_pill.setText(rate_text)
        self.clock_label.setText(clock_text)
        self.status_dot.setToolTip(dot_tip)
        rad = max(2, theme.px(4))
        self.status_dot.setStyleSheet(
            f"background:{dot_col};border-radius:{rad}px;border:none;")

        pct = _parse_dsp_load(self._last_tel)
        if pct is None:
            self.dsp_pill.setText("DSP -")
            self.dsp_pill.setToolTip("Hardware DSP load unavailable")
            dsp_fg = spec.dim
            dsp_border = spec.hair
        else:
            self.dsp_pill.setText(f"DSP {pct:.0f}%")
            self.dsp_pill.setToolTip(f"Hardware DSP load: {pct:.1f}%")
            if pct >= 85.0:
                dsp_fg = spec.danger
                dsp_border = theme.hex_rgba(spec.danger, 0.55)
            elif pct >= 65.0:
                dsp_fg = spec.warn
                dsp_border = theme.hex_rgba(spec.warn, 0.50)
            else:
                dsp_fg = spec.accent
                dsp_border = theme.hex_rgba(spec.accent, 0.35)
        self.dsp_pill.setStyleSheet(
            f"background:{spec.well};color:{dsp_fg};border:1px solid {dsp_border};"
            f"border-radius:{theme.px(spec.radius_sm)}px;padding:{theme.px(1)}px {theme.px(5)}px;"
            f"font-family:{theme.MONO_STACK};font-size:{theme.px(9)}px;font-weight:600;")

    def refresh_theme(self):
        """Apply active theme palette and repaint meters cleanly."""
        spec = theme.current()
        p = theme.px
        r_sm = p(spec.radius_sm)
        r_md = p(spec.radius_md)
        r_lg = p(spec.radius_lg)
        a16 = theme.accent_rgba(0.16)
        a18 = theme.accent_rgba(0.18)
        a25 = theme.accent_rgba(0.25)
        a50 = theme.accent_rgba(0.50)
        r18 = theme.hex_rgba(spec.danger, 0.18)
        r55 = theme.hex_rgba(spec.danger, 0.55)

        self.setStyleSheet(f"""
            QFrame#miniMixer {{
                background:{spec.panel};
                border:1px solid {spec.hair_strong};
                border-radius:{r_lg}px;
            }}
            QFrame#miniDivider {{
                background:{spec.hair};
                border:none;
            }}
            QFrame#miniOutputCard {{
                background:{spec.bg_elev};
                border:1px solid {spec.hair};
                border-radius:{r_md}px;
            }}
            QFrame#miniInputTile {{
                background:{spec.bg_elev};
                border:1px solid {spec.hair};
                border-radius:{r_sm}px;
            }}
            QLabel#miniTitle {{
                color:{spec.text};
                font-size:{p(12)}px;
                font-weight:600;
            }}
            QLabel#miniCaption {{
                color:{spec.dim};
                font-size:{p(9)}px;
                font-weight:700;
            }}
            QLabel#miniSub {{
                color:{spec.muted};
                font-size:{p(9)}px;
            }}
            QLabel#miniClock {{
                color:{spec.soft};
                font-family:{theme.MONO_STACK};
                font-size:{p(9)}px;
            }}
            QLabel#miniPill {{
                background:{spec.well};
                color:{spec.soft};
                border:1px solid {spec.hair};
                border-radius:{r_sm}px;
                padding:{p(1)}px {p(5)}px;
                font-family:{theme.MONO_STACK};
                font-size:{p(9)}px;
                font-weight:600;
            }}
            QLabel#miniDb {{
                color:{spec.text};
                font-family:{theme.MONO_STACK};
                font-size:{p(10)}px;
                font-weight:600;
                min-width:{p(54)}px;
            }}
            QLabel#miniInputLabel {{
                color:{spec.soft};
                font-family:{theme.MONO_STACK};
                font-size:{p(9)}px;
                font-weight:600;
            }}
            QPushButton#miniKey {{
                background:{spec.well};
                color:{spec.soft};
                border:1px solid {spec.hair};
                border-radius:{r_sm}px;
                padding:{p(3)}px {p(6)}px;
                font-family:{theme.MONO_STACK};
                font-size:{p(9)}px;
                font-weight:600;
            }}
            QPushButton#miniKey:hover {{
                border-color:{a50};
                color:{spec.text};
            }}
            QPushButton#miniKey:checked {{
                background:{a18};
                border-color:{spec.accent};
                color:{spec.accent};
            }}
            QPushButton#miniKey[danger="true"]:checked {{
                background:{r18};
                border-color:{spec.danger};
                color:{spec.danger};
            }}
            QPushButton#miniKey[danger="true"]:hover {{
                border-color:{r55};
            }}
            QPushButton#miniKey:disabled {{
                color:{spec.muted};
                border-color:{spec.hair};
            }}
            QPushButton#miniSlot {{
                background:{spec.well};
                color:{spec.muted};
                border:1px solid {spec.hair};
                border-radius:{r_sm}px;
                padding:0;
                font-family:{theme.MONO_STACK};
                font-size:{p(9)}px;
                min-width:{p(20)}px;
                min-height:{p(22)}px;
            }}
            QPushButton#miniSlot[filled="true"] {{
                color:{spec.text};
                border-color:{spec.hair_strong};
            }}
            QPushButton#miniSlot[active="true"] {{
                background:{a16};
                color:{spec.accent};
                border-color:{spec.accent};
                font-weight:700;
            }}
            QPushButton#miniSlot:hover {{
                border-color:{spec.accent};
                color:{spec.text};
            }}
            QPushButton#miniSlot:disabled {{
                color:{spec.muted};
                border-color:{spec.hair};
            }}
            QPushButton#miniFooterPrimary {{
                background:{a16};
                color:{spec.accent};
                border:1px solid {a50};
                border-radius:{r_md}px;
                padding:{p(5)}px {p(10)}px;
                font-size:{p(11)}px;
                font-weight:600;
            }}
            QPushButton#miniFooterPrimary:hover {{
                background:{a25};
                border-color:{spec.accent};
                color:{spec.text};
            }}
            QPushButton#miniFooterQuit {{
                background:{spec.well};
                color:{spec.dim};
                border:1px solid {spec.hair};
                border-radius:{r_md}px;
                padding:{p(5)}px {p(12)}px;
                font-size:{p(11)}px;
            }}
            QPushButton#miniFooterQuit:hover {{
                border-color:{r55};
                color:{spec.danger};
            }}
            QSlider::groove:horizontal {{
                background:{spec.well};
                border:1px solid {spec.hair};
                height:{p(5)}px;
                border-radius:{p(2)}px;
            }}
            QSlider::sub-page:horizontal {{
                background:{a50};
                border-radius:{p(2)}px;
            }}
            QSlider::handle:horizontal {{
                background:{spec.cap_top};
                border:1px solid {spec.accent};
                width:{p(12)}px;
                height:{p(14)}px;
                margin:-{p(5)}px 0;
                border-radius:{r_sm}px;
            }}
            QSlider::handle:horizontal:hover {{
                background:{spec.accent};
            }}
            QSlider::handle:horizontal:disabled {{
                background:{spec.well};
                border-color:{spec.hair};
            }}
        """)

        # Keep tabular monospace font sharp on readouts
        mono_f = theme.font(theme.MONO, 10, QFont.DemiBold)
        self.main_db.setFont(mono_f)
        self.phones_db.setFont(mono_f)
        self._refresh_app_icon()

        self.main_meter.refresh_theme()
        self.phones_meter.refresh_theme()
        for _tile, _lbl, meter in self.input_tiles:
            meter.refresh_theme()
        self.update_telemetry(self._last_status, self._last_tel)

    # Helpers
    def _resolve_input_channels(self):
        if hasattr(self.win, "channels"):
            chans = list(self.win.channels("in"))
        else:
            dev = getattr(self.win, "dev", None)
            mode = getattr(self.win, "mode", 1)
            chans = list(dev.channels("in", mode)) if dev is not None else []
        return chans[:4]

    def _in_label(self, ch):
        if hasattr(self.win, "label"):
            return self.win.label("in", ch)
        dev = getattr(self.win, "dev", None)
        mode = getattr(self.win, "mode", 1)
        if dev is not None:
            return dev.chan_label("in", ch, mode)
        return f"AN {ch + 1}"

    def _out_label(self, pair):
        if hasattr(self.win, "label"):
            return self.win.label("out", 2 * pair, True)
        dev = getattr(self.win, "dev", None)
        mode = getattr(self.win, "mode", 1)
        if dev is not None:
            return dev.pair_label("out", 2 * pair, mode)
        return f"Out {2 * pair + 1}/{2 * pair + 2}"

    def _resolve_clock_label(self, status):
        dev = getattr(self.win, "dev", None)
        if dev is not None:
            proto = getattr(dev, "proto", None)
            family = getattr(dev, "family", "")
            try:
                if family == "latter" and proto is not None and status.get("dev_status") is not None:
                    decode = proto.decode_usb_status if dev.bus == "USB" else proto.decode_status
                    info = decode(status["dev_status"])
                    src = str(info.get("source") or "").strip() if isinstance(info, dict) else ""
                    if src and src not in ("-", "\u2014", "unknown", "None"):
                        return src
                elif (family == "former" and proto is not None
                      and status.get("dev_status") is not None):
                    info = proto.decode_status(status["dev_status"], status.get("dev_status2", 0))
                    src = str(info.get("source") or "").strip() if isinstance(info, dict) else ""
                    if src and src not in ("-", "\u2014", "unknown", "None"):
                        return src
            except Exception:
                pass
        st = getattr(self.win, "st", None)
        if isinstance(st, dict):
            hw = st.get("hw")
            if isinstance(hw, dict) and hw.get("clock"):
                return str(hw["clock"]).replace("_", " ").title()
        return "Internal"

    def _apply_out_gain(self, pair, db):
        st = self.win.st
        key = strip_key("out", pair)
        old = get_strip_db(st, key)
        set_strip_db(st, key, db)
        if hasattr(self.win, "out_moved"):
            self.win.out_moved(key, old, db)
        elif hasattr(self.win, "push_matrix"):
            self.win.push_matrix()

    def _apply_out_mute(self, pair, on):
        if hasattr(self.win, "set_out_mute"):
            self.win.set_out_mute(pair, bool(on))
        else:
            self.win.st["out"][pair]["mute"] = bool(on)
            if hasattr(self.win, "push_matrix"):
                self.win.push_matrix()
        if hasattr(self.win, "sync_strips"):
            self.win.sync_strips()
        if hasattr(self.win, "refresh_tray"):
            self.win.refresh_tray()

    # Slots
    def _on_main_slider(self, val):
        if self._syncing:
            return
        cr = control_room.control_room(self.win.st)
        pair = cr["main"]
        if pair == control_room.NO_PAIR:
            return
        db = _slider_to_db(val)
        self._apply_out_gain(pair, db)
        self.main_db.setText(_fmt_readout(db))

    def _reset_main_gain(self):
        cr = control_room.control_room(self.win.st)
        pair = cr["main"]
        if pair == control_room.NO_PAIR:
            return
        self._apply_out_gain(pair, 0.0)
        self.sync_state()

    def _on_main_mute(self, on):
        if self._syncing:
            return
        cr = control_room.control_room(self.win.st)
        pair = cr["main"]
        if pair == control_room.NO_PAIR:
            return
        self._apply_out_mute(pair, on)

    def _on_phones_slider(self, val):
        if self._syncing:
            return
        phones = control_room.control_room(self.win.st).get("phones") or []
        if not phones:
            return
        db = _slider_to_db(val)
        self._apply_out_gain(phones[0], db)
        self.phones_db.setText(_fmt_readout(db))

    def _reset_phones_gain(self):
        phones = control_room.control_room(self.win.st).get("phones") or []
        if not phones:
            return
        self._apply_out_gain(phones[0], 0.0)
        self.sync_state()

    def _on_phones_mute(self, on):
        if self._syncing:
            return
        phones = control_room.control_room(self.win.st).get("phones") or []
        if not phones:
            return
        self._apply_out_mute(phones[0], on)

    def _on_phones_cue(self, on):
        if self._syncing:
            return
        phones = control_room.control_room(self.win.st).get("phones") or []
        if not phones:
            return
        if hasattr(self.win, "set_cue"):
            self.win.set_cue(phones[0], bool(on))
        else:
            self.win.cue = phones[0] if on else None
            if hasattr(self.win, "push_matrix"):
                self.win.push_matrix()

    def _toggle_cr(self, key):
        if self._syncing:
            return
        control_room.toggle(self.win.st, key)
        if hasattr(self.win, "push_matrix"):
            self.win.push_matrix()
        self.sync_state()

    def _on_recall(self):
        if hasattr(self.win, "recall_main"):
            self.win.recall_main()
        else:
            cr = control_room.control_room(self.win.st)
            if cr["main"] != control_room.NO_PAIR:
                self._apply_out_gain(cr["main"], cr["recall_db"])
        self.sync_state()

    def _on_preset(self, slot):
        if hasattr(self.win, "command"):
            self.win.command("recall", slot)
        elif hasattr(self.win, "recall_slot"):
            self.win.recall_slot(slot)
        self.sync_state()

    def _on_open_app(self):
        self.hide()
        if hasattr(self.win, "command"):
            self.win.command("show")
        elif hasattr(self.win, "show_window"):
            self.win.show_window()

    def _on_quit(self):
        self.hide()
        if hasattr(self.win, "command"):
            self.win.command("quit")
        elif hasattr(self.win, "quit_app"):
            self.win.quit_app()
