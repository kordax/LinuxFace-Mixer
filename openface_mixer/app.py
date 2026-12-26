"""Main window: wires the model, the engine link, the hardware panel and the widgets together."""
import copy
import fcntl
import inspect
import json
import os
import sys
import time
from pathlib import Path

from PySide6.QtCore import QProcess, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import (
    QColor, QFont, QIcon, QKeySequence, QPainter, QPen, QPixmap, QShortcut,
)
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (
    QAbstractButton, QApplication, QCheckBox, QColorDialog, QComboBox, QFileDialog, QFrame,
    QHBoxLayout, QInputDialog, QLabel, QMainWindow, QMenu, QMessageBox, QPushButton, QScrollArea,
    QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from . import APP_ID, APP_NAME
from . import arc, commands, config, control_room, fx, hardware, hdspe, osc_remote, sinks, theme, tray
from .channel_settings import ChannelSettings, clamp_popup, supports_width
from .fx_panels import CurveView, DynamicsPanel, EqPanel, FxUnitPanel, RoomEqPanel
from .config import (
    PANEL_KEYS, UI_SCALES,
    channel_fx_presets_file, device_block, load_device_choice, load_panel_prefs, load_state,
    load_theme, load_ui, load_ui_scale, load_window, presets_file, previous_mix_file,
    save_capture_levels, save_device_choice, save_panel_prefs, save_sinks, save_state, save_theme,
    save_ui, save_ui_scale, save_window,
)
from .control_panel import ArcLink, ControlRoomPanel
from .devices import DEVICES, UFX_INPUT_DEVICES, detect
from .desktop_volume import DesktopVolume
from .engine import Engine
from .hardware import Hardware, pw_digiface_card
from .matrix_view import MatrixView
from .mackie_link import MackiePanel
from .mini_mixer import MiniMixerPopup
from .panels import ChannelInspectorDock, HardwareFaceplateDeck, LeftNavRail, MonitorDockBar
from .model import (
    CONTROL_ROOM_VIEW, N_GROUPS, N_IN, N_SLOTS, N_SRC, NEG_INF,
    any_solo, apply_layout, apply_mix, clear_sends, clear_sends_outside, compute_matrix,
    compute_out_gains, copy_mix, copy_sends, default_state,
    db2lin, display_name, extract_layout, extract_mix, fader_db, get_strip_db, group_follow, group_members,
    mute_group, parse_key, paste_mix, paste_sends, remove_mirror, set_mirror, set_mute_group,
    set_stereo, set_strip_color, set_strip_db, set_strip_hidden, set_strip_icon, speed_mode,
    strip_channels, strip_color, strip_hidden, strip_icon, strip_key, strip_submix, submix_of,
    trim_sends,
)
from .presets import (
    PresetBank, export_mix, export_workspace, import_mix, import_workspace,
    load_channel_fx_presets, save_channel_fx_presets,
)
from .remote_link import LEVEL_MS, RemoteLink, RemotePanel, remote_settings
from .settings_panel import SettingsPanel, SettingsWindow, ask, hw_color, hw_words, light
from .theme import (
    ACCENT, CHANNEL_COLORS, CHANNEL_ICONS, GROUP_COLOR, KIND_COLOR, MUTE, PANEL, SOLO, WARN,
    app_dpr, apply_theme, compact_boxes, icon_pixmap, px,
)
from .tray_icon import Tray
from .widgets import QWIDGETSIZE_MAX, Meter, Row, Strip, small_button


def app_icon_path():
    """Return the LinuxFace Mixer SVG icon path, falling back to openface-mixer.svg."""
    here = Path(__file__).parent
    for name in ("linuxface-mixer.svg", "openface-mixer.svg"):
        p = here / name
        if p.is_file():
            return p
    return here / "openface-mixer.svg"


def brand_wordmark_html():
    """Split APP_NAME.upper() cleanly into theme text lead + accent tail wordmark."""
    spec = theme.current()
    brand = APP_NAME.upper().replace(" ", "")
    if brand.endswith("MIXER") and len(brand) > 5:
        lead, tail = brand[:-5], brand[-5:]
    elif brand.endswith("MIX") and len(brand) > 3:
        lead, tail = brand[:-3], brand[-3:]
    else:
        lead, tail = brand, ""
    head = (f"<span style='font-family:Michroma;font-size:{px(14)}px;"
            f"letter-spacing:{px(1.5)}px;color:{spec.text}'>{lead}</span>")
    accent = (f"<span style='font-family:Michroma;font-size:{px(14)}px;"
              f"letter-spacing:{px(1.5)}px;color:{spec.accent}'>{tail}</span>" if tail else "")
    return head + accent


def reason(e):
    """Why a file could not be read or written, without the error number and path that Python
    puts around it."""
    return getattr(e, "strerror", None) or str(e)


class MainWindow(QMainWindow):
    def __init__(self, dev, background=False):
        super().__init__()
        self.dev = dev
        self.background = background       # started without a window: closing hides it
        self.tray = None                   # the tray icon, made once the window is built
        self.setWindowTitle(f"{APP_NAME} - {dev.name}")
        self.engine = Engine(dev)
        self.engine.exit_when_idle(False)
        self._login_start = None           # True once the engine's login start was asked for
        self._desktop_selected = False     # desktop devices are set up (sync_sinks)
        self._hw_seen = False              # the interface was there at some point in this run
        self.hw = Hardware(dev.alsa_card)
        self.ui_scale = load_ui_scale()    # applied by main() through theme.apply_theme
        self.active_theme = load_theme()
        theme.set_theme(self.active_theme)
        self.panel_state = {
            **{k: bool(v) for k, v in theme.current().default_panels.items()},
            **load_panel_prefs(),
        }
        self._focused_key = None
        self._last_telemetry = None
        self._had_saved_state = config.state_file(dev).exists()
        self.st, problem = load_state(dev)
        if dev.key == "ucx2" and not self._had_saved_state and isinstance(self.st.get("hw"), dict):
            self.st["hw"]["hw_edited"] = False
        self._load_notice = {       # said once, when the window is first shown
            "backup": "The saved mix could not be read. The last good copy was loaded.",
            "reset": "The saved mix was damaged. What could not be read was reset to the default.",
        }.get(problem)
        if dev.family == "hdspe":
            self.hw.exact = self.st["hw"]["card"]      # one of several cards of the model
        self.presets = PresetBank(presets_file(dev))
        self.switch_to = None              # device key to reopen the window for, see main()
        self._quitting = False             # Ctrl+Q: close for real even when started in the background
        self.reopen_geometry = None        # where main() puts the window it reopens
        self._scale_reopen = False
        self._scale_prepared = False
        self.rate = 48000
        self.mode = 1                      # speed mode: 1x / 2x / 4x
        self.strips = {}                   # strip key -> Strip (currently built strips)
        self._limited = set()              # HDSPe: crosspoints held at +6 dB (show_limited)
        self.fx_panels = {}                # (kind of panel, strip key) -> open effect panel
        self.fx_clipboard = None           # copied channel effects (Copy / Paste effects)
        self.mix_clipboard = None          # (name, pair, copy_mix()) from Copy mix
        self.sends_clipboard = None        # (name, copy_sends()) from Copy sends
        self._global_mutes = None
        self._global_solos = None
        self._remote_batching = False
        self._remote_batch_dirty = False
        self._remote_batch_selected = None
        self.cue = None                    # output pair heard on Main Out (Cue), never saved
        saver_cls = getattr(config, "AsyncStateSaver", None)
        self._state_saver = saver_cls() if saver_cls is not None else None
        self._save_timer = QTimer(self, singleShot=True, interval=400, timeout=self._debounced_save)
        self.engine_error = None           # why the engine could not be started, shown in Status
        self.engine_status, self.hw_text = None, ""    # as of the last poll, for the tray icon
        self._engine_up = False            # the engine answered the last poll
        self._engine_due = 0.0             # until when a started engine may take to answer
        self._start_timer = QTimer(self, singleShot=True, interval=300, timeout=self.start_engine)
        self._last_meter = time.monotonic()
        self._shown = False                # the polls follow it, see pace_timers()
        self._meter_timer = QTimer(self, timeout=self.update_meters)
        self._engine_timer = QTimer(self, timeout=self.poll_engine)
        self._hw_timer = QTimer(self, timeout=self.poll_hw)
        self._profile_timer = QTimer(self, timeout=self.poll_profile)

        central = QWidget()
        outer = QHBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.left_rail = LeftNavRail(self)
        self.left_rail.view_requested.connect(self.tabs_set_index)
        self.left_rail.panel_toggled.connect(self.set_panel_visible)
        self.left_rail.submix_requested.connect(lambda pair: self.select_out(pair, by_pair=True, reset_strips=True))
        self.left_rail.fx_requested.connect(lambda: self.fx_btn.toggle())
        self.left_rail.settings_requested.connect(lambda: self.settings_btn.toggle())
        outer.addWidget(self.left_rail)
        main = QWidget()
        outer.addWidget(main, 1)
        root = QVBoxLayout(main)
        root.setContentsMargins(px(12), px(8), px(12), px(8))
        root.setSpacing(px(6))
        self.topbar = QWidget()
        self.topbar.setObjectName("topbar")
        self.topbar.setLayout(self._build_top_bar())
        root.addWidget(self.topbar)
        edge = QFrame()
        edge.setObjectName("edge")
        root.addWidget(edge)
        self.faceplate = HardwareFaceplateDeck(self)
        self.faceplate.channel_focused.connect(self.focus_strip_key)
        self.faceplate.close_requested.connect(lambda: self.set_panel_visible("faceplate", False))
        self.faceplate.control_changed.connect(self._panel_control_changed)
        self.faceplate.recall_requested.connect(self.recall_main)
        self.faceplate.phones_requested.connect(self._focus_phones_submix)
        root.addWidget(self.faceplate)

        body = QHBoxLayout()
        body.setSpacing(px(8))
        mixer_page = QWidget()
        # right-click on the workspace (not on a strip): bring hidden channels back
        mixer_page.setContextMenuPolicy(Qt.CustomContextMenu)
        mixer_page.customContextMenuRequested.connect(
            lambda pos: self.workspace_menu(mixer_page.mapToGlobal(pos)))
        rows = QVBoxLayout(mixer_page)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(px(6))
        self.row_in = Row("in", "Hardware Inputs", "", KIND_COLOR["in"])
        self.row_play = Row("play", "Playback", "", KIND_COLOR["play"])
        self.row_out = Row("out", "Hardware Outputs",
                           "master level · click a name tag to edit its submix", KIND_COLOR["out"])
        self.row_in.head_row.addWidget(self._build_mix_tools())
        for r in (self.row_in, self.row_play, self.row_out):
            rows.addWidget(r)
            r.set_folded(r.kind in self.st["folded"])
            r.fold_changed.connect(self.rows_folded)
        rows.addStretch()           # takes the height when every row is folded
        self.matrix = MatrixView(self)
        self.tabs = QStackedWidget()
        self.tabs.addWidget(mixer_page)
        self.tabs.addWidget(self.matrix.scroll)
        self.tabs.currentChanged.connect(self._tab_changed)
        body.addWidget(self.tabs, 1)
        self.inspector = ChannelInspectorDock(self)
        self.inspector.changed.connect(self._inspector_changed)
        self.inspector.close_requested.connect(lambda: self.set_panel_visible("inspector", False))
        self.inspector.popout_requested.connect(self._inspector_popout)
        body.addWidget(self.inspector)
        self.monitor_dock = MonitorDockBar(self)
        self.monitor_dock.control_changed.connect(self._panel_control_changed)
        self.monitor_dock.recall_requested.connect(self.recall_main)
        self.monitor_dock.fx_requested.connect(lambda: self.fx_btn.toggle())
        self.monitor_dock.matrix_requested.connect(lambda: self.tabs.setCurrentIndex(1))
        self.monitor_dock.settings_requested.connect(lambda: self.settings_btn.toggle())
        self.monitor_dock.close_requested.connect(lambda: self.set_panel_visible("monitor_dock", False))
        self.settings = SettingsPanel(self.hw, dev, self.st, self.ui_scale)
        self.settings.eng_btn.clicked.connect(self.restart_engine)
        self.settings.device_selected.connect(self.switch_device)
        self.settings.hw_changed.connect(self.push_matrix)
        self.settings.desktop_audio_changed.connect(self.desktop_audio_changed)
        self.settings.desktop_renamed.connect(self.desktop_renamed)
        self.settings.notice.connect(self.notify)
        self.settings.card_chosen.connect(self.restart_engine)
        self.settings.shown_changed.connect(self.channels_shown)
        self.settings.control_mixer_shown_changed.connect(self.control_mixer_shown)
        self.settings.names_changed.connect(self.set_custom_names)
        self.settings.meters_changed.connect(self.apply_meter_prefs)
        self.settings.meter_mode_changed.connect(self.set_meter_mode)
        self.settings.layout_stored.connect(self.store_layout)
        self.settings.layout_recalled.connect(self.recall_layout)
        self.settings.export_btn.clicked.connect(self.export_mix)
        self.settings.import_btn.clicked.connect(self.import_mix)
        self.settings.save_ws_btn.clicked.connect(self.save_workspace)
        self.settings.load_ws_btn.clicked.connect(self.load_workspace)
        self.settings.reset_btn.clicked.connect(self.reset_mix)
        self.settings.ui_scale_changed.connect(self.set_ui_scale)
        self.settings.theme_changed.connect(lambda k: self.set_theme(k, apply_defaults=True))
        self.settings.panel_toggled.connect(self.set_panel_visible)
        self.settings.restart_requested.connect(self.restart_app)
        self.settings.update_waiting.connect(self.show_update_waiting)
        if dev.key in UFX_INPUT_DEVICES:
            self.settings.mutes_toggle.clicked.connect(self.toggle_global_mutes)
            self.settings.solos_toggle.clicked.connect(self.toggle_global_solos)
            self.settings.global_fx_btn.clicked.connect(self.fx_btn.toggle)
            self.settings.reverb_toggle.toggled.connect(
                lambda on: self.set_global_fx_on("reverb", on))
            self.settings.delay_toggle.toggled.connect(
                lambda on: self.set_global_fx_on("echo", on))
            self.fx_preset_menu = QMenu(self)
            self.fx_preset_menu.aboutToShow.connect(self.fill_fx_presets)
            self.settings.fx_presets_btn.setMenu(self.fx_preset_menu)
        self.arc_keys = arc.assignment(load_ui().get("arc_keys"))   # this computer's ARC
        self.control = ControlRoomPanel(self.st, self.arc_keys)
        self.control.changed.connect(self.push_matrix)
        self.control.arc_keys_changed.connect(self.set_arc_keys)
        self.control.arc_faders = self.arc_faders
        self.control.arc_wheel = self.wheel_name
        self.control.recall.connect(self.recall_main)
        self.settings.add_section(self.control)
        self._build_control_mixer()
        self.desktop_volume = DesktopVolume(self)
        self.desktop_volume.changed.connect(self._refresh_desktop_volumes)
        self.desktop_volume.error.connect(lambda text: self.notify(text, stay=True))
        self.remote_panel = RemotePanel(self.st, dev)
        self.settings.add_section(self.remote_panel)
        self.settings.add_window_row(self.remote_panel.tray_label, self.remote_panel.tray_mode)
        self.mackie = MackiePanel(self.mackie_values, self.mackie_move, self)
        self.settings.add_section(self.mackie)
        self.remote = RemoteLink(self.remote_snapshot, self)
        self.remote.received.connect(self.remote_message)
        if hasattr(self.remote, "batch_begin") and hasattr(self.remote, "batch_end"):
            self.remote.batch_begin.connect(self._remote_batch_begin)
            self.remote.batch_end.connect(self._remote_batch_end)
        self.remote.status_changed.connect(
            lambda st: self.remote_panel.set_status(st, self.remote.target_error))
        self.remote.status_changed.connect(lambda _st: self.pace_timers())
        self.remote_panel.changed.connect(self.apply_remote_settings)
        self.remote_panel.tray_changed.connect(lambda: self.tray.apply())
        self._hw_active = False
        compact_boxes(self.settings)
        self.arc = ArcLink(self)
        self.arc.key.connect(self.arc_key)
        self.arc.encoder.connect(self.arc_encoder)
        self.arc.status_changed.connect(self.arc_status)
        self._talkback_pressed = None     # (time, was it switched on by this press)
        root.addLayout(body, 1)
        root.addWidget(self.monitor_dock)
        self.settings_window = SettingsWindow(self.settings, self)
        self.settings_window.closed.connect(lambda: self.settings_btn.setChecked(False))
        self.settings_btn.toggled.connect(self.settings_window.set_open)
        self.setCentralWidget(central)
        self.mini_mixer = MiniMixerPopup(self)
        self.mini_mixer.visibility_changed.connect(lambda _on: self.pace_timers())
        self.toast = QLabel(central)      # short feedback ("Saved … in slot 3"), see notify()
        self.toast.setObjectName("toast")
        self.toast.hide()
        self.toast.mousePressEvent = lambda _e: self.toast.hide()
        self._toast_timer = QTimer(self, singleShot=True, interval=3500, timeout=self.toast.hide)
        self._build_shortcuts()

        self.apply_meter_prefs()
        self.tabs.setCurrentIndex(int(self.st.get("tab", 0)))
        self._tab_changed(self.tabs.currentIndex())
        self.rebuild_all()
        self._apply_panel_visibility()
        self.settings.set_theme_value(self.active_theme)
        self.settings.set_panel_values(self.panel_state)
        self.refresh_slots()
        self.ensure_engine()
        self.engine_status = self.engine.status()   # so the tray icon starts out right
        if not (self.dev.key == "ucx2" and self.st.get("hw", {}).get("hw_edited") is False):
            self.push_matrix()
        else:
            self.refresh_control_mixer()
            self.refresh_groups()
            self._sync_workspace_panels()
        self.apply_remote_settings()    # also starts the polls a hidden window needs
        scr = QApplication.primaryScreen()
        avail_h = scr.availableGeometry().height() if scr is not None else 960
        self.setMinimumHeight(min(px(640), max(px(340), avail_h - 40)))
        # reopen as it was left: window size and the settings window
        size, settings_open = load_window()
        if settings_open:
            self.settings_btn.setChecked(True)
        width, height = size or (px(1600), px(960))
        if scr is not None:
            ag = scr.availableGeometry()
            width = min(width, ag.width())
            height = min(height, ag.height())
        self.fit_top_bar(width)          # sets the bar's compact minimum before the first resize
        self.resize(width, height)
        self.tab_focus_only()
        self.tray = Tray(self)

    # ------------------------------------------------------------------ top bar
    def _build_top_bar(self):
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(px(8))
        self.wordmark = QLabel(brand_wordmark_html())
        self.wordmark.setMinimumWidth(self.wordmark.sizeHint().width())   # never clipped
        top.addWidget(self.wordmark)
        top.addSpacing(px(8))

        seg = QWidget()
        seg.setObjectName("segment")
        sl = QHBoxLayout(seg)
        sl.setContentsMargins(px(2), px(2), px(2), px(2))
        sl.setSpacing(0)
        self.view_btns = []
        for i, name in enumerate(("Mixer", "Matrix")):
            b = QPushButton(name)
            b.setCheckable(True)
            b.setObjectName("segbtn")
            b.setToolTip(f"{name} view (Ctrl+{i + 1})")
            b.clicked.connect(lambda _=False, n=i: self.tabs.setCurrentIndex(n))
            sl.addWidget(b)
            self.view_btns.append(b)
        top.addWidget(seg)
        top.addSpacing(px(8))

        self.captions = [self._caption("SUBMIX"), self._caption("PRESETS")]
        top.addWidget(self.captions[0])
        self.submix = QComboBox()
        self.submix.setMinimumWidth(px(104))
        self.submix.activated.connect(lambda idx: self.select_out(idx, reset_strips=True))
        top.addWidget(self.submix)
        top.addStretch(1)

        self.status = QLabel("")
        self.status.setObjectName("lcd")
        self.status.setAlignment(Qt.AlignCenter)
        self.status.setMinimumWidth(px(120))
        self.status.setCursor(Qt.PointingHandCursor)     # opens the Status section
        self.status.mousePressEvent = lambda _e: self.settings_btn.setChecked(True)
        self._status_short = False        # narrow window: just the light and "HW DSP"
        top.addWidget(self.status)
        top.addStretch(1)

        top.addWidget(self.captions[1])
        # the eight slots, or one "Presets" menu when the window is narrow
        self.slot_box = QWidget()
        slots = QHBoxLayout(self.slot_box)
        slots.setContentsMargins(0, 0, 0, 0)
        slots.setSpacing(px(3))
        self.slot_btns = []
        for i in range(N_SLOTS):
            b = QPushButton(str(i + 1))
            b.setObjectName("slot")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, n=i: self.slot_clicked(n))
            b.setContextMenuPolicy(Qt.CustomContextMenu)
            b.customContextMenuRequested.connect(lambda pos, n=i: self.slot_menu(n))
            slots.addWidget(b)
            self.slot_btns.append(b)
        top.addWidget(self.slot_box)
        self.store_btn = QPushButton("Store")
        self.store_btn.setObjectName("store")
        self.store_btn.setCheckable(True)
        self.store_btn.setToolTip("Click, then click a slot to save the current mix into it "
                                  "(Esc cancels). An empty slot saves with one click.")
        top.addWidget(self.store_btn)
        self.presets_menu = QMenu(self)
        self.presets_menu.aboutToShow.connect(self._fill_presets_menu)
        self.presets_btn = QPushButton("Presets ▾")
        self.presets_btn.setMenu(self.presets_menu)
        self.presets_btn.setVisible(False)
        top.addWidget(self.presets_btn)

        top.addSpacing(px(4))

        self.theme_combo = QComboBox()
        self.theme_combo.setObjectName("themeCombo")
        self.theme_combo.setToolTip("Switch visual theme live (7 unified themes)")
        self.theme_combo.setSizeAdjustPolicy(QComboBox.AdjustToContentsOnFirstShow)
        self.theme_combo.setMaximumWidth(px(270))
        for tkey, tlabel in theme.theme_list():
            self.theme_combo.addItem(tlabel, tkey)
        idx = self.theme_combo.findData(self.active_theme)
        self.theme_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.theme_combo.activated.connect(
            lambda i: self.set_theme(self.theme_combo.itemData(i), apply_defaults=True))
        top.addWidget(self.theme_combo)

        self.panels_menu = QMenu(self)
        self.panels_menu.aboutToShow.connect(self._fill_panels_menu)
        self.panels_btn = QPushButton("Panels ▾")
        self.panels_btn.setObjectName("panelsBtn")
        self.panels_btn.setMenu(self.panels_menu)
        self.panels_btn.setToolTip("Show or hide unified workspace panels and display scale")
        self.panels_btn.setCursor(Qt.PointingHandCursor)
        top.addWidget(self.panels_btn)

        # TotalMix FX: the Reverb / Echo panel (interfaces with effects only)
        self.fx_btn = QPushButton("FX")
        self.fx_btn.setCheckable(True)
        self.fx_btn.setToolTip("Reverb and Delay (Ctrl+E)" if self.dev.key in UFX_INPUT_DEVICES
                               else "Reverb and Echo (Ctrl+E)")
        self.fx_btn.setCursor(Qt.PointingHandCursor)
        self.fx_btn.toggled.connect(self.show_fx_unit)
        self.fx_btn.setVisible(self.dev.fx is not None or self.dev.key in UFX_INPUT_DEVICES)
        top.addWidget(self.fx_btn)

        self.settings_btn = QPushButton()
        self.settings_btn.setObjectName("gear")
        self.settings_btn.setCheckable(True)
        self.settings_btn.setCursor(Qt.PointingHandCursor)
        self.settings_btn.setIconSize(QSize(px(14), px(14)))
        self.show_update_waiting(False)
        top.addWidget(self.settings_btn)
        return top

    def _build_mix_tools(self):
        """TotalMix's Trim Gains, and its mute and solo groups, at the end of the inputs' title."""
        box = QWidget()
        lay = QHBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(px(3))
        self.trim_btn = small_button("Trim", "#ffffff", "#0b0f1c", width=40,
                                     tip="Trim: a channel's fader moves all of its sends by the "
                                         "same amount, in every submix")
        self.trim_btn.setChecked(self.st["trim"])
        self.trim_btn.toggled.connect(self.set_trim)
        lay.addWidget(self.trim_btn)
        self.group_btns = {}
        for kind, color, ink in (("mute", MUTE.name(), "#021012"), ("solo", SOLO.name(), "#0b0f1c")):
            lay.addSpacing(px(8))
            lay.addWidget(self._caption(kind.upper()))
            for g in range(1, N_GROUPS + 1):
                b = small_button(str(g), color, ink, width=20)
                b.clicked.connect(lambda _=False, k=kind, n=g: self.toggle_group(k, n))
                b.setAccessibleName(f"{kind.title()} group {g}")
                lay.addWidget(b)
                self.group_btns[kind, g] = b
        for b in (self.trim_btn, *self.group_btns.values()):
            b.setFixedHeight(px(16))        # as high as the row's title, which sets the line
        return box

    def show_update_waiting(self, waiting):
        """The gear button, with a dot while the Updates section has an update to install."""
        gear = QIcon()
        size = px(14)
        dpr = self.devicePixelRatioF()
        spec = theme.current()
        for color, state in ((spec.text, QIcon.Off), (spec.accent, QIcon.On)):
            pm = icon_pixmap("settings", color, size, dpr=dpr)
            if pm and waiting:
                pm = QPixmap(pm)
                p = QPainter(pm)
                p.setRenderHint(QPainter.Antialiasing)
                p.setPen(QPen(PANEL, px(1)))        # a dark rim, so it stands off the gear
                p.setBrush(WARN)
                p.drawEllipse(QRectF(size - px(6) - 0.5, 0.5, px(6), px(6)))
                p.end()
            if pm:
                gear.addPixmap(pm, QIcon.Normal, state)
        self.settings_btn.setIcon(gear)
        self.settings_btn.setToolTip("Show or hide settings (Ctrl+,)"
                                     + ("\nAn update is waiting under Updates" if waiting else ""))

    def _build_shortcuts(self):
        """The standard settings key and a few for what people do most."""
        keys = (
            ("Ctrl+,", self.settings_btn.toggle),
            ("Ctrl+E", lambda: (self.dev.fx is not None or self.dev.key in UFX_INPUT_DEVICES)
             and self.fx_btn.toggle()),
            ("Ctrl+1", lambda: self.tabs.setCurrentIndex(0)),
            ("Ctrl+2", lambda: self.tabs.setCurrentIndex(1)),
            ("Ctrl+Shift+L", lambda: self.set_panel_visible("rail", not self.panel_state.get("rail"))),
            ("Ctrl+Shift+F", lambda: self.set_panel_visible("faceplate", not self.panel_state.get("faceplate"))),
            ("Ctrl+Shift+I", lambda: self.set_panel_visible("inspector", not self.panel_state.get("inspector"))),
            ("Ctrl+Shift+M", lambda: self.set_panel_visible("monitor_dock", not self.panel_state.get("monitor_dock"))),
            ("Ctrl+Shift+B", lambda: self.set_panel_visible("blade", not self.panel_state.get("blade"))),
            ("Ctrl+=", lambda: self.step_ui_scale(1)),
            ("Ctrl++", lambda: self.step_ui_scale(1)),
            ("Ctrl+-", lambda: self.step_ui_scale(-1)),
            ("Ctrl+0", lambda: self.set_ui_scale(1.0)),
            ("Escape", self.escape),
            ("Ctrl+W", self.close_fx_panel),
            ("Ctrl+Q", self.quit_app),          # also quits when closing only hides (--background)
        )
        for key, slot in keys:
            sc = QShortcut(QKeySequence(key), self)
            sc.activated.connect(slot)

    def escape(self):
        """Esc un-arms Store (of the presets or the layouts); with nothing to un-arm it closes
        an effects panel."""
        armed = [b for b in (self.store_btn, self.settings.layout_store) if b.isChecked()]
        for b in armed:
            b.setChecked(False)
        if not armed:
            self.close_fx_panel()

    def tab_focus_only(self):
        """Buttons take the keyboard focus from Tab, not from a click, so the focus ring only
        shows for people who use the keyboard."""
        for b in self.findChildren(QAbstractButton):
            if b.focusPolicy() != Qt.NoFocus:
                b.setFocusPolicy(Qt.TabFocus)

    def notify(self, text, stay=False):
        """Brief feedback over the bottom of the mixer, gone after a few seconds. Only for
        things that are also visible elsewhere (nothing has to be read in time); anything else
        is shown with stay, until it is clicked or the next message comes."""
        self.toast.setText(text)
        self.toast.adjustSize()
        area = self.centralWidget().width()
        self.toast.move((area - self.toast.width()) // 2,
                        self.centralWidget().height() - self.toast.height() - px(24))
        self.toast.raise_()
        self.toast.show()
        if stay:
            self._toast_timer.stop()
        else:
            self._toast_timer.start()

    def showEvent(self, e):
        super().showEvent(e)
        if self.settings_window.is_open() and not self.settings_window.isVisible():
            self.settings_window.show_over_parent()
        if not self._shown:
            self._shown = True
            self.engine.read_peaks()    # tells the engine to read the meters again, and
            self._last_meter = time.monotonic()    # drops the peaks held while nobody looked
            self.pace_timers()
            polls = [self.poll_engine]
            if self._needs_hw_poll():
                polls.append(self.poll_hw)
            if self._needs_profile_poll():
                polls.append(self.poll_profile)
            polls.append(self.poll_pw_clock)
            for poll in polls:
                poll()                  # what the window shows is as old as the last hide
        if self._load_notice:
            QTimer.singleShot(0, lambda text=self._load_notice: self.notify(text, stay=True))
            self._load_notice = None
        self.refresh_tray()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.settings_window.hide()
        self._shown = False
        self.pace_timers()
        self.refresh_tray()

    def _needs_hw_poll(self):
        return self.dev.key == "digiface" or self.dev.family == "hdspe"

    def _needs_profile_poll(self):
        return self.dev.bus == "USB"

    def pace_timers(self):
        """Nothing polls for a window nobody sees (closed with --background, never opened, or
        minimised where the desktop says so). Shown: the meters 30 times a second on the Mixer
        tab (or while the tray Mini-Mixer popup is visible), the engine status twice, ALSA controls
        every second on devices that use amixer, and PipeWire card profile every 3 s on USB
        devices. Hidden: amixer, pactl, desktop_volume and disconnected ARC hotplug stop."""
        mini_open = hasattr(self, "mini_mixer") and self.mini_mixer.isVisible()
        levels = LEVEL_MS if self.remote.wants_levels() else 0
        engine = 50 if self._engine_due else 500 if (self._shown or mini_open) else 2000
        meter_ms = 33 if ((self._shown and self.tabs.currentIndex() == 0) or mini_open) else levels
        hw_ms = 1000 if (self._shown and self._needs_hw_poll()) else 0
        profile_ms = 3000 if (self._shown and self._needs_profile_poll()) else 0
        for timer, ms in ((self._meter_timer, meter_ms),
                          (self._engine_timer, engine),
                          (self._hw_timer, hw_ms),
                          (self._profile_timer, profile_ms)):
            if not ms:
                timer.stop()
            elif not timer.isActive() or timer.interval() != ms:
                timer.start(ms)
        dv_fn = getattr(self.desktop_volume, "resume" if self._shown else "pause", None)
        if dv_fn is not None:
            dv_fn()
        if hasattr(self, "arc") and hasattr(self.arc, "set_polling"):
            self.arc.set_polling(self._shown)

    @staticmethod
    def _caption(text):
        lbl = QLabel(text)
        lbl.setObjectName("caption")
        f = lbl.font()
        f.setLetterSpacing(QFont.AbsoluteSpacing, px(2.4))
        lbl.setFont(f)
        return lbl

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.fit_top_bar(e.size().width())
        if hasattr(self, "control_mixer"):
            self._fit_control_mixer(e.size().width())

    def fit_top_bar(self, window_width=None):
        """Drop the top bar's less important parts, one step at a time, until it fits the
        window: first the SUBMIX / PRESETS captions, then the status readout shrinks to its
        light, then the eight preset slots fold into a Presets menu."""
        if window_width is None:
            window_width = self.width()
        # the bar's width after this resize (its own width() still shows the old layout)
        rail_w = (self.left_rail.width() or self.left_rail.sizeHint().width()
                  if hasattr(self, "left_rail") and not self.left_rail.isHidden() else 0)
        avail = max(0, window_width - rail_w - 2 * px(12))
        lay = self.topbar.layout()
        steps = (self._show_captions, self._show_status_detail, self._show_slots, self._show_theme_combo)
        if self.topbar.minimumWidth() == 0:
            # the window may shrink down to the bar's most compact form, not its full one
            for show in steps:
                show(False)
            lay.activate()
            self.topbar.setMinimumWidth(lay.sizeHint().width())
        for show in steps:
            show(True)
        lay.activate()
        for show in steps:
            if lay.sizeHint().width() <= avail:
                break
            show(False)
            lay.activate()

    def _show_theme_combo(self, on):
        if hasattr(self, "theme_combo"):
            self.theme_combo.setVisible(on)

    def _show_captions(self, on):
        for c in self.captions:
            c.setVisible(on)

    def _show_status_detail(self, on):
        if self._status_short == (not on):
            return
        self._status_short = not on
        self.status.setMinimumWidth(px(120) if on else 0)
        self.poll_engine()

    def _show_slots(self, on):
        self.slot_box.setVisible(on)
        self.store_btn.setVisible(on)
        self.presets_btn.setVisible(not on)

    def _fill_presets_menu(self):
        """The Presets menu of a narrow window: recall a slot, or store into one."""
        menu = self.presets_menu
        for old in menu.findChildren(QMenu):     # the last Store submenu
            old.deleteLater()
        menu.clear()
        active = self.st.get("active_slot")
        for i in range(N_SLOTS):
            name = self.presets.name(i)
            a = menu.addAction(f"{i + 1}  {name}" if name else f"{i + 1}  (empty)")
            a.setEnabled(name is not None)
            a.setCheckable(True)
            a.setChecked(name is not None and i == active)
            a.triggered.connect(lambda _=False, n=i: self.recall_slot(n))
        menu.addSeparator()
        store = menu.addMenu("Store current mix in")
        for i in range(N_SLOTS):
            name = self.presets.name(i)
            store.addAction(f"{i + 1}  {name}" if name else f"{i + 1}  (empty)",
                            lambda _=False, n=i: self.store_slot(n))
        self._add_restore_action(menu)

    # ------------------------------------------------------------------ building strips
    def channels(self, kind):
        """The device's channels of this kind ("in", "play", "out") at the current speed."""
        return self.dev.channels(kind, self.mode)

    def standard_label(self, kind, c, pair=False):
        # playback channel n is meant for output n, so it is named like the output
        k = "out" if kind == "play" else kind
        return self.dev.pair_label(k, c, self.mode) if pair else self.dev.chan_label(k, c, self.mode)

    def label(self, kind, c, pair=False):
        """The strip's name: its custom name (while custom names are on) or the standard
        one."""
        key = strip_key("out", c // 2) if kind == "out" else strip_key(kind, c)
        return display_name(self.st, key, self.standard_label(kind, c, pair))

    def shown(self, kind, c):
        """False if channel c is in a group hidden with the SHOW options, or its strip was
        hidden with right-click > Hide channel."""
        k = "out" if kind == "play" else kind
        if self.dev.channel_group(k, c, self.mode) in self.st["hidden"]:
            return False
        key = strip_key("out", c // 2) if kind == "out" else strip_key(kind, c)
        return not strip_hidden(self.st, key)

    def hidden_strips(self):
        """[(key, name)] of the strips hidden one by one, in channel order."""
        found = []
        for kind in ("in", "play"):
            for c in self.channels(kind):
                key = strip_key(kind, c)
                if strip_hidden(self.st, key):
                    pair = c % 2 == 0 and self.st["stereo"][kind][c // 2]
                    found.append((key, self.label(kind, c, pair)))
        for pair in self.out_pairs(all_pairs=True):
            key = strip_key("out", pair)
            if strip_hidden(self.st, key):
                found.append((key, self.label("out", 2 * pair, True)))
        return found

    def hide_strip(self, strip):
        set_strip_hidden(self.st, strip.key, True)
        self.channels_shown()
        self.notify(f"{strip.name} hidden · right-click empty space to show it")

    def unhide_strip(self, key):
        set_strip_hidden(self.st, key, False)
        self.channels_shown()

    def unhide_all(self):
        self.st["hidden_strips"] = []
        self.channels_shown()

    def workspace_menu(self, pos):
        menu = QMenu(self)
        hidden = self.hidden_strips()
        if hidden:
            sub = menu.addMenu("Unhide channel")
            for key, name in hidden:
                sub.addAction(name, lambda _=False, k=key: self.unhide_strip(k))
            menu.addAction("Show all hidden channels", self.unhide_all)
        else:       # a context menu shows only what can be done (HIG: hide, don't dim)
            menu.addAction("No hidden channels").setEnabled(False)
        menu.exec(pos)
        menu.deleteLater()

    def rows_folded(self):
        """A row was folded or unfolded: remembered with the device's state."""
        self.st["folded"] = [r.kind for r in (self.row_in, self.row_play, self.row_out)
                             if r.folded]
        self.schedule_save()

    def out_pairs(self, all_pairs=False):
        return [c // 2 for c in self.channels("out")
                if c % 2 == 0 and (all_pairs or self.shown("out", c))]

    def rebuild_all(self):
        self.rebuild_sources("in")
        self.rebuild_sources("play")
        self.rebuild_outputs()
        self.refresh_control_channels()

    def refresh_control_channels(self):
        ins = self.channels("in")
        pairs = [(self.label("out", 2 * p, True), p) for p in self.out_pairs(all_pairs=True)]
        inputs = [(self.label("in", c), c) for c in ins]
        input_pairs = [(self.label("in", c, True), c) for c in ins if c % 2 == 0 and c + 1 in ins]
        self.control.set_channels(pairs, inputs, input_pairs)

    def rebuild_sources(self, kind):
        chans_all = self.channels(kind)
        present = set(chans_all)
        self.strips = {k: s for k, s in self.strips.items() if not k.startswith(kind + ":")}
        strips = []
        for c in chans_all:
            if c % 2 == 1 and c - 1 in present and self.st["stereo"][kind][c // 2]:
                continue                     # right channel of a linked pair: shares its strip
            if not self.shown(kind, c):
                continue
            has_pair = c % 2 == 0 and c + 1 in present
            chans = strip_channels(self.st, kind, c) if has_pair else [c]
            stereo = len(chans) == 2
            title = self.label(kind, c, pair=stereo)
            key = strip_key(kind, c)
            input_popup = self.dev.key in UFX_INPUT_DEVICES
            s = Strip(key, title, chans, kind, standard=self.standard_label(kind, c, stereo),
                      color=strip_color(self.st, key), icon=strip_icon(self.st, key),
                      show_pan=True, show_stereo=has_pair or input_popup,
                      show_solo=True, show_settings=not input_popup and (
                          (kind == "in" and any(self.dev.channel_has_settings(kind, ch)
                                                for ch in chans))
                          or (self.dev.fx is not None)),
                      show_fx=kind == "in" and self.dev.fx is not None)
            s.stereo.setChecked(stereo)
            s.solo.setChecked(self.st["solo"][kind][c])
            s.solo.toggled.connect(lambda on, k=kind, ch=chans: self.set_solo(k, ch, on))
            if input_popup:
                s.stereo.setText("⚙")
                s.stereo.setToolTip("Channel settings")
                s.stereo.setAccessibleName(f"{title} settings")
                s.stereo.clicked.connect(
                    lambda _on, st=s, linked=stereo: (
                        st.stereo.setChecked(linked),
                        self.channel_settings(st, st.stereo.mapToGlobal(
                            st.stereo.rect().bottomLeft()))))
            else:
                s.stereo.toggled.connect(lambda on, k=kind, ch=c: self.toggle_stereo(k, ch, on))
            s.mute.setChecked(self.st["mute"][kind][c])
            s.mute.toggled.connect(lambda on, k=kind, ch=chans: self.set_mute(k, ch, on))
            if input_popup:
                self.add_strip_fx(s)
            s.fader.changed.connect(lambda db, st=s: self.on_fader(st, db))
            s.pan.changed.connect(lambda v, k=kind, ch=chans: self.set_pan(k, ch, v))
            if input_popup:
                s.destination.show()
                s.destination.clicked.connect(lambda _on=False, st=s: self.open_destinations(st))
            s.context_requested.connect(lambda pos, st=s: self.strip_menu(st, pos))
            s.rename_requested.connect(lambda st=s: self.rename_strip(st))
            s.settings_requested.connect(lambda pos, st=s: self.channel_settings(st, pos))
            s.eq_requested.connect(lambda st=s: self.toggle_fx_panel(st, "eq"))
            s.dyn_requested.connect(lambda st=s: self.toggle_fx_panel(st, "dyn"))
            s.clicked.connect(lambda st=s: self.focus_strip_key(st.key))
            s.set_group(self.st["groups"].get(key))
            strips.append(s)
            self.strips[key] = s
        (self.row_in if kind == "in" else self.row_play).set_strips(strips)
        self.close_stale_fx_panels()
        self.refresh_settings_buttons()
        self.refresh_sends(kind)
        self.matrix.rebuild()
        if self.solo_as_shown(kind):
            self.push_matrix()

    def solo_as_shown(self, kind):
        """Solo is what the strips show: off for a channel without one (hidden, or not there
        at this sample rate), which would silence the submix with nothing on screen to say
        why, and the same on both channels of a linked pair. True if that changed any."""
        solo = self.st["solo"][kind]
        shown = [False] * len(solo)
        for s in (self.row_in if kind == "in" else self.row_play).strips:
            for c in s.channels:
                shown[c] = solo[s.channels[0]]
        changed = shown != solo
        solo[:] = shown
        return changed

    def rebuild_outputs(self):
        self.strips = {k: s for k, s in self.strips.items() if not k.startswith("out:")}
        strips = []
        self.submix.clear()
        for pair in self.out_pairs():
            title = self.label("out", 2 * pair, True)
            key = strip_key("out", pair)
            s = Strip(key, title, [2 * pair, 2 * pair + 1], "out", show_pan=False, show_cue=True,
                      standard=self.standard_label("out", 2 * pair, True),
                      color=strip_color(self.st, key), icon=strip_icon(self.st, key),
                      show_settings=any(self.dev.channel_has_settings("out", ch)
                                        for ch in (2 * pair, 2 * pair + 1)),
                      show_fx=self.dev.fx is not None)
            s.pair = pair
            o = self.st["out"][pair]
            s.set_fader(NEG_INF if o["gain"] is None else o["gain"])
            s.mute.setChecked(o["mute"])
            s.cue.toggled.connect(lambda on, pr=pair: self.set_cue(pr, on))
            s.clicked.connect(lambda pr=pair, sk=key: (self.focus_strip_key(sk),
                                                       self.select_out(pr, by_pair=True, reset_strips=True)))
            s.fader.changed.connect(lambda db, st=s: self.on_fader(st, db))
            s.mute.toggled.connect(lambda on, pr=pair: self.set_out_mute(pr, on))
            if self.dev.key in UFX_INPUT_DEVICES:
                self.add_strip_fx(s)
            s.context_requested.connect(lambda pos, st=s: self.strip_menu(st, pos))
            s.rename_requested.connect(lambda st=s: self.rename_strip(st))
            s.settings_requested.connect(lambda pos, st=s: self.channel_settings(st, pos))
            s.eq_requested.connect(lambda st=s: self.toggle_fx_panel(st, "eq"))
            s.dyn_requested.connect(lambda st=s: self.toggle_fx_panel(st, "dyn"))
            s.set_group(self.st["groups"].get(key))
            strips.append(s)
            self.strips[key] = s
            self.submix.addItem(title, pair)
        self.row_out.set_strips(strips)
        available = set(self.out_pairs(all_pairs=True))
        self.st["strip_submix"] = {k: p for k, p in self.st["strip_submix"].items()
                                   if p in available}
        self.close_stale_fx_panels()
        self.refresh_settings_buttons()
        self.matrix.rebuild()
        sel = self.st["selected"]
        if strips and sel not in [s.pair for s in strips]:
            sel = strips[-1].pair
        self.select_out(sel, by_pair=True)
        cue = self.cue
        self.refresh_cue()
        if self.cue != cue:
            self.push_matrix()
        self.refresh_control_mixer()

    def _build_control_mixer(self):
        def section(row, title):
            scroll = QScrollArea()
            scroll.setFrameShape(QFrame.NoFrame)
            scroll.setWidgetResizable(True)
            scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            scroll.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
            content = QWidget()
            layout = QHBoxLayout(content)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(px(2))
            scroll.setWidget(content)
            row.content_row.addWidget(scroll)
            heading = self._caption(title)
            row.head_row.addWidget(heading, 0, Qt.AlignRight)
            return scroll, layout, heading

        self.control_mixer, self.control_mixer_layout, self.control_heading = section(
            self.row_out, "CONTROL ROOM")
        self.control_playback, self.control_playback_layout, self.control_playback_heading = section(
            self.row_play, "DESKTOP AUDIO")
        self.control_capture, self.control_capture_layout, self.control_capture_heading = section(
            self.row_in, "DESKTOP AUDIO")
        self.control_strips = []
        self.control_playback_strips = []
        self.control_capture_strips = []
        self._control_assignments = None
        self.row_out.fold_changed.connect(self._fold_control_mixer)
        self.row_play.fold_changed.connect(self._fold_control_playback)
        self.row_in.fold_changed.connect(self._fold_control_capture)

    def _fold_control_mixer(self):
        for strip in self.control_strips:
            strip.set_folded(self.row_out.folded)
        self._fit_control_mixer()

    def _fold_control_playback(self):
        for strip in self.control_playback_strips:
            strip.set_folded(self.row_play.folded)
            self._playback_title(strip)
        self._fit_control_mixer()

    def _fold_control_capture(self):
        for strip in self.control_capture_strips:
            strip.set_folded(self.row_in.folded)
            self._capture_title(strip)
        self._fit_control_mixer()

    def _fit_control_mixer(self, window_width=None):
        if window_width is None:
            window_width = self.width()
        available = max(px(64), (window_width - 2 * px(12)) // 2)
        for scroll, strips, row in ((self.control_mixer, self.control_strips, self.row_out),
                                    (self.control_playback, self.control_playback_strips, self.row_play),
                                    (self.control_capture, self.control_capture_strips, self.row_in)):
            wanted = sum(s.width_px + px(2) for s in strips)
            scroll.setFixedWidth(min(wanted, available))
            extra = scroll.horizontalScrollBar().sizeHint().height() if wanted > available else 0
            scroll.setMinimumHeight(px(Strip.FOLDED) + extra if row.folded else 0)
            scroll.setMaximumHeight(px(Strip.FOLDED) + extra if row.folded else QWIDGETSIZE_MAX)

    def refresh_control_mixer(self):
        cr = control_room.control_room(self.st)
        playback = [(sinks.playback_node_name(endpoint, self.dev), endpoint["name"],
                     endpoint["layout"],
                     sinks.endpoint_channels(endpoint))
                    for endpoint in self.st.get("desktop_endpoints", [])
                    if endpoint["enabled"] and endpoint["pairs"]]
        capture_present = set(self.dev.pcm_channels("in", self.mode)) & set(self.channels("in"))
        capture = []
        for endpoint in self.st["desktop_endpoints"]:
            if not endpoint["enabled"]:
                continue
            for port in endpoint.get("inputs", []):
                chans = sinks.channels(port)
                if set(chans) <= capture_present:
                    ch, stereo = port["ch"], port["stereo"]
                    identity = sinks.capture_identity(port)
                    name = f"{endpoint['name']} · {self.label('in', ch, stereo)}"
                    capture.append((identity, ch, stereo, name))
        assignments = (cr["main"], cr["main_b"], tuple(cr["phones"]),
                       tuple(self.out_pairs(all_pairs=True)),
                       tuple(sinks.active_playback_pairs(
                           self.st.get("desktop_endpoints", []))), tuple(playback), tuple(capture))
        if assignments != self._control_assignments:
            self._control_assignments = assignments
            for strip in self.control_capture_strips:
                self.control_capture_layout.removeWidget(strip)
                strip.deleteLater()
            self.control_capture_strips = []
            for identity, ch, stereo, name in capture:
                s = Strip(strip_key("in", ch), name,
                          sinks.channels({"ch": ch, "stereo": stereo}), "in",
                          standard=self.standard_label("in", ch, stereo),
                          name_badge="S" if stereo else "M",
                          color=strip_color(self.st, strip_key("in", ch)),
                          icon=strip_icon(self.st, strip_key("in", ch)), show_pan=False)
                s.name_badge.setAccessibleName("Stereo input" if stereo else "Mono input")
                s.capture_slot = identity
                s.capture_stereo = stereo
                s.mute.hide()
                s.fader.setToolTip("Desktop recording gain (independent of hardware monitoring)")
                s.fader.setAccessibleName(f"{s.name} desktop recording gain")
                s.meter.setToolTip("Hardware input level before recording gain · click to reset peak")
                s.peak.setToolTip("Hardware input peak before recording gain · click to reset")
                s.fader.changed.connect(lambda db, strip=s: self._capture_fader(strip, db))
                s.clicked.connect(lambda: self.row_in.set_folded(False))
                s.destination.clicked.connect(lambda _on=False, strip=s: self.open_capture_sources(strip))
                s.context_requested.connect(
                    lambda pos, strip=s: self.strip_menu(
                        strip, pos, control=strip, capture=True,
                        fader_action=lambda db, target=strip: self._set_capture_fader(target, db)))
                s.destination.show()
                s.set_folded(self.row_in.folded)
                self._capture_title(s)
                self.control_capture_layout.addWidget(s)
                self.control_capture_strips.append(s)
            for strip in self.control_playback_strips:
                self.control_playback_layout.removeWidget(strip)
                strip.deleteLater()
            self.control_playback_strips = []
            for node, name, layout, chans in playback:
                s = Strip(node, name, [chans[0]], "play", show_pan=False)
                s.channels = list(chans)
                s.desktop_node = node
                s.desktop_layout = layout
                s.fader.setToolTip("Desktop device volume, shared with desktop sound settings")
                s.mute.setToolTip("Mute this desktop playback device")
                s.meter.setToolTip("Highest hardware playback level across this device's channels")
                s.peak.setToolTip("Highest hardware playback peak · click to reset")
                s.fader.changed.connect(lambda db, strip=s: self._control_playback_fader(strip, db))
                s.mute.toggled.connect(lambda on, strip=s: self._control_playback_mute(strip, on))
                s.clicked.connect(lambda: self.row_play.set_folded(False))
                s.context_requested.connect(lambda pos, strip=s: self._playback_menu(strip, pos))
                s.set_folded(self.row_play.folded)
                self._playback_title(s)
                self.control_playback_layout.addWidget(s)
                self.control_playback_strips.append(s)
            for strip in self.control_strips:
                self.control_mixer_layout.removeWidget(strip)
                strip.deleteLater()
            self.control_strips = []
            destinations = [("Main Out", cr["main"]), ("Speaker B", cr["main_b"])]
            destinations += [(f"Phones {i + 1}" if len(cr["phones"]) > 1 else "Phones", p)
                             for i, p in enumerate(cr["phones"])]
            for name, pair in destinations:
                if pair == control_room.NO_PAIR:
                    continue
                target = cr["main"] if name == "Speaker B" and control_room.has_speaker_b(
                    self.st) else pair
                phys_key = strip_key("out", pair)
                s = Strip(strip_key("out", target), name, [2 * pair, 2 * pair + 1], "out",
                          color=strip_color(self.st, phys_key), icon=strip_icon(self.st, phys_key),
                          show_pan=False, show_cue=True,
                          show_settings=any(self.dev.channel_has_settings("out", ch)
                                            for ch in (2 * pair, 2 * pair + 1)),
                          show_fx=self.dev.fx is not None)
                s.pair = target
                s.output_pair = pair
                s.setEnabled(pair in assignments[3] and (
                    name != "Speaker B" or control_room.has_speaker_b(self.st)
                    or (cr["main"] == control_room.NO_PAIR and 2 * pair in assignments[4])))
                if name == "Speaker B" and control_room.has_speaker_b(self.st):
                    s.setToolTip("Speaker B uses Main Out's fader and mute when selected")
                s.title.setToolTip(f"{name}: {self.dev.pair_label('out', 2 * pair, self.mode)}")
                s.clicked.connect(lambda p=target: self.select_out(p, by_pair=True, reset_strips=True))
                s.fader.changed.connect(lambda db, strip=s: self._control_fader(strip, db))
                s.mute.toggled.connect(lambda on, strip=s: self._control_mute(strip, on))
                s.cue.toggled.connect(lambda on, p=pair: self.set_cue(p, on))
                if self.dev.key in UFX_INPUT_DEVICES:
                    self.add_strip_fx(s)
                s.destination.clicked.connect(
                    lambda _=False, p=target: self.select_out(p, by_pair=True, reset_strips=True))
                s.destination.show()
                s.context_requested.connect(lambda pos, strip=s: self._control_menu(strip, pos))
                s.settings_requested.connect(
                    lambda pos, strip=s: self._control_settings(strip, pos))
                s.eq_requested.connect(lambda strip=s: self._control_fx(strip, "eq"))
                s.dyn_requested.connect(lambda strip=s: self._control_fx(strip, "dyn"))
                s.set_folded(self.row_out.folded)
                self.control_mixer_layout.addWidget(s)
                self.control_strips.append(s)
            self.refresh_settings_buttons()
            self.show_limited()
            self._fit_control_mixer()
            self.desktop_volume.watch(s.desktop_node for s in self.control_playback_strips)
        assigned = {cr["main"], cr["main_b"], *cr["phones"]}
        visibility_changed = False
        for s in self.row_out.strips:
            visible = s.pair not in assigned
            if s.isHidden() == visible:
                s.setVisible(visible)
                visibility_changed = True
        if visibility_changed:
            self.row_out.scroll.widget().layout().activate()
            self.row_out._fit()
        shown = CONTROL_ROOM_VIEW not in self.st["hidden"]
        self.control_heading.setVisible(shown and bool(self.control_strips))
        self.control_mixer.setVisible(shown and bool(self.control_strips))
        self.control_playback_heading.setVisible(bool(self.control_playback_strips))
        self.control_playback.setVisible(bool(self.control_playback_strips))
        self.control_capture_heading.setVisible(bool(self.control_capture_strips))
        self.control_capture.setVisible(bool(self.control_capture_strips))
        for s in self.control_capture_strips:
            db = self.st["desktop_capture_levels"].get(str(s.capture_slot), 0.0)
            s.set_fader(NEG_INF if db is None else db)
            name = self.standard_label("in", s.channels[0], s.capture_stereo)
            s.set_destination(name, True)
            s.destination.setToolTip(f"Hardware input: {name} · choose source")
            s.destination.setAccessibleName(f"{s.name} hardware input: {name}")
        for s in self.control_strips:
            name = self.label("out", 2 * s.output_pair, True)
            s.set_destination(name, True)
            s.destination.setToolTip(f"Output: {name} · click to edit its submix")
            s.set_selected(s.pair == self.st["selected"])
            s.set_fader(get_strip_db(self.st, s.key))
            s.set_group(self.st["groups"].get(s.key))
            s.mute.blockSignals(True)
            s.mute.setChecked(self.st["out"][s.pair]["mute"])
            s.mute.blockSignals(False)
            s.cue.blockSignals(True)
            s.cue.setChecked(s.output_pair == self.cue)
            s.cue.setEnabled(cr["main"] != control_room.NO_PAIR and
                             s.output_pair != cr["main"])
            s.cue.blockSignals(False)
            s.show_flags()
        self._refresh_desktop_volumes()

    def _control_playback_fader(self, strip, db):
        self.desktop_volume.set_volume(strip.desktop_node, db)

    @staticmethod
    def _playback_title(strip):
        strip.title.setToolTip(f"{strip.name} ({strip.desktop_layout})\nDesktop playback volume"
                               + (" · click to unfold" if strip.folded else ""))
        strip.fader.setAccessibleName(f"{strip.name} desktop playback volume")

    def _refresh_desktop_volumes(self):
        for strip in self.control_playback_strips:
            value = self.desktop_volume.values.get(strip.desktop_node)
            strip.setEnabled(value is not None)
            strip.setToolTip("" if value is not None else "Desktop playback device unavailable")
            if value is not None and not self.desktop_volume.busy(strip.desktop_node):
                db, muted = value
                strip.set_fader(db)
                strip.mute.blockSignals(True)
                strip.mute.setChecked(muted)
                strip.mute.blockSignals(False)
                strip.show_flags()

    def _playback_menu(self, strip, pos):
        menu = QMenu(self)
        menu.addAction("Fader to 0 dB", lambda: strip.fader.move_to(0.0))
        menu.addAction("Fader to -∞", lambda: strip.fader.move_to(NEG_INF))
        menu.exec(pos)
        menu.deleteLater()

    @staticmethod
    def _capture_title(strip):
        kind = "stereo" if strip.capture_stereo else "mono"
        strip.title.setToolTip(f"{strip.name} ({kind})\nDesktop recording gain"
                               + (" · click to unfold" if strip.folded else ""))
        strip.fader.setAccessibleName(f"{strip.name} desktop recording gain")

    def _capture_fader(self, strip, db):
        value = None if db == NEG_INF else round(db, 2)
        self.st["desktop_capture_levels"][str(strip.capture_slot)] = value
        self.engine.write_capture_gain(strip.capture_slot, db2lin(value))
        self.schedule_save()

    def _set_capture_fader(self, strip, db):
        strip.set_fader(db)
        self._capture_fader(strip, db)

    def sync_capture_gains(self):
        for port in sinks.active_capture_ports(self.st["desktop_endpoints"]):
            slot = sinks.capture_identity(port)
            db = self.st["desktop_capture_levels"].get(str(slot), 0.0)
            self.engine.write_capture_gain(slot, db2lin(db))

    def open_capture_sources(self, strip):
        popup = QFrame(self, Qt.Popup)
        popup.setObjectName("destinations")
        popup.setAttribute(Qt.WA_DeleteOnClose)
        layout = QVBoxLayout(popup)
        layout.addWidget(QLabel("Hardware input source"))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setMaximumHeight(px(350))
        content = QWidget()
        rows = QVBoxLayout(content)
        present = set(self.dev.pcm_channels("in", self.mode)) & set(self.channels("in"))
        choices = sinks.capture_choices(self.dev)[int(strip.capture_stereo)]
        for ch, stereo in choices:
            if not set(sinks.channels({"ch": ch, "stereo": stereo})) <= present:
                continue
            select = QPushButton(self.label("in", ch, stereo))
            select.setCheckable(True)
            select.setChecked(ch == strip.channels[0])
            select.clicked.connect(lambda _on=False, slot=strip.capture_slot, source=ch: (
                popup.close(), self.select_capture_source(slot, source)))
            rows.addWidget(select)
        rows.addStretch()
        scroll.setWidget(content)
        layout.addWidget(scroll)
        clamp_popup(popup, strip.destination.mapToGlobal(strip.destination.rect().bottomLeft()))
        popup.show()

    def select_capture_source(self, slot, ch):
        for endpoint in self.st["desktop_endpoints"]:
            for port in endpoint.get("inputs", []):
                if sinks.capture_identity(port) != slot:
                    continue
                choices = sinks.capture_choices(self.dev)[int(port["stereo"])]
                present = set(self.dev.pcm_channels("in", self.mode)) & set(self.channels("in"))
                if ((ch, port["stereo"]) not in choices or
                        not set(sinks.channels({"ch": ch, "stereo": port["stereo"]})) <= present):
                    raise ValueError(f"Hardware input {ch} is unavailable")
                if port["ch"] == ch:
                    return
                port["id"] = slot
                port["ch"] = ch
                self.st["desktop_endpoints"] = sinks.checked_endpoints(
                    self.st["desktop_endpoints"], self.dev)
                self.desktop_audio_changed()
                return
        raise ValueError(f"Desktop Audio input {slot} is not selected")

    def _control_playback_mute(self, strip, on):
        self.desktop_volume.set_mute(strip.desktop_node, on)

    def _control_output(self, strip):
        output = self.strips.get(strip_key("out", strip.output_pair))
        if output is None:
            self.notify("Show this output in Display to access its channel settings")
        return output

    def _control_menu(self, strip, pos):
        output = self._control_output(strip)
        if output is not None:
            self.strip_menu(output, pos, control=strip)

    def _control_settings(self, strip, pos):
        output = self._control_output(strip)
        if output is not None:
            self.channel_settings(output, pos)

    def _control_fx(self, strip, which):
        output = self._control_output(strip)
        if output is not None:
            self.toggle_fx_panel(output, which, anchor=strip)

    def _control_fader(self, strip, db):
        self.on_fader(strip, db)
        if strip.key in self.strips:
            self.strips[strip.key].set_fader(get_strip_db(self.st, strip.key))

    def _control_mute(self, strip, on):
        self.set_out_mute(strip.pair, on)
        if strip.key in self.strips:
            original = self.strips[strip.key]
            original.mute.blockSignals(True)
            original.mute.setChecked(on)
            original.mute.blockSignals(False)
            original.show_flags()

    def refresh_sends(self, kind):
        """Show the sends into the selected output pair on the source faders."""
        row = self.row_in if kind == "in" else self.row_play
        for s in row.strips:
            p = strip_submix(self.st, s.key)
            gdb, pan = self.st["sends"][kind][s.channels[0]][p]
            s.set_fader(NEG_INF if gdb is None else gdb)
            s.pan.set_value(pan)
            if self.dev.key in UFX_INPUT_DEVICES:
                self.refresh_destination(s)
        self.show_limited()
        self.refresh_groups()

    def route_active(self, strip, pair):
        p = submix_of(self.st, pair)
        return any(self.st["sends"][strip.kind][c][p][0] is not None for c in strip.channels)

    def refresh_destination(self, strip):
        pair = self.st["strip_submix"].get(strip.key, self.st["selected"])
        strip.set_destination(self.label("out", pair * 2, True), self.route_active(strip, pair))

    def remember_send_levels(self):
        if self.dev.key not in UFX_INPUT_DEVICES:
            return
        levels = self.st["send_levels"]
        for kind in ("in", "play"):
            for c, sends in enumerate(self.st["sends"][kind]):
                active = [(str(p), db) for p, (db, _pan) in enumerate(sends)
                          if db is not None]
                if active:
                    levels.setdefault(strip_key(kind, c), {}).update(active)

    def open_destinations(self, strip):
        popup = QFrame(self, Qt.Popup)
        popup.setObjectName("destinations")
        popup.setAttribute(Qt.WA_DeleteOnClose)
        layout = QVBoxLayout(popup)
        layout.addWidget(QLabel("Output destinations"))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setMaximumHeight(px(350))
        content = QWidget()
        rows = QVBoxLayout(content)
        checks = []

        def set_checked_route(pair, on):
            self.set_route(strip, pair, on)
            for other, check in checks:
                check.blockSignals(True)
                check.setChecked(self.route_active(strip, other))
                check.blockSignals(False)

        for pair in self.out_pairs(all_pairs=True):
            name = self.label("out", pair * 2, True)
            row = QHBoxLayout()
            check = QCheckBox()
            check.setAccessibleName(f"Route {strip.name} to {name}")
            check.setChecked(self.route_active(strip, pair))
            check.toggled.connect(lambda on, pr=pair: set_checked_route(pr, on))
            checks.append((pair, check))
            select = QPushButton(name)
            select.setCheckable(True)
            select.setChecked(pair == self.st["strip_submix"].get(
                strip.key, self.st["selected"]))
            select.setToolTip("Edit this output's send on this strip")
            select.clicked.connect(lambda _on=False, st=strip, pr=pair: (
                self.select_strip_output(st, pr), popup.close()))
            row.addWidget(check)
            row.addWidget(select, 1)
            rows.addLayout(row)
        rows.addStretch()
        scroll.setWidget(content)
        layout.addWidget(scroll)
        clamp_popup(popup, strip.destination.mapToGlobal(strip.destination.rect().bottomLeft()))
        popup.show()

    def select_strip_output(self, strip, pair):
        self.st["strip_submix"][strip.key] = pair
        self.refresh_sends(strip.kind)
        self.schedule_save()

    def set_route(self, strip, pair, on):
        self.remember_send_levels()
        p = submix_of(self.st, pair)
        for c in strip.channels:
            remembered = self.st["send_levels"].get(strip_key(strip.kind, c), {})
            self.st["sends"][strip.kind][c][p][0] = (
                remembered.get(str(p), -60.0) if on else None)
        self.refresh_sends(strip.kind)
        self.push_matrix()

    # ------------------------------------------------------------------ model updates
    def select_out(self, idx, by_pair=False, reset_strips=False):
        pair = idx if by_pair else self.submix.itemData(idx)
        if reset_strips:
            self.st["strip_submix"].clear()
        self.st["selected"] = pair
        for s in self.row_out.strips:
            s.set_selected(s.pair == pair)
        for s in self.control_strips:
            s.set_selected(s.pair == pair)
        i = self.submix.findData(pair)
        if i >= 0:
            self.submix.setCurrentIndex(i)
            hint = f"<b style='color:{ACCENT.name()}'>{self.submix.itemText(i)}</b>"
            src = self.st["mirror"].get(strip_key("out", pair))
            if src is not None:
                hint += f" (mirrors {self.label('out', 2 * src, True)})"
            hint = (f"Trim: faders move every submix · global&nbsp; {hint}" if self.st["trim"]
                    else f"global submix&nbsp; {hint}" if self.dev.key in UFX_INPUT_DEVICES
                    else f"faders send to&nbsp; {hint}")
            self.row_in.set_subtitle(hint)
            self.row_play.set_subtitle(hint)
        self.refresh_sends("in")
        self.refresh_sends("play")
        if hasattr(self.remote, "mark_dirty"):
            self.remote.mark_dirty()
        if any_solo(self.st):
            self.push_matrix()   # solo follows the current submix
        else:
            self.matrix.update()
            self.schedule_save()

    def on_fader(self, strip, db):
        """A fader moved: update the model, then let its fader group follow (Shift = solo move)."""
        self.remember_send_levels()
        old = get_strip_db(self.st, strip.key)
        set_strip_db(self.st, strip.key, db)
        moved = {strip.key: old}
        if strip.group and not (QApplication.keyboardModifiers() & Qt.ShiftModifier):
            before = {k: get_strip_db(self.st, k) for k in group_members(self.st, strip.key)}
            for key, val in group_follow(self.st, strip.key, old, db).items():
                moved[key] = before[key]
                if key in self.strips:
                    self.strips[key].set_fader(val)
        # Trim Gains: the other submixes follow (trim_sends), but not while a send is being
        # switched on from -∞ here, which would lift them all to +6 dB
        if self.st["trim"] and not strip.fader.dragged_from_off():
            for key, was in moved.items():
                now = get_strip_db(self.st, key)
                shown = trim_sends(self.st, key, was, now)
                if shown != now and key in self.strips:
                    self.strips[key].set_fader(shown)
        self.push_matrix()

    def set_send_at(self, kind, chans, pair, db):
        """Used by the matrix view: set the send level of chans into a given output pair."""
        self.remember_send_levels()
        p = submix_of(self.st, pair)        # a mirrored pair's cells are its source's
        for c in chans:
            self.st["sends"][kind][c][p][0] = None if db is None else round(db, 2)
        self.refresh_sends(kind)
        self.push_matrix()

    def set_pan(self, kind, chans, pan):
        p = strip_submix(self.st, strip_key(kind, chans[0]))
        for c in chans:
            self.st["sends"][kind][c][p][1] = round(pan, 3)
        self.push_matrix()

    def set_mute(self, kind, chans, on):
        for c in chans:
            self.st["mute"][kind][c] = on
        self.push_matrix()

    def set_solo(self, kind, chans, on):
        for c in chans:
            self.st["solo"][kind][c] = on
        self.push_matrix()

    def set_out_mute(self, pair, on):
        self.st["out"][pair]["mute"] = on
        self.push_matrix()

    def toggle_stereo(self, kind, c, on):
        set_stereo(self.st, kind, c, on)
        QTimer.singleShot(0, lambda: self.rebuild_sources(kind))
        self.push_matrix()

    # ------------------------------------------------------------------ device settings
    def channel_settings(self, strip, pos):
        """TotalMix's channel settings for a strip (Fireface 802, UCX II, 800, 400)."""
        input_popup = strip.kind in ("in", "play") and self.dev.key in UFX_INPUT_DEVICES
        pair = strip.channels[0] // 2 * 2
        present = set(self.channels(strip.kind)) if input_popup else set()
        available = input_popup and {pair, pair + 1} <= present and self.shown(strip.kind, pair)
        popup = ChannelSettings(self.dev, self.st["hw"], strip.kind, strip.channels,
                                strip.name, self, input_mix=self.st if input_popup else None,
                                stereo_available=available, mix=self.st)
        popup.setAttribute(Qt.WA_DeleteOnClose)
        if self.dev.family == "former":   # these are all part of the configuration
            popup.changed.connect(lambda: self.st["hw"].update(edited=True))
        popup.changed.connect(self.push_matrix)
        popup.changed.connect(self.refresh_settings_buttons)
        popup.room_eq_requested.connect(lambda: self.open_fx_panel(strip, "room"))
        if input_popup:
            def change_stereo(on):
                popup.close()
                self.toggle_stereo(strip.kind, pair, on)
            popup.stereo_requested.connect(change_stereo)
        clamp_popup(popup, pos)
        popup.show()

    def refresh_settings_buttons(self):
        f = self.st["hw"].get("fx") if self.dev.fx is not None else None
        for s in [*self.strips.values(), *self.control_strips]:
            own = fx.effect_channels(s.kind, s.channels)
            if s.kind == "play":
                s.set_settings_active(bool(f) and any(f["send"]["play"][c] is not None
                                                      for c in own))
                continue
            on = any(self.dev.channel_settings_active(self.st, s.kind, c) for c in s.channels)
            if f:
                values = f["ret"] if s.kind == "out" else f["send"]["in"]
                on = on or any(values[c] is not None for c in own) or (
                    s.kind == "out" and any(fx.room_active(f, c) for c in s.channels))
                key = strip_key("out", s.output_pair) if hasattr(s, "output_pair") else s.key
                s.set_fx_active(any(fx.eq_active(f, s.kind, c) for c in own),
                                any(fx.dyn_active(f, s.kind, c) for c in own),
                                [which for which in ("eq", "dyn")
                                 if (which, key) in self.fx_panels])
            s.set_settings_active(on)

    # ------------------------------------------------------------------ TotalMix FX effects
    def strip_fx_values(self, strip):
        if self.dev.fx:
            data = self.st["hw"]["fx"]
            values = data["ret"] if strip.kind == "out" else data["send"][strip.kind]
            return values, fx.effect_channels(strip.kind, strip.channels)
        if strip.kind == "play":
            return None, []
        key = "output_fx_return" if strip.kind == "out" else "input_fx_send"
        return self.st["hw"][key], strip.channels

    @staticmethod
    def _fx_last_key(strip):
        return strip_key("out", strip.output_pair) if hasattr(strip, "output_pair") else strip.key

    def add_strip_fx(self, strip):
        strip.add_fx_level()
        values, _ = self.strip_fx_values(strip)
        if values is None:
            strip.fx_enable.setEnabled(False)
            strip.fx_fader.setEnabled(False)
            strip.fx_enable.setToolTip("Playback FX send is not supported on this model yet")
            return
        strip.fx_enable.toggled.connect(
            lambda on, s=strip: self.set_strip_fx(
                s, self.st["fx_last"].get(self._fx_last_key(s), -60.0) if on else None))
        strip.fx_fader.changed.connect(lambda db, s=strip: self.set_strip_fx(s, db))
        strip.fx_fader.released.connect(lambda s=strip: self.refresh_strip_fx(s))
        self.refresh_strip_fx(strip)

    def refresh_strip_fx(self, strip):
        if strip.fx_level_box is None:
            return
        values, channels = self.strip_fx_values(strip)
        if values is None:
            return
        level = values[channels[0]]
        on = level is not None and level > fx.FX_MIN_DB
        if on:
            self.st["fx_last"][self._fx_last_key(strip)] = level
        strip.fx_enable.blockSignals(True)
        strip.fx_enable.setChecked(on)
        strip.fx_enable.blockSignals(False)
        if not strip.fx_fader.is_dragging():
            strip.fx_fader.setEnabled(on)
            strip.fx_fader.set_db(level if on else NEG_INF)
        unknown = self.dev.fx is None and level is None
        strip.fx_enable.setText("FX?" if unknown else "FX")
        strip.fx_enable.setToolTip("Hardware FX level unknown until set" if unknown else
                                   "Enable FX send" if strip.kind != "out" else "Enable FX return")
        label = "FX return" if strip.kind == "out" else "FX send"
        value = "unknown" if unknown else f"{level:+.1f} dB" if on else "off"
        strip.fx_fader.setToolTip(f"{label}: {value} · drag, scroll or use arrow keys")
        strip.fx_fader.setAccessibleName(f"{strip.name} {label}: {value}")

    def set_strip_fx(self, strip, db):
        values, channels = self.strip_fx_values(strip)
        if values is None:
            return
        level = None if db is None or db <= fx.FX_MIN_DB else round(min(0.0, db), 1)
        if level is not None:
            self.st["fx_last"][self._fx_last_key(strip)] = level
        for c in channels:
            values[c] = (fx.FX_MIN_DB if level is None and self.dev.fx is None else level)
        self.push_matrix()
        self.refresh_settings_buttons()

    def open_fx_panel(self, strip, which, anchor=None):
        """Open one floating effects window per strip and kind."""
        key = (which, strip.key)
        panel = self.fx_panels.get(key)
        if panel is None:
            f, model = self.st["hw"]["fx"], self.dev.fx
            if which == "room":
                panel = RoomEqPanel(strip.name, f, model, strip.channels, self,
                                    rate_fn=lambda: self.rate)
                menu = QMenu(panel)
                menu.aboutToShow.connect(lambda k=key, m=menu: self.fill_room_eq_presets(k, m))
                panel.presets_btn.setMenu(menu)
            else:
                if which == "eq":
                    panel = EqPanel(strip.name, f, model, strip.kind, strip.channels, self,
                                    rate_fn=lambda: self.rate)
                else:
                    panel = DynamicsPanel(strip.name, f, model, strip.kind, strip.channels, self)
                menu = QMenu(panel)
                menu.aboutToShow.connect(lambda k=key, m=menu: self.fill_channel_fx_presets(k, m))
                panel.presets_btn.setMenu(menu)
            anchor = anchor or strip
            screen = anchor.screen().availableGeometry()
            if which != "room":
                panel.show()
                # the Dynamics curve's width follows the panel's height, so the content's
                # size settles over a few passes
                for _ in range(4):
                    hint = panel.content.sizeHint().expandedTo(panel.content.minimumSizeHint())
                    chrome = panel.size() - panel.scroll.viewport().size()
                    size = QSize(min(screen.width(), hint.width() + chrome.width() + px(8)),
                                 min(screen.height(), hint.height() + chrome.height() + px(8)))
                    if size == panel.size():
                        break
                    panel.resize(size)
            else:
                panel.adjustSize()
            pos = anchor.mapToGlobal(anchor.rect().topRight())
            x = min(pos.x() + px(4), screen.right() - panel.width())
            y = min(max(screen.top(), pos.y()), screen.bottom() - panel.height())
            panel.move(max(screen.left(), x), y)
            self.add_fx_panel(key, panel)
        panel.show()
        panel.raise_()
        panel.activateWindow()
        panel.setFocus()                    # Esc and Ctrl+W close it

    def toggle_fx_panel(self, strip, which, anchor=None):
        """The strip's EQ and D buttons open the panel and close it again."""
        panel = self.fx_panels.get((which, strip.key))
        if panel is None:
            self.open_fx_panel(strip, which, anchor=anchor)
        else:
            panel.close()

    def add_fx_panel(self, key, panel):
        panel.setAttribute(Qt.WA_DeleteOnClose)
        panel.changed.connect(self.fx_changed)
        panel.closed.connect(lambda: self.fx_panel_closed(key, panel))
        self.fx_panels[key] = panel
        self.refresh_settings_buttons()

    def fx_panel_closed(self, key, panel):
        if self.fx_panels.get(key) is panel:
            del self.fx_panels[key]
        which, strip, focus = key[0], self.strips.get(key[1]), QApplication.focusWidget()
        if which == "unit":
            if self.dev.key in UFX_INPUT_DEVICES:
                self.fx_btn.blockSignals(True)
                self.fx_btn.setChecked(all(("unit", unit) in self.fx_panels
                                           for unit in ("reverb", "echo")))
                self.fx_btn.blockSignals(False)
            else:
                self.fx_btn.setChecked(False)
        elif which in ("eq", "dyn") and strip is not None and ((focus is not None and
                                     (focus is panel or panel.isAncestorOf(focus))) or
                                    panel.isActiveWindow()):
            if panel.isWindow():
                self.activateWindow()
            if strip.kind == "out":
                strip = next((s for s in self.control_strips
                              if s.output_pair == strip.pair and s.isVisible()), strip)
            (strip.eq_btn if which == "eq" else strip.dyn_btn).setFocus()   # back where it began
        self.refresh_settings_buttons()

    def close_fx_panel(self):
        """Esc and Ctrl+W with the keyboard outside a panel: close the one opened last."""
        shown = [p for p in self.fx_panels.values() if p.isVisible()]
        if shown:
            shown[-1].close()

    def close_stale_fx_panels(self):
        """Close panels for removed or changed strips and update window titles after renames."""
        titles = {"eq": "EQ", "dyn": "Dynamics", "room": "Room EQ"}
        for (which, key), panel in list(self.fx_panels.items()):
            if which == "unit":
                continue
            strip = self.strips.get(key)
            if strip is None or strip.channels != panel.channels:
                panel.close()
            else:
                panel.setWindowTitle(f"{strip.name} - {titles.get(which, which)}")

    def show_fx_unit(self, on):
        """Reverb and Echo, at the end of the outputs row (the FX button)."""
        if self.dev.key in UFX_INPUT_DEVICES:
            self.show_ufx_units(on)
            return
        panel = self.fx_panels.get(("unit", ""))
        if panel is not None and self.tabs.currentIndex() == 1:
            self.tabs.setCurrentIndex(0)    # it is open behind the Matrix: show it
            self.fx_btn.setChecked(True)
            self.row_out.reveal(panel)
        elif not on:
            if panel is not None:
                panel.close()
        elif panel is None:
            self.tabs.setCurrentIndex(0)
            self.row_out.set_folded(False)
            units = self.st["hw"]["fx"] if self.dev.fx else self.st["hw"]["fx_unit"]
            model = self.dev.fx or fx.MODELS["ucx2"]
            panel = FxUnitPanel(units, model)
            self.row_out.dock(panel)
            self.add_fx_panel(("unit", ""), panel)
            panel.setFocus()

    def show_ufx_units(self, on):
        if not on:
            for unit in ("reverb", "echo"):
                panel = self.fx_panels.get(("unit", unit))
                if panel:
                    panel.close()
            return
        self.tabs.setCurrentIndex(0)
        units = self.st["hw"]["fx"] if self.dev.fx else self.st["hw"]["fx_unit"]
        model = self.dev.fx or fx.MODELS["ucx2"]
        for unit, row in (("reverb", self.row_in), ("echo", self.row_play)):
            panel = self.fx_panels.get(("unit", unit))
            if panel is None:
                panel = FxUnitPanel(units, model, self, unit=unit)
                if self.dev.fx is None:
                    panel.unit_changed.connect(
                        lambda changed: units["controlled"].__setitem__(changed, True))
                panel.adjustSize()
                pos = row.mapToGlobal(row.rect().topRight())
                screen = row.screen().availableGeometry()
                x = max(screen.left(), min(pos.x() - panel.width(), screen.right() - panel.width()))
                y = max(screen.top(), min(pos.y(), screen.bottom() - panel.height()))
                other = self.fx_panels.get(("unit", "reverb" if unit == "echo" else "echo"))
                if other and QRect(x, y, panel.width(), panel.height()).intersects(
                        other.frameGeometry()):
                    frame = other.frameGeometry()
                    for candidate in (frame.left() - panel.width() - px(8), frame.right() + px(8)):
                        if screen.left() <= candidate and candidate + panel.width() <= screen.right():
                            x = candidate
                            break
                    else:
                        for candidate in (frame.bottom() + px(8), frame.top() - panel.height() - px(8)):
                            if screen.top() <= candidate and candidate + panel.height() <= screen.bottom():
                                y = candidate
                                break
                panel.move(x, y)
                self.add_fx_panel(("unit", unit), panel)
            panel.show()
            panel.raise_()

    def fx_changed(self):
        self.push_matrix()
        self.refresh_settings_buttons()

    def set_global_fx_on(self, unit, on):
        units = self.st["hw"]["fx"] if self.dev.fx else self.st["hw"]["fx_unit"]
        units[unit]["on"] = on
        if "controlled" in units:
            units["controlled"][unit] = True
        panel = self.fx_panels.get(("unit", unit)) or self.fx_panels.get(("unit", ""))
        if panel:
            panel.refresh_on()
        self.fx_changed()

    def refresh_global_fx_buttons(self):
        units = self.st["hw"]["fx"] if self.dev.fx else self.st["hw"]["fx_unit"]
        for unit, name, button in (("reverb", "Reverb", self.settings.reverb_toggle),
                                   ("echo", "Delay", self.settings.delay_toggle)):
            known = "controlled" not in units or units["controlled"][unit]
            button.blockSignals(True)
            button.setChecked(known and units[unit]["on"])
            button.blockSignals(False)
            button.setText(name if known else f"{name} ?")
            button.setToolTip(f"{name}: {'on' if units[unit]['on'] else 'off'}" if known else
                              f"{name}: hardware state unknown until set")

    def refresh_global_mute_solo(self):
        muted = (any(any(values) for values in self.st["mute"].values())
                 or any(out["mute"] for out in self.st["out"])
                 or any(group["on"] for group in self.st["mute_groups"]))
        for button, active, saved in ((self.settings.mutes_toggle, muted, self._global_mutes),
                                      (self.settings.solos_toggle, any_solo(self.st),
                                       self._global_solos)):
            button.setChecked(active)
            button.setEnabled(active or saved is not None)

    def toggle_global_mutes(self, on):
        if not on:
            self._global_mutes = {
                "sources": {kind: values[:] for kind, values in self.st["mute"].items()},
                "outputs": [out["mute"] for out in self.st["out"]],
                "groups": [group["on"] for group in self.st["mute_groups"]],
                "unlinked": {key: own["mute"][:] for key, own in self.st["unlinked"].items()},
            }
            for kind in ("in", "play"):
                self.st["mute"][kind][:] = [False] * len(self.st["mute"][kind])
            for out in self.st["out"]:
                out["mute"] = False
            for own in self.st["unlinked"].values():
                own["mute"] = [False, False]
            for group in self.st["mute_groups"]:
                group["on"] = False
        elif self._global_mutes is not None:
            saved = self._global_mutes
            for kind, values in saved["sources"].items():
                for c, muted in enumerate(values):
                    if muted:
                        self.st["mute"][kind][c] = True
                        if self.st["stereo"][kind][c // 2]:
                            self.st["mute"][kind][c ^ 1] = True
            for out, muted in zip(self.st["out"], saved["outputs"]):
                out["mute"] |= muted
            for group, muted in zip(self.st["mute_groups"], saved["groups"]):
                group["on"] |= muted
            for key, values in saved["unlinked"].items():
                if key in self.st["unlinked"]:
                    own = self.st["unlinked"][key]["mute"]
                    own[:] = [current or previous for current, previous in zip(own, values)]
            self._global_mutes = None
        self.sync_strips()
        self.push_matrix()

    def toggle_global_solos(self, on):
        if not on:
            self._global_solos = {kind: values[:] for kind, values in self.st["solo"].items()}
            for kind in ("in", "play"):
                self.st["solo"][kind][:] = [False] * len(self.st["solo"][kind])
        elif self._global_solos is not None:
            for kind, values in self._global_solos.items():
                for c, soloed in enumerate(values):
                    if soloed:
                        self.st["solo"][kind][c] = True
                        if self.st["stereo"][kind][c // 2]:
                            self.st["solo"][kind][c ^ 1] = True
                self.solo_as_shown(kind)
            self._global_solos = None
        self.sync_strips()
        self.push_matrix()

    def channel_fx_banks(self):
        try:
            return load_channel_fx_presets(channel_fx_presets_file())
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "Channel effects presets",
                                f"Could not load presets:\n{reason(e)}")
            return None

    def fill_channel_fx_presets(self, key, menu):
        for old in menu.findChildren(QMenu):
            old.deleteLater()
        menu.clear()
        banks = self.channel_fx_banks()
        if banks is None:
            menu.addAction("Unable to load presets").setEnabled(False)
            return
        menu.addAction("Store current…", lambda: self.store_channel_fx_preset(key))
        bank = banks[key[0]]
        if not bank:
            menu.addAction("No saved presets").setEnabled(False)
            return
        menu.addSeparator()
        for name in sorted(bank, key=str.casefold):
            entry = menu.addMenu(name)
            entry.addAction("Recall", lambda _=False, n=name: self.recall_channel_fx_preset(key, n))
            entry.addAction("Delete…", lambda _=False, n=name: self.delete_channel_fx_preset(key, n))

    def _room_eq_presets_file(self):
        return config.CONFIG_DIR / "room-eq-presets.json"

    def _load_room_eq_presets(self):
        path = self._room_eq_presets_file()
        try:
            data = json.loads(path.read_text())
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "Room EQ presets",
                                f"Could not load presets:\n{reason(e)}")
            return None
        return data if isinstance(data, dict) else {}

    def fill_room_eq_presets(self, key, menu):
        for old in menu.findChildren(QMenu):
            old.deleteLater()
        menu.clear()
        bank = self._load_room_eq_presets()
        if bank is None:
            menu.addAction("Unable to load presets").setEnabled(False)
            return
        menu.addAction("Store current…", lambda: self.store_room_eq_preset(key))
        if not bank:
            menu.addAction("No saved presets").setEnabled(False)
            return
        menu.addSeparator()
        for name in sorted(bank, key=str.casefold):
            entry = menu.addMenu(name)
            entry.addAction("Recall", lambda _=False, n=name: self.recall_room_eq_preset(key, n))
            entry.addAction("Delete…", lambda _=False, n=name: self.delete_room_eq_preset(key, n))

    def store_room_eq_preset(self, key):
        panel = self.fx_panels.get(key)
        if panel is None:
            return
        name, ok = QInputDialog.getText(self, "Store Room EQ preset", "Preset name:")
        if not ok or not name.strip():
            return
        name = name.strip()
        bank = self._load_room_eq_presets()
        if bank is None:
            return
        if name in bank and not ask(self, "Replace preset", f"Replace “{name}”?", "Replace"):
            return
        bank[name] = copy.deepcopy(panel.room)
        try:
            config.atomic_write(self._room_eq_presets_file(), json.dumps(bank, indent=1))
        except OSError as e:
            QMessageBox.warning(self, "Store Room EQ preset",
                                f"Could not save preset:\n{reason(e)}")
            return
        self.notify(f"Stored Room EQ preset “{name}”")

    def recall_room_eq_preset(self, key, name):
        panel = self.fx_panels.get(key)
        if panel is None:
            return
        bank = self._load_room_eq_presets()
        if bank is None or not isinstance(bank.get(name), dict):
            QMessageBox.warning(self, "Recall Room EQ preset",
                                f"Preset “{name}” no longer exists.")
            return
        base = fx.default_room(self.dev.fx)
        preset = bank[name]
        for c in panel.target_channels:
            rm = self.st["hw"]["fx"]["room"][c]
            for k, default in base.items():
                val = preset.get(k, default)
                if isinstance(default, bool):
                    rm[k] = bool(val)
                elif isinstance(default, int):
                    rm[k] = int(round(val)) if isinstance(val, (int, float)) else default
                else:
                    rm[k] = float(val) if isinstance(val, (int, float)) else default
        panel.refresh()
        self.fx_changed()
        self.notify(f"Recalled Room EQ preset “{name}”")

    def delete_room_eq_preset(self, key, name):
        if not ask(self, "Delete Room EQ preset", f"Delete “{name}”?", "Delete"):
            return
        bank = self._load_room_eq_presets()
        if bank is None or name not in bank:
            return
        del bank[name]
        try:
            config.atomic_write(self._room_eq_presets_file(), json.dumps(bank, indent=1))
        except OSError as e:
            QMessageBox.warning(self, "Delete Room EQ preset",
                                f"Could not save presets:\n{reason(e)}")
            return
        self.notify(f"Deleted “{name}”")

    def store_channel_fx_preset(self, key):
        name, ok = QInputDialog.getText(self, "Store channel effects preset", "Preset name:")
        if not ok or not name.strip():
            return
        name = name.strip()
        banks = self.channel_fx_banks()
        if banks is None:
            return
        bank = banks[key[0]]
        if name in bank and not ask(self, "Replace preset", f"Replace “{name}”?", "Replace"):
            return
        strip = self.strips[key[1]]
        channel = self.st["hw"]["fx"][strip.kind][strip.channels[0]]
        bank[name] = {"model": self.dev.fx.key, "data": fx.copy_channel_preset(channel, key[0])}
        try:
            save_channel_fx_presets(channel_fx_presets_file(), banks)
        except OSError as e:
            QMessageBox.warning(self, "Store channel effects preset",
                                f"Could not save preset:\n{reason(e)}")
            return
        self.notify(f"Stored “{name}”")

    def recall_channel_fx_preset(self, key, name):
        banks = self.channel_fx_banks()
        if banks is None:
            return
        preset = banks[key[0]].get(name)
        if preset is None:
            QMessageBox.warning(self, "Recall channel effects preset",
                                f"Preset “{name}” no longer exists.")
            return
        data, changes = fx.prepare_channel_preset(
            key[0], preset["data"], fx.MODELS[preset["model"]], self.dev.fx)
        if changes and not ask(self, "Adapt channel effects preset",
                               "This device cannot reproduce some settings:\n\n" +
                               "\n".join(changes) + "\n\nApply the adjusted preset?", "Apply"):
            return
        strip = self.strips[key[1]]
        fx.paste_channel(self.st["hw"]["fx"], strip.kind,
                         fx.effect_channels(strip.kind, strip.channels), data, self.dev.fx)
        panel = self.fx_panels.get(key)
        if panel:
            panel.refresh()
        self.fx_changed()
        self.notify(f"Recalled “{name}” for {strip.name}")

    def delete_channel_fx_preset(self, key, name):
        if not ask(self, "Delete channel effects preset", f"Delete “{name}”?", "Delete"):
            return
        banks = self.channel_fx_banks()
        if banks is None:
            return
        if name not in banks[key[0]]:
            QMessageBox.warning(self, "Delete channel effects preset",
                                f"Preset “{name}” no longer exists.")
            return
        del banks[key[0]][name]
        try:
            save_channel_fx_presets(channel_fx_presets_file(), banks)
        except OSError as e:
            QMessageBox.warning(self, "Delete channel effects preset",
                                f"Could not save presets:\n{reason(e)}")
            return
        self.notify(f"Deleted “{name}”")

    def fill_fx_presets(self):
        for old in self.fx_preset_menu.findChildren(QMenu):
            old.deleteLater()
        self.fx_preset_menu.clear()
        for i, preset in enumerate(self.st["fx_presets"]):
            name = preset.get("name") if isinstance(preset, dict) else None
            name = name if isinstance(name, str) else None
            menu = self.fx_preset_menu.addMenu(f"{i + 1}: {name or 'Empty'}")
            recall = menu.addAction("Recall", lambda _=False, n=i: self.recall_fx_preset(n))
            recall.setEnabled(preset is not None)
            menu.addAction("Store…", lambda _=False, n=i: self.store_fx_preset(n))

    def store_fx_preset(self, index):
        current = self.st["fx_presets"][index]
        old_name = current.get("name", "") if isinstance(current, dict) else ""
        old_name = old_name if isinstance(old_name, str) else ""
        name, ok = QInputDialog.getText(self, "Store FX preset", "Preset name:",
                                        text=old_name or f"FX {index + 1}")
        if not ok or not name.strip():
            return
        hw = self.st["hw"]
        if self.dev.fx:
            data = hw["fx"]
            snapshot = {key: copy.deepcopy(data[key]) for key in ("reverb", "echo", "send", "ret")}
        else:
            snapshot = {key: copy.deepcopy(hw[key]) for key in (
                "fx_unit", "input_fx_send", "output_fx_return")}
        self.st["fx_presets"][index] = {"name": name.strip(), "data": snapshot,
                                        "last": copy.deepcopy(self.st["fx_last"])}
        try:
            self.save()
        except OSError as e:
            QMessageBox.warning(self, "Store FX preset", f"Could not save the preset:\n{reason(e)}")
            return
        self.notify(f"Stored FX preset {index + 1}")

    def recall_fx_preset(self, index):
        preset = self.st["fx_presets"][index]
        try:
            data, last = fx.checked_preset(preset, self.dev)
        except ValueError as e:
            QMessageBox.warning(self, "Recall FX preset", str(e))
            return
        if self.dev.fx is None and (
                not all(data["fx_unit"]["controlled"].values()) or
                any(v is None for key in ("input_fx_send", "output_fx_return")
                    for v in data[key])):
            if not ask(self, "Recall FX preset", "Some hardware FX values were unknown when "
                       "this preset was stored. Those values will be left as they are on the "
                       "device; playback FX sends are not supported. Recall the preset?",
                       "Recall preset"):
                return
        for key, panel in list(self.fx_panels.items()):
            if key[0] == "unit":
                panel.close()
        if self.dev.fx:
            self.st["hw"]["fx"].update(data)
        else:
            self.st["hw"].update(data)
        self.st["fx_last"] = last
        self.push_matrix()
        self.refresh_settings_buttons()
        self.notify(f"Recalled FX preset {index + 1}")

    def copy_effects(self, strip):
        self.fx_clipboard = fx.copy_channel(self.st["hw"]["fx"], strip.kind, strip.channels[0])
        self.notify(f"Copied the effects of {strip.name}")

    def paste_effects(self, strip):
        fx.paste_channel(self.st["hw"]["fx"], strip.kind,
                         fx.effect_channels(strip.kind, strip.channels), self.fx_clipboard,
                         self.dev.fx)
        for which in ("eq", "dyn"):
            panel = self.fx_panels.get((which, strip.key))
            if panel is not None:
                panel.refresh()
        self.fx_changed()
        self.notify(f"Pasted effects into {strip.name}")

    def quit_app(self):
        """Quit for real: the close event saves the mix and the window, then the loop ends."""
        self._quitting = True
        self.close()
        QApplication.quit()

    def show_window(self):
        if self.isMinimized():
            self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()

    def window_shown(self):
        return self.isVisible() and not self.isMinimized()

    def _mark_hw_edited(self):
        hw = self.st.get("hw")
        if isinstance(hw, dict) and hw.get("hw_edited") is False:
            hw["hw_edited"] = True

    def tabs_set_index(self, i):
        self.tabs.setCurrentIndex(int(i))

    def _fill_panels_menu(self):
        menu = self.panels_menu
        for old in menu.findChildren(QMenu):
            old.deleteLater()
        menu.clear()
        items = (
            ("rail", "Left navigation rail", "Ctrl+Shift+L"),
            ("faceplate", "RME UCX II faceplate", "Ctrl+Shift+F"),
            ("inspector", "Deep DSP inspector", "Ctrl+Shift+I"),
            ("monitor_dock", "Bottom monitor dock", "Ctrl+Shift+M"),
            ("blade", "Horizontal blade strips", "Ctrl+Shift+B"),
        )
        for key, label, sc in items:
            a = menu.addAction(f"{label}\t{sc}")
            a.setCheckable(True)
            a.setChecked(bool(self.panel_state.get(key)))
            a.triggered.connect(lambda on=False, k=key: self.set_panel_visible(k, on))
        menu.addSeparator()
        menu.addAction("Reset panels to theme default", self._reset_panels_to_theme)
        theme_menu = menu.addMenu("Theme")
        for tkey, tlabel in theme.theme_list():
            a = theme_menu.addAction(tlabel)
            a.setCheckable(True)
            a.setChecked(tkey == self.active_theme)
            a.triggered.connect(lambda _on=False, k=tkey: self.set_theme(k, apply_defaults=True))
        scale_menu = menu.addMenu("Display scale")
        for s in UI_SCALES:
            a = scale_menu.addAction(f"{s * 100:g}%")
            a.setCheckable(True)
            a.setChecked(abs(s - self.ui_scale) < 1e-6)
            a.triggered.connect(lambda _on=False, val=s: self.set_ui_scale(val))
        menu.addSeparator()
        mini = menu.addAction("Open tray Mini-Mixer")
        mini.triggered.connect(lambda: self.command("mini-mixer"))

    def _reset_panels_to_theme(self):
        defaults = dict(theme.current().default_panels)
        self.panel_state = {k: bool(defaults.get(k, False)) for k in PANEL_KEYS}
        try:
            save_panel_prefs(**self.panel_state)
        except OSError:
            pass
        self._apply_panel_visibility()
        self.settings.set_panel_values(self.panel_state)
        self._sync_workspace_panels()

    def _apply_panel_visibility(self):
        self.left_rail.setVisible(bool(self.panel_state.get("rail")))
        self.faceplate.setVisible(bool(self.panel_state.get("faceplate")))
        self.inspector.setVisible(bool(self.panel_state.get("inspector")))
        self.monitor_dock.setVisible(bool(self.panel_state.get("monitor_dock")))
        blade = bool(self.panel_state.get("blade"))
        for r in (self.row_in, self.row_play, self.row_out):
            if hasattr(r, "set_blade_mode"):
                r.set_blade_mode(blade)
        if self.panel_state.get("inspector"):
            target = self.strips.get(self._focused_key) or next(
                (s for s in self.row_in.strips), None
            ) or next((s for s in self.row_out.strips), None)
            if target is not None:
                self._focused_key = target.key
                self.inspector.set_strip(target)
        self.fit_top_bar()

    def set_panel_visible(self, key, on):
        if key not in PANEL_KEYS:
            return
        self.panel_state[key] = bool(on)
        try:
            save_panel_prefs(**{key: bool(on)})
        except OSError:
            pass
        self._apply_panel_visibility()
        self.settings.set_panel_values(self.panel_state)
        self._sync_workspace_panels()

    def set_theme(self, key, apply_defaults=True):
        chosen = theme.theme_key(key)
        self.active_theme = chosen
        try:
            save_theme(chosen)
        except OSError:
            pass
        app = QApplication.instance()
        if app is not None:
            theme.apply_theme(app, self.ui_scale, chosen)
        if apply_defaults:
            defaults = dict(theme.current().default_panels)
            self.panel_state = {k: bool(defaults.get(k, False)) for k in PANEL_KEYS}
            try:
                save_panel_prefs(**self.panel_state)
            except OSError:
                pass
        if hasattr(self, "theme_combo"):
            self.theme_combo.blockSignals(True)
            idx = self.theme_combo.findData(chosen)
            self.theme_combo.setCurrentIndex(idx if idx >= 0 else 0)
            self.theme_combo.blockSignals(False)
        if hasattr(self, "wordmark"):
            self.wordmark.setText(brand_wordmark_html())
            self.wordmark.setMinimumWidth(self.wordmark.sizeHint().width())
        self.settings.set_theme_value(chosen)
        self.settings.set_panel_values(self.panel_state)
        for r in (self.row_in, self.row_play, self.row_out):
            if hasattr(r, "refresh_theme"):
                r.refresh_theme()
        for cs in (*self.control_strips, *self.control_playback_strips, *self.control_capture_strips):
            if hasattr(cs, "refresh_theme"):
                cs.refresh_theme()
        for obj in (self.matrix, self.settings, self.control, self.remote_panel, self.mackie,
                    self.left_rail, self.faceplate, self.inspector, self.monitor_dock,
                    self.mini_mixer, self.tray):
            if obj is not None and hasattr(obj, "refresh_theme"):
                obj.refresh_theme()
        for panel in self.fx_panels.values():
            if hasattr(panel, "refresh_theme"):
                panel.refresh_theme()
        self.show_update_waiting(self.settings._waiting() if hasattr(self.settings, "_waiting") else False)
        self._apply_panel_visibility()
        self._sync_workspace_panels()
        self.poll_engine()
        self.update()

    def focus_strip_key(self, key):
        strip = self.strips.get(key)
        if strip is None:
            return
        self._focused_key = key
        db_txt = f"{get_strip_db(self.st, key):.1f} dB" if get_strip_db(self.st, key) > NEG_INF else "-∞"
        self.faceplate.set_focus(key, strip.name, db_txt)
        if self.inspector.isVisible():
            self.inspector.set_strip(strip)

    def _focus_phones_submix(self):
        cr = control_room.control_room(self.st)
        phones = cr.get("phones") or []
        if phones:
            self.select_out(phones[0], by_pair=True, reset_strips=True)

    def _panel_control_changed(self):
        self._mark_hw_edited()
        self.push_matrix()
        self.refresh_settings_buttons()
        self._sync_workspace_panels()

    def _inspector_changed(self):
        self._mark_hw_edited()
        self.sync_strips()
        self.refresh_settings_buttons()
        self.push_matrix()
        for panel in self.fx_panels.values():
            if hasattr(panel, "refresh"):
                panel.refresh()

    def _inspector_popout(self, key, tab):
        strip = self.strips.get(key)
        if strip is None:
            return
        if tab in ("eq", "dyn", "room"):
            self.open_fx_panel(strip, tab)
        else:
            self.channel_settings(strip, strip.mapToGlobal(strip.rect().bottomLeft()))

    def _sync_workspace_panels(self):
        if hasattr(self, "left_rail"):
            self.left_rail.sync_state()
        if hasattr(self, "faceplate"):
            self.faceplate.sync_state()
        if hasattr(self, "inspector") and self.inspector.isVisible():
            self.inspector.sync_state()
        if hasattr(self, "monitor_dock"):
            self.monitor_dock.sync_state()
        if hasattr(self, "mini_mixer"):
            self.mini_mixer.sync_state()

    def step_ui_scale(self, delta):
        scales = list(UI_SCALES)
        cur = min(range(len(scales)), key=lambda i: abs(scales[i] - self.ui_scale))
        nxt = max(0, min(len(scales) - 1, cur + delta))
        if scales[nxt] != self.ui_scale:
            self.set_ui_scale(scales[nxt])

    def command(self, name, slot=None):
        """A command from a desktop shortcut (commands.py) or the tray menu: the same as the
        button. The tray also has "hide", "mini-mixer", "mono", "speaker-b", "recall-main",
        "theme" and "quit"."""
        if name == "show":
            self.show_window()
        elif name == "hide":
            self.close()                # as the window's close button: saves, then hides
        elif name == "mini-mixer":
            if hasattr(self, "mini_mixer"):
                anchor = self.tray.anchor_point() if self.tray is not None else None
                self.mini_mixer.toggle_at(anchor)
        elif name == "quit":
            self.quit_app()
        elif name == "dim":
            self._mark_hw_edited()
            control_room.toggle(self.st, "dim")
            self.push_matrix()
        elif name == "mono":
            self._mark_hw_edited()
            control_room.toggle(self.st, "mono")
            self.push_matrix()
        elif name == "speaker-b":
            self._mark_hw_edited()
            control_room.toggle(self.st, "speaker_b")
            self.push_matrix()
        elif name == "recall-main":
            self._mark_hw_edited()
            self.recall_main()
        elif name == "mute-main":
            self._mark_hw_edited()
            main = control_room.control_room(self.st)["main"]
            if main != control_room.NO_PAIR:
                self.set_out_mute(main, not self.st["out"][main]["mute"])
                self.sync_strips()
        elif name == "theme" and slot:
            self.set_theme(slot, apply_defaults=True)
        elif name == "recall" and slot is not None and self.presets.slots[slot]:
            self._mark_hw_edited()
            self.recall_slot(slot)

    def _telemetry_dsp_pct(self):
        from .model import decode_dsp_load
        tel = getattr(self, "_last_telemetry", None)
        pct, _vers = decode_dsp_load(tel)
        return pct

    def tray_view(self):
        """(menu, icon state, tooltip) for the tray icon (tray.py)."""
        cr = control_room.control_room(self.st)
        main_available = cr["main"] != control_room.NO_PAIR
        spk_b_available = control_room.has_speaker_b(self.st)
        muted = main_available and self.st["out"][cr["main"]]["mute"]
        dim = main_available and cr["dim"]
        mono = main_available and cr.get("mono", False)
        spk_b = spk_b_available and cr.get("speaker_b", False)
        status = self.engine_status
        if status is None and self._engine_due:
            status = {"hw": "starting", "processing": True, "rate": 0}     # being started
        dsp_pct = self._telemetry_dsp_pct()
        status_text = None
        if status is not None and status.get("processing") and status.get("hw") == "active":
            rate_s = f"{status['rate'] / 1000:g} kHz" if status.get("rate") else "-"
            status_text = f"{rate_s} · {self.hw_text or 'Active'}"
            if dsp_pct is not None:
                status_text += f" · DSP {dsp_pct:.0f}%"
        elif status is None:
            status_text = "Engine stopped"
        return (tray.menu(self.window_shown(), dim, muted,
                          [self.presets.name(i) for i in range(N_SLOTS)],
                          self.st.get("active_slot"), main_available,
                          mono=mono, speaker_b=spk_b, speaker_b_available=spk_b_available,
                          status_text=status_text,
                          themes=theme.theme_list(), active_theme=self.active_theme),
                tray.icon_state(status, dim, muted),
                tray.tooltip(self.dev.name, status, self.hw_text or "Connecting...", dim,
                             muted, dsp_load=dsp_pct))

    def refresh_tray(self):
        if self.tray is not None:
            self.tray.refresh()

    def hides_on_close(self):
        """Closing the window hides it while something can bring it back: the tray icon, or
        opening the app again for a mixer started without a window."""
        return self.background or (self.tray is not None and self.tray.visible())

    def switch_device(self, key):
        if key == self.dev.key:
            return
        if self.background and tell_running(DEVICES[key]):
            # that device has a window already, which shows now: this one keeps running hidden
            self.settings.device.setCurrentIndex(self.settings.device.findData(self.dev.key))
            self.close()
            return
        self.switch_to = key
        self.close()
        QApplication.quit()             # also ends app.exec() when started with --background

    def set_ui_scale(self, scale):
        """Save the scale and reopen the window at it (main() lays everything out again)."""
        save_ui_scale(scale)
        self.reopen_geometry = self.geometry()
        self.switch_to = self.dev.key
        self._scale_reopen = True
        self.close()
        QApplication.exit(0)            # leave this window visible until its replacement is ready

    def restart_app(self):
        if self.cue is not None:
            self.set_cue(self.cue, False)
        self.save()
        if self._state_saver is not None and hasattr(self._state_saver, "close"):
            self._state_saver.close()
        if hasattr(self, "mini_mixer"):
            self.mini_mixer.hide()
        self.desktop_volume.stop()
        self.mackie.stop()
        self.arc.disconnect_port()      # so the new process can open the ARC USB
        self.remote.stop()              # and bind the remote's port
        if self.tray is not None:
            self.tray.remove()
        server = QApplication.instance().findChild(QLocalServer)
        if server is not None:
            server.close()              # or the new process would hand over to this one and exit
        # a background instance stays one, with its window shown as it is now
        args = ["--device", self.dev.key] + (["--background", "--show"] if self.background
                                             else [])
        launched = QProcess.startDetached(sys.executable, ["-m", "openface_mixer"] + args,
                                          os.getcwd())
        if isinstance(launched, tuple):     # PySide6 returns (ok, pid)
            launched = launched[0]
        if not launched:
            QMessageBox.warning(self, "Restart", f"Could not restart {APP_NAME}. Close it "
                                                 "and start it again to apply the change.")
            return
        QApplication.instance().quit()

    def _tab_changed(self, i):
        for n, b in enumerate(self.view_btns):
            b.setChecked(n == i)
        self.st["tab"] = i
        if hasattr(self, "left_rail"):
            self.left_rail.sync_state()
        if self._shown and i == 0:
            self.engine.read_peaks()
            self._last_meter = time.monotonic()
        self.pace_timers()
        self.schedule_save()

    # ------------------------------------------------------------------ names and SHOW
    def rename_strip(self, strip):
        old = self.st["names"].get(strip.key, "")
        name, ok = QInputDialog.getText(self, "Rename channel",
                                        f"Name for {strip.standard} (empty = standard name):",
                                        text=old)
        if not ok:
            return
        name = name.strip()
        if name:
            self.st["names"][strip.key] = name
        else:
            self.st["names"].pop(strip.key, None)
        for e in self.st["desktop_endpoints"]:          # the desktop device on it too
            if sinks.clean_name(name) and sinks.strip_of(e, self.st["stereo"]) == strip.key:
                self.settings.rename_desktop_device(e["id"], sinks.clean_name(name))
        if name and not self.st["custom_names"]:
            self.settings.names_box.setChecked(True)   # show the name just given (rebuilds)
        else:
            self.rebuild_all()
        self.schedule_save()

    def set_custom_names(self, on):
        self.st["custom_names"] = on
        self.rebuild_all()
        self.schedule_save()

    def channels_shown(self):
        self.rebuild_all()
        self.schedule_save()

    def control_mixer_shown(self):
        self.refresh_control_mixer()
        if self.solo_as_shown("play"):
            self.sync_strips()
            self.push_matrix()
        self.schedule_save()

    # ------------------------------------------------------------------ fader groups
    def strip_menu(self, strip, pos, control=None, fader_action=None, capture=False):
        menu = QMenu(self)
        if not capture:
            menu.addAction("Rename…", lambda: self.rename_strip(strip))
        colors = menu.addMenu("Color")
        current = strip_color(self.st, strip.key)
        for name, hexcol in CHANNEL_COLORS:
            a = colors.addAction(self._swatch(hexcol), name)
            a.setCheckable(True)
            a.setChecked(current == hexcol)
            a.triggered.connect(lambda _=False, c=hexcol: self.set_color(strip, c))
        colors.addSeparator()
        colors.addAction("Custom…", lambda: self.pick_color(strip))
        default = colors.addAction("Default")
        default.setCheckable(True)
        default.setChecked(current is None)
        default.triggered.connect(lambda: self.set_color(strip, None))
        icons = menu.addMenu("Icon")
        cur_icon = strip_icon(self.st, strip.key)
        dpr = self.devicePixelRatioF()
        for section, entries in CHANNEL_ICONS:
            sub = icons.addMenu(section)
            for name, label in entries:
                pm = icon_pixmap(name, "#d9eef2", px(16), dpr=dpr)
                a = sub.addAction(QIcon(pm) if pm else QIcon(), label)
                a.setCheckable(True)
                a.setChecked(cur_icon == name)
                a.triggered.connect(lambda _=False, n=name: self.set_icon(strip, n))
        icons.addSeparator()
        none = icons.addAction("None")
        none.setCheckable(True)
        none.setChecked(cur_icon is None)
        none.triggered.connect(lambda: self.set_icon(strip, None))
        menu.addSeparator()
        fader = control or strip
        if not capture:
            self._group_menu(menu, "Fader group", fader.group, lambda n: self.set_group(fader, n))
            if strip.kind != "out":
                sel = self.st["strip_submix"].get(strip.key, self.st["selected"])
                self._group_menu(menu, f"Mute group in {self.label('out', 2 * sel, True)}",
                                 mute_group(self.st, strip.key, submix_of(self.st, sel)),
                                 lambda n: self.choose_mute_group(strip, n))
                self._group_menu(menu, "Solo group", self.st["solo_groups"].get(strip.key, 0),
                                 lambda n: self.choose_solo_group(strip, n))
        move = fader_action or ((lambda db: self._control_fader(control, db)) if control else
                                lambda db: self.move_fader(strip, db))
        menu.addAction("Fader to 0 dB", lambda: move(0.0))
        menu.addAction("Fader to -∞", lambda: move(NEG_INF))
        if not capture and self.dev.fx is not None and strip.kind in ("in", "out"):
            menu.addSeparator()
            if not (control or strip).folded:
                menu.addAction("EQ…", lambda: self.open_fx_panel(strip, "eq", anchor=control))
                menu.addAction("Dynamics…",
                               lambda: self.open_fx_panel(strip, "dyn", anchor=control))
            menu.addAction("Copy effects", lambda: self.copy_effects(strip))
            paste = menu.addAction("Paste effects", lambda: self.paste_effects(strip))
            paste.setEnabled(self.fx_clipboard is not None)
        if not capture:
            self._add_submix_tools(menu, strip)
        if control is None:
            menu.addSeparator()
            menu.addAction("Hide channel", lambda: self.hide_strip(strip))
        menu.exec(pos)
        menu.deleteLater()

    def _group_menu(self, menu, title, current, choose):
        grp = menu.addMenu(title)
        for g in range(N_GROUPS + 1):
            a = (grp.addAction("None") if g == 0 else
                 grp.addAction(self._swatch(GROUP_COLOR[g].name()), f"Group {g}"))
            a.setCheckable(True)
            a.setChecked(current == g)
            a.triggered.connect(lambda _=False, n=g: choose(n))

    @staticmethod
    def _swatch(hexcol):
        size = px(14)
        dpr = round(app_dpr(), 2)
        phys = max(1, int(round(size * dpr)))
        pm = QPixmap(phys, phys)
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(hexcol))
        p.drawRoundedRect(QRectF(0, 0, size, size), px(4), px(4))
        p.end()
        return QIcon(pm)

    def pick_color(self, strip):
        start = QColor(strip_color(self.st, strip.key) or strip.tag_color())
        col = QColorDialog.getColor(start, self, f"Color for {strip.name}")
        if col.isValid():
            self.set_color(strip, col.name())

    def set_color(self, strip, color):
        set_strip_color(self.st, strip.key, color)
        strip.set_color(color)
        original = self.strips.get(strip.key)
        if original is not None and original is not strip:
            original.set_color(color)
        for cs in self.control_strips:
            if strip_key("out", cs.output_pair) == strip.key:
                cs.set_color(color)
        for cs in self.control_capture_strips:
            if cs.key == strip.key:
                cs.set_color(color)
        self.close_stale_fx_panels()        # the panels' name tags show the colour too
        self.matrix.rebuild()
        self.schedule_save()

    def set_icon(self, strip, icon):
        set_strip_icon(self.st, strip.key, icon)
        strip.set_icon(icon)
        original = self.strips.get(strip.key)
        if original is not None and original is not strip:
            original.set_icon(icon)
        for cs in self.control_strips:
            if strip_key("out", cs.output_pair) == strip.key:
                cs.set_icon(icon)
        for cs in self.control_capture_strips:
            if cs.key == strip.key:
                cs.set_icon(icon)
        self.schedule_save()

    def move_fader(self, strip, db):
        strip.set_fader(db)
        self.on_fader(strip, db)

    def set_group(self, strip, group):
        if group:
            self.st["groups"][strip.key] = group
        else:
            self.st["groups"].pop(strip.key, None)
        strip.set_group(group)
        if strip.kind == "out":
            original = self.strips.get(strip.key)
            if original is not None and original is not strip:
                original.set_group(group)
            self.refresh_control_mixer()
        elif strip.kind == "play":
            original = self.strips.get(strip.key)
            if original is not None and original is not strip:
                original.set_group(group)
            self.refresh_control_mixer()
        elif strip.kind == "in":
            original = self.strips.get(strip.key)
            if original is not None and original is not strip:
                original.set_group(group)
        self.schedule_save()

    # ------------------------------------------------------------------ mute and solo groups
    def choose_mute_group(self, strip, group):
        """The strip's send into the submix being edited goes into mute group group (0: none)."""
        set_mute_group(self.st, strip.key, strip_submix(self.st, strip.key), group)
        self.push_matrix()

    def choose_solo_group(self, strip, group):
        if group:
            self.st["solo_groups"][strip.key] = group
        else:
            self.st["solo_groups"].pop(strip.key, None)
        self.refresh_groups()
        self.schedule_save()

    def solo_group_channels(self, group):
        """[(kind, channel)] of the strips in the solo group that are shown."""
        return [(s.kind, c) for key, g in self.st["solo_groups"].items() if g == group
                for s in [self.strips.get(key)]
                if s is not None for c in s.channels]

    def toggle_group(self, kind, group):
        """A mute group button switches its sends' mutes on or off; a solo group button solos
        its channels, or switches their solo off when they all are soloed, as TotalMix does."""
        if kind == "mute":
            grp = self.st["mute_groups"][group - 1]
            grp["on"] = not grp["on"] and bool(grp["sends"])
        else:
            chans = self.solo_group_channels(group)
            on = not all(self.st["solo"][k][c] for k, c in chans)
            for k, c in chans:
                self.st["solo"][k][c] = on
            self.sync_strips()
        self.push_matrix()

    def refresh_groups(self):
        """The group buttons, and the mute buttons of channels a mute group silences in the
        submix being edited."""
        for (kind, g), b in self.group_btns.items():
            if kind == "mute":
                sends = self.st["mute_groups"][g - 1]["sends"]
                on = self.st["mute_groups"][g - 1]["on"]
                names = [f"{self.key_name(k)} in {self.label('out', 2 * p, True)}"
                         for k, p in sends]
            else:
                chans = self.solo_group_channels(g)
                on = bool(chans) and all(self.st["solo"][k][c] for k, c in chans)
                names = [self.key_name(k) for k, n in self.st["solo_groups"].items() if n == g]
            b.setChecked(on)
            b.setEnabled(bool(names))
            b.setToolTip(f"{kind.title()} group {g}: {', '.join(names)}" if names else
                         f"{kind.title()} group {g} is empty · add channels from their "
                         "right-click menu")
        for s in self.strips.values():
            if s.kind != "out":
                g = mute_group(self.st, s.key, strip_submix(self.st, s.key))
                s.set_group_muted(g if g and self.st["mute_groups"][g - 1]["on"] else 0)

    def key_name(self, key):
        """The name of the strip with this key, as it shows (or would)."""
        kind, c = parse_key(key)
        return self.label(kind, c, len(strip_channels(self.st, kind, c)) == 2)

    # ------------------------------------------------------------------ Trim, Cue and submixes
    def set_trim(self, on):
        self.st["trim"] = on
        self.select_out(self.st["selected"], by_pair=True)     # the rows say so
        self.schedule_save()

    def set_cue(self, pair, on):
        """TotalMix's Cue: one output's submix on Main Out at a time, until its Cue is pressed
        again or another output's is."""
        self.cue = pair if on else None
        self.push_matrix()

    def refresh_cue(self):
        """Cue ends when its output becomes Main Out or goes out of sight."""
        main = control_room.control_room(self.st)["main"]
        if main == control_room.NO_PAIR or self.cue == main or self.cue not in self.out_pairs():
            self.cue = None
        for s in [*self.row_out.strips, *self.control_strips]:
            pair = s.output_pair if hasattr(s, "output_pair") else s.pair
            s.cue.blockSignals(True)
            s.cue.setChecked(pair == self.cue)
            s.cue.setEnabled(main != control_room.NO_PAIR and pair != main)
            s.cue.blockSignals(False)
            s.show_flags()                  # a folded strip's edge

    def _add_submix_tools(self, menu, strip):
        """TotalMix's copy, paste and mirror of an output's submix, and copy, paste and clear
        of a channel's sends."""
        menu.addSeparator()
        if strip.kind == "out":
            clip = self.mix_clipboard
            menu.addAction("Copy mix", lambda: self.copy_mix(strip))
            menu.addAction(f"Paste mix from {clip[0]}" if clip else "Paste mix",
                           lambda: self.paste_mix(strip)).setEnabled(clip is not None)
            mirrors = self.st["mirror"].get(strip.key)
            if mirrors is not None:
                menu.addAction(f"Remove mirror of {self.label('out', 2 * mirrors, True)}",
                               lambda: self.change_mix(lambda st: remove_mirror(st, strip.pair),
                                                       f"{strip.name} has its own mix again"))
            else:
                menu.addAction(f"Mirror mix of {clip[0]}" if clip else "Mirror mix",
                               lambda: self.mirror_mix(strip)).setEnabled(
                    clip is not None and submix_of(self.st, clip[1]) != strip.pair)
        else:
            clip = self.sends_clipboard
            menu.addAction("Copy sends", lambda: self.copy_sends(strip))
            menu.addAction(f"Paste sends from {clip[0]}" if clip else "Paste sends",
                           lambda: self.change_mix(
                               lambda st: paste_sends(st, strip.kind, strip.channels[0], clip[1]),
                               f"Pasted the sends of {clip[0]} into {strip.name}")).setEnabled(
                clip is not None)
            menu.addAction("Clear sends…", lambda: self.clear_sends(strip))

    def change_mix(self, change, message):
        """Make a submix tool's change on a copy of the mix and use it as a recall would, so
        that Restore previous mix can take it back."""
        work = {**self.st, **extract_mix(self.st)}
        change(work)
        self.replace_mix(extract_mix(work), message, self.st["active_slot"])

    def copy_mix(self, strip):
        self.mix_clipboard = (strip.name, strip.pair, copy_mix(self.st, strip.pair))
        self.notify(f"Copied the mix of {strip.name}")

    def paste_mix(self, strip):
        name, _pair, mix = self.mix_clipboard
        self.change_mix(lambda st: paste_mix(st, strip.pair, mix),
                        f"Pasted the mix of {name} into {strip.name}")

    def mirror_mix(self, strip):
        name, pair, _mix = self.mix_clipboard
        self.change_mix(lambda st: set_mirror(st, strip.pair, pair),
                        f"{strip.name} mirrors {name}")

    def copy_sends(self, strip):
        self.sends_clipboard = (strip.name, copy_sends(self.st, strip.kind, strip.channels[0]))
        self.notify(f"Copied the sends of {strip.name}")

    def clear_sends(self, strip):
        if ask(self, "Clear sends", f"Switch off every send of {strip.name}, in every submix?",
               "Clear"):
            self.change_mix(lambda st: clear_sends(st, strip.kind, strip.channels[0]),
                            f"Cleared the sends of {strip.name}")

    # ------------------------------------------------------------------ presets
    def refresh_slots(self):
        self.update_arc_leds()
        self.refresh_tray()
        active = self.st.get("active_slot")
        for i, b in enumerate(self.slot_btns):
            name = self.presets.name(i)
            b.setProperty("filled", name is not None)
            b.setProperty("active", name is not None and i == active)
            b.setToolTip(f"{i + 1}: {name}\nClick to recall · right-click for options" if name
                         else f"{i + 1}: empty — arm Store, then click to save")
            b.style().unpolish(b)
            b.style().polish(b)

    def slot_clicked(self, i):
        if self.store_btn.isChecked():
            self.store_btn.setChecked(False)
            self.store_slot(i)
        elif self.presets.slots[i]:
            self.recall_slot(i)
        else:
            self.store_slot(i)      # nothing to overwrite: no need to arm Store first

    def store_slot(self, i):
        name, ok = QInputDialog.getText(self, "Store preset", f"Name for slot {i + 1}:",
                                        text=self.presets.name(i) or f"Mix {i + 1}")
        if not ok:
            return
        name = name.strip() or f"Mix {i + 1}"
        self.presets.store(i, name, extract_mix(self.st))
        self.st["active_slot"] = i
        self.refresh_slots()
        self.schedule_save()
        self.notify(f"Saved “{name}” in slot {i + 1}")

    def recall_slot(self, i):
        self.replace_mix(self.presets.slots[i]["mix"], f"Recalled “{self.presets.name(i)}”", i)

    def replace_mix(self, mix, message, slot=None):
        """Recall, Import, Reset and Restore all end here. The mix that is replaced is written
        to one file first, overwritten each time, so that a slip can be taken back with
        "Restore previous mix". Sends on channels this interface doesn't have are switched off,
        so a mix from a bigger interface leaves no routing that no strip shows."""
        try:
            export_mix(previous_mix_file(self.dev), "Previous mix", extract_mix(self.st))
        except OSError:
            pass                    # a full disk must not stop a recall
        apply_mix(self.st, mix)
        self._global_mutes = None
        self._global_solos = None
        clear_sends_outside(self.st, self.dev.all_channels)
        self.st["active_slot"] = slot
        self.rebuild_all()
        self.refresh_slots()
        self.push_matrix()
        self.notify(message)

    def restore_previous_mix(self):
        try:
            _name, mix = import_mix(previous_mix_file(self.dev))
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "Restore previous mix",
                                f"Could not restore the previous mix:\n{reason(e)}")
            return
        self.replace_mix(mix, "Restored the previous mix")

    def _add_restore_action(self, menu):
        menu.addSeparator()
        a = menu.addAction("Restore previous mix", self.restore_previous_mix)
        a.setToolTip("The mix as it was before the last recall, import, reset, paste or clear")
        a.setEnabled(previous_mix_file(self.dev).exists())
        menu.setToolTipsVisible(True)

    def slot_menu(self, i):
        menu = QMenu(self)
        menu.addAction("Store current mix here…", lambda: self.store_slot(i))
        if self.presets.slots[i]:
            menu.addAction("Recall", lambda: self.recall_slot(i))
            menu.addAction("Rename…", lambda: self._rename_slot(i))
            menu.addSeparator()
            menu.addAction("Clear…", lambda: self.clear_slot(i))
        self._add_restore_action(menu)
        menu.exec(self.slot_btns[i].mapToGlobal(self.slot_btns[i].rect().bottomLeft()))
        menu.deleteLater()

    def _rename_slot(self, i):
        name, ok = QInputDialog.getText(self, "Rename preset", f"Name for slot {i + 1}:",
                                        text=self.presets.name(i))
        if ok and name.strip():
            self.presets.rename(i, name.strip())
            self.refresh_slots()

    def clear_slot(self, i):
        if ask(self, "Clear preset", f"Clear “{self.presets.name(i)}” from slot {i + 1}? "
               "This can't be undone.", "Clear"):
            self.presets.clear(i)
            if self.st.get("active_slot") == i:
                self.st["active_slot"] = None       # nothing is recalled from an empty slot
                self.schedule_save()
            self.refresh_slots()

    def store_layout(self, i):
        old = self.st["layouts"][i]
        name, ok = QInputDialog.getText(self, "Store layout", f"Name for layout {i + 1}:",
                                        text=old["name"] if old else f"Layout {i + 1}")
        if not ok:
            return
        name = name.strip() or f"Layout {i + 1}"
        self.st["layouts"][i] = extract_layout(self.st, name)
        self.settings.refresh_layouts()
        self.schedule_save()
        self.notify(f"Saved layout “{name}” in {i + 1}")

    def recall_layout(self, i):
        """Show the channels and rows as layout i has them. Only what is shown changes; a solo
        on a channel the layout hides is switched off (rebuild_sources), as when hiding it."""
        layout = self.st["layouts"][i]
        apply_layout(self.st, layout)
        for r in (self.row_in, self.row_play, self.row_out):
            r.set_folded(r.kind in layout["folded"])
        self.settings.show_view()
        self.rebuild_all()
        self.schedule_save()
        self.notify(f"Layout “{layout['name']}”")

    def _user_file_dir(self, folder, title):
        path = config.CONFIG_DIR / folder
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            QMessageBox.warning(self, title, f"Could not open {path}:\n{reason(e)}")
            return None
        return str(path)

    def export_mix(self):
        folder = self._user_file_dir("usermx", "Export mix")
        if folder is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export mix",
                                              str(Path(folder) / "mix.ofmix.json"),
                                              "Openface Mixer mix (*.json)")
        if not path:
            return
        slot = self.st.get("active_slot")
        try:
            export_mix(path, self.presets.name(slot) if slot is not None else "Mix",
                       extract_mix(self.st))
        except OSError as e:
            QMessageBox.warning(self, "Export mix", f"Could not export to {path}:\n{reason(e)}")

    def import_mix(self):
        folder = self._user_file_dir("usermx", "Import mix")
        if folder is None:
            return
        path, _ = QFileDialog.getOpenFileName(self, "Import mix", folder,
                                              "Openface Mixer mix (*.json)")
        if not path:
            return
        try:
            name, mix = import_mix(path)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "Import mix", f"Could not import {path}:\n{reason(e)}")
            return
        self.replace_mix(mix, f"Imported “{name}”")

    def save_workspace(self):
        folder = self._user_file_dir("userws", "Save workspace")
        if folder is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save workspace",
                                              str(Path(folder) / f"{self.dev.key}.workspace.json"),
                                              "Openface Mixer workspace (*.json)")
        if not path:
            return
        try:
            export_workspace(path, self.dev, self.st, self.presets.slots,
                             {**self.settings.meter_prefs, "arc_keys": self.arc_keys})
        except OSError as e:
            QMessageBox.warning(self, "Save workspace", f"Could not save to {path}:\n{reason(e)}")
            return
        self.notify("Saved the workspace")

    def load_workspace(self):
        """Every part of the file is checked before anything is replaced. The mix it replaces
        is kept for Restore previous mix, and the window then reopens with what was loaded,
        as after a change of UI scale."""
        folder = self._user_file_dir("userws", "Load workspace")
        if folder is None:
            return
        path, _ = QFileDialog.getOpenFileName(self, "Load workspace", folder,
                                              "Openface Mixer workspace (*.json)")
        if not path:
            return
        try:
            st, slots, ui = import_workspace(path, self.dev)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "Load workspace", f"Could not load {path}:\n{reason(e)}")
            return
        if not ask(self, "Load workspace", "Replace the mix, names, presets, layouts and "
                   "settings with the workspace? The current mix can be brought back with "
                   "Restore previous mix.", "Load workspace"):
            return
        if self.dev.family == "hdspe":
            st["hw"] = self.st["hw"]        # which card and its driver answer: this computer's
        if "remote" in self.st:
            st["remote"] = self.st["remote"]    # so is the OSC remote (never in a workspace)
        st["sinks"] = self.st["sinks"]      # and the desktop sinks and sources
        st["desktop_endpoints"] = self.st["desktop_endpoints"]
        st["desktop_capture_levels"] = self.st["desktop_capture_levels"]
        try:
            export_mix(previous_mix_file(self.dev), "Previous mix", extract_mix(self.st))
        except OSError:
            pass                    # a full disk must not stop it, as for a recall
        self.st.clear()
        self.st.update(st)
        self.presets.slots = slots
        try:
            self.save()
            self.presets.save()
            save_ui(**ui)
        except OSError as e:
            QMessageBox.warning(self, "Load workspace", f"Could not save it all:\n{reason(e)}")
        self.reopen_geometry = self.geometry()
        self.switch_to = self.dev.key
        self.close()
        QApplication.quit()             # main() opens the window again with the workspace

    def reset_mix(self):
        if not ask(self, "Reset mix", "Reset all routing to the default (playback n → output n, "
                   "no input monitoring, no groups)?", "Reset mix"):
            return
        self.replace_mix(extract_mix(default_state(self.dev.phones_pair(1))),
                         "Mix reset to default")

    # ------------------------------------------------------------------ engine sync and saving
    def push_matrix(self):
        self.remember_send_levels()
        if self.dev.key in UFX_INPUT_DEVICES:
            self.refresh_global_fx_buttons()
            self.refresh_global_mute_solo()
            for strip in [*self.strips.values(), *self.control_strips]:
                self.refresh_strip_fx(strip)
                if strip.kind != "out" and strip in self.strips.values():
                    self.refresh_destination(strip)
        self.refresh_cue()
        use_width = supports_width(self.dev)
        gains, out_gains = control_room.apply(self.st, compute_matrix(
            self.st, input_width=use_width, playback_width=use_width),
                                              compute_out_gains(self.st), cue=self.cue)
        self.engine.write_matrix(gains, out_gains)
        if self.cue is not None and "cue" in inspect.signature(type(self.dev).device_words).parameters:
            cfg, cmds = self.dev.device_words(self.st, cue=self.cue)
            block = (cfg, cmds + [0] * (config.N_DEV_CMD - len(cmds))) if (cfg or cmds) else None
        else:
            block = device_block(self.st, self.dev)
        self.engine.write_device(block)
        if self.dev.family == "hdspe":
            self._limited = hdspe.limited(gains, out_gains, N_SRC)
            self.show_limited()
        self.matrix.update()
        self.control.refresh()
        self.refresh_control_mixer()
        self.refresh_groups()
        self.update_arc_leds()
        self.refresh_tray()
        self._sync_workspace_panels()
        if hasattr(self.remote, "mark_dirty"):
            self.remote.mark_dirty()
        self.schedule_save()

    def show_limited(self):
        """An HDSPe card has no output fader: its output level is part of every send, and a
        send stops at +6 dB. Mark the faders that ask for more than that."""
        if self.dev.family != "hdspe":
            return
        outs = {o for o, _src in self._limited}
        sel = self.st["selected"]
        for s in [*self.strips.values(), *self.control_strips]:
            if s.kind == "out":
                on = not outs.isdisjoint(s.channels)
                s.set_limited("Some sends to this output are held at +6 dB, the most the card "
                              "can do. Lower this level to get them back." if on else "")
            else:
                base = 0 if s.kind == "in" else N_IN
                on = any((o, base + c) in self._limited
                         for o in (2 * sel, 2 * sel + 1) for c in s.channels)
                s.set_limited("Held at +6 dB: this send and the output level add up to more "
                              "than the card can do." if on else "")

    # ------------------------------------------------------------------ control surfaces
    def mackie_values(self):
        pair = submix_of(self.st, self.st["selected"])
        return [((strip.key, pair), self.st["sends"]["play"][strip.channels[0]][pair][0])
                for strip in self.row_play.strips[:8]]

    def mackie_move(self, channel, db):
        strips = self.row_play.strips
        if channel < len(strips):
            db = fader_db(db)
            self.set_send_at("play", strips[channel].channels, self.st["selected"],
                             None if db == NEG_INF else db)

    def arc_key(self, key, pressed):
        """An ARC key went down or up. Keys act on press; Talkback also on release. While the
        keys window is open a key is only picked there, so that choosing what it does never
        recalls a preset or opens the talkback mic."""
        if self.control.arc_key_pressed(key, pressed):
            return
        action = self.arc_keys[key]
        cr = control_room.control_room(self.st)
        if action == "talkback":
            if pressed:
                self._talkback_pressed = (time.monotonic(), not cr["talkback"])
                cr["talkback"] = not cr["talkback"]
            elif self._talkback_pressed:
                t, switched_on = self._talkback_pressed
                self._talkback_pressed = None
                if switched_on and time.monotonic() - t > arc.TALKBACK_HOLD_S:
                    cr["talkback"] = False     # held: momentary, like a talkback button
                else:
                    return
            self.push_matrix()
            return
        if not pressed or action == "none":
            return
        kind, _, n = action.partition(":")
        if kind == "snapshot" and n:
            slot = int(n) - 1
            if self.presets.slots[slot]:
                self.recall_slot(slot)
            return
        if action in ("snapshot_next", "snapshot_prev"):
            slot = arc.step_slot(self.presets.slots, self.st.get("active_slot"),
                                 1 if action == "snapshot_next" else -1)
            if slot is not None:
                self.recall_slot(slot)
            return
        if kind == "layout":
            if self.st["layouts"][int(n) - 1]:
                self.recall_layout(int(n) - 1)
            return
        if kind in ("mute_group", "solo_group"):
            self.toggle_group(kind.split("_")[0], int(n))
            return
        if action == "solo_off":
            for kind in ("in", "play"):
                self.st["solo"][kind][:] = [False] * len(self.st["solo"][kind])
            self.sync_strips()
            self.push_matrix()
            return
        if action in ("mix_next", "mix_prev"):
            count = self.submix.count()
            if count:
                step = 1 if action == "mix_next" else -1
                self.select_out((self.submix.currentIndex() + step) % count, reset_strips=True)
            return
        if action == "trim":
            self.trim_btn.toggle()
            return
        if action == "recall":
            self.recall_main()
            return
        if action == "mute_main":
            self.command("mute-main")
            return
        if action == "show":
            self.show_window()
            return
        fader = arc.wheel_fader(action)
        if action in control_room.ENCODER_TARGETS or fader is not None:
            # a lit key again (but Main Out's): the wheel is back on Main Out
            lit = action != "main" and arc.key_lit(self.st, action, None)
            cr["encoder"] = "main" if lit else fader or action
            self.notify(f"ARC wheel: {self.wheel_name()}")
            self.control.set_arc_wheel(self.wheel_name())
            self.update_arc_leds()
            self.schedule_save()
            return
        control_room.toggle(self.st, action)
        self.push_matrix()

    def wheel_name(self):
        """The name of the fader the ARC encoder turns."""
        key = control_room.encoder_key(self.st)
        if key is None:
            return "Main Out (none assigned)"
        kind, c = parse_key(key)
        return self.label("out", 2 * c, True) if kind == "out" else self.key_name(f"{kind}:{c}")

    def arc_faders(self):
        """[(row title, [(fader key, name)])] of the faders shown, for the ARC keys window."""
        return [(row.title, [(s.key, s.name) for s in row.strips])
                for row in (self.row_in, self.row_play, self.row_out)]

    def arc_encoder(self, clicks):
        """The encoder turns Main Out, a Phones output, or the fader a key pointed it at: an
        input's or a playback channel's is its level in the submix shown, as with the mouse."""
        key = control_room.encoder_key(self.st)
        if key is None:                 # no Main Out assigned
            return
        old = get_strip_db(self.st, key)
        _key, db = control_room.step_volume(self.st, clicks)
        self.out_moved(key, old, db, apply_trim=self.st["trim"])

    def recall_main(self):
        """TotalMix's Recall: Main Out goes to the stored listening level."""
        cr = control_room.control_room(self.st)
        if cr["main"] == control_room.NO_PAIR:
            return
        key = strip_key("out", cr["main"])
        old = get_strip_db(self.st, key)
        set_strip_db(self.st, key, cr["recall_db"])
        self.out_moved(key, old, cr["recall_db"])

    def out_moved(self, key, old, db, apply_trim=False):
        """A fader's level was set without the fader: show it, and let its fader group follow
        as when the fader is moved with the mouse, also where a strip is hidden."""
        before = {k: get_strip_db(self.st, k) for k in group_members(self.st, key)}
        followed = group_follow(self.st, key, old, db)
        moved = {key: old}
        for k in followed:
            moved[k] = before[k]
        if apply_trim:
            for k, was in moved.items():
                now = get_strip_db(self.st, k)
                trim_sends(self.st, k, was, now)
        for k in moved:
            if k in self.strips:
                self.strips[k].set_fader(get_strip_db(self.st, k))
        self.refresh_control_mixer()
        self.push_matrix()

    def arc_status(self, status):
        self.control.set_arc_status(status)
        if status == "connected":
            self.update_arc_leds()

    def update_arc_leds(self):
        slot = self.st.get("active_slot")
        if slot is not None and not self.presets.slots[slot]:
            slot = None                 # an empty slot's key stays dark, whatever the state says
        solo_groups = set()
        for g in range(1, N_GROUPS + 1):
            chans = self.solo_group_channels(g)
            if chans and all(self.st["solo"][k][c] for k, c in chans):
                solo_groups.add(g)
        self.arc.set_leds([arc.key_lit(self.st, a, slot, solo_groups) for a in self.arc_keys])

    def set_arc_keys(self, keys):
        """What each ARC key does, from the Control Room section; kept for this computer."""
        self.arc_keys = keys
        self.control.set_arc_keys(keys)
        try:
            save_ui(arc_keys=keys)
        except OSError:
            pass                    # applies all the same, until the window closes
        self.update_arc_leds()

    def schedule_save(self):
        self._save_timer.start()

    def _debounced_save(self):
        if self._state_saver is not None:
            if hasattr(self._state_saver, "schedule"):
                self._state_saver.schedule(self.st, self.dev)
                save_capture_levels(self.st, self.dev)
                self.sync_sinks()
                return
            if hasattr(self._state_saver, "submit"):
                self._state_saver.submit(copy.deepcopy(self.st), self.dev)
                save_capture_levels(self.st, self.dev)
                self.sync_sinks()
                return
        self.save()

    def save(self):
        if self._state_saver is not None and hasattr(self._state_saver, "flush"):
            self._state_saver.flush()
        save_state(self.st, self.dev)
        save_capture_levels(self.st, self.dev)
        self.sync_sinks()

    def desktop_renamed(self, identity):
        """A desktop device was renamed in the settings: the strip it sits on takes the name."""
        for e in self.st["desktop_endpoints"]:
            if e["id"] == identity and sinks.strip_of(e, self.st["stereo"]):
                self.st["names"][sinks.strip_of(e, self.st["stereo"])] = e["name"]
                self.rebuild_all()
                self.schedule_save()

    def desktop_audio_changed(self):
        self.refresh_control_mixer()
        self.sync_capture_gains()
        if self.solo_as_shown("play"):
            self.sync_strips()
            self.push_matrix()
        self.save()

    def sync_sinks(self):
        """Write the selected virtual sink ports and tell the engine to reload them."""
        if save_sinks(self.st, self.dev):
            self.engine.reload_sinks()
        selected = bool(sinks.active_playback_pairs(self.st["desktop_endpoints"]) or
                        sinks.active_capture_ports(self.st["desktop_endpoints"]))
        self._desktop_selected = selected
        self.sync_login_start()

    def sync_login_start(self):
        """Have the engine start at every login once the interface has been seen, so its mix is
        restored without opening this window, or when there are desktop devices to make. It is
        never switched off from here: a mix with no desktop devices still needs restoring."""
        if (self._desktop_selected or self._hw_seen) and not self._login_start:
            error = self.engine.set_login_start(True)
            self._login_start = True
            if error:
                try:
                    installed = self.engine.has_service()
                except OSError:             # no systemctl at all
                    installed = False
                if installed:               # else run from a checkout: nothing to enable
                    self.notify(error, stay=True)

    def poll_pw_clock(self):
        self.settings.read_pw_clock()   # PipeWire's rate and buffer may have changed meanwhile

    def ensure_engine(self):
        if self.engine.outdated():
            self.restart_engine()   # an older engine from before an upgrade is still running
        elif self.engine.status() is None:
            self.start_engine()
        else:
            self.sync_sinks()

    def start_engine(self):
        """Starts the engine and returns at once. poll_engine then looks for it every 50 ms, for
        1.5 s at most, without calling it stopped meanwhile, and sends it the mix as it is by
        then."""
        self.save()   # so a freshly started engine loads our matrix
        ok, msg = self.engine.start()
        # shown in the Status section instead of an alert at launch
        self.engine_error = None if ok else msg
        self._engine_due = time.monotonic() + 1.5 if ok else 0.0
        self.pace_timers()

    def restart_engine(self):
        self.engine_error = None
        error = self.engine.stop()
        if error:
            self.engine_error = error
            self.settings.update_hw_mixer(None, error)
            return
        self._engine_up = False     # the next one to answer is new, and is sent the mix
        self._engine_due = time.monotonic() + 2.0
        self._start_timer.start()   # once the old engine has had time to go

    # ------------------------------------------------------------------ network remote (OSC)
    def apply_remote_settings(self):
        r = remote_settings(self.st)
        self.remote.levels_on = r["levels"]
        self.remote.set_target(r["host"], r["out_port"])
        port = self.remote.sock.localPort() if self.remote.sock else None
        if not r["enabled"]:
            self.remote.stop()
        elif port != r["port"]:
            self.remote.start(r["port"])
        self.pace_timers()
        self.schedule_save()

    def remote_snapshot(self):
        filled = {i for i in range(N_SLOTS) if self.presets.slots[i]}
        return osc_remote.snapshot(self.st, self.dev, self.mode, filled, self._hw_active)

    def _remote_batch_begin(self):
        self._remote_batching = True
        self._remote_batch_dirty = False
        self._remote_batch_selected = None

    def _remote_batch_end(self):
        self._remote_batching = False
        if self._remote_batch_dirty:
            self._remote_batch_dirty = False
            sel, self._remote_batch_selected = self._remote_batch_selected, None
            for kind in ("in", "play"):
                self.solo_as_shown(kind)
            if sel is not None and sel != self.submix.currentData():
                self.select_out(sel, by_pair=True, reset_strips=True)
            self.sync_strips()
            self.push_matrix()

    def remote_message(self, address, args):
        """A controller on the network changed something (osc_remote.apply says what)."""
        res = osc_remote.apply(self.st, self.dev, self.mode, address, args)
        if res.kind == "changed":
            if self._remote_batching:
                self._remote_batch_dirty = True
                if res.selected is not None:
                    self._remote_batch_selected = res.selected
                return
            for kind in ("in", "play"):
                self.solo_as_shown(kind)        # a remote can't solo what is hidden here
            if res.selected is not None and res.selected != self.submix.currentData():
                self.select_out(res.selected, by_pair=True, reset_strips=True)
            self.sync_strips()
            self.push_matrix()
        elif res.kind == "stereo":
            self.toggle_stereo(*res.value)
        elif res.kind == "recall":
            if self.presets.slots[res.value]:
                self.recall_slot(res.value)
        elif res.kind == "store":
            i = res.value
            self.presets.store(i, self.presets.name(i) or f"Mix {i + 1}", extract_mix(self.st))
            self.st["active_slot"] = i
            self.refresh_slots()
            self.schedule_save()

    def sync_strips(self):
        """Show the model's faders, mutes and solos on the strips (after a remote change)."""
        for s in self.strips.values():
            s.set_fader(get_strip_db(self.st, s.key))
            if s.kind == "out":
                mute = self.st["out"][s.pair]["mute"]
            else:
                mute = self.st["mute"][s.kind][s.channels[0]]
                s.solo.blockSignals(True)
                s.solo.setChecked(self.st["solo"][s.kind][s.channels[0]])
                s.solo.blockSignals(False)
            s.mute.blockSignals(True)
            s.mute.setChecked(mute)
            s.mute.blockSignals(False)
            s.show_flags()
        self.refresh_control_mixer()

    def set_meter_mode(self, mode):
        """Configure hardware metering tap point via engine.set_meter_mode() if supported."""
        fn = getattr(self.engine, "set_meter_mode", None)
        if fn is not None:
            fn(mode)

    def _apply_hw_events(self):
        """Drain live hardware events from SHM and sync GUI controls without echoing writes."""
        read_events = getattr(self.engine, "read_hw_events", None)
        proto = getattr(self.dev, "proto", None)
        apply_event = getattr(proto, "apply_hw_event", None) if proto is not None else None
        if read_events is None or apply_event is None:
            return False
        events = read_events()
        if not events:
            return False
        try:
            sig_params = list(inspect.signature(apply_event).parameters.values())
        except (TypeError, ValueError):
            sig_params = []
        first_name = sig_params[0].name if sig_params else "st"
        target = self.st["hw"] if first_name in ("s", "hw") else self.st
        changed = False
        dsp_load = None
        for ev in events:
            if len(sig_params) == 2:
                res = apply_event(target, ev)
            else:
                if isinstance(ev, (tuple, list)) and len(ev) >= 2:
                    reg, val = ev[0], ev[1]
                else:
                    reg, val = (ev >> 16) & 0xFFFF, ev & 0xFFFF
                res = apply_event(target, reg, val)
            if isinstance(res, tuple):
                ev_changed = bool(res[0])
                ev_kind = res[1] if len(res) > 1 else None
                ev_val = res[2] if len(res) > 2 else None
                if ev_kind == "dsp_load" and ev_val is not None:
                    dsp_load = ev_val
            else:
                ev_changed = bool(res)
            if ev_changed:
                changed = True
        if dsp_load is not None:
            self._last_telemetry = (dsp_load, 0)
            self.settings.update_telemetry(self._last_telemetry)
        adopted = False
        if self.dev.key == "ucx2" and self.st.get("hw", {}).get("hw_edited") is False:
            self.st["hw"]["hw_edited"] = True
            adopted = True
        if not changed and not adopted:
            return False
        self.sync_strips()
        self.refresh_settings_buttons()
        self.refresh_groups()
        self.control.refresh()
        self.matrix.update()
        self._sync_workspace_panels()
        if self.dev.family in ("latter", "former"):
            self.settings.refresh_fw_settings()
        for panel in self.fx_panels.values():
            if hasattr(panel, "refresh"):
                panel.refresh()
            elif hasattr(panel, "refresh_on"):
                panel.refresh_on()
        if hasattr(self.remote, "mark_dirty"):
            self.remote.mark_dirty()
        self.schedule_save()
        return True

    # ------------------------------------------------------------------ polling
    def poll_engine(self):
        s = self.engine.status()
        if self._engine_due:
            if s is None and time.monotonic() < self._engine_due:
                return                  # still starting
            self._engine_due = 0.0
            self.pace_timers()
        if s is not None and not self._engine_up:
            if not (self.dev.key == "ucx2" and self.st.get("hw", {}).get("hw_edited") is False):
                self.push_matrix()      # a (re)started engine: the mix as it is now
            self.sync_capture_gains()
            if self.settings.meter_mode_combo is not None:
                self.set_meter_mode(self.settings.meter_mode_combo.currentData())
        self._engine_up = s is not None
        self.engine_status, self.hw_text = s, hw_words(self.dev, s["hw"])[0] if s else ""
        self.refresh_tray()
        self.settings.update_hw_mixer(s, self.engine_error)
        sep_col = theme.current().muted
        sep = f"<span style='color:{sep_col}'>&nbsp;&nbsp;·&nbsp;&nbsp;</span>"
        if s is None:
            txt = light(theme.RED.name()) + "&nbsp; Engine stopped"
            self.status.setToolTip("The engine is not running · click for details")
        else:
            rate = f"{s['rate'] / 1000:g} kHz" if s["rate"] else "- kHz"
            limit = f"/{self.dev.max_routes}" if self.dev.max_routes else ""
            routes = (f"{s['hw_nodes']}{limit} routes" if s["hw"] in ("active", "no-nodes")
                      else "no reply" if s["hw"] == "no-reply" else "offline")
            txt = (light(hw_color(s["hw"])) + "&nbsp; HW DSP" +
                   ("" if self._status_short else f"{sep}{rate}{sep}{routes}"))
            self.status.setToolTip(f"Hardware DSP: {rate}, {routes} · click for details")
            if s["rate"] and s["rate"] != self.rate:
                self.rate = s["rate"]
                new_mode = speed_mode(s["rate"])
                if new_mode != self.mode:
                    self.mode = new_mode
                    self.rebuild_all()
                else:
                    for panel in self.fx_panels.values():
                        for curve in panel.findChildren(CurveView):
                            curve.update()
        self.status.setText(txt)
        active = s is not None and s["hw"] == "active"
        if active and not self._hw_seen:
            self._hw_seen = True
            self.sync_login_start()     # the interface is there: restore its mix at every login
        if active != self._hw_active and hasattr(self.remote, "mark_dirty"):
            self.remote.mark_dirty()
        self._hw_active = active
        if active:
            self._apply_hw_events()
        read_tel = getattr(self.engine, "read_hw_telemetry", None)
        tel = (read_tel() if active else None) if read_tel is not None else None
        if read_tel is not None:
            self._last_telemetry = tel
            self.settings.update_telemetry(tel)
        for obj in (getattr(self, "left_rail", None),
                    getattr(self, "faceplate", None),
                    getattr(self, "mini_mixer", None)):
            if obj is not None and hasattr(obj, "update_telemetry"):
                obj.update_telemetry(s, tel)
        if self.dev.family == "latter":
            if active:
                self.follow_unit(s["dev_status"])
            # "no-reply" is connected too: the clock shows as unknown, not as not connected
            connected = active or (s is not None and s["hw"] == "no-reply")
            self.settings.update_latter_status(s["dev_status"] if connected else None)
        elif self.dev.family == "former":
            if active:
                self.follow_unit(s["dev_status2"])
            self.settings.update_former_status((s["dev_status"], s["dev_status2"])
                                               if active else None)

    def follow_unit(self, status):
        """Until the user changes a clock/config setting here, follow what the unit reports
        and write nothing (the protocol module's config_ready), so connecting never changes the
        unit's clock."""
        hw = self.st["hw"]
        proto = self.dev.proto
        config_ready = getattr(proto, "config_ready", None)
        if config_ready is None or config_ready(hw):
            return
        before = dict(hw)
        if self.dev.bus == "USB":
            fn = getattr(proto, "follow_unit", None) or getattr(proto, "settings_from_usb_status", None)
            if fn is None:
                return
            fn(hw, status)
        else:
            fn = getattr(proto, "settings_from_status", None)
            if fn is None:
                return
            fn(hw, status)
        if hw != before:
            self.settings.refresh_fw_settings()
            self.push_matrix()

    def poll_hw(self):
        if self.dev.key == "digiface":
            self.settings.update_hw(self.hw.read())
        elif self.dev.family == "hdspe":
            self.settings.update_hdspe(self.hw.read())

    def poll_profile(self):
        if self.dev.key == "digiface":
            self.settings.update_profile(*pw_digiface_card())
        elif self.dev.bus == "USB":
            pw_card_profile = getattr(hardware, "pw_card_profile", None)
            if pw_card_profile is not None:
                card_key = getattr(self.dev, "usb_card", "") or self.dev.name
                self.settings.update_profile(*pw_card_profile(card_key))

    def apply_meter_prefs(self):
        prefs = self.settings.meter_prefs
        Meter.show_rms = prefs["meter_rms"]
        Meter.hold_s = prefs["peak_hold"]
        Meter.over_count = prefs["over_samples"]
        for s in [*self.strips.values(), *self.control_strips,
                  *self.control_playback_strips, *self.control_capture_strips]:
            s.meter.update()

    def update_meters(self):
        now = time.monotonic()
        dt, self._last_meter = now - self._last_meter, now
        meters = self.engine.read_peaks()
        if meters[0] is None:
            for (which, _), panel in self.fx_panels.items():
                if which == "dyn":
                    panel.curve.set_level(None)
            return
        src, out, rms_src, rms_out, over_src, over_out = meters
        if self.tabs.currentIndex() == 0:
            fall = 10 ** (-26.0 * dt / 20.0)
            floor = 10 ** (Meter.FLOOR_DB / 20.0)
            for row, base, peaks, rms, overs in (
                    (self.row_in, 0, src, rms_src, over_src),
                    (self.row_play, N_IN, src, rms_src, over_src),
                    (self.row_out, 0, out, rms_out, over_out)):
                with_rms = row.kind in self.dev.meter_rms
                for s in row.strips:
                    chans = [base + c for c in s.channels]
                    s.meter.push([peaks[c] for c in chans], dt,
                                 [rms[c] for c in chans] if with_rms else None,
                                 [overs[c] for c in chans] if self.dev.meter_overs else None,
                                 now=now, fall=fall, floor=floor)
            for s in self.control_strips:
                if all(c < len(out) for c in s.channels):
                    s.meter.push([out[c] for c in s.channels], dt,
                                 [rms_out[c] for c in s.channels]
                                 if "out" in self.dev.meter_rms else None,
                                 [over_out[c] for c in s.channels] if self.dev.meter_overs else None,
                                 now=now, fall=fall, floor=floor)
            for s in self.control_playback_strips:
                chans = [N_IN + c for c in s.channels]
                s.meter.push([max(src[c] for c in chans)], dt,
                             [max(rms_src[c] for c in chans)]
                             if "play" in self.dev.meter_rms else None,
                             [max(over_src[c] for c in chans)] if self.dev.meter_overs else None,
                             now=now, fall=fall, floor=floor)
            for s in self.control_capture_strips:
                s.meter.push([src[c] for c in s.channels], dt,
                             [rms_src[c] for c in s.channels] if "in" in self.dev.meter_rms else None,
                             [over_src[c] for c in s.channels] if self.dev.meter_overs else None,
                             now=now, fall=fall, floor=floor)
        for (which, _), panel in self.fx_panels.items():
            if which == "dyn":
                peaks = src if panel.kind == "in" else out
                panel.curve.set_level(max(peaks[c] for c in panel.channels))
        cr = control_room.control_room(self.st)
        main_p = cr["main"]
        phones_list = cr.get("phones") or []
        main_pair = [out[2 * main_p], out[2 * main_p + 1]] if main_p != control_room.NO_PAIR else [0.0, 0.0]
        main_rms = ([rms_out[2 * main_p], rms_out[2 * main_p + 1]]
                    if main_p != control_room.NO_PAIR and "out" in self.dev.meter_rms else None)
        phones_pair = ([out[2 * phones_list[0]], out[2 * phones_list[0] + 1]]
                       if phones_list else None)
        phones_rms = ([rms_out[2 * phones_list[0]], rms_out[2 * phones_list[0] + 1]]
                      if phones_list and "out" in self.dev.meter_rms else None)
        if hasattr(self, "faceplate") and self.faceplate.isVisible():
            self.faceplate.update_meters(src, main_pair, rms=main_rms)
        if hasattr(self, "inspector") and self.inspector.isVisible():
            self.inspector.update_dyn_level(src, out)
        if hasattr(self, "monitor_dock") and self.monitor_dock.isVisible():
            self.monitor_dock.update_meters(main_pair, phones_pair, main_rms, phones_rms)
        if hasattr(self, "mini_mixer") and self.mini_mixer.isVisible():
            self.mini_mixer.update_meters(src, out, rms_src, rms_out)
        self.remote.add_peaks("in", self.channels("in"), src)
        self.remote.add_peaks("play", self.channels("play"), src[N_IN:])
        self.remote.add_peaks("out", self.channels("out"), out)

    def closeEvent(self, e):
        if self._scale_prepared:
            super().closeEvent(e)
            return
        self.save()
        size = (self.normalGeometry() if self.isMaximized() else self.geometry()).size()
        save_window(size.width(), size.height(), self.settings_window.is_open())
        if self.hides_on_close() and self.switch_to is None and not self._quitting:
            e.ignore()                  # keep serving the ARC USB and the remote; the tray icon
                                        # or opening the app again shows the window
            self.hide()
            return
        if self.cue is not None:        # the interface keeps mixing: Main Out's own mix again
            self.set_cue(self.cue, False)
        if self._state_saver is not None and hasattr(self._state_saver, "close"):
            self._state_saver.close()
        if hasattr(self, "mini_mixer"):
            self.mini_mixer.hide()
        self.desktop_volume.stop()
        self.mackie.stop()
        if self._scale_reopen:
            self._scale_prepared = True
            for timer in (self._save_timer, self._start_timer, self._meter_timer,
                          self._engine_timer, self._hw_timer, self._profile_timer):
                timer.stop()
            e.ignore()
            return
        super().closeEvent(e)


def runtime_dir():
    """Private per-user runtime directory (mode 0700) for single-instance sockets and locks."""
    base = os.environ.get("XDG_RUNTIME_DIR")
    if base:
        path = Path(base) / APP_ID
    else:
        cache = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
        path = Path(cache) / APP_ID / "run"
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass
    return path


def socket_name(dev):
    """The single-instance socket path of dev's window inside a private 0700 runtime dir."""
    return str(runtime_dir() / f"{dev.key}.sock")


def tell_running(dev, lines=("show",)):
    """Send lines (commands.py) to dev's running window. False if none is running."""
    sock = QLocalSocket()
    sock.connectToServer(socket_name(dev))
    if not sock.waitForConnected(300):
        return False
    sock.write("".join(line + "\n" for line in lines).encode())
    sock.waitForBytesWritten(300)
    sock.disconnectFromServer()
    return True


def listen(app, dev):
    """The server that later starts for dev talk to (see tell_running). Holds a non-blocking
    exclusive flock beside the socket so racing launches never unlink a live instance's socket."""
    name = socket_name(dev)
    lock_path = Path(f"{name}.lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock_fd = None
    try:
        lock_fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        if lock_fd is not None:
            os.close(lock_fd)
        return None
    QLocalServer.removeServer(name)            # safe: we hold the exclusive flock
    server = QLocalServer(app)
    server.setSocketOptions(QLocalServer.UserAccessOption)
    if not server.listen(name):
        os.close(lock_fd)
        print(f"{APP_ID}: single-instance socket {name}: {server.errorString()}",
              file=sys.stderr)
        return server
    server._lock_fd = lock_fd
    orig_close = server.close

    def _close_with_lock():
        orig_close()
        fd = getattr(server, "_lock_fd", None)
        if fd is not None:
            server._lock_fd = None
            try:
                os.close(fd)
            except OSError:
                pass

    server.close = _close_with_lock
    return server


def serve(server, handle):
    """Call handle(command, slot) for each command line (commands.parse) that a later start
    sends to server; anything else is dropped. Reads as the lines come, never waiting."""
    def accept():
        while server.hasPendingConnections():
            sock = server.nextPendingConnection()
            buf = bytearray()

            def read(sock=sock, buf=buf):
                buf.extend(sock.readAll().data())
                *lines, rest = bytes(buf).split(b"\n")
                buf[:] = rest[:commands.MAX_LINE + 1]     # enough to know it is too long
                for line in lines:
                    cmd = commands.parse(line)
                    if cmd is not None:
                        handle(*cmd)
            sock.readyRead.connect(read)
            sock.disconnected.connect(sock.deleteLater)
    server.newConnection.connect(accept)


def run(app, dev, background, show):
    """Run dev's window until the app quits; returns the exit code. background: closing only
    hides the window (started with --background). A device switch or a new UI scale opens the
    next window in its place, shown, and a background instance stays one: it was started to
    keep running, now for the device it was switched to."""
    current = {}

    def claim(dev):
        """This process becomes dev's window, or hands over to the one already running."""
        if tell_running(dev):
            return None
        server = listen(app, dev)
        if server is None:
            tell_running(dev)
            return None
        serve(server, lambda cmd, slot: current["window"].command(cmd, slot))
        return server

    server = claim(dev)
    if server is None:
        return 0
    geometry = None
    previous = None
    while True:
        apply_theme(app, load_ui_scale(), load_theme())   # saved UI scale and theme
        save_device_choice(dev)
        w = MainWindow(dev, background)
        current["window"] = w
        if geometry is not None:
            w.setGeometry(geometry)
        if show:
            w.show()
        if previous is not None:
            previous.close()
            previous.deleteLater()
            previous = None
        code = app.exec()
        if w.switch_to != w.dev.key:
            if (sinks.active_playback_pairs(w.st["desktop_endpoints"]) or
                    sinks.active_capture_ports(w.st["desktop_endpoints"])):
                if w._start_timer.isActive():
                    w._start_timer.stop()
                    w.start_engine()
                error = w.engine_error
            elif w._hw_seen:
                error = None        # the engine stays: it holds the interface's mix
            else:
                error = w.engine.exit_when_idle(True)
            if error:
                print(f"{APP_ID}: {error}", file=sys.stderr)
        if w.switch_to is None:
            return code
        show = True                  # the user switched devices or the scale in the window
        dev = DEVICES[w.switch_to]
        geometry = w.reopen_geometry
        w.arc.disconnect_port()      # so the next window can open the ARC USB
        w.remote.stop()              # and the next one can bind the remote's port
        w.tray.remove()              # the next window brings its own icon
        if w._scale_reopen:
            previous = w
        else:
            w.deleteLater()
        if w.dev is not dev:         # the other device may already have a window: show that
            server.close()
            server.deleteLater()
            server = claim(dev)
            if server is None:
                return 0


def main():
    if hasattr(QApplication, "setHighDpiScaleFactorRoundingPolicy"):
        QApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setDesktopFileName(APP_ID)
    app.setWindowIcon(QIcon(str(app_icon_path())))
    args = app.arguments()[1:]
    if "--device" in args and args.index("--device") + 1 < len(args):
        dev = DEVICES.get(args[args.index("--device") + 1])
        if dev is None:
            sys.exit(f"--device: one of {', '.join(DEVICES)}")
    else:
        dev = detect(load_device_choice())
    try:
        lines = commands.from_args(args)
    except ValueError as e:
        sys.exit(f"{APP_ID}: {e}")
    if lines:
        if tell_running(dev, lines):
            sys.exit(0)
        if lines != ["show"]:       # a shortcut pressed with the mixer off opens no window
            sys.exit(f"{APP_ID}: the {dev.name} mixer is not running")
    background = "--background" in args
    sys.exit(run(app, dev, background, not background or "show" in lines))
