"""Ideal, non-persistent carrier sensing on a discrete shared medium."""
from aloha import PureAloha


class CSMA(PureAloha):
    """Reject busy-channel attempts; callers choose when to retry."""

    def busy(self, tick):
        """Observe the medium at tick, advancing the simulation clock."""
        self.advance(tick)
        return bool(self._active)

    def transmit(self, sender, payload, tick, duration=1):
        """Return a transmission ID, or None if the medium is occupied."""
        if type(sender) is not str or not sender or type(payload) is not bytes:
            raise ValueError('sender and bytes payload required')
        if type(duration) is not int or duration <= 0:
            raise ValueError('duration must be a positive integer')
        if self.busy(tick):
            return None
        return super().transmit(sender, payload, tick, duration)


if __name__ == '__main__':
    channel = CSMA()
    channel.transmit('alice', b'hello', 0, 3)
    if channel.transmit('bob', b'world', 1) is None:
        print('bob deferred')
    channel.transmit('bob', b'world', 3)
    channel.advance(4)
    for frame in channel.results():
        print(frame['sender'], 'collision' if frame['collided'] else 'delivered')
