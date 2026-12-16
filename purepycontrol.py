"""Tier 10.3: authenticated logical administrative datagrams."""
import hmac
import json
from collections import OrderedDict
from threading import Lock
from parser_budget import ParserBudget
from custom_protocol import wrap, unwrap
from routing import Route, RoutingTable

LAYER = 43
LIMIT = 4096


def _unique(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError('duplicate field')
        result[k] = v
    return result


class ControlCodec:
    def __init__(self, key, session):
        if not isinstance(key, bytes) or len(key) < 32 or not isinstance(session, bytes) or len(session) != 16:
            raise ValueError('32-byte minimum key and 16-byte session required')
        self.key, self.session = key, session

    def encode(self, sequence, kind, data):
        if type(sequence) is not int or not 0 <= sequence < 2**64 or type(kind) is not int or kind not in (0, 1):
            raise ValueError('invalid control header')
        body = json.dumps(data, ensure_ascii=True, allow_nan=False, separators=(',', ':')).encode('ascii')
        if len(body) > LIMIT:
            raise ValueError('control body too large')
        header = self.session + bytes((kind,)) + sequence.to_bytes(8, 'big')
        tag = hmac.digest(self.key, b'PPC1' + header + body, 'sha256')
        return wrap(LAYER, header, body + tag)

    def decode(self, wire, kind):
        layer, header, payload, nested = unwrap(wire)
        if layer != LAYER or nested or len(header) != 25 or header[:16] != self.session or header[16] != kind or not 32 <= len(payload) <= LIMIT + 32:
            raise ValueError('invalid control envelope')
        body, tag = payload[:-32], payload[-32:]
        if not hmac.compare_digest(tag, hmac.digest(self.key, b'PPC1' + header + body, 'sha256')):
            raise PermissionError('invalid authentication tag')
        data = ParserBudget(max_bytes=LIMIT).loads(body, encoding="ascii", object_pairs_hook=_unique)
        if not isinstance(data, dict):
            raise ValueError('expected object')
        return int.from_bytes(header[17:], 'big'), data


class ControlServer:
    def __init__(self, codec, *, retry_capacity=0):
        if type(retry_capacity) is not int or not 0 <= retry_capacity <= 1024:
            raise ValueError('retry_capacity must be an integer from 0 to 1024')
        self._capacity = retry_capacity
        self._responses = OrderedDict()
        self._lock = Lock()
        self.codec = codec
        self.sequence = -1
        self.enabled = True
        self.table = RoutingTable()

    def _authenticate(self, wire):
        return self.codec.decode(wire, 0)

    def _authorize(self, data, seq):
        """Subclass hook for both new requests and exact retries."""

    def handle(self, wire):
        with self._lock:
            seq, data = self._authenticate(wire)
            if seq <= self.sequence:
                entry = self._responses.get(seq)
                if entry is None or entry[0] != wire:
                    raise PermissionError('replayed or stale request')
                self._authorize(data, seq)
                return entry[1]

            self._authorize(data, seq)
            response = self._handle_decoded(seq, data)
            if self._capacity:
                if len(self._responses) == self._capacity:
                    self._responses.popitem(last=False)
                self._responses[seq] = (wire, response)
            return response

    def _handle_decoded(self, seq, data):
        cmd = data.get('command')
        if cmd == 'status' and set(data) == {'command'}:
            result = {'ok': True, 'enabled': self.enabled, 'routes': len(self.table.routes)}
        elif cmd == 'configure' and set(data) == {'command', 'enabled'} and type(data['enabled']) is bool:
            self.enabled = data['enabled']
            result = {'ok': True}
        elif cmd == 'route' and set(data) == {'command', 'network', 'interface'} and isinstance(data['network'], str) and isinstance(data['interface'], str) and len(data['interface']) <= 64:
            route = Route(data['network'], data['interface'])
            routes = tuple(r for r in self.table.routes if r.network != route.network)
            if len(routes) >= 64:
                raise ValueError('route capacity')
            self.table = RoutingTable(routes + (route,))
            result = {'ok': True}
        else:
            raise ValueError('invalid command')
        self.sequence = seq
        return self.codec.encode(seq, 1, result)


if __name__ == '__main__':
    codec = ControlCodec(b'demo-key-' * 4, b'demo-session-001')
    server = ControlServer(codec)
    for seq, command in enumerate(({'command': 'route', 'network': '192.0.2.0/24', 'interface': 'eth0'}, {'command': 'status'})):
        print(codec.decode(server.handle(codec.encode(seq, 0, command)), 1))
