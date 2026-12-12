import io
import unittest
from unittest.mock import patch
from packet_capture import PcapWriter
from replay_engine import PcapReader, replay


def capture(records, snaplen=65535):
    stream = io.BytesIO()
    writer = PcapWriter(stream, snaplen=snaplen)
    for t, p in records:
        writer.write_packet(p, t)
    return stream.getvalue()


class ReplayTests(unittest.TestCase):
    def test_roundtrip_truncated_and_empty(self):
        reader = PcapReader(io.BytesIO(capture([(7,b'abc'),(8,b'')],2)))
        self.assertEqual(list(reader), [(7,b'ab',3),(8,b'',0)])
        self.assertEqual(reader.count, 2)

    def test_stable_order(self):
        out = []
        self.assertEqual(replay(PcapReader(io.BytesIO(capture([(9,b'a'),(3,b'b'),(3,b'c')]))), lambda *r: out.append(r)),3)
        self.assertEqual(out, [(0,b'b',1),(0,b'c',1),(6,b'a',1)])

    def test_empty(self):
        self.assertEqual(replay(PcapReader(io.BytesIO(capture([]))), self.fail),0)

    def test_big_endian(self):
        import struct
        raw = struct.pack('>IHHIIII',0xa1b2c3d4,2,4,0,0,64,101)+struct.pack('>IIII',2,5,1,1)+b'x'
        self.assertEqual(list(PcapReader(io.BytesIO(raw))),[(2000005,b'x',1)])

    def test_malformed_atomic(self):
        raw = capture([(1,b'a'),(2,b'b')])
        out = []
        with self.assertRaises(ValueError):
            replay(PcapReader(io.BytesIO(raw[:-1])),lambda *r: out.append(r))
        self.assertEqual(out,[])
        for offset in (0,4,16,20):
            bad = bytearray(raw); bad[offset:offset+4] = b'\xff'*4
            with self.assertRaises(ValueError): PcapReader(io.BytesIO(bad))

    def test_limits(self):
        raw = capture([(1,b'a'),(2,b'b')])
        with patch('replay_engine.MAX_RECORDS',1):
            with self.assertRaises(ValueError): list(PcapReader(io.BytesIO(raw)))
        with patch('replay_engine.MAX_CAPTURE_BYTES',1):
            with self.assertRaises(ValueError): list(PcapReader(io.BytesIO(raw)))

    def test_invalid_record(self):
        raw = bytearray(capture([(1,b'a')]))
        raw[28:32] = (1000000).to_bytes(4,'little')
        reader = PcapReader(io.BytesIO(raw))
        with self.assertRaises(ValueError): next(reader)
        with self.assertRaises(ValueError): next(reader)

    def test_udp_integration(self):
        from udp import Datagram, encapsulate, decapsulate
        from ipv4 import IPv4Packet
        packet = encapsulate(Datagram(123,7,b'hello'),'192.0.2.2','192.0.2.1')
        out = []
        replay(PcapReader(io.BytesIO(capture([(100,packet.encode())]))),lambda t,p,n: out.append(decapsulate(IPv4Packet.decode(p))))
        self.assertEqual(out[0].payload,b'hello')
