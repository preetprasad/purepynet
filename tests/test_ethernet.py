import unittest
import zlib
from ethernet import EthernetFrame, mac_bytes, fcs
from topology import Topology


class EthernetTests(unittest.TestCase):
    def frame(self, payload=b'abc', kind=0x0800):
        return EthernetFrame(b'\xff'*6, b'\x02'+b'\0'*5, kind, payload)

    def test_crc_golden(self):
        self.assertEqual(fcs(b'123456789'), bytes.fromhex('2639f4cb'))

    def test_wire_header_and_padding(self):
        raw = self.frame().encode()
        self.assertEqual(len(raw), 64)
        self.assertEqual(raw[:17].hex(), 'ffffffffffff0200000000000800616263')
        self.assertEqual(raw[17:-4], bytes(43))
        self.assertEqual(raw[-4:], zlib.crc32(raw[:-4]).to_bytes(4, 'little'))

    def test_roundtrip_preserves_padding(self):
        for size in (0, 45, 46, 47, 1500):
            raw = self.frame(bytes(size)).encode()
            self.assertEqual(EthernetFrame.decode(raw).encode(), raw)

    def test_corruption(self):
        raw = self.frame().encode()
        for pos in (0, 14, 59, 63):
            damaged = bytearray(raw)
            damaged[pos] ^= 1
            with self.assertRaises(ValueError):
                EthernetFrame.decode(bytes(damaged))

    def test_length(self):
        for raw in (bytes(63), bytes(1519)):
            with self.assertRaises(ValueError):
                EthernetFrame.decode(raw)
        with self.assertRaises(ValueError):
            self.frame(bytes(1501))

    def test_mac(self):
        self.assertEqual(mac_bytes('01:23:45:67:89:AB'), bytes.fromhex('0123456789ab'))
        for value in ('+1:00:00:00:00:00', '1:00:00:00:00:00', 'gg:00:00:00:00:00'):
            with self.assertRaises(ValueError):
                mac_bytes(value)
        with self.assertRaises(ValueError):
            EthernetFrame(bytes(6), b'\x01'*6, 0x800, b'')

    def test_unsupported_types(self):
        for kind in (1500, 1535, 0x8100, 0x88a8, 65536):
            with self.assertRaises(ValueError):
                self.frame(kind=kind)

    def test_topology_integration(self):
        net = Topology()
        received = []
        net.add_node('a', lambda src, raw: None)
        net.add_node('b', lambda src, raw: received.append((net.sim.now, src, EthernetFrame.decode(raw))))
        net.connect('a', 'b', latency=2, bandwidth=8)
        self.assertTrue(net.send('a', 'b', self.frame().encode()))
        net.sim.run()
        self.assertEqual(received, [(66, 'a', EthernetFrame.decode(self.frame().encode()))])
