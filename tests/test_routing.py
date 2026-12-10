import unittest
from ipaddress import IPv4Address
from ipv4 import IPv4Packet, checksum
from routing import Route, RoutingTable, forward, TTLExpired, NoRoute
from protocol_utils import encode_frame, FrameReader
import socket


class RoutingTests(unittest.TestCase):
    def setUp(self):
        self.table = RoutingTable([Route('0.0.0.0/0', 'default'), Route('198.51.100.0/24', 'lan'), Route('198.51.100.7/32', 'host', '192.0.2.1', 100)])

    def packet(self, ttl=64):
        return IPv4Packet('192.0.2.2', '198.51.100.7', b'\x00~}', ttl, 253, 123)

    def test_longest_prefix(self):
        self.assertEqual(self.table.lookup('198.51.100.7').interface, 'host')
        self.assertEqual(self.table.lookup('198.51.100.8').interface, 'lan')
        self.assertEqual(self.table.lookup('203.0.113.1').interface, 'default')

    def test_metric_and_tie(self):
        table = RoutingTable([Route('0.0.0.0/0','a',metric=5), Route('0.0.0.0/0','b',metric=1), Route('0.0.0.0/0','c',metric=1)])
        self.assertEqual(table.lookup('1.2.3.4').interface,'b')

    def test_forward_checksum(self):
        raw = self.packet().encode(); result = forward(raw,self.table)
        self.assertEqual(result.next_hop, IPv4Address('192.0.2.1'))
        self.assertEqual(result.interface,'host')
        self.assertEqual(IPv4Packet.decode(result.packet),self.packet(63))
        self.assertEqual(checksum(result.packet[:20]),0)
        self.assertNotEqual(raw[10:12],result.packet[10:12])

    def test_direct(self):
        result = forward(self.packet().encode(),RoutingTable([Route('198.51.100.0/24','lan')]))
        self.assertEqual(result.next_hop,IPv4Address('198.51.100.7'))

    def test_expired(self):
        with self.assertRaises(TTLExpired): forward(self.packet(1).encode(),self.table)

    def test_no_route(self):
        with self.assertRaises(NoRoute): forward(self.packet().encode(),RoutingTable())

    def test_invalid_ingress(self):
        raw = bytearray(self.packet().encode()); raw[8] ^= 1
        with self.assertRaises(ValueError): forward(raw,self.table)

    def test_multiple_hops(self):
        raw = forward(self.packet(2).encode(),self.table).packet
        self.assertEqual(IPv4Packet.decode(raw).ttl,1)
        with self.assertRaises(TTLExpired): forward(raw,self.table)

    def test_route_validation(self):
        for args in [('::/0','x'),('192.0.2.1/24','x'),('0.0.0.0/0',''),('0.0.0.0/0','x',None,-1)]:
            with self.assertRaises(ValueError): Route(*args)

    def test_link_integration(self):
        a,b = socket.socketpair()
        with a,b:
            a.sendall(encode_frame(self.packet().encode(),binary=True))
            ingress = FrameReader(b,binary=True).read_frame()
            result = forward(ingress.payload,self.table)
            b.sendall(encode_frame(result.packet,binary=True))
            egress = FrameReader(a,binary=True).read_frame()
            self.assertEqual(IPv4Packet.decode(egress.payload),self.packet(63))
