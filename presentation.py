"""Tier 5.1: explicit text/binary encoding for dialogue payloads."""
import base64
import binascii
from enum import IntEnum
from dialogue import MAX_PAYLOAD

class Encoding(IntEnum):
    UTF8 = 1
    BINARY = 2
    BASE64 = 3


def encode(value, encoding):
    """Return a tagged payload; Base64 represents bytes, not text."""
    encoding = Encoding(encoding)
    if encoding == Encoding.UTF8:
        if not isinstance(value, str):
            raise TypeError('UTF8 requires str')
        body = value.encode('utf-8', errors='strict')
    else:
        if not isinstance(value, bytes):
            raise TypeError('binary encodings require bytes')
        body = base64.b64encode(value) if encoding == Encoding.BASE64 else value
    if len(body) >= MAX_PAYLOAD:
        raise ValueError('presentation payload too large')
    return bytes([encoding]) + body


def decode(payload):
    """Return (encoding, value), rejecting malformed or noncanonical input."""
    if not isinstance(payload, bytes):
        raise TypeError('payload must be bytes')
    if not 1 <= len(payload) <= MAX_PAYLOAD:
        raise ValueError('invalid presentation length')
    encoding = Encoding(payload[0])
    body = payload[1:]
    if encoding == Encoding.UTF8:
        value = body.decode('utf-8', errors='strict')
    elif encoding == Encoding.BASE64:
        try:
            value = base64.b64decode(body, validate=True)
        except binascii.Error as exc:
            raise ValueError('invalid Base64') from exc
        if base64.b64encode(value) != body:
            raise ValueError('noncanonical Base64')
    else:
        value = body
    return encoding, value


if __name__ == '__main__':
    for mode, value in [(Encoding.UTF8, 'Hello 世界'), (Encoding.BINARY, b'\x00\xff'), (Encoding.BASE64, b'\x00\xff')]:
        wire = encode(value, mode)
        assert decode(wire) == (mode, value)
        print(mode.name, wire.hex())
