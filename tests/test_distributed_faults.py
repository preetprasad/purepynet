import unittest

from distributed_faults import matrix, scenario
from replicated_queue import ReplicatedQueue, Unconfirmed


class FaultTests(unittest.TestCase):
    def test_matrix_and_replay(self):
        cases = matrix()
        self.assertEqual(cases, matrix())
        self.assertEqual(len(cases), 45)
        self.assertEqual(len({(r['topology'], r['restart'], r['delivery'])
                              for r in cases}), 45)

    def test_minority_no_ack(self):
        events = scenario('isolated', 'none', 'normal')['events']
        self.assertIn((2, 'unconfirmed'), events)
        self.assertIn((6, 'retry_confirmed'), events)

    def test_partial_quorum(self):
        events = scenario('partial', 'follower', 'normal')['events']
        self.assertIn((2, 'original_reply'), events)

    def test_request_loss(self):
        events = scenario('connected', 'leader', 'lost_request')['events']
        self.assertIn((2, 'request_dropped'), events)
        self.assertNotIn((2, 'original_reply'), events)

    def test_response_loss(self):
        events = scenario('partial', 'leader', 'lost_reply')['events']
        self.assertIn((2, 'reply_dropped'), events)
        self.assertIn((6, 'retry_confirmed'), events)

    def test_response_after_retry(self):
        events = scenario('connected', 'none', 'late_reply')['events']
        self.assertLess(events.index((6, 'retry_confirmed')),
                        events.index((10, 'original_reply')))

    def test_request_after_healing(self):
        events = scenario('isolated', 'leader', 'late_request')['events']
        self.assertIn((10, 'stale_destination'), events)

    def test_restart_replays_results(self):
        q = ReplicatedQueue()
        c = q.cluster
        c.elect(0)
        q.submit(0, b'a'*16, 'a', b'job')
        expected = q.take(0, b'b'*16, 0)
        c.set_online(0, False)
        q.restart(0)
        self.assertTrue(c.elect(0))
        self.assertEqual(q.take(0, b'b'*16, 0), expected)
        self.assertEqual(q.pending(0), (2, (0,)))

    def test_restart_excludes_uncommitted_suffix(self):
        q = ReplicatedQueue()
        c = q.cluster
        c.elect(0)
        for peer in (1, 2):
            c.set_link(0, peer, False)
        with self.assertRaises(Unconfirmed):
            q.submit(0, b'a'*16, 'a', b'job')
        c.set_online(0, False)
        q.restart(0)
        self.assertEqual(q.pending(0), (0, (0,)))

    def test_validation(self):
        q = ReplicatedQueue()
        for member in (True, -1, 0, 3):
            with self.assertRaises(ValueError):
                q.restart(member)
        with self.assertRaises(ValueError):
            scenario('partial', 'none', 'unknown')
