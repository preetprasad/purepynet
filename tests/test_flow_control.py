import unittest
from tcp import Connection
from congestion import Reno

class FlowTests(unittest.TestCase):
    def peers(self, capacity=4, congestion=None, isn=100):
        a=Connection('192.0.2.2','192.0.2.1',1234,80,isn,flow_control=True,congestion=congestion)
        b=Connection('192.0.2.1','192.0.2.2',80,1234,200,passive=True,flow_control=True,receive_capacity=capacity)
        b.receive(a.receive(b.receive(a.connect())))
        return a,b

    def test_zero_and_reopen(self):
        a,b=self.peers()
        self.assertEqual(a.available_window,4)
        a.receive(b.receive(a.send_data(b'abcd')))
        self.assertEqual(a.available_window,0)
        with self.assertRaises(ValueError): a.send_data(b'x')
        self.assertEqual(b.read(),b'abcd')
        a.receive(b.window_update())
        self.assertEqual(a.available_window,4)
        a.receive(b.receive(a.send_data(b'xy')))
        self.assertEqual(b.read(),b'xy')

    def test_inflight(self):
        a,b=self.peers()
        p=a.send_data(b'ab'); q=a.send_data(b'cd')
        self.assertEqual(a.available_window,0)
        a.receive(b.receive(p)); self.assertEqual(a.available_window,0)
        a.receive(b.receive(q)); self.assertEqual(a.peer_window,0)

    def test_stale_ack(self):
        a,b=self.peers()
        old=b.window_update()
        a.receive(b.receive(a.send_data(b'abcd')))
        a.receive(old)
        self.assertEqual(a.peer_window,0)

    def test_wrap(self):
        a,b=self.peers(isn=0xfffffffd)
        a.receive(b.receive(a.send_data(b'abcd')))
        self.assertEqual(a.snd_una,2)
        b.read(); a.receive(b.window_update())
        self.assertEqual(a.available_window,4)

    def test_congestion_limit(self):
        a,b=self.peers(capacity=8,congestion=Reno(mss=2,ssthresh=8))
        self.assertEqual(a.available_window,2)
        a.receive(b.receive(a.send_data(b'ab')))
        self.assertEqual(a.available_window,4)

    def test_repeat_update(self):
        a,b=self.peers()
        a.receive(b.receive(a.send_data(b'abcd')))
        b.read(); b.window_update() # lost update
        a.receive(b.window_update())
        self.assertEqual(a.available_window,4)
