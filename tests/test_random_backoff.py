import unittest
from random_backoff import RandomBackoff
from csma_cd import CSMACD
from p_persistent_csma import PPersistentCSMA


class RandomBackoffTests(unittest.TestCase):
    def test_reproducibility_and_bounds(self):
        a, b = (RandomBackoff(42, 4, 3, 3) for _ in range(2))
        draws = [a.retry_tick(10, 8) for _ in range(100)]
        self.assertEqual(draws, [b.retry_tick(10, 8) for _ in range(100)])
        self.assertTrue(all(10 <= x <= 41 for x in draws))
        self.assertGreater(len(set(draws)), 1)

    def test_invalid_and_abandoned_do_not_consume_randomness(self):
        a, b = RandomBackoff(7), RandomBackoff(7)
        with self.assertRaises(ValueError):
            a.retry_tick(-1, 1)
        self.assertIsNone(a.retry_tick(0, 16))
        self.assertEqual(a.retry_tick(0, 1), b.retry_tick(0, 1))
        for seed in (0, -1, True, 2**32):
            with self.assertRaises(ValueError):
                RandomBackoff(seed)

    def test_collision_retry_integration(self):
        channel = CSMACD()
        channel.transmit('a', b'\x00\xff', 0)
        channel.transmit('b', b'b', 0)
        channel.advance(1)
        frames = channel.results()
        self.assertTrue(all(f['collided'] for f in frames))
        policy = RandomBackoff(42, 2, 1)
        tick = policy.retry_tick(1, 1)
        channel.transmit('a', frames[0]['payload'], tick)
        channel.advance(tick + 2)
        result = channel.results()[0]
        self.assertFalse(result['collided'])
        self.assertEqual(result['payload'], b'\x00\xff')

    def test_slotted_retry_integration(self):
        channel = PPersistentCSMA(p=1, slot_ticks=4)
        channel.contend(0, [('a', b'a', 4, 0), ('b', b'b', 4, 0)])
        channel.advance(4)
        self.assertTrue(all(f['collided'] for f in channel.results()))
        tick = RandomBackoff(9, 4).retry_tick(4, 1)
        self.assertEqual(tick % 4, 0)
        channel.transmit('a', b'a', tick, 4, draw=0)
        channel.advance(tick + 4)
        self.assertFalse(channel.results()[0]['collided'])
