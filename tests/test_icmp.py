import socket
import unittest
from ipv4 import IPv4Packet, checksum
from icmp import Message, echo_request, echo_reply, error_reply, Router, probe, traceroute
from routing import Route, RoutingTable
from protocol_utils import encode_frame, FrameReader

class ICMPTests(unittest.TestCase):
    def setUp(self):
        self.src,self.dst='192.0.2.2','198.51.100.7'
        self.router=Router('192.0.2.1',RoutingTable([Route('0.0.0.0/0','sim')]))
    def request(self,ttl=64):
        return echo_request(self.src,self.dst,7,9,b'abc',ttl)
    def test_echo(self):
        p=IPv4Packet.decode(echo_reply(self.request()))
        self.assertEqual((p.source,p.destination,p.protocol),(self.dst,self.src,1))
        self.assertEqual(Message.decode(p.payload),Message(0,0,b'\0\7\0\11',b'abc'))
    def test_checksum(self):
        raw=Message(8,0,bytes(4),b'abc').encode()
        self.assertEqual(checksum(raw),0)
        with self.assertRaises(ValueError): Message.decode(raw[:-1]+b'x')
    def test_reference(self):
        self.assertEqual(Message(8,0,bytes(4)).encode().hex(),'0800f7ff00000000')
    def test_truncated(self):
        with self.assertRaises(ValueError): Message.decode(bytes(4))
    def test_wrong_type(self):
        with self.assertRaises(ValueError): echo_reply(echo_reply(self.request()))
    def test_ttl(self):
        raw=self.request(1); forwarded,err=self.router.process(raw)
        self.assertIsNone(forwarded)
        p=IPv4Packet.decode(err); m=Message.decode(p.payload)
        self.assertEqual((p.source,p.destination,m.type,m.code,m.data),(self.router.address,self.src,11,0,raw[:28]))
    def test_no_route(self):
        _,err=Router(self.router.address,RoutingTable()).process(self.request())
        self.assertEqual(Message.decode(IPv4Packet.decode(err).payload).type,3)
    def test_suppression(self):
        err=error_reply(self.request(),self.router.address,11)
        self.assertIsNone(error_reply(err,self.dst,3))
        p=IPv4Packet(self.src,self.dst,b'abc',fragment_offset=1)
        self.assertIsNone(error_reply(p.encode(),self.router.address,11))
        p=IPv4Packet(self.src,'224.0.0.1',b'abc')
        self.assertIsNone(error_reply(p.encode(),self.router.address,11))
    def test_trace(self):
        self.assertEqual(list(traceroute(self.src,self.dst,[self.router])),[(1,self.router.address,11),(2,self.dst,0)])
    def test_trace_limit(self):
        self.assertEqual(len(list(traceroute(self.src,self.dst,[self.router],1))),1)
    def test_link(self):
        a,b=socket.socketpair()
        with a,b:
            a.sendall(encode_frame(self.request(),binary=True))
            raw=FrameReader(b,binary=True).read_frame().payload
            b.sendall(encode_frame(probe(raw,[self.router]),binary=True))
            reply=IPv4Packet.decode(FrameReader(a,binary=True).read_frame().payload)
            self.assertEqual(Message.decode(reply.payload).data,b'abc')
