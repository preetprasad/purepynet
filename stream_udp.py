"""Bounded IPv4 loopback datagram carrier for the opt-in stream adapters."""
import socket
import ipaddress
from dataclasses import dataclass


@dataclass
class DatagramStats:
    sent: int = 0
    received: int = 0
    oversized: int = 0
    foreign: int = 0
    malformed: int = 0
    dropped: int = 0


def _address(address, *, bind=False):
    host, port = address
    ip = ipaddress.IPv4Address(host)
    if not ip.is_loopback or type(port) is not int or not (0 if bind else 1) <= port <= 65535:
        raise ValueError('numeric IPv4 loopback address required')
    return str(ip), port


class UDPAdapter:
    """Single-threaded nonblocking carrier; caller advances stream timers.

    A full OS send queue is treated as packet loss, not as successful delivery.
    No authentication is provided by loopback address filtering.
    """
    def __init__(self, address=('127.0.0.1', 0), *, max_datagram=4096):
        address = _address(address, bind=True)
        if type(max_datagram) is not int or not 1 <= max_datagram <= 65507:
            raise ValueError('invalid datagram limit')
        self.max_datagram = max_datagram
        self.stats = DatagramStats()
        self.peer = None
        self.closed = False
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            self.socket.bind(address)
            self.socket.setblocking(False)
            self.address = self.socket.getsockname()
        except BaseException:
            self.socket.close()
            raise

    def set_peer(self, address):
        if self.closed:
            raise RuntimeError('adapter closed')
        if self.peer is not None:
            raise RuntimeError('peer already configured')
        self.peer = _address(address)

    def transmit(self, wire):
        if self.closed or self.peer is None:
            raise RuntimeError('adapter closed or unconfigured')
        if not isinstance(wire, bytes) or not 1 <= len(wire) <= self.max_datagram:
            raise ValueError('invalid datagram size')
        try:
            self.socket.sendto(wire, self.peer)
        except BlockingIOError:
            self.stats.dropped += 1
        else:
            self.stats.sent += 1

    def poll(self, receive, *, budget=64):
        """Process at most budget datagrams, including rejected packets."""
        if self.closed or self.peer is None:
            raise RuntimeError('adapter closed or unconfigured')
        if type(budget) is not int or budget < 1 or not callable(receive):
            raise ValueError('invalid poll arguments')
        count = 0
        while count < budget:
            try:
                wire, source = self.socket.recvfrom(self.max_datagram + 1)
            except BlockingIOError:
                break
            count += 1
            if source != self.peer:
                self.stats.foreign += 1
            elif len(wire) > self.max_datagram:
                self.stats.oversized += 1
            else:
                try:
                    receive(wire)
                except ValueError:
                    self.stats.malformed += 1
                else:
                    self.stats.received += 1
        return count

    def close(self):
        if not self.closed:
            self.closed = True
            self.socket.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def demo():
    from simulation import Simulation
    from stream_congestion import PacedStream
    sim = Simulation()
    with UDPAdapter() as left, UDPAdapter() as right:
        left.set_peer(right.address); right.set_peer(left.address)
        a = PacedStream(sim, b'key', left.transmit)
        b = PacedStream(sim, b'key', right.transmit)
        try:
            a.request_window()
            right.poll(b.receive); left.poll(a.receive)
            a.send(b'loopback')
            right.poll(b.receive); left.poll(a.receive)
            assert b.read() == (b'loopback',)
            print('UDP loopback stream delivered')
        finally:
            a.close(); b.close()


if __name__ == '__main__':
    demo()
