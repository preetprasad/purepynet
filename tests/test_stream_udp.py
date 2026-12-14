import socket
import unittest
from simulation import Simulation
from stream_udp import UDPAdapter
from stream_flow import FlowControlledStream
from stream_congestion import PacedStream


class UDPTests(unittest.TestCase):
    def pair(self, **options):
        a = UDPAdapter(**options); self.addCleanup(a.close)
        b = UDPAdapter(**options); self.addCleanup(b.close)
        a.set_peer(b.address); b.set_peer(a.address)
        return a, b

    def test_address_validation(self):
        for host in ('0.0.0.0', '8.8.8.8', '::1', 'localhost'):
            with self.assertRaises(ValueError): UDPAdapter((host, 0))
        with UDPAdapter() as a:
            with self.assertRaises(ValueError): a.set_peer(('127.0.0.1', 0))

    def test_budget_and_bidirectional(self):
        a, b = self.pair(); got = []
        for data in (b'a', b'b', b'c'): a.transmit(data)
        self.assertEqual(b.poll(got.append, budget=2), 2)
        self.assertEqual(b.poll(got.append), 1)
        self.assertEqual(got, [b'a', b'b', b'c'])
        b.transmit(b'd'); a.poll(got.append)
        self.assertEqual(got[-1], b'd')

    def test_rejection(self):
        a, b = self.pair(max_datagram=8)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as foreign:
            foreign.sendto(b'x', b.address)
        a.socket.sendto(b'x'*9, b.address)
        a.transmit(b'bad')
        def reject(wire): raise ValueError('malformed')
        self.assertEqual(b.poll(reject), 3)
        self.assertEqual((b.stats.foreign,b.stats.oversized,b.stats.malformed), (1,1,1))
        with self.assertRaises(ValueError): a.transmit(b'x'*9)

    def test_close(self):
        a, b = self.pair(); a.close(); a.close()
        self.assertEqual(a.socket.fileno(), -1)
        with self.assertRaises(RuntimeError): a.transmit(b'x')
        with self.assertRaises(RuntimeError): a.poll(lambda x: None)

    def test_stream_retransmission_and_duplex(self):
        for cls in (FlowControlledStream, PacedStream):
            with self.subTest(cls=cls):
                a, b = self.pair(); sim = Simulation()
                x = cls(sim,b'k',a.transmit); y = cls(sim,b'k',b.transmit)
                self.addCleanup(x.close); self.addCleanup(y.close)
                x.request_window(); y.request_window()
                b.poll(y.receive); a.poll(x.receive); b.poll(y.receive)
                x.send(b'first'); b.poll(lambda wire: None) # deliberate loss
                sim.run(until=sim.now+x.rto.value)
                b.poll(y.receive); a.poll(x.receive)
                self.assertEqual(y.read(), (b'first',))
                y.send(b'reply'); a.poll(x.receive); b.poll(y.receive)
                self.assertEqual(x.read(), (b'reply',))
                self.assertFalse(x.pending); self.assertFalse(y.pending)
                x.close(); y.close()
