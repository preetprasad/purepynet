import unittest
from simulation import Simulation
from role_election import RoleElection


class SimulationTests(unittest.TestCase):
    def test_order(self):
        s = Simulation(); out = []
        for i in (9, 3, 7, 3, 0, 2, 8, 1):
            s.schedule(i, out.append, i)
        self.assertEqual(s.run(), 8)
        self.assertEqual(out, [0, 1, 2, 3, 3, 7, 8, 9])
        self.assertEqual(s.now, 9)

    def test_fifo_nested(self):
        s = Simulation(); out = []
        def first():
            out.append(1); s.schedule(0, out.append, 3)
        s.schedule(2, first); s.schedule(2, out.append, 2)
        s.run(); self.assertEqual(out, [1, 2, 3])

    def test_cancel(self):
        s = Simulation(); out = []
        a = s.schedule(8, out.append, 8)
        s.schedule(2, out.append, 2)
        self.assertTrue(s.cancel(a)); self.assertFalse(s.cancel(a))
        self.assertEqual(s.pending, 1); s.run()
        self.assertEqual((out, s.now, s.pending), ([2], 2, 0))

    def test_horizon(self):
        s = Simulation(); out = []
        s.schedule(5, out.append, 5); s.schedule(6, out.append, 6)
        self.assertEqual(s.run(5), 1); self.assertEqual(s.now, 5)
        self.assertEqual(s.run(10), 1); self.assertEqual(s.now, 10)
        self.assertEqual(out, [5, 6])

    def test_budget(self):
        s = Simulation()
        def repeat(): s.schedule(0, repeat)
        s.schedule(1, repeat)
        self.assertEqual(s.run(10, 7), 7)
        self.assertEqual((s.now, s.pending), (1, 1))

    def test_validation(self):
        s = Simulation(); s.run(4)
        for bad in (-1, True, 1.5):
            with self.assertRaises(ValueError): s.schedule(bad, lambda: None)
        with self.assertRaises(ValueError): s.run(3)
        with self.assertRaises(TypeError): s.schedule(0, None)

    def test_exception_resume(self):
        s = Simulation(); out = []
        def fail(): raise LookupError('failure')
        s.schedule(2, fail); s.schedule(3, out.append, 3)
        with self.assertRaises(LookupError): s.run(10)
        self.assertEqual(s.now, 2); s.run()
        self.assertEqual(out, [3])

    def test_reentrant(self):
        s = Simulation(); s.schedule(0, s.run)
        with self.assertRaises(RuntimeError): s.run()
        self.assertEqual(s.run(), 0)

    def test_consensus_integration(self):
        s = Simulation(); c = RoleElection(size=5)
        for t in range(1, 14): s.schedule(t, c.step, 1)
        s.schedule(6, c.set_online, 0, False)
        s.run(5); self.assertEqual(c.roles()[0], 'leader')
        c.append(0, b'first'); s.run(13)
        self.assertEqual(c.roles()[1], 'leader')
        self.assertEqual(c.committed(1), (b'first',))
