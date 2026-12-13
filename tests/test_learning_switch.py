import unittest
from ethernet import EthernetFrame
from topology import Topology
from learning_switch import LearningSwitch

A, B, C, D = [bytes([2,0,0,0,0,i]) for i in range(1,5)]

class SwitchTests(unittest.TestCase):
    def setUp(self):
        self.net = Topology()
        self.received = []
        for p in 'abc':
            self.net.add_node(p, lambda src, raw, p=p: self.received.append((p, raw)))
        self.sw = LearningSwitch(self.net, 'sw', 'abc', aging=10, capacity=2)
        for p in 'abc':
            self.net.connect(p, 'sw', bandwidth=512)

    def send(self, port, src, dst):
        raw = EthernetFrame(dst, src, 0x0800, b'test').encode()
        self.received.clear()
        self.assertTrue(self.net.send(port, 'sw', raw))
        self.net.sim.run()
        self.assertTrue(all(r == raw for _, r in self.received))
        return [p for p, _ in self.received]

    def test_unknown_and_known(self):
        self.assertEqual(self.send('a', A, B), ['b','c'])
        self.assertEqual(self.send('b', B, A), ['a'])
        self.assertEqual(self.send('a', A, B), ['b'])

    def test_broadcast_multicast(self):
        for dst in (b'\xff'*6, bytes.fromhex('01005e000001')):
            self.assertEqual(self.send('a', A, dst), ['b','c'])

    def test_same_port(self):
        self.send('a', A, B)
        self.assertEqual(self.send('a', B, A), [])

    def test_move(self):
        self.send('a', A, B)
        self.send('c', A, B)
        self.assertEqual(self.send('b', B, A), ['c'])

    def test_expiry_boundary(self):
        self.send('a', A, B)
        self.net.sim.run(until=11)
        self.assertEqual(self.sw.table(), {A:'a'})
        self.net.sim.run(until=12)
        self.assertEqual(self.sw.table(), {})
        self.assertEqual(self.send('b', B, A), ['a','c'])

    def test_capacity_refresh(self):
        self.send('a', A, D)
        self.send('b', B, D)
        self.send('a', A, D)
        self.send('c', C, D)
        self.assertEqual(self.sw.table(), {A:'a', C:'c'})

    def test_invalid(self):
        raw = EthernetFrame(B,A,0x0800,b'x').encode()
        self.sw.receive('a', raw[:-1]+bytes([raw[-1]^1]))
        self.sw.receive('z', raw)
        self.sw.receive('a', EthernetFrame(B,bytes(6),0x0800,b'x').encode())
        self.assertEqual(self.sw.invalid, 3)
        self.assertEqual(self.sw.table(), {})

    def test_link_failure(self):
        self.net.set_link('sw','b',False)
        self.assertEqual(self.send('a',A,B), ['c'])
        self.assertEqual(self.sw.dropped, 1)

    def test_reserved_group(self):
        self.assertEqual(self.send('a', A, bytes.fromhex('0180c2000000')), [])
        self.assertEqual(self.sw.table(), {})
