"""Tier 5.2: bounded zlib compression of presentation envelopes."""
import zlib
from presentation import encode, decode
from dialogue import MAX_PAYLOAD

# Separate envelope; 0 means stored, 1 means RFC 1950 zlib stream.
def compress(payload):
    """Wrap a valid presentation envelope, preferring smaller wire size."""
    decode(payload)
    packed = zlib.compress(payload)
    if len(packed) < len(payload):
        wire = b'\x01' + packed
    else:
        wire = b'\x00' + payload
    if len(wire) > MAX_PAYLOAD:
        raise ValueError('compression envelope too large')
    return wire


def decompress(wire):
    """Unwrap exactly one bounded stream; reject trailing or truncated data."""
    if not isinstance(wire, bytes):
        raise TypeError('wire must be bytes')
    if not 2 <= len(wire) <= MAX_PAYLOAD:
        raise ValueError('invalid compression envelope length')
    if wire[0] == 0:
        payload = wire[1:]
    elif wire[0] == 1:
        stream = zlib.decompressobj()
        try:
            payload = stream.decompress(wire[1:], MAX_PAYLOAD + 1)
        except zlib.error as exc:
            raise ValueError('invalid zlib stream') from exc
        if (len(payload) > MAX_PAYLOAD or not stream.eof or
                stream.unused_data or stream.unconsumed_tail):
            raise ValueError('invalid or oversized zlib stream')
    else:
        raise ValueError('unknown compression mode')
    decode(payload)
    return payload


def encode_compressed(value, encoding):
    return compress(encode(value, encoding))


def decode_compressed(wire):
    return decode(decompress(wire))


if __name__ == '__main__':
    from presentation import Encoding
    original = encode('PurePyNet ' * 100, Encoding.UTF8)
    wire = compress(original)
    assert decompress(wire) == original
    print(f'{len(original)} -> {len(wire)} bytes; round trip OK')
