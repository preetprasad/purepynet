"""UDP over ordinary IPv6 packets (RFC 768 and RFC 8200)."""
import struct
from dataclasses import dataclass
from ipv6 import IPv6Packet, MAX_PAYLOAD as IP_MAX_PAYLOAD, _address
from ipv4 import checksum
from udp import HEADER, PROTOCOL, _port

MAX_PAYLOAD = IP_MAX_PAYLOAD - HEADER.size


def pseudo_header(source, destination, length):
    if type(length) is not int or not HEADER.size <= length <= IP_MAX_PAYLOAD:
        raise ValueError('invalid UDP length')
    return struct.pack('!16s16sI3xB', _address(source).packed,
                       _address(destination).packed, length, PROTOCOL)


@dataclass(frozen=True)
class Datagram:
    source_port: int
    destination_port: int
    payload: bytes = b''

    def encode(self, source, destination):
        _port(self.source_port)
        _port(self.destination_port)
        if not isinstance(self.payload, bytes) or len(self.payload) > MAX_PAYLOAD:
            raise ValueError('invalid UDP payload')
        length = HEADER.size + len(self.payload)
        raw = HEADER.pack(self.source_port, self.destination_port, length, 0) + self.payload
        check = checksum(pseudo_header(source, destination, length) + raw) or 0xffff
        return raw[:6] + struct.pack('!H', check) + raw[8:]

    @classmethod
    def decode(cls, raw, source, destination):
        if not isinstance(raw, bytes) or not HEADER.size <= len(raw) <= IP_MAX_PAYLOAD:
            raise ValueError('invalid UDP datagram size')
        src, dst, length, check = HEADER.unpack_from(raw)
        if length != len(raw) or not check:
            raise ValueError('UDP length mismatch or missing checksum')
        if checksum(pseudo_header(source, destination, length) + raw):
            raise ValueError('UDP checksum mismatch')
        return cls(src, dst, raw[HEADER.size:])


def encapsulate(datagram, source, destination, *, hop_limit=64):
    return IPv6Packet(source, destination, datagram.encode(source, destination),
                      next_header=PROTOCOL, hop_limit=hop_limit)


def decapsulate(packet):
    if packet.next_header != PROTOCOL:
        raise ValueError('expected direct IPv6 UDP payload')
    return Datagram.decode(packet.payload, packet.source, packet.destination)


if __name__ == '__main__':
    from ndp import NDHost
    from topology import Topology
    from learning_switch import LearningSwitch
    net = Topology()
    a = NDHost(net, 'a', 'sw', '2001:db8::1', bytes.fromhex('020000000001'), lambda p: None)
    b = NDHost(net, 'b', 'sw', '2001:db8::2', bytes.fromhex('020000000002'),
               lambda p: print(net.sim.now, decapsulate(p)))
    LearningSwitch(net, 'sw', ('a', 'b'))
    for host in ('a', 'b'):
        net.connect(host, 'sw', bandwidth=1024)
    a.send(encapsulate(Datagram(1234, 5678, b'hello'), a.ip, b.ip))
    net.sim.run()
