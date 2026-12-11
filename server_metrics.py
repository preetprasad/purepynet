"""Thread-safe, bounded aggregate metrics for framed echo servers."""
import logging
import threading
import time


class ServerMetrics:
    def __init__(self):
        self._start = time.monotonic()
        self._lock = threading.Lock()
        self._counts = dict(connections=0, active=0, closed=0, failures=0,
                            frames=0, filtered=0, checksum_errors=0, malformed=0)
        self._latency = self._max = 0.0

    def opened(self):
        with self._lock:
            self._counts['connections'] += 1
            self._counts['active'] += 1

    def closed(self, failed=False):
        with self._lock:
            self._counts['active'] -= 1
            self._counts['closed'] += 1
            self._counts['failures'] += int(failed)

    def echoed(self, seconds):
        with self._lock:
            self._counts['frames'] += 1
            self._latency += seconds
            self._max = max(self._max, seconds)

    def discarded(self, filtered, checksum_errors, malformed):
        with self._lock:
            for key, value in zip(('filtered', 'checksum_errors', 'malformed'),
                                  (filtered, checksum_errors, malformed)):
                self._counts[key] += value

    def snapshot(self):
        with self._lock:
            return dict(self._counts, uptime_seconds=time.monotonic()-self._start,
                        mean_echo_seconds=self._latency/self._counts['frames'] if self._counts['frames'] else 0.0,
                        max_echo_seconds=self._max)


LOGGER = logging.getLogger('purepynet.server')
