import unittest
from simulation import Simulation
from stream_credentials import CredentialError, CredentialStore, ManagedCredentialStream


class CredentialTests(unittest.TestCase):
    def setUp(self):
        self.sim = Simulation()
        self.store = CredentialStore(lambda: self.sim.now)
        self.store.register('old', b'a'*32, not_before=0, expires_at=50)

    def pair(self, identifier='old'):
        ab, ba = [], []
        opts = dict(credentials=self.store, credential_id=identifier)
        a = ManagedCredentialStream(self.sim, b'key', ab.append, initiator=True, **opts)
        b = ManagedCredentialStream(self.sim, b'key', ba.append, initiator=False, **opts)
        self.addCleanup(a.close); self.addCleanup(b.close)
        a.start(); b.receive(ab.pop(0)); a.receive(ba.pop(0)); b.receive(ab.pop(0))
        a.stream.request_window()
        while ab or ba:
            while ab: b.receive(ab.pop(0))
            while ba: a.receive(ba.pop(0))
        return a, b, ab, ba

    def test_half_open_validity(self):
        self.store.register('future', b'b'*32, not_before=3, expires_at=5)
        with self.assertRaises(CredentialError): self.store.resolve('future')
        self.sim.run(until=3); self.assertEqual(self.store.resolve('future'), b'b'*32)
        self.sim.run(until=5)
        with self.assertRaises(CredentialError): self.store.resolve('future')

    def test_rotation_overlap_and_no_extension(self):
        self.sim.run(until=10)
        self.store.rotate('old', 'new', b'b'*32, expires_at=100, overlap=5)
        self.assertEqual(self.store.resolve('new'), b'b'*32)
        self.sim.run(until=14); self.assertEqual(self.store.resolve('old'), b'a'*32)
        self.sim.run(until=15)
        with self.assertRaises(CredentialError): self.store.resolve('old')
        self.store.rotate('new', 'third', b'c'*32, expires_at=200, overlap=1000)
        self.sim.run(until=100)
        with self.assertRaises(CredentialError): self.store.resolve('new')

    def test_invalid_rotation_atomic(self):
        for key, expiry, overlap in [(b'a'*32,100,0),(b'b'*32,0,0),(b'b'*32,100,-1),(b'b'*32,100,float('nan'))]:
            with self.assertRaises(CredentialError): self.store.rotate('old','new',key,expires_at=expiry,overlap=overlap)
        self.assertEqual(self.store.resolve('old'), b'a'*32)
        with self.assertRaises(CredentialError): self.store.resolve('new')

    def test_revocation_permanent(self):
        self.store.revoke('old'); self.store.revoke('old')
        for identifier,key in [('old',b'b'*32),('new',b'a'*32)]:
            with self.assertRaises(CredentialError): self.store.register(identifier,key,not_before=0,expires_at=100)
        with self.assertRaises(CredentialError): self.store.resolve('old')

    def test_clock_rollback(self):
        ticks = iter([5,4]); store = CredentialStore(lambda: next(ticks))
        store.register('x',b'x'*32,not_before=0,expires_at=9)
        store.resolve('x')
        with self.assertRaises(CredentialError): store.resolve('x')

    def test_revoked_receive_before_replay_mutation(self):
        a,b,ab,ba = self.pair(); a.send(b'hello'); wire=ab.pop(0); highest=b.highest_counter
        self.store.revoke('old')
        with self.assertRaises(CredentialError): b.receive(wire)
        self.assertEqual(b.highest_counter, highest); self.assertTrue(b.closed)
        with self.assertRaises(CredentialError): a.send(b'blocked')
        self.assertTrue(a.closed); self.assertFalse(ab)

    def test_rotation_session_pinning(self):
        a,b,ab,ba = self.pair()
        self.store.rotate('old','new',b'b'*32,expires_at=100,overlap=3)
        a.send(b'old still valid'); b.receive(ab.pop(0)); self.assertEqual(b.read(),(b'old still valid',))
        c,d,cd,dc = self.pair('new'); c.send(b'new'); d.receive(cd.pop(0)); self.assertEqual(d.read(),(b'new',))
        self.sim.run(until=3)
        with self.assertRaises(CredentialError): a.send(b'expired')
        self.assertTrue(a.closed); self.assertFalse(c.closed)

    def test_expired_handshake_and_read(self):
        a,b,ab,ba = self.pair(); self.sim.run(until=50)
        with self.assertRaises(CredentialError): a.start()
        with self.assertRaises(CredentialError): b.read()
        self.assertTrue(a.closed and b.closed)
        with self.assertRaises(CredentialError): self.pair()

    def test_retransmission_cannot_emit_revoked_key(self):
        a,b,ab,ba = self.pair(); a.send(b'pending'); ab.clear(); self.store.revoke('old')
        with self.assertRaises(CredentialError): self.sim.run(until=100)
        self.assertTrue(a.closed); self.assertFalse(ab)

    def test_no_fallback_to_other_active_key(self):
        self.store.register('new', b'b'*32, not_before=0, expires_at=100)
        wires = []
        a = ManagedCredentialStream(self.sim,b'key',wires.append,credentials=self.store,credential_id='old',initiator=True)
        b = ManagedCredentialStream(self.sim,b'key',lambda w: None,credentials=self.store,credential_id='new',initiator=False)
        self.addCleanup(a.close); self.addCleanup(b.close)
        a.start()
        with self.assertRaises(ValueError): b.receive(wires.pop())
        self.assertIsNone(b.session); self.assertFalse(b.confirmed)
