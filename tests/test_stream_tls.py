import socket
import ssl
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from stream_tls import TLSCarrier, server_context


class TLSCarrierTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.cert = str(Path(cls.tmp.name) / 'cert.pem')
        cls.key = str(Path(cls.tmp.name) / 'key.pem')
        subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes',
                        '-days', '1', '-subj', '/CN=localhost', '-addext',
                        'subjectAltName=DNS:localhost', '-keyout', cls.key,
                        '-out', cls.cert], check=True, capture_output=True)

    def exchange(self, client, server):
        errors = []
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0)); listener.listen(); listener.settimeout(5)
            def worker():
                try:
                    with TLSCarrier.accept(listener, server_context(self.cert, self.key)) as carrier:
                        server(carrier)
                except Exception as exc:
                    errors.append(exc)
            thread = threading.Thread(target=worker)
            thread.start()
            try:
                client(listener.getsockname())
            finally:
                thread.join(7)
            self.assertFalse(thread.is_alive())
        return errors

    def test_roundtrip(self):
        def client(addr):
            with TLSCarrier.connect(addr, 'localhost', cafile=self.cert) as c:
                c.transmit(b'one'); c.transmit(b'two')
                self.assertEqual(c.receive(), b'onetwo')
        def server(c):
            c.transmit(c.receive() + c.receive())
        self.assertEqual(self.exchange(client, server), [])

    def test_wrong_hostname(self):
        def client(addr):
            with self.assertRaises(ssl.SSLCertVerificationError):
                TLSCarrier.connect(addr, 'wrong.invalid', cafile=self.cert)
        self.assertIsInstance(self.exchange(client, lambda c: None)[0], ssl.SSLError)

    def test_untrusted_certificate(self):
        def client(addr):
            with self.assertRaises(ssl.SSLCertVerificationError):
                TLSCarrier.connect(addr, 'localhost')
        self.assertIsInstance(self.exchange(client, lambda c: None)[0], ssl.SSLError)

    def test_oversized_incoming(self):
        def client(addr):
            with TLSCarrier.connect(addr, 'localhost', cafile=self.cert, max_packet=4) as c:
                with self.assertRaises(ValueError): c.receive()
                self.assertTrue(c.closed)
        self.assertEqual(self.exchange(client, lambda c: c.transmit(b'12345')), [])

    def test_fragmented_frame(self):
        def client(addr):
            with TLSCarrier.connect(addr, 'localhost', cafile=self.cert) as c:
                self.assertEqual(c.receive(), b'abc')
        def server(c):
            for part in (b'\0', b'\0\0\3a', b'bc'): c.socket.sendall(part)
        self.assertEqual(self.exchange(client, server), [])

    def test_truncated_frame(self):
        def client(addr):
            with TLSCarrier.connect(addr, 'localhost', cafile=self.cert) as c:
                with self.assertRaises((EOFError, ssl.SSLError)): c.receive()
                self.assertTrue(c.closed)
        self.assertEqual(self.exchange(client, lambda c: c.socket.sendall(b'\0\0\0\5x')), [])

    def test_invalid_outgoing(self):
        def client(addr):
            with TLSCarrier.connect(addr, 'localhost', cafile=self.cert, max_packet=4) as c:
                for packet in (b'', b'12345', 'abc'):
                    with self.assertRaises(ValueError): c.transmit(packet)
                c.transmit(b'ok')
        self.assertEqual(self.exchange(client, lambda c: self.assertEqual(c.receive(), b'ok')), [])


if __name__ == '__main__':
    unittest.main()
