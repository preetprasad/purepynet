import unittest
from energy_qos import EnergyLink
from anomaly_detection import TrafficMonitor
from fault_injection import FaultInjector


class EnergyQoSTests(unittest.TestCase):
    def test_weighted_fairness(self):
        link = EnergyLink()
        for p in range(3):
            for i in range(7):
                self.assertTrue(link.enqueue(bytes([i]), p))
        self.assertEqual([link.step()[0] for _ in range(7)], [0,0,0,0,1,1,2])
        self.assertEqual(link.step(), (0,b'\x04'))

    def test_energy(self):
        link = EnergyLink()
        link.step(); link.step(); link.step()
        self.assertEqual(link.stats()['energy'], 4)
        self.assertEqual(link.state, 'sleep')
        link.enqueue(b'abc')
        self.assertEqual(link.step(), (1,b'abc'))
        self.assertEqual(link.energy, 16)
        self.assertEqual(link.state, 'active')

    def test_flow_control(self):
        link = EnergyLink(rate=2, burst=6)
        link.enqueue(b'123456'); link.enqueue(b'abcdef')
        self.assertEqual(link.step(), (1,b'123456'))
        self.assertIsNone(link.step()); self.assertIsNone(link.step())
        self.assertEqual(link.step(), (1,b'abcdef'))
        self.assertEqual(link.sent_bytes, 12)

    def test_capacity(self):
        link = EnergyLink(capacity=1)
        self.assertTrue(link.enqueue(b'a',2))
        self.assertFalse(link.enqueue(b'b',0))
        self.assertEqual(link.dropped,1)
        self.assertEqual(link.step(),(2,b'a'))

    def test_invalid_atomic(self):
        link = EnergyLink(burst=2)
        before = link.stats()
        for payload,p in [(b'',0),(b'abc',0),(b'a',True),('a',1),(b'a',3)]:
            with self.assertRaises(ValueError): link.enqueue(payload,p)
        self.assertEqual(link.stats(),before)
        with self.assertRaises(ValueError): EnergyLink(rate=0)

    def test_large_packet_not_starved(self):
        link = EnergyLink(rate=1,burst=4)
        link.enqueue(b'1234',0); link.step()
        link.enqueue(b'5678',0); link.enqueue(b'x',2)
        for _ in range(3): self.assertIsNone(link.step())
        self.assertEqual(link.step(),(0,b'5678'))
        self.assertEqual(link.step(),(2,b'x'))

    def test_integration(self):
        link = EnergyLink()
        monitor = TrafficMonitor()
        faults = FaultInjector(42,drop=1000000)
        link.enqueue(b'packet',0)
        _, payload = link.step()
        outcome, result = faults.deliver('client',payload)
        monitor.observe('client',payload,error=outcome!='delivered')
        self.assertIsNone(result)
        self.assertEqual(monitor.tick()['metrics']['errors'],1)
        self.assertEqual(link.sent_bytes,6)
