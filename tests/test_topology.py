import unittest
from topology import Topology

class TopologyTests(unittest.TestCase):
    def setUp(self):
        self.net = Topology()
        self.log = []
        for n in 'abc':
            self.net.add_node(n, lambda s,p,n=n: self.log.append((self.net.sim.now,s,n,p)))
        self.net.connect('a','b',2,8,2)
        self.net.connect('b','c',1,16)

    def test_serialization(self):
        self.net.send('a','b',b'abc')
        self.net.send('a','b',b'de')
        self.net.sim.run()
        self.assertEqual(self.log, [(5,'a','b',b'abc'),(7,'a','b',b'de')])

    def test_duplex(self):
        self.net.send('a','b',b'x')
        self.net.send('b','a',b'y')
        self.net.sim.run()
        self.assertEqual([r[0] for r in self.log],[3,3])

    def test_independent_links(self):
        self.net.send('a','b',b'abc')
        self.net.send('b','c',b'xyz')
        self.net.sim.run()
        self.assertEqual([r[0] for r in self.log],[3,5])

    def test_capacity(self):
        for _ in range(2): self.assertTrue(self.net.send('a','b',b'x'))
        self.assertFalse(self.net.send('a','b',b'x'))
        self.net.sim.run()
        self.assertTrue(self.net.send('a','b',b'x'))

    def test_failure_recovery(self):
        self.net.send('a','b',b'abc')
        self.net.sim.schedule(1,self.net.set_link,'a','b',False)
        self.net.sim.schedule(2,self.net.set_link,'a','b',True)
        self.net.sim.run()
        self.assertEqual(self.log,[])
        self.net.send('a','b',b'x')
        self.net.sim.run()
        self.assertEqual(self.log,[(8,'a','b',b'x')])

    def test_down(self):
        self.net.set_link('a','b',False)
        self.assertFalse(self.net.send('b','a',b'x'))
        self.assertEqual(self.net.sim.pending,0)

    def test_validation(self):
        with self.assertRaises(ValueError): self.net.connect('a','c',bandwidth=0)
        with self.assertRaises(ValueError): self.net.connect('b','a')
        with self.assertRaises(ValueError): self.net.send('a','b',b'')
        with self.assertRaises(KeyError): self.net.send('a','c',b'x')

    def test_callback_forwarding(self):
        self.net.nodes['b'] = lambda s,p: self.net.send('b','c',p)
        self.net.send('a','b',b'abc')
        self.net.sim.run()
        self.assertEqual(self.log,[(8,'b','c',b'abc')])
