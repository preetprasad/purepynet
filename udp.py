"""Tier 3.1: UDP datagrams encapsulated in simulated IPv4 packets."""
import struct
from dataclasses import dataclass
from ipaddress import IPv4Address
from ipv4 import IPv4Packet, MAX_PAYLOAD as IP_MAX_PAYLOAD, checksum

PROTOCOL = 17
HEADER = struct.Struct('!HHHH')
MAX_PAYLOAD = IP_MAX_PAYLOAD - HEADER.size


def _port(value):
    if type(value) is not int or not 0 <= value <= 65535:
        raise ValueError('UDP port must be 0..65535')
    return value


def pseudo_header(source, destination, length):
    return struct.pack('!4s4sBBH', IPv4Address(source).packed,
                       IPv4Address(destination).packed, 0, PROTOCOL, length)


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
        value = checksum(pseudo_header(source, destination, length) + raw) or 0xffff
        return raw[:6] + value.to_bytes(2, 'big') + raw[8:]

    @classmethod
    def decode(cls, raw, source, destination, *, allow_zero_checksum=False):
        if not isinstance(raw, bytes) or not HEADER.size <= len(raw) <= IP_MAX_PAYLOAD:
            raise ValueError('invalid UDP datagram size')
        src, dst, length, check = HEADER.unpack_from(raw)
        if length != len(raw):
            raise ValueError('UDP length mismatch')
        pseudo = pseudo_header(source, destination, length)
        if check == 0:
            if not allow_zero_checksum:
                raise ValueError('UDP checksum required')
        elif checksum(pseudo + raw) != 0:
            raise ValueError('UDP checksum mismatch')
        return cls(src, dst, raw[HEADER.size:])


def encapsulate(datagram, source, destination, *, ttl=64, identification=0):
    return IPv4Packet(source, destination, datagram.encode(source, destination),
                      ttl=ttl, protocol=PROTOCOL, identification=identification)


def decapsulate(packet, *, allow_zero_checksum=False):
    if packet.protocol != PROTOCOL or packet.fragment_offset or packet.more_fragments:
        raise ValueError('expected complete IPv4 UDP packet')
    return Datagram.decode(packet.payload, packet.source, packet.destination,
                           allow_zero_checksum=allow_zero_checksum)


class Dispatcher:
    """Local port registry; no per-peer sessions, ACKs or retransmissions."""
    def __init__(self, address):
        self.address = str(IPv4Address(address))
        self._handlers = {}

    def bind(self, port, handler):
        if _port(port) == 0 or port in self._handlers or not callable(handler):
            raise ValueError('invalid or already bound UDP service')
        self._handlers[port] = handler

    def unbind(self, port):
        del self._handlers[port]

    def deliver(self, raw):
        """Return handler result or None for an unbound port/other destination."""
        packet = IPv4Packet.decode(raw)
        datagram = decapsulate(packet)
        if packet.destination != self.address:
            return None
        handler = self._handlers.get(datagram.destination_port)
        return None if handler is None else handler(packet, datagram)


def echo(packet, datagram):
    """An application service, not a transport-level acknowledgement."""
    return encapsulate(Datagram(datagram.destination_port, datagram.source_port, datagram.payload),
                       packet.destination, packet.source, identification=packet.identification).encode()
