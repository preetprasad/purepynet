"""Tier 12.3: deterministic automatic role election over the consensus model."""
from consensus import Cluster


class RoleElection:
    """Single-threaded, logical-clock coordinator; use this API for fenced writes."""
    def __init__(self, size=3, timeout=5, heartbeat=2):
        if (type(timeout) is not int or type(heartbeat) is not int
                or not 1 <= heartbeat < timeout <= 4096):
            raise ValueError('require 1 <= heartbeat < timeout <= 4096')
        self.cluster = Cluster(size)
        self.timeout, self.heartbeat = timeout, heartbeat
        self.now = 0
        self._deadline = [timeout + i for i in range(size)]
        self._next_beat = [0] * size
        self._backup = {}

    def _reset(self, i):
        self._deadline[i] = self.now + self.timeout + i

    def _contacts(self, i):
        # Direct synchronous RPC reachability, not transitive connectivity.
        return [j for j in range(len(self.cluster.nodes))
                if j != i and self.cluster._reachable(i, j)]

    def _demote(self, i, term=None):
        n = self.cluster.nodes[i]
        if term is not None:
            n.observe(term)
        n.role = 'follower'
        self._backup.pop(i, None)
        self._reset(i)

    def _beat(self, i):
        c = self.cluster
        n = c.nodes[i]
        if i not in c.online or n.role != 'leader':
            return False
        contacts = self._contacts(i)
        higher = max([n.term] + [c.nodes[j].term for j in contacts])
        # Fence before replication or writes, even between scheduled ticks.
        if higher > n.term or len(contacts) + 1 < c.majority:
            self._demote(i, higher)
            return False
        c.replicate(i)
        self._next_beat[i] = self.now + self.heartbeat
        self._reset(i)
        for j in contacts:
            self._reset(j)
            self._backup.pop(j, None)
        # Backup is advisory; it must still win a majority election.
        self._backup[i] = min(contacts, key=lambda j: (
            -c.nodes[j].freshness()[0], -c.nodes[j].freshness()[1], j))
        return True

    def set_online(self, i, online):
        self.cluster._node(i)
        if type(online) is not bool:
            raise ValueError('online must be bool')
        if (i in self.cluster.online) == online:
            return
        self.cluster.set_online(i, online)
        self._reset(i)
        self._backup.pop(i, None)
        for leader, backup in tuple(self._backup.items()):
            if backup == i:
                self._backup.pop(leader)

    def set_link(self, a, b, online):
        if type(online) is not bool:
            raise ValueError('online must be bool')
        self.cluster.set_link(a, b, online)

    def step(self, ticks=1):
        """Advance bounded logical ticks; heartbeats precede elections per tick."""
        if type(ticks) is not int or not 1 <= ticks <= 100000:
            raise ValueError('ticks must be 1..100000')
        c = self.cluster
        for _ in range(ticks):
            self.now += 1
            for i, n in enumerate(c.nodes):
                if i in c.online and n.role == 'leader' and self.now >= self._next_beat[i]:
                    self._beat(i)
            for i, n in enumerate(c.nodes):
                if i not in c.online or n.role == 'leader' or self.now < self._deadline[i]:
                    continue
                self._reset(i)
                # A minority cannot win; avoid needless term inflation there.
                if len(self._contacts(i)) + 1 < c.majority:
                    continue
                if c.elect(i):
                    self._beat(i)
                else:
                    # Granting a vote resets that follower's election timer.
                    for j in self._contacts(i):
                        peer = c.nodes[j]
                        if peer.term == n.term and peer.vote == i:
                            self._reset(j)
        return self.roles()

    def append(self, i, value):
        """Reject stale/minority leaders before appending a speculative entry."""
        n = self.cluster._node(i)
        if not isinstance(value, bytes) or len(value) > 4096 or len(n.log) >= 4096:
            raise ValueError('invalid entry or full log')
        if not self._beat(i):
            raise ValueError('not a quorum-reachable current leader')
        return self.cluster.append(i, value)

    def committed(self, i):
        return self.cluster.committed(i)

    def roles(self):
        """Snapshot of local roles; offline and advisory backup are display roles."""
        c = self.cluster
        result = {i: n.role if i in c.online else 'offline'
                  for i, n in enumerate(c.nodes)}
        for leader, backup in self._backup.items():
            if (result[leader] == 'leader' and result[backup] == 'follower'
                    and c._reachable(leader, backup)
                    and c.nodes[backup].term == c.nodes[leader].term
                    and len(self._contacts(leader)) + 1 >= c.majority):
                result[backup] = 'backup'
        return result


if __name__ == '__main__':
    election = RoleElection(5)
    print('tick 5', election.step(5))
    print('commit', election.append(0, b'first'))
    election.set_online(0, False)
    print('tick 11', election.step(6))
    print('commit', election.append(1, b'second'))
    election.set_online(0, True)
    print('tick 13', election.step(2))
    print('recovered', election.committed(0))
