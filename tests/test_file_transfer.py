import unittest
from file_transfer import FileService, request, response, MAX_FILE, MAX_FILES
from dialogue import DialogueSessions, Turn, DialogueReader
from session import Message, Op


class FileTransferTests(unittest.TestCase):
    def setUp(self):
        self.service = FileService()

    def call(self, command, name=None, data=b''):
        return response(self.service.handle(None, request(command, name, data)))

    def test_binary(self):
        data = bytes(range(256)) * 10
        self.assertEqual(self.call('PUT', b'a', data), b'')
        self.assertEqual(self.call('GET', b'a'), data)

    def test_list_and_overwrite(self):
        self.assertEqual(self.call('LIST'), b'')
        self.call('PUT', b'z', b'old')
        self.call('PUT', b'a', b'')
        self.call('PUT', b'z', b'new')
        self.assertEqual(self.call('LIST'), b'a\nz')
        self.assertEqual(self.call('GET', b'z'), b'new')
        self.assertEqual(self.call('GET', b'a'), b'')

    def test_missing(self):
        with self.assertRaisesRegex(ValueError, 'not found'):
            self.call('GET', b'absent')

    def test_invalid(self):
        for wire in (b'PUT ../x\nabc', b'GET /x', b'PUT x', b'PUT x\n'+b'x'*4001, b'LIST x', b'GET x\n', b''):
            with self.subTest(wire=wire[:20]), self.assertRaises(ValueError):
                response(self.service.handle(None, wire))
        self.assertEqual(self.call('LIST'), b'')
        for name in (b'../x', b'.', b'a/b', b'a\\b', b'a\x00'):
            with self.assertRaises(ValueError):
                request('GET', name)

    def test_boundary(self):
        name = b'a'*64
        data = b'\xff'*MAX_FILE
        self.call('PUT', name, data)
        self.assertEqual(self.call('GET', name), data)
        with self.assertRaises(ValueError):
            request('PUT', name, data+b'x')

    def test_capacity(self):
        for i in range(MAX_FILES):
            self.call('PUT', str(i).encode(), b'')
        with self.assertRaisesRegex(ValueError, 'storage full'):
            self.call('PUT', b'extra', b'')
        self.call('PUT', b'0', b'updated')
        self.assertEqual(self.call('GET', b'0'), b'updated')

    def test_dialogue(self):
        manager = DialogueSessions()
        owner = object()
        sid = manager.handle(owner, Message(Op.OPEN)).session_id
        data = b'\x00\xff\nPUT x\n'
        turn = Turn(sid, 1, request('PUT', b'a', data))
        reader = DialogueReader()
        wire = turn.encode()
        self.assertEqual(reader.feed(wire[:10]), [])
        parsed = reader.feed(wire[10:])[0]
        reader.finish()
        reply = manager.exchange(owner, parsed, self.service.handle)
        self.assertEqual(response(reply.payload), b'')
        self.assertEqual(manager.exchange(owner, parsed, self.service.handle), reply)
        reply = manager.exchange(owner, Turn(sid, 2, request('GET', b'a')), self.service.handle)
        self.assertEqual(response(reply.payload), data)

    def test_response_validation(self):
        for wire in (b'', b'\x02', b'\x00'+b'x'*4096):
            with self.assertRaises(ValueError):
                response(wire)
