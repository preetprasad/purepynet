import unittest
from slotted_aloha import SlottedAloha


class SlottedAlohaTests(unittest.TestCase):
    def test_collision_and_adjacent_slots(self):
        c = SlottedAloha(4)
        c.transmit('a', b'a', 0)
        c.transmit('b', b'b', 0)
        c.transmit('c', b'c', 4)
        self.assertEqual([f['collided'] for f in c.results()], [True, True])
        c.advance(7)
        self.assertEqual(c.results(), [])
        c.advance(8)
        self.assertFalse(c.results()[0]['collided'])

    def test_alignment_and_no_mutation(self):
        c = SlottedAloha(4)
        c.transmit('a', b'a', 0)
        for tick, duration in [(1, None), (4, 3), (4, True), (True, None), (-4, None)]:
            with self.assertRaises(ValueError):
                c.transmit('b', b'b', tick, duration)
        self.assertEqual(c.now, 0)
        c.advance(4)
        self.assertFalse(c.results()[0]['collided'])

    def test_slot_rounding_and_validation(self):
        for value in (0, -1, True, 1.5):
            with self.assertRaises(ValueError):
                SlottedAloha(value)
        c = SlottedAloha(4)
        self.assertEqual([c.next_slot(t) for t in range(6)], [0, 4, 4, 4, 4, 8])
        c.advance(3)
        with self.assertRaises(ValueError):
            c.next_slot(2)

    def test_binary_frame_integration(self):
        import socket
        from protocol_utils import FrameReader, encode_frame
        c = SlottedAloha(2)
        payload = bytes(range(256))
        c.transmit('a', encode_frame(payload, binary=True), c.next_slot(1))
        c.advance(4)
        frame = c.results()[0]
        self.assertFalse(frame['collided'])
        left, right = socket.socketpair()
        with left, right:
            left.sendall(frame['payload'])
            self.assertEqual(FrameReader(right, binary=True).read_frame().payload, payload)
