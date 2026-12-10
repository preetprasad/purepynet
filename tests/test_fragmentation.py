import unittest
from dataclasses import replace
from ipv4 import IPv4Packet, checksum
from fragmentation import fragment, Reassembler
from routing import forward, RoutingTable, Route

class FragmentTests(unittest.TestCase):
    def setUp(self):
        self.p = IPv4Packet('192.0.2.2','192.0.2.1',bytes(range(200)),identification=42)
        self.parts = fragment(self.p,68)
    def test_layout(self):
        self.assertEqual([p.fragment_offset for p in self.parts],[0,6,12,18,24])
        for p in self.parts:
            raw=p.encode(); self.assertLessEqual(len(raw),68); self.assertEqual(checksum(raw[:20]),0)
            self.assertEqual(IPv4Packet.decode(raw),p)
    def test_reverse(self):
        r=Reassembler()
        for p in reversed(self.parts): result=r.push(p.encode())
        self.assertEqual(result,self.p)
    def test_duplicate(self):
        r=Reassembler(); self.assertIsNone(r.push(self.parts[0].encode())); self.assertIsNone(r.push(self.parts[0].encode()))
        for p in self.parts[1:]: result=r.push(p.encode())
        self.assertEqual(result,self.p)
    def test_overlap(self):
        r=Reassembler(); r.push(self.parts[0].encode())
        with self.assertRaises(ValueError): r.push(replace(self.parts[1],fragment_offset=1).encode())
        self.assertFalse(r.pending)
    def test_df(self):
        with self.assertRaises(ValueError): fragment(replace(self.p,dont_fragment=True),68)
    def test_no_split(self): self.assertEqual(fragment(self.p,1500),[self.p])
    def test_timeout(self):
        t=[0]; r=Reassembler(timeout=2,clock=lambda:t[0]); r.push(self.parts[0].encode()); t[0]=2; r.expire(); self.assertFalse(r.pending)
    def test_capacity(self):
        r=Reassembler(max_pending=1); r.push(self.parts[0].encode())
        with self.assertRaises(ValueError): r.push(replace(self.parts[0],identification=43).encode())
    def test_invalid_alignment(self):
        with self.assertRaises(ValueError): replace(self.parts[0],payload=b'x').encode()
    def test_forward(self):
        table=RoutingTable([Route('0.0.0.0/0','lan')]); r=Reassembler()
        for p in self.parts: result=r.push(forward(p.encode(),table).packet)
        self.assertEqual(result,replace(self.p,ttl=63))
    def test_refragment(self):
        r=Reassembler()
        for p in fragment(self.p,100):
            for q in fragment(p,68): result=r.push(q.encode())
        self.assertEqual(result,self.p)
    def test_live(self):
        import socket, threading
        from ipv4_echo import handle
        from protocol_utils import encode_frame, FrameReader
        a,b=socket.socketpair()
        with a,b:
            a.settimeout(2)
            t=threading.Thread(target=handle,args=(b,)); t.start()
            try:
                for p in reversed(self.parts): a.sendall(encode_frame(p.encode(),binary=True))
                reply=IPv4Packet.decode(FrameReader(a,binary=True).read_frame().payload)
                self.assertEqual(reply.payload,self.p.payload)
            finally:
                a.shutdown(socket.SHUT_WR); t.join(6)
            self.assertFalse(t.is_alive())
