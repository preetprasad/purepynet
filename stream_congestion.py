"""Chunk-counted congestion control and tick pacing for PurePyStream."""
from fractions import Fraction
from stream_flow import FlowControlledStream
from stream_sack import MAX_ABSOLUTE
from purepystream import MAX_CHUNK
from custom_protocol import unwrap


class CongestionWindow:
    """Reno-inspired slow start and additive increase; timeout loss response.

    Credit counts newly acknowledged chunks, never duplicate ACK snapshots.
    This is not TCP Reno or a byte-fair congestion controller.
    """
    def __init__(self, limit, initial=1, threshold=8):
        if (any(type(x) is not int for x in (limit, initial, threshold)) or
                not 1 <= initial <= limit <= 256 or threshold < 1):
            raise ValueError('invalid congestion window')
        self.limit = limit
        self.cwnd = initial
        self.ssthresh = min(limit, threshold)
        self.credit = 0
        self.losses = 0

    def acknowledged(self, count):
        if type(count) is not int or count < 0:
            raise ValueError('invalid ACK count')
        # At most one chunk of growth per newly acknowledged chunk in slow
        # start; one per current window in congestion avoidance.
        for _ in range(min(count, self.limit)):
            if self.cwnd >= self.limit:
                self.credit = 0
                break
            if self.cwnd < self.ssthresh:
                self.cwnd += 1
            else:
                self.credit += 1
                if self.credit >= self.cwnd:
                    self.credit -= self.cwnd
                    self.cwnd += 1

    def timeout(self, flight):
        if type(flight) is not int or flight < 1:
            raise ValueError('invalid flight size')
        self.ssthresh = min(self.limit, max(2, flight // 2))
        self.cwnd = 1
        self.credit = 0
        self.losses += 1


class PacedStream(FlowControlledStream):
    """Opt-in sender policy; unchanged MVP 7.4 wire format and pull API.

    Caller retains unsent chunks on BufferError and retries after simulator
    progress. ACKs and window probes are not charged against data pacing.
    """
    def __init__(self, sim, key, transmit, *, window=16, initial_cwnd=1,
                 ssthresh=8, initial_rtt=4, min_spacing=1, **options):
        if (type(initial_rtt) is not int or initial_rtt < 1 or
                type(min_spacing) is not int or min_spacing < 1):
            raise ValueError('invalid pacing configuration')
        super().__init__(sim, key, transmit, window=window, **options)
        self.congestion = CongestionWindow(window, initial_cwnd, ssthresh)
        self.initial_rtt = initial_rtt
        self.min_spacing = min_spacing
        self.next_send_tick = sim.now
        self._recovery_end = None
        self._deferred = set()

    @property
    def spacing(self):
        rtt = self.rto.srtt if self.rto.srtt is not None else Fraction(self.initial_rtt)
        rate = rtt / self.congestion.cwnd
        return max(self.min_spacing, -(-rate.numerator // rate.denominator))

    @property
    def send_credit(self):
        span = self.endpoint._send - min(self.pending) if self.pending else 0
        return max(0, min(self.peer_credit, self.endpoint.window - span,
                          self.congestion.cwnd - len(self.pending)))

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
        if not self.send_credit:
            raise BufferError('congestion, send window or receiver credit exhausted')
        if self._deferred or self.sim.now < self.next_send_tick:
            raise BufferError('pacing delay; retry after simulator progress')
        # Reserve before sending: a synchronous ACK may re-enter the sender.
        self.next_send_tick = self.sim.now + self.spacing
        return super().send(data)

    def receive(self, wire):
        if self.closed:
            return
        kind = unwrap(wire)[1][:1]
        before = set(self.pending) if kind == b'\x03' else None
        super().receive(wire)  # validates ACK before congestion state changes
        if before is not None:
            removed = before - self.pending.keys()
            self._deferred.difference_update(removed)
            # Do not grow on ACKs of the flight already implicated in loss.
            self.congestion.acknowledged(sum(self._recovery_end is None or
                                            seq >= self._recovery_end for seq in removed))
            if self._recovery_end is not None and not any(seq < self._recovery_end for seq in self.pending):
                self._recovery_end = None

    def _timeout(self, seq):
        if self.closed or seq not in self.pending:
            self._deferred.discard(seq)
            return
        wire, start, delay, count, _ = self.pending[seq]
        if count >= self.retries:
            super()._timeout(seq)
            return
        if seq not in self._deferred:
            # One reduction per outstanding loss epoch; a subsequent retry of
            # the same frame is a fresh timeout and must reduce again.
            if self._recovery_end is None or seq >= self._recovery_end or count:
                self.congestion.timeout(len(self.pending))
                self._recovery_end = self.endpoint._send
        if self.sim.now < self.next_send_tick:
            self._deferred.add(seq)
            token = self.sim.schedule(self.next_send_tick-self.sim.now, self._timeout, seq)
            self.pending[seq] = (wire, start, delay, count, token)
            return
        self._deferred.discard(seq)
        self.next_send_tick = self.sim.now + self.spacing
        super()._timeout(seq)

    def close(self):
        self._deferred.clear()
        super().close()


def congested_experiment(paced=True, chunks=60, queue_limit=4, seed=0):
    """Deterministic single bottleneck with serialization and finite queue."""
    import random
    from collections import deque
    from simulation import Simulation
    from stream_flow import PROBE
    if (type(chunks) is not int or not 1 <= chunks <= 1000 or
            type(queue_limit) is not int or not 1 <= queue_limit <= 256 or type(seed) is not int):
        raise ValueError('invalid experiment configuration')
    rng = random.Random(seed)
    sim = Simulation()
    queue = deque()
    dropped = attempts = peak = 0
    timestamps = []
    delivered = []
    def forward(wire):
        nonlocal dropped, attempts, peak
        if wire == PROBE:
            sim.schedule(1, receiver.receive, wire)
            return
        attempts += 1
        timestamps.append(sim.now)
        while queue and queue[0] <= sim.now:
            queue.popleft()
        if len(queue) >= queue_limit:
            dropped += 1
            return
        finish = max(sim.now, queue[-1] if queue else sim.now) + 3
        queue.append(finish)
        peak = max(peak, len(queue))
        sim.schedule(finish-sim.now+1, receiver.receive, wire)
    def backward(wire):
        sim.schedule(rng.randrange(1, 3), sender.receive, wire)
    cls = PacedStream if paced else FlowControlledStream
    sender = cls(sim, b'educational', forward, window=16, initial=20,
                 maximum=100, retries=20)
    receiver = FlowControlledStream(sim, b'educational', backward, window=16)
    expected = [i.to_bytes(2, 'big') for i in range(chunks)]
    sent = 0
    for tick in range(1, chunks*200+1):
        while sent < chunks and not sender.failed:
            try:
                sender.send(expected[sent])
            except BufferError:
                break
            sent += 1
        sim.run(until=tick)
        delivered.extend(receiver.read(16))
        if delivered == expected and not sender.pending:
            break
        if sender.failed:
            break
    result = dict(delivered=len(delivered), ordered=delivered == expected,
                  ticks=sim.now, attempts=attempts, drops=dropped,
                  peak_queue=peak, retransmissions=sender.retransmissions,
                  loss_events=sender.congestion.losses if paced else None,
                  minimum_spacing=min((b-a for a,b in zip(timestamps,timestamps[1:])), default=None))
    sender.close(); receiver.close(); sim.run()
    return result


if __name__ == '__main__':
    import json
    print(json.dumps({name: congested_experiment(paced) for name, paced in
                      [('unpaced', False), ('paced', True)]}, indent=2, sort_keys=True))
