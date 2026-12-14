import random
import unittest
from custom_protocol import wrap, unwrap
from purepystream import LAYER, StreamEndpoint
from simulation import Simulation
from stream_flow import FlowControlledStream, WindowUpdate, PROBE
from stream_sack import AckRanges, MAX_ABSOLUTE
from stream_sequence import MOD


class FlowTests(unittest.TestCase):
    def pair(self, **kw):
        sim = Simulation()
        a = FlowControlledStream(sim, b'abc', lambda w: b.receive(w), **kw)
        b = FlowControlledStream(sim, b'abc', lambda w: a.receive(w), **kw)
        return sim, a, b

    def test_credit_only_released_on_read(self):
        s, a, b = self.pair(capacity=2)
        a.send(b'a'); a.send(b'b')
        self.assertEqual((b.readable, b.buffered, a.peer_credit), (2, 2, 0))
        self.assertEqual(a.pending, {})
        with self.assertRaises(BufferError): a.send(b'c')
        self.assertEqual(a.endpoint._send, 2)
        self.assertEqual(b.read(), (b'a',))
        self.assertEqual(a.peer_credit, 1)
        a.send(b'c')
        self.assertEqual(b.read(9), (b'b', b'c'))
        self.assertEqual(a.peer_credit, 2)
        s.run(); self.assertEqual(s.pending, 0)

    def test_lost_initial_and_reopening_update(self):
        s = Simulation(); dropped = []; lose = [True]
        def back(w):
            if lose[0]:
                lose[0] = False; dropped.append(w)
            else:
                s.schedule(1, a.receive, w)
        a = FlowControlledStream(s, b'k', lambda w: s.schedule(1, b.receive, w), capacity=1)
        b = FlowControlledStream(s, b'k', back, capacity=1)
        with self.assertRaises(BufferError): a.send(b'a')
        s.run(); self.assertEqual(a.probes, 2)
        a.send(b'a'); s.run()
        self.assertEqual(a.peer_credit, 0)
        self.assertEqual(a.pending, {})
        lose[0] = True; self.assertEqual(b.read(), (b'a',))
        with self.assertRaises(BufferError): a.send(b'b')
        s.run(); self.assertEqual(a.peer_credit, 1)
        a.send(b'b'); s.run(); self.assertEqual(b.read(), (b'b',)); s.run()
        self.assertEqual(len(dropped), 2); self.assertEqual(s.pending, 0)

    def test_out_of_order_duplicate_and_over_credit(self):
        s = Simulation(); frames = []; updates = []
        b = FlowControlledStream(s, b'k', updates.append, capacity=2)
        sender = StreamEndpoint(b'k')
        frames = [sender.send(bytes([i])) for i in range(4)]
        b.receive(frames[1]); b.receive(frames[1]); b.receive(frames[2])
        self.assertEqual((b.buffered, b.readable), (1, 0))
        self.assertEqual(WindowUpdate.decode(updates[-1]), WindowUpdate(AckRanges(0, ((1,1),)), 2))
        b.receive(frames[0]); b.receive(frames[0]); b.receive(frames[3])
        self.assertEqual(b.buffered, 2)
        self.assertEqual(WindowUpdate.decode(updates[-1]), WindowUpdate(AckRanges(2), 2))
        self.assertEqual(b.read(2), (b'\x00', b'\x01'))
        b.receive(frames[2]); b.receive(frames[3]); self.assertEqual(b.read(2), (b'\x02', b'\x03'))

    def test_stale_and_future_updates(self):
        s, a, b = self.pair(capacity=2)
        a.request_window(); stale = WindowUpdate(AckRanges(0), 2).encode()
        a.send(b'a'); a.send(b'b'); b.read(2)
        a.receive(stale); self.assertEqual(a.peer_credit, 2)
        for update in (WindowUpdate(AckRanges(3), 4), WindowUpdate(AckRanges(0, ((2,2),)), 3)):
            with self.assertRaises(ValueError): a.receive(update.encode())
        self.assertEqual(a.peer_credit, 2)
        # A legacy ACK must not cancel a flow-controlled sender's timer.
        a.transmit = lambda w: None; a.send(b'c')
        with self.assertRaises(ValueError): a.receive(AckRanges(3).encode())
        self.assertIn(2, a.pending); a.close(); b.close(); self.assertEqual(s.pending, 0)

    def test_rollover_and_duplex(self):
        s, a, b = self.pair(capacity=2, initial_sequence=MOD-1)
        a.send(b'a'); a.send(b'b'); b.send(b'x')
        self.assertEqual(a.read(), (b'x',)); self.assertEqual(b.read(2), (b'a', b'b'))
        a.send(b'c'); self.assertEqual(b.read(), (b'c',)); s.run()
        self.assertEqual(a.pending, {}); self.assertEqual(s.pending, 0)
        self.assertEqual(a.endpoint._send, MOD+2)

    def test_probe_budget_and_close(self):
        s = Simulation(); attempts = []
        a = FlowControlledStream(s,b'k',lambda w: attempts.append((s.now,w)),probe_retries=2,initial=3)
        for _ in range(3):
            with self.assertRaises(BufferError): a.send(b'x')
        s.run(); self.assertEqual(attempts, [(0,PROBE),(3,PROBE),(9,PROBE)])
        self.assertFalse(a.failed); a.request_window(); self.assertEqual(s.pending, 1)
        a.close(); s.run(); self.assertEqual(s.pending,0)
        self.assertEqual(len(attempts),4)

    def test_codec_validation(self):
        for ack, edge in [(AckRanges(0),0),(AckRanges(7,((9,9),)),10),
                          (AckRanges.from_buffer(MOD-1,[MOD]),MOD+1)]:
            update = WindowUpdate(ack,edge)
            self.assertEqual(WindowUpdate.decode(update.encode()),update)
        for ack, edge in [(AckRanges(1),0),(AckRanges(0),257),(AckRanges(0,((1,1),)),1),(AckRanges(0),True)]:
            with self.assertRaises(ValueError): WindowUpdate(ack,edge)
        w=WindowUpdate(AckRanges(0),2).encode(); l,h,p,n=unwrap(w)
        for bad in (wrap(1,h,p),wrap(l,h,p,nested=True),wrap(l,h[:-1],p),wrap(l,h,p+b'x'),w[:-1]+bytes([w[-1]^1])):
            with self.assertRaises(ValueError): WindowUpdate.decode(bad)
        s,a,b=self.pair()
        with self.assertRaises(ValueError): a.receive(wrap(LAYER,b'\x04\x00',b'x'))
        self.assertEqual(a.probes,0)

    def test_absolute_exhaustion(self):
        s,a,b=self.pair(capacity=1, initial_sequence=MAX_ABSOLUTE-1)
        a.send(b'a'); self.assertEqual(b.read(),(b'a',))
        with self.assertRaises(OverflowError): a.send(b'b')
        self.assertEqual(s.pending,0)

    def test_seeded_loss_reordering_and_slow_consumer(self):
        for seed in range(8):
            rng=random.Random(seed); s=Simulation(); delivered=[]
            def link(target,w):
                if rng.random() < .12: return
                s.schedule(rng.randrange(1,5),target,w)
                if rng.random()<.2: s.schedule(rng.randrange(1,7),target,w)
            a=FlowControlledStream(s,b'k',lambda w:link(b.receive,w),window=8,capacity=3,retries=20,maximum=32)
            b=FlowControlledStream(s,b'k',lambda w:link(a.receive,w),window=8,capacity=3,retries=20,maximum=32)
            expected=[i.to_bytes(2,'big') for i in range(30)]; sent=0
            for tick in range(1,2000):
                if sent<len(expected):
                    try: a.send(expected[sent]); sent+=1
                    except BufferError: pass
                s.run(until=tick)
                self.assertLessEqual(b.buffered,3)
                if tick%7==0: delivered.extend(b.read())
                if delivered==expected: break
            self.assertEqual(delivered,expected,seed)
            s.run(); self.assertFalse(a.failed); self.assertEqual(a.pending,{})
            self.assertEqual(s.pending,0)

    def test_parameter_validation(self):
        s=Simulation()
        for kw in ({'capacity':0},{'capacity':3,'window':2},{'initial_sequence':True},{'probe_retries':-1}):
            with self.assertRaises(ValueError): FlowControlledStream(s,b'k',print,**kw)
        _,a,b=self.pair()
        for data in (b'',b'a'*1025,'bad'):
            with self.assertRaises(ValueError): a.send(data)
        self.assertEqual(a.probes,0)
        with self.assertRaises(ValueError): b.read(0)
