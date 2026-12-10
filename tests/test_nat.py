import unittest
from ipv4 import IPv4Packet, checksum
from nat import NAT, NATError
from routing import Route, RoutingTable, forward
from fragmentation import fragment, Reassembler
from protocol_utils import encode_frame, FrameReader
import socket


class NATTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.nat = NAT('10.0.0.0/24', ['192.0.2.10', '192.0.2.11'], timeout=10, clock=lambda: self.now)

    def packet(self, src='10.0.0.2', dst='198.51.100.1', **kw):
        return IPv4Packet(src, dst, b'hello', **kw).encode()

    def test_roundtrip(self):
        p = IPv4Packet.decode(self.nat.outbound(self.packet()))
        self.assertEqual(p.source, '192.0.2.10')
        self.assertEqual(p.payload, b'hello')
        r = IPv4Packet.decode(self.nat.inbound(self.packet(p.destination, p.source)))
        self.assertEqual(r.destination, '10.0.0.2')

    def test_stable_mapping(self):
        self.nat.outbound(self.packet())
        self.assertEqual(IPv4Packet.decode(self.nat.outbound(self.packet(dst='203.0.113.1'))).source, '192.0.2.10')
        self.assertEqual(len(self.nat.mappings), 1)

    def test_pool_exhaustion(self):
        for i in (2,3): self.nat.outbound(self.packet(src=f'10.0.0.{i}'))
        with self.assertRaises(NATError): self.nat.outbound(self.packet(src='10.0.0.4'))
        self.assertEqual(len(self.nat.mappings), 2)

    def test_expiry_reuse(self):
        self.nat.outbound(self.packet())
        self.now = 10
        with self.assertRaises(NATError): self.nat.inbound(self.packet('198.51.100.1','192.0.2.10'))
        self.assertEqual(IPv4Packet.decode(self.nat.outbound(self.packet(src='10.0.0.3'))).source, '192.0.2.10')

    def test_refresh(self):
        self.nat.outbound(self.packet())
        self.now = 9
        self.nat.inbound(self.packet('198.51.100.1','192.0.2.10'))
        self.now = 18
        self.assertEqual(len(self.nat.mappings), 1)
        self.now = 19
        self.assertEqual(len(self.nat.mappings), 0)

    def test_invalid_direction(self):
        for src,dst in [('198.51.100.1','203.0.113.1'),('10.0.0.2','10.0.0.3'),('10.0.0.2','192.0.2.10')]:
            with self.assertRaises(NATError): self.nat.outbound(self.packet(src,dst))
        with self.assertRaises(NATError): self.nat.inbound(self.packet('10.0.0.2','192.0.2.10'))
        self.assertFalse(self.nat.mappings)

    def test_unknown_inbound(self):
        with self.assertRaises(NATError): self.nat.inbound(self.packet('198.51.100.1','192.0.2.10'))

    def test_checksum_and_fields(self):
        raw = self.nat.outbound(self.packet(ttl=7, identification=123, dont_fragment=True))
        self.assertEqual(checksum(raw[:20]), 0)
        p = IPv4Packet.decode(raw)
        self.assertEqual((p.ttl,p.identification,p.dont_fragment),(7,123,True))

    def test_corruption(self):
        raw = bytearray(self.packet()); raw[8] ^= 1
        with self.assertRaises(ValueError): self.nat.outbound(raw)
        self.assertFalse(self.nat.mappings)

    def test_transport_rejection(self):
        with self.assertRaises(NATError): self.nat.outbound(self.packet(protocol=6))

    def test_fragment_reassembly(self):
        pieces = fragment(IPv4Packet('10.0.0.2','198.51.100.1',b'x'*100),68)
        with self.assertRaises(NATError): self.nat.outbound(pieces[0].encode())
        r = Reassembler()
        for p in reversed(pieces): result = r.push(p.encode())
        self.assertEqual(IPv4Packet.decode(self.nat.outbound(result.encode())).payload,b'x'*100)

    def test_routing_and_frame(self):
        raw = self.nat.outbound(self.packet())
        result = forward(raw, RoutingTable([Route('0.0.0.0/0','wan')]))
        a,b = socket.socketpair()
        with a,b:
            a.sendall(encode_frame(result.packet,binary=True))
            p = IPv4Packet.decode(FrameReader(b,binary=True).read_frame().payload)
        self.assertEqual((p.source,p.ttl),('192.0.2.10',63))

    def test_config(self):
        for pool in ([],['192.0.2.1']*2,['10.0.0.1']):
            with self.assertRaises(ValueError): NAT('10.0.0.0/24',pool)
        with self.assertRaises(ValueError): NAT('10.0.0.0/24',['192.0.2.1'],timeout=float('nan'))
