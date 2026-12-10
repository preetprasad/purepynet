import unittest
from tcp import Connection, Segment, SYN, ACK
from ipv4 import IPv4Packet

class ControlTests(unittest.TestCase):
    def setUp(self):
        self.a=Connection('192.0.2.2','192.0.2.1',1234,80,0xffffffff)
        self.b=Connection('192.0.2.1','192.0.2.2',80,1234,42,passive=True)
    def establish(self):
        self.b.receive(self.a.receive(self.b.receive(self.a.connect())))
    def test_handshake(self):
        self.establish()
        self.assertEqual((self.a.state,self.b.state),('ESTABLISHED','ESTABLISHED'))
        self.assertEqual(self.a.snd,0)
    def test_close(self):
        self.establish()
        self.a.receive(self.b.receive(self.a.close()))
        self.assertEqual((self.a.state,self.b.state),('FIN_WAIT_2','CLOSE_WAIT'))
        self.b.receive(self.a.receive(self.b.close()))
        self.assertEqual((self.a.state,self.b.state),('TIME_WAIT','CLOSED'))
        self.a.expire_time_wait()
        self.assertEqual(self.a.state,'CLOSED')
    def test_reverse_close(self):
        self.establish()
        self.b.receive(self.a.receive(self.b.close()))
        self.a.receive(self.b.receive(self.a.close()))
        self.assertEqual((self.b.state,self.a.state),('TIME_WAIT','CLOSED'))
    def test_checksum(self):
        s=Segment(1234,80,1,0,SYN)
        raw=s.encode(self.a.local,self.a.remote)
        self.assertEqual(Segment.decode(raw,self.a.local,self.a.remote),s)
        with self.assertRaises(ValueError): Segment.decode(raw,self.a.remote,'192.0.2.3')
    def test_corruption(self):
        p=IPv4Packet.decode(self.a.connect())
        from dataclasses import replace
        with self.assertRaises(ValueError): self.b.receive(replace(p,payload=p.payload[:-1]+b'\x01').encode())
        self.assertEqual(self.b.state,'LISTEN')
    def test_wrong_ack(self):
        self.a.connect()
        s=Segment(80,1234,42,1,SYN|ACK)
        with self.assertRaises(ValueError): self.a.receive(IPv4Packet(self.b.local,self.a.local,s.encode(self.b.local,self.a.local),protocol=6).encode())
        self.assertEqual(self.a.state,'SYN_SENT')
    def test_invalid_close(self):
        with self.assertRaises(ValueError): self.a.close()
    def test_wrong_peer(self):
        p=self.a.connect()
        other=Connection(self.b.local,self.a.local,81,1234,passive=True)
        with self.assertRaises(ValueError): other.receive(p)
    def test_duplicate_syn_rejected(self):
        p=self.a.connect(); self.b.receive(p)
        with self.assertRaises(ValueError): self.b.receive(p)
