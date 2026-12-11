"""PurePyNet MVP 0.5: CRC-protected, sequential MAC-addressed TCP echo server."""

import argparse
import socket
import sys
import time

from protocol_utils import DEFAULT_HOST, DEFAULT_PORT, DEFAULT_TIMEOUT, FrameReader, encode_frame, DEFAULT_SERVER_MAC, format_mac, parse_mac, validate_mac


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


def handle_connection(connection: socket.socket, timeout: float = DEFAULT_TIMEOUT, *,
                      server_mac: bytes = DEFAULT_SERVER_MAC, metrics=None) -> None:
    validate_mac(server_mac)
    connection.settimeout(timeout)
    reader = FrameReader(connection, recover=True)
    client_mac = None
    filtered = 0
    try:
        while True:
            frame = reader.read_frame()
            if frame is None:
                return
            if frame.destination != server_mac or frame.source == server_mac:
                filtered += 1
                continue
            if client_mac is None:
                client_mac = frame.source
            elif frame.source != client_mac:
                filtered += 1
                continue
            started = time.monotonic()
            connection.sendall(encode_frame(frame.message, source=server_mac,
                                            destination=client_mac))
            if metrics is not None:
                metrics.echoed(time.monotonic() - started)
    finally:
        if metrics is not None:
            metrics.discarded(filtered, reader.checksum_errors, reader.errors)
        if filtered:
            print(f'Filtered {filtered} address-mismatched frame(s)', file=sys.stderr)
        if reader.checksum_errors:
            print(f'CRC-32 mismatches: {reader.checksum_errors}', file=sys.stderr)
        if reader.errors:
            print(f'Discarded {reader.errors} malformed frame(s) or noise region(s)', file=sys.stderr)


def serve_one(listener: socket.socket, timeout: float = DEFAULT_TIMEOUT, *,
              server_mac: bytes = DEFAULT_SERVER_MAC) -> bool:
    connection, address = listener.accept()
    with connection:
        try:
            handle_connection(connection, timeout, server_mac=server_mac)
        except (OSError, ValueError) as exc:
            print(f'Connection {address}: {exc}', file=sys.stderr)
            return False
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host', default=DEFAULT_HOST)
    parser.add_argument('--port', type=int, default=DEFAULT_PORT)
    parser.add_argument('--mac', type=parse_mac, default=DEFAULT_SERVER_MAC, help='simulated server MAC')
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error('port must be between 0 and 65535')
    try:
        with create_listener(args.host, args.port) as listener:
            host, port = listener.getsockname()
            print(f'Listening on {host}:{port} (MAC {format_mac(args.mac)})', flush=True)
            while True:
                serve_one(listener, server_mac=args.mac)
    except KeyboardInterrupt:
        return 0
    except OSError as exc:
        print(f'Server error: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
