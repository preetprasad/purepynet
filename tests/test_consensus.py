import unittest
from consensus import Cluster


class ConsensusTests(unittest.TestCase):
    def test_majority(self):
        c = Cluster(5)
        self.assertTrue(c.elect(0))
        self.assertEqual(c.append(0,b'a'),1)
        self.assertTrue(all(c.committed(i)==(b'a',) for i in range(5)))

    def test_minority(self):
        c = Cluster(5)
        for i in (2,3,4): c.set_online(i,False)
        self.assertFalse(c.elect(0))
        with self.assertRaises(ValueError): c.append(0,b'a')

    def test_partition_conflict(self):
        c = Cluster(5)
        c.elect(0)
        c.append(0,b'a')
        for a in (0,1):
            for b in (2,3,4): c.set_link(a,b,False)
        self.assertEqual(c.append(0,b'wrong'),1)
        self.assertTrue(c.elect(2))
        self.assertEqual(c.append(2,b'right'),2)
        for a in (0,1):
            for b in (2,3,4): c.set_link(a,b,True)
        c.replicate(2)
        self.assertEqual(c.nodes[0].role,'follower')
        self.assertTrue(all(c.committed(i)==(b'a',b'right') for i in range(5)))

    def test_stale_candidate(self):
        c = Cluster()
        c.elect(0)
        c.set_online(2,False)
        c.append(0,b'a')
        c.set_online(2,True)
        self.assertFalse(c.elect(2))
        self.assertTrue(c.elect(1))

    def test_old_term_commit(self):
        c = Cluster()
        c.elect(0)
        c.set_online(1,False); c.set_online(2,False)
        c.append(0,b'a')
        c.set_online(1,True); c.set_online(2,True)
        c.elect(0)
        self.assertEqual(c.replicate(0),0)
        self.assertEqual(c.append(0,b'b'),2)

    def test_higher_term_fences(self):
        c = Cluster()
        c.elect(0)
        c.set_link(0,1,False); c.set_link(0,2,False)
        c.elect(1)
        c.set_link(0,1,True)
        c.replicate(0)
        self.assertEqual(c.nodes[0].role,'follower')

    def test_recovery(self):
        c = Cluster()
        c.elect(0); c.append(0,b'a'); c.set_online(0,False)
        c.elect(1); c.append(1,b'b'); c.set_online(0,True)
        c.replicate(1)
        self.assertEqual(c.committed(0),(b'a',b'b'))

    def test_validation(self):
        with self.assertRaises(ValueError): Cluster(2)
        c=Cluster(); c.elect(0)
        with self.assertRaises(ValueError): c.append(0,'bad')
        with self.assertRaises(ValueError): c.elect(-1)
        with self.assertRaises(ValueError): c.append(0,b'x'*4097)
