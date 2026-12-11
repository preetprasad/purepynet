"""Tier 9.4: deterministic fault injection for logical network delivery."""
from random_backoff import RandomBackoff


class FaultInjector:
    """Inject disconnections, drops or single-bit corruption before delivery.

    Rates are integer parts per million; outcomes are mutually exclusive.
    """
    SCALE = 1_000_000

    def __init__(self, seed, disconnect=0, drop=0, corrupt=0):
        rates = (disconnect, drop, corrupt)
        if any(type(r) is not int or not 0 <= r <= self.SCALE for r in rates) or sum(rates) > self.SCALE:
            raise ValueError('invalid fault rates')
        self._rng = RandomBackoff(seed)
        self._rates = rates
        self._blocked = set()
        self._counts = dict.fromkeys(('delivered', 'disconnected', 'offline', 'dropped', 'corrupted'), 0)

    def reconnect(self, client):
        self._validate_client(client)
        self._blocked.discard(client)

    @staticmethod
    def _validate_client(client):
        if not isinstance(client, str) or not client:
            raise ValueError('invalid client')

    def counts(self):
        return dict(self._counts)

    def deliver(self, client, payload):
        """Return (outcome, bytes or None); offline clients stay blocked."""
        self._validate_client(client)
        if not isinstance(payload, bytes) or len(payload) > (2**32 - 1) // 8:
            raise ValueError('invalid payload')
        result = None
        if client in self._blocked:
            outcome = 'offline'
        else:
            draw = self._rng._below(self.SCALE)
            disconnect, drop, corrupt = self._rates
            if draw < disconnect:
                self._blocked.add(client)
                outcome = 'disconnected'
            elif draw < disconnect + drop:
                outcome = 'dropped'
            elif draw < disconnect + drop + corrupt and payload:
                bit = self._rng._below(len(payload) * 8)
                index, offset = divmod(bit, 8)
                result = payload[:index] + bytes((payload[index] ^ (1 << offset),)) + payload[index+1:]
                outcome = 'corrupted'
            else:
                outcome, result = 'delivered', payload
        self._counts[outcome] += 1
        return outcome, result


if __name__ == '__main__':
    from heartbeat import HeartbeatMonitor
    monitor = HeartbeatMonitor(3)
    monitor.heartbeat('alice', 0)
    faults = FaultInjector(42, disconnect=1_000_000)
    print('alice', faults.deliver('alice', b'hello')[0])
    print('expired', monitor.advance(3))
    faults.reconnect('alice')
    print('corruption', FaultInjector(42, corrupt=1_000_000).deliver('alice', b'hello'))
