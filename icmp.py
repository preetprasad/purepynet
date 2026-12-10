"""Simulated ICMPv4 echo and forwarding diagnostics (no raw sockets)."""
import argparse
import struct
from dataclasses import dataclass
from ipaddress import IPv4Address
from ipv4 import IPv4Packet, checksum, HEADER
from routing import forward, TTLExpired, NoRoute, Route, RoutingTable

PROTOCOL = 1


@dataclass(frozen=True)
class Message:
    type: int
    code: int
    rest: bytes
    data: bytes = b''

    def encode(self):
        if len(self.rest) != 4 or (self.type, self.code) not in {(0,0),(8,0),(3,0),(11,0)}:
            raise ValueError('unsupported ICMP message')
        if self.type in (3,11) and (self.rest != bytes(4) or len(self.data) < 20):
            raise ValueError('invalid ICMP error')
        raw = struct.pack('!BBH', self.type, self.code, 0) + self.rest + self.data
        return raw[:2] + struct.pack('!H', checksum(raw)) + raw[4:]

    @classmethod
    def decode(cls, raw):
        if len(raw) < 8 or checksum(raw):
            raise ValueError('invalid ICMP length or checksum')
        msg = cls(raw[0], raw[1], raw[4:8], raw[8:])
        msg.encode()
        return msg


def echo_request(source, destination, identifier=1, sequence=0, data=b'', ttl=64):
    msg = Message(8, 0, struct.pack('!HH', identifier, sequence), data)
    return IPv4Packet(source, destination, msg.encode(), ttl=ttl, protocol=PROTOCOL).encode()


def echo_reply(raw):
    packet = IPv4Packet.decode(raw)
    if packet.protocol != PROTOCOL or packet.fragment_offset or packet.more_fragments:
        raise ValueError('expected complete ICMP packet')
    msg = Message.decode(packet.payload)
    if msg.type != 8:
        raise ValueError('expected echo request')
    return IPv4Packet(packet.destination, packet.source, Message(0,0,msg.rest,msg.data).encode(), protocol=PROTOCOL).encode()


def error_reply(raw, router_ip, kind):
    packet = IPv4Packet.decode(raw)
    if kind not in (3,11):
        raise ValueError('unsupported error type')
    src, dst = IPv4Address(packet.source), IPv4Address(packet.destination)
    if packet.fragment_offset or any(a.is_multicast or a.is_unspecified or a.is_loopback or int(a)==0xffffffff for a in (src,dst)):
        return None
    if packet.protocol == PROTOCOL and (not packet.payload or packet.payload[0] not in (0,8)):
        return None
    msg = Message(kind,0,bytes(4),raw[:HEADER.size+8])
    return IPv4Packet(router_ip,packet.source,msg.encode(),protocol=PROTOCOL).encode()


@dataclass(frozen=True)
class Router:
    address: str
    table: RoutingTable

    def process(self, raw):
        """Return (forwarded packet, diagnostic), exactly one or neither."""
        try:
            return forward(raw,self.table).packet, None
        except TTLExpired:
            return None,error_reply(raw,self.address,11)
        except NoRoute:
            return None,error_reply(raw,self.address,3)


def probe(raw, routers):
    for router in routers:
        raw, diagnostic = router.process(raw)
        if raw is None:
            return diagnostic
    return echo_reply(raw)


def traceroute(source, destination, routers, max_hops=30):
    if not 1 <= max_hops <= 255:
        raise ValueError('invalid hop limit')
    routers = tuple(routers)
    for ttl in range(1,max_hops+1):
        response = probe(echo_request(source,destination,sequence=ttl,ttl=ttl),routers)
        if response is None:
            yield ttl,None,None
            continue
        packet = IPv4Packet.decode(response)
        msg = Message.decode(packet.payload)
        yield ttl,packet.source,msg.type
        if msg.type in (0,3):
            break


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['ping','traceroute'])
    args = parser.parse_args()
    source,destination = '192.0.2.2','198.51.100.7'
    routers = [Router(ip,RoutingTable([Route('0.0.0.0/0','sim')])) for ip in ('192.0.2.1','198.51.100.1')]
    if args.mode == 'ping':
        reply = IPv4Packet.decode(probe(echo_request(source,destination,data=b'Hello'),routers))
        print(f'echo reply from {reply.source}: {Message.decode(reply.payload).data!r}')
    else:
        for ttl,ip,kind in traceroute(source,destination,routers):
            print(f'{ttl} {ip or "*"} type={kind}')


if __name__ == '__main__':
    main()
