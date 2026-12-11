"""Tier 10.4: bounded, best-effort topic datagrams and a local broker."""
from custom_protocol import wrap, unwrap

LAYER = 44
MAX_TOPIC = 64
MAX_PAYLOAD = 1024
MAX_CLIENTS = 64
MAX_TOPICS = 64
MAX_QUEUE = 32
SUBSCRIBE, UNSUBSCRIBE, PUBLISH, DELIVERY = range(4)


def _name(value):
    if not isinstance(value, str) or not 1 <= len(value) <= MAX_TOPIC:
        raise ValueError('invalid name length')
    if not all(c in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-/.' for c in value):
        raise ValueError('invalid name characters')
    return value


def encode(kind, topic, payload=b'', *, retain=False):
    """Encode one topic operation; retention is valid on publication/delivery."""
    if type(kind) is not int or kind not in (SUBSCRIBE, UNSUBSCRIBE, PUBLISH, DELIVERY):
        raise ValueError('invalid datagram kind')
    name = _name(topic).encode('ascii')
    if not isinstance(payload, bytes) or len(payload) > MAX_PAYLOAD or type(retain) is not bool:
        raise ValueError('invalid payload or retention flag')
    if kind in (SUBSCRIBE, UNSUBSCRIBE) and (payload or retain):
        raise ValueError('subscription operations carry no payload or flags')
    return wrap(LAYER, bytes((kind, int(retain))) + name, payload)


def decode(wire):
    """Return (kind, topic, payload, retain), rejecting malformed datagrams."""
    # Bound work before CRC processing.
    if not isinstance(wire, bytes) or not 17 <= len(wire) <= 16 + MAX_TOPIC + MAX_PAYLOAD:
        raise ValueError('invalid datagram size')
    layer, header, payload, nested = unwrap(wire)
    if layer != LAYER or nested or len(header) < 3 or header[1] not in (0, 1):
        raise ValueError('invalid PPD envelope')
    try:
        topic = header[2:].decode('ascii')
    except UnicodeError as exc:
        raise ValueError('invalid topic encoding') from exc
    kind, retain = header[0], bool(header[1])
    # Canonical encoder performs all semantic validation.
    encode(kind, topic, payload, retain=retain)
    return kind, topic, payload, retain


class DatagramBroker:
    """Single-threaded broker; caller supplies trusted local client identity.

    At-most-one enqueue per subscriber for each accepted publish call; no
    wire-level duplicate suppression. Full queues drop newest deliveries.
    """
    def __init__(self):
        self._queues = {}
        self._topics = {}
        self._retained = {}
        self._dropped = 0

    def connect(self, client):
        _name(client)
        if client in self._queues or len(self._queues) >= MAX_CLIENTS:
            raise ValueError('client unavailable')
        self._queues[client] = []

    def _client(self, client):
        if _name(client) not in self._queues:
            raise ValueError('unknown client')

    def _prune(self, topic):
        if not self._topics[topic] and topic not in self._retained:
            del self._topics[topic]

    def disconnect(self, client):
        self._client(client)
        del self._queues[client]
        for topic in tuple(self._topics):
            self._topics[topic].discard(client)
            self._prune(topic)

    def _enqueue(self, client, wire):
        queue = self._queues[client]
        if len(queue) >= MAX_QUEUE:
            self._dropped += 1
            return False
        queue.append(wire)
        return True

    def handle(self, client, wire):
        """Process request; return number of enqueued delivery datagrams."""
        self._client(client)
        kind, topic, payload, retain = decode(wire)
        if kind == DELIVERY:
            raise ValueError('delivery is broker-to-client only')
        if kind == UNSUBSCRIBE:
            if topic in self._topics:
                self._topics[topic].discard(client)
                self._prune(topic)
            return 0
        if kind == SUBSCRIBE:
            if topic not in self._topics and len(self._topics) >= MAX_TOPICS:
                raise ValueError('topic capacity reached')
            subscribers = self._topics.setdefault(topic, set())
            if client in subscribers:
                return 0
            subscribers.add(client)
            if topic in self._retained:
                return int(self._enqueue(client, self._retained[topic]))
            return 0
        # An empty retained publication clears the stored value, but is still
        # delivered live. Non-retained publications never overwrite retention.
        if retain and payload and topic not in self._topics and len(self._topics) >= MAX_TOPICS:
            raise ValueError('topic capacity reached')
        live = encode(DELIVERY, topic, payload)
        if retain:
            if payload:
                retained = encode(DELIVERY, topic, payload, retain=True)
                self._topics.setdefault(topic, set())
                self._retained[topic] = retained
            else:
                self._retained.pop(topic, None)
        count = sum(self._enqueue(subscriber, live) for subscriber in self._topics.get(topic, ()))
        if topic in self._topics:
            self._prune(topic)
        return count

    def poll(self, client):
        """Return oldest delivery wire bytes or None; never expose live state."""
        self._client(client)
        queue = self._queues[client]
        return queue.pop(0) if queue else None

    def stats(self):
        return {'clients': len(self._queues), 'topics': len(self._topics),
                'retained': len(self._retained), 'queued': sum(map(len, self._queues.values())),
                'dropped': self._dropped}


if __name__ == '__main__':
    broker = DatagramBroker()
    for client in ('publisher', 'alice', 'bob'):
        broker.connect(client)
    broker.handle('alice', encode(SUBSCRIBE, 'sensor/temp'))
    print('fanout', broker.handle('publisher', encode(PUBLISH, 'sensor/temp', b'21', retain=True)))
    print('alice', decode(broker.poll('alice')))
    broker.handle('bob', encode(SUBSCRIBE, 'sensor/temp'))
    print('bob retained', decode(broker.poll('bob')))
