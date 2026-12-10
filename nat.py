"""Stateful simulated one-to-one IPv4 NAT for experimental protocol 253."""
import argparse
from dataclasses import dataclass, replace
from ipaddress import IPv4Address, IPv4Network
from math import isfinite
from time import monotonic
from ipv4 import IPv4Packet, PROTOCOL


class NATError(ValueError):
    pass


@dataclass(frozen=True)
class Mapping:
    private: str
    public: str
    last_seen: float


class NAT:
    """Single-threaded dynamic address pool; no port translation or OS changes."""
    def __init__(self, private_network, public_pool, timeout=60, clock=monotonic):
        self.network = IPv4Network(private_network)
        self.pool = tuple(str(IPv4Address(a)) for a in public_pool)
        if not self.pool or len(set(self.pool)) != len(self.pool):
            raise ValueError('public pool must be nonempty and unique')
        if any(IPv4Address(a) in self.network or IPv4Address(a).is_multicast or IPv4Address(a).is_unspecified or a == '255.255.255.255' for a in self.pool):
            raise ValueError('invalid public address')
        if not isfinite(timeout) or timeout <= 0:
            raise ValueError('timeout must be positive and finite')
        self.timeout, self.clock = timeout, clock
        self._private, self._public = {}, {}

    @property
    def mappings(self):
        self.expire()
        return tuple(self._private.values())

    def expire(self):
        now = self.clock()
        for key, entry in list(self._private.items()):
            if now - entry.last_seen >= self.timeout:
                del self._private[key]
                del self._public[entry.public]

    def _packet(self, raw):
        packet = IPv4Packet.decode(raw)
        if packet.protocol != PROTOCOL:
            raise NATError('unsupported transport checksum semantics')
        if packet.fragment_offset or packet.more_fragments:
            raise NATError('reassemble before NAT')
        return packet

    def _refresh(self, private, public):
        entry = Mapping(private, public, self.clock())
        self._private[private] = self._public[public] = entry

    def outbound(self, raw):
        p = self._packet(raw)
        if IPv4Address(p.source) not in self.network or IPv4Address(p.destination) in self.network or p.destination in self.pool:
            raise NATError('invalid outbound direction')
        self.expire()
        entry = self._private.get(p.source)
        public = entry.public if entry else next((a for a in self.pool if a not in self._public), None)
        if public is None:
            raise NATError('address pool exhausted')
        result = replace(p, source=public).encode()
        self._refresh(p.source, public)
        return result

    def inbound(self, raw):
        p = self._packet(raw)
        if IPv4Address(p.source) in self.network or p.source in self.pool:
            raise NATError('invalid inbound direction')
        self.expire()
        entry = self._public.get(p.destination)
        if entry is None:
            raise NATError('no active mapping')
        result = replace(p, destination=entry.private).encode()
        self._refresh(entry.private, entry.public)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--private', default='10.0.0.2')
    parser.add_argument('--public', default='192.0.2.10')
    args = parser.parse_args()
    nat = NAT('10.0.0.0/24', [args.public])
    outgoing = IPv4Packet.decode(nat.outbound(IPv4Packet(args.private, '198.51.100.1', b'Hello').encode()))
    incoming = IPv4Packet.decode(nat.inbound(IPv4Packet(outgoing.destination, outgoing.source, outgoing.payload).encode()))
    print(f'{args.private} -> {outgoing.source} -> {incoming.destination}')


if __name__ == '__main__':
    main()
