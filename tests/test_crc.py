"""CRC wire vectors, bit faults, and live recovery."""
import contextlib
import io
import socket
import threading
import unittest
from unittest.mock import Mock, patch

from protocol_utils import (CRC_SIZE, HEADER_SIZE, MAX_BODY_SIZE, MAX_MESSAGE_BYTES,
                            DEFAULT_CLIENT_MAC, DEFAULT_SERVER_MAC, ChecksumError,
                            FrameReader, ProtocolError, crc32, encode_frame, parse_mac)
from purepynet_client import exchange
from purepynet_server import create_listener, serve_one


def stuff(body):
    return b'~' + body.replace(b'}', b'}\x5d').replace(b'~', b'}\x5e') + b'~'


def unstuff(wire):
    return wire[1:-1].replace(b'}\x5e', b'~').replace(b'}\x5d', b'}')


def mutate(wire, index, mask=1):
    body = bytearray(unstuff(wire))
    body[index] ^= mask
    return stuff(body)


class CRCTests(unittest.TestCase):
    def reader(self, wire, recover=False, chunk=4096):
        peer = Mock(spec=socket.socket)
        peer.recv.side_effect = [wire[i:i+chunk] for i in range(0, len(wire), chunk)] + [b'']
        return FrameReader(peer, recover=recover)

    def test_standard_vectors(self):
        self.assertEqual(crc32(b'123456789'), 0xCBF43926)
        self.assertEqual(crc32(b''), 0)

    def test_crc_uses_network_byte_order_and_entire_header(self):
        body = unstuff(encode_frame('Hello'))
        self.assertEqual(body[-4:], bytes.fromhex('ce301e91'))
        self.assertEqual(len(body), HEADER_SIZE + 5 + CRC_SIZE)

    def test_every_single_bit_fault_detected(self):
        wire = encode_frame('a~}z')
        body = unstuff(wire)
        for index in range(len(body)):
            for bit in range(8):
                with self.subTest(index=index, bit=bit):
                    reader = self.reader(mutate(wire, index, 1 << bit))
                    with self.assertRaises(ProtocolError):
                        reader.read_frame()
                    self.assertEqual(reader.errors, 1)
                    # Length mutations may fail structural validation first.
                    if index >= 4:
                        self.assertEqual(reader.checksum_errors, 1)

    def test_crc_precedes_mac_and_ascii_validation(self):
        for index, mask in [(4, 1), (HEADER_SIZE, 128)]:
            reader = self.reader(mutate(encode_frame('a'), index, mask))
            with self.assertRaises(ChecksumError):
                reader.read_frame()

    def test_strict_checksum_failure_terminal(self):
        reader = self.reader(mutate(encode_frame('a'), HEADER_SIZE) + encode_frame('b'))
        with self.assertRaisesRegex(ChecksumError, 'CRC-32'):
            reader.read_frame()
        with self.assertRaisesRegex(ProtocolError, 'unusable'):
            reader.read_frame()
        self.assertEqual(reader.checksum_errors, 1)

    def test_recover_at_shared_boundary(self):
        wire = encode_frame('first') + mutate(encode_frame('bad'), -1)[1:] + encode_frame('last')[1:]
        reader = self.reader(wire, recover=True, chunk=1)
        self.assertEqual([reader.read_message() for _ in range(3)], ['first', 'last', None])
        self.assertEqual((reader.errors, reader.checksum_errors), (1, 1))

    def test_checksum_bytes_escaped_and_fragmented(self):
        found = set()
        for i in range(10000):
            message = str(i)
            wire = encode_frame(message)
            trailer = unstuff(wire)[-4:]
            present = {v for v in (0x7D, 0x7E) if v in trailer} - found
            if present:
                reader = self.reader(wire, chunk=1)
                self.assertEqual(reader.read_message(), message)
                self.assertIsNone(reader.read_message())
                found.update(present)
            if len(found) == 2:
                break
        self.assertEqual(found, {0x7D, 0x7E})

    def test_truncated_trailer_at_eof(self):
        body = unstuff(encode_frame('data'))
        reader = self.reader(stuff(body[:-1])[:-1])
        with self.assertRaisesRegex(ProtocolError, 'EOF'):
            reader.read_frame()
        self.assertEqual(reader.checksum_errors, 0)

    def test_missing_or_extra_trailer_recovery(self):
        body = unstuff(encode_frame('data'))
        for candidate in (body[:-4], body + b'x'):
            reader = self.reader(stuff(candidate) + encode_frame('ok'), recover=True)
            self.assertEqual(reader.read_message(), 'ok')
            self.assertEqual((reader.errors, reader.checksum_errors), (1, 0))

    def test_maximum_frame_decoded_size(self):
        message = '~' * MAX_MESSAGE_BYTES
        wire = encode_frame(message)
        self.assertEqual(len(unstuff(wire)), MAX_BODY_SIZE)
        reader = self.reader(wire)
        self.assertEqual(reader.read_message(), message)
        self.assertIsNone(reader.read_message())

    def test_client_rejects_corrupt_response(self):
        wire = encode_frame('hello', source=DEFAULT_SERVER_MAC, destination=DEFAULT_CLIENT_MAC)
        with patch('purepynet_client.socket.create_connection') as connect:
            peer = connect.return_value.__enter__.return_value
            peer.recv.side_effect = [mutate(wire, HEADER_SIZE), b'']
            with self.assertRaises(ChecksumError):
                exchange('hello', client_mac=DEFAULT_CLIENT_MAC)

    def test_live_corrupt_first_frame_cannot_bind_identity(self):
        other = parse_mac('02:00:00:00:00:99')
        with create_listener(port=0) as listener, contextlib.redirect_stderr(io.StringIO()) as log:
            listener.settimeout(3)
            outcomes = []
            thread = threading.Thread(target=lambda: outcomes.append(serve_one(listener, 2)), daemon=True)
            thread.start()
            try:
                with socket.create_connection(listener.getsockname(), timeout=2) as peer:
                    peer.sendall(mutate(encode_frame('bad', source=other), -1) +
                                 encode_frame('first') + mutate(encode_frame('bad2'), HEADER_SIZE) +
                                 encode_frame('last'))
                    peer.shutdown(socket.SHUT_WR)
                    reader = FrameReader(peer)
                    self.assertEqual([reader.read_message() for _ in range(3)], ['first', 'last', None])
            finally:
                thread.join(4)
            self.assertFalse(thread.is_alive())
            self.assertEqual(outcomes, [True])
            self.assertIn('CRC-32 mismatches: 2', log.getvalue())
            self.assertIn('Discarded 2', log.getvalue())


if __name__ == '__main__':
    unittest.main()
