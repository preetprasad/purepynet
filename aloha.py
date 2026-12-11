"""Pure ALOHA discrete-time simulation with half-open transmission intervals."""

class PureAloha:
    def __init__(self):
        self._active = []
        self._finished = []
        self.now = 0
        self._next = 0

    def advance(self, tick):
        """Complete transmissions ending at or before tick."""
        if type(tick) is not int or tick < self.now:
            raise ValueError('time must be a nondecreasing integer')
        self.now = tick
        remaining = []
        for frame in self._active:
            if frame['end'] <= tick:
                self._finished.append(frame)
            else:
                remaining.append(frame)
        self._active = remaining

    def transmit(self, sender, payload, tick, duration=1):
        """Start immediately, even when the channel is busy."""
        if type(sender) is not str or not sender or type(payload) is not bytes:
            raise ValueError('sender and bytes payload required')
        if type(duration) is not int or duration <= 0:
            raise ValueError('duration must be a positive integer')
        self.advance(tick)
        frame = dict(id=self._next, sender=sender, payload=payload,
                     start=tick, end=tick + duration, collided=bool(self._active))
        self._next += 1
        for other in self._active:
            other['collided'] = True
        self._active.append(frame)
        return frame['id']

    def results(self):
        """Drain completed outcomes in completion-time order."""
        result = sorted(self._finished, key=lambda f: (f['end'], f['id']))
        self._finished = []
        return result


if __name__ == '__main__':
    channel = PureAloha()
    channel.transmit('alice', b'hello', 0, 3)
    channel.transmit('bob', b'world', 2, 3)
    channel.transmit('carol', b'ok', 5, 1)
    channel.advance(6)
    for frame in channel.results():
        print(frame['sender'], 'collision' if frame['collided'] else 'delivered')
