"""PurePyNet MVP 0.3: persistent byte-stuffed ASCII TCP echo client."""

import argparse
import socket
import sys
from typing import Iterable, List

from protocol_utils import DEFAULT_HOST, DEFAULT_PORT, DEFAULT_TIMEOUT, FrameReader, ProtocolError, encode_frame


def exchange_many(messages: Iterable[str], host: str = DEFAULT_HOST,
                  port: int = DEFAULT_PORT, timeout: float = DEFAULT_TIMEOUT) -> List[str]:
    # Validate all requests before connecting. Send/read in lockstep to avoid
    # deadlocking when both peers have filled their socket send buffers.
    requests = [(message, encode_frame(message)) for message in messages]
    if not requests:
        return []
    responses = []
    with socket.create_connection((host, port), timeout=timeout) as connection:
        reader = FrameReader(connection)
        for message, frame in requests:
            connection.sendall(frame)
            response = reader.read_message()
            if response is None:
                raise ProtocolError('peer closed before sending response frame')
            if response != message:
                raise ProtocolError('echo response does not match request')
            responses.append(response)
    return responses


def exchange(message: str, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT,
             timeout: float = DEFAULT_TIMEOUT) -> str:
    return exchange_many([message], host, port, timeout)[0]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('messages', nargs='+', help='ASCII messages to send over one connection')
    parser.add_argument('--host', default=DEFAULT_HOST)
    parser.add_argument('--port', type=int, default=DEFAULT_PORT)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error('port must be between 1 and 65535')
    try:
        for response in exchange_many(args.messages, args.host, args.port):
            print(response)
    except (OSError, ValueError) as exc:
        print(f'Client error: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
