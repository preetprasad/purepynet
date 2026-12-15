"""Opt-in physical-unit accounting for the existing AQM/DRR simulator."""
from dataclasses import dataclass
from math import isfinite
from active_queue import ActiveQueueLink


@dataclass(frozen=True)
class Calibration:
    tick_seconds: float
    idle_watts: float
    sleep_watts: float
    active_watts: float
    joules_per_byte: float
    wake_joules: float

    def __post_init__(self):
        for value in vars(self).values():
            if type(value) not in (int, float) or not isfinite(value) or value < 0:
                raise ValueError('calibration values must be finite nonnegative numbers')
        if self.tick_seconds == 0:
            raise ValueError('tick duration must be positive')


class CalibratedLink(ActiveQueueLink):
    def __init__(self, *, calibration, **options):
        if not isinstance(calibration, Calibration):
            raise TypeError('expected Calibration')
        super().__init__(**options)
        self.calibration = calibration
        self.state_ticks = dict(idle=0, sleep=0, active=0)
        self.wakes = 0

    def step(self):
        waking = self.state == 'sleep' and any(self._queues)
        result = super().step()
        self.wakes += int(waking)
        self.state_ticks[self.state] += 1
        return result

    def stats(self):
        c = self.calibration
        parts = {s: n * c.tick_seconds * getattr(c, s + '_watts')
                 for s, n in self.state_ticks.items()}
        parts.update(bytes=self.sent_bytes * c.joules_per_byte,
                     wake=self.wakes * c.wake_joules)
        total = sum(parts.values())
        return dict(super().stats(), energy_joules=total, energy_components_joules=parts,
                    elapsed_seconds=self.ticks * c.tick_seconds,
                    mean_power_watts=total / (self.ticks * c.tick_seconds) if self.ticks else None,
                    joules_per_delivered_byte=total / self.sent_bytes if self.sent_bytes else None,
                    sojourn_mean_seconds=tuple(x * c.tick_seconds if x is not None else None
                                               for x in super().stats()['sojourn_mean']))


def experiment():
    # Illustrative parameters, not measured hardware calibration.
    c = Calibration(.001, .5, .05, 1., .000001, .002)
    results = {}
    for idle in (2, 20):
        link = CalibratedLink(calibration=c, idle_ticks=idle)
        for tick in range(100):
            if tick % 10 == 0:
                link.enqueue(bytes(64))
            link.step()
        results[idle] = link.stats()
    return results


if __name__ == '__main__':
    for idle, stats in experiment().items():
        print(idle, stats)
