import unittest
from encryption import ManualKey, xor_bytes
from presentation import Encoding
from dialogue import DialogueSessions, DialogueReader, Turn
from session import Message, Op


class EncryptionTests(unittest.TestCase):
    def test_known_vector(self):
        self.assertEqual(xor_bytes(b'ABC', b'\x01\x02'), b'@@B')
        self.assertEqual(xor_bytes(b'@@B', b'\x01\x02'), b'ABC')

    def test_manual_key(self):
        self.assertEqual(ManualKey.from_hex('aB00').key, b'\xab\x00')
        self.assertNotIn('ab00', repr(ManualKey.from_hex('ab00')))
        for invalid in ('', 'a', 'gg', 'aa bb', 'ab'*257):
            with self.assertRaises(ValueError): ManualKey.from_hex(invalid)

    def test_types_and_key_bounds(self):
        for key in (b'', b'x'*257):
            with self.assertRaises(ValueError): ManualKey(key)
        with self.assertRaises(TypeError): ManualKey('key')
        with self.assertRaises(TypeError): xor_bytes('data', b'x')
        self.assertEqual(xor_bytes(b'', b'x'*256), b'')

    def test_round_trip(self):
        a, b = ManualKey.from_hex('010203'), ManualKey.from_hex('010203')
        for mode, value in ((Encoding.UTF8, '世界🐕'*100), (Encoding.BINARY, bytes(range(256))), (Encoding.BASE64, b'\x00\xff'), (Encoding.UTF8, '')):
            self.assertEqual(b.decode(a.encode(value, mode)), (mode, value))

    def test_bounds(self):
        key = ManualKey(b'x')
        for wire in (b'', b'x', b'x'*4097):
            with self.assertRaises(ValueError): key.decrypt(wire)
        with self.assertRaises(TypeError): key.decrypt('x')
        with self.assertRaises(ValueError): key.encrypt(b'\xff')
        self.assertEqual(key.decode(key.encode(b'a'*4095, Encoding.BINARY))[1], b'a'*4095)

    def test_wrong_key_example(self):
        wire = ManualKey(b'\x01').encode('hello', Encoding.UTF8)
        with self.assertRaises(ValueError): ManualKey(b'\xff').decode(wire)

    def test_no_integrity_guarantee(self):
        key = ManualKey(b'x')
        wire = key.encode(b'a', Encoding.BINARY)
        changed = wire[:-1] + bytes([wire[-1] ^ 1])
        self.assertEqual(key.decode(changed), (Encoding.BINARY, b'`'))

    def test_dialogue(self):
        client, server = ManualKey(b'example'), ManualKey(b'example')
        manager = DialogueSessions()
        owner = object()
        sid = manager.handle(owner, Message(Op.OPEN)).session_id
        wire = Turn(sid, 1, client.encode('hello '*100, Encoding.UTF8)).encode()
        reader = DialogueReader()
        self.assertEqual(reader.feed(wire[:15]), [])
        request, = reader.feed(wire[15:])
        def handler(context, payload):
            mode, value = server.decode(payload)
            return server.encode(value.upper(), mode)
        reply = manager.exchange(owner, request, handler)
        self.assertEqual(client.decode(reply.payload), (Encoding.UTF8, 'HELLO '*100))
        self.assertEqual(manager.exchange(owner, request, handler), reply)
