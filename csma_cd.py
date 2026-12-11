"""Discrete CSMA/CD with a finite carrier visibility window and jam interval."""
from aloha import PureAloha


class CSMACD(PureAloha):
    def __init__(self, propagation=1, jam=1):
        if any(type(x) is not int or x < 1 for x in (propagation, jam)):
            raise ValueError('positive integer propagation and jam required')
        super().__init__()
        self.propagation = propagation
        self.jam = jam

    def busy(self, tick):
        self.advance(tick)
        return any(f['collided'] or tick - f['start'] >= self.propagation
                   for f in self._active)

    def transmit(self, sender, payload, tick, duration=None):
        if duration is None:
            duration = 2 * self.propagation
        if type(sender) is not str or not sender or type(payload) is not bytes:
            raise ValueError('sender and bytes payload required')
        if type(duration) is not int or duration < 2 * self.propagation:
            raise ValueError('duration must cover the round-trip propagation window')
        if self.busy(tick):
            return None
        ident = super().transmit(sender, payload, tick, duration)
        if len(self._active) > 1:
            for frame in self._active:
                frame['end'] = tick + self.jam
        return ident

    def retry_tick(self, tick, collisions, draw):
        """Binary exponential backoff; draw is an injected integer slot choice."""
        if type(tick) is not int or tick < self.now:
            raise ValueError('invalid retry time')
        if type(collisions) is not int or not 1 <= collisions <= 16:
            raise ValueError('invalid collision count')
        if collisions == 16:
            return None
        if type(draw) is not int or not 0 <= draw < 2 ** min(collisions, 10):
            raise ValueError('invalid backoff slot')
        return tick + draw * 2 * self.propagation


if __name__ == '__main__':
    channel = CSMACD()
    channel.transmit('alice', b'a', 0, 8)
    channel.transmit('bob', b'b', 0, 8)
    channel.advance(1)
    for frame in channel.results():
        print(frame['sender'], 'collision' if frame['collided'] else 'delivered')
    channel.transmit('alice', b'a', channel.retry_tick(1, 1, 0))
    channel.advance(3)
    print(channel.results()[0]['sender'], 'delivered')
