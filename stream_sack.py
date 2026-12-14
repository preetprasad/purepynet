"""Bounded cumulative/selective acknowledgements for PurePyStream (not TCP SACK)."""
from dataclasses import dataclass
from custom_protocol import wrap, unwrap
from purepystream import LAYER, MAX_SEQ
from stream_timers import TimedStream
from stream_sequence import MOD

MAX_WINDOW = 256
MAX_RANGES = 128
MAX_ABSOLUTE = (1 << 64) - 1


@dataclass(frozen=True)
class AckRanges:
    """All sequences below frontier, plus canonical inclusive disjoint ranges."""
    frontier: int
    ranges: tuple = ()
    extended: bool = False

    def __post_init__(self):
        if type(self.frontier) is not int or not 0 <= self.frontier <= (MAX_ABSOLUTE if self.extended else MOD):
            raise ValueError('invalid frontier')
        if type(self.ranges) is not tuple or len(self.ranges) > MAX_RANGES:
            raise ValueError('too many or invalid ranges')
        if self.extended and self.frontier <= MOD and not any(isinstance(p, tuple) and len(p) == 2 and type(p[1]) is int and p[1] >= MOD for p in self.ranges):
            raise ValueError("unnecessary extended ACK")
        previous = self.frontier-1
        for pair in self.ranges:
            if type(pair) is not tuple or len(pair) != 2:
                raise ValueError('invalid range')
            lo, hi = pair
            if (type(lo) is not int or type(hi) is not int or
                    not previous+1 < lo <= hi <= min(MAX_ABSOLUTE if self.extended else MAX_SEQ, self.frontier+MAX_WINDOW-1)):
                raise ValueError('noncanonical or out-of-window range')
            previous = hi

    @classmethod
    def from_buffer(cls, frontier, sequences):
        # Only used with a bounded receiver buffer; reject excess input early.
        values = set()
        for seq in sequences:
            if (type(seq) is not int or not frontier < seq <= min(MAX_ABSOLUTE, frontier+MAX_WINDOW-1)):
                raise ValueError('invalid buffered sequence')
            values.add(seq)
        ranges = []
        for seq in sorted(values):
            if ranges and seq == ranges[-1][1]+1:
                ranges[-1] = (ranges[-1][0], seq)
            else:
                ranges.append((seq, seq))
        return cls(frontier, tuple(ranges), frontier > MOD or any(hi >= MOD for _, hi in ranges))

    def covers(self, seq):
        return 0 <= seq < self.frontier or any(lo <= seq <= hi for lo, hi in self.ranges)

    def encode(self):
        header = bytes((2, int(self.extended)))+self.frontier.to_bytes(8, 'big')
        width = 8 if self.extended else 4
        payload = b''.join(lo.to_bytes(width, 'big')+hi.to_bytes(width, 'big') for lo, hi in self.ranges)
        return wrap(LAYER, header, payload)

    @classmethod
    def decode(cls, wire):
        return cls._decode(*unwrap(wire))

    @classmethod
    def _decode(cls, layer, header, payload, nested):
        width = 8 if header[:2] == b'\x02\x01' else 4
        if (layer != LAYER or nested or len(header) != 10 or header[:2] not in (b'\x02\x00', b'\x02\x01')
                or len(payload) % (2*width) or len(payload) > MAX_RANGES*2*width):
            raise ValueError('invalid selective ACK envelope')
        return cls(int.from_bytes(header[2:], 'big'), tuple(
            (int.from_bytes(payload[i:i+width], 'big'), int.from_bytes(payload[i+width:i+2*width], 'big'))
            for i in range(0, len(payload), 2*width)), width == 8)


class SelectiveStream(TimedStream):
    """Opt-in range ACK adapter; data frames and per-frame ACK acceptance unchanged.

    Receiver snapshots are irrevocable: buffered data is retained until delivered.
    One unambiguous RTT sample at most per range ACK avoids overweighting a batch.
    """
    def receive(self, wire):
        if self.closed:
            return
        layer, header, payload, nested = unwrap(wire)
        if header[:1] == b'\x02':
            ack = AckRanges._decode(layer, header, payload, nested)
            sent = self.endpoint._send
            if ack.frontier > sent or any(hi >= sent for _, hi in ack.ranges):
                raise ValueError('ACK claims unsent sequence')
            # Check the whole message before changing state. Iterate only outstanding
            # frames (bounded by the send window), never the numeric prefix.
            covered = [seq for seq in self.pending if ack.covers(seq)]
            samples = []
            for seq in covered:
                _, start, _, count, token = self.pending.pop(seq)
                self.endpoint._pending.pop(seq, None)
                self.sim.cancel(token)
                if not count:
                    samples.append((seq, self.sim.now-start))
            if samples:
                self.rto.sample(max(samples)[1])
            return
        if header[:1] == b'\x01':
            return super().receive(wire)
        chunks, ack = self.endpoint.receive(wire)
        snapshot = (AckRanges.from_buffer(self.endpoint._receive, self.endpoint._buffer).encode()
                    if ack is not None else None)
        for chunk in chunks:
            self.deliver(chunk)
        if snapshot is not None and not self.closed:
            self.transmit(snapshot)


if __name__ == '__main__':
    from simulation import Simulation
    sim = Simulation()
    attempts, delivered, acks = [], [], []
    def tx(wire):
        seq = int.from_bytes(unwrap(wire)[1][2:], 'big')
        attempts.append((sim.now, seq))
        if seq != 0 or sim.now:
            sim.schedule(2, b.receive, wire)
    def ack(wire):
        acks.append(AckRanges.decode(wire))
        # Lose the first ACK; the next snapshot also acknowledges frame 1.
        if len(acks) > 1:
            sim.schedule(2, a.receive, wire)
    a = SelectiveStream(sim, b'key', tx, print)
    b = SelectiveStream(sim, b'key', ack, delivered.append)
    for data in (b'zero', b'one', b'two'):
        a.send(data)
    sim.run()
    print('ACK snapshots', acks)
    print('attempts', attempts)
    print('delivered', delivered, 'retransmissions', a.retransmissions, 'pending', sim.pending)
