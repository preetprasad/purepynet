"""Tier 11.1: classic PCAP export using explicit integer byte encoding."""

LINKTYPE_ETHERNET = 1
LINKTYPE_RAW = 101  # File-format LINKTYPE_RAW, not platform DLT_RAW.
LINKTYPE_USER0 = 147
MAX_SNAPLEN = 262144
_MAX_U32 = (1 << 32) - 1


def _u32(value):
    return value.to_bytes(4, 'little')


class PcapWriter:
    """Write one classic PCAP stream. Caller owns the binary output stream.

    Timestamps are nonnegative integer microseconds on a caller-defined clock.
    Capture bytes are deliberately opaque: malformed packets can be recorded.
    """
    def __init__(self, stream, linktype=LINKTYPE_RAW, snaplen=65535):
        if type(linktype) is not int or linktype not in (LINKTYPE_RAW, LINKTYPE_ETHERNET, LINKTYPE_USER0):
            raise ValueError('unsupported capture link type')
        if type(snaplen) is not int or not 1 <= snaplen <= MAX_SNAPLEN:
            raise ValueError('invalid capture snapshot length')
        if not callable(getattr(stream, 'write', None)):
            raise ValueError('expected writable binary stream')
        self._stream = stream
        self._snaplen = snaplen
        self._linktype = linktype
        self._failed = False
        self._count = 0
        # Magic, version 2.4, two reserved fields, snaplen, linktype.
        self._write(b'\xd4\xc3\xb2\xa1\x02\x00\x04\x00' + b'\0' * 8
                    + _u32(snaplen) + _u32(linktype))

    @property
    def count(self):
        return self._count

    @property
    def snaplen(self):
        return self._snaplen

    @property
    def linktype(self):
        return self._linktype

    def _write(self, data):
        if self._failed:
            raise OSError('capture stream failed; start a new capture')
        try:
            if self._stream.write(data) != len(data):
                raise OSError('short capture write')
        except Exception:
            self._failed = True
            raise

    def write_packet(self, packet, timestamp_us):
        """Append a record; return the number of captured bytes, not wire bytes."""
        if not isinstance(packet, bytes) or len(packet) > _MAX_U32:
            raise ValueError('invalid capture packet')
        if type(timestamp_us) is not int or not 0 <= timestamp_us < (1 << 32) * 1_000_000:
            raise ValueError('timestamp outside PCAP microsecond range')
        seconds, micros = divmod(timestamp_us, 1_000_000)
        captured = packet[:self._snaplen]
        record = (_u32(seconds) + _u32(micros) + _u32(len(captured))
                  + _u32(len(packet)) + captured)
        self._write(record)
        self._count += 1
        return len(captured)


def demo(path):
    from udp import Datagram, encapsulate, decapsulate, echo
    request = encapsulate(Datagram(12345, 7, b'PurePyNet'), '192.0.2.2', '192.0.2.1')
    response = echo(request, decapsulate(request))
    with open(path, 'xb') as output:
        writer = PcapWriter(output)
        writer.write_packet(request.encode(), 1_000_000)
        writer.write_packet(response, 1_005_000)
    return writer.count


if __name__ == '__main__':
    import sys
    if len(sys.argv) != 2:
        sys.exit('usage: python packet_capture.py NEW_FILE.pcap')
    print('exported', demo(sys.argv[1]), 'packets to', sys.argv[1])
