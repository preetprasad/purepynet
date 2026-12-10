import contextlib
import io
import socket
import threading
import unittest
from unittest.mock import patch

from protocol_utils import MAX_MESSAGE_BYTES, encode_ascii, receive_ascii
from purepynet_client import exchange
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
                    peer.sendall(b'\xff')
                    peer.shutdown(socket.SHUT_WR)
                    self.assertEqual(peer.recv(1), b'')
                self.assertEqual(exchange('healthy', port=port), 'healthy')
        self.assertEqual(outcomes, [False, True])

    def test_oversized_peer_then_valid_peer(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.server(count=2) as (port, outcomes):
                with socket.create_connection(('127.0.0.1', port), timeout=2) as peer:
                    peer.sendall(b'x' * (MAX_MESSAGE_BYTES + 1))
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
            sender.sendall(encode_ascii('abcdef'))
            sender.shutdown(socket.SHUT_WR)
            with patch('protocol_utils.CHUNK_SIZE', 2):
                self.assertEqual(receive_ascii(receiver), 'abcdef')


if __name__ == '__main__':
    unittest.main()
