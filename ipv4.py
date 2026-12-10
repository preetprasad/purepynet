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

    def encode(self) -> bytes:
        if not isinstance(self.payload, bytes) or len(self.payload) > MAX_PAYLOAD:
            raise ValueError('invalid IPv4 payload')
        if not 1 <= self.ttl <= 255 or not 0 <= self.protocol <= 255 or not 0 <= self.identification <= 65535:
            raise ValueError('invalid IPv4 header field')
        src = ipaddress.IPv4Address(self.source).packed
        dst = ipaddress.IPv4Address(self.destination).packed
        header = HEADER.pack(0x45, 0, HEADER.size + len(self.payload), self.identification, 0, self.ttl, self.protocol, 0, src, dst)
        return header[:10] + checksum(header).to_bytes(2, 'big') + header[12:] + self.payload

    @classmethod
    def decode(cls, data: bytes):
        if len(data) < HEADER.size:
            raise ValueError('truncated IPv4 header')
        vi, tos, length, ident, frag, ttl, proto, check, src, dst = HEADER.unpack_from(data)
        if vi != 0x45 or tos != 0 or frag != 0 or ttl == 0 or length != len(data):
            raise ValueError('unsupported or malformed IPv4 header')
        if checksum(data[:HEADER.size]) != 0:
            raise ValueError('IPv4 header checksum mismatch')
        return cls(str(ipaddress.IPv4Address(src)), str(ipaddress.IPv4Address(dst)), bytes(data[HEADER.size:]), ttl, proto, ident)
