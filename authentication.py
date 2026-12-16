"""Tier 6.4: bounded application accounts and role-based authorization."""
import json
from parser_budget import ParserBudget
import re
import secrets
import hashlib
from auth_session import Credentials

MAX_ACCOUNTS = 64
MAX_SESSIONS = 128
MAX_FRAME = 4096
NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,31}\Z')


def request(command, **fields):
    return json.dumps(dict(command=command, **fields), ensure_ascii=True).encode('ascii')


class AuthenticationService:
    """Single-threaded service; administrator provisioned out of band."""
    def __init__(self, administrator, password):
        self._credentials = Credentials()
        self._roles = {}
        self._tokens = {}
        self._register(administrator, password, 'admin')

    def _register(self, username, password, role):
        if not isinstance(username, str) or not NAME.fullmatch(username):
            raise ValueError('invalid username')
        if not isinstance(password, str) or not 8 <= len(password.encode('utf-8')) <= 1024:
            raise ValueError('invalid password')
        if len(self._roles) >= MAX_ACCOUNTS:
            raise ValueError('account capacity')
        self._credentials.register(username, password.encode('utf-8'))
        self._roles[username] = role

    @staticmethod
    def _digest(token):
        if not isinstance(token, str) or not re.fullmatch(r'[0-9a-f]{64}', token):
            raise ValueError('invalid token')
        return hashlib.sha256(token.encode('ascii')).digest()

    def authorize(self, token, role='user'):
        try:
            username = self._tokens.get(self._digest(token))
        except ValueError:
            username = None
        if username is None or role not in ('user', 'admin') or (role == 'admin' and self._roles[username] != 'admin'):
            raise PermissionError('access denied')
        return username

    def handle(self, context, wire):
        def reply(status, **fields):
            return json.dumps(dict(status=status, **fields), separators=(',', ':')).encode('ascii')
        def unique(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError('duplicate field')
                result[key] = value
            return result
        try:
            if not isinstance(wire, bytes) or not 1 <= len(wire) <= MAX_FRAME:
                raise ValueError()
            data = ParserBudget(max_bytes=MAX_FRAME).loads(wire, object_pairs_hook=unique)
            if not isinstance(data, dict):
                raise ValueError()
            cmd = data.get('command')
            if cmd in ('REGISTER', 'LOGIN') and set(data) == {'command', 'username', 'password'}:
                username, password = data['username'], data['password']
                if not isinstance(username, str) or not NAME.fullmatch(username) or not isinstance(password, str) or not 8 <= len(password.encode('utf-8')) <= 1024:
                    raise ValueError()
                if cmd == 'REGISTER':
                    self._register(username, password, 'user')
                    return reply('ok')
                if not self._credentials.verify(username, password.encode('utf-8')):
                    return reply('denied')
                if len(self._tokens) >= MAX_SESSIONS:
                    return reply('full')
                token = secrets.token_hex(32)
                self._tokens[self._digest(token)] = username
                return reply('ok', token=token)
            if cmd in ('WHOAMI', 'LOGOUT', 'ADMIN') and set(data) == {'command', 'token'}:
                token = data['token']
                username = self.authorize(token, 'admin' if cmd == 'ADMIN' else 'user')
                if cmd == 'LOGOUT':
                    del self._tokens[self._digest(token)]
                    return reply('ok')
                if cmd == 'ADMIN':
                    return reply('ok', accounts=len(self._roles))
                return reply('ok', username=username, role=self._roles[username])
            raise ValueError()
        except PermissionError:
            return reply('denied')
        except (ValueError, TypeError, RecursionError):
            return reply('bad_request')


if __name__ == '__main__':
    service = AuthenticationService('admin', 'demo-admin-password')
    print(service.handle(None, request('REGISTER', username='alice', password='demo-password')).decode())
    token = json.loads(service.handle(None, request('LOGIN', username='alice', password='demo-password')))['token']
    print(service.handle(None, request('WHOAMI', token=token)).decode())
    print(service.handle(None, request('ADMIN', token=token)).decode())
