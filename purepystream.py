"""Tier 10.2: deterministic reliable datagrams; educational XOR, not secure."""
from custom_protocol import wrap, unwrap
from stream_sequence import MOD, unwrap_sequence

LAYER = 42
MAX_CHUNK = 1024
MAX_SEQ = 2**32 - 1


def _rle(data):
    out = bytearray()
    i = 0
    while i < len(data):
        n = 1
        while i+n < len(data) and n < 255 and data[i+n] == data[i]:
            n += 1
        out.extend((n, data[i]))
        i += n
    return bytes(out)


def _expand(data):
    if len(data) % 2:
        raise ValueError('invalid RLE')
    out = bytearray()
    for i in range(0, len(data), 2):
        n = data[i]
        if not n or len(out)+n > MAX_CHUNK:
            raise ValueError('invalid RLE size')
        out.extend(bytes((data[i+1],))*n)
    return bytes(out)


class StreamEndpoint:
    """One direction of a stream per endpoint pair; caller drives retransmission."""
    def __init__(self, key, window=16):
        if not isinstance(key, bytes) or not 1 <= len(key) <= 256:
            raise ValueError('invalid key')
        if type(window) is not int or not 1 <= window <= 256:
            raise ValueError('invalid window')
        self._key = key
        self.window = window
        self._send = self._receive = 0
        self._pending = {}
        self._buffer = {}

    def _xor(self, data, seq):
        return bytes(b ^ self._key[(i+seq) % len(self._key)] for i,b in enumerate(data))

    def send(self, data):
        if not isinstance(data, bytes) or not 1 <= len(data) <= MAX_CHUNK:
            raise ValueError('invalid chunk')
        # Bound sequence span, not just number of unacknowledged packets.
        if self._pending and self._send-min(self._pending) >= self.window:
            raise BufferError('send window full')
        seq = self._send
        packed = _rle(data)
        mode = int(len(packed) < len(data))
        wire = wrap(LAYER, bytes((0,mode))+(seq % MOD).to_bytes(4,'big'), self._xor(packed if mode else data, seq % MOD))
        self._pending[seq] = wire
        self._send += 1
        return wire

    def retransmit(self):
        return tuple(self._pending.values())

    def receive(self, wire, *, right_edge=None):
        """Return (ordered chunks, ACK or None); optional exclusive receive edge.

        The flow-control adapter uses an absolute edge to retain application
        backpressure even after the contiguous receive frontier advances.
        """
        layer, header, payload, nested = unwrap(wire)
        if layer != LAYER or nested or len(header) != 6:
            raise ValueError('invalid PPS envelope')
        kind, mode = header[:2]
        seq = int.from_bytes(header[2:], 'big')
        if kind == 1:
            seq = unwrap_sequence(seq, self._send)
            if mode or payload or not 0 <= seq < self._send:
                raise ValueError('invalid ACK')
            self._pending.pop(seq, None)
            return (), None
        if kind != 0 or mode not in (0,1) or not 1 <= len(payload) <= MAX_CHUNK:
            raise ValueError('invalid data frame')
        data = self._xor(payload, seq)
        if mode:
            data = _expand(data)
        seq = unwrap_sequence(seq, self._receive)
        if (seq < 0 or seq >= self._receive+self.window or
                (right_edge is not None and seq >= right_edge)):
            return (), None
        ack = wrap(LAYER, b'\x01\x00'+header[2:], b'')
        if seq < self._receive:
            return (), ack
        if seq in self._buffer and self._buffer[seq] != data:
            raise ValueError('conflicting duplicate')
        self._buffer[seq] = data
        ordered = []
        while self._receive in self._buffer:
            ordered.append(self._buffer.pop(self._receive))
            self._receive += 1
        return tuple(ordered), ack


if __name__ == '__main__':
    a, b = StreamEndpoint(b'example'), StreamEndpoint(b'example')
    first, second = a.send(b'hello'), a.send(b'x'*100)
    chunks, ack = b.receive(second)
    a.receive(ack)
    print('out of order:', chunks)
    chunks, ack = b.receive(a.retransmit()[0])
    a.receive(ack)
    print('ordered:', chunks[0], len(chunks[1]), 'pending:', len(a.retransmit()))
