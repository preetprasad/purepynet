import unittest
from fault_injection import FaultInjector
from heartbeat import HeartbeatMonitor
from load_balancer import LoadBalancer
from checkpoint import snapshot, restore
from protocol_utils import crc32


class FaultTests(unittest.TestCase):
    def test_boundaries(self):
        for rate, expected in [('drop', 'dropped'), ('disconnect', 'disconnected')]:
            f = FaultInjector(1, **{rate: 1000000})
            self.assertEqual(f.deliver('a', b'x'), (expected, None))
        f = FaultInjector(1)
        self.assertEqual(f.deliver('a', b'\x00\xff'), ('delivered', b'\x00\xff'))
        self.assertEqual(FaultInjector(1, corrupt=1000000).deliver('a', b''), ('delivered', b''))

    def test_corruption_crc(self):
        payload = b'\x00\xffhello'
        status, damaged = FaultInjector(42, corrupt=1000000).deliver('a', payload)
        self.assertEqual(status, 'corrupted')
        self.assertEqual(sum(bin(a ^ b).count('1') for a,b in zip(payload, damaged)), 1)
        self.assertNotEqual(crc32(payload), crc32(damaged))

    def test_reproducibility_and_atomic_validation(self):
        a, b = [FaultInjector(42, drop=200000, corrupt=300000) for _ in range(2)]
        with self.assertRaises(ValueError):
            a.deliver('a', 'bad')
        with self.assertRaises(ValueError):
            FaultInjector(1, drop=900000, corrupt=200000)
        outcomes = [a.deliver('a', b'hello') for _ in range(100)]
        self.assertEqual(outcomes, [b.deliver('a', b'hello') for _ in range(100)])
        self.assertEqual(set(x[0] for x in outcomes), {'delivered', 'dropped', 'corrupted'})
        self.assertEqual(sum(a.counts().values()), 100)

    def test_disconnect_heartbeat_checkpoint(self):
        f = FaultInjector(42, disconnect=1000000)
        monitor, pool = HeartbeatMonitor(3), LoadBalancer(2)
        monitor.heartbeat('a', 0)
        pool.submit('a', b'pending')
        self.assertEqual(f.deliver('a', b'heartbeat'), ('disconnected', None))
        self.assertEqual(f.deliver('a', b'heartbeat'), ('offline', None))
        self.assertEqual(monitor.advance(3), ('a',))
        pool, monitor = restore(snapshot(pool, monitor))
        self.assertEqual(pool.take(pool.handler('a')), ('a', b'pending'))
        self.assertEqual(monitor.health('a'), 'disconnected')
        f.reconnect('a')
        self.assertEqual(f.deliver('a', b'x')[0], 'disconnected')
        monitor.heartbeat('a', 4)
        self.assertEqual(monitor.health('a'), 'healthy')
