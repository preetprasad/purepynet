import unittest
from parser_budget import ParserBudget
from purepycontrol import ControlCodec
from data_format import decode, Format
import hmac
from custom_protocol import wrap

class BudgetTests(unittest.TestCase):
    def test_depth_boundary(self):
        p = ParserBudget(max_depth=2)
        self.assertEqual(p.loads(b'[[0]]'), [[0]])
        with self.assertRaises(ValueError): p.loads(b'[[[0]]]')
    def test_quoted_delimiters(self):
        self.assertEqual(ParserBudget(max_depth=1).loads(br'["[[\"}}"]'), ['[["}}'])
    def test_bytes(self):
        with self.assertRaises(ValueError): ParserBudget(max_bytes=2).loads(b'123')
    def test_tokens(self):
        with self.assertRaises(ValueError): ParserBudget(max_tokens=4).loads(b'[1,2]')
    def test_numbers(self):
        for raw in (b'1234', b'NaN', b'1e999', b'Infinity'):
            with self.subTest(raw=raw), self.assertRaises(ValueError): ParserBudget(max_number_chars=3).loads(raw)
    def test_malformed(self):
        for raw in (b'}', b'[', b'"abc', b'[1,]', b'\xff'):
            with self.subTest(raw=raw), self.assertRaises(ValueError): ParserBudget().loads(raw)
    def test_authenticated_deep_control(self):
        codec = ControlCodec(b'k'*32, b's'*16)
        header = b's'*16 + b'\x00' + bytes(8)
        body = b'{"x":'+b'['*100+b'0'+b']'*100+b'}'
        wire = wrap(43, header, body+hmac.digest(codec.key,b'PPC1'+header+body,'sha256'))
        with self.assertRaises(ValueError): codec.decode(wire,0)
    def test_format_deep(self):
        with self.assertRaises(ValueError): decode(bytes([Format.JSON])+b'['*100+b'0'+b']'*100)
    def test_budget_reusable(self):
        p = ParserBudget(max_depth=1)
        with self.assertRaises(ValueError): p.loads(b'[[0]]')
        self.assertEqual(p.loads(b'[0]'), [0])
