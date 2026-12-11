import json
import os
import tempfile
import unittest
from unittest.mock import patch
from checkpoint import snapshot, restore, save, load, MAGIC
from protocol_utils import crc32
from heartbeat import HeartbeatMonitor
from load_balancer import LoadBalancer


class CheckpointTests(unittest.TestCase):
    def setUp(self):
        self.pool = LoadBalancer(4)
        self.monitor = HeartbeatMonitor(3)
        self.pool.submit('alice', b'\x00\xff')
        self.pool.submit('alice', b'next')
        self.monitor.heartbeat('alice', 0)
        self.monitor.heartbeat('bob', 2)
        self.monitor.advance(3)

    def test_roundtrip_and_continuation(self):
        raw = snapshot(self.pool, self.monitor)
        pool, monitor = restore(raw)
        self.assertEqual(snapshot(pool, monitor), raw)
        self.assertEqual(pool.take(pool.handler('alice')), ('alice', b'\x00\xff'))
        self.assertEqual(pool.take(pool.handler('alice')), ('alice', b'next'))
        self.assertEqual(monitor.health('alice'), 'disconnected')
        self.assertEqual(monitor.advance(5), ('bob',))
        monitor.heartbeat('alice', 5)
        self.assertEqual(monitor.health('alice'), 'healthy')
        self.assertEqual(sum(self.pool.pending()), 2)

    def test_corruption(self):
        raw = snapshot(self.pool, self.monitor)
        for bad in (raw[:-1], b'BAD!' + raw[4:], raw[:8]+b'x'+raw[9:]):
            with self.assertRaises(ValueError):
                restore(bad)

    def test_semantic_validation(self):
        raw = snapshot(self.pool, self.monitor)
        state = json.loads(raw[8:])
        state['expired'] = []
        body = json.dumps(state).encode()
        with self.assertRaises(ValueError):
            restore(MAGIC + crc32(body).to_bytes(4, 'big') + body)

    def test_atomic_replacement(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'state')
            save(path, self.pool, self.monitor)
            before = snapshot(*load(path))
            self.pool.submit('bob', b'new')
            with patch('checkpoint.os.replace', side_effect=OSError('failure')):
                with self.assertRaises(OSError):
                    save(path, self.pool, self.monitor)
            self.assertEqual(snapshot(*load(path)), before)
            self.assertEqual(os.listdir(d), ['state'])
            save(path, self.pool, self.monitor)
            self.assertEqual(snapshot(*load(path)), snapshot(self.pool, self.monitor))
