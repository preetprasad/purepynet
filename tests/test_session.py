import unittest
from session import (Message, MessageReader, Op, SessionManager, SessionEndpoint,
                     ZERO_ID, MESSAGE_SIZE)
from tcp import Connection


class Clock:
    now = 0
    def __call__(self):
        return self.now


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.manager = SessionManager(timeout=10, capacity=2, clock=self.clock)
        self.owner = object()

    def open(self, owner=None):
        return self.manager.handle(self.owner if owner is None else owner, Message(Op.OPEN))

    def test_wire_format(self):
        sid = bytes(range(16))
        raw = bytes([3]) + sid
        self.assertEqual(Message(Op.KEEPALIVE, sid).encode(), raw)
        self.assertEqual(Message.decode(raw), Message(Op.KEEPALIVE, sid))
        self.assertEqual(MESSAGE_SIZE, 17)

    def test_malformed_messages(self):
        for raw in (b'', bytes([255])+ZERO_ID, bytes([3])+ZERO_ID, bytes([1])+b'x'*16):
            with self.assertRaises(ValueError):
                Message.decode(raw)
        with self.assertRaises(ValueError):
            Message(Op.CLOSE, b'x').encode()

    def test_stream_fragmentation_coalescing(self):
        reader = MessageReader()
        msgs = [Message(Op.OPEN), Message(Op.KEEPALIVE, b'x'*16)]
        raw = b''.join(m.encode() for m in msgs)
        self.assertEqual(reader.feed(raw[:1]), [])
        self.assertEqual(reader.feed(raw[1:]), msgs)
        reader.finish()

    def test_truncation_and_poison(self):
        reader = MessageReader()
        reader.feed(b'\x01')
        with self.assertRaises(ValueError):
            reader.finish()
        with self.assertRaises(ValueError):
            reader.feed(Message(Op.OPEN).encode())

    def test_lifecycle_unique_ids(self):
        a, b = self.open(), self.open()
        self.assertEqual(a.op, Op.OPENED)
        self.assertNotEqual(a.session_id, b.session_id)
        self.assertEqual(self.manager.active_count, 2)
        self.assertEqual(self.manager.handle(self.owner, Message(Op.CLOSE, a.session_id)).op, Op.CLOSED)
        self.assertEqual(self.manager.handle(self.owner, Message(Op.KEEPALIVE, a.session_id)).op, Op.UNKNOWN)
        self.assertEqual(self.manager.active_count, 1)

    def test_idle_timeout_boundary_and_refresh(self):
        sid = self.open().session_id
        self.clock.now = 9
        self.assertEqual(self.manager.handle(self.owner, Message(Op.KEEPALIVE, sid)).op, Op.ALIVE)
        self.clock.now = 18
        self.assertEqual(self.manager.active_count, 1)
        self.clock.now = 19
        self.assertEqual(self.manager.expire(), (sid,))
        self.assertEqual(self.manager.handle(self.owner, Message(Op.KEEPALIVE, sid)).op, Op.UNKNOWN)

    def test_owner_isolation_does_not_refresh(self):
        sid = self.open().session_id
        self.clock.now = 9
        for op in (Op.KEEPALIVE, Op.CLOSE):
            self.assertEqual(self.manager.handle(object(), Message(op, sid)).op, Op.UNKNOWN)
        self.clock.now = 10
        self.assertEqual(self.manager.active_count, 0)

    def test_capacity_and_expiry(self):
        self.open(); self.open()
        self.assertEqual(self.open(), Message(Op.FULL))
        self.clock.now = 10
        self.assertEqual(self.open().op, Op.OPENED)
        self.assertEqual(self.manager.active_count, 1)

    def test_collision_retry(self):
        ids = iter([ZERO_ID, b'a'*16, b'a'*16, b'b'*16])
        manager = SessionManager(id_factory=lambda: next(ids))
        self.assertEqual(manager.handle(self.owner, Message(Op.OPEN)).session_id, b'a'*16)
        self.assertEqual(manager.handle(self.owner, Message(Op.OPEN)).session_id, b'b'*16)

    def test_collision_exhaustion_bounded(self):
        manager = SessionManager(id_factory=lambda: ZERO_ID)
        with self.assertRaises(RuntimeError):
            manager.handle(self.owner, Message(Op.OPEN))
        self.assertEqual(manager.active_count, 0)

    def test_disconnect_isolated(self):
        a, b = SessionEndpoint(self.manager), SessionEndpoint(self.manager)
        a.feed(Message(Op.OPEN).encode()); b.feed(Message(Op.OPEN).encode())
        self.assertEqual(a.disconnect(), 1)
        self.assertEqual(a.disconnect(), 0)
        self.assertEqual(self.manager.active_count, 1)
        with self.assertRaises(ValueError):
            a.feed(Message(Op.OPEN).encode())

    def test_bad_endpoint_stream_releases_sessions(self):
        endpoint = SessionEndpoint(self.manager)
        endpoint.feed(Message(Op.OPEN).encode())
        with self.assertRaises(ValueError):
            endpoint.feed(bytes([255])+ZERO_ID)
        self.assertTrue(endpoint.closed)
        self.assertEqual(self.manager.active_count, 0)

    def test_config_clock_and_invalid_request(self):
        for t in (0, -1, float('inf'), float('nan'), True):
            with self.assertRaises(ValueError):
                SessionManager(timeout=t)
        with self.assertRaises(ValueError):
            SessionManager(capacity=0)
        with self.assertRaises(ValueError):
            self.manager.handle(self.owner, Message(Op.FULL))
        self.open()
        self.clock.now = -1
        with self.assertRaises(ValueError):
            self.manager.expire()

    def test_tcp_stream_integration(self):
        a = Connection('192.0.2.2','192.0.2.1',49152,9000,100,flow_control=True)
        b = Connection('192.0.2.1','192.0.2.2',9000,49152,200,passive=True,flow_control=True)
        b.receive(a.receive(b.receive(a.connect())))
        endpoint = SessionEndpoint(self.manager)
        def exchange(request):
            raw = request.encode()
            replies = b''
            for i in range(0, len(raw), 3):
                a.receive(b.receive(a.send_data(raw[i:i+3])))
                replies += endpoint.feed(b.read())
                a.receive(b.window_update())
            b.receive(a.receive(b.send_data(replies)))
            result = Message.decode(a.read())
            b.receive(a.window_update())
            return result
        opened = exchange(Message(Op.OPEN))
        self.assertEqual(opened.op, Op.OPENED)
        self.assertEqual(exchange(Message(Op.KEEPALIVE, opened.session_id)).op, Op.ALIVE)
        self.assertEqual(exchange(Message(Op.CLOSE, opened.session_id)).op, Op.CLOSED)
        self.assertEqual(self.manager.active_count, 0)
        endpoint.disconnect()
        a.receive(b.receive(a.close())); b.receive(a.receive(b.close())); a.expire_time_wait()
        self.assertEqual((a.state,b.state), ('CLOSED','CLOSED'))


if __name__ == '__main__':
    unittest.main()
