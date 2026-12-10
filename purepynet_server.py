"""PurePyNet MVP 0.3: sequential byte-stuffed TCP echo server."""

import argparse
import socket
import sys

from protocol_utils import DEFAULT_HOST, DEFAULT_PORT, DEFAULT_TIMEOUT, FrameReader, encode_frame


def create_listener(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> socket.socket:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind((host, port))
        listener.listen()
    except BaseException:
        listener.close()
        raise
    return listener


def handle_connection(connection: socket.socket, timeout: float = DEFAULT_TIMEOUT) -> None:
    connection.settimeout(timeout)
    reader = FrameReader(connection, recover=True)
    try:
        while True:
            message = reader.read_message()
            if message is None:
                return
            connection.sendall(encode_frame(message))
    finally:
        if reader.errors:
            print(f'Discarded {reader.errors} malformed frame(s) or noise region(s)', file=sys.stderr)


def serve_one(listener: socket.socket, timeout: float = DEFAULT_TIMEOUT) -> bool:
    connection, address = listener.accept()
    with connection:
        try:
            handle_connection(connection, timeout)
        except (OSError, ValueError) as exc:
            print(f'Connection {address}: {exc}', file=sys.stderr)
            return False
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host', default=DEFAULT_HOST)
    parser.add_argument('--port', type=int, default=DEFAULT_PORT)
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error('port must be between 0 and 65535')
    try:
        with create_listener(args.host, args.port) as listener:
            host, port = listener.getsockname()
            print(f'Listening on {host}:{port}', flush=True)
            while True:
                serve_one(listener)
    except KeyboardInterrupt:
        return 0
    except OSError as exc:
        print(f'Server error: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
