import unittest
from simulation import Simulation
from custom_protocol import wrap, unwrap
from stream_authentication import AuthenticatedStream, AUTH_LAYER


class AuthenticationTests(unittest.TestCase):
    def pair(self, other_key=b'k'*32, nonce=b'b'*16):
        sim = Simulation(); ab = []; ba = []
        a = AuthenticatedStream(sim,b'key',ab.append,auth_key=b'k'*32,initiator=True,nonce=b'a'*16)
        b = AuthenticatedStream(sim,b'key',ba.append,auth_key=other_key,initiator=False,nonce=nonce)
        self.addCleanup(a.close); self.addCleanup(b.close)
        return a,b,ab,ba

    def establish(self, a,b,ab,ba):
        a.start(); b.receive(ab.pop(0)); a.receive(ba.pop(0)); b.receive(ab.pop(0))
        self.assertTrue(a.confirmed and b.confirmed)
        a.stream.request_window()
        while ab or ba:
            while ab: b.receive(ab.pop(0))
            while ba: a.receive(ba.pop(0))

    def test_delivery(self):
        a,b,ab,ba=self.pair(); self.establish(a,b,ab,ba)
        a.send(b'hello'); b.receive(ab.pop(0)); self.assertEqual(b.read(),(b'hello',))
        while ba: a.receive(ba.pop(0))

    def test_wrong_key(self):
        a,b,ab,ba=self.pair(b'z'*32); a.start()
        with self.assertRaises(ValueError): b.receive(ab.pop())
        self.assertIsNone(b.peer_offer); self.assertFalse(ba)

    def test_tampered_offer_and_legacy(self):
        a,b,ab,ba=self.pair(); a.start(); _,h,p,_=unwrap(ab.pop())
        for wire in (p,wrap(AUTH_LAYER,h,p[:-1]+bytes([p[-1]^1]))):
            with self.assertRaises(ValueError): b.receive(wire)
        self.assertIsNone(b.peer_offer)

    def test_tampered_confirmation(self):
        a,b,ab,ba=self.pair(); a.start(); b.receive(ab.pop()); _,h,p,_=unwrap(ba.pop())
        with self.assertRaises(ValueError): a.receive(wrap(AUTH_LAYER,h[:-1]+bytes([h[-1]^1]),p))
        self.assertFalse(a.confirmed); self.assertIsNone(a.session)

    def test_reflection(self):
        a,b,ab,ba=self.pair(); a.start()
        with self.assertRaises(ValueError): a.receive(ab.pop())

    def test_data_tamper(self):
        a,b,ab,ba=self.pair(); self.establish(a,b,ab,ba); a.send(b'hello')
        _,h,p,_=unwrap(ab[0]); layer,ih,ip,nested=unwrap(p)
        forged=wrap(layer,ih,ip[:-1]+bytes([ip[-1]^1]),nested=nested)
        with self.assertRaises(ValueError): b.receive(wrap(AUTH_LAYER,h,forged))
        self.assertEqual(b.read(),()); b.receive(ab.pop()); self.assertEqual(b.read(),(b'hello',))

    def test_short_key(self):
        with self.assertRaises(ValueError): AuthenticatedStream(Simulation(),b'key',lambda w: None,auth_key=b'x',initiator=True)
