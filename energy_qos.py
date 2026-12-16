"""Tier 10.7: deterministic link energy and priority scheduling simulation."""


class EnergyLink:
    """One logical tick per step; bounded FIFO queues and byte token bucket."""
    def __init__(self, rate=1024, burst=2048, capacity=32, idle_ticks=2,
                 idle_energy=2, sleep_energy=1, active_energy=4, byte_energy=1,
                 wake_energy=5):
        values = (rate, burst, capacity, idle_ticks, idle_energy, sleep_energy,
                  active_energy, byte_energy, wake_energy)
        if any(type(v) is not int or v < 0 for v in values) or not (rate and burst and capacity and idle_ticks):
            raise ValueError('invalid link configuration')
        self.rate, self.burst, self.capacity = rate, burst, capacity
        self.idle_ticks = idle_ticks
        self.costs = idle_energy, sleep_energy, active_energy, byte_energy, wake_energy
        self._queues = [[], [], []]
        self._tokens = burst
        self._idle = self._cursor = 0
        self.state = 'idle'
        self.energy = self.ticks = self.sent = self.dropped = 0
        self.sent_bytes = 0
        self._schedule = (0, 0, 0, 0, 1, 1, 2)

    def enqueue(self, payload, priority=1):
        if not isinstance(payload, bytes) or not 1 <= len(payload) <= self.burst or type(priority) is not int or not 0 <= priority <= 2:
            raise ValueError('invalid packet')
        if sum(map(len, self._queues)) >= self.capacity:
            self.dropped += 1
            return False
        self._queues[priority].append(payload)
        return True

    def step(self):
        """Return (priority, payload) or None; at most one packet per tick."""
        self.ticks += 1
        self._tokens = min(self.burst, self._tokens + self.rate)
        idle, sleep, active, per_byte, wake = self.costs
        if any(self._queues):
            if self.state == 'sleep':
                self.energy += wake
            self._idle = 0
            self.state = 'idle'
            selected = self._take_ready()
            if selected is not None:
                priority, payload = selected
                self._tokens -= len(payload)
                self.state = 'active'
                self.energy += active + per_byte * len(payload)
                self.sent += 1
                self.sent_bytes += len(payload)
                return priority, payload
            self.energy += idle
        else:
            self._idle += 1
            self.state = 'sleep' if self._idle >= self.idle_ticks else 'idle'
            self.energy += sleep if self.state == 'sleep' else idle
        return None

    def _take_ready(self):
        # Weighted round robin; wait for tokens for the selected head.
        # This avoids starving large packets behind small ones.
        for offset in range(len(self._schedule)):
            slot = (self._cursor + offset) % len(self._schedule)
            priority = self._schedule[slot]
            queue = self._queues[priority]
            if queue:
                payload = queue[0]
                if len(payload) > self._tokens:
                    break
                queue.pop(0)
                self._cursor = (slot + 1) % len(self._schedule)
                return priority, payload
        return None

    def stats(self):
        return dict(state=self.state, ticks=self.ticks, energy=self.energy,
                    sent=self.sent, sent_bytes=self.sent_bytes, dropped=self.dropped,
                    queued=tuple(map(len, self._queues)), tokens=self._tokens)


if __name__ == '__main__':
    link = EnergyLink(rate=4, burst=8)
    link.step(); link.step()
    link.enqueue(b'bulk', 2); link.enqueue(b'urgent', 0)
    for _ in range(3):
        print(link.step(), link.stats())
