import unittest
from csma import CSMA


class TestCSMA(unittest.TestCase):
    def test_busy_and_retry(self):
        c = CSMA()
        self.assertEqual(c.transmit('a', b'a', 0, 3), 0)
        self.assertTrue(c.busy(1))
        self.assertIsNone(c.transmit('b', b'b', 2))
        self.assertFalse(c.busy(3))
        self.assertEqual(c.transmit('b', b'b', 3), 1)
        c.advance(4)
        self.assertEqual([(f['payload'], f['collided']) for f in c.results()], [(b'a', False), (b'b', False)])
        self.assertEqual(c.results(), [])

    def test_same_tick_serialized(self):
        c = CSMA()
        self.assertEqual(c.transmit('a', b'', 0), 0)
        self.assertIsNone(c.transmit('b', b'', 0))
        c.advance(1)
        self.assertEqual(len(c.results()), 1)

    def test_invalid_atomic(self):
        c = CSMA()
        for args in [('a', b'', 5, True), ('', b'', 5, 1), ('a', 'x', 5, 1), ('a', b'', -1, 1)]:
            with self.assertRaises(ValueError):
                c.transmit(*args)
            self.assertEqual(c.now, 0)
        with self.assertRaises(ValueError):
            c.busy(True)
        self.assertEqual(c.transmit('a', b'', 0), 0)

    def test_idle_jump_and_binary(self):
        c = CSMA()
        self.assertFalse(c.busy(100))
        payload = bytes(range(256))
        c.transmit('a', payload, 100, 2)
        c.advance(102)
        self.assertEqual(c.results()[0]['payload'], payload)
