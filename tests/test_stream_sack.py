import unittest
from custom_protocol import wrap, unwrap
from purepystream import LAYER, MAX_SEQ
from simulation import Simulation
from stream_timers import TimedStream
from stream_sack import AckRanges, SelectiveStream


class SackTests(unittest.TestCase):
    def test_codec_and_coalescing(self):
        a = AckRanges.from_buffer(0, [5, 2, 1, 2, 4, 7])
        self.assertEqual(a.ranges, ((1,2),(4,5),(7,7)))
        self.assertEqual(unwrap(a.encode())[1], b'\x02\x00'+bytes(8))
        self.assertEqual(AckRanges.decode(a.encode()), a)
        self.assertEqual([a.covers(i) for i in range(8)], [False,True,True,False,True,True,False,True])

    def test_bounds_and_terminal_frontier(self):
        a = AckRanges.from_buffer(0, range(1,256,2))
        self.assertEqual(len(a.ranges), 128)
        self.assertEqual(AckRanges.decode(a.encode()), a)
        end = AckRanges(MAX_SEQ+1)
        self.assertTrue(AckRanges.decode(end.encode()).covers(MAX_SEQ))
        for f, r in [(0,((0,1),)), (0,((1,1),(2,2))), (0,((3,4),(2,2))),
                     (0,((1,256),)), (0,((3,2),)), (-1,()), (MAX_SEQ+2,()), (True,()),
                     (MAX_SEQ,((MAX_SEQ+1,MAX_SEQ+1),))]:
            with self.subTest(f=f,r=r), self.assertRaises(ValueError): AckRanges(f,r)

    def test_malformed_wire(self):
        h = b'\x02\x00'+bytes(8)
        for wire in (wrap(LAYER,h,b'x'), wrap(LAYER,h,bytes(8*129)), wrap(LAYER,h,b'',nested=True),
                     wrap(1,h,b''), wrap(LAYER,h[:9],b''), wrap(LAYER,b'\x02\x01'+bytes(8),b''),
                     AckRanges(0).encode()[:-1]+b'\xff'):
            with self.assertRaises(ValueError): AckRanges.decode(wire)

    def test_lost_ack_and_missing_frame(self):
        s=Simulation(); txs=[]; delivered=[]; acks=[]
        def tx(w):
            q=int.from_bytes(unwrap(w)[1][2:],'big'); txs.append((s.now,q))
            if q or s.now: s.schedule(2,b.receive,w)
        def ack(w):
            acks.append(AckRanges.decode(w))
            if len(acks)>1: s.schedule(2,a.receive,w)
        a=SelectiveStream(s,b'k',tx,print); b=SelectiveStream(s,b'k',ack,delivered.append)
        for x in b'abc': a.send(bytes([x]))
        s.run()
        self.assertEqual(txs,[(0,0),(0,1),(0,2),(10,0)])
        self.assertEqual(acks,[AckRanges(0,((1,1),)),AckRanges(0,((1,2),)),AckRanges(3)])
        self.assertEqual(delivered,[b'a',b'b',b'c']); self.assertEqual(s.pending,0)
        self.assertEqual(a.endpoint.retransmit(),()); self.assertEqual(a.retransmissions,1)
        self.assertEqual(a.rto.srtt,4)

    def test_future_ack_atomic_and_duplicate(self):
        s=Simulation(); a=SelectiveStream(s,b'k',lambda w:None,print)
        for _ in range(3): a.send(b'x')
        state=dict(a.pending)
        for ack in (AckRanges(4),AckRanges(1,((2,3),))):
            with self.assertRaises(ValueError): a.receive(ack.encode())
            self.assertEqual(a.pending,state); self.assertEqual(s.pending,3)
        s.run(until=2); ack=AckRanges(1,((2,2),)).encode(); a.receive(ack)
        self.assertEqual(list(a.pending),[1]); self.assertEqual(s.pending,1)
        sample=a.rto.value; a.receive(ack); a.receive(AckRanges(0).encode())
        self.assertEqual(a.rto.value,sample); self.assertEqual(list(a.pending),[1])
        a.close(); self.assertEqual(s.pending,0)

    def test_send_window_gap(self):
        s=Simulation(); a=SelectiveStream(s,b'k',lambda w:None,print,window=4)
        for _ in range(4): a.send(b'x')
        a.receive(AckRanges(0,((1,3),)).encode())
        with self.assertRaises(BufferError): a.send(b'y')
        a.receive(AckRanges(4).encode()); self.assertEqual(a.send(b'y'),4)
        a.close()

    def test_legacy_ack_accepted(self):
        s=Simulation(); received=[]
        a=SelectiveStream(s,b'k',lambda w:s.schedule(1,b.receive,w),print)
        b=TimedStream(s,b'k',lambda w:s.schedule(1,a.receive,w),received.append)
        a.send(b'x'); s.run(); self.assertEqual(received,[b'x']); self.assertEqual(s.pending,0)

    def test_duplicate_data_and_outside_window(self):
        s=Simulation(); wires=[]; acks=[]; delivered=[]
        a=SelectiveStream(s,b'k',wires.append,print,window=4)
        b=SelectiveStream(s,b'k',acks.append,delivered.append,window=2)
        for x in b'abc': a.send(bytes([x]))
        b.receive(wires[2]); self.assertEqual(acks,[])
        b.receive(wires[1]); b.receive(wires[1]); b.receive(wires[0]); b.receive(wires[0])
        self.assertEqual([AckRanges.decode(w) for w in acks], [AckRanges(0,((1,1),))]*2+[AckRanges(2)]*2)
        self.assertEqual(delivered,[b'a',b'b']); a.close()

    def test_all_acks_lost_retry_exhaustion(self):
        s=Simulation(); a=SelectiveStream(s,b'k',lambda w:None,print,retries=1)
        a.send(b'x'); s.run(); self.assertTrue(a.failed); self.assertEqual(a.retransmissions,1)
        self.assertEqual(s.pending,0)

    def test_synchronous_ack_and_full_duplex(self):
        s=Simulation(); ra=[]; rb=[]
        a=SelectiveStream(s,b'k',lambda w:b.receive(w),ra.append)
        b=SelectiveStream(s,b'k',lambda w:a.receive(w),rb.append)
        a.send(b'a'); b.send(b'b'); s.run()
        self.assertEqual((ra,rb),([b'b'],[b'a'])); self.assertEqual(s.pending,0)
