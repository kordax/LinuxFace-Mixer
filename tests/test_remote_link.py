"""The Send to host of the network remote: an address is used at once, a name is looked up
without holding up the window. No name server is asked: socket.getaddrinfo is a stand-in."""
import socket
import threading
import time
import unittest
from unittest import mock

try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    QApplication = None

NAMES = {"desk.local": "10.0.0.7"}


@unittest.skipUnless(QApplication, "PySide6 is not installed")
class SendToTest(unittest.TestCase):
    def setUp(self):
        from openface_mixer import remote_link
        self.qt = QApplication.instance() or QApplication(["test"])
        self.answer = threading.Event()         # set: the name server answers
        self.answer.set()
        self.asked_on = []                      # the thread of each question to it
        patch = mock.patch.object(remote_link.socket, "getaddrinfo", self.getaddrinfo)
        patch.start()
        self.addCleanup(patch.stop)
        self.link = remote_link.RemoteLink(dict)
        self.addCleanup(self.link.deleteLater)
        self.addCleanup(self.answer.set)        # no lookup is left waiting

    def getaddrinfo(self, host, port, family=0, kind=0, proto=0, flags=0):
        if flags & socket.AI_NUMERICHOST:
            socket.inet_aton(host)              # OSError for anything but an address
            return [(family, kind, 17, "", (host, port))]
        self.asked_on.append(threading.current_thread())
        if not self.answer.wait(5):
            raise socket.gaierror("the test never let the name server answer")
        if host not in NAMES:
            raise socket.gaierror(socket.EAI_NONAME, "Name or service not known")
        return [(family, kind, 17, "", (NAMES[host], port))]

    def wait(self, done):
        end = time.monotonic() + 5
        while not done() and time.monotonic() < end:
            self.qt.processEvents()
            time.sleep(0.001)
        self.assertTrue(done())

    def lookups_over(self):
        for t in self.asked_on:
            t.join(5)
        self.qt.processEvents()

    def test_an_address_is_used_at_once(self):
        self.link.sent = {"/1/volume1": 0.5}
        self.link.set_target(" 192.168.1.20 ", 9001)
        self.assertEqual(self.link.target, ("192.168.1.20", 9001))
        self.assertEqual(self.link.sent, {})    # the new target is told everything
        self.assertEqual(self.asked_on, [])
        self.link.set_target("", 9001)
        self.assertIsNone(self.link.target)
        self.assertIsNone(self.link.target_error)

    def test_a_slow_name_server_does_not_hold_up_the_caller(self):
        self.answer.clear()
        self.link.set_target("desk.local", 9001)        # returns although nothing answers
        self.assertIsNone(self.link.target)
        self.assertIsNone(self.link.target_error)
        self.wait(lambda: self.asked_on)
        self.assertIsNot(self.asked_on[0], threading.main_thread())
        self.answer.set()
        self.wait(lambda: self.link.target is not None)
        self.assertEqual(self.link.target, ("10.0.0.7", 9001))

    def test_an_unknown_name_is_reported(self):
        self.link.set_target("nowhere.local", 9001)
        self.wait(lambda: self.link.target_error is not None)
        self.assertEqual(self.link.target_error, "nowhere.local")
        self.assertIsNone(self.link.target)
        self.link.set_target("10.0.0.9", 9001)
        self.assertIsNone(self.link.target_error)

    def test_an_answer_that_comes_after_the_host_was_changed_is_ignored(self):
        self.answer.clear()
        self.link.set_target("desk.local", 9001)
        self.wait(lambda: self.asked_on)
        self.link.set_target("10.0.0.9", 9001)
        self.answer.set()
        self.lookups_over()
        self.assertEqual(self.link.target, ("10.0.0.9", 9001))
        self.assertIsNone(self.link.target_error)

    def test_the_same_name_again_keeps_its_address_while_it_is_looked_up(self):
        self.link.set_target("desk.local", 9001)
        self.wait(lambda: self.link.target is not None)
        self.link.sent = {"/1/volume1": 0.5}
        self.answer.clear()
        self.link.set_target("desk.local", 9001)        # the settings were applied again
        self.assertEqual(self.link.target, ("10.0.0.7", 9001))
        self.answer.set()
        self.lookups_over()
        self.assertEqual(self.link.target, ("10.0.0.7", 9001))
        self.assertEqual(self.link.sent, {"/1/volume1": 0.5})     # nothing is sent twice

    def test_burst_of_lookups_uses_single_serialized_worker(self):
        self.answer.clear()
        self.link.set_target("a.local", 9001)
        self.wait(lambda: len(self.asked_on) == 1)
        self.link.set_target("b.local", 9001)
        self.link.set_target("c.local", 9001)
        self.link.set_target("desk.local", 9001)
        self.answer.set()
        self.wait(lambda: self.link.target == ("10.0.0.7", 9001))
        self.lookups_over()
        # All lookups ran on a single worker thread and skipped stale intermediate names
        self.assertEqual(len(set(self.asked_on)), 1)
        self.assertEqual(len(self.asked_on), 2)


@unittest.skipUnless(QApplication, "PySide6 is not installed")
class RemoteLinkHardeningTest(unittest.TestCase):
    def setUp(self):
        from openface_mixer import osc_remote, remote_link
        self.qt = QApplication.instance() or QApplication(["test"])
        self.osc = osc_remote
        self.rl = remote_link

    def wait(self, done):
        end = time.monotonic() + 3
        while not done() and time.monotonic() < end:
            self.qt.processEvents()
            time.sleep(0.005)
        self.assertTrue(done())

    def test_dirty_tracking_skips_idle_snapshot_rebuild(self):
        calls = [0]
        state = {"/input/0/mute": 0.0}

        def snap():
            calls[0] += 1
            return dict(state)

        link = self.rl.RemoteLink(snap)
        self.addCleanup(link.deleteLater)
        link.target = ("127.0.0.1", 9999)
        link._send = mock.Mock()
        # Initial publish builds snapshot once
        link.publish()
        self.assertEqual(calls[0], 1)
        # Idle publish calls skip rebuilding snapshot
        link.publish()
        link.publish()
        self.assertEqual(calls[0], 1)
        # Marking dirty triggers rebuild and diff send
        state["/input/0/mute"] = 1.0
        link.mark_dirty()
        link.publish()
        self.assertEqual(calls[0], 2)
        self.assertEqual(link._send.call_count, 2)

    def test_state_version_callback_controls_publish(self):
        calls = [0]
        version = [1]

        def snap():
            calls[0] += 1
            return {"/input/0/mute": float(version[0])}

        link = self.rl.RemoteLink(snap, state_version=lambda: version[0])
        self.addCleanup(link.deleteLater)
        link.target = ("127.0.0.1", 9999)
        link._send = mock.Mock()
        link.publish()
        link.publish()
        self.assertEqual(calls[0], 1)
        version[0] = 2
        link.publish()
        self.assertEqual(calls[0], 2)

    def test_bundle_datagram_emits_single_batch_and_all_messages(self):
        link = self.rl.RemoteLink(lambda: {"/status/connection": 1.0})
        self.addCleanup(link.stop)
        self.addCleanup(link.deleteLater)
        self.assertTrue(link.start(0, bind_host="127.0.0.1"))
        self.assertEqual(link.bind_host, "127.0.0.1")
        port = link.sock.localPort()
        events = []
        link.batch_begin.connect(lambda: events.append("begin"))
        link.received.connect(lambda addr, args: events.append((addr, args)))
        link.batch_end.connect(lambda: events.append("end"))
        msgs = [self.osc.encode_message(f"/mix/in/{i}/0/faderlin", 0.5) for i in range(32)]
        packet = self.osc.encode_bundles(msgs, max_size=65000)[0]
        sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.addCleanup(sender.close)
        sender.sendto(packet, ("127.0.0.1", port))
        self.wait(lambda: events and events[-1] == "end")
        self.assertEqual(events[0], "begin")
        self.assertEqual(events[-1], "end")
        self.assertEqual(len(events), 34)

    def test_clients_capped_at_16_with_lru_eviction(self):
        link = self.rl.RemoteLink(dict)
        self.addCleanup(link.deleteLater)
        for i in range(16):
            link._touch_client(("10.0.0.1", 5000 + i))
        self.assertEqual(len(link.clients), 16)
        # Touch client 0 so it becomes most recently used; client 1 is now oldest
        link._touch_client(("10.0.0.1", 5000))
        link._touch_client(("10.0.0.1", 5016))
        self.assertEqual(len(link.clients), 16)
        self.assertIn(("10.0.0.1", 5000), link.clients)
        self.assertNotIn(("10.0.0.1", 5001), link.clients)
        self.assertIn(("10.0.0.1", 5016), link.clients)

    def test_sendall_rate_limited_per_client(self):
        link = self.rl.RemoteLink(lambda: {"/status/connection": 1.0})
        self.addCleanup(link.deleteLater)
        link._send = mock.Mock()
        c1, c2 = ("127.0.0.1", 7001), ("127.0.0.1", 7002)
        with mock.patch.object(self.rl.time, "monotonic", side_effect=[10.0, 10.2, 10.3, 11.1]):
            self.assertTrue(link.send_state(("/sendall", []), c1))
            self.assertFalse(link.send_state(("/sendall", []), c1))
            self.assertTrue(link.send_state(("/sendall", []), c2))
            self.assertTrue(link.send_state(("/sendall", []), c1))
        self.assertEqual(link._send.call_count, 3)

    def test_failed_bind_deletes_socket(self):
        link = self.rl.RemoteLink(dict)
        self.addCleanup(link.deleteLater)
        fake_sock = mock.Mock()
        fake_sock.bind.return_value = False
        fake_sock.errorString.return_value = "Address in use"
        with mock.patch.object(self.rl, "QUdpSocket", return_value=fake_sock):
            self.assertFalse(link.start(7001, bind_host="127.0.0.1"))
        fake_sock.deleteLater.assert_called_once()
        self.assertIsNone(link.sock)
        self.assertIn("error", link.status)


if __name__ == "__main__":
    unittest.main()
