import unittest
from stream_sequence import MOD, HALF, unwrap_sequence
from purepystream import StreamEndpoint
from stream_sack import SelectiveStream, AckRanges
from stream_timers import TimedStream
from simulation import Simulation

class RolloverTests(unittest.TestCase):
    def test_serial(self):
        self.assertEqual(unwrap_sequence(0, MOD-1), MOD)
        self.assertEqual(unwrap_sequence(MOD-1, MOD), MOD-1)
        with self.assertRaises(ValueError): unwrap_sequence(HALF, 0)

    def test_endpoint(self):
        a,b = StreamEndpoint(b'abc'),StreamEndpoint(b'abc')
        a._send = b._receive = MOD-1
        x,y = a.send(b'x'),a.send(b'y'*100)
        chunks,ack = b.receive(y); self.assertEqual(chunks,()); a.receive(ack)
        chunks,ack = b.receive(x); self.assertEqual(chunks,(b'x',b'y'*100)); a.receive(ack)
        self.assertEqual(a.retransmit(),())
        self.assertEqual(b.receive(x)[0],())

    def test_extended_codec(self):
        ack = AckRanges.from_buffer(MOD-1,[MOD,MOD+1])
        self.assertEqual(AckRanges.decode(ack.encode()),ack)
        self.assertTrue(ack.covers(MOD+1))
        self.assertFalse(ack.covers(MOD-1))

    def test_timer_and_selective_loss(self):
        for cls in (TimedStream,SelectiveStream):
            with self.subTest(cls=cls):
                s=Simulation(); delivered=[]
                def tx(w):
                    if s.now or w != first[0]: s.schedule(1,b.receive,w)
                first=[]
                a=cls(s,b'abc',lambda w:first.append(w),print)
                b=cls(s,b'abc',lambda w:s.schedule(1,a.receive,w),delivered.append)
                a.endpoint._send=b.endpoint._receive=MOD-1
                a.send(b'x'); a.transmit=tx; a.send(b'y'); s.run()
                self.assertEqual(delivered,[b'x',b'y']); self.assertEqual(a.retransmissions,1)
                self.assertEqual(s.pending,0); self.assertEqual(a.pending,{})
