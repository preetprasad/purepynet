import unittest
import random
import zlib
from compression import compress, decompress, encode_compressed, decode_compressed
from presentation import Encoding, encode
from dialogue import DialogueSessions, DialogueReader, Turn
from session import Message, Op


class CompressionTests(unittest.TestCase):
    def test_round_trip(self):
        for mode, value in [(Encoding.UTF8, '世界🐕'*100), (Encoding.BINARY, bytes(range(256))), (Encoding.BASE64, b'\x00\xff'*100), (Encoding.UTF8, '')]:
            self.assertEqual(decode_compressed(encode_compressed(value, mode)), (mode, value))

    def test_reduction(self):
        original = encode(b'a'*4095, Encoding.BINARY)
        wire = compress(original)
        self.assertEqual(wire[0], 1)
        self.assertLess(len(wire), len(original))
        self.assertEqual(decompress(wire), original)

    def test_stored(self):
        original = encode(b'x', Encoding.BINARY)
        self.assertEqual(compress(original), b'\x00'+original)
        self.assertEqual(decompress(compress(original)), original)

    def test_incompressible_limit(self):
        rng = random.Random(42)
        data = bytes(rng.randrange(256) for _ in range(4095))
        with self.assertRaises(ValueError):
            compress(encode(data, Encoding.BINARY))
        self.assertEqual(len(compress(encode(data[:-1], Encoding.BINARY))), 4096)

    def test_malformed(self):
        valid = zlib.compress(b'\x02hello')
        for wire in (b'', b'\x00', b'\x02x', b'\x01bad', b'\x01'+valid[:-1], b'\x01'+valid+b'x', b'\x01'+valid+valid, b'\x00\xff', b'\x01'+zlib.compress(b'\xff')):
            with self.subTest(wire=wire), self.assertRaises(ValueError):
                decompress(wire)

    def test_expansion_bound(self):
        with self.assertRaises(ValueError):
            decompress(b'\x01'+zlib.compress(b'\x02'+b'x'*1000000))
        with self.assertRaises(ValueError):
            decompress(b'\x00'+b'x'*4096)

    def test_types_and_invalid_input(self):
        for fn in (compress, decompress):
            with self.assertRaises(TypeError): fn('text')
        with self.assertRaises(ValueError): compress(b'\xff')

    def test_dialogue(self):
        manager = DialogueSessions()
        owner = object()
        sid = manager.handle(owner, Message(Op.OPEN)).session_id
        wire = Turn(sid, 1, encode_compressed('hello '*100, Encoding.UTF8)).encode()
        reader = DialogueReader()
        self.assertEqual(reader.feed(wire[:15]), [])
        request, = reader.feed(wire[15:])
        def handler(context, payload):
            mode, value = decode_compressed(payload)
            return encode_compressed(value.upper(), mode)
        reply = manager.exchange(owner, request, handler)
        self.assertEqual(decode_compressed(reply.payload), (Encoding.UTF8, 'HELLO '*100))
        self.assertEqual(manager.exchange(owner, request, handler), reply)
