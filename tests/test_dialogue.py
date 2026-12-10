import unittest
from dialogue import *
from auth_session import Credentials
from tcp import Connection

class DialogueTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.m = DialogueSessions(timeout=5, clock=lambda: self.now)
        self.o = object()
        self.sid = self.m.handle(self.o, Message(Op.OPEN)).session_id
        self.handler = lambda c,p: c.request + p

    def send(self,n,p):
        return self.m.exchange(self.o, Turn(self.sid,n,p), self.handler).payload

    def test_context_duplicate_order(self):
        self.assertEqual(self.send(1,b'a'),b'a')
        self.assertEqual(self.send(2,b'b'),b'ab')
        self.assertEqual(self.send(2,b'b'),b'ab')
        for n,p in [(2,b'x'),(4,b'd'),(1,b'a')]:
            with self.assertRaises(ValueError): self.send(n,p)
        self.assertEqual(self.send(3,b'c'),b'bc')

    def test_isolation_expiry(self):
        self.send(1,b'a')
        with self.assertRaises(PermissionError): self.m.exchange(object(),Turn(self.sid,2,b'b'),self.handler)
        sid2=self.m.handle(self.o,Message(Op.OPEN)).session_id
        self.assertEqual(self.m.exchange(self.o,Turn(sid2,1,b'x'),self.handler).payload,b'x')
        self.now=5
        with self.assertRaises(PermissionError): self.send(2,b'b')
        self.assertFalse(self.m._dialogues)

    def test_cleanup(self):
        self.send(1,b'a')
        self.m.handle(self.o,Message(Op.CLOSE,self.sid))
        self.assertFalse(self.m._dialogues)
        self.sid=self.m.handle(self.o,Message(Op.OPEN)).session_id
        self.send(1,b'a'); self.m.disconnect(self.o)
        self.assertFalse(self.m._dialogues)

    def test_failed_handler_no_commit(self):
        with self.assertRaises(ValueError): self.m.exchange(self.o,Turn(self.sid,1,b'a'),lambda c,p: b'x'*4097)
        self.assertEqual(self.send(1,b'a'),b'a')

    def test_stream(self):
        a=Turn(self.sid,1,b'a'); b=Turn(self.sid,2,b'b')
        r=DialogueReader(); self.assertEqual(r.feed(a.encode()[:3]),[])
        self.assertEqual(r.feed(a.encode()[3:]+b.encode()),[a,b]); r.finish()
        with self.assertRaises(ValueError): r.feed(HEADER.pack(self.sid,3,4097))
        with self.assertRaises(ValueError): r.feed(a.encode())

    def test_resume(self):
        creds=Credentials(); creds.register('a',b'password')
        m=AuthenticatedDialogues(creds); a,b=object(),object()
        sid,token=m.login(a,'a',b'password')
        m.exchange(a,Turn(sid,1,b'a'),self.handler); m.disconnect(a)
        with self.assertRaises(PermissionError): m.exchange(a,Turn(sid,2,b'b'),self.handler)
        m.resume(b,sid,token)
        self.assertEqual(m.exchange(b,Turn(sid,2,b'b'),self.handler).payload,b'ab')

    def test_tcp_integration(self):
        a=Connection('192.0.2.2','192.0.2.1',49152,9000,100)
        b=Connection('192.0.2.1','192.0.2.2',9000,49152,200,passive=True)
        b.receive(a.receive(b.receive(a.connect())))
        ep=DialogueEndpoint(self.m,self.o,self.handler)
        raw=Turn(self.sid,1,b'a').encode()+Turn(self.sid,2,b'b').encode()
        replies=b''
        for chunk in (raw[:7],raw[7:]):
            a.receive(b.receive(a.send_data(chunk))); replies+=ep.feed(b.read())
        b.receive(a.receive(b.send_data(replies)))
        self.assertEqual([t.payload for t in DialogueReader().feed(a.read())],[b'a',b'ab'])
