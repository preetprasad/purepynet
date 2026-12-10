"""Tier 4.1: bounded, connection-owned logical sessions over a byte stream."""
from dataclasses import dataclass
from enum import IntEnum
import math
import secrets
import time

ID_SIZE = 16
MESSAGE_SIZE = 1 + ID_SIZE
ZERO_ID = bytes(ID_SIZE)


class Op(IntEnum):
    OPEN = 1
    OPENED = 2
    KEEPALIVE = 3
    ALIVE = 4
    CLOSE = 5
    CLOSED = 6
    UNKNOWN = 7
    FULL = 8


@dataclass(frozen=True)
class Message:
    op: Op
    session_id: bytes = ZERO_ID

    def encode(self):
        op = Op(self.op)
        if not isinstance(self.session_id, bytes) or len(self.session_id) != ID_SIZE:
            raise ValueError('expected 16-byte session ID')
        if (self.session_id == ZERO_ID) != (op in (Op.OPEN, Op.FULL)):
            raise ValueError('invalid session ID for opcode')
        return bytes([op]) + self.session_id

    @classmethod
    def decode(cls, raw):
        if len(raw) != MESSAGE_SIZE:
            raise ValueError('invalid session message length')
        msg = cls(Op(raw[0]), bytes(raw[1:]))
        msg.encode()
        return msg


class MessageReader:
    """Fixed-length incremental parser. On malformed input, abandon stream."""
    def __init__(self):
        self._pending = bytearray()
        self._failed = False

    def feed(self, chunk):
        if self._failed:
            raise ValueError('session stream invalid')
        if not isinstance(chunk, bytes):
            raise TypeError('expected bytes')
        messages = []
        for byte in chunk:
            self._pending.append(byte)
            if len(self._pending) == MESSAGE_SIZE:
                try:
                    messages.append(Message.decode(self._pending))
                except ValueError:
                    self._failed = True
                    self._pending.clear()
                    raise
                self._pending.clear()
        return messages

    def finish(self):
        if self._failed or self._pending:
            self._failed = True
            self._pending.clear()
            raise ValueError('incomplete or invalid session stream')


@dataclass(frozen=True)
class Session:
    session_id: bytes
    owner: object
    created_at: float
    last_activity: float


class SessionManager:
    """Single-threaded registry. Owner is a trusted local connection token.

    Expiration is lazy or explicit; no timers or network authentication.
    """
    def __init__(self, timeout=30, capacity=64, *, clock=time.monotonic,
                 id_factory=None):
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or timeout <= 0:
            raise ValueError('timeout must be positive and finite')
        if type(capacity) is not int or capacity < 1:
            raise ValueError('capacity must be positive')
        self.timeout = timeout
        self.capacity = capacity
        self._clock = clock
        self._id_factory = id_factory or (lambda: secrets.token_bytes(ID_SIZE))
        self._sessions = {}
        self._last_time = None

    def _now(self):
        now = self._clock()
        if not math.isfinite(now) or (self._last_time is not None and now < self._last_time):
            raise ValueError('clock must be finite and nondecreasing')
        self._last_time = now
        return now

    def _expire(self, now):
        expired = [sid for sid, session in self._sessions.items()
                   if now - session.last_activity >= self.timeout]
        for sid in expired:
            del self._sessions[sid]
        return tuple(expired)

    def expire(self):
        return self._expire(self._now())

    @property
    def active_count(self):
        self.expire()
        return len(self._sessions)

    def _owned(self, owner, sid):
        session = self._sessions.get(sid)
        return session if session is not None and session.owner is owner else None

    def handle(self, owner, request):
        """Process a request; wrong-owner and missing IDs are indistinguishable."""
        request.encode()
        if owner is None or request.op not in (Op.OPEN, Op.KEEPALIVE, Op.CLOSE):
            raise ValueError('invalid session request or owner')
        now = self._now()
        self._expire(now)
        if request.op == Op.OPEN:
            if len(self._sessions) >= self.capacity:
                return Message(Op.FULL)
            for _ in range(32):
                sid = self._id_factory()
                if not isinstance(sid, bytes) or len(sid) != ID_SIZE:
                    raise ValueError('invalid ID generator output')
                if sid != ZERO_ID and sid not in self._sessions:
                    self._sessions[sid] = Session(sid, owner, now, now)
                    return Message(Op.OPENED, sid)
            raise RuntimeError('could not allocate unique session ID')
        sid = request.session_id
        session = self._owned(owner, sid)
        if session is None:
            return Message(Op.UNKNOWN, sid)
        if request.op == Op.CLOSE:
            del self._sessions[sid]
            return Message(Op.CLOSED, sid)
        self._sessions[sid] = Session(sid, owner, session.created_at, now)
        return Message(Op.ALIVE, sid)

    def disconnect(self, owner):
        """Release all sessions owned by a disconnected transport endpoint."""
        self.expire()
        owned = [sid for sid, session in self._sessions.items() if session.owner is owner]
        for sid in owned:
            del self._sessions[sid]
        return len(owned)


class SessionEndpoint:
    """One transport stream; feed ordered TCP application bytes, get replies."""
    def __init__(self, manager):
        self.manager = manager
        self.owner = object()
        self.reader = MessageReader()
        self.closed = False

    def feed(self, chunk):
        if self.closed:
            raise ValueError('session endpoint closed')
        try:
            return b''.join(self.manager.handle(self.owner, msg).encode()
                            for msg in self.reader.feed(chunk))
        except (ValueError, RuntimeError, TypeError):
            self.disconnect()
            raise

    def disconnect(self):
        if not self.closed:
            self.closed = True
            return self.manager.disconnect(self.owner)
        return 0


def demo():
    from tcp import Connection
    client = Connection('192.0.2.2', '192.0.2.1', 49152, 9000, 100, flow_control=True)
    server = Connection('192.0.2.1', '192.0.2.2', 9000, 49152, 200, passive=True, flow_control=True)
    server.receive(client.receive(server.receive(client.connect())))
    endpoint = SessionEndpoint(SessionManager())

    def exchange(message):
        raw = message.encode()
        replies = b''
        for chunk in (raw[:5], raw[5:]):
            client.receive(server.receive(client.send_data(chunk)))
            replies += endpoint.feed(server.read())
            client.receive(server.window_update())
        server.receive(client.receive(server.send_data(replies)))
        reply = Message.decode(client.read())
        server.receive(client.window_update())
        return reply

    opened = exchange(Message(Op.OPEN))
    print(opened.op.name, opened.session_id.hex())
    print(exchange(Message(Op.KEEPALIVE, opened.session_id)).op.name)
    print(exchange(Message(Op.CLOSE, opened.session_id)).op.name)
    endpoint.disconnect()
    client.receive(server.receive(client.close()))
    server.receive(client.receive(server.close()))
    client.expire_time_wait()


if __name__ == '__main__':
    demo()
