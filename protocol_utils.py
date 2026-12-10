"""Tier 1.5: CRC-protected, addressed, byte-stuffed ASCII frames."""

import socket
import secrets
import re
import zlib
from dataclasses import dataclass
from typing import Optional

MAX_MESSAGE_BYTES = 65_536
CHUNK_SIZE = 4096
LENGTH_SIZE = 4
MAC_SIZE = 6
HEADER_SIZE = LENGTH_SIZE + 2 * MAC_SIZE
CRC_SIZE = 4
MAX_BODY_SIZE = HEADER_SIZE + MAX_MESSAGE_BYTES + CRC_SIZE
DEFAULT_SERVER_MAC = bytes.fromhex("020000000001")
DEFAULT_CLIENT_MAC = bytes.fromhex("020000000002")
DEFAULT_TIMEOUT = 5.0
DEFAULT_HOST = '127.0.0.1'
DEFAULT_PORT = 5000
FLAG = 0x7E
ESCAPE = 0x7D
ESCAPE_XOR = 0x20


class ProtocolError(ValueError):
    """Malformed, oversized, or incomplete frame."""


class ChecksumError(ProtocolError):
    """A complete frame failed CRC-32 verification."""


def crc32(data: bytes) -> int:
    """CRC-32/ISO-HDLC as an unsigned integer (standard check: CBF43926)."""
    return zlib.crc32(data) & 0xffffffff


def encode_ascii(message: str) -> bytes:
    payload = message.encode('ascii')
    if len(payload) > MAX_MESSAGE_BYTES:
        raise ValueError('message exceeds maximum size')
    return payload


def validate_mac(address: bytes) -> bytes:
    """Require a six-octet locally administered unicast identifier."""
    if not isinstance(address, bytes) or len(address) != MAC_SIZE or address[0] & 3 != 2:
        raise ValueError('MAC must be a six-byte locally administered unicast address')
    return address


def parse_mac(value: str) -> bytes:
    if not isinstance(value, str) or not re.fullmatch(r'[0-9a-fA-F]{2}(?::[0-9a-fA-F]{2}){5}', value):
        raise ValueError('MAC must use six colon-separated hexadecimal octets')
    return validate_mac(bytes.fromhex(value.replace(':', '')))


def format_mac(address: bytes) -> str:
    return ':'.join(f'{b:02x}' for b in validate_mac(address))


def generate_mac(*, exclude: bytes = DEFAULT_SERVER_MAC) -> bytes:
    """Random 46-bit locally administered unicast ID, excluding the server."""
    validate_mac(exclude)
    while True:
        address = bytearray(secrets.token_bytes(MAC_SIZE))
        address[0] = (address[0] & 0xfc) | 2
        result = bytes(address)
        if result != exclude:
            return result


@dataclass(frozen=True)
class Frame:
    destination: bytes
    source: bytes
    message: str
    payload: Optional[bytes] = None


def encode_frame(message: str, *, source: bytes = DEFAULT_CLIENT_MAC,
                 destination: bytes = DEFAULT_SERVER_MAC, binary: bool = False) -> bytes:
    payload = message if binary else encode_ascii(message)
    if not isinstance(payload, bytes) or len(payload) > MAX_MESSAGE_BYTES:
        raise ValueError("invalid frame payload")
    validate_mac(source)
    validate_mac(destination)
    if source == destination:
        raise ValueError('source and destination MAC must differ')
    body = len(payload).to_bytes(LENGTH_SIZE, 'big') + destination + source + payload
    body += crc32(body).to_bytes(CRC_SIZE, 'big')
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

    read_frame returns Frame or None on EOF; read_message is a payload-only helper. Strict by default: any
    ProtocolError is terminal. With recover=True, malformed candidates are
    discarded through the next flag (which also starts the next candidate).
    A truncated candidate at EOF is terminal in either mode.
    """

    def __init__(self, connection: socket.socket, *, recover: bool = False, binary: bool = False):
        self._connection = connection
        self._recover = recover
        self._binary = binary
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
        self.checksum_errors = 0

    def _reset(self):
        self._body.clear()
        self._expected = None
        self._escaped = False
        self._discard = False

    def _error(self, reason: str, *, boundary: bool = False,
               error_type=ProtocolError):
        self.errors += 1
        if error_type is ChecksumError:
            self.checksum_errors += 1
        self._reset()
        if not self._recover:
            self._failed = True
            raise error_type(reason)
        # If the error was detected at a flag, that flag already resyncs us.
        self._discard = not boundary

    def _byte(self, byte: int) -> Optional[Frame]:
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
            received_crc = int.from_bytes(self._body[-CRC_SIZE:], 'big')
            if crc32(self._body[:-CRC_SIZE]) != received_crc:
                self._error('CRC-32 checksum mismatch', boundary=True,
                            error_type=ChecksumError)
                return None
            try:
                payload = bytes(self._body[HEADER_SIZE:-CRC_SIZE])
                message = '' if self._binary else payload.decode('ascii')
            except UnicodeDecodeError:
                self._error('frame contains non-ASCII payload', boundary=True)
                return None
            destination = bytes(self._body[LENGTH_SIZE:LENGTH_SIZE + MAC_SIZE])
            source = bytes(self._body[LENGTH_SIZE + MAC_SIZE:HEADER_SIZE])
            try:
                validate_mac(destination)
                validate_mac(source)
                if source == destination:
                    raise ValueError('source and destination MAC must differ')
            except ValueError as exc:
                self._error(str(exc), boundary=True)
                return None
            self._reset()
            return Frame(destination, source, message, payload if self._binary else None)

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
            self._error('frame length mismatch: excess body bytes')
            return None
        self._body.append(byte)
        if len(self._body) == LENGTH_SIZE:
            size = int.from_bytes(self._body, 'big')
            if size > MAX_MESSAGE_BYTES:
                self._error('frame exceeds maximum size')
            else:
                self._expected = HEADER_SIZE + size + CRC_SIZE
        return None

    def read_frame(self) -> Optional[Frame]:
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

    def read_message(self) -> Optional[str]:
        """Payload-only compatibility helper; does not enforce endpoint identity."""
        frame = self.read_frame()
        return None if frame is None else frame.message
