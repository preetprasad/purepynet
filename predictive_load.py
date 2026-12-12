"""Tier 9.5: scratch-built demand forecasting and logical worker scaling."""
from load_balancer import LoadBalancer


class PredictivePool:
    """Observe arrivals per tick and resize a quiescent logical handler pool."""
    def __init__(self, workers=1, capacity=4, window=4, maximum=256):
        if any(type(x) is not int for x in (workers, capacity, window, maximum)) or not (1 <= workers <= maximum <= 256 and capacity > 0 and window >= 2):
            raise ValueError('invalid scaling configuration')
        self.pool = LoadBalancer(workers)
        self.capacity = capacity
        self.window = window
        self.maximum = maximum
        self._history = []
        self._arrivals = 0

    def submit(self, client, payload):
        worker = self.pool.submit(client, payload)
        self._arrivals += 1
        return worker

    def forecast(self):
        """Ceiling of mean plus positive average first difference."""
        h = self._history
        if not h:
            return 0
        n = len(h)
        if n == 1:
            return h[0]
        denominator = n * (n - 1)
        numerator = sum(h) * (n - 1) + max(0, h[-1] - h[0]) * n
        return (numerator + denominator - 1) // denominator

    def tick(self):
        """Close an observation interval; return forecast, target, actual workers.

        Resize only with empty queues, preserving pending work and FIFO order.
        """
        self._history.append(self._arrivals)
        if len(self._history) > self.window:
            self._history.pop(0)
        self._arrivals = 0
        predicted = self.forecast()
        demand = predicted + sum(self.pool.pending())
        target = min(self.maximum, max(1, (demand + self.capacity - 1) // self.capacity))
        if not any(self.pool.pending()) and target != len(self.pool.pending()):
            self.pool = LoadBalancer(target)
        return predicted, target, len(self.pool.pending())


if __name__ == '__main__':
    controller = PredictivePool(capacity=2)
    for count in (2, 4, 8, 0, 0, 0, 0):
        for _ in range(count):
            worker = controller.submit('alice', b'hello')
            controller.pool.take(worker)
        print('forecast, target, actual:', controller.tick())
