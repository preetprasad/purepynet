import unittest
from arp import ARPPacket, ARPHost, ZERO, BROADCAST
from ethernet import EthernetFrame
from ipv4 import IPv4Packet
from topology import Topology
from learning_switch import LearningSwitch

A = bytes.fromhex('020000000001')
B = bytes.fromhex('020000000002')

class ARPTests(unittest.TestCase):
    def setup_net(self, **kw):
        net = Topology()
        received = []
        a = ARPHost(net, 'a', 'sw', '192.0.2.1', A, received.append, **kw)
        b = ARPHost(net, 'b', 'sw', '192.0.2.2', B, received.append)
        LearningSwitch(net, 'sw', ('a', 'b'))
        for host in ('a', 'b'):
            net.connect(host, 'sw', bandwidth=512)
        return net, a, b, received

    def test_wire(self):
        p = ARPPacket(1, A, '192.0.2.1', ZERO, '192.0.2.2')
        self.assertEqual(p.encode().hex(), '0001080006040001020000000001c0000201000000000000c0000202')
        self.assertEqual(ARPPacket.decode(p.encode()+bytes(18)), p)

    def test_malformed(self):
        raw = ARPPacket(1, A, '192.0.2.1', ZERO, '192.0.2.2').encode()
        for bad in (raw[:27], b'\0\2'+raw[2:], raw[:7]+b'\3'+raw[8:]):
            with self.assertRaises(ValueError): ARPPacket.decode(bad)

    def test_delivery_and_cache(self):
        net,a,b,got = self.setup_net()
        p = IPv4Packet(a.ip,b.ip,b'hello')
        self.assertTrue(a.send(p)); self.assertTrue(a.send(p))
        net.sim.run(until=15)
        self.assertEqual(got,[p,p]); self.assertEqual(a.cache(),{b.ip:B})
        self.assertEqual(a.queued,0)
        a.send(p); net.sim.run(until=19)
        self.assertEqual(got,[p,p,p])

    def test_expiration(self):
        net,a,b,got = self.setup_net(aging=10)
        a.send(IPv4Packet(a.ip,b.ip,b'x')); net.sim.run(until=18)
        self.assertEqual(a.cache(),{})

    def test_timeout_and_bound(self):
        net,a,b,got = self.setup_net(queue_limit=1, retry=10, attempts=2)
        p = IPv4Packet(a.ip,'192.0.2.99',b'x')
        self.assertTrue(a.send(p)); self.assertFalse(a.send(p))
        net.sim.run(); self.assertEqual(a.queued,0); self.assertEqual(a.dropped,2)
        self.assertEqual(net.sim.now,20)

    def test_unsolicited_reply(self):
        net,a,b,got = self.setup_net()
        raw = ARPPacket(2,B,b.ip,A,a.ip).encode()
        a._receive('sw',EthernetFrame(A,B,0x0806,raw).encode())
        self.assertEqual(a.cache(),{})
        a._receive('sw',EthernetFrame(A,A,0x0806,raw).encode())
        self.assertEqual(a.invalid,1)

    def test_recovery(self):
        net,a,b,got = self.setup_net(retry=20)
        net.set_link('a','sw',False)
        p = IPv4Packet(a.ip,b.ip,b'x'); a.send(p)
        net.sim.schedule(5,net.set_link,'a','sw',True)
        net.sim.run(); self.assertEqual(got,[p])

    def test_cache_bound(self):
        net,a,b,got = self.setup_net(capacity=1)
        a._learn(b.ip,B); a._learn('192.0.2.3',B)
        self.assertEqual(a.cache(),{'192.0.2.3':B})
