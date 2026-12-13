"""MVP 7.0: IPv4 UDP over routed Ethernet and per-link ARP interfaces."""
from dataclasses import replace
from ipaddress import IPv4Address, IPv4Network
from arp import ARPHost
from dynamic_routing import LinkState
from learning_switch import LearningSwitch
from topology import Topology
from ipv4 import IPv4Packet
from udp import Datagram, encapsulate, decapsulate


class NetworkStack:
    """Deterministic IPv4 unicast stack with explicit per-link next hops.

    Nodes have a stable application IP; each point-to-point link receives two
    distinct addresses from reserved 10/8. Optional switches bridge the link.
    The graph is centralized, with atomically installed delayed routing tables.
    All topology mutations must go through this adapter.
    """
    def __init__(self, sim=None, *, convergence=3):
        if type(convergence) is not int or convergence < 0:
            raise ValueError('invalid convergence delay')
        self.topology = Topology(sim)
        self.sim = self.topology.sim
        self.convergence = convergence
        self._graph = LinkState()
        self._addresses = {}
        self._owners = {}
        self._handlers = {}
        self._links = {}
        self._interfaces = {}
        self._tables = {}
        self._event = None
        self.generation = 0
        self.delivered = 0
        self.drops = {}

    def _drop(self, reason):
        self.drops[reason] = self.drops.get(reason, 0) + 1
        return False

    def add_node(self, name, address):
        ip = IPv4Address(address)
        if (ip in IPv4Network('10.0.0.0/8') or ip.is_multicast or ip.is_unspecified
                or ip.is_loopback or ip.is_reserved or ip.is_link_local or str(ip) in self._owners):
            raise ValueError('invalid or duplicate application IPv4 address')
        if len(self._addresses) >= 256:
            raise ValueError('node limit')
        self._graph.add(name)
        self._addresses[name] = str(ip)
        self._owners[str(ip)] = name
        self._handlers[name] = {}
        self._changed()

    def address(self, node):
        return self._addresses[node]

    def bind(self, node, port, handler):
        handlers = self._handlers[node]
        if type(port) is not int or not 1 <= port <= 65535 or port in handlers or not callable(handler):
            raise ValueError('invalid or duplicate UDP binding')
        handlers[port] = handler

    def connect(self, a, b, *, cost=1, switched=False, latency=1, bandwidth=512, capacity=64,
                aging=300, retry=20, attempts=3, queue_limit=64):
        key = self._key(a, b)
        if key in self._links or len(self._links) >= 4096:
            raise ValueError('duplicate link or link limit')
        if (type(cost) is not int or cost <= 0 or type(switched) is not bool
                or type(latency) is not int or latency < 0
                or any(type(v) is not int or v <= 0 for v in (bandwidth, capacity, aging, retry, attempts, queue_limit))):
            raise ValueError('invalid link parameters')
        index = len(self._links)
        names = ('if%d-a' % index, 'if%d-b' % index)
        switch = 'sw%d' % index
        ips = tuple(str(IPv4Address(int(IPv4Address('10.0.0.0')) + 4*index+i)) for i in (1,2))
        for i, (node, peer) in enumerate(((a,b),(b,a))):
            mac = b'\x02' + (2*index+i+1).to_bytes(5,'big')
            # Both local interface and transit packets go through the node's IP layer.
            callback = lambda packet, node=node: self._ingress(node, packet)
            interface = ARPHost(self.topology, names[i], switch if switched else names[1-i],
                                ips[i], mac, callback, transit=callback, aging=aging,
                                retry=retry, attempts=attempts, queue_limit=queue_limit)
            self._interfaces[node,peer] = (interface, ips[1-i])
        if switched:
            LearningSwitch(self.topology, switch, names)
            physical = tuple((name,switch) for name in names)
        else:
            physical = (names,)
        for x,y in physical:
            self.topology.connect(x,y,latency=latency,bandwidth=bandwidth,capacity=capacity)
        self._links[key] = (cost, True, physical)
        self._graph.set_link(a,b,cost)
        self._changed()

    def _key(self,a,b):
        if a == b or a not in self._addresses or b not in self._addresses:
            raise ValueError('invalid endpoints')
        return tuple(sorted((a,b)))

    def set_link(self,a,b,online):
        key = self._key(a,b)
        if key not in self._links or type(online) is not bool:
            raise ValueError('invalid link state')
        cost,old,physical = self._links[key]
        if online == old:
            return
        for x,y in physical:
            self.topology.set_link(x,y,online)
        self._links[key] = (cost,online,physical)
        self._graph.set_link(a,b,cost if online else None)
        self._changed()

    def set_cost(self,a,b,cost):
        key = self._key(a,b)
        if key not in self._links or type(cost) is not int or cost <= 0:
            raise ValueError('invalid cost')
        old,online,physical = self._links[key]
        if cost != old:
            self._links[key] = (cost,online,physical)
            if online:
                self._graph.set_link(a,b,cost)
                self._changed()

    def _changed(self):
        if self._event is not None:
            self.sim.cancel(self._event)
        self._event = self.sim.schedule(self.convergence,self._install)

    def _install(self):
        self._event = None
        self._tables = {n:self._graph.shortest(n) for n in self._addresses}
        self.generation += 1

    def route(self,source,destination):
        if source not in self._addresses or destination not in self._addresses:
            raise ValueError('unknown node')
        return self._tables.get(source,{}).get(destination)

    def interface(self,node,peer):
        """Inspect the real ARP interface and its next-hop IPv4 address."""
        return self._interfaces[node,peer]

    def send_udp(self,source,destination,source_port,destination_port,payload,*,ttl=64):
        packet = encapsulate(Datagram(source_port,destination_port,payload),
                             self.address(source),self.address(destination),ttl=ttl)
        return self.send_packet(source,packet)

    def send_packet(self,source,packet):
        """Submit a locally sourced packet; success is not a delivery ACK."""
        if not isinstance(packet,IPv4Packet) or packet.source != self.address(source):
            raise ValueError('invalid local source')
        return self._forward(source,packet,transit=False)

    def _ingress(self,node,packet):
        self._forward(node,packet,transit=True)

    def _forward(self,node,packet,*,transit):
        if len(packet.encode()) > 1500:
            return self._drop('mtu')
        destination = self._owners.get(packet.destination)
        if destination is None:
            return self._drop('unknown_destination')
        if destination == node:
            try:
                datagram = decapsulate(packet)
            except ValueError:
                return self._drop('invalid_udp')
            handler = self._handlers[node].get(datagram.destination_port)
            if handler is None:
                return self._drop('unbound_port')
            self.delivered += 1
            # Isolate application exceptions from ARP's wire-parser error handler.
            self.sim.schedule(0,handler,packet,datagram)
            return True
        if transit:
            if packet.ttl <= 1:
                return self._drop('ttl')
            packet = replace(packet,ttl=packet.ttl-1)
        route = self.route(node,destination)
        if route is None:
            return self._drop('no_route')
        peer = route[1][1]
        if not self._links[self._key(node,peer)][1]:
            return self._drop('link_down')
        interface,next_hop = self.interface(node,peer)
        if not interface.send_via(packet,next_hop):
            return self._drop('interface_rejected')
        return True


def demo():
    net = NetworkStack()
    for i,node in enumerate('abcd',1):
        net.add_node(node,'192.0.2.%d' % i)
    for a,b,c in [('a','b',1),('b','d',1),('a','c',2),('c','d',2)]:
        net.connect(a,b,cost=c,switched=(a=='a' and b=='b'))
    net.bind('d',9000,lambda p,d: print('received',net.sim.now,p.source,p.destination,p.ttl,d.payload))
    net.sim.run()
    print('route',net.route('a','d'))
    net.send_udp('a','d',8000,9000,b'first')
    net.sim.run()
    print('first-hop ARP',net.interface('a','b')[0].cache())
    net.set_link('b','d',False)
    net.sim.run()
    print('failover',net.route('a','d'))
    net.send_udp('a','d',8000,9000,b'second')
    net.sim.run()
    net.set_link('b','d',True)
    net.sim.run()
    print('recovered',net.route('a','d'))


if __name__ == '__main__':
    demo()
