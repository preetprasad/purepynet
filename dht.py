"""Tier 12.1: bounded Kademlia-inspired DHT over a logical RPC transport."""

ID_BITS = 160
MAX_ID = (1 << ID_BITS) - 1
MAX_NODES = 256
MAX_VALUE = 4096
MAX_KEYS = 128


def _id(value):
    if type(value) is not int or not 0 <= value <= MAX_ID:
        raise ValueError('invalid 160-bit identifier')
    return value


def key_id(data):
    """Educational FNV-1a 32-bit hash expanded across 160 bits.

    Non-cryptographic; prefer explicitly assigned 160-bit keys for experiments.
    """
    if not isinstance(data, bytes) or len(data) > MAX_VALUE:
        raise ValueError('invalid key bytes')
    # Five domain-separated 32-bit FNV-1a hashes; not collision resistant.
    result = 0
    for domain in range(5):
        h = 2166136261 ^ domain
        for byte in data:
            h = ((h ^ byte) * 16777619) & 0xffffffff
        result = (result << 32) | h
    return result


def distance(a, b):
    return _id(a) ^ _id(b)


class RoutingTable:
    def __init__(self, owner, k=4):
        self.owner = _id(owner)
        if type(k) is not int or not 1 <= k <= 32:
            raise ValueError('invalid bucket capacity')
        self.k = k
        self._buckets = [[] for _ in range(ID_BITS)]

    def learn(self, peer, alive):
        """Refresh a contact, or replace the oldest only if its probe fails."""
        delta = distance(self.owner, peer)
        if not delta:
            return False
        bucket = self._buckets[delta.bit_length() - 1]
        if peer in bucket:
            bucket.remove(peer)
        elif len(bucket) == self.k:
            oldest = bucket[0]
            if alive(oldest):
                bucket.append(bucket.pop(0))
                return False
            bucket.pop(0)
        bucket.append(peer)
        return True

    def forget(self, peer):
        delta = distance(self.owner, peer)
        if delta:
            bucket = self._buckets[delta.bit_length() - 1]
            if peer in bucket:
                bucket.remove(peer)

    def closest(self, target):
        _id(target)
        return tuple(sorted((p for b in self._buckets for p in b),
                            key=lambda p: p ^ target)[:self.k])


class Node:
    def __init__(self, node_id, k):
        self.node_id = _id(node_id)
        self.table = RoutingTable(node_id, k)
        self._values = {}


class DHTNetwork:
    """Synchronous, deterministic RPC simulation; discovery uses contacts only.

    A failed RPC is modeled as a timeout, with no wall-clock waiting.
    """
    def __init__(self, k=4, max_queries=64, faults=None):
        RoutingTable(0, k)  # validate settings
        if type(max_queries) is not int or not 1 <= max_queries <= MAX_NODES:
            raise ValueError('invalid query budget')
        self.k = k
        self.max_queries = max_queries
        self._nodes = {}
        self._offline = set()
        self._blocked = set()
        self.faults = faults

    def add(self, node_id):
        _id(node_id)
        if node_id in self._nodes or len(self._nodes) >= MAX_NODES:
            raise ValueError('duplicate node or node capacity exceeded')
        node = Node(node_id, self.k)
        self._nodes[node_id] = node
        return node

    def _node(self, node_id):
        _id(node_id)
        if node_id not in self._nodes:
            raise ValueError('unknown node')
        return self._nodes[node_id]

    def set_online(self, node_id, online):
        self._node(node_id)
        if type(online) is not bool:
            raise ValueError('invalid online flag')
        if online:
            self._offline.discard(node_id)
            if self.faults is not None:
                self.faults.reconnect(str(node_id))
        else:
            self._offline.add(node_id)

    def set_link(self, a, b, online):
        self._node(a)
        self._node(b)
        if a == b or type(online) is not bool:
            raise ValueError('invalid link')
        pair = (min(a, b), max(a, b))
        if online:
            self._blocked.discard(pair)
        else:
            self._blocked.add(pair)

    def _reachable(self, a, b):
        return (a in self._nodes and b in self._nodes and
                a not in self._offline and b not in self._offline and
                (min(a, b), max(a, b)) not in self._blocked)

    def _probe(self, a, b):
        if not self._reachable(a, b):
            return False
        if self.faults is None or a == b:
            return True
        # Logical bidirectional RPC probe, with corruption treated as loss.
        # No payload authentication or real wire protocol is implied.
        request = a.to_bytes(20, 'big') + b.to_bytes(20, 'big')
        for dst in (b, a):
            outcome, payload = self.faults.deliver(str(dst), request)
            if outcome != 'delivered' or payload != request:
                return False
        return True

    def _learn(self, a, b):
        self._nodes[a].table.learn(b, lambda p: self._probe(a, p))

    def connect(self, a, b):
        self._node(a)
        self._node(b)
        if a == b:
            raise ValueError('cannot bootstrap from self')
        if not self._probe(a, b):
            return False
        self._learn(a, b)
        self._learn(b, a)
        return True

    def lookup(self, start, target):
        """Return reachable closest nodes and RPC trace; bounded sequential search.

        Query known contacts in XOR order, expand their returned contacts, and
        stop on exhaustion or budget. Never enumerate the global node registry.
        """
        node = self._node(start)
        _id(target)
        if start in self._offline:
            return {'peers': (), 'queried': (), 'exhausted': True}
        pending = set(node.table.closest(target))
        seen = {start}
        responsive = {start}
        queried = []
        while pending and len(queried) < self.max_queries:
            peer = min(pending, key=lambda p: p ^ target)
            pending.remove(peer)
            seen.add(peer)
            queried.append(peer)
            if not self._probe(start, peer):
                node.table.forget(peer)
                continue
            responsive.add(peer)
            self._learn(start, peer)
            self._learn(peer, start)
            pending.update(p for p in self._nodes[peer].table.closest(target)
                           if p not in seen)
        peers = tuple(sorted(responsive, key=lambda p: p ^ target)[:self.k])
        return {'peers': peers, 'queried': tuple(queried), 'exhausted': not pending}

    def put(self, start, key, value):
        _id(key)
        if not isinstance(value, bytes) or len(value) > MAX_VALUE:
            raise ValueError('invalid value')
        stored = []
        for peer in self.lookup(start, key)['peers']:
            if not self._probe(start, peer):
                continue
            values = self._nodes[peer]._values
            if key in values or len(values) < MAX_KEYS:
                values[key] = value
                stored.append(peer)
        return tuple(stored)

    def get(self, start, key):
        _id(key)
        for peer in self.lookup(start, key)['peers']:
            if self._probe(start, peer) and key in self._nodes[peer]._values:
                return self._nodes[peer]._values[key]
        return None


if __name__ == '__main__':
    net = DHTNetwork(k=3)
    for peer in (1, 4, 8, 9, 12):
        net.add(peer)
    for a, b in ((1, 4), (4, 8), (8, 9), (9, 12)):
        net.connect(a, b)
    print('lookup', net.lookup(1, 9))
    print('replicas', net.put(1, 9, b'hello'))
    net.set_online(9, False)
    print('after churn', net.get(1, 9))
