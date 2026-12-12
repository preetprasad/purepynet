"""Tier 10.5: stateless signed request/response over custom envelopes."""
import hmac
import secrets
from custom_protocol import wrap, unwrap
from rest_service import RestService, request, response, MAX_FRAME

LAYER = 45
TOKEN_SIZE = 57


def _uint(value):
    if type(value) is not int or not 0 <= value < 2**64:
        raise ValueError('expected uint64')
    return value.to_bytes(8, 'big')


def _key(key):
    if not isinstance(key, bytes) or len(key) < 32:
        raise ValueError('minimum 32-byte key required')
    return key


class TokenAuthority:
    """Issue expiring proof-bound credentials with read/write scope."""
    def __init__(self, key):
        self.key = _key(key)

    def issue(self, expires, writable=False):
        if type(writable) is not bool:
            raise ValueError('invalid scope')
        body = _uint(expires) + bytes((writable,)) + secrets.token_bytes(16)
        token = body + hmac.digest(self.key, b'PPW-token-v1' + body, 'sha256')
        return token, self.proof_key(token)

    def proof_key(self, token):
        return hmac.digest(self.key, b'PPW-proof-v1' + token, 'sha256')

    def verify(self, token, now):
        _uint(now)
        if not isinstance(token, bytes) or len(token) != TOKEN_SIZE:
            raise PermissionError('invalid token')
        body, tag = token[:-32], token[-32:]
        if not hmac.compare_digest(tag, hmac.digest(self.key, b'PPW-token-v1' + body, 'sha256')):
            raise PermissionError('invalid token signature')
        if body[8] not in (0, 1) or now >= int.from_bytes(body[:8], 'big'):
            raise PermissionError('expired or invalid token')
        return bool(body[8])


def _encode(token, proof, direction, nonce, body):
    if not isinstance(token, bytes) or len(token) != TOKEN_SIZE or not isinstance(nonce, bytes) or len(nonce) != 16:
        raise ValueError('invalid token or nonce')
    if not isinstance(body, bytes) or not 1 <= len(body) <= MAX_FRAME:
        raise ValueError('invalid body')
    header = bytes((direction,)) + nonce + token
    tag = hmac.digest(_key(proof), b'PPW-frame-v1' + header + body, 'sha256')
    return wrap(LAYER, header, body + tag)


def _decode(wire, direction, proof_for):
    layer, header, payload, nested = unwrap(wire)
    if layer != LAYER or nested or len(header) != 74 or header[0] != direction or not 33 <= len(payload) <= MAX_FRAME + 32:
        raise ValueError('invalid PPW frame')
    token, nonce = header[17:], header[1:17]
    body, tag = payload[:-32], payload[-32:]
    proof = proof_for(token)
    if not hmac.compare_digest(tag, hmac.digest(_key(proof), b'PPW-frame-v1' + header + body, 'sha256')):
        raise PermissionError('invalid frame signature')
    return token, nonce, body


def make_request(token, proof, method, resource, value=None):
    nonce = secrets.token_bytes(16)
    return nonce, _encode(token, proof, 0, nonce, request(method, resource, value))


def read_response(token, proof, nonce, wire):
    actual, correlation, body = _decode(wire, 1, lambda _: proof)
    if not hmac.compare_digest(actual, token) or correlation != nonce:
        raise PermissionError('response correlation mismatch')
    return response(body)


class WebService:
    def __init__(self, authority):
        self.authority = authority
        self.resources = RestService()

    def handle(self, wire, now):
        token, nonce, body = _decode(wire, 0, self.authority.proof_key)
        writable = self.authority.verify(token, now)
        if body.startswith(b'POST ') and not writable:
            raise PermissionError('write scope required')
        return _encode(token, self.authority.proof_key(token), 1, nonce, self.resources.handle(None, body))


if __name__ == '__main__':
    authority = TokenAuthority(b'demo-key' * 4)
    service = WebService(authority)
    token, proof = authority.issue(100, writable=True)
    for method, value in [('POST', b'world'), ('GET', None)]:
        nonce, wire = make_request(token, proof, method, b'hello', value)
        print(read_response(token, proof, nonce, service.handle(wire, 1)))
