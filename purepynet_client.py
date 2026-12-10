"""PurePyNet MVP 0.5: CRC-protected, persistent MAC-addressed ASCII TCP echo client."""

import argparse
import socket
import sys
from typing import Iterable, List, Optional

from protocol_utils import DEFAULT_HOST, DEFAULT_PORT, DEFAULT_TIMEOUT, FrameReader, ProtocolError, encode_frame, DEFAULT_SERVER_MAC, generate_mac, parse_mac, validate_mac


def exchange_many(messages: Iterable[str], host: str = DEFAULT_HOST,
                  port: int = DEFAULT_PORT, timeout: float = DEFAULT_TIMEOUT, *,
                  client_mac: Optional[bytes] = None, server_mac: bytes = DEFAULT_SERVER_MAC) -> List[str]:
    # Validate all requests before connecting. Send/read in lockstep to avoid
    # deadlocking when both peers have filled their socket send buffers.
    validate_mac(server_mac)
    if client_mac is None:
        client_mac = generate_mac(exclude=server_mac)
    validate_mac(client_mac)
    if client_mac == server_mac:
        raise ValueError('client and server MAC must differ')
    requests = [(message, encode_frame(message, source=client_mac, destination=server_mac))
                for message in messages]
    if not requests:
        return []
    responses = []
    with socket.create_connection((host, port), timeout=timeout) as connection:
        reader = FrameReader(connection)
        for message, frame in requests:
            connection.sendall(frame)
            response = reader.read_frame()
            if response is None:
                raise ProtocolError('peer closed before sending response frame')
            if response.source != server_mac or response.destination != client_mac:
                raise ProtocolError('echo response MAC address mismatch')
            if response.message != message:
                raise ProtocolError('echo response does not match request')
            responses.append(response.message)
    return responses


def exchange(message: str, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT,
             timeout: float = DEFAULT_TIMEOUT, *, client_mac: Optional[bytes] = None,
             server_mac: bytes = DEFAULT_SERVER_MAC) -> str:
    return exchange_many([message], host, port, timeout, client_mac=client_mac, server_mac=server_mac)[0]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('messages', nargs='+', help='ASCII messages to send over one connection')
    parser.add_argument('--host', default=DEFAULT_HOST)
    parser.add_argument('--port', type=int, default=DEFAULT_PORT)
    parser.add_argument('--mac', type=parse_mac, help='simulated client MAC (random by default)')
    parser.add_argument('--server-mac', type=parse_mac, default=DEFAULT_SERVER_MAC)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error('port must be between 1 and 65535')
    try:
        for response in exchange_many(args.messages, args.host, args.port, client_mac=args.mac, server_mac=args.server_mac):
            print(response)
    except (OSError, ValueError) as exc:
        print(f'Client error: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
