import unittest
from purepycontrol import ControlCodec, ControlServer
from custom_protocol import wrap, unwrap


class ControlTests(unittest.TestCase):
    def setUp(self):
        self.codec = ControlCodec(b'k'*32, b's'*16)
        self.server = ControlServer(self.codec)

    def call(self, seq, **data):
        return self.codec.decode(self.server.handle(self.codec.encode(seq, 0, data)), 1)

    def test_status_config(self):
        self.assertEqual(self.call(0, command='configure', enabled=False), (0, {'ok': True}))
        self.assertFalse(self.call(1, command='status')[1]['enabled'])

    def test_routing(self):
        self.call(0, command='route', network='192.0.2.0/24', interface='eth0')
        self.assertEqual(self.server.table.lookup('192.0.2.1').interface, 'eth0')
        self.call(1, command='route', network='192.0.2.0/24', interface='eth1')
        self.assertEqual(self.server.table.lookup('192.0.2.1').interface, 'eth1')

    def test_replay(self):
        self.call(2, command='status')
        with self.assertRaises(PermissionError):
            self.call(1, command='configure', enabled=False)
        self.assertTrue(self.server.enabled)

    def test_tampering(self):
        wire = self.codec.encode(0, 0, {'command': 'status'})
        layer, header, payload, _ = unwrap(wire)
        with self.assertRaises(PermissionError):
            self.server.handle(wrap(layer, header, bytes([payload[0]^1])+payload[1:]))
        self.assertEqual(self.server.sequence, -1)

    def test_invalid_atomic(self):
        with self.assertRaises(ValueError):
            self.call(0, command='route', network='invalid', interface='eth0')
        self.assertEqual(self.server.table.routes, ())
        self.call(0, command='status')

    def test_wrong_session_direction_key(self):
        for codec, kind in ((ControlCodec(b'x'*32,b's'*16),0), (ControlCodec(b'k'*32,b'x'*16),0), (self.codec,1)):
            with self.assertRaises((ValueError, PermissionError)):
                self.server.handle(codec.encode(0, kind, {'command':'status'}))
