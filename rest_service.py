"""Tier 6.2: bounded stateless-request key/value service."""
import re

MAX_FRAME = 4096
MAX_VALUE = 4000
MAX_KEYS = 64
_KEY = re.compile(rb'[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z')


def request(method, key, value=None):
    if not isinstance(key, bytes) or not _KEY.fullmatch(key):
        raise ValueError('invalid key')
    if method == 'GET' and value is None:
        return b'GET ' + key
    if method == 'POST' and isinstance(value, bytes) and len(value) <= MAX_VALUE:
        return b'POST ' + key + b'=' + value
    raise ValueError('invalid request')


def response(wire):
    if not isinstance(wire, bytes) or not 2 <= len(wire) <= MAX_FRAME:
        raise ValueError('invalid response')
    status = int.from_bytes(wire[:2], 'big')
    if status not in (200, 201, 400, 404, 405, 507):
        raise ValueError('invalid status')
    return status, wire[2:]


def _reply(status, body=b''):
    return status.to_bytes(2, 'big') + body


class RestService:
    """Resource state persists; request processing needs no client session."""
    def __init__(self):
        self._values = {}

    def handle(self, context, wire):
        if not isinstance(wire, bytes) or not 1 <= len(wire) <= MAX_FRAME:
            return _reply(400)
        method, sep, body = wire.partition(b' ')
        if not sep:
            return _reply(400)
        if method == b'GET':
            if not _KEY.fullmatch(body):
                return _reply(400)
            if body not in self._values:
                return _reply(404)
            return _reply(200, self._values[body])
        if method == b'POST':
            key, equals, value = body.partition(b'=')
            if not equals or not _KEY.fullmatch(key) or len(value) > MAX_VALUE:
                return _reply(400)
            exists = key in self._values
            if not exists and len(self._values) >= MAX_KEYS:
                return _reply(507)
            self._values[key] = value
            return _reply(200 if exists else 201)
        return _reply(405)


if __name__ == '__main__':
    service = RestService()
    print(response(service.handle(None, request('POST', b'hello', b'world'))))
    print(response(service.handle(None, request('GET', b'hello'))))
