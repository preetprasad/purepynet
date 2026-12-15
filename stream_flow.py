"""Opt-in, chunk-credit flow control over PurePyStream selective ACKs."""
from collections import deque
from dataclasses import dataclass
from custom_protocol import wrap, unwrap
from purepystream import LAYER, MAX_CHUNK
from stream_sack import AckRanges, SelectiveStream, MAX_ABSOLUTE, MAX_WINDOW


@dataclass(frozen=True)
class WindowUpdate:
    """Irrevocable absolute right edge and an atomic selective ACK snapshot."""
    ack: AckRanges
    edge: int

    def __post_init__(self):
        if (not isinstance(self.ack, AckRanges) or type(self.edge) is not int or
                not self.ack.frontier <= self.edge <= min(MAX_ABSOLUTE, self.ack.frontier + MAX_WINDOW) or
                any(hi >= self.edge for _, hi in self.ack.ranges)):
            raise ValueError('invalid receive credit')

    def encode(self):
        _, header, payload, _ = unwrap(self.ack.encode())
        return wrap(LAYER, b'\x03' + header[1:] + self.edge.to_bytes(8, 'big'), payload)

    @classmethod
    def decode(cls, wire):
        layer, header, payload, nested = unwrap(wire)
        if len(header) != 18 or header[:1] != b'\x03':
            raise ValueError('invalid window update')
        ack = AckRanges._decode(layer, b'\x02' + header[1:10], payload, nested)
        return cls(ack, int.from_bytes(header[10:], 'big'))


PROBE = wrap(LAYER, b'\x04\x00', b'')


class FlowControlledStream(SelectiveStream):
    """Pull-based duplex stream; credit is measured in chunks, not bytes.

    Both peers must opt in. No assumed remote capacity: send() may raise
    BufferError until the initial advertisement arrives. Retry after running
    the simulator; blocked data remains owned by the caller.
    """
    def __init__(self, sim, key, transmit, *, window=16, capacity=None,
                 initial_sequence=0, probe_retries=5, **timer_options):
        if capacity is None:
            capacity = window
        if (type(window) is not int or type(capacity) is not int or
                not 1 <= capacity <= window <= MAX_WINDOW):
            raise ValueError('invalid receive capacity')
        if type(initial_sequence) is not int or not 0 <= initial_sequence <= MAX_ABSOLUTE - capacity:
            raise ValueError('invalid initial sequence')
        if type(probe_retries) is not int or probe_retries < 0:
            raise ValueError('invalid probe retry budget')
        self._ready = deque()
        super().__init__(sim, key, transmit, self._ready.append, window=window, **timer_options)
        self.endpoint._send = self.endpoint._receive = initial_sequence
        self._initial_sequence = self._consumed = self._peer_edge = initial_sequence
        self.capacity = capacity
        self.probe_retries = probe_retries
        self._probe_token = None
        self.probes = 0

    @property
    def receive_edge(self):
        return min(MAX_ABSOLUTE, self._consumed + self.capacity)

    @property
    def buffered(self):
        return len(self._ready) + len(self.endpoint._buffer)

    @property
    def readable(self):
        return len(self._ready)

    @property
    def peer_credit(self):
        return max(0, self._peer_edge - self.endpoint._send)

    def _advertise(self):
        ack = AckRanges.from_buffer(self.endpoint._receive, self.endpoint._buffer)
        self.transmit(WindowUpdate(ack, self.receive_edge).encode())

    def _cancel_probe(self):
        if self._probe_token is not None:
            self.sim.cancel(self._probe_token)
            self._probe_token = None

    def _probe(self, remaining, delay):
        # Schedule before transmit: a synchronous response can cancel this timer.
        self._probe_token = None
        if self.closed or self.peer_credit:
            return
        if remaining:
            self._probe_token = self.sim.schedule(delay, self._probe, remaining - 1,
                                                  min(self.rto.maximum, delay * 2))
        self.probes += 1
        self.transmit(PROBE)

    def request_window(self):
        """Solicit credit, with a finite exponentially backed-off probe budget."""
        if self.closed:
            raise RuntimeError('stream closed')
        if not self.peer_credit and self._probe_token is None:
            self._probe(self.probe_retries, self.rto.value)

    def send(self, data):
        if self.closed:
            raise RuntimeError('stream closed')
        if not isinstance(data, bytes) or not 1 <= len(data) <= MAX_CHUNK:
            raise ValueError('invalid chunk')
        if self.endpoint._send >= MAX_ABSOLUTE:
            raise OverflowError('absolute sequence space exhausted')
        if not self.peer_credit:
            self.request_window()
            if self.closed:
                raise RuntimeError('stream closed')
            if not self.peer_credit:
                raise BufferError('receiver credit exhausted; retry after update')
        return super().send(data)

    def read(self, count=1):
        """Consume up to count ordered chunks; only consumption releases credit."""
        if self.closed:
            raise RuntimeError('stream closed')
        if type(count) is not int or count < 1:
            raise ValueError('invalid read count')
        chunks = tuple(self._ready.popleft() for _ in range(min(count, len(self._ready))))
        if chunks:
            self._consumed += len(chunks)
            self._advertise()
        return chunks

    def receive(self, wire):
        if self.closed:
            return
        layer, header, payload, nested = unwrap(wire)
        if header[:1] == b'\x03':
            update = WindowUpdate.decode(wire)
            if update.ack.frontier < self._initial_sequence:
                raise ValueError('ACK precedes stream origin')
            # Parent validates all ACK claims before mutating pending timers.
            super().receive(update.ack.encode())
            self._peer_edge = max(self._peer_edge, update.edge)
            if self.peer_credit:
                self._cancel_probe()
            return
        if header[:1] == b'\x04':
            if wire != PROBE:
                raise ValueError('invalid window probe')
            self._advertise()
            return
        if header[:1] != b'\x00':
            raise ValueError('flow-controlled stream requires window ACKs')
        chunks, _ = self.endpoint.receive(wire, right_edge=self.receive_edge)
        self._ready.extend(chunks)
        # Even a rejected out-of-credit packet gets the current snapshot, never
        # an ACK claiming receipt of that packet.
        self._advertise()

    def close(self):
        self._cancel_probe()
        super().close()
        self.endpoint._pending.clear()
        self.endpoint._buffer.clear()
        self._ready.clear()


if __name__ == '__main__':
    from simulation import Simulation
    sim = Simulation()
    a = FlowControlledStream(sim, b'key', lambda w: b.receive(w))
    b = FlowControlledStream(sim, b'key', lambda w: a.receive(w), capacity=2)
    a.send(b'one'); a.send(b'two')
    try:
        a.send(b'three')
    except BufferError:
        print('receiver full:', b.buffered, 'credit:', a.peer_credit)
    print('read:', b.read())
    a.send(b'three')
    print('read:', b.read(2), 'credit:', a.peer_credit)
    sim.run()
    print('pending timers:', sim.pending)
