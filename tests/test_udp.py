import socket
import threading
import unittest
from dataclasses import replace
from ipv4 import IPv4Packet, checksum
from fragmentation import fragment, Reassembler
from routing import Route, RoutingTable, forward
from protocol_utils import FrameReader, encode_frame, DEFAULT_SERVER_MAC, DEFAULT_CLIENT_MAC
from purepynet_server import create_listener
from udp import Datagram, Dispatcher, encapsulate, decapsulate, echo, pseudo_header, MAX_PAYLOAD
from udp_echo import handle, exchange


class UDPTests(unittest.TestCase):
    src, dst = '192.0.2.2', '192.0.2.1'

    def test_reference(self):
        d = Datagram(12345, 53, b'abc')
        raw = bytes.fromhex('30390035000b8703616263')
        self.assertEqual(d.encode(self.src, self.dst), raw)
        self.assertEqual(Datagram.decode(raw, self.src, self.dst), d)
        self.assertEqual(pseudo_header(self.src, self.dst, 11).hex(), 'c0000202c00002010011000b')

    def test_binary_empty_odd_even(self):
        for payload in (b'', b'\xff', b'\x00~}', bytes(range(256))):
            d = Datagram(0, 65535, payload)
            self.assertEqual(decapsulate(IPv4Packet.decode(encapsulate(d, self.src, self.dst).encode())), d)

    def test_maximum(self):
        d = Datagram(1, 7, b'x' * MAX_PAYLOAD)
        p = encapsulate(d, self.src, self.dst)
        self.assertEqual(len(p.encode()), 65535)
        self.assertEqual(decapsulate(IPv4Packet.decode(p.encode())), d)
        with self.assertRaises(ValueError): Datagram(1, 7, b'x' * (MAX_PAYLOAD + 1)).encode(self.src, self.dst)

    def test_invalid_ports_and_payload(self):
        for src, dst in ((-1,7),(1,65536),(True,7),(1,'7')):
            with self.assertRaises(ValueError): Datagram(src,dst).encode(self.src,self.dst)
        with self.assertRaises(ValueError): Datagram(1,7,'x').encode(self.src,self.dst)

    def test_lengths(self):
        raw = Datagram(1,7,b'x').encode(self.src,self.dst)
        for bad in (raw[:7], raw[:-1], raw+b'x', raw[:4]+b'\0\x07'+raw[6:]):
            with self.assertRaises(ValueError): Datagram.decode(bad,self.src,self.dst)

    def test_corruption(self):
        raw = Datagram(1,7,b'abc').encode(self.src,self.dst)
        for i in range(len(raw)):
            bad = bytearray(raw); bad[i] ^= 1
            with self.assertRaises(ValueError): Datagram.decode(bytes(bad),self.src,self.dst)
        for src,dst in [('192.0.2.3',self.dst),(self.src,'192.0.2.3')]:
            with self.assertRaises(ValueError): Datagram.decode(raw,src,dst)

    def test_zero_checksum_policy(self):
        raw = Datagram(1,7,b'a').encode(self.src,self.dst)
        raw = raw[:6]+b'\0\0'+raw[8:]
        with self.assertRaises(ValueError): Datagram.decode(raw,self.src,self.dst)
        self.assertEqual(Datagram.decode(raw,self.src,self.dst,allow_zero_checksum=True),Datagram(1,7,b'a'))

    def test_computed_zero_encoded_as_ffff(self):
        base = bytes.fromhex('00010007000a00000000')
        word = checksum(pseudo_header(self.src,self.dst,10)+base)
        d = Datagram(1,7,word.to_bytes(2,'big'))
        raw = d.encode(self.src,self.dst)
        self.assertEqual(raw[6:8],b'\xff\xff')
        self.assertEqual(Datagram.decode(raw,self.src,self.dst),d)

    def test_dispatch(self):
        disp = Dispatcher(self.dst)
        disp.bind(7,echo)
        disp.bind(8,lambda p,d: d.payload.upper())
        def req(port, dst=self.dst):
            return encapsulate(Datagram(123,port,b'hello'),self.src,dst).encode()
        p = IPv4Packet.decode(disp.deliver(req(7)))
        self.assertEqual((p.source,p.destination,decapsulate(p)),(self.dst,self.src,Datagram(7,123,b'hello')))
        self.assertEqual(disp.deliver(req(8)),b'HELLO')
        self.assertIsNone(disp.deliver(req(9)))
        self.assertIsNone(disp.deliver(req(7,'192.0.2.3')))
        for port in (0,7):
            with self.assertRaises(ValueError): disp.bind(port,echo)
        disp.unbind(7)
        self.assertIsNone(disp.deliver(req(7)))

    def test_wrong_protocol_and_fragments(self):
        p = encapsulate(Datagram(1,7,b'x'*100),self.src,self.dst)
        with self.assertRaises(ValueError): decapsulate(replace(p,protocol=253))
        with self.assertRaises(ValueError): decapsulate(fragment(p,68)[0])

    def test_routing_and_reassembly(self):
        d = Datagram(1,7,bytes(range(200)))
        p = encapsulate(d,self.src,self.dst,identification=17)
        r = Reassembler()
        routes = RoutingTable([Route('0.0.0.0/0','lan')])
        for f in reversed(fragment(p,68)):
            result = r.push(forward(f.encode(),routes).packet)
        self.assertEqual(decapsulate(result),d)
        self.assertEqual(result.ttl,63)

    def test_socket_bad_then_valid(self):
        a,b = socket.socketpair()
        with a,b:
            a.settimeout(2)
            t = threading.Thread(target=handle,args=(b,)); t.start()
            try:
                p = encapsulate(Datagram(1,7,b'abc'),self.src,self.dst)
                bad = replace(p,payload=p.payload[:-1]+b'z')
                wrong = encapsulate(Datagram(1,8,b'bad'),self.src,self.dst)
                for q in (bad,wrong,p): a.sendall(encode_frame(q.encode(),binary=True))
                f = FrameReader(a,binary=True).read_frame()
                self.assertEqual((f.source,f.destination),(DEFAULT_SERVER_MAC,DEFAULT_CLIENT_MAC))
                self.assertEqual(decapsulate(IPv4Packet.decode(f.payload)),Datagram(7,1,b'abc'))
            finally:
                a.shutdown(socket.SHUT_WR); t.join(6)
            self.assertFalse(t.is_alive())

    def test_live_tcp(self):
        with create_listener(port=0) as listener:
            listener.settimeout(3)
            errors = []
            def server():
                try:
                    c,_ = listener.accept()
                    with c: handle(c, service_port=9000)
                except Exception as exc: errors.append(exc)
            t = threading.Thread(target=server); t.start()
            try:
                payloads = [b'',bytes(range(256)),b'~}']
                self.assertEqual(exchange(payloads,port=listener.getsockname()[1],destination_port=9000,mtu=68),payloads)
            finally: t.join(6)
            self.assertFalse(t.is_alive())
            self.assertFalse(errors)
