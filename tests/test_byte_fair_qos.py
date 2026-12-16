import random
import unittest
from byte_fair_qos import ByteFairEnergyLink, mixed_size_experiment
from energy_qos import EnergyLink


class NaiveDRR(ByteFairEnergyLink):
    """Reference implementation of individual logical rounds, for small inputs."""
    def _take_ready(self):
        if self._visiting:
            p = self._cursor
            q = self._queues[p]
            if q and len(q[0]) <= self._deficit[p]:
                return self._send_head()
            if not q:
                self._deficit[p] = 0
            self._advance()
        while any(self._queues):
            if self._start_visit():
                return self._send_head()
        return None


class ByteFairQoSTests(unittest.TestCase):
    def test_fifo_and_capacity(self):
        link = ByteFairEnergyLink(capacity=3)
        for payload in (b'a', b'bc', b'def'):
            self.assertTrue(link.enqueue(payload, 1))
        self.assertFalse(link.enqueue(b'overflow', 0))
        self.assertEqual([link.step() for _ in range(3)],
                         [(1, b'a'), (1, b'bc'), (1, b'def')])
        self.assertEqual(link.stats()['class_bytes'], (0, 6, 0))
        self.assertEqual(link.stats()['class_packets'], (0, 3, 0))
        self.assertEqual(link.dropped, 1)
        self.assertIsNone(link.step())

    def test_equal_weights_mixed_sizes(self):
        payloads = (b'a'*3, b'b'*19, b'c'*41)
        link = ByteFairEnergyLink(quantum=16, weights=(1, 1, 1), capacity=9)
        for p, data in enumerate(payloads):
            for _ in range(3):
                link.enqueue(data, p)
        for _ in range(5000):
            p, data = link.step()
            link.enqueue(data, p)
        counts = link.stats()['class_bytes']
        self.assertLessEqual(max(counts)-min(counts), 100)
        self.assertEqual(sum(counts), link.sent_bytes)

    def test_weighted_mixed_size_experiment(self):
        result = mixed_size_experiment()
        old, new = result['EnergyLink'], result['ByteFairEnergyLink']
        self.assertLess(old['weighted_jain'], 0.8)
        self.assertGreater(new['weighted_jain'], 0.999)
        b = new['bytes']
        self.assertLess(abs(b[0]/4-b[2]), 1024)
        self.assertLess(abs(b[1]/2-b[2]), 1024)

    def test_no_credit_when_queue_empties(self):
        link = ByteFairEnergyLink(quantum=64)
        link.enqueue(b'x', 0)
        self.assertEqual(link.step(), (0,b'x'))
        self.assertEqual(link.stats()['deficits'], (0,0,0))
        for _ in range(20):
            link.step()
        self.assertEqual(link.stats()['deficits'], (0,0,0))
        link.enqueue(b'y', 0)
        self.assertEqual(link.step(), (0,b'y'))
        self.assertEqual(link.stats()['deficits'], (0,0,0))

    def test_token_wait_no_credit_inflation_and_no_starvation(self):
        link = ByteFairEnergyLink(rate=1, burst=8, quantum=2, weights=(1,1,1))
        link.enqueue(b'12345678', 0)
        self.assertEqual(link.step(), (0,b'12345678'))
        link.enqueue(b'abcdefgh', 1)
        self.assertIsNone(link.step())
        d = link.stats()['deficits']
        self.assertEqual(d[1], 8)
        link.enqueue(b'z', 2)
        for _ in range(6):
            self.assertIsNone(link.step())
            self.assertEqual(link.stats()['deficits'], d)
        self.assertEqual(link.step(), (1,b'abcdefgh'))
        self.assertEqual(link.step(), (2,b'z'))

    def test_tiny_quantum_large_packet(self):
        link = ByteFairEnergyLink(quantum=1, weights=(1,1,1), burst=1_000_000)
        data = b'x'*1_000_000
        link.enqueue(data, 2)
        self.assertEqual(link.step(), (2,data))
        self.assertEqual(link.stats()['deficits'], (0,0,0))

    def test_energy_accounting_matches_legacy_single_class(self):
        a = EnergyLink(rate=2, burst=6)
        b = ByteFairEnergyLink(rate=2, burst=6)
        for link in (a,b):
            link.step(); link.step(); link.enqueue(b'123456'); link.enqueue(b'abcdef')
        for _ in range(9):
            self.assertEqual(a.step(), b.step())
            self.assertEqual(a.stats(), {k:b.stats()[k] for k in a.stats()})

    def test_invalid_configuration_and_atomic_enqueue(self):
        for options in ({'quantum':0}, {'quantum':True}, {'weights':(1,0,1)},
                        {'weights':(1,2)}, {'weights':(True,2,3)}, {'rate':0}):
            with self.assertRaises(ValueError): ByteFairEnergyLink(**options)
        link = ByteFairEnergyLink(burst=4)
        initial = link.stats()
        for args in ((b'',1),(b'12345',1),(b'a',True),(b'a',3)):
            with self.assertRaises(ValueError): link.enqueue(*args)
        self.assertEqual(link.stats(), initial)

    def test_fast_forward_matches_naive_scheduler(self):
        for seed in range(8):
            rng = random.Random(seed)
            options = dict(rate=rng.randint(1,10), burst=60, capacity=12,
                           quantum=rng.randint(1,6), weights=(4,2,1))
            a, b = ByteFairEnergyLink(**options), NaiveDRR(**options)
            for _ in range(300):
                for _ in range(rng.randint(0,3)):
                    p = rng.randrange(3)
                    data = bytes([p])*rng.randint(1,60)
                    self.assertEqual(a.enqueue(data,p), b.enqueue(data,p))
                self.assertEqual(a.step(), b.step(), (seed, options))
                self.assertEqual(a.stats(), b.stats())
            while any(a.stats()['queued']):
                self.assertEqual(a.step(), b.step())
                self.assertEqual(a.stats(), b.stats())
