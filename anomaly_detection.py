"""Tier 10.6: deterministic, bounded traffic anomaly monitoring."""


class TrafficMonitor:
    """Compare each completed interval against preceding normal intervals.

    Call observe for each attempted message, then tick once per interval.
    No wall clock or external dependencies are required.
    """
    METRICS = ('messages', 'bytes', 'errors', 'peak_source')

    def __init__(self, window=8, warmup=4, sigma=3, max_sources=256):
        if any(type(v) is not int for v in (window, warmup, sigma, max_sources)) or not (2 <= warmup <= window <= 1024 and 1 <= sigma <= 10 and 1 <= max_sources <= 4096):
            raise ValueError('invalid monitor configuration')
        self.window, self.warmup, self.sigma = window, warmup, sigma
        self.max_sources = max_sources
        self._history = []
        self._reset()

    def _reset(self):
        self._counts = [0, 0, 0, 0]
        self._sources = {}
        self._overflow = False

    def observe(self, source, payload, error=False):
        if not isinstance(source, str) or not 1 <= len(source) <= 128 or not isinstance(payload, bytes) or type(error) is not bool:
            raise ValueError('invalid observation')
        self._counts[0] += 1
        self._counts[1] += len(payload)
        self._counts[2] += int(error)
        if source in self._sources or len(self._sources) < self.max_sources:
            count = self._sources.get(source, 0) + 1
            self._sources[source] = count
            self._counts[3] = max(self._counts[3], count)
        else:
            self._overflow = True

    def tick(self):
        """Return metrics and high-side alerts; exclude alerted samples from training."""
        sample = tuple(self._counts)
        alerts = []
        ready = len(self._history) >= self.warmup
        if ready:
            n = len(self._history)
            for i, name in enumerate(self.METRICS):
                values = [row[i] for row in self._history]
                total = sum(values)
                variance_scaled = n * sum(v*v for v in values) - total*total
                delta = n * sample[i] - total
                # Exact integer comparison against mean + sigma * population SD.
                if delta > 0 and delta*delta > self.sigma**2 * variance_scaled:
                    alerts.append(name)
        if self._overflow:
            alerts.append('source_capacity')
        if not alerts:
            self._history.append(sample)
            if len(self._history) > self.window:
                self._history.pop(0)
        result = {'metrics': dict(zip(self.METRICS, sample)), 'alerts': tuple(alerts), 'ready': ready}
        self._reset()
        return result

    def reset_baseline(self):
        """Explicitly permit retraining after a legitimate workload change."""
        self._history.clear()


if __name__ == '__main__':
    monitor = TrafficMonitor()
    for count in (2, 2, 2, 2, 20):
        for _ in range(count):
            monitor.observe('client', b'hello')
        print(monitor.tick())
