import unittest
import socket
import threading
from ipv4 import IPv4Packet, checksum, MAX_PAYLOAD
from ipv4_echo import handle, exchange
from purepynet_server import create_listener

class IPv4Tests(unittest.TestCase):
    def packet(self, payload=b'hello', **kwargs):
        return IPv4Packet('192.0.2.2','192.0.2.1',payload,**kwargs)
    def test_roundtrip(self):
        p=self.packet(bytes(range(256)), identification=123)
        self.assertEqual(IPv4Packet.decode(p.encode()),p)
    def test_header(self):
        raw=self.packet().encode()
        self.assertEqual(raw[:4],bytes.fromhex('45000019'))
        self.assertEqual(checksum(raw[:20]),0)
    def test_checksum_vector(self):
        self.assertEqual(checksum(bytes.fromhex('0001f203f4f5f6f7')),0x220d)
    def test_corruption(self):
        raw=bytearray(self.packet().encode()); raw[8]^=1
        with self.assertRaises(ValueError): IPv4Packet.decode(raw)
    def test_truncation(self):
        raw=self.packet().encode()
        for n in range(len(raw)):
            with self.assertRaises(ValueError): IPv4Packet.decode(raw[:n])
    def test_maximum(self):
        p=self.packet(b'x'*MAX_PAYLOAD)
        self.assertEqual(IPv4Packet.decode(p.encode()),p)
        with self.assertRaises(ValueError): self.packet(b'x'*(MAX_PAYLOAD+1)).encode()
    def test_invalid_ttl(self):
        for ttl in (0,256):
            with self.assertRaises(ValueError): self.packet(ttl=ttl).encode()
    def test_live(self):
        with create_listener(port=0) as listener:
            def serve():
                with listener.accept()[0] as conn: handle(conn)
            t=threading.Thread(target=serve); t.start()
            try: self.assertEqual(exchange(['hello','~}',''],port=listener.getsockname()[1]),['hello','~}',''])
            finally: t.join(6)
            self.assertFalse(t.is_alive())
