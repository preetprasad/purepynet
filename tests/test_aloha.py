import unittest
from aloha import PureAloha


class AlohaTests(unittest.TestCase):
    def test_overlap_and_boundary(self):
        c = PureAloha()
        c.transmit('a', b'a', 0, 4)
        c.transmit('b', b'b', 3, 2)
        c.transmit('c', b'c', 5, 1)
        c.advance(6)
        self.assertEqual([f['collided'] for f in c.results()], [True, True, False])
        self.assertEqual(c.results(), [])

    def test_simultaneous_and_nested(self):
        c = PureAloha()
        c.transmit('a', b'a', 0, 10)
        c.transmit('b', b'b', 0, 1)
        c.transmit('c', b'c', 2, 1)
        c.advance(10)
        self.assertEqual([(f['id'], f['collided']) for f in c.results()], [(1, True), (2, True), (0, True)])

    def test_invalid_input_no_mutation(self):
        c = PureAloha()
        c.transmit('a', b'', 2, 2)
        for args in [('b', b'', 1, 1), ('b', b'', 3, 0), ('b', 'x', 3, 1), ('b', b'', True, 1)]:
            with self.assertRaises(ValueError):
                c.transmit(*args)
        self.assertEqual(c.now, 2)
        c.advance(4)
        self.assertFalse(c.results()[0]['collided'])

    def test_existing_frame_integration(self):
        from protocol_utils import FrameReader, encode_frame
        import socket
        # The channel is binary transparent, including reserved bytes.
        c = PureAloha()
        payload = bytes(range(256))
        c.transmit('a', encode_frame(payload, binary=True), 0)
        c.advance(1)
        result = c.results()[0]
        self.assertFalse(result['collided'])
        left, right = socket.socketpair()
        with left, right:
            left.sendall(result['payload'])
            self.assertEqual(FrameReader(right, binary=True).read_frame().payload, payload)
