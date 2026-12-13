"""Ethernet II frames with explicit padding and little-endian wire FCS."""
from dataclasses import dataclass


def mac_bytes(text):
    if not isinstance(text, str):
        raise ValueError('MAC must be colon-separated hexadecimal')
    parts = text.split(':')
    if len(parts) != 6 or any(len(p) != 2 or any(c not in '0123456789abcdefABCDEF' for c in p) for p in parts):
        raise ValueError('invalid MAC address')
    return bytes(int(p, 16) for p in parts)


def fcs(data):
    """Reflected IEEE CRC-32, computed without a CRC library."""
    crc = 0xffffffff
    for octet in data:
        crc ^= octet
        for _ in range(8):
            crc = (crc >> 1) ^ (0xedb88320 if crc & 1 else 0)
    return (crc ^ 0xffffffff).to_bytes(4, 'little')


@dataclass(frozen=True)
class EthernetFrame:
    destination: bytes
    source: bytes
    ethertype: int
    payload: bytes

    def __post_init__(self):
        if any(not isinstance(a, bytes) or len(a) != 6 for a in (self.destination, self.source)):
            raise ValueError('MAC addresses must be six bytes')
        if self.source[0] & 1:
            raise ValueError('source MAC must be individual')
        if type(self.ethertype) is not int or not 0x0600 <= self.ethertype <= 0xffff or self.ethertype in (0x8100, 0x88a8):
            raise ValueError('unsupported EtherType')
        if not isinstance(self.payload, bytes) or len(self.payload) > 1500:
            raise ValueError('invalid payload')

    def encode(self):
        body = self.destination + self.source + self.ethertype.to_bytes(2, 'big') + self.payload.ljust(46, b'\0')
        return body + fcs(body)

    @classmethod
    def decode(cls, raw):
        if not isinstance(raw, bytes) or not 64 <= len(raw) <= 1518:
            raise ValueError('invalid frame length')
        if fcs(raw[:-4]) != raw[-4:]:
            raise ValueError('FCS mismatch')
        return cls(raw[:6], raw[6:12], int.from_bytes(raw[12:14], 'big'), raw[14:-4])


if __name__ == '__main__':
    from topology import Topology
    net = Topology()
    net.add_node('a', lambda src, raw: None)
    net.add_node('b', lambda src, raw: print(net.sim.now, EthernetFrame.decode(raw).payload[:5]))
    net.connect('a', 'b', latency=2, bandwidth=8)
    frame = EthernetFrame(mac_bytes('ff:ff:ff:ff:ff:ff'), mac_bytes('02:00:00:00:00:01'), 0x0800, b'hello')
    net.send('a', 'b', frame.encode())
    net.sim.run()
