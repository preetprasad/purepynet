"""Tier 6.3: bounded room and private messaging with polling."""
import json
from parser_budget import ParserBudget
import re
from collections import deque

MAX_USERS = 64
MAX_ROOMS = 32
MAX_QUEUE = 32
MAX_TEXT = 512
MAX_FRAME = 4096
NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,31}\Z')


def _name(value):
    return isinstance(value, str) and NAME.fullmatch(value) is not None


def _wire(value):
    return json.dumps(value, ensure_ascii=True, separators=(',', ':')).encode('ascii')


def request(command, **fields):
    return _wire(dict(command=command, **fields))


class ChatService:
    """Bind each handler to a trusted, unique user identity at the endpoint."""
    def __init__(self):
        self._users = {}
        self._rooms = {}

    def connect(self, user):
        if not _name(user) or user in self._users or len(self._users) >= MAX_USERS:
            raise ValueError('invalid or unavailable user')
        queue = self._users[user] = deque()

        def handle(context, wire):
            if self._users.get(user) is not queue:
                return _wire({'status': 'disconnected'})
            return self._handle(user, wire)
        return handle

    def disconnect(self, user):
        self._users.pop(user, None)
        for room in tuple(self._rooms):
            self._rooms[room].discard(user)
            if not self._rooms[room]:
                del self._rooms[room]

    def _handle(self, user, wire):
        def reply(status, **fields):
            return _wire(dict(status=status, **fields))
        try:
            if not isinstance(wire, bytes) or not 1 <= len(wire) <= MAX_FRAME:
                raise ValueError()
            def unique(pairs):
                result = {}
                for k, v in pairs:
                    if k in result:
                        raise ValueError()
                    result[k] = v
                return result
            data = ParserBudget(max_bytes=MAX_FRAME).loads(wire, object_pairs_hook=unique)
            if not isinstance(data, dict):
                raise ValueError()
            cmd = data.get('command')
            if cmd == 'POLL' and set(data) == {'command'}:
                queue = self._users[user]
                return reply('ok', message=queue.popleft() if queue else None)
            if cmd in ('JOIN', 'LEAVE') and set(data) == {'command', 'room'} and _name(data['room']):
                room = data['room']
                if cmd == 'JOIN':
                    if room not in self._rooms and len(self._rooms) >= MAX_ROOMS:
                        return reply('full')
                    self._rooms.setdefault(room, set()).add(user)
                else:
                    if user not in self._rooms.get(room, set()):
                        return reply('not_member')
                    self._rooms[room].remove(user)
                    if not self._rooms[room]:
                        del self._rooms[room]
                return reply('ok')
            if cmd not in ('SEND', 'PRIVATE') or set(data) != {'command', 'target', 'text'}:
                raise ValueError()
            target, text = data['target'], data['text']
            if not _name(target) or not isinstance(text, str) or not 1 <= len(text.encode('utf-8')) <= MAX_TEXT:
                raise ValueError()
            if cmd == 'SEND':
                members = self._rooms.get(target, set())
                if user not in members:
                    return reply('not_member')
                recipients = members - {user}
            else:
                if target not in self._users:
                    return reply('not_found')
                recipients = {target}
            message = dict(sender=user, kind=cmd, target=target, text=text)
            if len(reply('ok', message=message)) > MAX_FRAME:
                raise ValueError()
            if any(len(self._users[r]) >= MAX_QUEUE for r in recipients):
                return reply('full')
            for recipient in recipients:
                self._users[recipient].append(message)
            return reply('ok', delivered=len(recipients))
        except (ValueError, UnicodeError, RecursionError):
            return reply('bad_request')


if __name__ == '__main__':
    service = ChatService()
    alice, bob = service.connect('alice'), service.connect('bob')
    for endpoint in (alice, bob):
        endpoint(None, request('JOIN', room='general'))
    print(alice(None, request('SEND', target='general', text='Hello')).decode())
    print(bob(None, request('POLL')).decode())
