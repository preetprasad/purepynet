import unittest
from protocol_fuzzer import mutations, fuzz, MAX_SIZE, OPERATIONS
from custom_protocol import wrap, unwrap
from ipv4 import IPv4Packet
from udp import Datagram, encapsulate, decapsulate


class FuzzerTests(unittest.TestCase):
    def test_reproducibility(self):
        a = list(mutations(b'abcdef', 42, 100))
        self.assertEqual(a, list(mutations(b'abcdef', 42, 100)))
        self.assertNotEqual(a, list(mutations(b'abcdef', 43, 100)))
        self.assertEqual(set(x[1] for x in a), set(OPERATIONS))
        self.assertEqual([x[0] for x in a], list(range(100)))

    def test_bounds(self):
        for packet in (b'', b'x'*MAX_SIZE):
            self.assertTrue(all(len(w) <= MAX_SIZE for _, _, w in mutations(packet, 42, 30)))
        for args in ((b'x', 0, 1), (b'x', 1, 0), (b'x', 1, 4097), (b'x'*(MAX_SIZE+1), 1, 1)):
            with self.assertRaises(ValueError):
                list(mutations(*args))

    def test_envelope(self):
        def encode(v):
            return wrap(*v[:3], nested=v[3])
        result = fuzz(wrap(42, b'h', b'hello'), unwrap, encode, seed=42, cases=256)
        self.assertFalse(result['failures'])
        self.assertGreater(result['rejected'], 0)
        self.assertEqual(result['accepted']+result['rejected'], 256)

    def test_udp(self):
        def decode(w):
            p = IPv4Packet.decode(w)
            decapsulate(p)
            return p
        wire = encapsulate(Datagram(1, 2, b'hello'), '192.0.2.1', '192.0.2.2').encode()
        result = fuzz(wire, decode, lambda p: p.encode(), seed=42, cases=256)
        self.assertFalse(result['failures'])
        self.assertGreater(result['rejected'], 0)

    def test_crash_corpus(self):
        def decode(w):
            if w != b'abc':
                raise IndexError('synthetic crash')
            return w
        r = fuzz(b'abc', decode, bytes, seed=42, cases=30)
        self.assertTrue(r['failures'])
        self.assertEqual(r, fuzz(b'abc', decode, bytes, seed=42, cases=30))
        for f in r['failures']:
            self.assertEqual(f['wire'], list(mutations(b'abc', 42, 30))[f['index']][2])
            self.assertEqual(f['reason'], 'decode:IndexError')

    def test_roundtrip_failure(self):
        r = fuzz(b'abc', bytes, lambda w: b'abc', seed=42, cases=30)
        self.assertTrue(r['failures'])
        self.assertTrue(all(f['reason']=='noncanonical round trip' for f in r['failures']))

    def test_encoder_failure(self):
        def encode(w):
            if w != b'abc':
                raise ValueError('synthetic encoder failure')
            return w
        r = fuzz(b'abc', bytes, encode, seed=42, cases=30)
        self.assertTrue(r['failures'])
        self.assertTrue(all(f['reason']=='encode:ValueError' for f in r['failures']))

    def test_invalid_seed(self):
        with self.assertRaises(ValueError):
            fuzz(b'abc', bytes, lambda w: b'', cases=1)
