"""Tier 5.3 educational repeating-key XOR; NOT secure encryption."""
from dataclasses import dataclass
import re
from dialogue import MAX_PAYLOAD
from compression import compress, decompress
from presentation import encode, decode


def xor_bytes(data, key):
    if not isinstance(data, bytes) or not isinstance(key, bytes):
        raise TypeError('data and key must be bytes')
    if not 1 <= len(key) <= 256:
        raise ValueError('key must contain 1–256 bytes')
    return bytes(value ^ key[i % len(key)] for i, value in enumerate(data))


@dataclass(frozen=True, repr=False)
class ManualKey:
    """Out-of-band shared key; never transmitted by this module."""
    key: bytes

    def __post_init__(self):
        xor_bytes(b'', self.key)

    @classmethod
    def from_hex(cls, text):
        if not isinstance(text, str):
            raise TypeError('hex key must be text')
        if not re.fullmatch(r'(?:[0-9a-fA-F]{2}){1,256}', text):
            raise ValueError('expected 1–256 bytes of contiguous hex')
        return cls(bytes.fromhex(text))

    def encrypt(self, payload):
        decompress(payload)  # validate inner compression envelope
        return xor_bytes(payload, self.key)

    def decrypt(self, wire):
        if not isinstance(wire, bytes):
            raise TypeError('wire must be bytes')
        if not 2 <= len(wire) <= MAX_PAYLOAD:
            raise ValueError('invalid encrypted envelope length')
        payload = xor_bytes(wire, self.key)
        decompress(payload)
        return payload

    def encode(self, value, encoding):
        return self.encrypt(compress(encode(value, encoding)))

    def decode(self, wire):
        return decode(decompress(self.decrypt(wire)))


if __name__ == '__main__':
    from presentation import Encoding
    # Example only: both endpoints manually provision the same key.
    sender = ManualKey.from_hex('12345678')
    receiver = ManualKey.from_hex('12345678')
    wire = sender.encode('hello', Encoding.UTF8)
    assert receiver.decode(wire) == (Encoding.UTF8, 'hello')
    print('Educational XOR:', wire.hex(), '; round trip OK')
