"""Slotted p-persistent CSMA with simultaneous idle-slot decisions."""
from aloha import PureAloha


class PPersistentCSMA(PureAloha):
    """Batch contenders per slot; caller supplies independent draws in [0, 1)."""

    def __init__(self, p=0.5, slot_ticks=1):
        if type(p) not in (int, float) or not 0 <= p <= 1:
            raise ValueError('p must be in [0, 1]')
        if type(slot_ticks) is not int or slot_ticks <= 0:
            raise ValueError('slot_ticks must be positive')
        super().__init__()
        self.p = p
        self.slot_ticks = slot_ticks
        self._last_slot = -1

    def contend(self, tick, contenders):
        """Resolve one slot of (sender, payload, duration, draw) attempts.

        Return sender -> transmission ID or None (deferred). Retry deferred
        frames in a later slot with a fresh draw. Durations are integer ticks.
        """
        if (type(tick) is not int or tick < self.now or
                tick % self.slot_ticks or tick <= self._last_slot):
            raise ValueError('expected a new aligned slot')
        entries = list(contenders)
        seen = set()
        for sender, payload, duration, draw in entries:
            if type(sender) is not str or not sender or sender in seen:
                raise ValueError('unique nonempty sender required')
            if type(payload) is not bytes or type(duration) is not int or duration <= 0:
                raise ValueError('bytes payload and positive duration required')
            if type(draw) not in (int, float) or not 0 <= draw < 1:
                raise ValueError('draw must be in [0, 1)')
            seen.add(sender)
        self.advance(tick)
        self._last_slot = tick
        idle = not self._active
        return {sender: super(PPersistentCSMA, self).transmit(sender, payload, tick, duration)
                if idle and draw < self.p else None
                for sender, payload, duration, draw in entries}

    def transmit(self, sender, payload, tick, duration=1, *, draw):
        """Single contender convenience API; use contend for simultaneous stations."""
        return self.contend(tick, [(sender, payload, duration, draw)])[sender]


if __name__ == '__main__':
    channel = PPersistentCSMA()
    print(channel.contend(0, [('alice', b'a', 2, .1), ('bob', b'b', 2, .2), ('carol', b'c', 1, .9)]))
    channel.contend(2, [('carol', b'c', 1, .1)])
    channel.advance(3)
    for frame in channel.results():
        print(frame['sender'], 'collision' if frame['collided'] else 'delivered')
