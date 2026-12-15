import unittest
from simulation import Simulation
from custom_protocol import unwrap, wrap
from stream_replay import ReplayProtectedStream, REPLAY_LAYER
from stream_authentication import AuthenticatedStream

class ReplayTests(unittest.TestCase):
    def pair(self, window=4):
        sim = Simulation(); ab=[]; ba=[]
        a=ReplayProtectedStream(sim,b'key',ab.append,auth_key=b'k'*32,initiator=True,replay_window=window,initial_cwnd=4)
        b=ReplayProtectedStream(sim,b'key',ba.append,auth_key=b'k'*32,initiator=False,replay_window=window)
        self.addCleanup(a.close); self.addCleanup(b.close)
        a.start(); b.receive(ab.pop(0)); a.receive(ba.pop(0)); b.receive(ab.pop(0))
        a.stream.request_window()
        while ab or ba:
            while ab: b.receive(ab.pop(0))
            while ba: a.receive(ba.pop(0))
        return a,b,ab,ba

    def test_duplicate(self):
        a,b,ab,ba=self.pair(); a.send(b'hello'); w=ab.pop(0)
        b.receive(w); n=len(ba); b.receive(w)
        self.assertEqual(len(ba),n); self.assertEqual(b.read(),(b'hello',))

    def test_reordering_and_stale(self):
        a,b,ab,ba=self.pair(); a.send(b'one'); a.stream.sim.run(until=a.stream.next_send_tick); a.send(b'two')
        first,second=ab[:2]; b.receive(second); b.receive(first)
        self.assertEqual(b._seen & 3,3)
        a.send_counter += 1000000; a.stream.sim.run(until=a.stream.next_send_tick); a.send(b'three'); b.receive(ab[-1]); n=len(ba)
        b.receive(first); self.assertEqual(len(ba),n); self.assertEqual(b._seen,1)

    def test_tamper(self):
        a,b,ab,ba=self.pair(); a.send(b'hello'); _,h,p,_=unwrap(ab[0]); old=b.highest_counter
        with self.assertRaises(ValueError): b.receive(wrap(REPLAY_LAYER,h[:17]+b'\xff'*8+h[25:],p))
        self.assertEqual(b.highest_counter,old); b.receive(ab[0]); self.assertEqual(b.read(),(b'hello',))

    def test_legacy_bypass(self):
        a,b,ab,ba=self.pair(); a.send(b'hello'); _,_,p,_=unwrap(ab.pop())
        AuthenticatedStream._authenticated_send(a,p)
        with self.assertRaises(ValueError): b.receive(ab.pop())

    def test_exhaustion(self):
        a,b,ab,ba=self.pair(); a.send_counter=2**64
        with self.assertRaises(OverflowError): a.send(b'hello')

    def test_foreign_session(self):
        a,b,ab,ba=self.pair(); a.send(b'hello'); c,d,_,_=self.pair()
        with self.assertRaises(ValueError): d.receive(ab[0])
