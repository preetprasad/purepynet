import io
import struct
import tempfile
import unittest
from pathlib import Path

from packet_capture import PcapWriter, LINKTYPE_RAW, LINKTYPE_ETHERNET, LINKTYPE_USER0, demo
from ipv4 import IPv4Packet
from udp import Datagram, encapsulate, decapsulate
from energy_qos import EnergyLink
from fault_injection import FaultInjector


def read_records(raw):
    """Independent test decoder (struct, not writer's byte helpers)."""
    header = struct.unpack_from('<IHHIIII', raw)
    records = []
    pos = 24
    while pos < len(raw):
        sec, us, captured, original = struct.unpack_from('<IIII', raw, pos)
        pos += 16
        if pos + captured > len(raw):
            raise ValueError('truncated record')
        records.append((sec, us, captured, original, raw[pos:pos+captured]))
        pos += captured
    return header, records


class CaptureTests(unittest.TestCase):
    def test_header_and_exact_golden_record(self):
        stream = io.BytesIO()
        writer = PcapWriter(stream, LINKTYPE_USER0, 4)
        self.assertEqual(writer.write_packet(b'abcde', 1_000_002), 4)
        self.assertEqual(writer.count, 1)
        self.assertEqual(stream.getvalue().hex(),
                         'd4c3b2a10200040000000000000000000400000093000000'
                         '0100000002000000040000000500000061626364')

    def test_header_only_and_ethernet_type(self):
        stream = io.BytesIO()
        writer = PcapWriter(stream, LINKTYPE_ETHERNET, 128)
        self.assertEqual(read_records(stream.getvalue()), ((0xa1b2c3d4, 2, 4, 0, 0, 128, 1), []))
        self.assertEqual(writer.count, 0)
        self.assertFalse(stream.closed)

    def test_multiple_records_timestamp_boundaries(self):
        stream = io.BytesIO()
        writer = PcapWriter(stream)
        writer.write_packet(b'', 0)
        writer.write_packet(b'\x00\xff', (2**32)*1_000_000-1)
        writer.write_packet(b'late capture insertion', 2)
        _, records = read_records(stream.getvalue())
        self.assertEqual(records, [(0, 0, 0, 0, b''), (2**32-1, 999999, 2, 2, b'\x00\xff'),
                                  (0, 2, 22, 22, b'late capture insertion')])

    def test_reject_invalid_config_and_record_atomically(self):
        stream = io.BytesIO()
        for kwargs in ({'linktype': True}, {'linktype': 99}, {'snaplen': 0}, {'snaplen': 262145}):
            with self.assertRaises(ValueError):
                PcapWriter(stream, **kwargs)
        self.assertEqual(stream.getvalue(), b'')
        writer = PcapWriter(stream)
        before = stream.getvalue()
        for data, time in ((b'x', -1), (b'x', 2**32*1_000_000), (b'x', True), (b'x', 1.5), ('x', 1)):
            with self.assertRaises(ValueError):
                writer.write_packet(data, time)
        self.assertEqual(stream.getvalue(), before)
        self.assertEqual(writer.count, 0)
        writer.write_packet(b'x', 1)
        self.assertEqual(writer.count, 1)

    def test_short_write_poisoning(self):
        class ShortStream(io.BytesIO):
            def write(self, data):
                return super().write(data if self.tell() == 0 else data[:3])
        stream = ShortStream()
        writer = PcapWriter(stream)
        with self.assertRaises(OSError):
            writer.write_packet(b'x', 1)
        before = stream.getvalue()
        with self.assertRaises(OSError):
            writer.write_packet(b'y', 2)
        self.assertEqual(stream.getvalue(), before)
        self.assertEqual(writer.count, 0)

    def test_udp_and_qos_roundtrip(self):
        raw = encapsulate(Datagram(123, 7, b'\0hello\xff'), '192.0.2.1', '192.0.2.2').encode()
        link = EnergyLink()
        link.enqueue(raw, 0)
        _, sent = link.step()
        stream = io.BytesIO()
        writer = PcapWriter(stream)
        writer.write_packet(sent, link.ticks * 1000)
        header, records = read_records(stream.getvalue())
        self.assertEqual(header[-1], LINKTYPE_RAW)
        self.assertEqual(decapsulate(IPv4Packet.decode(records[0][-1])).payload, b'\0hello\xff')

    def test_fault_capture_preserves_corrupted_bytes(self):
        wire = encapsulate(Datagram(1, 2, b'hello'), '192.0.2.1', '192.0.2.2').encode()
        outcome, corrupted = FaultInjector(42, corrupt=1_000_000).deliver('peer', wire)
        self.assertEqual(outcome, 'corrupted')
        stream = io.BytesIO()
        PcapWriter(stream).write_packet(corrupted, 0)
        self.assertNotEqual(corrupted, wire)
        self.assertEqual(read_records(stream.getvalue())[1][0][-1], corrupted)

    def test_demo_file_no_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'demo.pcap'
            self.assertEqual(demo(path), 2)
            original = path.read_bytes()
            _, records = read_records(original)
            packets = [IPv4Packet.decode(r[-1]) for r in records]
            self.assertEqual(packets[0].source, packets[1].destination)
            self.assertEqual(decapsulate(packets[1]).payload, b'PurePyNet')
            with self.assertRaises(FileExistsError):
                demo(path)
            self.assertEqual(path.read_bytes(), original)
