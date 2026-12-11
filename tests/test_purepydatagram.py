import unittest
from custom_protocol import wrap
from fault_injection import FaultInjector
from purepydatagram import (DatagramBroker, encode, decode, SUBSCRIBE, UNSUBSCRIBE,
                           PUBLISH, DELIVERY, MAX_CLIENTS, MAX_TOPICS, MAX_QUEUE,
                           MAX_PAYLOAD, MAX_TOPIC)
from udp import Datagram, encapsulate, decapsulate
from ipv4 import IPv4Packet


class DatagramTests(unittest.TestCase):
    def setUp(self):
        self.broker = DatagramBroker()
        for client in ('pub', 'a', 'b'):
            self.broker.connect(client)

    def send(self, client, kind, topic='a/b', payload=b'', **kw):
        return self.broker.handle(client, encode(kind, topic, payload, **kw))

    def test_fanout_fifo_exact_topic_and_unsubscribe(self):
        self.send('a', SUBSCRIBE)
        self.send('a', SUBSCRIBE)
        self.send('b', SUBSCRIBE, 'a')
        self.assertEqual(self.send('pub', PUBLISH, payload=b'\x00\xff'), 1)
        self.assertEqual(self.send('pub', PUBLISH, payload=b''), 1)
        self.assertIsNone(self.broker.poll('b'))
        self.send('a', UNSUBSCRIBE)
        self.assertEqual(self.send('pub', PUBLISH, payload=b'x'), 0)
        self.assertEqual(decode(self.broker.poll('a')), (DELIVERY, 'a/b', b'\x00\xff', False))
        self.assertEqual(decode(self.broker.poll('a'))[2], b'')
        self.assertIsNone(self.broker.poll('a'))
        self.assertEqual(self.broker.stats()['topics'], 1)

    def test_retention_replacement_clear_and_disconnect(self):
        self.send('pub', PUBLISH, payload=b'old', retain=True)
        self.send('pub', PUBLISH, payload=b'new', retain=True)
        self.send('pub', PUBLISH, payload=b'ephemeral')
        self.assertEqual(self.send('a', SUBSCRIBE), 1)
        self.assertEqual(decode(self.broker.poll('a')), (DELIVERY, 'a/b', b'new', True))
        self.assertEqual(self.send('a', SUBSCRIBE), 0)
        self.assertEqual(self.send('pub', PUBLISH, retain=True), 1)
        self.assertEqual(decode(self.broker.poll('a')), (DELIVERY, 'a/b', b'', False))
        self.assertEqual(self.send('b', SUBSCRIBE), 0)
        self.broker.disconnect('a')
        self.broker.disconnect('b')
        self.assertEqual(self.broker.stats()['topics'], 0)
        self.broker.connect('a')
        self.assertIsNone(self.broker.poll('a'))

    def test_bounded_queue_and_duplicate_publications(self):
        self.send('a', SUBSCRIBE)
        for _ in range(MAX_QUEUE):
            self.assertEqual(self.send('pub', PUBLISH, payload=b'x'), 1)
        self.send('b', SUBSCRIBE)
        self.assertEqual(self.send('pub', PUBLISH, payload=b'y', retain=True), 1)
        self.assertEqual(self.broker.stats()['dropped'], 1)
        self.assertEqual(decode(self.broker.poll('b'))[2:], (b'y', False))
        self.assertEqual([decode(self.broker.poll('a'))[2] for _ in range(MAX_QUEUE)], [b'x']*MAX_QUEUE)
        self.assertIsNone(self.broker.poll('a'))

    def test_capacity_and_atomicity(self):
        for i in range(MAX_CLIENTS-3):
            self.broker.connect('client'+str(i))
        with self.assertRaises(ValueError):
            self.broker.connect('extra')
        for i in range(MAX_TOPICS):
            self.send('pub', PUBLISH, str(i), b'x', retain=True)
        before = self.broker.stats()
        for kind in (SUBSCRIBE, PUBLISH):
            with self.assertRaises(ValueError):
                self.send('a', kind, 'extra', **({'payload': b'x', 'retain': True} if kind == PUBLISH else {}))
        self.assertEqual(self.broker.stats(), before)
        self.send('pub', PUBLISH, '0', retain=True)
        self.send('a', SUBSCRIBE, 'extra')
        self.assertEqual(self.broker.stats()['topics'], MAX_TOPICS)

    def test_malformed_wire_and_bounds(self):
        wire = encode(PUBLISH, 'x'*MAX_TOPIC, bytes(MAX_PAYLOAD), retain=True)
        self.assertEqual(decode(wire)[2], bytes(MAX_PAYLOAD))
        before = self.broker.stats()
        for malformed in (wire[:-1], wire+b'x', wrap(43, b'\x02\x00a', b'x'),
                          wrap(44, b'\x02\x02a', b'x'), wrap(44, b'\x00\x00a', b'x'),
                          wrap(44, b'\x02\x00\xff', b'x'), wrap(44, b'\x02\x00a', b'x', nested=True),
                          encode(DELIVERY, 'a')):
            with self.assertRaises(ValueError):
                self.broker.handle('pub', malformed)
        for args in ((PUBLISH, ''), (PUBLISH, 'a/#'), (PUBLISH, 'x'*(MAX_TOPIC+1)),
                     (PUBLISH, 'a', bytes(MAX_PAYLOAD+1)), (True, 'a')):
            with self.assertRaises(ValueError):
                encode(*args)
        self.assertEqual(self.broker.stats(), before)

    def test_udp_and_fault_integration(self):
        self.send('a', SUBSCRIBE)
        wire = encode(PUBLISH, 'a/b', b'\x00hello')
        ip = encapsulate(Datagram(1000, 2000, wire), '192.0.2.1', '192.0.2.2')
        raw = decapsulate(IPv4Packet.decode(ip.encode())).payload
        faults = FaultInjector(42, corrupt=1_000_000)
        outcome, damaged = faults.deliver('pub', raw)
        self.assertEqual(outcome, 'corrupted')
        with self.assertRaises(ValueError):
            self.broker.handle('pub', damaged)
        self.assertIsNone(self.broker.poll('a'))
        self.assertEqual(self.broker.handle('pub', raw), 1)
        self.assertEqual(decode(self.broker.poll('a'))[2], b'\x00hello')

    def test_retained_queue_overflow_and_rejoin(self):
        self.send('a', SUBSCRIBE, 'busy')
        for _ in range(MAX_QUEUE):
            self.send('pub', PUBLISH, 'busy', b'x')
        self.send('pub', PUBLISH, 'retained', b'y', retain=True)
        self.assertEqual(self.send('a', SUBSCRIBE, 'retained'), 0)
        self.assertEqual(self.broker.stats()['dropped'], 1)
        self.broker.poll('a')
        self.assertEqual(self.send('a', SUBSCRIBE, 'retained'), 0)
        self.send('a', UNSUBSCRIBE, 'retained')
        self.assertEqual(self.send('a', SUBSCRIBE, 'retained'), 1)
        for _ in range(MAX_QUEUE-1):
            self.broker.poll('a')
        self.assertEqual(decode(self.broker.poll('a')), (DELIVERY, 'retained', b'y', True))
