import unittest
from simulation import Simulation
from stream_flow import FlowControlledStream, WindowUpdate, PROBE
from stream_congestion import CongestionWindow, PacedStream, congested_experiment
from stream_sack import AckRanges
from stream_sequence import MOD


class CongestionTests(unittest.TestCase):
    def test_slow_start_avoidance_and_cap(self):
        c = CongestionWindow(8, threshold=4)
        c.acknowledged(1); self.assertEqual(c.cwnd, 2)
        c.acknowledged(2); self.assertEqual(c.cwnd, 4)
        c.acknowledged(3); self.assertEqual(c.cwnd, 4)
        c.acknowledged(1); self.assertEqual(c.cwnd, 5)
        for _ in range(100): c.acknowledged(1)
        self.assertEqual(c.cwnd, 8)
        c.timeout(7); self.assertEqual((c.cwnd,c.ssthresh,c.credit,c.losses),(1,3,0,1))

    def test_pacing_with_synchronous_ack_and_legacy_peer(self):
        s = Simulation(); ticks = []
        def tx(w):
            if w != PROBE: ticks.append(s.now)
            b.receive(w)
        a = PacedStream(s,b'k',tx,initial_rtt=4)
        b = FlowControlledStream(s,b'k',a.receive)
        a.send(b'a'); self.assertEqual(a.congestion.cwnd,2)
        with self.assertRaises(BufferError): a.send(b'b')
        self.assertEqual(a.endpoint._send,1)
        s.run(until=4); a.send(b'b')
        self.assertEqual(ticks,[0,4]); self.assertEqual(b.read(2),(b'a',b'b'))
        s.run(); self.assertEqual(s.pending,0)

    def test_congestion_limit_with_delayed_ack(self):
        s = Simulation(); packets=[]
        def tx(w):
            if w == PROBE: a.receive(WindowUpdate(AckRanges(0),16).encode())
            else: packets.append(w)
        a = PacedStream(s,b'k',tx,initial_rtt=1,initial=20)
        a.send(b'a'); s.run(until=1)
        self.assertEqual(a.send_credit,0)
        with self.assertRaises(BufferError): a.send(b'b')
        a.receive(WindowUpdate(AckRanges(1),16).encode())
        self.assertEqual(a.congestion.cwnd,2)
        a.send(b'b'); s.run(until=2); a.send(b'c'); s.run(until=3)
        with self.assertRaises(BufferError): a.send(b'd')
        a.close(); self.assertEqual(s.pending,0)

    def test_stale_selective_and_invalid_ack(self):
        s=Simulation(); a=PacedStream(s,b'k',lambda w:None,initial_cwnd=3,initial_rtt=1)
        a.receive(WindowUpdate(AckRanges(0),16).encode())
        a.send(b'a'); s.run(until=1); a.send(b'b'); s.run(until=2); a.send(b'c')
        selective=WindowUpdate(AckRanges(0,((1,2),)),16).encode()
        a.receive(selective); self.assertEqual(a.congestion.cwnd,5)
        a.receive(selective); self.assertEqual(a.congestion.cwnd,5)
        with self.assertRaises(ValueError): a.receive(WindowUpdate(AckRanges(4),16).encode())
        self.assertEqual(set(a.pending),{0}); self.assertEqual(a.congestion.cwnd,5)
        a.receive(WindowUpdate(AckRanges(3),16).encode()); self.assertEqual(a.congestion.cwnd,6)
        self.assertEqual(s.pending,0)

    def test_timeout_reduces_and_retransmits_with_spacing(self):
        s=Simulation(); ticks=[]
        def tx(w):
            if w == PROBE: a.receive(WindowUpdate(AckRanges(0),16).encode())
            else: ticks.append(s.now)
        a=PacedStream(s,b'k',tx,initial_cwnd=4,initial_rtt=4,min_spacing=3,initial=5,retries=3)
        a.send(b'a'); s.run(until=3); a.send(b'b'); s.run(until=5)
        self.assertEqual(a.congestion.cwnd,1); self.assertEqual(a.congestion.losses,1)
        self.assertEqual(ticks,[0,3]); self.assertEqual(a._deferred,{0})
        s.run(until=10); self.assertEqual(ticks,[0,3,6,10]); self.assertEqual(a.congestion.losses,1)
        a.receive(WindowUpdate(AckRanges(2),16).encode()); self.assertEqual(a.congestion.cwnd,1)
        self.assertEqual(s.pending,0)

    def test_late_ack_cancels_deferred_retransmit(self):
        s=Simulation(); ticks=[]
        a=PacedStream(s,b'k',lambda w:ticks.append(s.now),initial_rtt=10,initial=3)
        a.receive(WindowUpdate(AckRanges(0),16).encode()); a.send(b'a')
        s.run(until=3); self.assertEqual(a._deferred,{0})
        a.receive(WindowUpdate(AckRanges(1),16).encode()); s.run()
        self.assertEqual(ticks,[0]); self.assertEqual(a._deferred,set()); self.assertEqual(s.pending,0)

    def test_receiver_backpressure_and_rollover(self):
        s=Simulation()
        a=PacedStream(s,b'k',lambda w:b.receive(w),initial_sequence=MOD-1,initial_rtt=1,capacity=1)
        b=FlowControlledStream(s,b'k',a.receive,initial_sequence=MOD-1,capacity=1)
        a.send(b'a'); s.run(until=1)
        self.assertEqual(a.peer_credit,0)
        with self.assertRaises(BufferError): a.send(b'b')
        self.assertEqual(b.read(),(b'a',)); a.send(b'b')
        self.assertEqual(b.read(),(b'b',)); self.assertEqual(a.endpoint._send,MOD+1)
        s.run(); self.assertEqual(s.pending,0)

    def test_failure_clears_all_timers(self):
        s=Simulation(); a=PacedStream(s,b'k',lambda w:None,initial=2,retries=0)
        a.receive(WindowUpdate(AckRanges(0),16).encode()); a.send(b'a'); s.run()
        self.assertTrue(a.failed); self.assertTrue(a.closed); self.assertEqual(s.pending,0)

    def test_invalid_configuration_and_data(self):
        s=Simulation()
        for opts in ({'initial_cwnd':17},{'ssthresh':0},{'min_spacing':0},{'initial_rtt':True}):
            with self.assertRaises(ValueError): PacedStream(s,b'k',print,**opts)
        a=PacedStream(s,b'k',print)
        for d in (b'',b'x'*1025,'text'):
            with self.assertRaises(ValueError): a.send(d)
        self.assertEqual(a.probes,0)

    def test_congested_link_reproducibility(self):
        for seed in range(4):
            p=congested_experiment(True,seed=seed); u=congested_experiment(False,seed=seed)
            self.assertTrue(p['ordered'] and u['ordered'])
            self.assertGreaterEqual(p['minimum_spacing'],1)
            self.assertLess(p['drops'],u['drops'])
            self.assertLessEqual(p['peak_queue'],4)
            self.assertEqual(p,congested_experiment(True,seed=seed))
