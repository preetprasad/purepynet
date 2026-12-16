import json
import unittest
from distributed_faults import scenario, CUTS, RESTARTS, DELIVERIES
from itertools import product
from replicated_queue import ReplicatedQueue
from structured_trace import Trace


class TraceTests(unittest.TestCase):
    def run_case(self, cut='partial', restart='leader', loss='lost_reply'):
        tr = Trace()
        scenario(cut, restart, loss, trace=tr)
        return json.loads(tr.export())['events']

    def test_correlation_across_failover(self):
        rows = self.run_case()
        key = next(e['request'] for e in rows if e['event'] == 'reply_dropped')
        self.assertTrue(key)
        linked = [e for e in rows if e['request'] == key]
        self.assertEqual({e['layer'] for e in linked},
                         {'queue', 'consensus', 'replica', 'client'})
        self.assertEqual([e['node'] for e in linked if e['event'] == 'take'], [0, 1])
        self.assertIn('cached', [e['event'] for e in linked])
        self.assertEqual(len({e['request'] for e in rows if e['request']}), 5)

    def test_pending_then_commit(self):
        rows = self.run_case('isolated', 'none', 'normal')
        key = next(e['request'] for e in rows if e['event'] == 'unconfirmed')
        self.assertEqual([(e['event'], e['index']) for e in rows
                          if e['request'] == key and e['layer'] == 'consensus'],
                         [('pending', 2), ('committed', 3)])

    def test_order_and_determinism(self):
        rows = self.run_case()
        self.assertEqual(rows, self.run_case())
        self.assertEqual([e['id'] for e in rows], list(range(1, len(rows)+1)))
        ticks = [e['tick'] for e in rows]
        self.assertEqual(ticks, sorted(ticks))
        self.assertTrue(any(e['tick'] == 8 and e['layer'] == 'replica' for e in rows))

    def test_all_scenarios_unchanged(self):
        for case in product(CUTS, RESTARTS, DELIVERIES):
            self.assertEqual(scenario(*case), scenario(*case, trace=Trace(2, 256)))

    def test_suffix(self):
        tr = Trace(2)
        for _ in range(12):
            tr.emit('queue', 'take')
        doc = json.loads(tr.export())
        self.assertEqual(doc['dropped'], 10)
        self.assertEqual([e['id'] for e in doc['events']], [11, 12])

    def test_byte_bound(self):
        tr = Trace(512, 320)
        for i in range(120):
            tr.emit('a', 'b', b'z'*16, 0, i)
            raw = tr.export()
            self.assertLessEqual(len(raw), 320)
            doc = json.loads(raw)
            self.assertEqual(doc['dropped'] + len(doc['events']), i+1)
            self.assertEqual(doc['events'][-1]['id'], i+1)

    def test_oversized_row(self):
        tr = Trace(max_bytes=256)
        tr.at(2**64-1)
        tr.emit('x'*32, 'y'*32, b'a'*16, 2**64-1, 2**64-1)
        self.assertEqual(json.loads(tr.export()), dict(version=1, events=[], dropped=1))

    def test_no_payload_or_raw_key(self):
        tr = Trace()
        q = ReplicatedQueue(trace=tr)
        q.cluster.elect(0)
        q.submit(0, b'k'*16, 'private_user', b'private_message')
        for value in (b'private_user', b'private_message', b'k'*16, b'6b'*16):
            self.assertNotIn(value, tr.export())

    def test_snapshot(self):
        tr = Trace()
        original = tr.export()
        tr.emit('queue', 'take')
        self.assertEqual(json.loads(original)['events'], [])
        self.assertEqual(tr.export(), tr.export())

    def test_validation(self):
        for args in [(True,), (0,), (65537,), (1, 255), (1, 2**25)]:
            with self.assertRaises(ValueError):
                Trace(*args)
        tr = Trace()
        tr.at(5)
        for tick in (4, True, 2**64):
            with self.assertRaises(ValueError):
                tr.at(tick)
        for args in [('a','bad label'), ('a','b',b'x'), ('a','b',None,-1)]:
            with self.assertRaises(ValueError):
                tr.emit(*args)
        self.assertEqual(json.loads(tr.export())['events'], [])
