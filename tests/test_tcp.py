import contextlib
import io
import socket
import threading
import unittest
import zlib
from unittest.mock import patch

from protocol_utils import MAX_MESSAGE_BYTES, HEADER_SIZE, CRC_SIZE, DEFAULT_CLIENT_MAC, DEFAULT_SERVER_MAC, FrameReader, ProtocolError, encode_frame
from purepynet_client import exchange, exchange_many
from purepynet_server import create_listener, serve_one


ADDRESSES = DEFAULT_SERVER_MAC + DEFAULT_CLIENT_MAC


def raw_frame(length, payload):
    body = length.to_bytes(4, 'big') + ADDRESSES + payload
    body += zlib.crc32(body).to_bytes(4, 'big')
    return b'~' + body.replace(b'}', b'}\x5d').replace(b'~', b'}\x5e') + b'~'


class TCPTests(unittest.TestCase):
    @contextlib.contextmanager
    def server(self, count=1, timeout=1.0):
        with create_listener(port=0) as listener:
            listener.settimeout(3.0)
            outcomes, errors = [], []

            def run():
                try:
                    for _ in range(count):
                        outcomes.append(serve_one(listener, timeout))
                except Exception as exc:
                    errors.append(exc)

            thread = threading.Thread(target=run, daemon=True)
            thread.start()
            try:
                yield listener.getsockname()[1], outcomes
            finally:
                thread.join(4.0)
                self.assertFalse(thread.is_alive(), 'server did not finish')
                self.assertFalse(errors, errors)

    def test_echo(self):
        with self.server() as (port, outcomes):
            self.assertEqual(exchange('Hello, PurePyNet!', port=port), 'Hello, PurePyNet!')
        self.assertEqual(outcomes, [True])

    def test_empty_message(self):
        with self.server() as (port, _):
            self.assertEqual(exchange('', port=port), '')

    def test_embedded_newlines_and_nul(self):
        message = 'one\ntwo\x00three\r\n'
        with self.server() as (port, _):
            self.assertEqual(exchange(message, port=port), message)

    def test_maximum_size_message(self):
        message = 'x' * MAX_MESSAGE_BYTES
        with self.server() as (port, _):
            self.assertEqual(exchange(message, port=port), message)

    def test_sequential_connections(self):
        with self.server(count=2) as (port, outcomes):
            self.assertEqual(exchange('first', port=port), 'first')
            self.assertEqual(exchange('second', port=port), 'second')
        self.assertEqual(outcomes, [True, True])

    def test_non_ascii_client_rejected_before_connect(self):
        with patch('purepynet_client.socket.create_connection') as connect:
            with self.assertRaises(UnicodeEncodeError):
                exchange('café')
            connect.assert_not_called()

    def test_oversized_client_rejected_before_connect(self):
        with patch('purepynet_client.socket.create_connection') as connect:
            with self.assertRaises(ValueError):
                exchange('x' * (MAX_MESSAGE_BYTES + 1))
            connect.assert_not_called()

    def test_invalid_peer_then_valid_peer(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.server(count=2) as (port, outcomes):
                with socket.create_connection(('127.0.0.1', port), timeout=2) as peer:
                    peer.sendall(raw_frame(1, b'\xff'))
                    peer.shutdown(socket.SHUT_WR)
                    self.assertEqual(peer.recv(1), b'')
                self.assertEqual(exchange('healthy', port=port), 'healthy')
        self.assertEqual(outcomes, [True, True])

    def test_oversized_peer_then_valid_peer(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.server(count=2) as (port, outcomes):
                with socket.create_connection(('127.0.0.1', port), timeout=2) as peer:
                    peer.sendall(b'~' + (MAX_MESSAGE_BYTES + 1).to_bytes(4, 'big') + b'~')
                    peer.shutdown(socket.SHUT_WR)
                    try:
                        self.assertEqual(peer.recv(1), b'')
                    except ConnectionResetError:
                        pass
                self.assertEqual(exchange('healthy', port=port), 'healthy')
        self.assertEqual(outcomes, [True, True])

    def test_idle_peer_timeout_then_valid_peer(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.server(count=2, timeout=0.1) as (port, outcomes):
                with socket.create_connection(('127.0.0.1', port), timeout=2) as peer:
                    self.assertEqual(peer.recv(1), b'')
                self.assertEqual(exchange('healthy', port=port), 'healthy')
        self.assertEqual(outcomes, [False, True])

    def test_receive_handles_partial_reads(self):
        sender, receiver = socket.socketpair()
        with sender, receiver:
            sender.sendall(encode_frame('abcdef'))
            sender.shutdown(socket.SHUT_WR)
            with patch('protocol_utils.CHUNK_SIZE', 2):
                reader = FrameReader(receiver)
                self.assertEqual(reader.read_message(), 'abcdef')
                self.assertIsNone(reader.read_message())

    def test_multiple_messages_one_connection(self):
        messages = ['first', '', 'second\x00', 'x' * MAX_MESSAGE_BYTES]
        with self.server() as (port, outcomes):
            self.assertEqual(exchange_many(messages, port=port), messages)
        self.assertEqual(outcomes, [True])

    def test_pipelined_frames(self):
        with self.server() as (port, outcomes):
            with socket.create_connection(('127.0.0.1', port), timeout=2) as peer:
                peer.sendall(b''.join(encode_frame(m) for m in ['a', '', 'bc']))
                reader = FrameReader(peer)
                self.assertEqual([reader.read_message() for _ in range(3)], ['a', '', 'bc'])
                peer.shutdown(socket.SHUT_WR)
                self.assertIsNone(reader.read_message())
        self.assertEqual(outcomes, [True])

    def test_truncated_frames_then_valid_peer(self):
        for bad in [b'~\x00\x00', raw_frame(3, b'ab')[:-1]]:
            with self.subTest(bad=bad), contextlib.redirect_stderr(io.StringIO()):
                with self.server(count=2) as (port, outcomes):
                    with socket.create_connection(('127.0.0.1', port), timeout=2) as peer:
                        peer.sendall(bad)
                        peer.shutdown(socket.SHUT_WR)
                        self.assertEqual(peer.recv(1), b'')
                    self.assertEqual(exchange('healthy', port=port), 'healthy')
                self.assertEqual(outcomes, [False, True])

    def test_same_connection_recovery(self):
        with contextlib.redirect_stderr(io.StringIO()) as log:
            with self.server() as (port, outcomes):
                with socket.create_connection(('127.0.0.1', port), timeout=2) as peer:
                    peer.sendall(encode_frame('before') + b'~\x7d\x00~' + encode_frame('after~}'))
                    reader = FrameReader(peer)
                    self.assertEqual(reader.read_message(), 'before')
                    self.assertEqual(reader.read_message(), 'after~}')
                    peer.shutdown(socket.SHUT_WR)
                    self.assertIsNone(reader.read_message())
            self.assertEqual(outcomes, [True])
            self.assertIn('Discarded 1', log.getvalue())

    def test_empty_batch_does_not_connect(self):
        with patch('purepynet_client.socket.create_connection') as connect:
            self.assertEqual(exchange_many([]), [])
            connect.assert_not_called()

    def test_missing_empty_echo_rejected(self):
        with patch('purepynet_client.socket.create_connection') as connect:
            peer = connect.return_value.__enter__.return_value
            peer.recv.return_value = b''
            with self.assertRaisesRegex(ProtocolError, 'closed before'):
                exchange('')


class FramingTests(unittest.TestCase):
    def reader(self, chunks, *, recover=False):
        from unittest.mock import Mock
        peer = Mock(spec=socket.socket)
        peer.recv.side_effect = list(chunks) + [b'']
        return FrameReader(peer, recover=recover), peer

    def test_wire_vectors(self):
        self.assertEqual(encode_frame('Hello'), bytes.fromhex('7e0000000502000000000102000000000248656c6c6fce301e917e'))
        self.assertEqual(encode_frame(''), bytes.fromhex('7e0000000002000000000102000000000205311e597e'))
        self.assertEqual(encode_frame('x' * MAX_MESSAGE_BYTES)[:5], bytes.fromhex('7e00010000'))

    def test_all_single_split_positions(self):
        wire = encode_frame('a~}bc') + encode_frame('') + encode_frame('defg')
        for index in range(1, len(wire)):
            with self.subTest(index=index):
                reader, _ = self.reader([wire[:index], wire[index:]])
                self.assertEqual([reader.read_message() for _ in range(4)], ['a~}bc', '', 'defg', None])

    def test_bytewise_reads(self):
        wire = encode_frame('abc') + encode_frame('z')
        reader, _ = self.reader([bytes([b]) for b in wire])
        self.assertEqual([reader.read_message() for _ in range(3)], ['abc', 'z', None])

    def test_coalesced_frames_no_extra_read(self):
        reader, peer = self.reader([encode_frame('a') + encode_frame('b')])
        self.assertEqual(reader.read_message(), 'a')
        self.assertEqual(reader.read_message(), 'b')
        self.assertEqual(peer.recv.call_count, 1)
        self.assertIsNone(reader.read_message())
        self.assertIsNone(reader.read_message())
        self.assertEqual(peer.recv.call_count, 2)

    def test_oversize_rejected_without_reading_payload(self):
        for size in [MAX_MESSAGE_BYTES + 1, 0xffffffff]:
            with self.subTest(size=size):
                reader, peer = self.reader([b'~' + size.to_bytes(4, 'big')])
                with self.assertRaisesRegex(ProtocolError, 'maximum size'):
                    reader.read_message()
                self.assertEqual(peer.recv.call_count, 1)

    def test_truncated_header_payload(self):
        for data, error in [(b'~\x00', 'EOF'), (raw_frame(2, b'a')[:-1], 'EOF')]:
            with self.subTest(data=data):
                reader, _ = self.reader([data])
                with self.assertRaisesRegex(ProtocolError, error):
                    reader.read_message()

    def test_valid_frame_before_invalid_coalesced_frame(self):
        reader, _ = self.reader([encode_frame('ok') + raw_frame(1, b'\xff')])
        self.assertEqual(reader.read_message(), 'ok')
        with self.assertRaisesRegex(ProtocolError, 'non-ASCII'):
            reader.read_message()


    def test_escaped_header_and_payload_vectors(self):
        self.assertEqual(encode_frame('~}'), bytes.fromhex('7e000000020200000000010200000000027d5e7d5de72124d87e'))
        for size, escaped in [(125, '7d5d'), (126, '7d5e'), (32000, '7d5d00'), (32256, '7d5e00')]:
            with self.subTest(size=size):
                wire = encode_frame('x' * size)
                self.assertIn(bytes.fromhex(escaped), wire[1:7])
                reader, _ = self.reader([wire])
                self.assertEqual(reader.read_message(), 'x' * size)

    def test_all_ascii_bytes(self):
        message = ''.join(map(chr, range(128)))
        reader, _ = self.reader([encode_frame(message)])
        self.assertEqual(reader.read_message(), message)

    def test_worst_case_stuffing(self):
        message = '~}' * (MAX_MESSAGE_BYTES // 2)
        wire = encode_frame(message)
        self.assertGreaterEqual(len(wire), 2 * MAX_MESSAGE_BYTES + HEADER_SIZE + CRC_SIZE + 2)
        self.assertLessEqual(len(wire), 2 * MAX_MESSAGE_BYTES + HEADER_SIZE + 2 * CRC_SIZE + 2)
        reader, _ = self.reader([wire[i:i+4096] for i in range(0, len(wire), 4096)])
        self.assertEqual(reader.read_message(), message)

    def test_shared_and_repeated_flags(self):
        wire = b'~~~' + encode_frame('a') + encode_frame('')[1:] + b'~~~'
        reader, _ = self.reader([wire])
        self.assertEqual([reader.read_message() for _ in range(3)], ['a', '', None])
        self.assertEqual(reader.errors, 0)

    def test_recovery_each_malformed_candidate(self):
        candidates = [b'noise', b'~\x00~', raw_frame(3, b'a'),
                      raw_frame(0, b'a'), raw_frame(1, b'\xff'),
                      b'~\x7d\x01~', b'~\x7d~',
                      b'~' + (MAX_MESSAGE_BYTES+1).to_bytes(4, 'big') + b'junk~']
        for bad in candidates:
            with self.subTest(bad=bad):
                wire = bad + encode_frame('~good}')
                reader, _ = self.reader([bytes([b]) for b in wire], recover=True)
                self.assertEqual(reader.read_message(), '~good}')
                self.assertIsNone(reader.read_message())
                self.assertEqual(reader.errors, 1)

    def test_recovery_shared_boundary_after_dangling_escape(self):
        reader, _ = self.reader([b'~\x7d' + encode_frame('ok')], recover=True)
        self.assertEqual(reader.read_message(), 'ok')
        self.assertEqual(reader.errors, 1)

    def test_strict_mode_is_terminal(self):
        reader, _ = self.reader([b'~\x7d\x00~' + encode_frame('ok')])
        with self.assertRaisesRegex(ProtocolError, 'invalid escape'):
            reader.read_message()
        with self.assertRaisesRegex(ProtocolError, 'unusable'):
            reader.read_message()

    def test_eof_while_discarding(self):
        reader, _ = self.reader([b'~\x7d\x00junk'], recover=True)
        with self.assertRaisesRegex(ProtocolError, 'EOF'):
            reader.read_message()
        self.assertEqual(reader.errors, 1)

    def test_bounded_discard(self):
        reader, _ = self.reader([b'~' + (MAX_MESSAGE_BYTES+1).to_bytes(4, 'big')] +
                                [b'x'*4096]*64 + [encode_frame('ok')], recover=True)
        self.assertEqual(reader.read_message(), 'ok')
        self.assertEqual(reader.errors, 1)
        self.assertLessEqual(len(reader._body), MAX_MESSAGE_BYTES + HEADER_SIZE + CRC_SIZE)

    def test_random_chunking(self):
        import random
        rng = random.Random(303)
        messages = [''.join(chr(rng.randrange(128)) for _ in range(rng.randrange(200))) for _ in range(100)]
        wire = b''.join(map(encode_frame, messages))
        chunks = []
        while wire:
            size = rng.randint(1, 31)
            chunks.append(wire[:size]); wire = wire[size:]
        reader, _ = self.reader(chunks)
        self.assertEqual([reader.read_message() for _ in messages], messages)
        self.assertIsNone(reader.read_message())


if __name__ == '__main__':
    unittest.main()
