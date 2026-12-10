import contextlib
import io
import socket
import threading
import unittest
from unittest.mock import patch

from protocol_utils import MAX_MESSAGE_BYTES, FrameReader, ProtocolError, encode_frame
from purepynet_client import exchange, exchange_many
from purepynet_server import create_listener, serve_one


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
                    peer.sendall(b'\x00\x00\x00\x01\xff')
                    peer.shutdown(socket.SHUT_WR)
                    self.assertEqual(peer.recv(1), b'')
                self.assertEqual(exchange('healthy', port=port), 'healthy')
        self.assertEqual(outcomes, [False, True])

    def test_oversized_peer_then_valid_peer(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.server(count=2) as (port, outcomes):
                with socket.create_connection(('127.0.0.1', port), timeout=2) as peer:
                    peer.sendall((MAX_MESSAGE_BYTES + 1).to_bytes(4, 'big'))
                    peer.shutdown(socket.SHUT_WR)
                    try:
                        self.assertEqual(peer.recv(1), b'')
                    except ConnectionResetError:
                        pass
                self.assertEqual(exchange('healthy', port=port), 'healthy')
        self.assertEqual(outcomes, [False, True])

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
        for bad in [b'\x00\x00', b'\x00\x00\x00\x03ab']:
            with self.subTest(bad=bad), contextlib.redirect_stderr(io.StringIO()):
                with self.server(count=2) as (port, outcomes):
                    with socket.create_connection(('127.0.0.1', port), timeout=2) as peer:
                        peer.sendall(bad)
                        peer.shutdown(socket.SHUT_WR)
                        self.assertEqual(peer.recv(1), b'')
                    self.assertEqual(exchange('healthy', port=port), 'healthy')
                self.assertEqual(outcomes, [False, True])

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
    def reader(self, chunks):
        from unittest.mock import Mock
        peer = Mock(spec=socket.socket)
        peer.recv.side_effect = list(chunks) + [b'']
        return FrameReader(peer), peer

    def test_wire_vectors(self):
        self.assertEqual(encode_frame('Hello'), bytes.fromhex('0000000548656c6c6f'))
        self.assertEqual(encode_frame(''), bytes(4))
        self.assertEqual(encode_frame('x' * MAX_MESSAGE_BYTES)[:4], bytes.fromhex('00010000'))

    def test_all_single_split_positions(self):
        wire = encode_frame('abc') + encode_frame('') + encode_frame('defg')
        for index in range(1, len(wire)):
            with self.subTest(index=index):
                reader, _ = self.reader([wire[:index], wire[index:]])
                self.assertEqual([reader.read_message() for _ in range(4)], ['abc', '', 'defg', None])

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
                reader, peer = self.reader([size.to_bytes(4, 'big')])
                with self.assertRaisesRegex(ProtocolError, 'maximum size'):
                    reader.read_message()
                self.assertEqual(peer.recv.call_count, 1)

    def test_truncated_header_payload(self):
        for data, error in [(b'\x00', 'header'), (b'\x00\x00\x00\x02a', 'payload')]:
            with self.subTest(data=data):
                reader, _ = self.reader([data])
                with self.assertRaisesRegex(ProtocolError, error):
                    reader.read_message()

    def test_valid_frame_before_invalid_coalesced_frame(self):
        reader, _ = self.reader([encode_frame('ok') + b'\x00\x00\x00\x01\xff'])
        self.assertEqual(reader.read_message(), 'ok')
        with self.assertRaisesRegex(ProtocolError, 'non-ASCII'):
            reader.read_message()


if __name__ == '__main__':
    unittest.main()
