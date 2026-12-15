import unittest
from stream_timers import RTO, TimedStream
from simulation import Simulation


class TimerTests(unittest.TestCase):
    def pair(self, drop=0, ack_drop=0, **kw):
        sim = Simulation(); sent = []; received = []; acks = []
        def tx(w):
            sent.append(sim.now)
            if len(sent) > drop: sim.schedule(2, b.receive, w)
        def ack(w):
            acks.append(w)
            if len(acks) > ack_drop: sim.schedule(2, a.receive, w)
        a = TimedStream(sim, b'k', tx, lambda x: None, **kw)
        b = TimedStream(sim, b'k', ack, received.append)
        return sim, a, b, sent, received, acks

    def test_estimator(self):
        r = RTO(); r.sample(4); self.assertEqual(r.value, 12)
        r.sample(4); self.assertEqual(r.value, 10)
        r.sample(10000); self.assertEqual(r.value, 600)

    def test_ack_cancels(self):
        s,a,b,t,d,k = self.pair(); a.send(b'x'); s.run()
        self.assertEqual((t,d,s.pending,a.rto.value), ([0],[b'x'],0,12))
        a.receive(k[0]); self.assertEqual(a.rto.value,12)

    def test_loss_backoff_karn(self):
        s,a,b,t,d,k = self.pair(drop=2); a.send(b'x'); s.run()
        self.assertEqual(t,[0,10,30]); self.assertEqual(d,[b'x'])
        self.assertIsNone(a.rto.srtt); self.assertEqual(a.retransmissions,2)

    def test_ack_loss(self):
        s,a,b,t,d,k = self.pair(ack_drop=1); a.send(b'x'); s.run()
        self.assertEqual(d,[b'x']); self.assertEqual(t,[0,10])

    def test_exhaustion(self):
        s,a,b,t,d,k = self.pair(drop=100,retries=2,maximum=15)
        a.send(b'x'); s.run(); self.assertEqual(t,[0,10,25])
        self.assertTrue(a.failed); self.assertEqual(s.pending,0)
        with self.assertRaises(RuntimeError): a.send(b'y')

    def test_close(self):
        s,a,b,t,d,k = self.pair(drop=100); a.send(b'x'); a.close(); s.run()
        self.assertEqual(t,[0]); self.assertEqual(s.pending,0)

    def test_corruption(self):
        s,a,b,t,d,k = self.pair(); a.send(b'x')
        with self.assertRaises(ValueError): a.receive(b'bad')
        self.assertEqual(len(a.pending),1); s.run(); self.assertEqual(d,[b'x'])

    def test_multiple_frames(self):
        s,a,b,t,d,k = self.pair(drop=1); a.send(b'x'); a.send(b'y'); s.run()
        self.assertEqual(d,[b'x',b'y']); self.assertEqual(s.pending,0)
