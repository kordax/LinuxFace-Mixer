"""Opt-in Mackie Control bridge between a surface, Openface, and a DAW."""

import collections
import os
import threading

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QGridLayout, QLabel, QPushButton

from . import mackie
from .theme import Section

ACTIVE_POLL_MS = 10
IDLE_POLL_MS = 100
IDLE_AFTER_TICKS = 20
CALLBACK_QUEUE_MAX = 512


class MackiePanel(Section):
    _midi_ready = Signal()

    def __init__(self, hardware_values, move_hardware, parent=None):
        super().__init__("MACKIE CONTROL", parent)
        self.hardware_values = hardware_values
        self.move_hardware = move_hardware
        self.router = mackie.FocusRouter()
        self.midi_errors = (RuntimeError, OSError)
        self.ports = {}
        self.sent_hardware = {}
        self.pending_daw = {}
        self.hardware_binding = {}
        self.blocked_hardware = set()
        self.moving_hardware = False
        self._last_hw_values = None
        self._idle_ticks = 0
        self._callback_ports = set()
        self._cb_lock = threading.Lock()
        self._cb_queue = collections.deque(maxlen=CALLBACK_QUEUE_MAX)
        self._midi_ready.connect(self._drain_callbacks, Qt.QueuedConnection)
        self.timer = QTimer(self, interval=IDLE_POLL_MS, timeout=self.poll)
        layout = QGridLayout(self)
        self.enabled = QCheckBox("Enable controller sharing")
        self.enabled.toggled.connect(self.enable)
        layout.addWidget(self.enabled, 0, 0, 1, 2)
        self.focus = QComboBox()
        self.focus.addItem("Hardware mixer", "hardware")
        self.focus.addItem("DAW", "daw")
        self.focus.setEnabled(False)
        self.focus.activated.connect(self.change_focus)
        layout.addWidget(self.focus, 1, 0)
        self.refresh = QPushButton("Refresh hardware faders")
        self.refresh.setEnabled(False)
        self.refresh.clicked.connect(lambda: self.sync_hardware(force=True))
        layout.addWidget(self.refresh, 1, 1)
        self.status = QLabel("Off")
        self.status.setWordWrap(True)
        layout.addWidget(self.status, 2, 0, 1, 2)

    def refresh_theme(self):
        """Repaint the section heading using the active theme's accent color."""
        self.update()

    def mark_dirty(self):
        """Force the next poll/sync check to re-evaluate hardware values."""
        self._last_hw_values = None
        if self.timer.isActive():
            self._set_active_pace()

    def _set_active_pace(self):
        self._idle_ticks = 0
        if self.timer.interval() != ACTIVE_POLL_MS:
            self.timer.setInterval(ACTIVE_POLL_MS)

    def _update_poll_pace(self, active):
        if active:
            self._set_active_pace()
        else:
            self._idle_ticks += 1
            if self._idle_ticks >= IDLE_AFTER_TICKS and self.timer.interval() != IDLE_POLL_MS:
                self.timer.setInterval(IDLE_POLL_MS)

    def _on_midi_callback(self, event, port_name):
        if not event:
            return
        message, _delta = event
        with self._cb_lock:
            was_empty = not self._cb_queue
            self._cb_queue.append((port_name, list(message)))
        if was_empty:
            try:
                self._midi_ready.emit()
            except RuntimeError:
                pass

    def _drain_callbacks(self):
        had_midi = False
        while True:
            with self._cb_lock:
                if not self._cb_queue:
                    break
                name, message = self._cb_queue.popleft()
            if name not in self.ports:
                continue
            had_midi = True
            if name == "surface_in":
                self.surface_message(message)
            else:
                self.daw_message(message)
        if had_midi:
            self._set_active_pace()

    def enable(self, enabled):
        if not enabled:
            self.stop()
            return
        try:
            import rtmidi
        except ImportError:
            self.fail("Install python-rtmidi to enable controller sharing")
            return
        self.midi_errors = (rtmidi.RtMidiError, RuntimeError, OSError)
        try:
            for name, cls in (("surface_in", rtmidi.MidiIn), ("surface_out", rtmidi.MidiOut),
                              ("daw_in", rtmidi.MidiIn), ("daw_out", rtmidi.MidiOut)):
                port = cls(rtmidi.API_LINUX_ALSA, f"Openface Mackie {os.getpid()}")
                self.ports[name] = port
                if isinstance(port, rtmidi.MidiIn):
                    port.ignore_types(sysex=False, timing=False, active_sense=False)
                port.open_virtual_port("Openface " + name.replace("_", " "))
                if isinstance(port, rtmidi.MidiIn) and hasattr(port, "set_callback"):
                    port.set_callback(self._on_midi_callback, data=name)
                    self._callback_ports.add(name)
        except (rtmidi.RtMidiError, OSError) as exc:
            self.fail(f"MIDI ports could not be opened: {exc}")
            return
        self.focus.setEnabled(True)
        self.refresh.setEnabled(True)
        self.status.setText("Ports open; connect a surface and DAW. Connections are not verified.")
        self._idle_ticks = 0
        self.timer.setInterval(IDLE_POLL_MS)
        self.timer.start()
        self.sync_hardware(force=True)

    def fail(self, message):
        self.stop()
        self.enabled.blockSignals(True)
        self.enabled.setChecked(False)
        self.enabled.blockSignals(False)
        self.status.setText(message)

    def stop(self):
        self.timer.stop()
        error = None
        if self.router.focus == "daw" and "daw_out" in self.ports:
            for note in self.router.held:
                try:
                    self.ports["daw_out"].send_message([0x90, note, 0])
                except self.midi_errors as exc:
                    error = f"Could not release DAW button: {exc}"
        for name, port in self.ports.items():
            if name in self._callback_ports and hasattr(port, "cancel_callback"):
                try:
                    port.cancel_callback()
                except self.midi_errors:
                    pass
            port.delete()
        self.ports.clear()
        self._callback_ports.clear()
        with self._cb_lock:
            self._cb_queue.clear()
        self.router = mackie.FocusRouter()
        self.sent_hardware.clear()
        self.pending_daw.clear()
        self.hardware_binding.clear()
        self.blocked_hardware.clear()
        self._last_hw_values = None
        self._idle_ticks = 0
        self.focus.blockSignals(True)
        self.focus.setCurrentIndex(0)
        self.focus.blockSignals(False)
        self.focus.setEnabled(False)
        self.refresh.setEnabled(False)
        self.status.setText(error or "Off")

    def change_focus(self, _index):
        wanted = self.focus.currentData()
        if not self.router.set_focus(wanted):
            self.focus.setCurrentIndex(self.focus.findData(self.router.focus))
            self.status.setText("Release all surface buttons and faders before switching focus.")
            return
        self.sent_hardware.clear()
        self.pending_daw.clear()
        self.hardware_binding.clear()
        self.blocked_hardware.clear()
        self._last_hw_values = None
        if wanted == "hardware":
            self.status.setText("Hardware focus; playback sends follow the selected submix.")
            self.sync_hardware(force=True)
        else:
            self.status.setText("DAW focus; faders wait for current DAW feedback before pickup.")

    def send(self, port, message):
        try:
            self.ports[port].send_message(message)
            return True
        except self.midi_errors as exc:
            self.fail(f"MIDI send failed: {exc}")
            return False

    def _sync_if_dirty(self):
        if not self.ports or self.router.focus != "hardware":
            return False
        values = list(self.hardware_values()[:mackie.FADER_COUNT])
        if values == self._last_hw_values:
            return False
        self.sync_hardware(force=False, values=values)
        return True

    def sync_hardware(self, force=False, values=None):
        if not self.ports or self.router.focus != "hardware":
            return
        if values is None:
            values = list(self.hardware_values()[:mackie.FADER_COUNT])
        if not force and values == self._last_hw_values:
            return
        self._last_hw_values = list(values)
        for channel in set(self.router.target) - set(range(len(values))):
            self.router.target.pop(channel)
            self.router.previous.pop(channel, None)
            self.router.picked_up.discard(channel)
            self.sent_hardware.pop(channel, None)
            self.hardware_binding.pop(channel, None)
            if 0x68 + channel in self.router.held:
                self.blocked_hardware.add(channel)
        for channel, (binding, db) in enumerate(values):
            if self.hardware_binding.get(channel) != binding:
                self.hardware_binding[channel] = binding
                self.router.target.pop(channel, None)
                self.router.previous.pop(channel, None)
                self.router.picked_up.discard(channel)
                self.sent_hardware.pop(channel, None)
                if 0x68 + channel in self.router.held:
                    self.blocked_hardware.add(channel)
            if channel in self.blocked_hardware:
                continue
            message = mackie.fader_message(channel, db)
            _, value = mackie.fader_position(message)
            self.router.set_target(channel, value, keep_pickup=self.moving_hardware)
            if 0x68 + channel in self.router.held:
                continue
            if force or self.sent_hardware.get(channel) != value:
                if not self.send("surface_out", message):
                    return
                self.sent_hardware[channel] = value

    def poll(self):
        had_midi = False
        for name in ("surface_in", "daw_in"):
            if name in self._callback_ports:
                continue
            for _ in range(256):
                if name not in self.ports:
                    return
                try:
                    item = self.ports[name].get_message()
                except self.midi_errors as exc:
                    self.fail(f"MIDI receive failed: {exc}")
                    return
                if item is None:
                    break
                had_midi = True
                message, _delta = item
                if name == "surface_in":
                    self.surface_message(message)
                else:
                    self.daw_message(message)
        changed = False
        if not had_midi and self.ports and self.router.focus == "hardware":
            changed = self._sync_if_dirty()
        self._update_poll_pace(had_midi or changed)

    def surface_message(self, message):
        event = self.router.note(message)
        fader = mackie.fader_position(message)
        if self.router.focus == "daw":
            if (fader is None or (self.router.accept_fader(*fader)
                                  and abs(fader[1] - self.router.target[fader[0]]) > 1)):
                self.send("daw_out", message)
            if event is not None and not event[1] and 0x68 <= event[0] <= 0x70:
                pending = self.pending_daw.pop(event[0] - 0x68, None)
                if pending is not None and self.ports:
                    self.send("surface_out", pending)
            return
        if event is not None and not event[1] and 0x68 <= event[0] < 0x70:
            self.blocked_hardware.discard(event[0] - 0x68)
            self.sync_hardware(force=True)
        if fader is not None:
            self._sync_if_dirty()
        if (fader is not None and self.router.accept_fader(*fader)
                and abs(fader[1] - self.router.target[fader[0]]) > 1):
            ch = fader[0]
            self.moving_hardware = True
            try:
                self.move_hardware(ch, mackie.decode_fader(message)[1])
                after = list(self.hardware_values()[:mackie.FADER_COUNT])
                self._last_hw_values = after
                if ch < len(after) and self.hardware_binding.get(ch) == after[ch][0]:
                    msg = mackie.fader_message(ch, after[ch][1])
                    _, value = mackie.fader_position(msg)
                    self.router.set_target(ch, value, keep_pickup=True)
                    if 0x68 + ch not in self.router.held and self.sent_hardware.get(ch) != value:
                        if self.send("surface_out", msg):
                            self.sent_hardware[ch] = value
            finally:
                self.moving_hardware = False

    def daw_message(self, message):
        if self.router.focus != "daw":
            return
        fader = mackie.fader_position(message)
        if fader is not None:
            channel, value = fader
            previous = self.router.previous.get(channel)
            keep = previous is not None and abs(previous - value) <= mackie.PICKUP_DISTANCE
            self.router.set_target(channel, value, keep_pickup=keep)
            if 0x68 + channel in self.router.held:
                self.pending_daw[channel] = message
                return
        self.send("surface_out", message)
