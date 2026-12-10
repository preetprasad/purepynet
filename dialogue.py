"""Tier 4.3: bounded, ordered request/reply dialogues within logical sessions."""
from dataclasses import dataclass, replace
import struct
from session import SessionManager, Message, Op, ZERO_ID
from auth_session import AuthenticatedSessions

HEADER = struct.Struct('!16sIH')
MAX_PAYLOAD = 4096

@dataclass(frozen=True)
class Turn:
    session_id: bytes
    number: int
    payload: bytes

    def encode(self):
        if not isinstance(self.session_id, bytes) or len(self.session_id) != 16 or self.session_id == ZERO_ID:
            raise ValueError('invalid session ID')
        if type(self.number) is not int or not 1 <= self.number <= 0xffffffff:
            raise ValueError('invalid turn number')
        if not isinstance(self.payload, bytes) or len(self.payload) > MAX_PAYLOAD:
            raise ValueError('invalid payload')
        return HEADER.pack(self.session_id, self.number, len(self.payload)) + self.payload

    @classmethod
    def decode(cls, raw):
        if len(raw) < HEADER.size:
            raise ValueError('truncated header')
        sid, number, length = HEADER.unpack_from(raw)
        if len(raw) != HEADER.size + length:
            raise ValueError('invalid frame length')
        turn = cls(sid, number, bytes(raw[HEADER.size:]))
        turn.encode()
        return turn

class DialogueReader:
    def __init__(self):
        self.pending = bytearray()
        self.failed = False

    def feed(self, chunk):
        if self.failed or not isinstance(chunk, bytes):
            raise ValueError('invalid dialogue stream')
        turns = []
        try:
            for byte in chunk:
                self.pending.append(byte)
                if len(self.pending) >= HEADER.size:
                    length = HEADER.unpack_from(self.pending)[2]
                    if length > MAX_PAYLOAD:
                        raise ValueError('oversized frame')
                    if len(self.pending) == HEADER.size + length:
                        turns.append(Turn.decode(self.pending))
                        self.pending.clear()
        except ValueError:
            self.failed = True
            self.pending.clear()
            raise
        return turns

    def finish(self):
        if self.failed or self.pending:
            self.failed = True
            self.pending.clear()
            raise ValueError('incomplete dialogue stream')

@dataclass(frozen=True)
class Context:
    number: int = 0
    request: bytes = b''
    reply: bytes = b''

class DialogueMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._dialogues = {}

    def _expire(self, now):
        expired = super()._expire(now)
        for sid in expired:
            self._dialogues.pop(sid, None)
        return expired

    def handle(self, owner, request):
        reply = super().handle(owner, request)
        if reply.op == Op.CLOSED:
            self._dialogues.pop(request.session_id, None)
        return reply

    def disconnect(self, owner):
        count = super().disconnect(owner)
        for sid in tuple(self._dialogues):
            if sid not in self._sessions:
                del self._dialogues[sid]
        return count

    def exchange(self, owner, turn, handler):
        turn.encode()
        now = self._now()
        self._expire(now)
        sid = turn.session_id
        session = self._owned(owner, sid) if owner is not None else None
        if session is None:
            raise PermissionError('unknown session')
        context = self._dialogues.get(sid, Context())
        if turn.number == context.number:
            if turn.payload != context.request:
                raise ValueError('conflicting duplicate')
            reply = context.reply
        elif turn.number == context.number + 1:
            reply = handler(context, turn.payload)
            Turn(sid, turn.number, reply).encode()
            self._dialogues[sid] = Context(turn.number, turn.payload, reply)
        else:
            raise ValueError('unexpected turn number')
        self._sessions[sid] = replace(session, last_activity=now)
        return Turn(sid, turn.number, reply)

class DialogueSessions(DialogueMixin, SessionManager):
    pass

class AuthenticatedDialogues(DialogueMixin, AuthenticatedSessions):
    pass

class DialogueEndpoint:
    """Dedicated dialogue stream using an already established owner token."""
    def __init__(self, manager, owner, handler):
        self.manager, self.owner, self.handler = manager, owner, handler
        self.reader = DialogueReader()

    def feed(self, chunk):
        return b''.join(self.manager.exchange(self.owner, turn, self.handler).encode()
                        for turn in self.reader.feed(chunk))

if __name__ == '__main__':
    manager = DialogueSessions()
    owner = object()
    sid = manager.handle(owner, Message(Op.OPEN)).session_id
    for n, payload in enumerate((b'hello', b'world'), 1):
        reply = manager.exchange(owner, Turn(sid, n, payload), lambda ctx, p: ctx.request + b' ' + p if ctx.number else p)
        print(reply.payload.decode())
