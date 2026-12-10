import socket
import unittest
from dataclasses import replace
from tcp import ACK, SYN, MAX_DATA, MASK, Segment, Connection
from ipv4 import IPv4Packet
from protocol_utils import FrameReader, encode_frame, DEFAULT_CLIENT_MAC, DEFAULT_SERVER_MAC


class DataTests(unittest.TestCase):
    def peers(self, *, window=16, capacity=65535, isn=100):
        a = Connection('192.0.2.2', '192.0.2.1', 1234, 80, isn, send_window=window)
        b = Connection('192.0.2.1', '192.0.2.2', 80, 1234, 200, passive=True,
                       send_window=window, receive_capacity=capacity)
        b.receive(a.receive(b.receive(a.connect())))
        return a, b

    def segment(self, raw):
        p = IPv4Packet.decode(raw)
        return Segment.decode(p.payload, p.source, p.destination)

    def rewrite(self, raw, **kwargs):
        p = IPv4Packet.decode(raw)
        s = replace(self.segment(raw), **kwargs)
        return replace(p, payload=s.encode(p.source, p.destination)).encode()

    def test_binary_roundtrip_and_corruption(self):
        a, b = self.peers()
        packet = a.send_data(b'\x00\xff~}a')
        p = IPv4Packet.decode(packet)
        s = self.segment(packet)
        self.assertEqual(s.payload, b'\x00\xff~}a')
        bad = replace(p, payload=p.payload[:-1] + b'b').encode()
        with self.assertRaises(ValueError): b.receive(bad)
        self.assertEqual(b.read(), b'')
        a.receive(b.receive(packet))
        self.assertEqual(b.read(), s.payload)
        self.assertEqual(a.in_flight, 0)

    def test_wire_reference(self):
        s = Segment(1234,80,101,201,ACK,payload=b'abc')
        wire = s.encode('192.0.2.2','192.0.2.1')
        self.assertEqual(wire.hex(), '04d2005000000065000000c95010ffff611b0000616263')

    def test_max_segment(self):
        a,b = self.peers(window=65535)
        p = a.send_data(b'x'*MAX_DATA)
        self.assertEqual(len(p),65535)
        a.receive(b.receive(p))
        self.assertEqual(b.read(),b'x'*MAX_DATA)
        with self.assertRaises(ValueError): a.send_data(b'x'*(MAX_DATA+1))

    def test_window_and_cumulative_ack(self):
        a,b = self.peers(window=6)
        p,q = a.send_data(b'abc'),a.send_data(b'def')
        self.assertEqual((a.snd_una,a.snd_nxt,a.available_window),(101,107,0))
        with self.assertRaises(ValueError): a.send_data(b'g')
        b.receive(p)  # first ACK lost
        ack = b.receive(q)
        a.receive(ack)
        self.assertEqual((a.snd_una,a.available_window),(107,6))
        self.assertEqual(b.read(),b'abcdef')
        self.assertEqual(a.retransmit(),[])

    def test_out_of_order_and_replay(self):
        a,b = self.peers()
        p,q = a.send_data(b'abc'),a.send_data(b'def')
        a.receive(b.receive(q))
        self.assertEqual((a.snd_una,b.read()),(101,b''))
        for retry in a.retransmit(): a.receive(b.receive(retry))
        self.assertEqual(b.read(),b'abcdef')
        a.receive(b.receive(p))
        self.assertEqual(b.read(),b'')
        self.assertEqual(a.in_flight,0)

    def test_lost_ack_and_duplicates(self):
        a,b = self.peers()
        p = a.send_data(b'abc')
        b.receive(p)
        self.assertEqual(b.read(),b'abc')
        a.receive(b.receive(a.retransmit()[0]))
        self.assertEqual(b.read(),b'')
        self.assertEqual(a.in_flight,0)

    def test_partial_ack_and_stale_ack(self):
        a,b = self.peers()
        p = a.send_data(b'abcdef')
        ack = b.receive(self.rewrite(p,payload=b'abc'))
        a.receive(ack)
        self.assertEqual((a.snd_una,a.in_flight),(104,3))
        self.assertEqual(self.segment(a.retransmit()[0]).payload,b'def')
        a.receive(self.rewrite(ack,acknowledgment=101))
        self.assertEqual(a.snd_una,104)
        a.receive(b.receive(a.retransmit()[0]))
        self.assertEqual(b.read(),b'abcdef')

    def test_future_and_ambiguous_ack(self):
        a,b = self.peers()
        ack = b.receive(a.send_data(b'abc'))
        for n in (105,(a.snd_una+(1<<31))&MASK):
            with self.assertRaises(ValueError): a.receive(self.rewrite(ack,acknowledgment=n))
        self.assertEqual((a.snd_una,a.in_flight),(101,3))
        a.receive(ack)
        self.assertEqual(a.in_flight,0)

    def test_wraparound(self):
        a,b = self.peers(isn=MASK-2)
        p = a.send_data(b'abcd')
        self.assertEqual(a.snd_nxt,2)
        a.receive(b.receive(p))
        self.assertEqual((a.snd_una,b.rcv_nxt),(2,2))
        self.assertEqual(b.read(),b'abcd')

    def test_bidirectional_piggyback(self):
        a,b = self.peers()
        p,q = a.send_data(b'abc'),b.send_data(b'xyz')
        ack_a,ack_b = b.receive(p),a.receive(q)
        a.receive(ack_a); b.receive(ack_b)
        self.assertEqual((a.read(),b.read()),(b'xyz',b'abc'))
        self.assertEqual((a.in_flight,b.in_flight),(0,0))

    def test_bounded_receiver_and_retry(self):
        a,b = self.peers(capacity=4)
        p,q = a.send_data(b'abc'),a.send_data(b'def')
        a.receive(b.receive(p)); a.receive(b.receive(q))
        self.assertEqual(a.in_flight,3)
        self.assertEqual(b.read(),b'abc')
        a.receive(b.receive(a.retransmit()[0]))
        self.assertEqual(b.read(),b'def')
        self.assertEqual(a.in_flight,0)

    def test_close_with_outstanding_and_half_close(self):
        a,b = self.peers()
        p = a.send_data(b'abc')
        with self.assertRaises(ValueError): a.close()
        a.receive(b.receive(p))
        a.receive(b.receive(a.close()))
        b.receive(a.receive(b.send_data(b'end')))
        self.assertEqual(a.read(),b'end')
        b.receive(a.receive(b.close())); a.expire_time_wait()
        self.assertEqual((a.state,b.state),('CLOSED','CLOSED'))

    def test_invalid_data_and_windows(self):
        a,b = self.peers()
        for payload in (b'', 'abc', bytearray(b'x')):
            with self.assertRaises(ValueError): a.send_data(payload)
        with self.assertRaises(ValueError): Segment(1,2,0,0,SYN,payload=b'x').encode(a.local,b.local)
        with self.assertRaises(ValueError): Connection(a.local,b.local,1,2,send_window=0)
        with self.assertRaises(ValueError): Connection(a.local,b.local,1,2,receive_capacity=65536)
        self.assertEqual(a.in_flight,0)

    def test_socket_framed_exchange(self):
        a,b = self.peers()
        x,y = socket.socketpair()
        with x,y:
            x.settimeout(2); y.settimeout(2)
            payload = b'\x00\xff~}'
            x.sendall(encode_frame(a.send_data(payload),binary=True))
            f = FrameReader(y,binary=True).read_frame()
            ack = b.receive(f.payload)
            y.sendall(encode_frame(ack,source=DEFAULT_SERVER_MAC,destination=DEFAULT_CLIENT_MAC,binary=True))
            a.receive(FrameReader(x,binary=True).read_frame().payload)
            self.assertEqual(b.read(),payload)
            self.assertEqual(a.in_flight,0)
