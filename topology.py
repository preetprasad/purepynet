"""Deterministic point-to-point links on the shared simulation clock."""
from simulation import Simulation


class Topology:
    def __init__(self, sim=None):
        self.sim = Simulation() if sim is None else sim
        self.nodes = {}
        self.links = {}

    def add_node(self, name, receive):
        if not isinstance(name, str) or not name or name in self.nodes or not callable(receive):
            raise ValueError('invalid or duplicate node')
        self.nodes[name] = receive

    def connect(self, a, b, latency=1, bandwidth=8, capacity=64):
        if a == b or a not in self.nodes or b not in self.nodes or (a,b) in self.links:
            raise ValueError('invalid or duplicate link')
        if any(type(v) is not int for v in (latency, bandwidth, capacity)) or latency < 0 or bandwidth < 1 or capacity < 1:
            raise ValueError('invalid link parameters')
        for x,y in ((a,b),(b,a)):
            self.links[x,y] = _Direction(latency, bandwidth, capacity)

    def set_link(self, a, b, online):
        if type(online) is not bool:
            raise ValueError('expected boolean')
        for key in ((a,b),(b,a)):
            link = self.links[key]
            if link.online != online:
                link.online = online
                link.epoch += 1
                link.free = self.sim.now

    def send(self, a, b, payload):
        if not isinstance(payload, bytes) or not payload or len(payload) > 65535:
            raise ValueError('expected 1..65535 bytes')
        link = self.links[a,b]
        if not link.online or link.pending >= link.capacity:
            return False
        duration = (len(payload)*8 + link.bandwidth-1)//link.bandwidth
        finish = max(self.sim.now, link.free) + duration
        epoch = link.epoch
        def arrive():
            link.pending -= 1
            if link.online and link.epoch == epoch:
                self.nodes[b](a, payload)
        self.sim.schedule(finish + link.latency - self.sim.now, arrive)
        link.free = finish
        link.pending += 1
        return True


class _Direction:
    def __init__(self, latency, bandwidth, capacity):
        self.latency = latency
        self.bandwidth = bandwidth
        self.capacity = capacity
        self.online = True
        self.epoch = self.free = self.pending = 0


if __name__ == '__main__':
    net = Topology()
    for name in ('a','b','c'):
        net.add_node(name, lambda src, data, name=name: print(net.sim.now, src, name, data))
    net.connect('a','b', latency=2, bandwidth=8)
    net.connect('b','c', latency=1, bandwidth=16)
    net.send('a','b',b'abc')
    net.send('a','b',b'de')
    net.send('b','c',b'xy')
    net.sim.run()
