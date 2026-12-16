"""Per-run deterministic trace for the single-threaded simulator."""
from collections import deque
from hashlib import sha256
import json


class Trace:
    """Keep a contiguous suffix. Byte budgets include the JSON envelope."""
    def __init__(self, capacity=512, max_bytes=65536):
        if type(capacity) is not int or not 1 <= capacity <= 65536:
            raise ValueError('invalid event capacity')
        if type(max_bytes) is not int or not 256 <= max_bytes <= 16777216:
            raise ValueError('invalid byte budget')
        self._capacity = capacity
        self._budget = max_bytes
        self._rows = deque()
        self._size = 0
        self._total = 0
        self._tick = 0

    def at(self, tick):
        if type(tick) is not int or not self._tick <= tick < 2**64:
            raise ValueError('invalid or decreasing tick')
        self._tick = tick

    def _header(self):
        return b'{"version":1,"dropped":%d,"events":[' % (self._total - len(self._rows))

    def emit(self, layer, event, key=None, node=None, index=None):
        if any(type(s) is not str or not 1 <= len(s) <= 32 or
               not s.isascii() or not s.isidentifier() for s in (layer, event)):
            raise ValueError('invalid label')
        if key is not None and (type(key) is not bytes or len(key) != 16):
            raise ValueError('expected 16-byte key')
        for n in (node, index):
            if n is not None and (type(n) is not int or not 0 <= n < 2**64):
                raise ValueError('invalid node or index')
        row = dict(id=self._total + 1, tick=self._tick, layer=layer, event=event,
                   request=None if key is None else sha256(key).hexdigest()[:32],
                   node=node, index=index)
        data = json.dumps(row, separators=(',', ':')).encode('ascii')
        self._total += 1
        self._rows.append(data)
        self._size += len(data) + 1
        # One delimiter per row, except the last. Account for the closing ]}.
        while self._rows and (len(self._rows) > self._capacity or
                              len(self._header()) + self._size + 1 > self._budget):
            self._size -= len(self._rows.popleft()) + 1

    def export(self):
        return self._header() + b','.join(self._rows) + b']}'


if __name__ == '__main__':
    from distributed_faults import scenario
    from structured_trace import Trace as Recorder
    trace = Recorder()
    scenario('partial', 'leader', 'lost_reply', trace=trace)
    print(trace.export().decode('ascii'))
