import unittest
from dataclasses import replace
from ndp import *
from topology import Topology
from learning_switch import LearningSwitch

class NeighborTests(unittest.TestCase):
    def setUp(self):
        self.net = Topology()
        self.got = []
        self.a = NDHost(self.net,'a','sw','2001:db8::1',bytes.fromhex('020000000001'),lambda p: None,queue_limit=2)
        self.b = NDHost(self.net,'b','sw','2001:db8::2',bytes.fromhex('020000000002'),self.got.append)
        LearningSwitch(self.net,'sw',('a','b'))
        for h in ('a','b'):
            self.net.connect(h,'sw',bandwidth=1024)
    def packet(self,dst=None):
        return IPv6Packet(self.a.ip,dst or self.b.ip,b'hello')
    def test_multicast(self):
        self.assertEqual(solicited_node('2001:db8::abcd:1234'),'ff02::1:ffcd:1234')
        self.assertEqual(multicast_mac(solicited_node(self.b.ip)).hex(),'3333ff000002')
    def test_codec(self):
        p=message(self.a.ip,solicited_node(self.b.ip),self.b.ip,self.a.mac)
        self.assertEqual(parse(p),(135,self.b.ip,self.a.mac))
        self.assertEqual(p.payload.hex(),'8700'+p.payload[2:4].hex()+'0000000020010db80000000000000000000000020101020000000001')
        self.assertEqual(checksum(p.source,p.destination,p.payload),0)
    def test_bad_envelope(self):
        p=message(self.a.ip,solicited_node(self.b.ip),self.b.ip,self.a.mac)
        for bad in (replace(p,hop_limit=64),replace(p,payload=p.payload[:-1]),replace(p,source=self.b.ip)):
            with self.assertRaises(ValueError): parse(bad)
    def test_delivery_and_cache(self):
        p=self.packet(); self.a.send(p); self.a.send(p); self.net.sim.run()
        self.assertEqual(self.got,[p,p]); self.assertEqual(self.a.cache(),{self.b.ip:self.b.mac}); self.assertEqual(self.a.queued,0)
        self.a.send(p); self.net.sim.run(); self.assertEqual(self.got,[p,p,p])
    def test_timeout_bounds(self):
        p=self.packet('2001:db8::99'); self.assertTrue(self.a.send(p)); self.assertTrue(self.a.send(p)); self.assertFalse(self.a.send(p)); self.net.sim.run()
        self.assertEqual(self.a.queued,0); self.assertEqual(self.a.dropped,3); self.assertEqual(self.a.cache(),{})
    def test_unsolicited(self):
        p=message(self.b.ip,self.a.ip,self.b.ip,self.b.mac,True)
        self.b._emit(self.a.mac,p); self.net.sim.run(); self.assertEqual(self.a.cache(),{})
    def test_expiry(self):
        self.a.send(self.packet()); self.net.sim.run(); self.net.sim.schedule(301,lambda:None); self.net.sim.run(); self.assertEqual(self.a.cache(),{})
    def test_link_recovery(self):
        self.net.set_link('a','sw',False); self.a.send(self.packet()); self.net.sim.schedule(10,self.net.set_link,'a','sw',True); self.net.sim.run(); self.assertEqual(self.got,[self.packet()])
