"""MVP 8.9: deterministic queue operations over the existing Cluster simulator."""
from consensus import Cluster
from load_balancer import LoadBalancer


class Unconfirmed(RuntimeError):
    """The request may still commit. Retry with the same ID and arguments."""


class _Replica:
    def __init__(self, workers):
        self.pool = LoadBalancer(workers)
        self.applied = 0
        self.results = {}

    def advance(self, node):
        while self.applied < node.commit:
            _, wire = node.log[self.applied]
            key, op = wire[:16], wire[16:]
            if key not in self.results:
                if op[:1] == b'S':
                    end = 3 + int.from_bytes(op[1:3], 'big')
                    result = self.pool.submit(op[3:end].decode('utf8'), op[end:])
                elif op[:1] == b'T':
                    result = self.pool.take(op[1])
                else:
                    raise RuntimeError('unknown queue operation')
                self.results[key] = (wire, result)
            elif self.results[key][0] != wire:
                raise RuntimeError('conflicting committed request')
            self.applied += 1


class ReplicatedQueue:
    """Single-threaded simulation. Use cluster for elections and connectivity only."""
    def __init__(self, size=3, workers=1):
        self.cluster = Cluster(size)
        self._workers = workers
        self._copies = [_Replica(workers) for _ in self.cluster.nodes]

    def submit(self, leader, key, client, payload):
        if not isinstance(client, str) or not client or not isinstance(payload, bytes):
            raise ValueError('expected nonempty client and bytes payload')
        name = client.encode('utf8')
        if len(name) + len(payload) > 4096 - 19:
            raise ValueError('entry too large')
        return self._request(leader, key, b'S' + len(name).to_bytes(2, 'big') + name + payload)

    def take(self, leader, key, worker):
        if type(worker) is not int or not 0 <= worker < self._workers:
            raise ValueError('invalid worker')
        return self._request(leader, key, b'T' + bytes([worker]))

    def _apply(self):
        for copy, node in zip(self._copies, self.cluster.nodes):
            copy.advance(node)

    def restart(self, member):
        """Rebuild an offline application's queues and results from retained consensus state."""
        node = self.cluster._node(member)
        if member in self.cluster.online:
            raise ValueError('stop member before restart')
        fresh = _Replica(self._workers)
        fresh.advance(node)
        self._copies[member] = fresh
        self.cluster.set_online(member, True)

    def sync(self, leader):
        index = self.cluster.replicate(leader)
        self._apply()
        return index

    def _request(self, leader, key, op):
        if type(key) is not bytes or len(key) != 16:
            raise ValueError('expected a unique 16-byte request ID')
        node = self.cluster._leader(leader)
        wire = key + op
        replica = self._copies[leader]
        replica.advance(node)
        if key in replica.results:
            original, result = replica.results[key]
            if original != wire:
                raise ValueError('request ID reused')
            return result

        # A new leader needs a current-term entry to commit an inherited suffix.
        # Re-proposing the same operation is safe because application deduplicates.
        retry = False
        for term, pending in node.log[node.commit:]:
            if pending[:16] == key:
                if pending != wire:
                    raise ValueError('request ID reused')
                retry = term == node.term
        if retry:
            self.sync(leader)
        else:
            self.cluster.append(leader, wire)
            self._apply()
        if key not in replica.results:
            raise Unconfirmed('commit unknown')
        return replica.results[key][1]

    def pending(self, member, *, minimum=0):
        """Local diagnostic snapshot, optionally gated on an applied log index."""
        node = self.cluster._node(member)
        if type(minimum) is not int or minimum < 0:
            raise ValueError('invalid minimum index')
        if member not in self.cluster.online:
            raise Unconfirmed('offline replica')
        replica = self._copies[member]
        replica.advance(node)
        if replica.applied < minimum:
            raise Unconfirmed('replica behind requested index')
        return replica.applied, replica.pool.pending()


if __name__ == '__main__':
    queue = ReplicatedQueue()
    assert queue.cluster.elect(0)
    queue.submit(0, b'a'*16, 'alice', b'work')
    queue.cluster.set_online(0, False)
    assert queue.cluster.elect(1)
    print('after failover', queue.take(1, b'b'*16, 0))
    queue.cluster.set_online(0, True)
    queue.sync(1)
    print('recovered', queue.pending(0, minimum=2))
