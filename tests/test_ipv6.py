import unittest
from ipv6 import IPv6Packet, ETHERTYPE
from ethernet import EthernetFrame
from topology import Topology


class IPv6Tests(unittest.TestCase):
    def packet(self, payload=b'abc', **kw):
        return IPv6Packet('2001:0db8::1', '2001:db8::2', payload, **kw)

    def test_golden(self):
        p = self.packet(traffic_class=0xab, flow_label=0xcdef0, next_header=17, hop_limit=32)
        expected = bytes.fromhex('6abcdef00003112020010db800000000000000000000000120010db8000000000000000000000002') + b'abc'
        self.assertEqual(p.encode(), expected)
        self.assertEqual(IPv6Packet.decode(expected), p)

    def test_bounds(self):
        for size in (0, 1, 65535):
            p = self.packet(b'x' * size, hop_limit=0, next_header=255, traffic_class=255, flow_label=0xfffff)
            self.assertEqual(IPv6Packet.decode(p.encode()), p)
        with self.assertRaises(ValueError):
            self.packet(b'x' * 65536)

    def test_fields(self):
        for name, value in [('hop_limit', -1), ('next_header', 256), ('traffic_class', True), ('flow_label', 0x100000)]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.packet(**{name: value})

    def test_addresses(self):
        for addr in ('192.0.2.1', 'fe80::1%eth0', 'bad'):
            with self.assertRaises(ValueError):
                IPv6Packet(addr, '::1', b'')
        self.assertEqual(self.packet().source, '2001:db8::1')

    def test_bad_wire(self):
        raw = self.packet().encode()
        for bad in (raw[:39], raw[:-1], raw+b'x', b'\x40'+raw[1:], raw[:4]+b'\0\0'+raw[6:]):
            with self.assertRaises(ValueError):
                IPv6Packet.decode(bad)

    def test_ethernet_padding(self):
        for size in (0, 5, 6, 7, 1460):
            p = self.packet(b'x'*size)
            f = EthernetFrame(b'\x02'*6, b'\x04'*6, ETHERTYPE, p.encode())
            self.assertEqual(IPv6Packet.from_ethernet(EthernetFrame.decode(f.encode())), p)

    def test_ethernet_invalid(self):
        for typ, raw in ((0x800, self.packet().encode()), (ETHERTYPE, self.packet().encode()+b'x'*20), (ETHERTYPE, self.packet(b'x'*20).encode()[:-1])):
            with self.assertRaises(ValueError):
                IPv6Packet.from_ethernet(EthernetFrame(b'\x02'*6, b'\x04'*6, typ, raw))

    def test_topology(self):
        net = Topology()
        received = []
        net.add_node('a', lambda src, raw: None)
        net.add_node('b', lambda src, raw: received.append((net.sim.now, IPv6Packet.from_ethernet(EthernetFrame.decode(raw)))))
        net.connect('a', 'b', bandwidth=512, latency=1)
        p = self.packet()
        net.send('a', 'b', EthernetFrame(b'\x02'*6, b'\x04'*6, ETHERTYPE, p.encode()).encode())
        net.sim.run()
        self.assertEqual(received, [(2, p)])
