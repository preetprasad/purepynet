"""Tier 1.2: length-prefixed ASCII frames over TCP."""

import socket
from typing import Optional

MAX_MESSAGE_BYTES = 65_536
CHUNK_SIZE = 4096
HEADER_SIZE = 4
DEFAULT_TIMEOUT = 5.0
DEFAULT_HOST = '127.0.0.1'
DEFAULT_PORT = 5000


class ProtocolError(ValueError):
    """Malformed, oversized, or incomplete frame."""


def encode_ascii(message: str) -> bytes:
    payload = message.encode('ascii')
    if len(payload) > MAX_MESSAGE_BYTES:
        raise ValueError('message exceeds maximum size')
    return payload


def encode_frame(message: str) -> bytes:
    payload = encode_ascii(message)
    return len(payload).to_bytes(HEADER_SIZE, 'big') + payload


class FrameReader:
    """One reader per connection; retain surplus bytes between messages.

    None means clean EOF between frames; an empty string is a real frame.
    After any error, discard the reader and close the connection.
    """

    def __init__(self, connection: socket.socket):
        self._connection = connection
        self._buffer = bytearray()
        self._eof = False

    def _fill(self, size: int) -> bool:
        while len(self._buffer) < size and not self._eof:
            chunk = self._connection.recv(CHUNK_SIZE)
            if chunk:
                self._buffer.extend(chunk)
            else:
                self._eof = True
        return len(self._buffer) >= size

    def read_message(self) -> Optional[str]:
        if not self._fill(HEADER_SIZE):
            if self._buffer:
                raise ProtocolError('EOF inside frame header')
            return None
        size = int.from_bytes(self._buffer[:HEADER_SIZE], 'big')
        if size > MAX_MESSAGE_BYTES:
            raise ProtocolError('frame exceeds maximum size')
        end = HEADER_SIZE + size
        if not self._fill(end):
            raise ProtocolError('EOF inside frame payload')
        try:
            message = self._buffer[HEADER_SIZE:end].decode('ascii')
        except UnicodeDecodeError as exc:
            raise ProtocolError('frame contains non-ASCII payload') from exc
        del self._buffer[:end]
        return message
