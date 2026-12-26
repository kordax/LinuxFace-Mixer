"""Per-channel settings popup, like TotalMix's channel settings (the wrench on each strip).

Fireface 802: phase invert on every hardware input and output, Level and Gain on AN 1-8 inputs,
48V and Inst on AN 9-12, and Level on AN 1-8 outputs. On a stereo strip the settings apply to
both channels, except phase, which is per side.

Fireface 800: front/rear jack on AN 1, 7 and 8, 48V on AN 7-10, and Drive, Limiter and Speaker
Emulation on the AN 1 instrument input.

Fireface 400: 48V and gain on AN 1/2, instrument, pad and gain on AN 3/4.

Fireface UCX II: phase invert on every input and output, gain on AN 1-8, 48V on AN 1/2, Level on
AN 3-8, Hi-Z on AN 3/4, Autoset on AN 1-4, and Level on AN 1-6 and the phones outputs.

Fireface UFX, UFX II, UFX III and UFX+: phase invert on every input and output, input gain/reference
levels, 48V, Hi-Z and Autoset on mic inputs, and output reference levels. Input and playback
settings also include stereo linking and width.

With TotalMix FX effects (802, original UFX, UCX II): FX Send on inputs and playback channels,
FX Return on outputs, and on the UCX II's outputs a button for the Room EQ. The UFX II, III and +
also have input FX Send and output FX Return controls.
"""
import html

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QPushButton, QSlider, QSpinBox, QVBoxLayout,
)

from . import fireface400 as ff400
from . import fireface800 as ff800
from . import fireface802 as ff
from . import fx
from . import ucx2, ufx, ufx2, ufx3, ufxplus
from .devices import UFX_INPUT_DEVICES
from .fx_panels import LevelKnob, ValueKnob
from . import theme
from .theme import key_label, px


def supports_width(dev):
    """True if dev supports per-pair stereo width in channel settings and matrix computation."""
    return (bool(getattr(dev, "supports_width", False))
            or dev.key in UFX_INPUT_DEVICES or dev.key == "ucx2")


def clamp_popup(popup, pos):
    """Move popup to pos, clamped inside the screen's available geometry so it never clips."""
    popup.adjustSize()
    screen = QApplication.screenAt(pos) or popup.screen() or QApplication.primaryScreen()
    if screen is None:
        popup.move(pos)
        return
    geo = screen.availableGeometry()
    w, h = popup.width(), popup.height()
    x = max(geo.left(), min(pos.x(), geo.right() - w + 1))
    y = max(geo.top(), min(pos.y(), geo.bottom() - h + 1))
    popup.move(x, y)


class _NoWheelDoubleSpinBox(QDoubleSpinBox):
    """Preamp gain box: ignores scroll wheel and commits typed text only on Enter/focus-out."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setKeyboardTracking(False)

    def wheelEvent(self, e):
        e.ignore()


class _NoWheelSpinBox(QSpinBox):
    """Integer control box: ignores scroll wheel and commits typed text only on Enter/focus-out."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setKeyboardTracking(False)

    def wheelEvent(self, e):
        e.ignore()


class _BalanceSlider(QSlider):
    """Horizontal balance slider: ignores accidental wheel moves and double-click centres."""

    def wheelEvent(self, e):
        e.ignore()

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.setValue(0)
        else:
            super().mouseDoubleClickEvent(e)


class ChannelSettings(QFrame):
    changed = Signal()
    room_eq_requested = Signal()
    stereo_requested = Signal(bool)

    def __init__(self, dev, settings, kind, channels, title, parent=None, input_mix=None,
                 stereo_available=False, mix=None):
        """settings: the device settings dict (st["hw"]), edited in place."""
        super().__init__(parent, Qt.Popup)
        spec = theme.current()
        self.setObjectName("chansettings")
        self.setStyleSheet(
            f"QFrame#chansettings{{background:{spec.panel};"
            f"border:1px solid {spec.hair_strong};border-radius:{px(spec.radius_lg)}px}}")
        self.dev = dev
        self.s = settings
        self.kind = kind
        self.channels = list(channels)
        self.input_mix = input_mix
        self._mismatch_checks = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(px(12), px(10), px(12), px(12))
        lay.setSpacing(px(8))
        lay.addWidget(QLabel(f"<b>{html.escape(title)}</b> "
                             f"<span style='color:{spec.dim}'>settings</span>"))
        if input_mix is not None:
            stereo = QCheckBox("Stereo")
            stereo.setChecked(len(channels) == 2)
            stereo.setEnabled(stereo_available)
            stereo.toggled.connect(self.stereo_requested.emit)
            lay.addWidget(stereo)
        grid = QGridLayout()
        grid.setHorizontalSpacing(px(10))
        grid.setVerticalSpacing(px(5))
        lay.addLayout(grid)
        if kind != "play":
            {ff800: self._build_ff800, ff400: self._build_ff400, ucx2: self._build_ucx2,
             ufx: self._build_ufx, ufx2: self._build_ufx2,
             ufx3: self._build_ufx3, ufxplus: self._build_ufxplus}.get(
                dev.proto, self._build_ff802)(grid)
        if dev.fx is not None:
            self._build_fx(lay, dev.fx)
        elif dev.proto in (ufx2, ufx3, ufxplus):
            if kind == "in":
                self._build_ufx_level(lay, "input_fx_send", "FX Send")
            elif kind == "out":
                self._build_ufx_level(lay, "output_fx_return", "FX Return")
            elif input_mix is not None:
                lay.addWidget(QLabel("Playback FX Send is not supported yet"))
        width_mix = input_mix if input_mix is not None else (
            mix if mix is not None and supports_width(dev) else None)
        if width_mix is not None and kind in ("in", "play") and len(channels) == 2:
            pair = channels[0] // 2
            widths = width_mix["input_width" if kind == "in" else "play_width"]
            knob = ValueKnob("Width", -1.0, 1.0, widths[pair], 1.0,
                             step=0.01)
            knob.setToolTip("Mixer routing width: 1 stereo, 0 mono, -1 swapped. "
                            "Does not change the hardware FX send.\n" + knob.toolTip())
            knob.changed.connect(lambda value: self._set(widths, [pair], value))
            lay.addWidget(knob)
        self._mismatch_label = QLabel()
        self._mismatch_label.setObjectName("hint")
        self._mismatch_label.setWordWrap(True)
        lay.addWidget(self._mismatch_label)
        self._update_mismatch()

    def showEvent(self, e):
        super().showEvent(e)
        clamp_popup(self, self.pos())

    def _track_mismatch(self, label, values, indices):
        if len(indices) > 1:
            self._mismatch_checks.append((label, values, list(indices)))

    def _update_mismatch(self):
        diff = [label for label, values, indices in self._mismatch_checks
                if any(values[i] != values[indices[0]] for i in indices[1:])]
        if diff:
            self._mismatch_label.setText(
                f"Note: L and R differ for {', '.join(diff)}; editing sets both.")
            self._mismatch_label.show()
        else:
            self._mismatch_label.hide()

    def _build_fx(self, lay, model):
        """FX Send (inputs, playback) or FX Return (outputs), as in TotalMix's channel settings;
        on the UCX II's outputs, the Room EQ button."""
        f = self.s["fx"]
        values = f["ret"] if self.kind == "out" else f["send"][self.kind]
        row = QHBoxLayout()
        knob = LevelKnob("FX Return" if self.kind == "out" else "FX Send",
                         values[self.channels[0]])
        knob.setToolTip(("How much of the reverb and echo this output hears"
                         if self.kind == "out" else "Level into the reverb and echo")
                        + " · " + knob.toolTip().split("\n", 1)[1])
        knob.changed.connect(lambda _v: self._set(
            values, fx.effect_channels(self.kind, self.channels), knob.level()))
        row.addWidget(knob)
        if self.kind == "out" and model.room_eq:
            room = QPushButton("Room EQ…")
            room.setCheckable(True)
            room.setChecked(f["room"][self.channels[0]]["on"])
            room.setToolTip("Delay, volume calibration and a 9-band EQ for this output")
            room.clicked.connect(lambda: (room.setChecked(f["room"][self.channels[0]]["on"]),
                                          self.room_eq_requested.emit(), self.close()))
            row.addWidget(room, 0, Qt.AlignVCenter)
        row.addStretch(1)
        lay.addLayout(row)

    def _build_ufx_level(self, lay, key, label):
        values = self.s[key]
        current = [values[c] for c in self.channels]
        knob = LevelKnob(label, current[0])
        status = QLabel()
        status.setWordWrap(True)

        def update_status():
            selected = [values[c] for c in self.channels]
            if any(v is None for v in selected):
                status.setText(f"{label} hardware value unknown until set")
            elif any(v != selected[0] for v in selected):
                status.setText(f"{label} differs between channels")
            else:
                status.setText("")

        def set_level(value):
            self._set(values, self.channels, value)
            update_status()

        knob.changed.connect(lambda _v: set_level(
            fx.FX_MIN_DB if knob.level() is None else knob.level()))
        off = QPushButton(f"Set {label} off")
        off.clicked.connect(lambda: (knob.set_value(fx.FX_MIN_DB), set_level(fx.FX_MIN_DB)))
        update_status()
        row = QHBoxLayout()
        row.addWidget(knob)
        row.addWidget(off)
        lay.addLayout(row)
        lay.addWidget(status)

    def _phase(self, grid, part):
        """Phase invert per side; returns the next grid row."""
        sides = ("L", "R") if len(self.channels) == 2 else ("",)
        for row, (c, side) in enumerate(zip(self.channels, sides)):
            box = QCheckBox(f"Phase invert {side}".strip())
            box.setChecked(part["phase"][c])
            box.toggled.connect(lambda on, ch=c: self._set(part["phase"], [ch], on))
            grid.addWidget(box, row, 0, 1, 2)
        return len(sides)

    def _combo(self, grid, row, label, items, values, indices):
        self._track_mismatch(label, values, indices)
        grid.addWidget(key_label(label), row, 0)
        combo = QComboBox()
        combo.addItems(items)
        combo.setCurrentIndex(max(0, min(len(items) - 1, int(values[indices[0]]))))
        combo.currentIndexChanged.connect(lambda i: self._set(values, indices, i))
        grid.addWidget(combo, row, 1)
        return row + 1

    def _gain(self, grid, row, values, indices, maximum, step=0.5, scale=1, normalize=None):
        """A gain control in dB for values stored in units of 1/scale dB."""
        self._track_mismatch("Gain", values, indices)
        if self.input_mix is not None:
            knob = ValueKnob("Gain", 0.0, maximum, values[indices[0]] / scale,
                             0.0, step=step, unit="dB")
            def set_knob(v):
                v = normalize(v) if normalize else v
                knob.set_value(v)
                self._set(values, indices, round(v * scale) if scale != 1 else v)
            knob.changed.connect(set_knob)
            grid.addWidget(knob, row, 0, 1, 2)
            return row + 1
        grid.addWidget(key_label("Gain"), row, 0)
        gain = _NoWheelDoubleSpinBox()
        gain.setRange(0.0, maximum)
        gain.setSingleStep(step)
        gain.setDecimals(1 if step < 1 else 0)
        gain.setSuffix(" dB")
        gain.setValue(values[indices[0]] / scale)
        def set_gain(v):
            v = normalize(v) if normalize else v
            gain.blockSignals(True)
            gain.setValue(v)
            gain.blockSignals(False)
            self._set(values, indices, round(v * scale) if scale != 1 else round(v, 1))
        gain.valueChanged.connect(set_gain)
        grid.addWidget(gain, row, 1)
        return row + 1

    def _balance(self, grid, row, values, indices):
        """Output balance control (-100..+100) with synced slider and spinbox."""
        self._track_mismatch("Balance", values, indices)
        grid.addWidget(key_label("Balance"), row, 0)
        holder = QHBoxLayout()
        holder.setSpacing(px(6))
        val = max(-100, min(100, int(round(values[indices[0]]))))
        slider = _BalanceSlider(Qt.Horizontal)
        slider.setRange(-100, 100)
        slider.setValue(val)
        slider.setMinimumWidth(px(76))
        slider.setToolTip("Output balance (-100 L to +100 R) · double-click to centre")
        slider.setAccessibleName("Output balance slider")
        spin = _NoWheelSpinBox()
        spin.setRange(-100, 100)
        spin.setValue(val)
        spin.setAccessibleName("Output balance")

        def update_balance(v):
            v = max(-100, min(100, int(v)))
            if slider.value() != v:
                slider.blockSignals(True)
                slider.setValue(v)
                slider.blockSignals(False)
            if spin.value() != v:
                spin.blockSignals(True)
                spin.setValue(v)
                spin.blockSignals(False)
            self._set(values, indices, v)

        slider.valueChanged.connect(update_balance)
        spin.valueChanged.connect(update_balance)
        holder.addWidget(slider, 1)
        holder.addWidget(spin)
        grid.addLayout(holder, row, 1)
        return row + 1

    def _check(self, grid, row, label, values, indices):
        self._track_mismatch(label, values, indices)
        box = QCheckBox(label)
        box.setChecked(bool(values[indices[0]]))
        box.toggled.connect(lambda on: self._set(values, indices, on))
        grid.addWidget(box, row, 0, 1, 2)
        return row + 1

    def _build_ff802(self, grid):
        kind, channels = self.kind, self.channels
        part = self.s["in" if kind == "in" else "out"]
        row = self._phase(grid, part)
        line = [c for c in channels if c < ff.N_LINE_IN]
        mic = [c - ff.N_LINE_IN for c in channels if ff.N_LINE_IN <= c < ff.N_LINE_IN + ff.N_MIC_IN]
        if kind == "in" and line:
            row = self._combo(grid, row, "Level", ff.IN_LEVELS, part["level"], line)
            row = self._gain(grid, row, part["gain"], line, ff.LINE_GAIN_MAX_DB)
        if kind == "in" and mic:
            row = self._check(grid, row, "48V phantom power", part["p48"], mic)
            p48 = grid.itemAtPosition(row - 1, 0).widget()
            inst_on = any(part["inst"][m] for m in mic)   # either side of a linked pair
            p48.setEnabled(not inst_on)
            inst = QCheckBox("Inst (Hi-Z)")
            inst.setChecked(inst_on)
            inst.setToolTip("Instrument input. Switches 48V off")

            def set_inst(on):
                ff.set_inst(self.s, mic, on)
                if on:
                    p48.setChecked(False)       # set_inst() cleared the stored 48V
                p48.setEnabled(not on)
                self.changed.emit()
            inst.toggled.connect(set_inst)
            grid.addWidget(inst, row, 0, 1, 2)
            row += 1
        if kind == "out" and line:
            row = self._combo(grid, row, "Level", ff.OUT_LEVELS, part["level"], line)

    def _build_ff800(self, grid):
        s, row = self.s, 0
        for c in self.channels:
            name = ff800.chan_label("in", c)
            if c in ff800.JACK_INPUTS:
                j = ff800.JACK_INPUTS.index(c)
                grid.addWidget(key_label(f"{name} input"), row, 0)
                jack = QComboBox()
                for key, label in ff800.JACKS:
                    jack.addItem(label + (" (Inst)" if c == ff800.INST_IN and key == "front"
                                          else ""), key)
                jack.setCurrentIndex(max(0, jack.findData(s["jacks"][j])))
                jack.activated.connect(
                    lambda i, w=jack, j=j: self._set(s["jacks"], [j], w.itemData(i)))
                grid.addWidget(jack, row, 1)
                row += 1
            if c in ff800.P48_INPUTS:
                p = ff800.P48_INPUTS.index(c)
                box = QCheckBox(f"{name} 48V phantom power")
                box.setChecked(s["p48"][p])
                box.toggled.connect(lambda on, p=p: self._set(s["p48"], [p], on))
                grid.addWidget(box, row, 0, 1, 2)
                row += 1
            if c == ff800.INST_IN:
                for key, label in (("drive", "Drive (+25 dB)"), ("limiter", "Limiter"),
                                   ("speaker_emu", "Speaker emulation")):
                    box = QCheckBox(label)
                    box.setChecked(s[key])
                    box.toggled.connect(lambda on, k=key: self._set_key(k, on))
                    grid.addWidget(box, row, 0, 1, 2)
                    row += 1

    def _build_ff400(self, grid):
        s, row = self.s, 0
        mic = [ff400.MIC_INPUTS.index(c) for c in self.channels if c in ff400.MIC_INPUTS]
        inst = [ff400.INST_INPUTS.index(c) for c in self.channels if c in ff400.INST_INPUTS]
        if mic:
            row = self._check(grid, row, "48V phantom power", s["p48"], mic)
            row = self._gain(grid, row, s["mic_gain"], mic, ff400.MIC_GAIN_MAX, step=1)
        if inst:
            row = self._check(grid, row, "Instrument", s["inst"], inst)
            row = self._check(grid, row, "Pad", s["pad"], inst)
            row = self._gain(grid, row, s["line_gain"], inst, ff400.LINE_GAIN_MAX / 2, scale=2)

    @staticmethod
    def _ucx2_indices(values, channels, total, phones_only=False):
        """Map channel list to indices in a UCX II per-channel, per-pair, or phones list."""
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

    def _build_ucx2(self, grid):
        kind, channels = self.kind, self.channels
        part = self.s["in" if kind == "in" else "out"]
        row = self._phase(grid, part)
        if kind == "in":
            analog = [c for c in channels if c < ucx2.N_ANALOG_IN]
            if analog:
                step = 1.0 if analog[0] in ucx2.MIC_INPUTS else 0.5
                row = self._gain(grid, row, part["gain"], analog, ucx2.gain_max(analog[0]),
                                 step=step)
            mic = [ucx2.MIC_INPUTS.index(c) for c in channels if c in ucx2.MIC_INPUTS]
            if mic:
                row = self._check(grid, row, "48V phantom power", part["p48"], mic)
            level = [ucx2.LEVEL_INPUTS.index(c) for c in channels if c in ucx2.LEVEL_INPUTS]
            if level:
                row = self._combo(grid, row, "Level", ucx2.IN_LEVELS, part["level"], level)
            hiz = [ucx2.HIZ_INPUTS.index(c) for c in channels if c in ucx2.HIZ_INPUTS]
            if hiz:
                row = self._check(grid, row, "Hi-Z (instrument)", part["hiz"], hiz)
            auto = [ucx2.AUTOSET_INPUTS.index(c) for c in channels if c in ucx2.AUTOSET_INPUTS]
            if auto:
                row = self._check(grid, row, "Autoset", part["autoset"], auto)
                grid.itemAtPosition(row - 1, 0).widget().setToolTip(
                    "Lowers the gain automatically before the input clips")
            if "ms_proc" in part:
                idxs = self._ucx2_indices(part["ms_proc"], channels, ucx2.N_IN)
                if idxs:
                    row = self._check(grid, row, "M/S Proc", part["ms_proc"], idxs)
                    box = grid.itemAtPosition(row - 1, 0).widget()
                    box.setEnabled(len(channels) == 2)
                    box.setToolTip(
                        "Mid/Side matrix decoding for a stereo input pair" if len(channels) == 2
                        else "Link this pair to stereo to enable M/S Proc")
        else:
            analog = [c for c in channels if c < ucx2.N_LINE_OUT + 2]
            if analog:
                items = ucx2.OUT_LEVELS if analog[0] < ucx2.N_LINE_OUT else ucx2.PHONES_LEVELS
                row = self._combo(grid, row, "Level", items, part["level"], analog)
            if "balance" in part:
                idxs = self._ucx2_indices(part["balance"], channels, ucx2.N_OUT)
                if idxs:
                    row = self._balance(grid, row, part["balance"], idxs)
            if "loopback" in part:
                idxs = self._ucx2_indices(part["loopback"], channels, ucx2.N_OUT)
                if idxs:
                    row = self._check(grid, row, "Loopback", part["loopback"], idxs)
                    grid.itemAtPosition(row - 1, 0).widget().setToolTip(
                        "Routes this hardware output back into the matching software input")
            if "mono" in part:
                idxs = self._ucx2_indices(part["mono"], channels, ucx2.N_OUT)
                if idxs:
                    row = self._check(grid, row, "Mono", part["mono"], idxs)
                    grid.itemAtPosition(row - 1, 0).widget().setToolTip(
                        "Sums left and right channels to mono on this output")
            if "crossfeed" in part:
                cf_allowed = getattr(ucx2, "CROSSFEED_OUTPUTS", None)
                cf_chans = ([c for c in channels if c in cf_allowed]
                            if cf_allowed is not None else channels)
                idxs = self._ucx2_indices(part["crossfeed"], cf_chans, ucx2.N_OUT,
                                          phones_only=cf_allowed is None)
                if idxs:
                    items = getattr(ucx2, "CROSSFEED_LEVELS",
                                    ("Off", "1", "2", "3", "4", "5"))
                    row = self._combo(grid, row, "Crossfeed", items, part["crossfeed"], idxs)

    def _build_ufx3(self, grid):
        kind, channels = self.kind, self.channels
        part = self.s["in" if kind == "in" else "out"]
        row = self._phase(grid, part)
        if kind == "in":
            analog = [c for c in channels if c < ufx3.N_ANALOG_IN]
            line = [c for c in analog if c < ufx3.N_LINE_IN]
            mic = [ufx3.MIC_INPUTS.index(c) for c in analog if c in ufx3.MIC_INPUTS]
            if line:
                row = self._combo(grid, row, "Level", ufx3.IN_LEVELS, part["level"], line)
            if analog:
                maximum = ufx3.MIC_GAIN_MAX_DB if analog[0] in ufx3.MIC_INPUTS \
                    else ufx3.LINE_GAIN_MAX_DB
                row = self._gain(grid, row, part["gain"], analog, maximum)
            if mic:
                row = self._check(grid, row, "48V phantom power", part["p48"], mic)
                row = self._check(grid, row, "Hi-Z (instrument)", part["hiz"], mic)
                row = self._check(grid, row, "Autoset", part["autoset"], mic)
        else:
            outputs = [c for c in channels if c < len(ufx3.ANALOG_OUTPUTS)]
            for c in outputs:
                levels = (ufx3.OUT_LEVELS_XLR if c < 2 else
                          ufx3.OUT_LEVELS if c < ufx3.N_LINE_OUT else ufx3.PHONES_LEVELS)
                row = self._combo(grid, row, f"{ufx3.chan_label('out', c)} level",
                                  levels, part["level"], [c])

    def _build_ufx(self, grid):
        self._build_ufx_controls(grid, ufx, input_gain=True)

    def _build_ufx2(self, grid):
        self._build_ufx_controls(grid, ufx2, input_gain=False)

    def _build_ufxplus(self, grid):
        self._build_ufx_controls(grid, ufxplus, input_gain=False)

    def _build_ufx_controls(self, grid, proto, input_gain):
        channels = self.channels
        part = self.s["in" if self.kind == "in" else "out"]
        row = self._phase(grid, part)
        if self.kind == "in":
            line = [c for c in channels if c < proto.N_LINE_IN]
            mic = [proto.MIC_INPUTS.index(c) for c in channels if c in proto.MIC_INPUTS]
            analog = [c for c in channels if c < proto.N_ANALOG_IN]
            if line:
                row = self._combo(grid, row, "Level", proto.IN_LEVELS, part["level"], line)
            if input_gain and mic:
                row = self._gain(grid, row, part["gain"], mic, proto.MIC_GAIN_MAX_DB)
            elif not input_gain and analog:
                maximum = (proto.MIC_GAIN_MAX_DB if analog[0] in proto.MIC_INPUTS
                           else proto.LINE_GAIN_MAX_DB)
                normalize = ((lambda v: proto.mic_gain(v, any(part["hiz"][m] for m in mic)))
                             if proto is ufxplus and mic else None)
                row = self._gain(grid, row, part["gain"], analog, maximum, normalize=normalize)
            if mic:
                row = self._check(grid, row, "48V phantom power", part["p48"], mic)
                if proto is ufxplus:
                    box = QCheckBox("Hi-Z (instrument)")
                    box.setChecked(any(part["hiz"][m] for m in mic))
                    box.setToolTip("Hi-Z gain is 8–50 dB; mic gain is 0 or 8–75 dB.")
                    gain_widget = grid.itemAtPosition(row - 2, 0 if self.input_mix is not None
                                                      else 1).widget()

                    def set_hiz(on):
                        for n in mic:
                            part["hiz"][n] = on
                        for c in analog:
                            part["gain"][c] = proto.mic_gain(part["gain"][c], on)
                        if self.input_mix is not None:
                            gain_widget.set_value(part["gain"][analog[0]])
                        else:
                            gain_widget.blockSignals(True)
                            gain_widget.setValue(part["gain"][analog[0]])
                            gain_widget.blockSignals(False)
                        self.changed.emit()
                    box.toggled.connect(set_hiz)
                    grid.addWidget(box, row, 0, 1, 2)
                    row += 1
                else:
                    row = self._check(grid, row, "Hi-Z (instrument)", part["hiz"], mic)
                row = self._check(grid, row, "Autoset", part["autoset"], mic)
                grid.itemAtPosition(row - 1, 0).widget().setToolTip(
                    "Lowers the gain automatically before the input clips")
        else:
            outputs = [c for c in channels if c < proto.N_LINE_OUT + 4]
            for c in outputs:
                levels = (proto.OUT_LEVELS_XLR if c < 2 else
                          proto.OUT_LEVELS if c < proto.N_LINE_OUT else proto.PHONES_LEVELS)
                row = self._combo(grid, row, f"{proto.chan_label('out', c)} level",
                                  levels, part["level"], [c])

    def _set_key(self, key, v):
        self.s[key] = v
        self.changed.emit()

    def _set(self, values, indices, v):
        for i in indices:
            values[i] = v
        self._update_mismatch()
        self.changed.emit()
