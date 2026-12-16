"""Versioned atomic snapshots of retained PurePyDatagram messages."""
import os
import struct
import tempfile
from protocol_utils import crc32
from purepydatagram import DatagramBroker, decode, DELIVERY, MAX_TOPICS, MAX_TOPIC, MAX_PAYLOAD

MAGIC = b'PPB1'
MAX_WIRE = 16 + MAX_TOPIC + MAX_PAYLOAD
MAX_SIZE = 10 + MAX_TOPICS * (2 + MAX_WIRE)


def snapshot(broker):
    """Serialize retained messages only, in canonical topic order."""
    entries = [broker._retained[t] for t in sorted(broker._retained)]
    body = struct.pack('!H', len(entries)) + b''.join(struct.pack('!H', len(w)) + w for w in entries)
    raw = MAGIC + struct.pack('!I', crc32(body)) + body
    restore(raw)  # validate before replacing any file
    return raw


def restore(raw):
    """Return a fresh broker only after validating the entire snapshot."""
    if not isinstance(raw, bytes) or not 10 <= len(raw) <= MAX_SIZE or raw[:4] != MAGIC:
        raise ValueError('invalid broker snapshot envelope')
    body = raw[8:]
    if crc32(body) != int.from_bytes(raw[4:8], 'big'):
        raise ValueError('snapshot checksum mismatch')
    count = int.from_bytes(body[:2], 'big')
    if count > MAX_TOPICS:
        raise ValueError('too many retained topics')
    broker = DatagramBroker()
    pos = 2
    for _ in range(count):
        if pos + 2 > len(body):
            raise ValueError('missing entry length')
        size = int.from_bytes(body[pos:pos+2], 'big')
        pos += 2
        if not 1 <= size <= MAX_WIRE or pos + size > len(body):
            raise ValueError('invalid entry size')
        wire = body[pos:pos+size]
        pos += size
        kind, topic, payload, retain = decode(wire)
        if kind != DELIVERY or not retain or not payload or topic in broker._retained:
            raise ValueError('invalid retained entry')
        broker._retained[topic] = wire
        broker._topics[topic] = set()
    if pos != len(body):
        raise ValueError('trailing snapshot data')
    return broker


def save(path, broker):
    """Flush and atomically replace a snapshot in the same directory."""
    raw = snapshot(broker)
    path = os.path.abspath(path)
    fd, temp = tempfile.mkstemp(prefix='.broker-', dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def load(path):
    with open(path, 'rb') as stream:
        return restore(stream.read(MAX_SIZE + 1))


if __name__ == '__main__':
    from purepydatagram import encode, PUBLISH, SUBSCRIBE
    broker = DatagramBroker()
    broker.connect('publisher')
    broker.handle('publisher', encode(PUBLISH, 'sensor/temp', b'21', retain=True))
    with tempfile.TemporaryDirectory() as directory:
        path = os.path.join(directory, 'broker.ppb')
        save(path, broker)
        recovered = load(path)
        recovered.connect('reader')
        recovered.handle('reader', encode(SUBSCRIBE, 'sensor/temp'))
        print('recovered', decode(recovered.poll('reader')))
