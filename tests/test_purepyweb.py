import unittest
from custom_protocol import wrap, unwrap
from purepyweb import TokenAuthority, WebService, make_request, read_response
from udp import Datagram, encapsulate, decapsulate
from ipv4 import IPv4Packet


class WebTests(unittest.TestCase):
    def setUp(self):
        self.authority = TokenAuthority(b'a' * 32)
        self.service = WebService(self.authority)
        self.token, self.proof = self.authority.issue(10, True)

    def call(self, method, value=None):
        nonce, wire = make_request(self.token, self.proof, method, b'key', value)
        return read_response(self.token, self.proof, nonce, self.service.handle(wire, 1))

    def test_roundtrip(self):
        self.assertEqual(self.call('GET'), (404, b''))
        self.assertEqual(self.call('POST', b'\x00\xff'), (201, b''))
        self.assertEqual(self.call('GET'), (200, b'\x00\xff'))
        self.assertEqual(self.call('POST', b'new'), (200, b''))

    def test_scope(self):
        self.token, self.proof = self.authority.issue(10)
        with self.assertRaises(PermissionError):
            self.call('POST', b'bad')
        self.assertEqual(self.call('GET'), (404, b''))

    def test_expiry(self):
        _, wire = make_request(self.token, self.proof, 'GET', b'key')
        with self.assertRaises(PermissionError):
            self.service.handle(wire, 10)

    def test_tamper_recomputed_crc(self):
        _, wire = make_request(self.token, self.proof, 'POST', b'key', b'x')
        layer, header, payload, _ = unwrap(wire)
        with self.assertRaises(PermissionError):
            self.service.handle(wrap(layer, header, bytes([payload[0]^1])+payload[1:]), 1)
        self.assertEqual(self.call('GET'), (404, b''))

    def test_wrong_proof_and_authority(self):
        _, wire = make_request(self.token, b'b'*32, 'GET', b'key')
        with self.assertRaises(PermissionError):
            self.service.handle(wire, 1)
        _, wire = make_request(self.token, self.proof, 'GET', b'key')
        with self.assertRaises(PermissionError):
            WebService(TokenAuthority(b'b'*32)).handle(wire, 1)

    def test_correlation_direction(self):
        nonce, wire = make_request(self.token, self.proof, 'GET', b'key')
        reply = self.service.handle(wire, 1)
        with self.assertRaises(PermissionError):
            read_response(self.token, self.proof, bytes([nonce[0]^1])+nonce[1:], reply)
        with self.assertRaises(ValueError):
            self.service.handle(reply, 1)

    def test_udp_integration(self):
        nonce, wire = make_request(self.token, self.proof, 'GET', b'key')
        packet = encapsulate(Datagram(1000, 2000, wire), '192.0.2.1', '192.0.2.2')
        decoded = decapsulate(IPv4Packet.decode(packet.encode()))
        self.assertEqual(read_response(self.token, self.proof, nonce, self.service.handle(decoded.payload, 1)), (404, b''))

    def test_stateless_restart(self):
        _, wire = make_request(self.token, self.proof, 'GET', b'key')
        WebService(TokenAuthority(b'a'*32)).handle(wire, 1)
