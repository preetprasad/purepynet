import unittest
from custom_protocol import build, parse, wrap, unwrap, checksum, MAX_DEPTH, MAX_PACKET
from protocol_utils import crc32
from server_replication import ReplicatedServer


class CustomProtocolTests(unittest.TestCase):
    def test_nested_binary_roundtrip(self):
        layers = [(1,b'eth'), (2,b'ip'), (3,b'tcp'), (4,b'app')]
        payload = bytes(range(256))
        self.assertEqual(parse(build(layers,payload)), (tuple(layers),payload))
        self.assertEqual(parse(build([(255,b'')],b'')), (((255,b''),),b''))

    def test_crc_and_malformed(self):
        self.assertEqual(checksum(b'123456789'), 0xcbf43926)
        self.assertEqual(checksum(bytes(range(256))), crc32(bytes(range(256))))
        packet = build([(1,b'')],b'abc')
        for i in range(len(packet)):
            damaged = bytearray(packet); damaged[i] ^= 1
            with self.assertRaises(ValueError): parse(bytes(damaged))
        for bad in (packet[:-1], packet+b'x', b''):
            with self.assertRaises(ValueError): parse(bad)

    def test_bounds(self):
        self.assertEqual(len(wrap(1,b'',b'x'*(MAX_PACKET-14))),MAX_PACKET)
        for args in ((0,b'',b''),(1,b'',b'x'*(MAX_PACKET-13)),(1,'bad',b'')):
            with self.assertRaises(ValueError): wrap(*args)
        layers = [(1,b'')]*MAX_DEPTH
        self.assertEqual(len(parse(build(layers,b''))[0]),MAX_DEPTH)
        with self.assertRaises(ValueError): build(layers+[(1,b'')],b'')
        with self.assertRaises(ValueError): parse(wrap(1,b'',build(layers,b''),nested=True))
        with self.assertRaises(ValueError): parse(wrap(1,b'',b'bad',nested=True))

    def test_replication_integration(self):
        cluster = ReplicatedServer()
        packet = build([(1,b'eth'),(4,b'app')],b'\x00\xff')
        worker = cluster.submit('alice',packet)
        cluster.fail(0)
        client, received = cluster.take(worker)
        self.assertEqual(client,'alice')
        self.assertEqual(parse(received),parse(packet))
