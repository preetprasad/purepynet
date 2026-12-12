import unittest

from dht import DHTNetwork, RoutingTable, distance, key_id, MAX_ID, MAX_KEYS, MAX_VALUE
from fault_injection import FaultInjector


class DHTTests(unittest.TestCase):
    def chain(self, k=3, max_queries=64):
        net = DHTNetwork(k=k, max_queries=max_queries)
        for peer in (1, 4, 8, 9, 12):
            net.add(peer)
        for a, b in ((1, 4), (4, 8), (8, 9), (9, 12)):
            self.assertTrue(net.connect(a, b))
        return net

    def test_distance_and_keys(self):
        self.assertEqual(distance(4, 7), 3)
        self.assertEqual(distance(0, MAX_ID), MAX_ID)
        self.assertEqual(key_id(b'hello'), key_id(b'hello'))
        self.assertNotEqual(key_id(b'hello'), key_id(b'world'))
        self.assertTrue(0 <= key_id(b'') <= MAX_ID)
        for invalid in (-1, MAX_ID+1, True, '1'):
            with self.assertRaises(ValueError):
                distance(0, invalid)

    def test_bucket_lru_and_live_retention(self):
        table = RoutingTable(0, 2)
        for peer in (4, 5, 4):
            self.assertTrue(table.learn(peer, lambda _: True))
        probes = []
        self.assertFalse(table.learn(6, lambda p: probes.append(p) or True))
        self.assertEqual(probes, [5])
        self.assertEqual(table.closest(6), (4, 5))
        self.assertTrue(table.learn(6, lambda p: p != 4))
        self.assertEqual(table.closest(6), (6, 5))
        self.assertFalse(table.learn(0, lambda _: True))

    def test_multihop_and_no_global_discovery(self):
        net = self.chain()
        net.add(10)
        result = net.lookup(1, 10)
        self.assertEqual(result['peers'], (8, 9, 12))
        self.assertEqual(set(result['queried']), {4, 8, 9, 12})
        self.assertTrue(result['exhausted'])
        self.assertNotIn(10, result['queried'])
        self.assertEqual(net.lookup(10, 1)['peers'], (10,))

    def test_query_budget(self):
        net = self.chain(max_queries=1)
        result = net.lookup(1, 9)
        self.assertEqual(result['queried'], (4,))
        self.assertFalse(result['exhausted'])
        self.assertEqual(result['peers'], (1, 4))

    def test_replicated_values_survive_churn(self):
        net = self.chain()
        self.assertEqual(net.put(1, 9, b'hello\x00'), (9, 8, 12))
        net.set_online(9, False)
        self.assertEqual(net.get(1, 9), b'hello\x00')
        self.assertNotIn(9, net.lookup(1, 9)['peers'])
        net.set_online(9, True)
        self.assertTrue(net.connect(1, 9))
        self.assertEqual(net.get(9, 9), b'hello\x00')

    def test_partition_and_recovery(self):
        net = self.chain()
        net.set_link(1, 4, False)
        self.assertEqual(net.lookup(1, 9)['peers'], (1,))
        self.assertIsNone(net.get(1, 9))
        net.set_link(1, 4, True)
        self.assertTrue(net.connect(1, 4))
        self.assertIn(9, net.lookup(1, 9)['peers'])
        net.set_online(1, False)
        self.assertEqual(net.put(1, 9, b'x'), ())

    def test_limits_and_update(self):
        net = DHTNetwork(k=1)
        net.add(0)
        for key in range(MAX_KEYS):
            self.assertEqual(net.put(0, key, b''), (0,))
        self.assertEqual(net.put(0, MAX_KEYS, b'x'), ())
        self.assertEqual(net.put(0, 0, b'updated'), (0,))
        self.assertEqual(net.get(0, 0), b'updated')
        with self.assertRaises(ValueError):
            net.put(0, 0, b'x'*(MAX_VALUE+1))
        self.assertEqual(net.get(0, 0), b'updated')
        with self.assertRaises(ValueError):
            net.add(0)

    def test_fault_injection(self):
        faults = FaultInjector(42, corrupt=1_000_000)
        net = DHTNetwork(faults=faults)
        net.add(1)
        net.add(2)
        self.assertFalse(net.connect(1, 2))
        self.assertEqual(net.lookup(1, 2)['peers'], (1,))
        self.assertEqual(faults.counts()['corrupted'], 1)
        net.faults = FaultInjector(42)
        self.assertTrue(net.connect(1, 2))
        self.assertEqual(net.lookup(1, 2)['peers'], (2, 1))

    def test_invalid_configuration_and_bounded_population(self):
        for kwargs in ({'k':0}, {'k':33}, {'max_queries':0}, {'max_queries':257}):
            with self.assertRaises(ValueError):
                DHTNetwork(**kwargs)
        net = DHTNetwork()
        for i in range(256):
            net.add(i)
        with self.assertRaises(ValueError):
            net.add(256)
        with self.assertRaises(ValueError):
            net.connect(0, 0)
        with self.assertRaises(ValueError):
            net.set_online(0, 1)


if __name__ == '__main__':
    unittest.main()
