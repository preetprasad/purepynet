import unittest
from rest_service import RestService, request, response, MAX_KEYS, MAX_VALUE
from dialogue import DialogueSessions, Turn, DialogueReader
from session import Message, Op


class RestTests(unittest.TestCase):
    def setUp(self):
        self.service = RestService()

    def call(self, wire, context=None):
        return response(self.service.handle(context, wire))

    def test_create_read_update(self):
        self.assertEqual(self.call(request('GET', b'a')), (404, b''))
        self.assertEqual(self.call(request('POST', b'a', b'old')), (201, b''))
        self.assertEqual(self.call(request('POST', b'a', b'new')), (200, b''))
        self.assertEqual(self.call(request('GET', b'a')), (200, b'new'))

    def test_binary_and_empty(self):
        for value in (bytes(range(256)), b'', b'a=b\n\x00'):
            self.call(request('POST', b'a', value))
            self.assertEqual(self.call(request('GET', b'a')), (200, value))

    def test_stateless_context(self):
        self.call(request('POST', b'a', b'x'), object())
        self.assertEqual(self.call(request('GET', b'a'), object()), (200, b'x'))

    def test_malformed(self):
        for wire in (None, b'', b'GET', b'GET ../x', b'POST a', b'POST =x', b'GET a\n', b'x'*4097):
            self.assertEqual(self.call(wire), (400, b''))
        self.assertEqual(self.call(b'DELETE a'), (405, b''))

    def test_limits(self):
        key = b'a'*64
        value = b'x'*MAX_VALUE
        self.assertEqual(self.call(request('POST', key, value)), (201, b''))
        self.assertEqual(self.call(request('GET', key)), (200, value))
        self.assertEqual(self.call(b'POST a='+value+b'x'), (400, b''))
        for i in range(MAX_KEYS-1):
            self.call(request('POST', str(i).encode(), b''))
        self.assertEqual(self.call(request('POST', b'extra', b'')), (507, b''))
        self.assertEqual(self.call(request('POST', key, b'')), (200, b''))

    def test_validation(self):
        for args in [('GET', b''), ('GET', b'a', b''), ('POST', b'a'), ('POST', b'a', b'x'*4001)]:
            with self.assertRaises(ValueError):
                request(*args)
        for wire in (b'', b'\x00\x00', b'\x00\xc8'+b'x'*4095):
            with self.assertRaises(ValueError):
                response(wire)

    def test_dialogue(self):
        manager = DialogueSessions()
        owner = object()
        sid = manager.handle(owner, Message(Op.OPEN)).session_id
        turn = Turn(sid, 1, request('POST', b'a', b'x'))
        reader = DialogueReader()
        wire = turn.encode()
        self.assertEqual(reader.feed(wire[:10]), [])
        parsed = reader.feed(wire[10:])[0]
        reader.finish()
        reply = manager.exchange(owner, parsed, self.service.handle)
        self.assertEqual(response(reply.payload), (201, b''))
        self.assertEqual(manager.exchange(owner, parsed, self.service.handle), reply)
        reply = manager.exchange(owner, Turn(sid, 2, request('GET', b'a')), self.service.handle)
        self.assertEqual(response(reply.payload), (200, b'x'))
