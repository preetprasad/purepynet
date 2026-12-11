import unittest
from load_balancer import LoadBalancer
from random_backoff import RandomBackoff
from csma_cd import CSMACD


class LoadBalancerTests(unittest.TestCase):
    def test_stable_hash(self):
        a, b = LoadBalancer(256), LoadBalancer(256)
        self.assertEqual(a.handler('hello'), 0xab)
        self.assertEqual(a.handler('客户端'), b.handler('客户端'))
        self.assertEqual(LoadBalancer(1).handler('hello'), 0)

    def test_distribution_and_affinity(self):
        pool = LoadBalancer(4)
        for i in range(100):
            client = 'client-' + str(i)
            self.assertEqual(pool.submit(client, b'a'), pool.handler(client))
        self.assertEqual(sum(pool.pending()), 100)
        self.assertTrue(all(n > 0 for n in pool.pending()))

    def test_fifo_and_validation(self):
        pool = LoadBalancer(1)
        pool.submit('a', b'first')
        pool.submit('b', b'second')
        for client, payload in (('', b'x'), ('a', 'x')):
            with self.assertRaises(ValueError):
                pool.submit(client, payload)
        with self.assertRaises(ValueError):
            pool.take(-1)
        self.assertEqual(pool.pending(), (2,))
        self.assertEqual(pool.take(0), ('a', b'first'))
        self.assertEqual(pool.take(0), ('b', b'second'))
        self.assertIsNone(pool.take(0))
        for workers in (0, True, 257):
            with self.assertRaises(ValueError):
                LoadBalancer(workers)

    def test_medium_retry_delivery_dispatch(self):
        channel = CSMACD()
        channel.transmit('a', b'\x00\xff', 0)
        channel.transmit('b', b'b', 0)
        channel.advance(1)
        frames = channel.results()
        self.assertTrue(all(f['collided'] for f in frames))
        tick = RandomBackoff(42, 2, 1).retry_tick(1, 1)
        channel.transmit('a', frames[0]['payload'], tick)
        channel.advance(tick + 2)
        pool = LoadBalancer(4)
        for frame in channel.results():
            if not frame['collided']:
                worker = pool.submit(frame['sender'], frame['payload'])
        self.assertEqual(pool.take(worker), ('a', b'\x00\xff'))
