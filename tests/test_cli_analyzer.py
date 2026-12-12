import io
import unittest
from cli_analyzer import analyze, describe
from packet_capture import PcapWriter, LINKTYPE_RAW, LINKTYPE_ETHERNET, LINKTYPE_USER0
from replay_engine import PcapReader
from udp import Datagram, encapsulate
from ipv4 import IPv4Packet, checksum
from tcp import Segment, SYN, ACK
from icmp import echo_request
from custom_protocol import build


class AnalyzerTests(unittest.TestCase):
    def setUp(self):
        self.raw = encapsulate(Datagram(12345, 7, b'hello'), '192.0.2.2', '192.0.2.1').encode()

    def fields(self, raw, kind=LINKTYPE_RAW, original=None):
        return '\n'.join(describe(raw, kind, original))

    def test_udp_fields_and_corruption(self):
        output = self.fields(self.raw)
        self.assertIn('192.0.2.2 -> 192.0.2.1 ttl=64 protocol=17', output)
        self.assertIn('UDP: src=12345 dst=7 length=13', output)
        self.assertEqual(output.count('(valid)'), 2)
        self.assertIn('Payload: 5 bytes', output)
        corrupt = self.raw[:-1] + bytes((self.raw[-1] ^ 1,))
        output = self.fields(corrupt)
        self.assertEqual(output.count('(valid)'), 1)
        self.assertEqual(output.count('(invalid)'), 1)

    def test_tcp_flags_sequence_window_and_icmp(self):
        seg = Segment(12345, 80, 42, 17, SYN | ACK, window=1024)
        raw = IPv4Packet('192.0.2.1', '192.0.2.2', seg.encode('192.0.2.1','192.0.2.2'), protocol=6).encode()
        self.assertIn('seq=42 ack=17 flags=SYN,ACK window=1024', self.fields(raw))
        self.assertEqual(self.fields(raw).count('(valid)'), 2)
        echo = echo_request('192.0.2.2','192.0.2.1',identifier=12,sequence=8)
        self.assertIn('ICMP: type=8 code=0', self.fields(echo))
        self.assertIn('identifier=12 sequence=8', self.fields(echo))

    def test_fragment_and_truncation(self):
        raw = IPv4Packet('192.0.2.2','192.0.2.1',b'12345678',protocol=17,more_fragments=True).encode()
        output = self.fields(raw)
        self.assertIn('MF=1', output)
        self.assertIn('until reassembly', output)
        self.assertNotIn('UDP:', output)
        self.assertIn('incomplete', self.fields(self.raw[:25],original=len(self.raw)))
        self.assertIn('malformed', self.fields(self.raw[:25]))
        self.assertNotIn('UDP:', self.fields(self.raw[:25],original=len(self.raw)))
        self.assertIn('incomplete', self.fields(self.raw[:10],original=len(self.raw)))

    def test_ethernet_padding_and_unsupported(self):
        prefix = bytes.fromhex('00112233445566778899aabb0800')
        output = self.fields(prefix+self.raw+b'\x00'*14, LINKTYPE_ETHERNET)
        self.assertIn('66:77:88:99:aa:bb -> 00:11:22:33:44:55 type=0x0800',output)
        self.assertEqual(output.count('(valid)'),2)
        self.assertIn('unsupported EtherType',self.fields(prefix[:12]+b'\x86\xdd',LINKTYPE_ETHERNET))

    def test_nested_crc_and_no_payload_execution(self):
        wire = build([(42,b'header'),(45,b'inner')], b'\x1b[31m')
        output = self.fields(wire,LINKTYPE_USER0)
        self.assertIn('layer=42 (PPS)',output)
        self.assertIn('layer=45 (PPW)',output)
        self.assertEqual(output.count('(valid)'),2)
        self.assertNotIn('\x1b',output)
        broken = wire[:-1]+bytes((wire[-1]^1,))
        self.assertIn('(invalid)',self.fields(broken,LINKTYPE_USER0))
        self.assertNotIn('layer=45',self.fields(broken,LINKTYPE_USER0))

    def test_ipv4_options_and_zero_udp_checksum(self):
        body = self.raw[20:26]+b'\x00\x00'+self.raw[28:]
        header = bytes((0x46,))+self.raw[1:2]+(24+len(body)).to_bytes(2,'big')+self.raw[4:10]+b'\0\0'+self.raw[12:20]+b'\x01\x01\x00\x00'
        header = header[:10]+checksum(header).to_bytes(2,'big')+header[12:]
        output = self.fields(header+body)
        self.assertIn('header=24',output)
        self.assertIn('checksum=0x0000 (not supplied)',output)
        self.assertIn('(valid)',output)

    def test_timeline_limit_and_atomic_validation(self):
        stream = io.BytesIO()
        writer = PcapWriter(stream,linktype=LINKTYPE_USER0)
        for time, data in [(30,b'x'),(10,b'yy'),(10,b'zzz')]:
            writer.write_packet(data,time)
        out = []
        self.assertEqual(analyze(PcapReader(io.BytesIO(stream.getvalue())),out.append,limit=2),3)
        self.assertTrue(out[0].startswith('#1 +0 us | captured=2'))
        self.assertTrue(any(x.startswith('#2 +0 us | captured=3') for x in out))
        self.assertIn('20 us span; 1 omitted',out[-1])
        out.clear()
        with self.assertRaises(ValueError):
            analyze(PcapReader(io.BytesIO(stream.getvalue()+b'bad')),out.append)
        self.assertEqual(out,[])

    def test_invalid_inputs_and_empty(self):
        with self.assertRaises(ValueError): describe(b'',999)
        with self.assertRaises(ValueError): describe(b'x',LINKTYPE_RAW,0)
        with self.assertRaises(ValueError): describe('x',LINKTYPE_RAW)
        stream = io.BytesIO()
        PcapWriter(stream)
        stream.seek(0)
        out = []
        self.assertEqual(analyze(PcapReader(stream),out.append),0)
        self.assertIn('0 packets',out[0])
        with self.assertRaises(ValueError): analyze([],out.append,limit=-1)

    def test_malformed_headers_are_diagnostic(self):
        for n in range(len(self.raw)):
            self.fields(self.raw[:n])
        raw = bytearray(self.raw)
        raw[0] = 0x44
        self.assertIn('malformed',self.fields(bytes(raw)))
        raw = bytearray(self.raw)
        raw[24:26] = b'\0\x01'
        self.assertIn('length mismatch',self.fields(bytes(raw)))
