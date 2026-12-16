import unittest
from energy_calibration import Calibration, CalibratedLink, experiment


class CalibrationTests(unittest.TestCase):
    def test_invalid(self):
        for x in (0, -1, float('nan'), float('inf'), True):
            with self.subTest(x=x), self.assertRaises(ValueError):
                Calibration(x, 1, 1, 1, 1, 1)

    def test_accounting(self):
        link = CalibratedLink(calibration=Calibration(.5, 2, 1, 4, .25, 3))
        self.assertIsNone(link.stats()['mean_power_watts'])
        link.step(); link.step()
        link.enqueue(b'ab')
        delivery = link.step_delivery()
        self.assertEqual(delivery.sojourn_ticks, 1)
        s = link.stats()
        self.assertEqual(s['energy_components_joules'], dict(idle=1, sleep=.5, active=2, bytes=.5, wake=3))
        self.assertEqual(s['energy_joules'], 7)
        self.assertEqual(s['sojourn_mean_seconds'][1], .5)
        self.assertEqual(s['joules_per_delivered_byte'], 3.5)

    def test_token_wait(self):
        link = CalibratedLink(calibration=Calibration(1, 1, 0, 2, 0, 0), rate=1, burst=4)
        link.enqueue(b'abcd'); link.enqueue(b'abcd')
        link.step(); link.step()
        self.assertEqual(link.state_ticks['idle'], 1)
        self.assertEqual(link.stats()['energy_joules'], 3)

    def test_experiment(self):
        r = experiment()
        self.assertEqual(r[2]['sent'], r[20]['sent'])
        self.assertEqual(r[2]['sojourn_mean_seconds'], r[20]['sojourn_mean_seconds'])
        self.assertLess(r[2]['energy_joules'], r[20]['energy_joules'])
