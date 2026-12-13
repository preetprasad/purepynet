import unittest
from dataclasses import replace
from pmtu import PathMTU, packet_too_big, demo

class PMTUTest(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.path = PathMTU('2001:db8::1', lambda: self.now, lifetime=10)
        self.dst = '2001:db8::2'
        self.packet = self.path.udp(self.dst, 1, 2, b'x'*1400)
        self.feedback = packet_too_big('2001:db8::ff', self.packet, 1280)

    def test_feedback(self):
        self.assertTrue(self.path.feedback(self.feedback))
        self.assertEqual(self.path.mtu(self.dst), 1280)
        self.assertFalse(self.path.feedback(self.feedback))
        self.assertEqual(self.path.mtu('2001:db8::3'), 1500)

    def test_size(self):
        self.path.feedback(self.feedback)
        self.assertEqual(len(self.path.udp(self.dst,1,2,b'x'*1232).encode()),1280)
        with self.assertRaises(ValueError):
            self.path.udp(self.dst,1,2,b'x'*1233)

    def test_expiry(self):
        self.path.feedback(self.feedback)
        self.now = 10
        self.assertEqual(self.path.mtu(self.dst),1500)
        self.assertFalse(self.path.feedback(self.feedback))

    def test_corruption(self):
        self.assertFalse(self.path.feedback(replace(self.feedback,payload=self.feedback.payload[:-1]+b'z')))

    def test_unmatched(self):
        self.assertFalse(self.path.feedback(packet_too_big('2001:db8::ff',replace(self.packet,payload=b'z'*1408),1280)))

    def test_wire(self):
        self.assertEqual(len(self.feedback.encode()),1280)
        self.assertEqual(self.feedback.payload[:2],b'\x02\x00')
        self.assertEqual(int.from_bytes(self.feedback.payload[4:8],'big'),1280)

    def test_no_increase(self):
        self.path.feedback(self.feedback)
        self.assertFalse(self.path.feedback(packet_too_big('2001:db8::ff',self.packet,1400)))

    def test_simulation(self):
        self.assertEqual(demo(),(1280,[1232]))
