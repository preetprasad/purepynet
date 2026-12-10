"""Deterministic, byte-counted Reno-style congestion controller."""
class Reno:
    def __init__(self, mss=1460, ssthresh=65535):
        if type(mss) is not int or not 1 <= mss <= 65535 or type(ssthresh) is not int or ssthresh < 2*mss:
            raise ValueError('invalid Reno configuration')
        self.mss, self.ssthresh = mss, ssthresh
        self.cwnd = mss
        self.duplicates = self.credit = 0
        self.recovery = False

    def acknowledged(self, count):
        self.duplicates = 0
        if self.recovery:
            self.cwnd = self.ssthresh
            self.recovery = False
            self.credit = 0
        elif self.cwnd < self.ssthresh:
            self.cwnd += min(count, self.mss)
        else:
            self.credit += count * self.mss
            increase, self.credit = divmod(self.credit, self.cwnd)
            self.cwnd += increase

    def duplicate(self, flight):
        if not flight:
            return False
        self.duplicates += 1
        if self.recovery:
            self.cwnd += self.mss
        elif self.duplicates == 3:
            self.ssthresh = max(2*self.mss, flight//2)
            self.cwnd = self.ssthresh + 3*self.mss
            self.credit = 0
            self.recovery = True
            return True
        return False

    def timeout(self, flight):
        self.ssthresh = max(2*self.mss, flight//2)
        self.cwnd = self.mss
        self.duplicates = self.credit = 0
        self.recovery = False
