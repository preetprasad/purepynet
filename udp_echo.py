"""Optional UDP echo service over PurePyNet's TCP-backed simulated link."""
import argparse
import socket
from fragmentation import Reassembler, fragment
from ipv4 import IPv4Packet, DEFAULT_CLIENT_IP, DEFAULT_SERVER_IP
from protocol_utils import (FrameReader, encode_frame,
                            DEFAULT_SERVER_MAC, ProtocolError, generate_mac)
from purepynet_server import create_listener
from udp import Datagram, Dispatcher, encapsulate, decapsulate, echo, PROTOCOL


def handle(connection, server_ip=DEFAULT_SERVER_IP, service_port=7):
    connection.settimeout(5)
    reader = FrameReader(connection, recover=True, binary=True)
    receiver = Reassembler()
    services = Dispatcher(server_ip)
    services.bind(service_port, echo)
    identity = None
    while True:
        frame = reader.read_frame()
        if frame is None:
            return
        if frame.destination != DEFAULT_SERVER_MAC:
            continue
        try:
            packet = IPv4Packet.decode(frame.payload)
            if packet.destination != server_ip or packet.source == server_ip or packet.protocol != PROTOCOL:
                continue
            candidate = (frame.source, packet.source)
            if identity is not None and candidate != identity:
                continue
            # Scope pending fragments to the link identity before UDP validation.
            # The underlying link is sequential; no UDP session is established.
            if identity is None:
                identity = candidate
            packet = receiver.push(frame.payload)
            if packet is None:
                continue
            response = services.deliver(packet.encode())
        except ValueError:
            continue
        if response is not None:
            connection.sendall(encode_frame(response, source=DEFAULT_SERVER_MAC,
                                            destination=frame.source, binary=True))


def exchange(payloads, host='127.0.0.1', port=5000, *, source_port=49152,
             destination_port=7, client_ip=DEFAULT_CLIENT_IP, server_ip=DEFAULT_SERVER_IP,
             mtu=65535):
    """Application echo round trips; timeout propagates, with no retries."""
    mac = generate_mac()
    replies = []
    with socket.create_connection((host, port), timeout=5) as conn:
        reader = FrameReader(conn, binary=True)
        for i, payload in enumerate(payloads):
            packet = encapsulate(Datagram(source_port, destination_port, payload),
                                 client_ip, server_ip, identification=i % 65536)
            for piece in fragment(packet, mtu):
                conn.sendall(encode_frame(piece.encode(), source=mac, binary=True))
            frame = reader.read_frame()
            if frame is None or (frame.source, frame.destination) != (DEFAULT_SERVER_MAC, mac):
                raise ProtocolError('missing or misaddressed UDP echo response')
            reply = IPv4Packet.decode(frame.payload)
            d = decapsulate(reply)
            if (reply.source, reply.destination, reply.identification, d) != (
                server_ip, client_ip, packet.identification, Datagram(destination_port, source_port, payload)):
                raise ProtocolError('UDP echo response mismatch')
            replies.append(d.payload)
    return replies


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['server', 'client'])
    parser.add_argument('messages', nargs='*')
    parser.add_argument('--port', type=int, default=5000, help='underlying TCP port')
    parser.add_argument('--udp-port', type=int, default=7, help='simulated UDP service port')
    parser.add_argument('--mtu', type=int, default=65535)
    args = parser.parse_args()
    if not 1 <= args.udp_port <= 65535:
        parser.error('UDP service port must be 1..65535')
    if args.mode == 'server':
        with create_listener(port=args.port) as listener:
            print(listener.getsockname()[1], flush=True)
            while True:
                conn, _ = listener.accept()
                with conn:
                    try:
                        handle(conn, service_port=args.udp_port)
                    except (OSError, ValueError):
                        pass
    else:
        for payload in exchange((m.encode('utf-8') for m in args.messages), port=args.port,
                                destination_port=args.udp_port, mtu=args.mtu):
            print(payload.decode('utf-8'))


if __name__ == '__main__':
    main()
