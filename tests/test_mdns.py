import unittest
from mdns import *

class MDNSTests(unittest.TestCase):
    def packet(self, ttl=5):
        return announce('_echo._udp.local.', 'node._echo._udp.local.', 'node.local.', 7, b'\xc0\x00\x02\x01', ttl, (b'v=1',))
    def test_query_golden(self):
        self.assertEqual(encode((('a.local.', PTR),)).hex(), '0000000000010000000000000161056c6f63616c00000c0001')
    def test_roundtrip(self):
        response, questions, records = decode(self.packet())
        self.assertTrue(response)
        self.assertEqual(len(records), 4)
        self.assertEqual(records[-1][-1], (b'v=1',))
    def test_compression(self):
        p = bytes.fromhex('0000000000020000000000000161056c6f63616c00000c0001c00c00010001')
        self.assertEqual(decode(p)[1], (('a.local.', PTR), ('a.local.', A)))
    def test_pointer_loop(self):
        with self.assertRaises(ValueError): read_name(b'\xc0\x00', 0)
    def test_truncation(self):
        p = self.packet()
        for i in range(len(p)):
            with self.assertRaises(ValueError): decode(p[:i])
    def test_expiry(self):
        c = Discovery(); c.receive(self.packet()); self.assertEqual(c.lookup('_ECHO._UDP.LOCAL.')[0][1], 7)
        c.advance(5); self.assertEqual(c.lookup('_echo._udp.local.'), ())
    def test_goodbye(self):
        c = Discovery(); c.receive(self.packet()); c.receive(self.packet(0)); c.advance(1)
        self.assertFalse(c.cache)
    def test_refresh(self):
        c = Discovery(); c.receive(self.packet()); c.advance(4); c.receive(self.packet()); c.advance(4)
        self.assertTrue(c.lookup('_echo._udp.local.'))
    def test_atomic(self):
        c = Discovery(); c.receive(self.packet()); before = dict(c.cache)
        with self.assertRaises(ValueError): c.receive(self.packet()[:-1])
        self.assertEqual(c.cache, before)
    def test_limits(self):
        with self.assertRaises(ValueError): name_wire('a'*64+'.')
        with self.assertRaises(ValueError): encode((('a.', A),)*129)
