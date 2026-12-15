"""RFC 826 Ethernet/IPv4 ARP and bounded simulated host resolution."""
from dataclasses import dataclass
from ipaddress import IPv4Address
import struct
from ethernet import EthernetFrame
from ipv4 import IPv4Packet

WIRE = struct.Struct('!HHBBH6s4s6s4s')
BROADCAST = b'\xff' * 6
ZERO = bytes(6)


def individual(mac):
    return isinstance(mac, bytes) and len(mac) == 6 and mac != ZERO and not mac[0] & 1


@dataclass(frozen=True)
class ARPPacket:
    operation: int
    sender_mac: bytes
    sender_ip: str
    target_mac: bytes
    target_ip: str

    def encode(self):
        if self.operation not in (1, 2) or not individual(self.sender_mac):
            raise ValueError('invalid ARP sender or operation')
        if not isinstance(self.target_mac, bytes) or len(self.target_mac) != 6:
            raise ValueError('invalid target MAC')
        return WIRE.pack(1, 0x0800, 6, 4, self.operation, self.sender_mac,
                         IPv4Address(self.sender_ip).packed, self.target_mac,
                         IPv4Address(self.target_ip).packed)

    @classmethod
    def decode(cls, raw):
        if not isinstance(raw, bytes) or len(raw) < WIRE.size:
            raise ValueError('truncated ARP')
        hw, proto, hl, pl, op, sm, si, tm, ti = WIRE.unpack_from(raw)
        if (hw, proto, hl, pl) != (1, 0x0800, 6, 4):
            raise ValueError('unsupported ARP format')
        packet = cls(op, sm, str(IPv4Address(si)), tm, str(IPv4Address(ti)))
        packet.encode()
        return packet


class ARPHost:
    """Single-interface host; caller supplies an on-link next hop implicitly."""
    def __init__(self, net, name, port, ip, mac, receive, *, aging=300,
                 retry=20, attempts=3, capacity=64, queue_limit=64, transit=None):
        if not individual(mac) or not callable(receive) or (transit is not None and not callable(transit)):
            raise ValueError('invalid interface')
        if any(type(x) is not int or x <= 0 for x in (aging, retry, attempts, capacity, queue_limit)):
            raise ValueError('invalid limits')
        self.net, self.name, self.port = net, name, port
        self.ip, self.mac = str(IPv4Address(ip)), mac
        self.receive = receive
        self.transit = transit
        self.aging, self.retry, self.attempts = aging, retry, attempts
        self.capacity, self.queue_limit = capacity, queue_limit
        self._cache, self._pending = {}, {}
        self.queued = self.dropped = self.invalid = 0
        net.add_node(name, self._receive)

    def cache(self):
        for ip, (_, expiry) in list(self._cache.items()):
            if expiry <= self.net.sim.now:
                del self._cache[ip]
        return {ip: mac for ip, (mac, _) in self._cache.items()}

    def _emit(self, mac, kind, payload):
        if not self.net.send(self.name, self.port, EthernetFrame(mac, self.mac, kind, payload).encode()):
            self.dropped += 1
            return False
        return True

    def send(self, packet):
        raw = packet.encode()
        if packet.source != self.ip or len(raw) > 1500:
            raise ValueError('invalid local IPv4 packet or MTU')
        ip = str(IPv4Address(packet.destination))
        addr = IPv4Address(ip)
        if addr.is_multicast or addr.is_unspecified or ip == '255.255.255.255' or ip == self.ip:
            raise ValueError('only remote unicast supported')
        return self.send_via(packet, ip)

    def send_via(self, packet, next_hop):
        """Resolve an explicit on-link IPv4 next hop without rewriting IP addresses.

        An interface with a transit callback may transmit forwarded packets.
        Ordinary hosts retain the local-source restriction.
        """
        raw = packet.encode()
        if (self.transit is None and packet.source != self.ip) or len(raw) > 1500:
            raise ValueError('invalid source or MTU')
        addr = IPv4Address(next_hop)
        ip = str(addr)
        if addr.is_multicast or addr.is_unspecified or ip in ('255.255.255.255', self.ip):
            raise ValueError('invalid next hop')
        mac = self.cache().get(ip)
        if mac is not None:
            return self._emit(mac, 0x0800, raw)
        if self.queued >= self.queue_limit:
            self.dropped += 1
            return False
        if ip in self._pending:
            self._pending[ip].append(raw)
            self.queued += 1
        else:
            queue = [raw]
            self._pending[ip] = queue
            self.queued += 1
            self._request(ip, queue, self.attempts)
        return True

    def _request(self, ip, queue, remaining):
        if self._pending.get(ip) is not queue:
            return
        if not remaining:
            del self._pending[ip]
            self.queued -= len(queue)
            self.dropped += len(queue)
            return
        self._emit(BROADCAST, 0x0806, ARPPacket(1, self.mac, self.ip, ZERO, ip).encode())
        self.net.sim.schedule(self.retry, self._request, ip, queue, remaining-1)

    def _learn(self, ip, mac):
        self.cache()
        self._cache.pop(ip, None)
        if len(self._cache) >= self.capacity:
            del self._cache[next(iter(self._cache))]
        self._cache[ip] = (mac, self.net.sim.now + self.aging)
        queue = self._pending.pop(ip, [])
        self.queued -= len(queue)
        for raw in queue:
            self._emit(mac, 0x0800, raw)

    def _receive(self, ingress, raw):
        try:
            if ingress != self.port:
                raise ValueError('wrong ingress')
            frame = EthernetFrame.decode(raw)
            if frame.destination not in (self.mac, BROADCAST):
                return
            if frame.ethertype == 0x0806:
                p = ARPPacket.decode(frame.payload)
                if p.sender_mac != frame.source:
                    raise ValueError('sender mismatch')
                if p.target_ip != self.ip or p.sender_ip == self.ip:
                    return
                sender = IPv4Address(p.sender_ip)
                if sender.is_multicast or sender.is_unspecified or p.sender_ip == '255.255.255.255':
                    return
                if p.operation == 1:
                    self._learn(p.sender_ip, p.sender_mac)
                    self._emit(p.sender_mac, 0x0806, ARPPacket(2, self.mac, self.ip, p.sender_mac, p.sender_ip).encode())
                elif (frame.destination == self.mac and p.target_mac == self.mac
                      and p.sender_ip in self._pending):
                    self._learn(p.sender_ip, p.sender_mac)
            elif frame.ethertype == 0x0800 and frame.destination == self.mac:
                length = int.from_bytes(frame.payload[2:4], 'big')
                if self.transit is not None and len(frame.payload) not in (length, max(46, length)):
                    raise ValueError('invalid IPv4 Ethernet payload length')
                packet = IPv4Packet.decode(frame.payload[:length])
                if packet.destination == self.ip:
                    self.receive(packet)
                elif self.transit is not None:
                    self.transit(packet)
        except ValueError:
            self.invalid += 1


if __name__ == '__main__':
    from topology import Topology
    from learning_switch import LearningSwitch
    net = Topology()
    a = ARPHost(net, 'a', 'sw', '192.0.2.1', bytes.fromhex('020000000001'), print)
    b = ARPHost(net, 'b', 'sw', '192.0.2.2', bytes.fromhex('020000000002'), lambda p: print(net.sim.now, p.payload))
    LearningSwitch(net, 'sw', ('a', 'b'))
    for host in ('a', 'b'):
        net.connect(host, 'sw', bandwidth=512)
    a.send(IPv4Packet(a.ip, b.ip, b'hello'))
    net.sim.run()
