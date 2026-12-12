import unittest
from server_replication import ReplicatedServer
from checkpoint import snapshot


class ReplicationTests(unittest.TestCase):
    def test_failover_fifo_and_health(self):
        c = ReplicatedServer(workers=4, timeout=3)
        w = c.submit('alice', b'\x00\xff')
        c.submit('alice', b'next')
        c.heartbeat('alice', 0)
        self.assertEqual(c.fail(0), 1)
        self.assertEqual(c.take(w), ('alice', b'\x00\xff'))
        self.assertEqual(c.advance(3), ('alice',))
        self.assertEqual(c.fail(1), 2)
        self.assertEqual(c.take(w), ('alice', b'next'))
        self.assertEqual(c.advance(4), ())
        self.assertEqual(c.state()[1].health('alice'), 'disconnected')

    def test_stale_recovery_and_total_outage(self):
        c = ReplicatedServer(2)
        c.fail(1)
        c.submit('a', b'x')
        c.fail(0)
        with self.assertRaises(RuntimeError): c.recover(1)
        with self.assertRaises(RuntimeError): c.submit('a', b'y')
        self.assertEqual(c.recover(0), 0)
        c.recover(1)
        self.assertEqual(snapshot(*c.state(0)), snapshot(*c.state(1)))
        c.fail(0)
        self.assertEqual(c.take(0), ('a', b'x'))

    def test_invalid_operation_atomicity(self):
        c = ReplicatedServer()
        before = snapshot(*c.state())
        for operation in (lambda: c.submit('a', 'bad'), lambda: c.advance(-1), lambda: c.take(9), lambda: c.fail(True)):
            with self.assertRaises(ValueError): operation()
        self.assertEqual(c.version, 0)
        self.assertEqual(snapshot(*c.state()), before)

    def test_independent_state_and_resync(self):
        c = ReplicatedServer()
        c.fail(2)
        c.submit('a', b'x')
        self.assertEqual(c.state(2)[0].pending(), (0,))
        c.recover(2)
        pool, monitor = c.state(2)
        pool.take(0)
        self.assertEqual(c.state(2)[0].pending(), (1,))
        self.assertEqual(snapshot(*c.state(0)), snapshot(*c.state(2)))
