"""Slotted ALOHA: fixed-length frames aligned to a shared slot clock."""
from aloha import PureAloha


class SlottedAloha(PureAloha):
    """One frame per slot; callers schedule attempts at slot boundaries."""

    def __init__(self, slot_ticks=1):
        if type(slot_ticks) is not int or slot_ticks <= 0:
            raise ValueError('slot_ticks must be a positive integer')
        super().__init__()
        self._slot_ticks = slot_ticks

    @property
    def slot_ticks(self):
        return self._slot_ticks

    def next_slot(self, tick):
        """Return the first slot boundary at or after a valid future tick."""
        if type(tick) is not int or tick < self.now:
            raise ValueError('time must be a nondecreasing integer')
        return ((tick + self.slot_ticks - 1) // self.slot_ticks) * self.slot_ticks

    def transmit(self, sender, payload, tick, duration=None):
        """Attempt a full-slot transmission; reject unaligned attempts."""
        if self.next_slot(tick) != tick:
            raise ValueError('transmission must start at a slot boundary')
        if duration is not None and (type(duration) is not int or duration != self.slot_ticks):
            raise ValueError('duration must equal one slot')
        return super().transmit(sender, payload, tick, self.slot_ticks)


if __name__ == '__main__':
    channel = SlottedAloha(4)
    channel.transmit('alice', b'hello', 0)
    channel.transmit('bob', b'world', 0)
    channel.transmit('carol', b'ok', channel.next_slot(3))
    channel.advance(8)
    for frame in channel.results():
        print(frame['sender'], 'collision' if frame['collided'] else 'delivered')
