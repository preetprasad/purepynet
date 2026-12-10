"""Tier 1.3: delimited, byte-stuffed length-prefixed ASCII frames."""

import socket
from typing import Optional

MAX_MESSAGE_BYTES = 65_536
CHUNK_SIZE = 4096
HEADER_SIZE = 4
DEFAULT_TIMEOUT = 5.0
DEFAULT_HOST = '127.0.0.1'
DEFAULT_PORT = 5000
FLAG = 0x7E
ESCAPE = 0x7D
ESCAPE_XOR = 0x20


class ProtocolError(ValueError):
    """Malformed, oversized, or incomplete frame."""


def encode_ascii(message: str) -> bytes:
    payload = message.encode('ascii')
    if len(payload) > MAX_MESSAGE_BYTES:
        raise ValueError('message exceeds maximum size')
    return payload


def encode_frame(message: str) -> bytes:
    payload = encode_ascii(message)
    body = len(payload).to_bytes(HEADER_SIZE, 'big') + payload
    wire = bytearray([FLAG])
    for byte in body:
        if byte in (FLAG, ESCAPE):
            wire.extend((ESCAPE, byte ^ ESCAPE_XOR))
        else:
            wire.append(byte)
    wire.append(FLAG)
    return bytes(wire)


class FrameReader:
    """Incremental reader; one per connection, no concurrent calls.

    None means EOF, '' is a real empty message. Strict by default: any
    ProtocolError is terminal. With recover=True, malformed candidates are
    discarded through the next flag (which also starts the next candidate).
    A truncated candidate at EOF is terminal in either mode.
    """

    def __init__(self, connection: socket.socket, *, recover: bool = False):
        self._connection = connection
        self._recover = recover
        self._chunk = b''
        self._offset = 0
        self._eof = False
        self._failed = False
        self._started = False
        self._discard = False
        self._escaped = False
        self._body = bytearray()
        self._expected = None
        self.errors = 0

    def _reset(self):
        self._body.clear()
        self._expected = None
        self._escaped = False
        self._discard = False

    def _error(self, reason: str, *, boundary: bool = False):
        self.errors += 1
        self._reset()
        if not self._recover:
            self._failed = True
            raise ProtocolError(reason)
        # If the error was detected at a flag, that flag already resyncs us.
        self._discard = not boundary

    def _byte(self, byte: int) -> Optional[str]:
        # Raw flags ALWAYS take precedence over the escape state. This allows
        # recovery from a dangling escape immediately before a new frame.
        if byte == FLAG:
            if not self._started or self._discard:
                self._started = True
                self._reset()
                return None
            if self._escaped:
                self._error('dangling escape at frame boundary', boundary=True)
                return None
            if not self._body:
                return None  # consecutive flags are idle, not empty messages
            if self._expected is None or len(self._body) != self._expected:
                self._error('frame length mismatch', boundary=True)
                return None
            try:
                message = self._body[HEADER_SIZE:].decode('ascii')
            except UnicodeDecodeError:
                self._error('frame contains non-ASCII payload', boundary=True)
                return None
            self._reset()
            return message

        if self._discard:
            return None
        if not self._started:
            self._error('data before opening flag')
            return None
        if self._escaped:
            self._escaped = False
            if byte not in (FLAG ^ ESCAPE_XOR, ESCAPE ^ ESCAPE_XOR):
                self._error('invalid escape sequence')
                return None
            byte ^= ESCAPE_XOR
        elif byte == ESCAPE:
            self._escaped = True
            return None

        # Do not store bytes beyond the announced length or size limit.
        if self._expected is not None and len(self._body) >= self._expected:
            self._error('frame length mismatch: excess payload')
            return None
        self._body.append(byte)
        if len(self._body) == HEADER_SIZE:
            size = int.from_bytes(self._body, 'big')
            if size > MAX_MESSAGE_BYTES:
                self._error('frame exceeds maximum size')
            else:
                self._expected = HEADER_SIZE + size
        return None

    def read_message(self) -> Optional[str]:
        if self._failed:
            raise ProtocolError('reader is unusable after a terminal error')
        while not self._eof:
            if self._offset == len(self._chunk):
                self._chunk = self._connection.recv(CHUNK_SIZE)
                self._offset = 0
                if not self._chunk:
                    self._eof = True
                    if self._body or self._escaped or self._discard:
                        if not self._discard:
                            self.errors += 1
                        self._failed = True
                        raise ProtocolError('EOF inside frame or before resynchronisation')
                    return None
            byte = self._chunk[self._offset]
            self._offset += 1
            message = self._byte(byte)
            if message is not None:
                return message
        return None
