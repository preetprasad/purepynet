import unittest
from dataclasses import replace
from arp import ARPHost, ARPPacket
from ethernet import EthernetFrame
from integrated_stack import NetworkStack
from ipv4 import IPv4Packet
from topology import Topology
from udp import Datagram, encapsulate, decapsulate


class IntegratedStackTests(unittest.TestCase):
    def network(self, diamond=False, switched=False, **kw):
        net = NetworkStack()
        for i,node in enumerate('abcd' if diamond else 'abd',1):
            net.add_node(node,'192.0.2.%d' % i)
        for a,b,c in ([('a','b',1),('b','d',1),('a','c',2),('c','d',2)] if diamond else [('a','b',1),('b','d',1)]):
            net.connect(a,b,cost=c,switched=switched and a=='a' and b=='b',**kw)
        received = []
        net.bind('d',9000,lambda p,d: received.append((p,d)))
        net.sim.run()
        return net,received

    def capture(self, net):
        frames = []
        original = net.topology.send
        def record(a,b,raw):
            frames.append((a,b,EthernetFrame.decode(raw)))
            return original(a,b,raw)
        net.topology.send = record
        return frames

    def test_real_wire_multihop_and_ttl(self):
        net,received = self.network()
        frames = self.capture(net)
        self.assertTrue(net.send_udp('a','d',123,9000,b'hello',ttl=9))
        net.sim.run()
        self.assertEqual(len(received),1)
        p,d = received[0]
        self.assertEqual((p.source,p.destination,p.ttl,d.payload),(net.address('a'),net.address('d'),8,b'hello'))
        arps = [ARPPacket.decode(f.payload) for _,_,f in frames if f.ethertype==0x0806]
        self.assertEqual([a.operation for a in arps],[1,2,1,2])
        self.assertEqual(arps[0].target_ip,net.interface('a','b')[1])
        self.assertNotEqual(arps[0].target_ip,p.destination)
        ipframes = [f for _,_,f in frames if f.ethertype==0x0800]
        self.assertEqual(len(ipframes),2)
        self.assertNotEqual(ipframes[0].source,ipframes[1].source)
        self.assertNotEqual(ipframes[0].destination,ipframes[1].destination)
        packets = [IPv4Packet.decode(f.payload[:int.from_bytes(f.payload[2:4],'big')]) for f in ipframes]
        self.assertEqual([x.ttl for x in packets],[9,8])
        self.assertEqual(packets[0].payload,packets[1].payload)
        self.assertEqual(decapsulate(packets[0]),decapsulate(packets[1]))
        frames.clear()
        net.send_udp('a','d',123,9000,b'again')
        net.sim.run()
        self.assertEqual([f.ethertype for _,_,f in frames],[0x0800,0x0800])

    def test_switched_link_and_bidirectional_reply(self):
        net,received = self.network(switched=True)
        replies=[]
        net.bind('a',123,lambda p,d: replies.append((p,d)))
        net.send_udp('a','d',123,9000,b'request')
        net.sim.run()
        self.assertEqual(received[0][1].payload,b'request')
        net.send_udp('d','a',9000,123,b'reply')
        net.sim.run()
        self.assertEqual(replies[0][1].payload,b'reply')
        self.assertEqual(replies[0][0].ttl,63)
        self.assertEqual(net.delivered,2)

    def test_convergence_failure_recovery_and_metric(self):
        net,received = self.network(diamond=True)
        self.assertEqual(net.route('a','d'),(2,('a','b','d')))
        net.set_link('b','d',False)
        self.assertEqual(net.route('a','d')[1],('a','b','d'))
        net.sim.run()
        self.assertEqual(net.route('a','d')[1],('a','c','d'))
        net.send_udp('a','d',123,9000,b'alt')
        net.sim.run()
        self.assertEqual(received[0][1].payload,b'alt')
        net.set_link('b','d',True)
        net.sim.run()
        self.assertEqual(net.route('a','d')[1],('a','b','d'))
        net.set_cost('a','b',10)
        net.sim.run()
        self.assertEqual(net.route('a','d')[1],('a','c','d'))

    def test_partition_and_stale_link(self):
        net,received = self.network()
        net.set_link('a','b',False)
        self.assertFalse(net.send_udp('a','d',123,9000,b'stale'))
        self.assertEqual(net.drops['link_down'],1)
        net.sim.run()
        self.assertFalse(net.send_udp('a','d',123,9000,b'partition'))
        self.assertEqual(net.drops['no_route'],1)
        self.assertEqual(received,[])

    def test_ttl_and_local_delivery(self):
        net,received = self.network()
        net.send_udp('a','d',123,9000,b'expired',ttl=1)
        net.sim.run()
        self.assertEqual(net.drops['ttl'],1)
        self.assertEqual(received,[])
        net.send_udp('d','d',123,9000,b'local',ttl=1)
        net.sim.run()
        self.assertEqual(received[0][0].ttl,1)
        net.send_udp('a','d',123,9000,b'last hop',ttl=2)
        net.sim.run()
        self.assertEqual(received[1][0].ttl,1)

    def test_udp_validation_and_unbound_port(self):
        net,received = self.network()
        packet=encapsulate(Datagram(123,9000,b'hello'),net.address('a'),net.address('d'))
        corrupt=replace(packet,payload=packet.payload[:-1]+b'!')
        net.send_packet('a',corrupt)
        net.send_udp('a','d',123,9001,b'no listener')
        net.sim.run()
        self.assertEqual(net.drops,{'invalid_udp':1,'unbound_port':1})
        self.assertEqual(received,[])
        self.assertFalse(net.send_packet('a',replace(packet,destination='192.0.2.99')))
        self.assertEqual(net.drops['unknown_destination'],1)

    def test_mtu_and_source_validation(self):
        net,received = self.network()
        self.assertFalse(net.send_udp('a','d',123,9000,b'x'*1473))
        self.assertEqual(net.drops['mtu'],1)
        self.assertTrue(net.send_udp('a','d',123,9000,b'x'*1472))
        net.sim.run()
        self.assertEqual(len(received[0][1].payload),1472)
        with self.assertRaises(ValueError):
            net.send_packet('a',IPv4Packet(net.address('b'),net.address('d'),b'x'))

    def test_bounded_arp_queue_and_timeout(self):
        net,received = self.network(queue_limit=1,retry=2,attempts=1,latency=3)
        self.assertTrue(net.send_udp('a','d',123,9000,b'pending'))
        self.assertFalse(net.send_udp('a','d',123,9000,b'overflow'))
        net.sim.run()
        iface,_=net.interface('a','b')
        self.assertEqual(iface.queued,0)
        self.assertGreaterEqual(iface.dropped,2)
        self.assertEqual(received,[])
        self.assertEqual(net.drops['interface_rejected'],1)

    def test_invalid_setup_does_not_mutate(self):
        net=NetworkStack()
        net.add_node('a','192.0.2.1')
        net.add_node('b','192.0.2.2')
        for address in ('192.0.2.1','10.0.0.1','0.0.0.0','224.0.0.1'):
            with self.assertRaises(ValueError): net.add_node('c',address)
        with self.assertRaises(ValueError): net.connect('a','b',bandwidth=0)
        self.assertEqual(net.topology.nodes,{})
        net.connect('a','b')
        with self.assertRaises(ValueError): net.connect('b','a')
        with self.assertRaises(ValueError): net.bind('a',0,print)
        net.bind('a',1,print)
        with self.assertRaises(ValueError): net.bind('a',1,print)

    def test_ordinary_arp_host_keeps_source_restriction(self):
        topology=Topology()
        a=ARPHost(topology,'a','b','192.0.2.1',bytes.fromhex('020000000001'),lambda p:None)
        p=IPv4Packet('192.0.2.3','192.0.2.2',b'x')
        with self.assertRaises(ValueError): a.send_via(p,'192.0.2.2')
        with self.assertRaises(ValueError): a.send(p)

    def test_reject_extra_ipv4_ethernet_payload(self):
        net,received=self.network()
        iface,_=net.interface('b','a')
        peer,_=net.interface('a','b')
        packet=encapsulate(Datagram(123,9000,b'x'*30),net.address('a'),net.address('d'))
        frame=EthernetFrame(iface.mac,peer.mac,0x0800,packet.encode()+b'extra')
        net.topology.send(peer.name,iface.name,frame.encode())
        net.sim.run()
        self.assertEqual(iface.invalid,1)
        self.assertEqual(received,[])


if __name__=='__main__': unittest.main()
