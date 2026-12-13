"""Restricted RFC 4861 on-link neighbor discovery over simulated Ethernet."""
from ipaddress import IPv6Address as IP
import struct
from ipv6 import IPv6Packet, ETHERTYPE
from ethernet import EthernetFrame
from arp import individual


def solicited_node(address):
    return str(IP(int(IP('ff02::1:ff00:0')) | (int(IP(address)) & 0xffffff)))


def multicast_mac(address):
    ip = IP(address)
    if not ip.is_multicast:
        raise ValueError('not multicast')
    return b'\x33\x33' + ip.packed[-4:]


def checksum(source, destination, data):
    raw = IP(source).packed + IP(destination).packed + struct.pack('!I3xB', len(data), 58) + data
    raw += b'\0' * (len(raw) % 2)
    total = sum(int.from_bytes(raw[i:i+2], 'big') for i in range(0, len(raw), 2))
    while total >> 16:
        total = (total & 65535) + (total >> 16)
    return (~total) & 65535


def message(source, destination, target, mac, advertisement=False):
    if not individual(mac) or IP(target).is_multicast or IP(target).is_unspecified:
        raise ValueError('invalid neighbor')
    kind = 136 if advertisement else 135
    raw = struct.pack('!BBHI16sBB6s', kind, 0, 0, 0x60000000 if advertisement else 0,
                      IP(target).packed, 2 if advertisement else 1, 1, mac)
    raw = raw[:2] + checksum(source, destination, raw).to_bytes(2, 'big') + raw[4:]
    return IPv6Packet(source, destination, raw, 58, 255)


def parse(packet):
    raw = packet.payload
    if packet.next_header != 58 or packet.hop_limit != 255 or len(raw) < 24 or checksum(packet.source, packet.destination, raw):
        raise ValueError('invalid ND envelope')
    kind, code, _, flags, target = struct.unpack_from('!BBHI16s', raw)
    target = IP(target)
    if kind not in (135, 136) or code or target.is_multicast or target.is_unspecified or IP(packet.source).is_unspecified or IP(packet.source).is_multicast:
        raise ValueError('unsupported ND message')
    if kind == 136 and (not flags & 0x40000000 or IP(packet.destination).is_multicast):
        raise ValueError('only solicited unicast advertisements supported')
    mac = None
    offset = 24
    while offset < len(raw):
        if len(raw)-offset < 2:
            raise ValueError('truncated option')
        opt, units = raw[offset:offset+2]
        end = offset + units*8
        if not units or end > len(raw):
            raise ValueError('invalid option length')
        if opt == (1 if kind == 135 else 2):
            if units != 1 or mac is not None:
                raise ValueError('invalid link address option')
            mac = raw[offset+2:end]
        offset = end
    if not individual(mac):
        raise ValueError('missing link address')
    return kind, str(target), mac


class NDHost:
    def __init__(self, net, name, port, ip, mac, receive, *, aging=300, retry=20, attempts=3, capacity=64, queue_limit=64):
        self.ip = str(IP(ip))
        if IP(ip).is_multicast or IP(ip).is_unspecified or not individual(mac) or not callable(receive):
            raise ValueError('invalid interface')
        if any(type(v) is not int or v <= 0 for v in (aging,retry,attempts,capacity,queue_limit)):
            raise ValueError('invalid limits')
        self.net,self.name,self.port,self.mac,self.receive = net,name,port,mac,receive
        self.aging,self.retry,self.attempts,self.capacity,self.queue_limit = aging,retry,attempts,capacity,queue_limit
        self._cache,self._pending = {},{}
        self.queued = self.dropped = self.invalid = 0
        net.add_node(name,self._receive)

    def cache(self):
        for ip, (_, expiry) in list(self._cache.items()):
            if expiry <= self.net.sim.now:
                del self._cache[ip]
        return {ip: mac for ip,(mac,_) in self._cache.items()}

    def _emit(self, mac, packet):
        ok = self.net.send(self.name,self.port,EthernetFrame(mac,self.mac,ETHERTYPE,packet.encode()).encode())
        if not ok:
            self.dropped += 1
        return ok

    def send(self, packet):
        ip = packet.destination
        if packet.source != self.ip or IP(ip).is_multicast or IP(ip).is_unspecified or ip == self.ip or len(packet.encode()) > 1500:
            raise ValueError('only local-source remote on-link unicast within MTU')
        mac = self.cache().get(ip)
        if mac is not None:
            return self._emit(mac,packet)
        if self.queued >= self.queue_limit:
            self.dropped += 1
            return False
        fresh = ip not in self._pending
        queue = self._pending.setdefault(ip,[])
        queue.append(packet)
        self.queued += 1
        if fresh:
            self._request(ip,queue,self.attempts)
        return True

    def _request(self, ip, queue, remaining):
        if self._pending.get(ip) is not queue:
            return
        if not remaining:
            del self._pending[ip]
            self.queued -= len(queue)
            self.dropped += len(queue)
            return
        dst = solicited_node(ip)
        self._emit(multicast_mac(dst),message(self.ip,dst,ip,self.mac))
        self.net.sim.schedule(self.retry,self._request,ip,queue,remaining-1)

    def _learn(self, ip, mac):
        self.cache()
        self._cache.pop(ip,None)
        if len(self._cache) >= self.capacity:
            del self._cache[next(iter(self._cache))]
        self._cache[ip] = (mac,self.net.sim.now+self.aging)
        queue = self._pending.pop(ip,[])
        self.queued -= len(queue)
        for packet in queue:
            self._emit(mac,packet)

    def _receive(self, ingress, raw):
        try:
            if ingress != self.port:
                raise ValueError('wrong ingress')
            frame = EthernetFrame.decode(raw)
            group = solicited_node(self.ip)
            if frame.ethertype != ETHERTYPE or frame.destination not in (self.mac,multicast_mac(group)):
                return
            p = IPv6Packet.from_ethernet(frame)
            if p.next_header == 58 and p.payload and p.payload[0] in (135,136):
                kind,target,mac = parse(p)
                if mac != frame.source:
                    raise ValueError('link address mismatch')
                if kind == 135 and target == self.ip and p.source != self.ip and ((p.destination == group and frame.destination == multicast_mac(group)) or (p.destination == self.ip and frame.destination == self.mac)):
                    self._emit(mac,message(self.ip,p.source,self.ip,self.mac,True))
                elif kind == 136 and p.destination == self.ip and frame.destination == self.mac and target == p.source and target in self._pending:
                    self._learn(target,mac)
            elif p.destination == self.ip and frame.destination == self.mac:
                self.receive(p)
        except ValueError:
            self.invalid += 1


if __name__ == '__main__':
    from topology import Topology
    from learning_switch import LearningSwitch
    net = Topology()
    a = NDHost(net,'a','sw','2001:db8::1',bytes.fromhex('020000000001'),print)
    b = NDHost(net,'b','sw','2001:db8::2',bytes.fromhex('020000000002'),lambda p: print(net.sim.now,p.payload))
    LearningSwitch(net,'sw',('a','b'))
    for host in ('a','b'):
        net.connect(host,'sw',bandwidth=1024)
    a.send(IPv6Packet(a.ip,b.ip,b'hello'))
    net.sim.run()
