"""Tick-driven retransmission adapter for the existing PurePyStream wire format."""
from fractions import Fraction
from custom_protocol import unwrap
from purepystream import StreamEndpoint
from simulation import Simulation
from stream_sequence import unwrap_sequence


class RTO:
    """RFC 6298-inspired estimator in logical ticks, not TCP compliance."""
    def __init__(self, initial=10, minimum=1, maximum=600):
        if any(type(x) is not int for x in (initial, minimum, maximum)) or not 1 <= minimum <= initial <= maximum:
            raise ValueError('invalid timer bounds')
        self.minimum, self.maximum = minimum, maximum
        self.value = initial
        self.srtt = self.variation = None

    def sample(self, ticks):
        if type(ticks) is not int or ticks < 0:
            raise ValueError('invalid RTT')
        r = Fraction(ticks)
        if self.srtt is None:
            self.srtt, self.variation = r, r/2
        else:
            self.variation = (3*self.variation + abs(self.srtt-r))/4
            self.srtt = (7*self.srtt+r)/8
        estimate = self.srtt + max(1, 4*self.variation)
        self.value = min(self.maximum, max(self.minimum, -(-estimate.numerator//estimate.denominator)))


class TimedStream:
    """One timer per outstanding frame; finite retry budget; no wire changes.

    Transmit and delivery callbacks execute synchronously; the simulator owns time.
    Exhaustion fails the whole stream because ordered delivery cannot skip a gap.
    """
    def __init__(self, sim, key, transmit, deliver, *, window=16, initial=10,
                 minimum=1, maximum=600, retries=5):
        if not isinstance(sim, Simulation) or not callable(transmit) or not callable(deliver):
            raise ValueError('invalid adapter')
        if type(retries) is not int or retries < 0:
            raise ValueError('invalid retry budget')
        self.sim, self.transmit, self.deliver = sim, transmit, deliver
        self.endpoint = StreamEndpoint(key, window)
        self.rto = RTO(initial, minimum, maximum)
        self.retries = retries
        self.pending = {}
        self.closed = self.failed = False
        self.retransmissions = 0

    def send(self, data):
        if self.closed:
            raise RuntimeError('stream closed')
        wire = self.endpoint.send(data)
        seq = self.endpoint._send - 1
        delay = self.rto.value
        token = self.sim.schedule(delay, self._timeout, seq)
        self.pending[seq] = (wire, self.sim.now, delay, 0, token)
        self.transmit(wire)
        return seq

    def _timeout(self, seq):
        wire, start, delay, count, _ = self.pending[seq]
        if count >= self.retries:
            self.failed = True
            self.close()
            return
        delay = min(self.rto.maximum, delay*2)
        token = self.sim.schedule(delay, self._timeout, seq)
        self.pending[seq] = (wire, start, delay, count+1, token)
        self.retransmissions += 1
        self.transmit(wire)

    def receive(self, wire):
        if self.closed:
            return
        chunks, ack = self.endpoint.receive(wire)  # validate before touching timers
        header = unwrap(wire)[1]
        if header[0] == 1:
            seq = unwrap_sequence(int.from_bytes(header[2:], 'big'), self.endpoint._send)
            entry = self.pending.pop(seq, None)
            if entry is not None:
                _, start, _, count, token = entry
                self.sim.cancel(token)
                if not count:  # Karn: ambiguous retransmitted samples excluded
                    self.rto.sample(self.sim.now-start)
        for chunk in chunks:
            self.deliver(chunk)
        if ack is not None and not self.closed:
            self.transmit(ack)

    def close(self):
        self.closed = True
        for entry in self.pending.values():
            self.sim.cancel(entry[-1])
        self.pending.clear()


if __name__ == '__main__':
    sim = Simulation()
    attempts = []
    def tx(wire):
        attempts.append(sim.now)
        if len(attempts) > 1:
            sim.schedule(2, b.receive, wire)
    a = TimedStream(sim, b'key', tx, print)
    b = TimedStream(sim, b'key', lambda w: sim.schedule(2, a.receive, w),
                    lambda chunk: print('delivered', sim.now, chunk))
    a.send(b'hello')
    sim.run()
    print('attempts', attempts, 'pending', sim.pending, 'RTO', a.rto.value)
