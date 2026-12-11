import unittest
from heartbeat import HeartbeatMonitor
from load_balancer import LoadBalancer


class HeartbeatTests(unittest.TestCase):
    def test_boundary_and_once(self):
        m = HeartbeatMonitor(3)
        m.heartbeat('a', 0)
        self.assertEqual(m.advance(2), ())
        self.assertEqual(m.health('a'), 'healthy')
        self.assertEqual(m.advance(3), ('a',))
        self.assertEqual(m.advance(9), ())
        self.assertEqual(m.health('a'), 'disconnected')

    def test_refresh_and_recovery(self):
        m = HeartbeatMonitor(3)
        m.heartbeat('a', 0)
        m.heartbeat('a', 2)
        self.assertEqual(m.advance(4), ())
        self.assertEqual(m.heartbeat('a', 5), ('a',))
        self.assertEqual(m.health('a'), 'healthy')
        self.assertEqual(m.advance(8), ('a',))
        m.forget('a')
        self.assertEqual(m.health('a'), 'unknown')

    def test_validation_atomic(self):
        for timeout in (0, -1, True, 1.5):
            with self.assertRaises(ValueError):
                HeartbeatMonitor(timeout)
        m = HeartbeatMonitor(2)
        m.heartbeat('a', 1)
        for client, tick in (('', 8), ('a', 0), ('a', True)):
            with self.assertRaises(ValueError):
                m.heartbeat(client, tick)
        self.assertEqual(m.now, 1)
        self.assertEqual(m.health('a'), 'healthy')

    def test_dispatch_integration(self):
        pool = LoadBalancer(4)
        m = HeartbeatMonitor(3)
        for client in ('alice', 'bob'):
            worker = pool.submit(client, b'heartbeat')
            sender, payload = pool.take(worker)
            self.assertEqual(payload, b'heartbeat')
            m.heartbeat(sender, 0)
        m.heartbeat('bob', 2)
        self.assertEqual(m.advance(3), ('alice',))
        self.assertEqual(m.health('bob'), 'healthy')
        self.assertEqual(m.advance(5), ('bob',))
