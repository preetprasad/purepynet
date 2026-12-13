"""Deterministic link-state routing over the logical topology simulator."""
from topology import Topology


class LinkState:
    """Undirected weighted graph; positive integer costs, lexical tie-breaking."""
    def __init__(self):
        self._adj = {}

    def add(self, name):
        if not isinstance(name, str) or not name or name in self._adj:
            raise ValueError('invalid or duplicate router')
        self._adj[name] = {}

    def set_link(self, a, b, cost):
        if a == b or a not in self._adj or b not in self._adj:
            raise ValueError('invalid endpoints')
        if cost is not None and (type(cost) is not int or cost <= 0):
            raise ValueError('cost must be positive integer or None')
        for x, y in ((a, b), (b, a)):
            if cost is None:
                self._adj[x].pop(y, None)
            else:
                self._adj[x][y] = cost

    def shortest(self, source):
        """Return destination -> (cost, full path); omit unreachable routers."""
        if source not in self._adj:
            raise ValueError('unknown source')
        best = {source: (0, (source,))}
        settled = {}
        while best:
            node = min(best, key=best.__getitem__)
            distance, path = best.pop(node)
            settled[node] = (distance, path)
            for peer, weight in self._adj[node].items():
                if peer in settled:
                    continue
                candidate = (distance + weight, path + (peer,))
                if peer not in best or candidate < best[peer]:
                    best[peer] = candidate
        return settled


class RoutedNetwork:
    """Centralized link-state model with delayed atomic table installation.

    All topology changes must go through this adapter. Payloads traverse real
    simulated links; the educational envelope carries endpoint IDs and a hop
    budget, not an IP header. No routing protocol packets are exchanged.
    """
    def __init__(self, sim=None, convergence=3):
        if type(convergence) is not int or convergence < 0:
            raise ValueError('invalid convergence delay')
        self.topology = Topology(sim)
        self.sim = self.topology.sim
        self.convergence = convergence
        self._graph = LinkState()
        self._costs = {}
        self._online = {}
        self._receivers = {}
        self._ids = {}
        self._names = []
        self._tables = {}
        self._event = None
        self.generation = 0
        self.dropped = 0
        self.delivered = 0

    def add_node(self, name, receive):
        if len(self._names) >= 256 or not callable(receive):
            raise ValueError('node limit or invalid callback')
        self._graph.add(name)
        self._ids[name] = len(self._names)
        self._names.append(name)
        self._receivers[name] = receive
        self.topology.add_node(name, lambda src, raw: self._receive(name, raw))
        self._changed()

    def connect(self, a, b, cost=1, **link_parameters):
        if type(cost) is not int or cost <= 0:
            raise ValueError('invalid cost')
        self.topology.connect(a, b, **link_parameters)
        key = tuple(sorted((a, b)))
        self._costs[key] = cost
        self._online[key] = True
        self._graph.set_link(a, b, cost)
        self._changed()

    def set_link(self, a, b, online):
        key = tuple(sorted((a, b)))
        if key not in self._costs or type(online) is not bool:
            raise ValueError('invalid link state')
        if self._online[key] == online:
            return
        self.topology.set_link(a, b, online)
        self._online[key] = online
        self._graph.set_link(a, b, self._costs[key] if online else None)
        self._changed()

    def set_cost(self, a, b, cost):
        key = tuple(sorted((a, b)))
        if key not in self._costs or type(cost) is not int or cost <= 0:
            raise ValueError('invalid link cost')
        if self._costs[key] == cost:
            return
        self._costs[key] = cost
        if self._online[key]:
            self._graph.set_link(a, b, cost)
            self._changed()

    def _changed(self):
        # Coalesce a burst of changes; convergence delay starts at last change.
        if self._event is not None:
            self.sim.cancel(self._event)
        self._event = self.sim.schedule(self.convergence, self._install)

    def _install(self):
        self._event = None
        self._tables = {n: self._graph.shortest(n) for n in self._names}
        self.generation += 1

    def route(self, source, destination):
        if source not in self._ids or destination not in self._ids:
            raise ValueError('unknown endpoint')
        return self._tables.get(source, {}).get(destination)

    def table(self, source):
        if source not in self._ids:
            raise ValueError('unknown source')
        return {dest: (path[1], cost) for dest, (cost, path)
                in self._tables.get(source, {}).items() if dest != source}

    def send(self, source, destination, payload, hops=32):
        if source not in self._ids or destination not in self._ids:
            raise ValueError('unknown endpoint')
        if not isinstance(payload, bytes) or not 1 <= len(payload) <= 65532:
            raise ValueError('expected 1..65532 payload bytes')
        if type(hops) is not int or not 1 <= hops <= 255:
            raise ValueError('invalid hop budget')
        return self._forward(source, bytes((self._ids[source], self._ids[destination], hops)) + payload)

    def _receive(self, current, raw):
        if len(raw) < 4 or raw[0] >= len(self._names) or raw[1] >= len(self._names):
            self.dropped += 1
            return
        self._forward(current, raw)

    def _forward(self, current, raw):
        source, dest, hops = raw[:3]
        destination = self._names[dest]
        if current == destination:
            self.delivered += 1
            self._receivers[current](self._names[source], raw[3:])
            return True
        route = self.route(current, destination)
        if not hops or route is None:
            self.dropped += 1
            return False
        next_hop = route[1][1]
        accepted = self.topology.send(current, next_hop, raw[:2] + bytes((hops-1,)) + raw[3:])
        if not accepted:
            self.dropped += 1
        return accepted


def demo():
    net = RoutedNetwork(convergence=3)
    for name in 'abcd':
        net.add_node(name, lambda src, data, name=name: print('received', net.sim.now, src, name, data))
    for a,b,c in [('a','b',1),('b','d',1),('a','c',2),('c','d',2)]:
        net.connect(a,b,cost=c,bandwidth=512)
    net.sim.run()
    print('initial', net.route('a','d'))
    net.send('a','d',b'first')
    net.sim.run()
    net.set_link('b','d',False)
    net.sim.run()
    print('failover', net.route('a','d'))
    net.send('a','d',b'second')
    net.sim.run()
    net.set_link('b','d',True)
    net.sim.run()
    print('recovered', net.route('a','d'))


if __name__ == '__main__':
    demo()
