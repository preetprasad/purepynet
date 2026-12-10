"""PurePyNet MVP 0.1: ASCII TCP echo client."""

import argparse
import socket
import sys

from protocol_utils import DEFAULT_HOST, DEFAULT_PORT, DEFAULT_TIMEOUT, encode_ascii, receive_ascii


def exchange(message: str, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT,
             timeout: float = DEFAULT_TIMEOUT) -> str:
    payload = encode_ascii(message)
    with socket.create_connection((host, port), timeout=timeout) as connection:
        connection.sendall(payload)
        connection.shutdown(socket.SHUT_WR)
        response = receive_ascii(connection)
        if response != message:
            raise ValueError('echo response does not match request')
        return response


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('message', help='ASCII message to send')
    parser.add_argument('--host', default=DEFAULT_HOST)
    parser.add_argument('--port', type=int, default=DEFAULT_PORT)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error('port must be between 1 and 65535')
    try:
        print(exchange(args.message, args.host, args.port))
    except (OSError, ValueError) as exc:
        print(f'Client error: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
