import json
import unittest
from chat import ChatService, request, MAX_QUEUE, MAX_ROOMS, MAX_USERS
from dialogue import DialogueSessions, Turn, DialogueReader
from session import Message, Op


class ChatTests(unittest.TestCase):
    def setUp(self):
        self.service = ChatService()
        self.a, self.b, self.c = [self.service.connect(n) for n in ('alice', 'bob', 'carol')]

    def call(self, endpoint, command, **fields):
        return json.loads(endpoint(None, request(command, **fields)))

    def join(self, *endpoints):
        for endpoint in endpoints:
            self.assertEqual(self.call(endpoint, 'JOIN', room='general')['status'], 'ok')

    def test_room_isolation(self):
        self.join(self.a, self.b)
        self.assertEqual(self.call(self.a, 'SEND', target='general', text='hi')['delivered'], 1)
        self.assertEqual(self.call(self.b, 'POLL')['message']['sender'], 'alice')
        self.assertIsNone(self.call(self.c, 'POLL')['message'])
        self.assertIsNone(self.call(self.a, 'POLL')['message'])

    def test_private_fifo(self):
        for text in ('你好', 'second'):
            self.call(self.a, 'PRIVATE', target='bob', text=text)
        for text in ('你好', 'second'):
            self.assertEqual(self.call(self.b, 'POLL')['message']['text'], text)
        self.assertIsNone(self.call(self.c, 'POLL')['message'])
        self.assertEqual(self.call(self.a, 'PRIVATE', target='nobody', text='x')['status'], 'not_found')

    def test_leave_and_disconnect(self):
        self.join(self.a, self.b)
        self.call(self.b, 'LEAVE', room='general')
        self.assertEqual(self.call(self.b, 'SEND', target='general', text='x')['status'], 'not_member')
        self.service.disconnect('alice')
        new = self.service.connect('alice')
        self.assertEqual(self.call(self.a, 'POLL')['status'], 'disconnected')
        self.assertEqual(self.call(new, 'SEND', target='general', text='x')['status'], 'not_member')

    def test_atomic_backpressure(self):
        self.join(self.a, self.b, self.c)
        for _ in range(MAX_QUEUE):
            self.call(self.a, 'PRIVATE', target='bob', text='x')
        self.assertEqual(self.call(self.a, 'SEND', target='general', text='y')['status'], 'full')
        self.assertIsNone(self.call(self.c, 'POLL')['message'])
        self.call(self.b, 'POLL')
        self.assertEqual(self.call(self.a, 'SEND', target='general', text='y')['delivered'], 2)

    def test_invalid(self):
        for wire in (None, b'[]', b'{}', b'{"command":"POLL","command":"POLL"}', b'x'*4097, request('PRIVATE', target='bob', text='x'*513), request('PRIVATE', target='bob', text='x', sender='carol'), b'{"command":"PRIVATE","target":"bob","text":"\\ud800"}'):
            self.assertEqual(json.loads(self.a(None, wire))['status'], 'bad_request')

    def test_capacity(self):
        for i in range(MAX_USERS-3):
            self.service.connect('u'+str(i))
        with self.assertRaises(ValueError):
            self.service.connect('extra')
        for i in range(MAX_ROOMS):
            self.call(self.a, 'JOIN', room='r'+str(i))
        self.assertEqual(self.call(self.a, 'JOIN', room='extra')['status'], 'full')
        self.call(self.a, 'LEAVE', room='r0')
        self.assertEqual(self.call(self.a, 'JOIN', room='extra')['status'], 'ok')

    def test_dialogue_replay(self):
        manager = DialogueSessions()
        owner = object()
        sid = manager.handle(owner, Message(Op.OPEN)).session_id
        turn = Turn(sid, 1, request('PRIVATE', target='bob', text='hello'))
        reader = DialogueReader()
        raw = turn.encode()
        self.assertEqual(reader.feed(raw[:9]), [])
        parsed = reader.feed(raw[9:])[0]
        reader.finish()
        reply = manager.exchange(owner, parsed, self.a)
        self.assertEqual(manager.exchange(owner, parsed, self.a), reply)
        self.assertEqual(self.call(self.b, 'POLL')['message']['text'], 'hello')
        self.assertIsNone(self.call(self.b, 'POLL')['message'])

    def test_unicode_boundary(self):
        self.assertEqual(self.call(self.a, 'PRIVATE', target='bob', text='\x00'*512)['status'], 'ok')
        self.assertEqual(self.call(self.b, 'POLL')['message']['text'], '\x00'*512)
        self.assertEqual(self.call(self.a, 'PRIVATE', target='bob', text='é'*257)['status'], 'bad_request')
