import unittest
from load_balancer import LoadBalancer
from replicated_queue import ReplicatedQueue, Unconfirmed


A, B, C, D = (bytes([i])*16 for i in range(4))


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.q = ReplicatedQueue()
        self.c = self.q.cluster
        self.assertTrue(self.c.elect(0))

    def isolate(self):
        for peer in (1, 2):
            self.c.set_link(0, peer, False)

    def test_fifo_and_empty(self):
        self.q.submit(0, A, 'a', b'first')
        self.q.submit(0, B, 'b', b'second')
        self.assertEqual(self.q.take(0, C, 0), ('a', b'first'))
        self.assertEqual(self.q.take(0, D, 0), ('b', b'second'))
        self.assertIsNone(self.q.take(0, b'e'*16, 0))
        for i in range(3):
            self.assertEqual(self.q.pending(i), (5, (0,)))

    def test_routing_binary(self):
        q = ReplicatedQueue(5, 7)
        q.cluster.elect(4)
        worker = LoadBalancer(7).handler('π')
        self.assertEqual(q.submit(4, A, 'π', b'\x00\xff'), worker)
        self.assertEqual(q.pending(3)[1][worker], 1)
        self.assertEqual(q.take(4, B, worker), ('π', b'\x00\xff'))

    def test_no_quorum_retry(self):
        self.isolate()
        for _ in range(3):
            with self.assertRaises(Unconfirmed):
                self.q.submit(0, A, 'x', b'1')
        self.assertEqual(self.q.pending(0), (0, (0,)))
        self.assertEqual(len(self.c.nodes[0].log), 1)
        with self.assertRaises(ValueError):
            self.q.take(0, A, 0)
        self.c.set_link(0, 1, True)
        self.assertEqual(self.q.submit(0, A, 'x', b'1'), 0)
        self.assertEqual(self.q.pending(1), (1, (1,)))

    def test_inherited_uncommitted_entry(self):
        self.isolate()
        with self.assertRaises(Unconfirmed):
            self.q.submit(0, A, 'x', b'1')
        self.c.set_link(0, 1, True)
        self.assertTrue(self.c.elect(0))
        self.q.submit(0, A, 'x', b'1')
        self.assertEqual(self.q.pending(1), (2, (1,)))

    def test_discard_minority_suffix(self):
        self.isolate()
        with self.assertRaises(Unconfirmed):
            self.q.submit(0, A, 'x', b'lost')
        self.assertTrue(self.c.elect(1))
        self.q.submit(1, B, 'y', b'kept')
        self.c.set_link(0, 1, True)
        self.q.sync(1)
        self.assertEqual(self.q.pending(0), (1, (1,)))
        self.assertEqual(self.q.take(1, C, 0), ('y', b'kept'))

    def test_lost_take_response(self):
        self.q.submit(0, A, 'a', b'1')
        self.q.submit(0, B, 'b', b'2')
        first = self.q.take(0, C, 0)
        self.c.set_online(0, False)
        self.assertTrue(self.c.elect(1))
        self.assertEqual(self.q.take(1, C, 0), first)
        self.assertEqual(self.q.take(1, D, 0), ('b', b'2'))
        self.assertEqual(self.q.pending(1), (4, (0,)))

    def test_empty_retry(self):
        self.assertIsNone(self.q.take(0, A, 0))
        self.q.submit(0, B, 'a', b'1')
        self.assertIsNone(self.q.take(0, A, 0))
        self.assertEqual(self.q.pending(2), (2, (1,)))

    def test_offline_catchup(self):
        self.c.set_online(2, False)
        self.q.submit(0, A, 'a', b'')
        with self.assertRaises(Unconfirmed):
            self.q.pending(2)
        self.c.set_online(2, True)
        with self.assertRaises(Unconfirmed):
            self.q.pending(2, minimum=1)
        self.q.sync(0)
        self.q.sync(0)
        self.assertEqual(self.q.pending(2, minimum=1), (1, (1,)))

    def test_rejected_before_append(self):
        for args in [(1,A,'x',b''), (0,A,'',b''), (0,b'bad','x',b''),
                     (0,A,'π',bytes(4076)), (0,A,'x','bad')]:
            with self.assertRaises(ValueError):
                self.q.submit(*args)
        for worker in (-1, True, 1):
            with self.assertRaises(ValueError):
                self.q.take(0, A, worker)
        self.assertEqual(self.c.nodes[0].log, [])
        self.q.submit(0, A, 'π', bytes(4075))
        with self.assertRaises(ValueError):
            self.q.take(0, A, 0)
        self.assertEqual(self.q.pending(0), (1, (1,)))
