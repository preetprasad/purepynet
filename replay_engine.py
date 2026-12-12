"""Bounded classic PCAP reader and logical-clock replay (Tier 11.3)."""
from packet_capture import MAX_SNAPLEN, LINKTYPE_RAW, LINKTYPE_ETHERNET, LINKTYPE_USER0

MAX_RECORDS = 100000
MAX_CAPTURE_BYTES = 64 * 1024 * 1024


class PcapReader:
    """Single-pass reader; caller owns stream. Records are (time_us, bytes, wire_len)."""
    def __init__(self, stream):
        self.stream = stream
        self.failed = False
        self.count = 0
        self.bytes = 0
        header = self._read(24)
        magic = header[:4]
        if magic not in (b'\xd4\xc3\xb2\xa1', b'\xa1\xb2\xc3\xd4'):
            raise ValueError('unsupported PCAP magic')
        self.order = 'little' if magic[0] == 0xd4 else 'big'
        if (self._int(header[4:6]), self._int(header[6:8])) != (2, 4):
            raise ValueError('unsupported PCAP version')
        self.snaplen = self._int(header[16:20])
        self.linktype = self._int(header[20:24])
        if not 1 <= self.snaplen <= MAX_SNAPLEN or self.linktype not in (LINKTYPE_RAW, LINKTYPE_ETHERNET, LINKTYPE_USER0):
            raise ValueError('unsupported capture configuration')

    def _int(self, data):
        return int.from_bytes(data, self.order)

    def _read(self, size, eof=False):
        data = bytearray()
        while len(data) < size:
            part = self.stream.read(size - len(data))
            if not isinstance(part, bytes) or len(part) > size - len(data):
                raise ValueError('invalid binary stream')
            if not part:
                if eof and not data:
                    return None
                raise ValueError('truncated capture')
            data.extend(part)
        return bytes(data)

    def __iter__(self):
        return self

    def __next__(self):
        if self.failed:
            raise ValueError('reader failed')
        try:
            header = self._read(16, eof=True)
            if header is None:
                raise StopIteration
            sec, us, captured, original = (self._int(header[i:i+4]) for i in range(0, 16, 4))
            if us >= 1000000 or captured > self.snaplen or captured > original:
                raise ValueError('invalid record metadata')
            if self.count >= MAX_RECORDS or self.bytes + captured > MAX_CAPTURE_BYTES:
                raise ValueError('capture limit exceeded')
            packet = self._read(captured)
            self.count += 1
            self.bytes += captured
            return sec * 1000000 + us, packet, original
        except StopIteration:
            raise
        except Exception:
            self.failed = True
            raise


def replay(reader, deliver):
    """Validate entire capture before delivery; stable chronological order.

    Callback receives elapsed microseconds, captured bytes and original length.
    No sleeping or network I/O; callback exceptions propagate without retry.
    """
    records = sorted(reader, key=lambda record: record[0])
    if not records:
        return 0
    start = records[0][0]
    for timestamp, packet, original in records:
        deliver(timestamp - start, packet, original)
    return len(records)


if __name__ == '__main__':
    import sys
    if len(sys.argv) != 2:
        sys.exit('usage: python replay_engine.py FILE.pcap')
    with open(sys.argv[1], 'rb') as stream:
        count = replay(PcapReader(stream), lambda t, p, n: print(t, len(p), n))
    print('replayed', count, 'packets')
