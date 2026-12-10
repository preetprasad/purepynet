import unittest
from data_format import Format, encode, decode, translate
from dialogue import DialogueSessions, DialogueReader, Turn
from session import Message, Op
from encryption import ManualKey
from presentation import Encoding


class FormatTests(unittest.TestCase):
    def test_all_pairs(self):
        data = {'Network': {'Host': '世界 & < > % # ; =', 'empty': ''}, 'Other': {}}
        for source in Format:
            for target in Format:
                self.assertEqual(decode(translate(encode(data, source), target)), (target, data))

    def test_empty(self):
        for mode in Format:
            self.assertEqual(decode(encode({}, mode)), (mode, {}))

    def test_invalid_model(self):
        for data in ([], {'DEFAULT': {}}, {'x': {'a': 1}}, {'x': {'a': ' a'}}, {'x': {'a': 'a\nb'}}, {'x': {'a': '\x00'}}, {'x y': {}}):
            for mode in Format:
                with self.assertRaises(ValueError): encode(data, mode)

    def test_invalid_documents(self):
        for wire in (b'\x01{"a":{},"a":{}}', b'\x01{"a":{"b":1}}', b'\x02[DEFAULT]\na=b', b'\x02[x]\na=b\na=c', b'\x03<!DOCTYPE config [<!ENTITY x "abc">]><config/>', b'\x03<config><bad/></config>', b'\x03<config><section name="x"><option name="a"><nested/></option></section></config>', b'\x03<config><section name="x"/><section name="x"/></config>'):
            with self.assertRaises(ValueError): decode(wire)

    def test_bounds(self):
        for wire in (b'', b'\xff', b'\x01\xff', b'\x01'+b' '*4096):
            with self.assertRaises(ValueError): decode(wire)
        with self.assertRaises(ValueError): encode({'x': {'a': 'a'*4096}}, Format.JSON)
        with self.assertRaises(TypeError): decode('text')

    def test_dialogue_stack(self):
        manager = DialogueSessions()
        owner = object()
        sid = manager.handle(owner, Message(Op.OPEN)).session_id
        key = ManualKey(b'example')
        data = {'x': {'a': 'hello'*100}}
        request = Turn(sid, 1, key.encode(encode(data, Format.JSON), Encoding.BINARY))
        reader = DialogueReader()
        wire = request.encode()
        self.assertEqual(reader.feed(wire[:12]), [])
        request, = reader.feed(wire[12:])
        def handler(context, payload):
            return key.encode(translate(key.decode(payload)[1], Format.XML), Encoding.BINARY)
        reply = manager.exchange(owner, request, handler)
        self.assertEqual(decode(key.decode(reply.payload)[1]), (Format.XML, data))
        self.assertEqual(manager.exchange(owner, request, handler), reply)
