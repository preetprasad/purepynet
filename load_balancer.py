"""Tier 9.1: deterministic client-to-handler load balancing simulation."""


class LoadBalancer:
    def __init__(self, workers):
        if type(workers) is not int or not 1 <= workers <= 256:
            raise ValueError('workers must be an integer in 1..256')
        self._queues = [[] for _ in range(workers)]

    def handler(self, client_id):
        if not isinstance(client_id, str) or not client_id:
            raise ValueError('client ID must be a nonempty string')
        # FNV-1a, fixed 32-bit arithmetic; independent of Python hash seed.
        value = 2166136261
        for byte in client_id.encode('utf-8'):
            value = ((value ^ byte) * 16777619) & 0xffffffff
        return value % len(self._queues)

    def submit(self, client_id, payload):
        index = self.handler(client_id)
        if not isinstance(payload, bytes):
            raise ValueError('payload must be bytes')
        self._queues[index].append((client_id, payload))
        return index

    def pending(self):
        return tuple(len(queue) for queue in self._queues)

    def take(self, worker):
        if type(worker) is not int or not 0 <= worker < len(self._queues):
            raise ValueError('invalid worker index')
        queue = self._queues[worker]
        return queue.pop(0) if queue else None


if __name__ == '__main__':
    pool = LoadBalancer(4)
    for client in ('alice', 'bob', 'carol', 'alice'):
        print(client, 'handler', pool.submit(client, b'hello'))
    print('pending', pool.pending())
