import unittest
from dataclasses import replace
from udp6 import Datagram, encapsulate, decapsulate, pseudo_header, MAX_PAYLOAD
from ipv6 import IPv6Packet
from ndp import NDHost
from topology import Topology
from learning_switch import LearningSwitch

A, B = '2001:db8::1', '2001:db8::2'


class UDP6Tests(unittest.TestCase):
    def test_pseudo_header(self):
        self.assertEqual(pseudo_header(A, B, 9).hex(),
                         '20010db800000000000000000000000120010db80000000000000000000000020000000900000011')

    def test_wire_vector(self):
        self.assertEqual(Datagram(1234, 5678, b'hello').encode(A, B).hex(), '04d2162e000d458d68656c6c6f')

    def test_round_trip(self):
        for data in (b'', b'x', b'xy', b'x' * MAX_PAYLOAD):
            d = Datagram(0, 65535, data)
            self.assertEqual(decapsulate(IPv6Packet.decode(encapsulate(d, A, B).encode())), d)

    def test_zero_checksum(self):
        raw = Datagram(1, 2, b'x').encode(A, B)
        with self.assertRaises(ValueError):
            Datagram.decode(raw[:6] + b'\0\0' + raw[8:], A, B)

    def test_computed_zero(self):
        raw = Datagram(1, 2, b'\0\0').encode(A, B)
        d = Datagram(1, 2, raw[6:8])
        self.assertEqual(d.encode(A, B)[6:8], b'\xff\xff')
        self.assertEqual(Datagram.decode(d.encode(A, B), A, B), d)

    def test_corruption(self):
        p = encapsulate(Datagram(1, 2, b'abc'), A, B)
        for bad in (replace(p, source=B), replace(p, destination=A), replace(p, next_header=58),
                    replace(p, payload=p.payload[:-1]), replace(p, payload=p.payload+b'x'),
                    replace(p, payload=p.payload[:-1]+b'd')):
            with self.assertRaises(ValueError):
                decapsulate(bad)

    def test_bounds(self):
        for d in (Datagram(-1, 2), Datagram(1, 65536), Datagram(True, 2),
                  Datagram(1, 2, b'x'*(MAX_PAYLOAD+1)), Datagram(1, 2, 'x')):
            with self.assertRaises(ValueError):
                d.encode(A, B)

    def test_ndp_delivery(self):
        net = Topology(); got = []
        a = NDHost(net, 'a', 'sw', A, bytes.fromhex('020000000001'), lambda p: None)
        b = NDHost(net, 'b', 'sw', B, bytes.fromhex('020000000002'), lambda p: got.append(decapsulate(p)))
        LearningSwitch(net, 'sw', ('a', 'b'))
        for h in ('a', 'b'):
            net.connect(h, 'sw', bandwidth=1024)
        d = Datagram(1234, 5678, b'hello')
        self.assertTrue(a.send(encapsulate(d, A, B)))
        net.sim.run()
        self.assertEqual(got, [d]); self.assertEqual(a.cache(), {B: b.mac})
