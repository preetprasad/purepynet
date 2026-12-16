import json
import unittest
from unittest.mock import patch

import benchmark as b


class BenchmarkTests(unittest.TestCase):
    def test_replay(self):
        a = b.encode(b.benchmark([42], 96))
        self.assertEqual(a, b.encode(b.benchmark([42], 96)))
        self.assertEqual(len(json.loads(a)['cases']), 3)

    def test_workload_vector(self):
        case = b.compare(1, 512, 'light')
        self.assertEqual(case['workload_sha256'],
                         'e0f3535a1be76b6fdab72e53d75bc321afe14eb6d4a9039f113e1ec2461012c9')
        self.assertNotEqual(b.workload(1, 32, 'burst'), b.workload(2, 32, 'burst'))

    def test_load_shapes(self):
        self.assertEqual(list(map(len, b.workload(8, 33, 'burst'))), [4]*8 + [0]*24 + [4])
        self.assertEqual(sum(map(len, b.workload(1, 7, 'saturated'))), 14)
        self.assertTrue(all(len(batch) <= 1 for batch in b.workload(2, 50, 'light')))

    def test_identical_input(self):
        with patch.object(b, '_run', wraps=b._run) as run:
            b.compare(11, 35, 'burst')
            self.assertIs(run.call_args_list[0].args[0], run.call_args_list[1].args[0])

    def test_policy_order(self):
        case = b.compare(71, 250, 'saturated')
        with patch.object(b, 'POLICIES', b.POLICIES[::-1]):
            self.assertEqual(case, b.compare(71, 250, 'saturated'))

    def test_accounting(self):
        for case in b.benchmark([5], 137)['cases']:
            for run in case['runs'].values():
                m = run['metrics']
                self.assertEqual(m['elapsed_ticks'], 137 + run['drain_ticks'])
                self.assertEqual(m['completed'] + run['drops'], m['counters']['attempts'])
                self.assertEqual(sum(m['latency_ticks']['bins']), m['completed'])
                self.assertLessEqual(run['delivered_bytes'], case['offered_bytes'])
                for c in run['classes']:
                    self.assertEqual(c['offered'], c['delivered']+c['early_drops']+c['tail_drops'])
                    self.assertLessEqual(c['marks'], c['delivered'])

    def test_drain_excluded_from_window(self):
        run = b.compare(42, 1, 'burst')['runs']['weighted']
        self.assertEqual(sum(run['window']['packets']), 1)
        self.assertEqual(run['metrics']['completed'], 4)
        self.assertGreater(run['drain_ticks'], 0)

    def test_empty(self):
        run = b._run(((),), (1, 1, 1))
        self.assertIsNone(run['metrics']['latency_ticks']['mean'])
        self.assertEqual(run['window']['bytes_per_tick'], 0)

    def test_summary(self):
        r = b.benchmark([1, 2], 64, ['saturated'])
        samples = [x['runs']['weighted']['drops'] - x['runs']['equal']['drops']
                   for x in r['cases']]
        self.assertEqual(r['weighted_minus_equal_summary']['saturated']['drops'],
                         dict(min=min(samples), mean=sum(samples)/2, max=max(samples)))

    def test_limits(self):
        for seeds in ([], [True], [0], [2**32], [7,7], list(range(1,18))):
            with self.assertRaises(ValueError):
                b.benchmark(seeds)
        for ticks in (0, True, 10001):
            with self.assertRaises(ValueError):
                b.benchmark([1], ticks)
        for names in ([], ['light','light'], ['bad']):
            with self.assertRaises(ValueError):
                b.benchmark([1], 1, names)
