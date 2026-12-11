import unittest
from p_persistent_csma import PPersistentCSMA


class TestPPersistentCSMA(unittest.TestCase):
    def test_simultaneous_collision_and_retry(self):
        c = PPersistentCSMA(.5, 2)
        self.assertEqual(c.contend(0, [('a', b'a', 3, .1), ('b', b'b', 3, .2), ('c', b'c', 1, .5)]), {'a': 0, 'b': 1, 'c': None})
        self.assertIsNone(c.transmit('c', b'c', 2, draw=0))
        self.assertEqual(c.transmit('c', b'c', 4, draw=0), 2)
        c.advance(5)
        self.assertEqual([(f['sender'], f['collided']) for f in c.results()], [('a', True), ('b', True), ('c', False)])

    def test_probability_endpoints(self):
        for p, expected in [(0, None), (1, 0)]:
            c = PPersistentCSMA(p)
            self.assertEqual(c.transmit('a', b'', 0, draw=0), expected)

    def test_invalid_batch_atomic(self):
        c = PPersistentCSMA(.5, 2)
        for tick, entries in [(1, []), (2, [('a', b'a', 1, 0), ('a', b'b', 1, 0)]), (2, [('a', b'a', 1, float('nan'))])]:
            with self.assertRaises(ValueError):
                c.contend(tick, entries)
            self.assertEqual(c.now, 0)
        self.assertEqual(c.transmit('a', b'a', 0, draw=0), 0)
        with self.assertRaises(ValueError):
            c.transmit('b', b'b', 0, draw=0)

    def test_binary_delivery_and_boundary(self):
        c = PPersistentCSMA(1)
        payload = bytes(range(256))
        c.transmit('a', payload, 0, 2, draw=.99)
        c.transmit('b', payload, 2, draw=.99)
        c.advance(3)
        self.assertEqual([(f['payload'], f['collided']) for f in c.results()], [(payload, False), (payload, False)])
        self.assertEqual(c.results(), [])
