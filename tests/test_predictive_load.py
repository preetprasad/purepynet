import unittest
from predictive_load import PredictivePool
from checkpoint import snapshot, restore
from heartbeat import HeartbeatMonitor


class PredictiveLoadTests(unittest.TestCase):
    def test_trend_and_scale(self):
        p = PredictivePool(capacity=2, window=3)
        for count, expected in ((2, (2, 1, 1)), (4, (5, 3, 3)), (6, (6, 3, 3))):
            for _ in range(count):
                w = p.submit('alice', b'x')
                p.pool.take(w)
            self.assertEqual(p.tick(), expected)
        for _ in range(3):
            p.tick()
        self.assertEqual(p.pool.pending(), (0,))

    def test_pending_defers_resize_and_preserves_fifo(self):
        p = PredictivePool(capacity=1, maximum=3)
        for payload in (b'\x00', b'\xff', b'last'):
            p.submit('alice', payload)
        self.assertEqual(p.tick(), (3, 3, 1))
        self.assertEqual([p.pool.take(0)[1] for _ in range(3)], [b'\x00', b'\xff', b'last'])
        self.assertEqual(p.tick(), (2, 2, 2))

    def test_invalid_inputs_and_cap(self):
        for kwargs in ({'window':1}, {'capacity':0}, {'workers':3,'maximum':2}, {'workers':True}):
            with self.assertRaises(ValueError):
                PredictivePool(**kwargs)
        p = PredictivePool(capacity=1, maximum=2)
        with self.assertRaises(ValueError):
            p.submit('alice', 'invalid')
        self.assertEqual(p.tick(), (0,1,1))
        for _ in range(10):
            p.pool.take(p.submit('alice', b'x'))
        self.assertEqual(p.tick(), (15,2,2))

    def test_checkpoint_integration(self):
        p = PredictivePool(capacity=1)
        for _ in range(3):
            p.pool.take(p.submit('alice', b'x'))
        p.tick()
        p.submit('bob', b'\xff')
        monitor = HeartbeatMonitor(3)
        monitor.heartbeat('bob', 1)
        pool, recovered = restore(snapshot(p.pool, monitor))
        self.assertEqual(pool.pending(), p.pool.pending())
        self.assertEqual(pool.take(pool.handler('bob')), ('bob', b'\xff'))
        self.assertEqual(recovered.health('bob'), 'healthy')
