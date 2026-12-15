import random
import unittest
from active_queue import ActiveQueueLink, Delivery, overload_experiment
from byte_fair_qos import ByteFairEnergyLink


class ActiveQueueTests(unittest.TestCase):
    def test_threshold_boundary_and_hard_capacity(self):
        link = ActiveQueueLink(capacity=3, mark_threshold=2)
        self.assertTrue(link.enqueue(b'a', 1))
        self.assertFalse(link.enqueue(b'b', 1))
        self.assertTrue(link.enqueue(b'c', 1, ecn_capable=True))
        self.assertTrue(link.enqueue(b'd', 1, ecn_capable=True))
        self.assertFalse(link.enqueue(b'e', 1, ecn_capable=True))
        self.assertEqual(link.stats()['early_drops'], (0, 1, 0))
        self.assertEqual(link.stats()['tail_drops'], (0, 1, 0))
        self.assertEqual(link.dropped, 2)
        self.assertEqual(link.stats()['admitted_marks'], (0, 2, 0))

    def test_delivery_metadata_fifo_and_delay(self):
        link = ActiveQueueLink(capacity=4, mark_threshold=2)
        link.enqueue(b'a', 1); link.enqueue(b'bb', 1, ecn_capable=True)
        self.assertEqual(link.step_delivery(), Delivery(1, b'a', False, 1))
        self.assertEqual(link.step(), (1, b'bb'))
        self.assertEqual(link.last_delivery, Delivery(1, b'bb', True, 2))
        self.assertEqual(link.stats()['sojourn_mean'], (None, 1.5, None))
        self.assertEqual(link.stats()['sojourn_max'], (0, 2, 0))
        self.assertEqual(link.stats()['delivered_marks'], (0, 1, 0))
        self.assertIsNone(link.step_delivery())
        self.assertIsNone(link.last_delivery)

    def test_token_wait_included_in_delay(self):
        link = ActiveQueueLink(rate=1, burst=4, mark_threshold=1)
        link.enqueue(b'aaaa', 0, ecn_capable=True)
        self.assertEqual(link.step_delivery().sojourn_ticks, 1)
        link.enqueue(b'bbbb', 0, ecn_capable=True)
        for _ in range(3):
            self.assertIsNone(link.step_delivery())
        self.assertEqual(link.step_delivery(), Delivery(0, b'bbbb', True, 4))

    def test_marks_not_payload_mutations(self):
        link = ActiveQueueLink(mark_threshold=1)
        payload = bytes(range(256))
        link.enqueue(payload, 2, ecn_capable=True)
        self.assertEqual(link.step_delivery(), Delivery(2, payload, True, 1))

    def test_recovery_after_drain(self):
        link = ActiveQueueLink(capacity=4, mark_threshold=2)
        link.enqueue(b'a'); link.enqueue(b'b', ecn_capable=True)
        self.assertFalse(link.enqueue(b'c'))
        link.step(); link.step()
        self.assertTrue(link.enqueue(b'd'))
        self.assertFalse(link.step_delivery().congestion_marked)

    def test_invalid_inputs_atomic(self):
        for threshold in (0, True, 5, 1.5):
            with self.assertRaises(ValueError): ActiveQueueLink(capacity=4, mark_threshold=threshold)
        link = ActiveQueueLink(burst=4)
        initial = link.stats()
        for payload, priority, ecn in [(b'',1,False),(b'12345',1,False),(b'a',True,False),(b'a',3,False),(b'a',1,1)]:
            with self.assertRaises(ValueError): link.enqueue(payload, priority, ecn_capable=ecn)
        self.assertEqual(link.stats(), initial)

    def test_default_threshold(self):
        self.assertEqual(ActiveQueueLink().mark_threshold, 24)
        self.assertEqual(ActiveQueueLink(capacity=1).mark_threshold, 1)

    def test_capable_traffic_preserves_drr_and_energy(self):
        rng = random.Random(85)
        a = ActiveQueueLink(rate=7, burst=60, capacity=12, quantum=4)
        b = ByteFairEnergyLink(rate=7, burst=60, capacity=12, quantum=4)
        for _ in range(400):
            for _ in range(rng.randrange(4)):
                p = rng.randrange(3); data = bytes([p])*rng.randint(1,60)
                self.assertEqual(a.enqueue(data,p,ecn_capable=True), b.enqueue(data,p))
            self.assertEqual(a.step(), b.step())
            self.assertEqual({k:a.stats()[k] for k in b.stats()}, b.stats())
        while any(a.stats()['queued']):
            self.assertEqual(a.step(), b.step())
        self.assertEqual(a.stats()['admitted_marks'], a.stats()['delivered_marks'])
        self.assertEqual(sum(a.stats()['tail_drops']), a.dropped)

    def test_mixed_admission_conservation(self):
        rng = random.Random(86)
        link = ActiveQueueLink(rate=5, burst=40, capacity=10, mark_threshold=6)
        admitted = [0]*3
        attempted = 0
        for _ in range(300):
            for _ in range(rng.randrange(4)):
                p = rng.randrange(3); attempted += 1
                admitted[p] += int(link.enqueue(bytes(rng.randint(1,40)), p, ecn_capable=bool(rng.randrange(2))))
            link.step()
        while any(link.stats()['queued']): link.step()
        s = link.stats()
        self.assertEqual(s['class_packets'], tuple(admitted))
        self.assertEqual(link.sent + link.dropped, attempted)
        self.assertEqual(sum(s['early_drops']) + sum(s['tail_drops']), link.dropped)
        self.assertEqual(s['admitted_marks'], s['delivered_marks'])

    def test_overload_experiment(self):
        result = overload_experiment()
        old, new = result['ByteFairEnergyLink'], result['ActiveQueueLink']
        self.assertLess(new['max_delay'], old['max_delay'])
        self.assertLess(new['mean_delay'], old['mean_delay'])
        self.assertEqual(old['sent']+old['dropped'], 2000)
        self.assertEqual(new['sent']+new['dropped'], 2000)
