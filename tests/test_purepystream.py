import unittest
from purepystream import StreamEndpoint, LAYER
from custom_protocol import wrap, unwrap
from fault_injection import FaultInjector

class StreamTests(unittest.TestCase):
    def setUp(self):
        self.a = StreamEndpoint(b'key', 2)
        self.b = StreamEndpoint(b'key', 2)

    def test_reordering_and_window(self):
        p, q = self.a.send(b'a'), self.a.send(b'b')
        chunks, ack = self.b.receive(q)
        self.assertEqual(chunks, ())
        self.a.receive(ack)
        with self.assertRaises(BufferError): self.a.send(b'c')
        chunks, ack = self.b.receive(p)
        self.assertEqual(chunks, (b'a', b'b'))
        self.a.receive(ack)
        self.assertEqual(self.a.retransmit(), ())

    def test_loss_duplicate_and_ack_loss(self):
        p = self.a.send(b'abc')
        injector = FaultInjector(seed=42, drop=1000000)
        self.assertEqual(injector.deliver('a', p)[0], 'dropped')
        self.assertEqual(self.a.retransmit(), (p,))
        self.assertEqual(self.b.receive(p)[0], (b'abc',))
        chunks, ack = self.b.receive(p)
        self.assertEqual(chunks, ())
        self.a.receive(ack)
        self.a.receive(ack)
        self.assertEqual(self.a.retransmit(), ())

    def test_compression_binary(self):
        p = self.a.send(b'\x00'*1024)
        self.assertEqual(unwrap(p)[1][1], 1)
        self.assertLess(len(p), 50)
        self.assertEqual(self.b.receive(p)[0], (b'\x00'*1024,))
        raw = bytes(range(256))
        q = self.a.send(raw)
        self.assertEqual(unwrap(q)[1][1], 0)
        self.assertEqual(self.b.receive(q)[0], (raw,))

    def test_invalid_and_corruption(self):
        p = self.a.send(b'hello')
        with self.assertRaises(ValueError): self.b.receive(p[:-1]+bytes((p[-1]^1,)))
        with self.assertRaises(ValueError): self.a.receive(wrap(LAYER,b'\x01\x00\x00\x00\x00\x02',b''))
        self.assertEqual(self.a.retransmit(), (p,))
        self.assertEqual(self.b.receive(p)[0], (b'hello',))

    def test_outside_window(self):
        far = wrap(LAYER,b'\x00\x00\x00\x00\x00\x02',b'x')
        self.assertEqual(self.b.receive(far), ((),None))

    def test_invalid_rle(self):
        # XOR of zero run length with first key byte.
        p = wrap(LAYER,b'\x00\x01\x00\x00\x00\x00',b'ke')
        with self.assertRaises(ValueError): self.b.receive(p)
        self.assertEqual(self.b.receive(self.a.send(b'ok'))[0], (b'ok',))
