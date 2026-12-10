"""Tier 1.1 transport helpers; no application framing or third-party libraries."""

import socket

MAX_MESSAGE_BYTES = 65_536
CHUNK_SIZE = 4096
DEFAULT_TIMEOUT = 5.0
DEFAULT_HOST = '127.0.0.1'
DEFAULT_PORT = 5000


def encode_ascii(message: str) -> bytes:
    payload = message.encode('ascii')
    if len(payload) > MAX_MESSAGE_BYTES:
        raise ValueError('message exceeds maximum size')
    return payload


def receive_ascii(connection: socket.socket) -> str:
    """Read a single ASCII message until the peer half-closes its write side."""
    data = bytearray()
    while True:
        chunk = connection.recv(CHUNK_SIZE)
        if not chunk:
            return data.decode('ascii')
        if len(data) + len(chunk) > MAX_MESSAGE_BYTES:
            raise ValueError('message exceeds maximum size')
        data.extend(chunk)
