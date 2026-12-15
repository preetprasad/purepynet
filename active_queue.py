"""MVP 8.5: deterministic admission AQM on the byte-fair simulated link."""
from collections import deque
from dataclasses import dataclass
from byte_fair_qos import ByteFairEnergyLink


@dataclass(frozen=True)
class Delivery:
    priority: int
    payload: bytes
    congestion_marked: bool
    sojourn_ticks: int


class ActiveQueueLink(ByteFairEnergyLink):
    """Mark capable arrivals or drop others at a prospective queue threshold.

    Marks are simulation metadata, not changes to an IP header. Hard capacity
    always wins. Existing step() still returns (priority, payload) or None;
    step_delivery() advances exactly one tick and exposes the metadata.
    """
    def __init__(self, *, mark_threshold=None, **options):
        super().__init__(**options)
        if mark_threshold is None:
            mark_threshold = max(1, (3 * self.capacity + 3) // 4)
        if type(mark_threshold) is not int or not 1 <= mark_threshold <= self.capacity:
            raise ValueError('threshold must be an integer within queue capacity')
        self.mark_threshold = mark_threshold
        self._metadata = [deque() for _ in range(3)]
        self._early_drops = [0] * 3
        self._tail_drops = [0] * 3
        self._marks = [0] * 3
        self._delivered_marks = [0] * 3
        self._delay_sum = [0] * 3
        self._delay_max = [0] * 3
        self.last_delivery = None

    def enqueue(self, payload, priority=1, *, ecn_capable=False):
        if (not isinstance(payload, bytes) or not 1 <= len(payload) <= self.burst
                or type(priority) is not int or not 0 <= priority <= 2
                or type(ecn_capable) is not bool):
            raise ValueError('invalid packet or ECN capability')
        depth = sum(map(len, self._queues))
        if depth >= self.capacity:
            self.dropped += 1
            self._tail_drops[priority] += 1
            return False
        marked = depth + 1 >= self.mark_threshold
        if marked and not ecn_capable:
            self.dropped += 1
            self._early_drops[priority] += 1
            return False
        accepted = super().enqueue(payload, priority)
        assert accepted
        self._metadata[priority].append((self.ticks, marked))
        self._marks[priority] += int(marked)
        return True

    def step(self):
        self.last_delivery = None
        result = super().step()
        if result is not None:
            priority, payload = result
            arrival, marked = self._metadata[priority].popleft()
            delay = self.ticks - arrival
            self._delay_sum[priority] += delay
            self._delay_max[priority] = max(self._delay_max[priority], delay)
            self._delivered_marks[priority] += int(marked)
            self.last_delivery = Delivery(priority, payload, marked, delay)
        return result

    def step_delivery(self):
        self.step()
        return self.last_delivery

    def stats(self):
        return dict(super().stats(), mark_threshold=self.mark_threshold,
                    early_drops=tuple(self._early_drops), tail_drops=tuple(self._tail_drops),
                    admitted_marks=tuple(self._marks), delivered_marks=tuple(self._delivered_marks),
                    sojourn_sum=tuple(self._delay_sum), sojourn_max=tuple(self._delay_max),
                    sojourn_mean=tuple(total / count if count else None
                                       for total, count in zip(self._delay_sum, self._class_packets)))


def overload_experiment(ticks=1000):
    """Two 64-byte arrivals per tick, one departure maximum, one class.

    Compare tail-drop DRR and non-ECN threshold AQM. Drain admitted packets
    at the end so delay stats include all accepted traffic.
    """
    if type(ticks) is not int or ticks <= 0:
        raise ValueError('ticks must be a positive integer')
    result = {}
    for cls in (ByteFairEnergyLink, ActiveQueueLink):
        link = cls(capacity=32, rate=64, burst=64)
        arrival = deque()
        delay = []
        for _ in range(ticks):
            for _ in range(2):
                if link.enqueue(bytes(64), 1):
                    arrival.append(link.ticks)
            if link.step() is not None:
                delay.append(link.ticks - arrival.popleft())
        while arrival:
            if link.step() is not None:
                delay.append(link.ticks - arrival.popleft())
        result[cls.__name__] = dict(sent=link.sent, dropped=link.dropped,
                                    mean_delay=sum(delay)/len(delay), max_delay=max(delay))
    return result


if __name__ == '__main__':
    for name, stats in overload_experiment().items():
        print(name, stats)
