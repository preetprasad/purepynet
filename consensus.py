"""Tier 12.2: deterministic, fixed-membership Raft-inspired consensus."""


class Node:
    def __init__(self):
        self.term = 0
        self.vote = None
        self.role = 'follower'
        self.log = []
        self.commit = 0

    def observe(self, term):
        if term > self.term:
            self.term, self.vote, self.role = term, None, 'follower'

    def freshness(self):
        return (self.log[-1][0] if self.log else 0, len(self.log))


class Cluster:
    """Explicit elections and replication rounds; crash recovery retains state."""
    def __init__(self, size=3):
        if type(size) is not int or not 3 <= size <= 31:
            raise ValueError('size must be 3..31')
        self.nodes = [Node() for _ in range(size)]
        self.online = set(range(size))
        self.blocked = set()
        self.majority = size // 2 + 1

    def _node(self, i):
        if type(i) is not int or not 0 <= i < len(self.nodes):
            raise ValueError('invalid node')
        return self.nodes[i]

    def set_online(self, i, online):
        n = self._node(i)
        if online:
            self.online.add(i)
        else:
            self.online.discard(i)
            n.role = 'follower'

    def set_link(self, a, b, online):
        self._node(a)
        self._node(b)
        edge = (min(a, b), max(a, b))
        if online:
            self.blocked.discard(edge)
        else:
            self.blocked.add(edge)

    def _reachable(self, a, b):
        return a in self.online and b in self.online and (min(a,b), max(a,b)) not in self.blocked

    def elect(self, i):
        n = self._node(i)
        if i not in self.online:
            return False
        n.term += 1
        n.vote, n.role = i, 'candidate'
        votes = 1
        for j, peer in enumerate(self.nodes):
            if j == i or not self._reachable(i, j):
                continue
            peer.observe(n.term)
            if peer.term > n.term:
                n.observe(peer.term)
                return False
            if peer.vote in (None, i) and n.freshness() >= peer.freshness():
                peer.vote = i
                votes += 1
        if votes >= self.majority:
            n.role = 'leader'
            return True
        return False

    def _leader(self, i):
        n = self._node(i)
        if i not in self.online or n.role != 'leader':
            raise ValueError('not an online leader')
        return n

    def append(self, i, value):
        n = self._leader(i)
        if not isinstance(value, bytes) or len(value) > 4096 or len(n.log) >= 4096:
            raise ValueError('invalid entry or full log')
        n.log.append((n.term, value))
        return self.replicate(i)

    def replicate(self, i):
        n = self._leader(i)
        matched = [n]
        for j, peer in enumerate(self.nodes):
            if j == i or not self._reachable(i, j):
                continue
            if peer.term > n.term:
                n.observe(peer.term)
                return n.commit
            peer.observe(n.term)
            peer.role = 'follower'
            # Whole-log transfer is equivalent to retrying from the common
            # prefix, but must never overwrite a committed prefix.
            if peer.log[:peer.commit] != n.log[:peer.commit]:
                raise RuntimeError('committed prefix conflict')
            peer.log = n.log.copy()
            matched.append(peer)
        if len(matched) >= self.majority and n.log and n.log[-1][0] == n.term:
            n.commit = len(n.log)
        for peer in matched:
            peer.commit = max(peer.commit, n.commit)
        return n.commit

    def committed(self, i):
        n = self._node(i)
        return tuple(value for _, value in n.log[:n.commit])


if __name__ == '__main__':
    c = Cluster(5)
    assert c.elect(0)
    print('commit', c.append(0, b'first'))
    c.set_online(0, False)
    assert c.elect(1)
    print('commit after failover', c.append(1, b'second'))
    c.set_online(0, True)
    c.replicate(1)
    print('recovered', c.committed(0))
