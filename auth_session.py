"""Tier 4.2: password authentication and rotating session resumption tokens.
Use only over a confidential authenticated channel in real deployments.
"""
import hashlib
import hmac
import secrets
from dataclasses import replace
from session import SessionManager, Session, Message, Op


class Credentials:
    def __init__(self):
        self._records = {}
        self._dummy = (secrets.token_bytes(16), secrets.token_bytes(32))

    @staticmethod
    def _derive(password, salt):
        if not isinstance(password, bytes) or not 1 <= len(password) <= 1024:
            raise ValueError('password must be 1..1024 bytes')
        return hashlib.pbkdf2_hmac('sha256', password, salt, 600_000)

    def register(self, username, password):
        if not isinstance(username, str) or not 1 <= len(username.encode('utf-8')) <= 128 or username in self._records:
            raise ValueError('invalid or duplicate username')
        salt = secrets.token_bytes(16)
        self._records[username] = salt, self._derive(password, salt)

    def verify(self, username, password):
        salt, digest = self._records.get(username, self._dummy)
        match = hmac.compare_digest(self._derive(password, salt), digest)
        return match and username in self._records


class AuthenticatedSessions(SessionManager):
    """Authenticated sessions survive disconnect until the inactivity deadline."""
    def __init__(self, credentials, **kwargs):
        super().__init__(**kwargs)
        self.credentials = credentials
        self._auth = {}  # sid -> (principal, token digest)

    def _expire(self, now):
        expired = super()._expire(now)
        for sid in expired:
            self._auth.pop(sid, None)
        return expired

    def _rotate(self, sid, principal):
        token = secrets.token_bytes(32)
        self._auth[sid] = principal, hashlib.sha256(token).digest()
        return token

    def login(self, owner, username, password):
        if owner is None:
            raise ValueError('invalid owner')
        if not self.credentials.verify(username, password):
            raise PermissionError('authentication failed')
        reply = super().handle(owner, Message(Op.OPEN))
        if reply.op != Op.OPENED:
            raise RuntimeError('session capacity exhausted')
        return reply.session_id, self._rotate(reply.session_id, username)

    def handle(self, owner, request):
        if request.op == Op.OPEN:
            raise PermissionError('login required')
        reply = super().handle(owner, request)
        if reply.op == Op.CLOSED:
            self._auth.pop(request.session_id, None)
        return reply

    def disconnect(self, owner):
        if owner is None:
            raise ValueError('invalid owner')
        self.expire()
        count = 0
        for sid, s in list(self._sessions.items()):
            if s.owner is owner:
                self._sessions[sid] = replace(s, owner=None)
                count += 1
        return count

    def resume(self, owner, sid, token):
        if owner is None:
            raise ValueError('invalid owner')
        now = self._now()
        self._expire(now)
        s = self._sessions.get(sid)
        record = self._auth.get(sid)
        if (s is None or record is None or s.owner is not None or
                not isinstance(token, bytes) or len(token) != 32 or
                not hmac.compare_digest(hashlib.sha256(token).digest(), record[1])):
            raise PermissionError('resumption failed')
        self._sessions[sid] = replace(s, owner=owner, last_activity=now)
        return self._rotate(sid, record[0])

    def principal(self, owner, sid):
        self.expire()
        if owner is None or self._owned(owner, sid) is None:
            raise PermissionError('unknown session')
        return self._auth[sid][0]


if __name__ == '__main__':
    credentials = Credentials()
    credentials.register('demo', b'example-password')
    manager = AuthenticatedSessions(credentials)
    a, b = object(), object()
    sid, token = manager.login(a, 'demo', b'example-password')
    print('AUTHENTICATED', manager.principal(a, sid))
    manager.disconnect(a)
    manager.resume(b, sid, token)
    print('RESUMED', manager.principal(b, sid))
    print(manager.handle(b, Message(Op.CLOSE, sid)).op.name)
