"""Bounded, deterministic Ethernet learning bridge for a loop-free topology."""
from ethernet import EthernetFrame


class LearningSwitch:
    def __init__(self, topology, name, ports, aging=300, capacity=1024):
        ports = tuple(ports)
        if (not ports or any(not isinstance(p, str) or not p or p == name for p in ports)
                or len(set(ports)) != len(ports)):
            raise ValueError('invalid ports')
        if any(type(v) is not int or v <= 0 for v in (aging, capacity)):
            raise ValueError('invalid table limits')
        self.topology, self.name, self.ports = topology, name, ports
        self.aging, self.capacity = aging, capacity
        self._table = {}
        self.invalid = self.dropped = self.forwarded = 0
        topology.add_node(name, self.receive)

    def _expire(self):
        now = self.topology.sim.now
        for mac, (_, seen) in list(self._table.items()):
            if now - seen >= self.aging:
                del self._table[mac]

    def table(self):
        self._expire()
        return {mac: port for mac, (port, _) in self._table.items()}

    def receive(self, ingress, raw):
        if ingress not in self.ports:
            self.invalid += 1
            return
        try:
            frame = EthernetFrame.decode(raw)
        except ValueError:
            self.invalid += 1
            return
        if frame.source == bytes(6):
            self.invalid += 1
            return
        self._expire()
        # Reserved bridge-local group addresses are not relayed.
        if frame.destination[:5] == bytes.fromhex('0180c20000') and frame.destination[5] <= 15:
            self.dropped += 1
            return
        self._table.pop(frame.source, None)
        if len(self._table) >= self.capacity:
            del self._table[next(iter(self._table))]
        self._table[frame.source] = (ingress, self.topology.sim.now)
        entry = self._table.get(frame.destination)
        if frame.destination[0] & 1 or entry is None:
            targets = [p for p in self.ports if p != ingress]
        else:
            targets = [] if entry[0] == ingress else [entry[0]]
        for port in targets:
            if (self.name, port) in self.topology.links and self.topology.send(self.name, port, raw):
                self.forwarded += 1
            else:
                self.dropped += 1


if __name__ == '__main__':
    from topology import Topology
    from ethernet import mac_bytes
    net = Topology()
    for p in ('a', 'b', 'c'):
        net.add_node(p, lambda src, raw, p=p: print(net.sim.now, p, EthernetFrame.decode(raw).payload[:5]))
    bridge = LearningSwitch(net, 'sw', ('a', 'b', 'c'))
    for p in bridge.ports:
        net.connect(p, 'sw', bandwidth=512)
    a, b = map(mac_bytes, ('02:00:00:00:00:01', '02:00:00:00:00:02'))
    net.send('a', 'sw', EthernetFrame(b, a, 0x0800, b'hello').encode())
    net.sim.run()
    net.send('b', 'sw', EthernetFrame(a, b, 0x0800, b'reply').encode())
    net.sim.run()
