"""Bounded, deterministic feedback routing over existing IPv4 routes."""
from routing import RoutingTable, forward
from ipaddress import IPv4Address


class AdaptiveRouting(RoutingTable):
    """Integer EWMA of observed delivery cost; never bypass longest prefix."""
    def __init__(self, routes):
        super().__init__(routes)
        if len(self.routes) > 256 or len(set(self.routes)) != len(self.routes):
            raise ValueError('too many or duplicate routes')
        self.cost = {r: 100 for r in self.routes}
        self.failures = {r: 0 for r in self.routes}

    def observe(self, route, latency=None):
        if route not in self.cost:
            raise ValueError('unknown route')
        if latency is not None and (type(latency) is not int or not 1 <= latency <= 1000):
            raise ValueError('invalid latency')
        sample = 1000 if latency is None else latency
        self.cost[route] = (3 * self.cost[route] + sample + 2) // 4
        self.failures[route] = min(6, self.failures[route]+1) if latency is None else 0

    def candidates(self, destination):
        address = IPv4Address(destination)
        matches = [r for r in self.routes if address in r.network]
        if not matches:
            return ()
        prefix = max(r.network.prefixlen for r in matches)
        return tuple(sorted((r for r in matches if r.network.prefixlen == prefix),
                            key=lambda r: r.metric + self.cost[r]))

    def lookup(self, destination):
        return next(iter(self.candidates(destination)), None)

    def retry_delay(self, route):
        return min(1000, self.cost[route] * (2 ** self.failures[route]))

    def deliver(self, raw, attempt, limit=3):
        """Attempt distinct equal-prefix routes; callback returns ticks or None.

        Each attempt forwards the original ingress bytes, not a prior egress.
        Returns (successful egress or None, attempts, simulated elapsed ticks).
        """
        from ipv4 import IPv4Packet
        if type(limit) is not int or not 1 <= limit <= 8:
            raise ValueError('invalid attempt limit')
        packet = IPv4Packet.decode(raw)
        candidates = self.candidates(packet.destination)
        if not candidates:
            forward(raw, self)
        elapsed = count = 0
        for route in candidates[:limit]:
            egress = forward(raw, RoutingTable((route,)))
            latency = attempt(egress)
            self.observe(route, latency)
            count += 1
            elapsed += self.retry_delay(route) if latency is None else latency
            if latency is not None:
                return egress, count, elapsed
        return None, count, elapsed


def demo():
    from routing import Route
    from ipv4 import IPv4Packet
    routes = [Route('192.0.2.0/24', 'slow'), Route('192.0.2.0/24', 'fast')]
    raw = IPv4Packet('198.51.100.1', '192.0.2.1', b'demo').encode()
    adaptive = AdaptiveRouting(routes)
    static_ticks = adaptive_ticks = 0
    for i in range(10):
        def attempt(out):
            return None if out.interface == 'slow' else 10
        static_ticks += 1010
        adaptive_ticks += adaptive.deliver(raw, attempt)[2]
    print('static retry model ticks', static_ticks)
    print('adaptive ticks', adaptive_ticks)
    print('preferred', adaptive.lookup('192.0.2.1').interface)


if __name__ == '__main__':
    demo()
