import unittest
from distributed_faults import matrix, scenario
from simulation_metrics import Metrics, measure_case
from structured_trace import Trace


class MetricTests(unittest.TestCase):
    def test_empty_and_idle(self):
        m = Metrics()
        self.assertIsNone(m.snapshot()['completed_per_tick'])
        self.assertIsNone(m.snapshot()['latency_ticks']['p99_range'])
        m.advance(10)
        self.assertEqual(m.snapshot()['completed_per_tick'], 0)

    def test_boundaries_and_overflow(self):
        m = Metrics([0, 2, 5])
        for n in (0, 1, 2, 3, 5, 9):
            m.complete(n)
        h = m.snapshot()['latency_ticks']
        self.assertEqual(h['bins'], [1, 2, 2, 1])
        self.assertEqual(h['p50_range'], [1, 2])
        self.assertEqual(h['p99_range'], [6, 9])
        self.assertEqual(h['sum'], 20)

    def test_nearest_rank(self):
        m = Metrics([0, 1])
        for _ in range(99):
            m.complete(0)
        m.complete(600)
        self.assertEqual(m.snapshot()['latency_ticks']['p99_range'], [0, 0])

    def test_detached(self):
        m = Metrics()
        s = m.snapshot()
        s['latency_ticks']['bins'][0] = 7
        s['counters']['attempts'] = 100
        self.assertEqual(m.snapshot(), Metrics().snapshot())

    def test_merge_weighted(self):
        a, b = Metrics(), Metrics()
        a.advance(1)
        a.complete(1)
        b.advance(9)
        b.complete(4)
        b.complete(4)
        b.count('retries')
        before = b.snapshot()
        a.merge(b)
        s = a.snapshot()
        self.assertEqual(s['completed_per_tick'], .3)
        self.assertEqual(s['latency_ticks']['mean'], 3)
        self.assertEqual(s['counters']['retries'], 1)
        self.assertEqual(before, b.snapshot())

    def test_bad_merge(self):
        m = Metrics()
        for value in (m, Metrics([1]), None):
            with self.assertRaises(ValueError):
                m.merge(value)
        self.assertEqual(m.snapshot(), Metrics().snapshot())

    def test_validation(self):
        for bounds in ([], [0, 0], [2, 1], [-1], [True], list(range(129))):
            with self.assertRaises(ValueError):
                Metrics(bounds)
        m = Metrics()
        for f in (m.advance, m.complete):
            for value in (True, 1.5, -1, 2**64):
                with self.assertRaises(ValueError):
                    f(value)
        with self.assertRaises(ValueError):
            m.count('unbounded_client_label')
        with self.assertRaises(ValueError):
            measure_case([])
        with self.assertRaises(ValueError):
            scenario('partial', 'none', 'normal', metrics=1)

    def test_trace_eviction_independent(self):
        args = ('partial', 'leader', 'late_reply')
        tr = Trace(1)
        result = scenario(*args, trace=tr, metrics=True)
        s = result.pop('metrics')
        self.assertEqual(result, scenario(*args))
        self.assertEqual(s['completed'], 1)
        self.assertEqual(s['counters']['duplicate_replies'], 1)
        self.assertEqual(s['latency_ticks']['mean'], 4)

    def test_immediate_success(self):
        s = scenario('connected', 'none', 'normal', metrics=True)['metrics']
        self.assertEqual(s['latency_ticks']['mean'], 0)
        self.assertEqual(s['completed_per_tick'], 1/8)
        self.assertEqual(s['counters']['attempts'], 2)

    def test_matrix(self):
        m = Metrics()
        for case in matrix():
            m.merge(measure_case(case['events']))
        s = m.snapshot()
        self.assertEqual((s['completed'], s['elapsed_ticks']), (45, 390))
        self.assertEqual(s['latency_ticks']['bins'][:4], [6, 0, 0, 39])
        self.assertEqual(s['counters'], dict(attempts=90, retries=45, unconfirmed=9,
                                            request_dropped=9, reply_dropped=6,
                                            stale_destination=9, duplicate_replies=12))
