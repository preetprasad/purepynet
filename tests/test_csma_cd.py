import unittest
from csma_cd import CSMACD


class TestCSMACD(unittest.TestCase):
    def test_collision_abort_and_jam(self):
        c = CSMACD(2, 2)
        c.transmit('a', b'a', 0, 20)
        c.transmit('b', b'b', 1, 20)
        self.assertIsNone(c.transmit('c', b'c', 2))
        c.advance(3)
        self.assertEqual([(f['end'], f['collided']) for f in c.results()], [(3, True), (3, True)])

    def test_visible_carrier_and_boundary(self):
        c = CSMACD(2)
        c.transmit('a', b'\x00\xff', 0)
        self.assertIsNone(c.transmit('b', b'b', 2))
        c.transmit('b', b'b', 4)
        c.advance(8)
        self.assertEqual([(f['payload'], f['collided']) for f in c.results()], [(b'\x00\xff', False), (b'b', False)])

    def test_backoff_and_retry(self):
        c = CSMACD()
        c.transmit('a', b'a', 0)
        c.transmit('b', b'b', 0)
        c.advance(1)
        self.assertEqual(len(c.results()), 2)
        self.assertEqual(c.retry_tick(1, 15, 1023), 2047)
        self.assertIsNone(c.retry_tick(1, 16, 0))
        c.transmit('a', b'a', c.retry_tick(1, 1, 0))
        c.transmit('b', b'b', c.retry_tick(1, 1, 1))
        c.advance(5)
        self.assertTrue(all(not f['collided'] for f in c.results()))

    def test_validation(self):
        c = CSMACD(2)
        with self.assertRaises(ValueError):
            c.transmit('a', b'a', 5, 3)
        self.assertEqual(c.now, 0)
        with self.assertRaises(ValueError):
            c.retry_tick(0, 1, 2)
        with self.assertRaises(ValueError):
            CSMACD(True)
