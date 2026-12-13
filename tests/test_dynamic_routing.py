import unittest
from dynamic_routing import LinkState, RoutedNetwork


class DynamicRoutingTests(unittest.TestCase):
    def graph(self, reverse=False):
        g = LinkState()
        for n in ('dcba' if reverse else 'abcd') + 'e':
            g.add(n)
        edges = [('a','b',2),('b','d',2),('a','c',1),('c','d',3)]
        for a,b,w in (edges[::-1] if reverse else edges):
            g.set_link(a,b,w)
        return g

    def network(self):
        net = RoutedNetwork(convergence=3)
        got = []
        for n in 'abcd':
            net.add_node(n, lambda src, data, n=n: got.append((net.sim.now,src,n,data)))
        for a,b,w in [('a','b',1),('b','d',1),('a','c',2),('c','d',2)]:
            net.connect(a,b,cost=w,bandwidth=512)
        net.sim.run()
        return net, got

    def test_weighted_and_lexical_tie(self):
        self.assertEqual(self.graph().shortest('a')['d'], (4, ('a','b','d')))
        self.assertEqual(self.graph().shortest('a'),self.graph(True).shortest('a'))

    def test_disconnected_and_self(self):
        g = self.graph()
        self.assertNotIn('e',g.shortest('a'))
        self.assertEqual(g.shortest('e'),{'e':(0,('e',))})
        g.set_link('a','b',None)
        self.assertEqual(g.shortest('a')['d'],(4,('a','c','d')))
        g.set_link('a','c',None)
        self.assertEqual(g.shortest('a'),{'a':(0,('a',))})

    def test_cost_change(self):
        g = self.graph()
        g.set_link('a','b',9)
        self.assertEqual(g.shortest('a')['d'],(4,('a','c','d')))
        self.assertEqual(g.shortest('d')['a'],(4,('d','c','a')))

    def test_multihop_delivery(self):
        net, got = self.network()
        self.assertEqual(net.table('a')['d'],('b',2))
        self.assertTrue(net.send('a','d',b'hello'))
        net.sim.run()
        self.assertEqual(got,[(7,'a','d',b'hello')])
        self.assertEqual(net.delivered,1)

    def test_delayed_convergence_and_recovery(self):
        net, got = self.network()
        net.set_link('b','d',False)
        self.assertEqual(net.route('a','d')[1],('a','b','d'))
        net.sim.run(until=5)
        self.assertEqual(net.generation,1)
        net.sim.run(until=6)
        self.assertEqual(net.route('a','d'),(4,('a','c','d')))
        net.send('a','d',b'failover')
        net.sim.run()
        self.assertEqual(got[-1][3],b'failover')
        net.set_link('b','d',True)
        net.sim.run()
        self.assertEqual(net.route('a','d'),(2,('a','b','d')))

    def test_partition_and_hop_budget(self):
        net, got = self.network()
        net.send('a','d',b'limited',hops=1)
        net.sim.run()
        self.assertEqual(net.dropped,1)
        self.assertEqual(got,[])
        net.set_link('a','b',False)
        net.set_link('a','c',False)
        net.sim.run()
        self.assertIsNone(net.route('a','d'))
        self.assertFalse(net.send('a','d',b'partition'))
        self.assertEqual(net.dropped,2)

    def test_coalesced_changes(self):
        net, _ = self.network()
        net.set_cost('a','b',9)
        net.sim.run(until=4)
        net.set_cost('a','c',10)
        net.sim.run(until=6)
        self.assertEqual(net.generation,1)
        net.sim.run(until=7)
        self.assertEqual(net.generation,2)
        self.assertEqual(net.route('a','d'),(10,('a','b','d')))

    def test_invalid_inputs(self):
        g = self.graph()
        for args in [('a','a',1),('a','z',1),('a','b',0),('a','b',True)]:
            with self.assertRaises(ValueError): g.set_link(*args)
        net, _ = self.network()
        for args in [('a','z',b'x',1),('a','d',b'',1),('a','d',b'x',0)]:
            with self.assertRaises(ValueError): net.send(*args)
        with self.assertRaises(ValueError): net.set_cost('a','b',-1)

    def test_stale_route_drops_and_local_delivery(self):
        net, got = self.network()
        net.set_link('a','b',False)
        self.assertFalse(net.send('a','d',b'stale'))
        self.assertTrue(net.send('a','a',b'local'))
        self.assertEqual(got,[(3,'a','a',b'local')])
        net.sim.run()
        self.assertTrue(net.send('a','d',b'new'))
        net.sim.run()
        self.assertEqual(got[-1][3],b'new')
