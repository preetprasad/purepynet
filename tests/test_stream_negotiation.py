import unittest
from simulation import Simulation
from stream_negotiation import NegotiatedStream, LAYER
from custom_protocol import wrap

class NegotiationTests(unittest.TestCase):
    def pair(self, **kw):
        sim = Simulation(); self.ab = []; self.ba = []
        a = NegotiatedStream(sim,b'key',self.ab.append,initiator=True,nonce=b'a'*16,versions=6,features=3,**kw)
        b = NegotiatedStream(sim,b'key',self.ba.append,initiator=False,nonce=b'b'*16,versions=10,features=1)
        self.addCleanup(a.close); self.addCleanup(b.close)
        return a,b
    def pump(self,a,b):
        for _ in range(20):
            if not self.ab and not self.ba: return
            while self.ab: b.receive(self.ab.pop(0))
            while self.ba: a.receive(self.ba.pop(0))
        self.fail('handshake loop')
    def test_delivery(self):
        a,b=self.pair(); a.start(); self.pump(a,b)
        self.assertTrue(a.confirmed and b.confirmed)
        self.assertEqual((a.version,a.selected_features,a.session),(1,1,b.session))
        a.stream.request_window(); self.pump(a,b)
        a.send(b'hello'); self.pump(a,b); self.assertEqual(b.read(),(b'hello',))
    def test_lost_final(self):
        a,b=self.pair(); a.start(); b.receive(self.ab.pop()); a.receive(self.ba.pop()); self.ab.clear()
        self.assertFalse(b.confirmed); a.start(); self.pump(a,b); self.assertTrue(b.confirmed)
    def test_required(self):
        a,b=self.pair(required=2); b.start()
        with self.assertRaises(ValueError): a.receive(self.ba.pop())
        self.assertIsNone(a.session)
    def test_pre_handshake(self):
        a,b=self.pair()
        with self.assertRaises(RuntimeError): a.send(b'x')
        with self.assertRaises(ValueError): a.receive(wrap(LAYER,b'\x02'+b'x'*17,b'x'))
    def test_foreign_and_reflected(self):
        a,b=self.pair(); a.start(); self.pump(a,b)
        for header in (b'\x02'+b'x'*16+b'\x01', b'\x02'+a.session+b'\x00'):
            with self.assertRaises(ValueError): a.receive(wrap(LAYER,header,b'x'))
    def test_bad_confirmation(self):
        a,b=self.pair(); b.start()
        from custom_protocol import unwrap
        offer=unwrap(self.ba.pop())[2]
        with self.assertRaises(ValueError): a.receive(wrap(LAYER,b'\x01',offer+b'x'*16))
        self.assertIsNone(a.session)
