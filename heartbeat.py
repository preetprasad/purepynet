"""Tier 9.2: deterministic heartbeat and client health monitoring."""


class HeartbeatMonitor:
    def __init__(self, timeout):
        if type(timeout) is not int or timeout <= 0:
            raise ValueError('timeout must be a positive integer')
        self.timeout = timeout
        self.now = 0
        self._seen = {}
        self._expired = set()

    def _validate_tick(self, tick):
        if type(tick) is not int or tick < self.now:
            raise ValueError('tick must be a nondecreasing integer')

    def advance(self, tick):
        """Return newly timed-out clients once, in registration order."""
        self._validate_tick(tick)
        self.now = tick
        lost = tuple(client for client, last in self._seen.items()
                     if client not in self._expired and tick - last >= self.timeout)
        self._expired.update(lost)
        return lost

    def heartbeat(self, client, tick):
        """Record a heartbeat; return clients expiring before its arrival."""
        if not isinstance(client, str) or not client:
            raise ValueError('client must be a nonempty string')
        lost = self.advance(tick)
        self._seen[client] = tick
        self._expired.discard(client)
        return lost

    def health(self, client):
        if client not in self._seen:
            return 'unknown'
        return 'disconnected' if client in self._expired else 'healthy'

    def forget(self, client):
        """Remove a client and its timeout state."""
        self._seen.pop(client, None)
        self._expired.discard(client)


if __name__ == '__main__':
    monitor = HeartbeatMonitor(3)
    monitor.heartbeat('alice', 0)
    monitor.heartbeat('bob', 2)
    print('expired', monitor.advance(3))
    print('bob', monitor.health('bob'))
    monitor.heartbeat('alice', 4)
    print('alice', monitor.health('alice'))
