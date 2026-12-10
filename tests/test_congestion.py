import unittest
from congestion import Reno
from tcp import Connection

class CongestionTests(unittest.TestCase):
    def pair(self):
        r = Reno(4, 16)
        a = Connection('192.0.2.2','192.0.2.1',1234,80,congestion=r)
        b = Connection('192.0.2.1','192.0.2.2',80,1234,passive=True)
        b.receive(a.receive(b.receive(a.connect())))
        return a,b,r

    def test_slow_start_and_limit(self):
        a,b,r = self.pair()
        with self.assertRaises(ValueError): a.send_data(b'12345')
        p = a.send_data(b'abcd')
        with self.assertRaises(ValueError): a.send_data(b'x')
        a.receive(b.receive(p))
        self.assertEqual(r.cwnd,8)
        self.assertEqual(a.available_window,8)

    def test_fast_retransmit(self):
        a,b,r = self.pair()
        r.cwnd = 16
        lost = a.send_data(b'abcd')
        later = [a.send_data(x) for x in (b'efgh',b'ijkl',b'mnop')]
        for p in later[:2]: self.assertIsNone(a.receive(b.receive(p)))
        retry = a.receive(b.receive(later[2]))
        self.assertEqual(retry,lost)
        self.assertTrue(r.recovery)
        a.receive(b.receive(retry))
        self.assertFalse(r.recovery)
        self.assertEqual(r.cwnd,8)
        for p in a.retransmit(): a.receive(b.receive(p))
        self.assertEqual(b.read(),b'abcdefghijklmnop')
        self.assertEqual(a.in_flight,0)

    def test_timeout(self):
        a,b,r = self.pair()
        r.cwnd=16
        p=a.send_data(b'abcd')
        self.assertEqual(a.congestion_timeout(),p)
        self.assertEqual(r.cwnd,4)
        a.receive(b.receive(p))
        self.assertEqual(a.in_flight,0)

    def test_additive_increase(self):
        r=Reno(4,8); r.cwnd=8
        r.acknowledged(4); self.assertEqual(r.cwnd,10)
        r.acknowledged(4); self.assertEqual(r.cwnd,11)

    def test_duplicate_without_flight(self):
        r=Reno(4,8)
        for _ in range(5): self.assertFalse(r.duplicate(0))
        self.assertEqual(r.duplicates,0)

    def test_invalid_configuration(self):
        for args in [(0,8),(4,7),(True,8)]:
            with self.assertRaises(ValueError): Reno(*args)
