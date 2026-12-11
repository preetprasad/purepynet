"""Tier 9.6: synchronous primary/backup logical server replication."""
from checkpoint import snapshot, restore
from load_balancer import LoadBalancer
from heartbeat import HeartbeatMonitor


class ReplicatedServer:
    """Replicate committed state to every online member before acknowledging.

    A central simulator fences failed members; this is not distributed consensus.
    """
    def __init__(self, replicas=3, workers=1, timeout=3):
        if type(replicas) is not int or not 2 <= replicas <= 256:
            raise ValueError('replicas must be in 2..256')
        raw = snapshot(LoadBalancer(workers), HeartbeatMonitor(timeout))
        self._copies = [(0, raw) for _ in range(replicas)]
        self._online = set(range(replicas))
        self._primary = 0
        self._version = 0

    @property
    def primary(self):
        return self._primary

    @property
    def version(self):
        return self._version

    def _member(self, member):
        if type(member) is not int or not 0 <= member < len(self._copies):
            raise ValueError('invalid replica')

    def _active(self):
        if self._primary is None:
            raise RuntimeError('no current replica available')
        return self._copies[self._primary][1]

    def state(self, member=None):
        """Return independent state, never mutable internal replica data."""
        if member is None:
            return restore(self._active())
        self._member(member)
        return restore(self._copies[member][1])

    def _apply(self, operation):
        pool, monitor = self.state()
        result = operation(pool, monitor)
        raw = snapshot(pool, monitor)
        version = self._version + 1
        for member in self._online:
            self._copies[member] = (version, raw)
        self._version = version
        return result

    def submit(self, client, payload):
        return self._apply(lambda pool, monitor: pool.submit(client, payload))

    def take(self, worker):
        return self._apply(lambda pool, monitor: pool.take(worker))

    def heartbeat(self, client, tick):
        return self._apply(lambda pool, monitor: monitor.heartbeat(client, tick))

    def advance(self, tick):
        return self._apply(lambda pool, monitor: monitor.advance(tick))

    def fail(self, member):
        self._member(member)
        self._online.discard(member)
        if member == self._primary:
            self._primary = min(self._online, default=None)
        return self._primary

    def recover(self, member):
        self._member(member)
        if self._primary is None:
            if self._copies[member][0] != self._version:
                raise RuntimeError('stale replica cannot become primary')
            self._primary = member
        else:
            self._copies[member] = self._copies[self._primary]
        self._online.add(member)
        return self._primary


if __name__ == '__main__':
    cluster = ReplicatedServer()
    cluster.submit('alice', b'hello')
    cluster.heartbeat('alice', 0)
    print('new primary', cluster.fail(0))
    print('recovered request', cluster.take(0))
    cluster.recover(0)
    print('version', cluster.version)
