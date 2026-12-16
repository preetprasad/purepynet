"""Bounded streaming metrics for logical operations in sequential simulations."""
from bisect import bisect_left
import json


COUNTERS = ('attempts', 'retries', 'request_dropped', 'reply_dropped',
            'unconfirmed', 'stale_destination', 'duplicate_replies')


def _ticks(n):
    if type(n) is not int or not 0 <= n < 2**64:
        raise ValueError('expected unsigned 64-bit ticks')
    return n


class Metrics:
    """One interval per instance. Durations and latency samples are in ticks."""
    def __init__(self, bounds=(0, 1, 2, 4, 8, 16, 32, 64)):
        if not isinstance(bounds, (tuple, list)) or not 1 <= len(bounds) <= 128:
            raise ValueError('expected 1..128 histogram bounds')
        self._bounds = tuple(_ticks(x) for x in bounds)
        if any(a >= b for a, b in zip(self._bounds, self._bounds[1:])):
            raise ValueError('bounds must increase')
        self._bins = [0] * (len(bounds) + 1)
        self._counts = dict.fromkeys(COUNTERS, 0)
        self._elapsed = self._total = 0
        self._max = None

    def advance(self, duration):
        self._elapsed += _ticks(duration)

    def count(self, name):
        if name not in self._counts:
            raise ValueError('unknown counter')
        self._counts[name] += 1

    def complete(self, latency):
        """Record the first successful response for one logical operation."""
        latency = _ticks(latency)
        self._bins[bisect_left(self._bounds, latency)] += 1
        self._total += latency
        self._max = latency if self._max is None else max(self._max, latency)

    def merge(self, other):
        """Combine disjoint sequential windows, adding their elapsed time."""
        if other is self or not isinstance(other, Metrics) or self._bounds != other._bounds:
            raise ValueError('expected a distinct window with matching bounds')
        self._elapsed += other._elapsed
        self._total += other._total
        self._bins = [a + b for a, b in zip(self._bins, other._bins)]
        for name in self._counts:
            self._counts[name] += other._counts[name]
        if other._max is not None:
            self._max = max(self._max or 0, other._max)

    def snapshot(self):
        n = sum(self._bins)

        def interval(percent):
            if not n:
                return None
            rank = (n * percent + 99) // 100
            low = 0
            for upper, count in zip(self._bounds, self._bins):
                if rank <= count:
                    return [low, min(upper, self._max)]
                low = upper + 1
                rank -= count
            return [low, self._max]

        return dict(elapsed_ticks=self._elapsed, completed=n,
                    completed_per_tick=n / self._elapsed if self._elapsed else None,
                    counters=self._counts.copy(),
                    latency_ticks=dict(bounds=list(self._bounds), bins=self._bins.copy(),
                                       sum=self._total, mean=self._total / n if n else None,
                                       maximum=self._max, p50_range=interval(50),
                                       p99_range=interval(99)))


def measure_case(events, sent_at=2):
    """Aggregate the one client take and its planned retry in a fault scenario."""
    m = Metrics()
    m.count('attempts')
    confirmed = False
    end = None
    for tick, event in events:
        if event == 'retry_confirmed':
            m.count('retries')
            m.count('attempts')
        if event in ('original_reply', 'retry_confirmed'):
            if confirmed:
                m.count('duplicate_replies')
            else:
                m.complete(tick - sent_at)
                confirmed = True
        elif event in ('request_dropped', 'reply_dropped', 'unconfirmed', 'stale_destination'):
            m.count(event)
        elif event == 'drained':
            end = tick
    if end is None:
        raise ValueError('incomplete scenario')
    m.advance(end)
    return m


if __name__ == '__main__':
    from distributed_faults import matrix
    total = Metrics()
    for case in matrix():
        total.merge(measure_case(case['events']))
    print(json.dumps(total.snapshot(), sort_keys=True, allow_nan=False))
