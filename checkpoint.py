"""Tier 9.3: versioned, atomic checkpoints of logical server state."""
import json
import os
import tempfile
from heartbeat import HeartbeatMonitor
from load_balancer import LoadBalancer
from protocol_utils import crc32

MAGIC = b'PPN1'
MAX_SIZE = 16 * 1024 * 1024


def snapshot(pool, monitor):
    """Serialize queues and heartbeat state at a quiescent simulation point."""
    state = {'workers': len(pool._queues), 'queues': [
        [[client, payload.hex()] for client, payload in q] for q in pool._queues],
        'timeout': monitor.timeout, 'now': monitor.now,
        'seen': list(monitor._seen.items()), 'expired': sorted(monitor._expired)}
    body = json.dumps(state, ensure_ascii=True, separators=(',', ':')).encode('ascii')
    if len(body) > MAX_SIZE:
        raise ValueError('checkpoint too large')
    return MAGIC + crc32(body).to_bytes(4, 'big') + body


def restore(raw):
    """Validate completely before returning a fresh pool and monitor."""
    if not isinstance(raw, bytes) or not 8 <= len(raw) <= MAX_SIZE + 8 or raw[:4] != MAGIC:
        raise ValueError('invalid checkpoint envelope')
    body = raw[8:]
    if crc32(body) != int.from_bytes(raw[4:8], 'big'):
        raise ValueError('checkpoint checksum mismatch')
    try:
        s = json.loads(body)
        if type(s) is not dict or set(s) != {'workers','queues','timeout','now','seen','expired'}:
            raise ValueError('invalid schema')
        pool = LoadBalancer(s['workers'])
        monitor = HeartbeatMonitor(s['timeout'])
        monitor.advance(s['now'])
        if type(s['queues']) is not list or len(s['queues']) != s['workers']:
            raise ValueError('invalid queues')
        for worker, queue in enumerate(s['queues']):
            if type(queue) is not list:
                raise ValueError('invalid queue')
            for entry in queue:
                if type(entry) is not list or len(entry) != 2:
                    raise ValueError('invalid request')
                client, payload = entry
                if pool.handler(client) != worker or type(payload) is not str:
                    raise ValueError('invalid request assignment')
                pool.submit(client, bytes.fromhex(payload))
        if type(s['seen']) is not list or type(s['expired']) is not list:
            raise ValueError('invalid heartbeat state')
        for entry in s['seen']:
            if type(entry) is not list or len(entry) != 2:
                raise ValueError('invalid heartbeat')
            client, tick = entry
            if type(client) is not str or not client or client in monitor._seen or type(tick) is not int or not 0 <= tick <= monitor.now:
                raise ValueError('invalid heartbeat')
            monitor._seen[client] = tick
        expected = {c for c,t in monitor._seen.items() if monitor.now-t >= monitor.timeout}
        if sorted(expected) != s['expired']:
            raise ValueError('inconsistent expiration state')
        monitor._expired = expected
        return pool, monitor
    except (TypeError, KeyError, UnicodeError, RecursionError) as exc:
        raise ValueError('invalid checkpoint state') from exc


def save(path, pool, monitor):
    """Flush a temporary file and atomically replace the previous checkpoint."""
    raw = snapshot(pool, monitor)
    path = os.path.abspath(path)
    fd, temp = tempfile.mkstemp(prefix='.checkpoint-', dir=os.path.dirname(path))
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
        return restore(stream.read(MAX_SIZE + 9))


if __name__ == '__main__':
    pool, monitor = LoadBalancer(4), HeartbeatMonitor(3)
    pool.submit('alice', b'hello')
    monitor.heartbeat('alice', 0)
    monitor.advance(3)
    with tempfile.TemporaryDirectory() as directory:
        path = os.path.join(directory, 'state.ppn')
        save(path, pool, monitor)
        pool, monitor = load(path)
        print('recovered', pool.take(pool.handler('alice')))
        print('alice', monitor.health('alice'))
