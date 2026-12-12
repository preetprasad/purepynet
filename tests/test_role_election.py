import unittest
from role_election import RoleElection


class RoleElectionTests(unittest.TestCase):
    def test_staggered_election_and_backup(self):
        r = RoleElection(5)
        self.assertEqual(set(r.step(4).values()), {'follower'})
        self.assertEqual(r.step(), {0:'leader',1:'backup',2:'follower',3:'follower',4:'follower'})
        self.assertEqual(r.cluster.nodes[1].role, 'follower')
        with self.assertRaises(ValueError): r.append(1,b'no')

    def test_heartbeats_prevent_election(self):
        r = RoleElection()
        r.step(100)
        self.assertEqual(r.roles(), {0:'leader',1:'backup',2:'follower'})
        self.assertEqual([n.term for n in r.cluster.nodes], [1,1,1])

    def test_failover_and_recovery(self):
        r = RoleElection(5)
        r.step(5); self.assertEqual(r.append(0,b'a'),1)
        r.set_online(0,False)
        self.assertEqual(r.step(6)[1],'leader')
        self.assertEqual(r.append(1,b'b'),2)
        r.set_online(0,True); r.step(2)
        self.assertEqual(r.committed(0),(b'a',b'b'))
        self.assertEqual(r.roles()[0],'backup')

    def test_minority_fenced_before_write(self):
        r = RoleElection(5); r.step(5); r.append(0,b'a')
        for a in (0,1):
            for b in (2,3,4): r.set_link(a,b,False)
        with self.assertRaises(ValueError): r.append(0,b'wrong')
        self.assertEqual(r.cluster.nodes[0].log,[(1,b'a')])
        r.step(7)
        self.assertEqual(r.roles()[2],'leader')
        self.assertEqual(r.append(2,b'right'),2)
        for a in (0,1):
            for b in (2,3,4): r.set_link(a,b,True)
        r.step(2)
        self.assertTrue(all(r.committed(i)==(b'a',b'right') for i in range(5)))

    def test_no_quorum_no_term_inflation(self):
        r = RoleElection()
        r.set_online(1,False); r.set_online(2,False); r.step(100)
        self.assertEqual(r.cluster.nodes[0].term,0)
        self.assertNotIn('leader',r.roles().values())
        r.set_online(1,True); r.step(10)
        self.assertIn('leader',r.roles().values())

    def test_higher_term_fencing(self):
        r = RoleElection(5); r.step(5)
        # Deliberate injection of a higher term, before next heartbeat.
        r.cluster.nodes[3].observe(4)
        with self.assertRaises(ValueError): r.append(0,b'no')
        self.assertEqual(r.cluster.nodes[0].term,4)
        self.assertEqual(r.cluster.nodes[0].log,[])
        self.assertEqual(r.roles()[0],'follower')

    def test_lost_quorum_demotes_on_heartbeat(self):
        r = RoleElection(); r.step(5)
        r.set_online(1,False); r.set_online(2,False)
        r.step(2)
        self.assertEqual(r.roles()[0],'follower')

    def test_backup_reassigned(self):
        r = RoleElection(5); r.step(5); r.set_online(1,False)
        self.assertNotIn('backup',r.roles().values())
        r.step(2); self.assertEqual(r.roles()[2],'backup')

    def test_deterministic_batch_equivalence(self):
        a=RoleElection(5); b=RoleElection(5)
        a.step(32)
        for _ in range(32): b.step()
        self.assertEqual(a.roles(),b.roles())
        self.assertEqual(a._deadline,b._deadline)
        self.assertEqual([n.term for n in a.cluster.nodes], [n.term for n in b.cluster.nodes])

    def test_validation(self):
        for args in ({'timeout':2,'heartbeat':2},{'heartbeat':0},{'timeout':True}):
            with self.assertRaises(ValueError): RoleElection(**args)
        r=RoleElection()
        for ticks in (0,True,100001):
            with self.assertRaises(ValueError): r.step(ticks)
        with self.assertRaises(ValueError): r.set_online(0,1)
        with self.assertRaises(ValueError): r.set_link(0,1,1)
        self.assertEqual(r.now,0)
