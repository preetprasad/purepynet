"""Reproducible randomized retry scheduling for the medium-access simulators."""


class RandomBackoff:
    """Non-cryptographic seeded PRNG and capped exponential retry windows."""
    def __init__(self, seed, slot_ticks=1, jitter_ticks=0, exponent_cap=10, max_attempts=16):
        values = (seed, slot_ticks, jitter_ticks, exponent_cap, max_attempts)
        if any(type(v) is not int for v in values) or not 0 < seed < 2**32 or slot_ticks < 1 or not 0 <= jitter_ticks < 2**32 - 1 or not 0 <= exponent_cap <= 31 or max_attempts < 1:
            raise ValueError('invalid backoff configuration')
        self._state = seed
        self.slot_ticks = slot_ticks
        self.jitter_ticks = jitter_ticks
        self.exponent_cap = exponent_cap
        self.max_attempts = max_attempts

    def _word(self):
        x = self._state
        x ^= (x << 13) & 0xffffffff
        x ^= x >> 17
        x ^= (x << 5) & 0xffffffff
        self._state = x
        return x - 1

    def _below(self, bound):
        # xorshift32 visits every nonzero word; rejection avoids modulo bias.
        population = 2**32 - 1
        if bound == 1:
            return 0
        limit = population - population % bound
        while True:
            value = self._word()
            if value < limit:
                return value % bound

    def retry_tick(self, tick, collisions):
        if type(tick) is not int or tick < 0 or type(collisions) is not int or collisions < 1:
            raise ValueError('invalid retry request')
        if collisions >= self.max_attempts:
            return None
        slots = 2 ** min(collisions, self.exponent_cap)
        return tick + self._below(slots) * self.slot_ticks + self._below(self.jitter_ticks + 1)


if __name__ == '__main__':
    from csma_cd import CSMACD
    channel = CSMACD()
    channel.transmit('alice', b'a', 0)
    channel.transmit('bob', b'b', 0)
    channel.advance(1)
    policy = RandomBackoff(42, slot_ticks=2, jitter_ticks=1)
    for frame in channel.results():
        print(frame['sender'], 'retry at', policy.retry_tick(frame['end'], 1))
