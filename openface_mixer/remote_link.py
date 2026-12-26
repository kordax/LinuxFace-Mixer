"""The OSC network remote (osc_remote.py) on a UDP socket, and its settings-panel box.

RemoteLink listens on a UDP port and answers each controller at the address and port its packets
came from, the way controllers that use one socket for both directions (Q-SYS, Companion) expect.
A controller counts as connected for CLIENT_TIMEOUT_S after its last packet; they all poll with
/sendstate or similar well within that. Controllers that listen on a port of their own (TouchOSC,
TotalMix's "Port outgoing") get everything at the Send to host and port as well. MainWindow
decides what a received message does.
"""
import socket
import threading
import time

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtNetwork import QHostAddress, QUdpSocket
from PySide6.QtWidgets import QCheckBox, QGridLayout, QLabel, QLineEdit

from . import osc_remote, theme, tray
from .config import load_ui, save_ui
from .osc_remote import remote_settings  # noqa: F401  (MainWindow imports it from here)
from .settings_panel import ClickOnlySpinBox, WideList, light
from .theme import Section, key_label

CLIENT_TIMEOUT_S = 60
MAX_CLIENTS = 16
SENDALL_MIN_INTERVAL_S = 1.0
PUBLISH_MS = 150          # how often changes are sent
LEVEL_MS = 100            # how often peak levels are sent (10 per second, like TotalMix)
LEVEL_STEP_DB = 0.5       # a level is resent once it moved this much


def resolve_target(host, port, lookup=True):
    """(address text, port) for the Send to host, or None if it is empty or unknown. Without
    lookup only an address is taken: a name can take as long as the name server does."""
    host = (host or "").strip()
    if not host or not 0 < port < 65536:
        return None
    try:
        return socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_DGRAM,
                                  flags=0 if lookup else socket.AI_NUMERICHOST)[0][4][0], port
    except (OSError, IndexError, UnicodeError):     # UnicodeError: no host name ("a..b")
        return None


class RemoteLink(QObject):
    """received(address, args) is emitted for each message; batch_begin / batch_end bracket each
    incoming datagram so bundles trigger a single UI/matrix refresh. MainWindow answers state
    requests through send_state() and notifies changes with mark_dirty() or state_version."""
    received = Signal(str, list)
    batch_begin = Signal()
    batch_end = Signal()
    status_changed = Signal(str)
    _looked_up = Signal(str, int, object)  # a host name's lookup has finished on its thread

    def __init__(self, snapshot, parent=None, state_version=None):
        """snapshot: callable returning osc_remote.snapshot() for the current state.
        state_version: optional callable returning a revision/fingerprint that changes when
        mixer state changes, allowing publish() to skip snapshot() while idle."""
        super().__init__(parent)
        self.snapshot = snapshot
        self._state_version = state_version
        self.sock = None
        self.bind_host = osc_remote.DEFAULT_BIND_HOST
        self.clients = {}                  # (address, port) -> time of last packet (LRU order)
        self._sendall_at = {}              # (address, port) -> last /sendall monotonic time
        self.target = None                 # (address, port) everything is also sent to
        self.target_error = None           # the Send to host, if it could not be resolved
        self._wanted = ("", 0)             # the Send to host and port as last set
        self._lookup_lock = threading.Lock()
        self._lookup_pending = None        # latest (host, port) waiting for the single worker
        self._lookup_active = False
        self._looked_up.connect(self._lookup_done)
        self.sent = {}                     # what the clients were last told
        self._dirty_rev = 1                # bumped whenever state may have changed
        self._published_rev = 0
        self._published_version = None
        self.levels_on = True
        self._levels = {}                  # level address -> highest dB since the last send
        self._levels_sent = {}
        self.status = "off"
        self._publish_timer = QTimer(self, interval=PUBLISH_MS, timeout=self.publish)
        self._level_timer = QTimer(self, interval=LEVEL_MS, timeout=self._send_levels)

    def mark_dirty(self):
        """Mark mixer state as changed so the next publish() rebuilds and diffs the snapshot."""
        self._dirty_rev += 1

    # socket lifecycle
    def start(self, port, bind_host=None):
        self.stop()
        host = osc_remote.DEFAULT_BIND_HOST if bind_host is None else str(bind_host).strip()
        if host in ("", "0.0.0.0"):
            addr = QHostAddress(QHostAddress.AnyIPv4)
            host_label = "0.0.0.0"
        else:
            addr = QHostAddress(host)
            host_label = host
        self.sock = QUdpSocket(self)
        if addr.isNull() or not self.sock.bind(addr, port):
            err = "invalid bind address" if addr.isNull() else self.sock.errorString()
            self.sock.close()
            self.sock.deleteLater()
            self.sock = None
            self._set_status(f"error: port {port}: {err}")
            return False
        self.bind_host = host_label
        self.sock.readyRead.connect(self._read)
        self.sent = {}
        self._published_version = None
        self.mark_dirty()
        self._publish_timer.start()
        self._level_timer.start()
        self._set_status(f"listening on UDP {port}")
        return True

    def stop(self):
        self._publish_timer.stop()
        self._level_timer.stop()
        if self.sock is not None:
            self.sock.close()
            self.sock.deleteLater()
            self.sock = None
        self.clients.clear()
        self._sendall_at.clear()
        self._set_status("off")

    def _set_status(self, s):
        self.status = s
        self.status_changed.emit(s)

    def _touch_client(self, key):
        now = time.monotonic()
        new = key not in self.clients
        if not new:
            del self.clients[key]
        self.clients[key] = now
        evicted = False
        while len(self.clients) > MAX_CLIENTS:
            oldest = next(iter(self.clients))
            del self.clients[oldest]
            self._sendall_at.pop(oldest, None)
            evicted = True
        if new or evicted:
            self._set_status(self._client_text())
        if new:
            self.mark_dirty()

    def _read(self):
        while self.sock is not None and self.sock.hasPendingDatagrams():
            dg = self.sock.receiveDatagram()
            key = (dg.senderAddress().toString(), dg.senderPort())
            try:
                msgs = osc_remote.decode(bytes(dg.data()))
            except ValueError:
                continue
            if not msgs:
                continue
            self._touch_client(key)
            self.batch_begin.emit()
            try:
                mutated = False
                for address, args in msgs:
                    self.received.emit(address, args)
                    if address.startswith("/send"):
                        self.send_state((address, args), key)
                    else:
                        mutated = True
                if mutated:
                    self.mark_dirty()
            finally:
                self.batch_end.emit()

    def _client_text(self):
        n = len(self.clients)
        port = self.sock.localPort() if self.sock else 0
        return f"listening on UDP {port} · {n} controller{'s' if n != 1 else ''}"

    def set_target(self, host, port):
        """Also send state and levels to host:port (empty host: only to the controllers). An
        address is used at once. A name is looked up on a single serialized background worker,
        so a slow name server can't freeze the window or spawn unbounded threads; until the
        answer is in, a new name gets nothing and an unchanged one keeps its address."""
        host = (host or "").strip()
        changed, self._wanted = (host, port) != self._wanted, (host, port)
        target = resolve_target(host, port, lookup=False)
        if target is None and host:
            with self._lookup_lock:
                self._lookup_pending = (host, port)
                start_worker = not self._lookup_active
                if start_worker:
                    self._lookup_active = True
            if start_worker:
                threading.Thread(target=self._lookup_worker, name="ofm-lookup",
                                 daemon=True).start()
            if changed:
                self._use_target(None, None)
        else:
            with self._lookup_lock:
                self._lookup_pending = None
            self._use_target(target, None)

    def _lookup_worker(self):
        while True:
            with self._lookup_lock:
                req = self._lookup_pending
                self._lookup_pending = None
                if req is None:
                    self._lookup_active = False
                    return
            host, port = req
            target = resolve_target(host, port)
            try:
                self._looked_up.emit(host, port, target)
            except RuntimeError:
                with self._lookup_lock:
                    self._lookup_pending = None
                    self._lookup_active = False
                return

    def _lookup_done(self, host, port, target):
        if (host, port) == self._wanted:   # not the answer to an older question
            self._use_target(target, None if target else host)

    def _use_target(self, target, error):
        self.target_error = error
        if target != self.target:
            self.target = target
            self.sent = {}                 # the new target gets the whole state next
            self.mark_dirty()
        if self.sock is not None and self.status != "off":
            self._set_status(self._client_text())

    def _targets(self):
        """Everyone to send to: the live controllers and the Send to host."""
        targets = self._live_clients()
        if self.target is not None and self.target not in targets:
            targets.append(self.target)
        return targets

    def _live_clients(self):
        now = time.monotonic()
        gone = [k for k, t in self.clients.items() if now - t > CLIENT_TIMEOUT_S]
        for k in gone:
            del self.clients[k]
            self._sendall_at.pop(k, None)
        if gone:
            self._set_status(self._client_text())
        return list(self.clients)

    def _send(self, packets, clients):
        if self.sock is None:
            return
        for host, port in clients:
            addr = QHostAddress(host)
            for p in packets:
                self.sock.writeDatagram(p, addr, port)

    # state sync
    def send_state(self, request, client):
        """Answer a /sendall, /sendstate, /sendsubmix or /sendchan request from one client.
        Full /sendall dumps are rate-limited per client to at most once per SENDALL_MIN_INTERVAL_S."""
        address, _args = request
        if address == "/sendall":
            now = time.monotonic()
            last = self._sendall_at.get(client)
            if last is not None and now - last < SENDALL_MIN_INTERVAL_S:
                return False
            self._sendall_at[client] = now
        values = osc_remote.select(self.snapshot(), request)
        self._send(osc_remote.encode_bundles(osc_remote.messages(values)), [client])
        return True

    def publish(self, force=False):
        """Send what changed since the last call to every connected controller. With nobody to
        tell or no state changes since the last publish, snapshot() is skipped."""
        targets = self._targets()
        if not targets:
            return
        ver = self._state_version() if self._state_version is not None else None
        if (not force and self._published_rev == self._dirty_rev
                and (self._state_version is None or ver == self._published_version)):
            return
        snap = self.snapshot()
        self._published_rev = self._dirty_rev
        self._published_version = ver
        diff = osc_remote.changes(self.sent, snap)
        self.sent = snap
        if diff:
            self._send(osc_remote.encode_bundles(osc_remote.messages(diff)), targets)

    def wants_levels(self):
        """True while peak levels go out to someone: the window keeps reading the meters for
        that, shown or not."""
        return self.sock is not None and self.levels_on and bool(self.clients or self.target)

    def add_peaks(self, kind, channels, peaks):
        """Linear peaks read from the engine; the highest per channel is kept until sent."""
        if not self.wants_levels():
            return
        seg = osc_remote.LEVEL_SEGS[kind]
        for c in channels:
            a = f"/level/{seg}/{c}"
            db = osc_remote.level_db(peaks[c])
            if db > self._levels.get(a, osc_remote.LEVEL_FLOOR_DB - 1):
                self._levels[a] = db

    def _send_levels(self):
        if not self.levels_on:
            return
        targets = self._targets()
        out = {}
        for a, db in self._levels.items():
            if abs(db - self._levels_sent.get(a, 1e9)) >= LEVEL_STEP_DB:
                out[a] = round(db, 1)
                self._levels_sent[a] = db
        self._levels.clear()
        if out and targets:
            self._send(osc_remote.encode_bundles(osc_remote.messages(out)), targets)


class RemotePanel(Section):
    """Sidebar section: switch the remote on, its port, levels and the tray
    icon. Emits changed() after editing st["remote"], tray_changed() after saving the Tray icon
    setting."""
    changed = Signal()
    tray_changed = Signal()

    def __init__(self, st, dev, parent=None):
        super().__init__("NETWORK REMOTE", parent)
        self.st = st
        self.dev = dev
        r = remote_settings(st)
        g = QGridLayout(self)
        self.enabled = QCheckBox("Allow OSC control")
        self.enabled.setToolTip("Speaks TotalMix FX's Global OSC, so TotalMix remotes (Q-SYS, "
                                "Companion, Stream Deck, TouchOSC) work. Anyone on the network "
                                "can change the mix while this is on.")
        self.enabled.setChecked(r["enabled"])
        self.enabled.toggled.connect(self._edit)
        g.addWidget(self.enabled, 0, 0, 1, 2)
        g.addWidget(key_label("UDP port"), 1, 0)
        self.port = ClickOnlySpinBox()
        self.port.setRange(osc_remote.PORTS["port"][0], osc_remote.PORTS["port"][-1])
        self.port.setValue(r["port"])
        self.port.editingFinished.connect(self._edit)
        g.addWidget(self.port, 1, 1)
        g.addWidget(key_label("Send to"), 2, 0)
        self.host = QLineEdit(r["host"])
        self.host.setPlaceholderText("controllers only")
        self.host.setToolTip("Replies always go back to where a controller sends from. A "
                             "controller that listens on a port of its own (TouchOSC, TotalMix's "
                             "Port outgoing) also gets everything at this host and port.")
        self.host.editingFinished.connect(self._edit)
        g.addWidget(self.host, 2, 1)
        g.addWidget(key_label("Port out"), 3, 0)
        self.out_port = ClickOnlySpinBox()
        self.out_port.setRange(osc_remote.PORTS["out_port"][0], osc_remote.PORTS["out_port"][-1])
        self.out_port.setValue(r["out_port"])
        self.out_port.editingFinished.connect(self._edit)
        g.addWidget(self.out_port, 3, 1)
        g.addWidget(key_label("Status"), 4, 0)
        self.status = QLabel()
        self.status.setWordWrap(True)
        g.addWidget(self.status, 4, 1)
        self.levels = QCheckBox("Send peak levels")
        self.levels.setChecked(r["levels"])
        self.levels.toggled.connect(self._edit)
        g.addWidget(self.levels, 5, 0, 1, 2)
        self.bind_all = QCheckBox("Listen on all interfaces (0.0.0.0)")
        self.bind_all.setToolTip("Off: accept OSC only from this computer (127.0.0.1). "
                                 "On: accept OSC from other devices on the network (0.0.0.0).")
        self.bind_all.setChecked(r["bind_host"] == "0.0.0.0")
        self.bind_all.toggled.connect(self._edit)
        g.addWidget(self.bind_all, 6, 0, 1, 2)
        # the main window moves this row to the View tab's Window section
        self.tray_label = key_label("Tray icon")
        g.addWidget(self.tray_label, 7, 0)
        self.tray_mode = WideList()
        for value, text in tray.MODES:
            self.tray_mode.addItem(text, value)
        self.tray_mode.setCurrentIndex(self.tray_mode.findData(tray.mode(load_ui().get("tray"))))
        self.tray_mode.setToolTip("When Openface Mixer has an icon in the system tray. While it "
                                  "is there, closing the window only hides it. Needs a desktop "
                                  "with a system tray.")
        self.tray_mode.activated.connect(self._tray_mode_chosen)
        g.addWidget(self.tray_mode, 7, 1)
        g.setColumnStretch(1, 1)
        self._last_status = ("off", None)
        self.set_status("off")

    def _edit(self, *_):
        r = remote_settings(self.st)
        r["enabled"] = self.enabled.isChecked()
        r["port"] = self.port.value()
        r["host"] = self.host.text().strip()
        r["out_port"] = self.out_port.value()
        r["levels"] = self.levels.isChecked()
        r["bind_host"] = "0.0.0.0" if self.bind_all.isChecked() else osc_remote.DEFAULT_BIND_HOST
        self.changed.emit()

    def _tray_mode_chosen(self, i):
        save_ui(tray=self.tray_mode.itemData(i))
        self.tray_changed.emit()

    def refresh_theme(self):
        self.set_status(*self._last_status)
        self.update()

    def set_status(self, s, target_error=None):
        self._last_status = (s, target_error)
        if target_error:
            self.status.setText(light(theme.RED.name(), "Unknown host"))
            self.status.setToolTip(f"{s}; Send to host “{target_error}” could not be resolved")
        elif s.startswith("error"):
            self.status.setText(light(theme.RED.name(), "Error"))
            self.status.setToolTip(s)
        elif s == "off":
            self.status.setText(light(theme.MUTED, "Off"))
            self.status.setToolTip("")
        else:
            self.status.setText(light(theme.CYAN.name(),
                                      s.replace("listening on UDP ", "Listening · ", 1)))
            self.status.setToolTip(s)
