"""Tier 2.1: IPv4 fixed-header packet codec (RFC 791 wire layout)."""
import ipaddress
import struct
from dataclasses import dataclass

HEADER = struct.Struct('!BBHHHBBH4s4s')
MAX_PAYLOAD = 65535 - HEADER.size
DEFAULT_CLIENT_IP = '192.0.2.2'
DEFAULT_SERVER_IP = '192.0.2.1'
PROTOCOL = 253  # experimental protocol


def checksum(data: bytes) -> int:
    if len(data) % 2:
        data += b'\0'
    total = sum(int.from_bytes(data[i:i+2], 'big') for i in range(0, len(data), 2))
    while total >> 16:
        total = (total & 0xffff) + (total >> 16)
    return (~total) & 0xffff


@dataclass(frozen=True)
class IPv4Packet:
    source: str
    destination: str
    payload: bytes
    ttl: int = 64
    protocol: int = PROTOCOL
    identification: int = 0

    fragment_offset: int = 0  # units of eight bytes
    more_fragments: bool = False
    dont_fragment: bool = False

    def _fragment_field(self):
        if not 0 <= self.fragment_offset <= 8191:
            raise ValueError('invalid fragment offset')
        if self.dont_fragment and (self.fragment_offset or self.more_fragments):
            raise ValueError('DF conflicts with fragmentation')
        if self.more_fragments and (not self.payload or len(self.payload) % 8):
            raise ValueError('non-final fragment must be eight-byte aligned')
        if self.fragment_offset and not self.payload:
            raise ValueError('empty fragment')
        if self.fragment_offset * 8 + len(self.payload) > MAX_PAYLOAD:
            raise ValueError('fragment exceeds datagram limit')
        return self.fragment_offset | (0x2000 if self.more_fragments else 0) | (0x4000 if self.dont_fragment else 0)

    def encode(self) -> bytes:
        if not isinstance(self.payload, bytes) or len(self.payload) > MAX_PAYLOAD:
            raise ValueError('invalid IPv4 payload')
        if not 1 <= self.ttl <= 255 or not 0 <= self.protocol <= 255 or not 0 <= self.identification <= 65535:
            raise ValueError('invalid IPv4 header field')
        src = ipaddress.IPv4Address(self.source).packed
        dst = ipaddress.IPv4Address(self.destination).packed
        header = HEADER.pack(0x45, 0, HEADER.size + len(self.payload), self.identification, self._fragment_field(), self.ttl, self.protocol, 0, src, dst)
        return header[:10] + checksum(header).to_bytes(2, 'big') + header[12:] + self.payload

    @classmethod
    def decode(cls, data: bytes):
        if len(data) < HEADER.size:
            raise ValueError('truncated IPv4 header')
        vi, tos, length, ident, frag, ttl, proto, check, src, dst = HEADER.unpack_from(data)
        if vi != 0x45 or tos != 0 or frag & 0x8000 or ttl == 0 or length != len(data):
            raise ValueError('unsupported or malformed IPv4 header')
        if checksum(data[:HEADER.size]) != 0:
            raise ValueError('IPv4 header checksum mismatch')
        packet = cls(str(ipaddress.IPv4Address(src)), str(ipaddress.IPv4Address(dst)), bytes(data[HEADER.size:]), ttl, proto, ident, frag & 0x1fff, bool(frag & 0x2000), bool(frag & 0x4000))
        packet._fragment_field()
        return packet
