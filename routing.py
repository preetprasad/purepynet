"""Simulated IPv4 forwarding; no operating-system routes are modified."""
import argparse
from dataclasses import dataclass, replace
from ipaddress import IPv4Address, IPv4Network
from ipv4 import IPv4Packet


@dataclass(frozen=True)
class Route:
    network: IPv4Network
    interface: str
    next_hop: IPv4Address = None
    metric: int = 0

    def __post_init__(self):
        object.__setattr__(self, 'network', IPv4Network(self.network))
        if self.next_hop is not None:
            object.__setattr__(self, 'next_hop', IPv4Address(self.next_hop))
        if not isinstance(self.interface, str) or not self.interface.strip():
            raise ValueError('interface required')
        if type(self.metric) is not int or self.metric < 0:
            raise ValueError('invalid metric')


class RoutingTable:
    def __init__(self, routes=()):
        self.routes = tuple(routes)
        if not all(isinstance(r, Route) for r in self.routes):
            raise TypeError('expected Route objects')

    def lookup(self, destination):
        address = IPv4Address(destination)
        return min((r for r in self.routes if address in r.network),
                   key=lambda r: (-r.network.prefixlen, r.metric), default=None)


@dataclass(frozen=True)
class Forwarded:
    packet: bytes
    interface: str
    next_hop: IPv4Address


class ForwardingError(ValueError):
    pass


class TTLExpired(ForwardingError):
    pass


class NoRoute(ForwardingError):
    pass


def forward(raw: bytes, table: RoutingTable) -> Forwarded:
    """Validate ingress packet, decrement TTL once, and serialize for egress."""
    packet = IPv4Packet.decode(raw)
    if packet.ttl <= 1:
        raise TTLExpired('TTL expired')
    route = table.lookup(packet.destination)
    if route is None:
        raise NoRoute('no route to destination')
    return Forwarded(replace(packet, ttl=packet.ttl - 1).encode(),
                     route.interface, route.next_hop or IPv4Address(packet.destination))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination')
    parser.add_argument('--ttl', type=int, default=64)
    parser.add_argument('--route', action='append', nargs=2, metavar=('CIDR', 'INTERFACE'), required=True)
    args = parser.parse_args()
    try:
        table = RoutingTable(Route(network, interface) for network, interface in args.route)
        result = forward(IPv4Packet('192.0.2.2', args.destination, b'Hello', ttl=args.ttl).encode(), table)
    except ValueError as exc:
        parser.exit(1, f'{exc}\n')
    print(f'{result.interface} next-hop={result.next_hop} ttl={IPv4Packet.decode(result.packet).ttl}')


if __name__ == '__main__':
    main()
