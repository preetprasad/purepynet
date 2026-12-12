"""Deterministic, single-threaded discrete-event simulation (integer ticks)."""


class Simulation:
    def __init__(self):
        self._now = 0
        self._serial = 0
        self._heap = []
        self._pending = set()
        self._running = False

    @property
    def now(self):
        return self._now

    @staticmethod
    def _tick(value):
        if type(value) is not int or value < 0:
            raise ValueError('expected nonnegative integer tick')

    def schedule(self, delay, callback, *args):
        self._tick(delay)
        if not callable(callback):
            raise TypeError('callback must be callable')
        self._serial += 1
        event = (self.now + delay, self._serial, callback, args)
        h = self._heap
        h.append(event)
        i = len(h) - 1
        while i:
            p = (i - 1) // 2
            if h[p][:2] <= event[:2]:
                break
            h[i] = h[p]
            i = p
        h[i] = event
        self._pending.add(self._serial)
        return self._serial

    def cancel(self, token):
        if type(token) is not int or token not in self._pending:
            return False
        self._pending.remove(token)
        return True

    def _pop(self):
        h = self._heap
        first = h[0]
        last = h.pop()
        if h:
            i = 0
            while 2*i+1 < len(h):
                child = 2*i+1
                if child+1 < len(h) and h[child+1][:2] < h[child][:2]:
                    child += 1
                if last[:2] <= h[child][:2]:
                    break
                h[i] = h[child]
                i = child
            h[i] = last
        return first

    def run(self, until=None, max_events=100000):
        """Run through inclusive horizon; return callbacks executed.

        If budget is exhausted with due work remaining, do not advance to horizon.
        Callback exceptions propagate; the failed event is consumed.
        """
        if self._running:
            raise RuntimeError('recursive run')
        if until is not None:
            self._tick(until)
            if until < self.now:
                raise ValueError('cannot reverse time')
        self._tick(max_events)
        count = 0
        self._running = True
        try:
            while self._heap:
                when, token, callback, args = self._heap[0]
                if token not in self._pending:
                    self._pop()
                    continue
                if until is not None and when > until:
                    break
                if count == max_events:
                    return count
                self._pop()
                self._pending.remove(token)
                self._now = when
                count += 1
                callback(*args)
            if until is not None:
                self._now = until
            return count
        finally:
            self._running = False

    @property
    def pending(self):
        return len(self._pending)


if __name__ == '__main__':
    from role_election import RoleElection
    sim = Simulation()
    cluster = RoleElection(size=5)
    def tick():
        cluster.step(1)
        if sim.now < 13:
            sim.schedule(1, tick)
    sim.schedule(1, tick)
    sim.schedule(6, cluster.set_online, 0, False)
    sim.run(until=5)
    print('tick', sim.now, cluster.roles())
    sim.run(until=13)
    print('tick', sim.now, cluster.roles())
