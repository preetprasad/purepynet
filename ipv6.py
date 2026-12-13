"""RFC 8200 IPv6 base header codec; upper-layer bytes remain opaque."""
import ipaddress
import struct
from dataclasses import dataclass

HEADER = struct.Struct('!IHBB16s16s')
MAX_PAYLOAD = 65535
ETHERTYPE = 0x86DD


def _address(value):
    if not isinstance(value, str) or '%' in value:
        raise ValueError('expected unscoped IPv6 address text')
    return ipaddress.IPv6Address(value)


@dataclass(frozen=True)
class IPv6Packet:
    source: str
    destination: str
    payload: bytes
    next_header: int = 253
    hop_limit: int = 64
    traffic_class: int = 0
    flow_label: int = 0

    def __post_init__(self):
        for name in ('source', 'destination'):
            object.__setattr__(self, name, str(_address(getattr(self, name))))
        if not isinstance(self.payload, bytes) or len(self.payload) > MAX_PAYLOAD:
            raise ValueError('invalid IPv6 payload')
        for name, limit in (('next_header', 255), ('hop_limit', 255),
                            ('traffic_class', 255), ('flow_label', 0xfffff)):
            value = getattr(self, name)
            if type(value) is not int or not 0 <= value <= limit:
                raise ValueError('invalid ' + name)

    def encode(self):
        first = (6 << 28) | (self.traffic_class << 20) | self.flow_label
        return HEADER.pack(first, len(self.payload), self.next_header,
                           self.hop_limit, _address(self.source).packed,
                           _address(self.destination).packed) + self.payload

    @classmethod
    def decode(cls, data):
        if not isinstance(data, bytes) or len(data) < HEADER.size:
            raise ValueError('truncated or invalid IPv6 header')
        first, length, nxt, hop, src, dst = HEADER.unpack_from(data)
        if first >> 28 != 6 or len(data) != HEADER.size + length:
            raise ValueError('invalid version or payload length (no jumbograms)')
        return cls(str(ipaddress.IPv6Address(src)), str(ipaddress.IPv6Address(dst)),
                   data[HEADER.size:], nxt, hop, (first >> 20) & 255, first & 0xfffff)

    @classmethod
    def from_ethernet(cls, frame):
        """Remove only minimum-frame Ethernet padding, not arbitrary trailing data."""
        if frame.ethertype != ETHERTYPE or len(frame.payload) < HEADER.size:
            raise ValueError('not an IPv6 Ethernet payload')
        length = HEADER.size + int.from_bytes(frame.payload[4:6], 'big')
        if len(frame.payload) not in (length, max(46, length)):
            raise ValueError('invalid Ethernet IPv6 payload length')
        return cls.decode(frame.payload[:length])


if __name__ == '__main__':
    from ethernet import EthernetFrame, mac_bytes
    from topology import Topology
    net = Topology()
    net.add_node('a', lambda src, raw: None)
    net.add_node('b', lambda src, raw: print(net.sim.now, IPv6Packet.from_ethernet(EthernetFrame.decode(raw)).payload))
    net.connect('a', 'b', bandwidth=512, latency=1)
    packet = IPv6Packet('2001:db8::1', '2001:db8::2', b'hello')
    frame = EthernetFrame(mac_bytes('02:00:00:00:00:02'), mac_bytes('02:00:00:00:00:01'), ETHERTYPE, packet.encode())
    net.send('a', 'b', frame.encode())
    net.sim.run()
