"""Educational IPv6 PMTU discovery with correlated ICMPv6 Packet Too Big feedback."""
import struct
from collections import OrderedDict
from ipv6 import IPv6Packet
from ndp import checksum
from udp6 import Datagram, encapsulate


def packet_too_big(router, packet, mtu):
    if type(mtu) is not int or not 1280 <= mtu <= 65575:
        raise ValueError('unsupported link MTU')
    raw = struct.pack('!BBHI', 2, 0, 0, mtu) + packet.encode()[:1232]
    raw = raw[:2] + struct.pack('!H', checksum(router, packet.source, raw)) + raw[4:]
    return IPv6Packet(router, packet.source, raw, 58)


class PathMTU:
    def __init__(self, source, clock, *, initial=1500, lifetime=600, capacity=64):
        self.source = IPv6Packet(source, source, b'').source
        if not 1280 <= initial <= 65575 or lifetime <= 0 or capacity <= 0:
            raise ValueError('invalid limits')
        self.clock, self.initial, self.lifetime, self.capacity = clock, initial, lifetime, capacity
        self.paths, self.sent = OrderedDict(), OrderedDict()

    def _put(self, table, key, value):
        table[key] = value
        table.move_to_end(key)
        while len(table) > self.capacity:
            table.popitem(last=False)

    def mtu(self, destination):
        destination = IPv6Packet(self.source, destination, b'').destination
        value, expiry = self.paths.get(destination, (self.initial, 0))
        if expiry <= self.clock():
            self.paths.pop(destination, None)
            return self.initial
        return value

    def udp(self, destination, source_port, destination_port, payload):
        packet = encapsulate(Datagram(source_port, destination_port, payload), self.source, destination)
        raw = packet.encode()
        if len(raw) > self.mtu(packet.destination):
            raise ValueError('datagram exceeds path MTU')
        self._put(self.sent, raw[:1232], (len(raw), self.clock() + self.lifetime))
        return packet

    def feedback(self, packet):
        raw = packet.payload
        if packet.destination != self.source or packet.next_header != 58 or len(raw) < 56 or raw[:2] != b'\x02\x00' or checksum(packet.source, packet.destination, raw):
            return False
        mtu = int.from_bytes(raw[4:8], 'big')
        quote = raw[8:]
        size, expiry = self.sent.get(quote, (0, 0))
        if expiry <= self.clock() or not 1280 <= mtu < size:
            return False
        from ipaddress import IPv6Address
        destination = str(IPv6Address(quote[24:40]))
        if mtu >= self.mtu(destination):
            return False
        self._put(self.paths, destination, (mtu, self.clock() + self.lifetime))
        return True


def forward(net, router, next_hop, previous_hop, raw, mtu, router_ip):
    """Simulated raw IPv6 router link; return PTB upstream or forward packet."""
    packet = IPv6Packet.decode(raw)
    if len(raw) > mtu:
        return net.send(router, previous_hop, packet_too_big(router_ip, packet, mtu).encode())
    if packet.hop_limit <= 1:
        return False
    from dataclasses import replace
    return net.send(router, next_hop, replace(packet, hop_limit=packet.hop_limit-1).encode())


def demo():
    from topology import Topology
    from udp6 import decapsulate
    net = Topology()
    path = PathMTU('2001:db8::1', lambda: net.sim.now)
    received = []
    net.add_node('a', lambda _, raw: path.feedback(IPv6Packet.decode(raw)))
    net.add_node('r', lambda src, raw: forward(net, 'r', 'b', src, raw, 1280, '2001:db8::ff'))
    net.add_node('b', lambda _, raw: received.append(decapsulate(IPv6Packet.decode(raw)).payload))
    net.connect('a','r', bandwidth=8192)
    net.connect('r','b', bandwidth=8192)
    dst = '2001:db8::2'
    net.send('a','r',path.udp(dst,1,2,b'x'*1400).encode())
    net.sim.run()
    net.send('a','r',path.udp(dst,1,2,b'x'*1232).encode())
    net.sim.run()
    return path.mtu(dst), [len(x) for x in received]


if __name__ == '__main__':
    print(demo())
