"""Explicit IPv4 mode over Tier 1 frames; legacy echo remains unchanged."""
import argparse
import socket
from fragmentation import Reassembler
from ipv4 import IPv4Packet, DEFAULT_CLIENT_IP, DEFAULT_SERVER_IP, PROTOCOL
from protocol_utils import FrameReader, encode_frame, DEFAULT_CLIENT_MAC, DEFAULT_SERVER_MAC, ProtocolError
from purepynet_server import create_listener


def handle(connection, server_ip=DEFAULT_SERVER_IP):
    connection.settimeout(5)
    reader = FrameReader(connection, recover=True, binary=True)
    identity = None
    reassembler = Reassembler()
    while True:
        frame = reader.read_frame()
        if frame is None:
            return
        if frame.destination != DEFAULT_SERVER_MAC:
            continue
        try:
            packet = IPv4Packet.decode(frame.payload)
        except ValueError:
            continue
        if packet.destination != server_ip or packet.source == server_ip or packet.protocol != PROTOCOL:
            continue
        candidate = (frame.source, packet.source)
        if identity is not None and identity != candidate:
            continue
        identity = candidate
        try:
            packet = reassembler.push(frame.payload)
        except ValueError:
            continue
        if packet is None:
            continue
        reply = IPv4Packet(server_ip, packet.source, packet.payload, identification=packet.identification)
        connection.sendall(encode_frame(reply.encode(), source=DEFAULT_SERVER_MAC, destination=frame.source, binary=True))


def exchange(messages, host='127.0.0.1', port=5000, client_ip=DEFAULT_CLIENT_IP, server_ip=DEFAULT_SERVER_IP):
    requests = [IPv4Packet(client_ip, server_ip, m.encode('ascii'), identification=i % 65536) for i,m in enumerate(messages)]
    wires = [encode_frame(p.encode(), binary=True) for p in requests]
    result = []
    with socket.create_connection((host, port), timeout=5) as conn:
        reader = FrameReader(conn, binary=True)
        for request, wire in zip(requests, wires):
            conn.sendall(wire)
            frame = reader.read_frame()
            if frame is None or frame.source != DEFAULT_SERVER_MAC or frame.destination != DEFAULT_CLIENT_MAC:
                raise ProtocolError('missing or misaddressed response')
            reply = IPv4Packet.decode(frame.payload)
            if reply.fragment_offset or reply.more_fragments:
                raise ProtocolError("unexpected fragmented response")
            if (reply.source, reply.destination, reply.protocol, reply.identification, reply.payload) != (server_ip, client_ip, PROTOCOL, request.identification, request.payload):
                raise ProtocolError('IPv4 response mismatch')
            result.append(reply.payload.decode('ascii'))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['server','client'])
    parser.add_argument('messages', nargs='*')
    parser.add_argument('--port', type=int, default=5000)
    args = parser.parse_args()
    if args.mode == 'server':
        with create_listener(port=args.port) as listener:
            print(listener.getsockname()[1], flush=True)
            while True:
                conn, _ = listener.accept()
                with conn:
                    try:
                        handle(conn)
                    except (OSError, ValueError):
                        pass
    else:
        for message in exchange(args.messages, port=args.port):
            print(message)

if __name__ == '__main__':
    main()
