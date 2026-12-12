import unittest
from adaptive_routing import AdaptiveRouting
from routing import Route, NoRoute, TTLExpired
from ipv4 import IPv4Packet


class AdaptiveTests(unittest.TestCase):
    def setUp(self):
        self.a = Route('192.0.2.0/24', 'a')
        self.b = Route('192.0.2.0/24', 'b')
        self.default = Route('0.0.0.0/0', 'default')
        self.table = AdaptiveRouting([self.a, self.b, self.default])
        self.raw = IPv4Packet('198.51.100.1', '192.0.2.1', b'x', ttl=5).encode()

    def test_learning(self):
        self.table.observe(self.a, None)
        self.assertEqual(self.table.lookup('192.0.2.1'), self.b)

    def test_prefix(self):
        self.table.observe(self.a, None)
        self.table.observe(self.b, None)
        self.assertNotIn(self.default, self.table.candidates('192.0.2.1'))

    def test_retry(self):
        out, count, ticks = self.table.deliver(self.raw, lambda p: 10 if p.interface == 'b' else None)
        self.assertEqual((out.interface, count), ('b', 2))
        self.assertEqual(IPv4Packet.decode(out.packet).ttl, 4)
        self.assertGreater(ticks, 10)

    def test_bounded(self):
        for _ in range(100):
            self.table.observe(self.a, None)
        self.assertEqual(self.table.retry_delay(self.a), 1000)
        self.assertEqual(self.table.failures[self.a], 6)
        self.table.observe(self.a, 1)
        self.assertEqual(self.table.failures[self.a], 0)

    def test_validation(self):
        for x in (0, -1, 1001, True):
            with self.assertRaises(ValueError):
                self.table.observe(self.a, x)
        with self.assertRaises(ValueError):
            self.table.deliver(self.raw, lambda p: 1, 0)

    def test_failure(self):
        self.assertEqual(self.table.deliver(self.raw, lambda p: None, 1)[:2], (None, 1))

    def test_no_route(self):
        with self.assertRaises(NoRoute):
            AdaptiveRouting([]).deliver(self.raw, lambda p: 1)

    def test_ttl(self):
        raw = IPv4Packet('198.51.100.1', '192.0.2.1', b'x', ttl=1).encode()
        with self.assertRaises(TTLExpired):
            self.table.deliver(raw, lambda p: self.fail('unexpected attempt'))
