"""MVP 8.4: byte-weighted deficit round robin on the simulated energy link."""
from collections import deque
from energy_qos import EnergyLink


class ByteFairEnergyLink(EnergyLink):
    """Three FIFO classes, DRR byte credit and the existing shared token bucket.

    Scheduler rounds are logical, not clock ticks. Each tick transmits at most
    one packet; a selected packet waiting for tokens retains its visit.
    """
    def __init__(self, *, quantum=256, weights=(4, 2, 1), **link_options):
        if type(quantum) is not int or quantum <= 0:
            raise ValueError('quantum must be a positive integer')
        if not isinstance(weights, (tuple, list)) or len(weights) != 3 or any(
                type(w) is not int or w <= 0 for w in weights):
            raise ValueError('expected three positive integer weights')
        super().__init__(**link_options)
        self._queues = [deque() for _ in range(3)]
        self._quanta = tuple(quantum * w for w in weights)
        self._deficit = [0, 0, 0]
        self._visiting = False
        self._class_bytes = [0, 0, 0]
        self._class_packets = [0, 0, 0]

    def _advance(self):
        self._cursor = (self._cursor + 1) % 3
        self._visiting = False

    def _take_ready(self):
        # Finish an open visit before granting any more credit. Waiting for
        # tokens neither spends deficit nor creates extra scheduler rounds.
        if self._visiting:
            p = self._cursor
            q = self._queues[p]
            if q and len(q[0]) <= self._deficit[p]:
                return self._send_head()
            if not q:
                self._deficit[p] = 0
            self._advance()
        if not any(self._queues):
            return None
        # At most two sweeps: if a complete sweep finds no eligible packet,
        # skip only whole rounds in which every head would still be too large.
        for _ in range(3):
            if self._start_visit():
                return self._send_head()
        rounds = min((len(q[0]) - self._deficit[p] + self._quanta[p] - 1)
                     // self._quanta[p]
                     for p, q in enumerate(self._queues) if q)
        for p, q in enumerate(self._queues):
            if q:
                self._deficit[p] += (rounds - 1) * self._quanta[p]
        for _ in range(3):
            if self._start_visit():
                return self._send_head()
        raise AssertionError('DRR failed to find an eligible head')

    def _start_visit(self):
        p = self._cursor
        q = self._queues[p]
        if q:
            self._deficit[p] += self._quanta[p]
            if len(q[0]) <= self._deficit[p]:
                self._visiting = True
                return True
        else:
            self._deficit[p] = 0
        self._advance()
        return False

    def _send_head(self):
        p = self._cursor
        q = self._queues[p]
        n = len(q[0])
        if n > self._tokens:
            return None
        payload = q.popleft()
        self._deficit[p] -= n
        self._class_bytes[p] += n
        self._class_packets[p] += 1
        if not q:
            self._deficit[p] = 0
            self._advance()
        return p, payload

    def stats(self):
        return dict(super().stats(), quanta=self._quanta,
                    deficits=tuple(self._deficit),
                    class_bytes=tuple(self._class_bytes),
                    class_packets=tuple(self._class_packets))


def mixed_size_experiment(ticks=7000, sizes=(128, 512, 1024)):
    """Compare both schedulers under continuously backlogged fixed-size loads."""
    if type(ticks) is not int or ticks <= 0:
        raise ValueError('ticks must be positive')
    if len(sizes) != 3 or any(type(n) is not int or not 1 <= n <= 2048 for n in sizes):
        raise ValueError('expected three packet sizes between 1 and 2048')
    result = {}
    for cls in (EnergyLink, ByteFairEnergyLink):
        link = cls(rate=2048, burst=2048, capacity=12)
        payloads = tuple(bytes(n) for n in sizes)
        for p, payload in enumerate(payloads):
            for _ in range(4):
                link.enqueue(payload, p)
        counts = [0, 0, 0]
        for _ in range(ticks):
            item = link.step()
            if item is not None:
                p, payload = item
                counts[p] += len(payload)
                link.enqueue(payload, p)
        normalized = [b / w for b, w in zip(counts, (4, 2, 1))]
        fairness = sum(normalized)**2 / (3 * sum(b*b for b in normalized))
        result[cls.__name__] = dict(bytes=tuple(counts), weighted_jain=fairness,
                                   energy=link.energy, ticks=ticks)
    return result


if __name__ == '__main__':
    for name, stats in mixed_size_experiment().items():
        print(name, stats)
