import unittest
from anomaly_detection import TrafficMonitor
from fault_injection import FaultInjector
from custom_protocol import wrap, unwrap


class AnomalyTests(unittest.TestCase):
    def trained(self):
        m = TrafficMonitor(window=4, warmup=2)
        for _ in range(2):
            m.observe('a', b'x')
            self.assertFalse(m.tick()['ready'])
        return m

    def test_normal_and_burst(self):
        m = self.trained()
        m.observe('a', b'x')
        self.assertEqual(m.tick()['alerts'], ())
        for _ in range(5):
            m.observe('a', b'x')
        self.assertEqual(m.tick()['alerts'], ('messages', 'bytes', 'peak_source'))

    def test_error_and_size(self):
        m = self.trained()
        m.observe('a', b'large', True)
        self.assertEqual(m.tick()['alerts'], ('bytes', 'errors'))

    def test_no_baseline_poisoning(self):
        m = self.trained()
        for _ in range(10):
            m.observe('a', b'xx')
            self.assertIn('bytes', m.tick()['alerts'])
        m.reset_baseline()
        self.assertFalse(m.tick()['ready'])

    def test_capacity_and_reset(self):
        m = TrafficMonitor(max_sources=1)
        m.observe('a', b'x')
        m.observe('b', b'x')
        self.assertEqual(m.tick()['alerts'], ('source_capacity',))
        self.assertEqual(m.tick()['metrics']['messages'], 0)

    def test_invalid_atomic(self):
        m = self.trained()
        with self.assertRaises(ValueError):
            m.observe('a', b'x', 1)
        self.assertEqual(m.tick()['metrics']['messages'], 0)
        with self.assertRaises(ValueError):
            TrafficMonitor(window=1)

    def test_fault_integration(self):
        m = TrafficMonitor(warmup=2)
        packet = wrap(1, b'h', b'data')
        for _ in range(2):
            unwrap(packet)
            m.observe('a', packet)
            m.tick()
        _, damaged = FaultInjector(42, corrupt=1000000).deliver('a', packet)
        with self.assertRaises(ValueError):
            unwrap(damaged)
        m.observe('a', damaged, True)
        self.assertEqual(m.tick()['alerts'], ('errors',))

    def test_variance(self):
        m = TrafficMonitor(warmup=2, sigma=1)
        for count in (1, 3):
            for _ in range(count):
                m.observe('a', b'x')
            m.tick()
        for _ in range(3):
            m.observe('a', b'x')
        self.assertEqual(m.tick()['alerts'], ())
