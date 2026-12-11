import unittest
from presentation import Encoding, encode, decode
from dialogue import DialogueSessions, Turn, DialogueReader
from session import Message, Op

class PresentationTests(unittest.TestCase):
    def test_unicode(self):
        for value in ['', 'नमस्ते 世界 🐕', '\x00']:
            self.assertEqual(decode(encode(value, Encoding.UTF8)), (Encoding.UTF8, value))
    def test_binary(self):
        for mode in (Encoding.BINARY, Encoding.BASE64):
            for value in (b'', bytes(range(256))):
                self.assertEqual(decode(encode(value, mode)), (mode, value))
    def test_known_wire(self):
        self.assertEqual(encode(b'foo', Encoding.BASE64), b'\x03Zm9v')
        self.assertEqual(encode('a', Encoding.UTF8), b'\x01a')
    def test_invalid_wire(self):
        for wire in (b'', b'\x04', b'\x01\xff', b'\x03Zg', b'\x03Zh==', b'\x03Zg==\n', b'\x03!!!!'):
            with self.subTest(wire=wire), self.assertRaises(ValueError):
                decode(wire)
    def test_types(self):
        for value, mode in ((b'a', Encoding.UTF8), ('a', Encoding.BINARY), ('a', Encoding.BASE64)):
            with self.assertRaises(TypeError): encode(value, mode)
        with self.assertRaises(TypeError): decode('a')
    def test_limits(self):
        for mode, good, bad in ((Encoding.BINARY,b'x'*4095,b'x'*4096),(Encoding.UTF8,'é'*2047,'é'*2048),(Encoding.BASE64,b'x'*3069,b'x'*3070)):
            self.assertEqual(decode(encode(good,mode)),(mode,good))
            with self.assertRaises(ValueError): encode(bad,mode)
        with self.assertRaises(ValueError): decode(b'\x02'+b'x'*4096)
    def test_dialogue_integration(self):
        manager = DialogueSessions()
        owner = object()
        sid = manager.handle(owner, Message(Op.OPEN)).session_id
        wire = Turn(sid, 1, encode('世界', Encoding.UTF8)).encode()
        reader = DialogueReader()
        self.assertEqual(reader.feed(wire[:9]), [])
        request, = reader.feed(wire[9:])
        def handler(context, payload):
            mode, value = decode(payload)
            return encode(value+'!', mode)
        reply = manager.exchange(owner, request, handler)
        self.assertEqual(decode(reply.payload), (Encoding.UTF8, '世界!'))
        self.assertEqual(manager.exchange(owner, request, handler), reply)
