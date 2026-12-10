import contextlib
import io
import socket
import threading
import unittest
import zlib
from unittest.mock import Mock, patch

from protocol_utils import (DEFAULT_CLIENT_MAC, DEFAULT_SERVER_MAC, HEADER_SIZE,
                            MAX_MESSAGE_BYTES, Frame, FrameReader, ProtocolError,
                            encode_frame, format_mac, generate_mac, parse_mac, validate_mac)
from purepynet_client import exchange, exchange_many
from purepynet_server import create_listener, serve_one


A = parse_mac('02:00:00:00:00:aa')
B = parse_mac('06:00:00:00:00:bb')
S = DEFAULT_SERVER_MAC


class MACTests(unittest.TestCase):
    def reader(self, wire, recover=False, chunk_size=4096):
        peer = Mock(spec=socket.socket)
        peer.recv.side_effect = [wire[i:i+chunk_size] for i in range(0, len(wire), chunk_size)] + [b'']
        return FrameReader(peer, recover=recover)

    @contextlib.contextmanager
    def server(self, mac=S, count=1):
        with create_listener(port=0) as listener:
            listener.settimeout(3)
            results = []
            def run():
                try:
                    for _ in range(count):
                        results.append(serve_one(listener, 1, server_mac=mac))
                except Exception as exc:
                    results.append(exc)
            thread = threading.Thread(target=run, daemon=True)
            thread.start()
            try:
                yield listener.getsockname()[1]
            finally:
                thread.join(4)
                self.assertFalse(thread.is_alive())
                self.assertEqual(results, [True] * count)

    def test_mac_text_roundtrip(self):
        self.assertEqual(format_mac(parse_mac('7E:7D:AB:00:FF:02')), '7e:7d:ab:00:ff:02')

    def test_invalid_mac_forms_and_bits(self):
        for value in ['02:00:00:00:00', '2:00:00:00:00:01', '02-00-00-00-00-01',
                      '02:00:00:00:00:gg', '02:00:00:00:00:01\n', '00:00:00:00:00:00',
                      '00:11:22:33:44:55', '03:00:00:00:00:01', 'ff:ff:ff:ff:ff:ff']:
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_mac(value)
        for value in [b'', b'\x02'*7, '02:00:00:00:00:01', bytearray(A), None]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_mac(value)

    def test_generation_sets_bits_and_excludes_server(self):
        with patch('protocol_utils.secrets.token_bytes', side_effect=[S, b'\xff'*6]) as entropy:
            self.assertEqual(generate_mac(exclude=S), b'\xfe'+b'\xff'*5)
            self.assertEqual(entropy.call_count, 2)

    def test_generation_is_per_exchange(self):
        with patch('purepynet_client.generate_mac', side_effect=[A, B]) as gen:
            with self.server(count=2) as port:
                self.assertEqual(exchange_many(['a', 'b'], port=port), ['a', 'b'])
                self.assertEqual(exchange('c', port=port), 'c')
            self.assertEqual(gen.call_count, 2)

    def test_wire_address_order_and_escaping(self):
        source = parse_mac('7e:7d:00:00:00:01')
        destination = parse_mac('02:00:00:00:7e:7d')
        wire = encode_frame('~}', source=source, destination=destination)
        self.assertEqual(wire, bytes.fromhex('7e00000002020000007d5e7d5d7d5e7d5d000000017d5e7d5d6d302a5f7e'))
        reader = self.reader(wire, chunk_size=1)
        self.assertEqual(reader.read_frame(), Frame(destination, source, '~}'))
        self.assertIsNone(reader.read_frame())

    def test_maximum_stuffed_addressed_frame(self):
        source = parse_mac('7e:7d:7e:7d:7e:7d')
        destination = parse_mac('7e:7e:7e:7e:7e:7e')
        payload = '~' * MAX_MESSAGE_BYTES
        wire = encode_frame(payload, source=source, destination=destination)
        self.assertGreaterEqual(len(wire), 2 * MAX_MESSAGE_BYTES + 34)
        self.assertLessEqual(len(wire), 2 * MAX_MESSAGE_BYTES + 38)
        reader = self.reader(wire)
        self.assertEqual(reader.read_frame(), Frame(destination, source, payload))
        self.assertIsNone(reader.read_frame())

    def test_invalid_wire_mac_recovery_and_strict_rejection(self):
        for dest, src in [(S, S), (b'\xff'*6, A), (S, b'\x00'*6)]:
            body = b'\x00'*4 + dest + src
            body += zlib.crc32(body).to_bytes(4, 'big')
            bad = b'~' + body.replace(b'}', b'}\x5d').replace(b'~', b'}\x5e') + b'~'
            good = encode_frame('ok', source=A)
            with self.subTest(dest=dest, src=src):
                strict = self.reader(bad + good)
                with self.assertRaises(ProtocolError):
                    strict.read_frame()
                recover = self.reader(bad + good, recover=True)
                self.assertEqual(recover.read_frame(), Frame(S, A, 'ok'))
                self.assertEqual(recover.errors, 1)
                self.assertIsNone(recover.read_frame())

    def test_invalid_identity_before_connect(self):
        with patch('purepynet_client.socket.create_connection') as connect:
            for kwargs in [{'client_mac': S}, {'client_mac': b'\x00'*6}, {'server_mac': b'\xff'*6}]:
                with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                    exchange('hello', **kwargs)
            connect.assert_not_called()

    def test_server_filters_wrong_destination_and_pins_first_accepted_source(self):
        with contextlib.redirect_stderr(io.StringIO()) as log:
            with self.server() as port:
                with socket.create_connection(('127.0.0.1', port), timeout=2) as peer:
                    peer.sendall(encode_frame('not for server', source=B, destination=A) +
                                 encode_frame('first', source=A) +
                                 encode_frame('wrong source', source=B) +
                                 encode_frame('wrong destination', source=A, destination=B) +
                                 encode_frame('', source=A))
                    peer.shutdown(socket.SHUT_WR)
                    reader = FrameReader(peer)
                    self.assertEqual(reader.read_frame(), Frame(A, S, 'first'))
                    self.assertEqual(reader.read_frame(), Frame(A, S, ''))
                    self.assertIsNone(reader.read_frame())
            self.assertIn('Filtered 3', log.getvalue())

    def test_identity_resets_for_new_connections(self):
        with self.server(count=3) as port:
            for mac in [A, B, A]:
                self.assertEqual(exchange('hello', port=port, client_mac=mac), 'hello')

    def test_custom_server_mac(self):
        with self.server(mac=B) as port:
            self.assertEqual(exchange_many(['~}', ''], port=port, client_mac=A, server_mac=B), ['~}', ''])

    def test_client_rejects_wrong_response_addresses(self):
        for src, dest in [(B, A), (S, B), (A, S)]:
            with self.subTest(src=src, dest=dest), patch('purepynet_client.socket.create_connection') as connect:
                peer = connect.return_value.__enter__.return_value
                peer.recv.side_effect = [encode_frame('hello', source=src, destination=dest), b'']
                with self.assertRaisesRegex(ProtocolError, 'MAC address mismatch'):
                    exchange('hello', client_mac=A)

    def test_no_echo_for_wrong_destination_only(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.server() as port:
                with socket.create_connection(('127.0.0.1', port), timeout=2) as peer:
                    peer.sendall(encode_frame('ignored', source=A, destination=B))
                    peer.shutdown(socket.SHUT_WR)
                    self.assertEqual(peer.recv(1), b'')

    def test_encode_rejects_self_addressed_frame(self):
        with self.assertRaises(ValueError):
            encode_frame('self', source=A, destination=A)


if __name__ == '__main__':
    unittest.main()
