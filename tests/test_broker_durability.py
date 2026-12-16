import os
import tempfile
import unittest
from unittest.mock import patch
from broker_durability import snapshot, restore, save, load, MAGIC, MAX_SIZE
from purepydatagram import DatagramBroker, encode, decode, PUBLISH, SUBSCRIBE, DELIVERY, MAX_TOPICS
from protocol_utils import crc32

class BrokerDurabilityTests(unittest.TestCase):
    def setUp(self):
        self.b = DatagramBroker()
        self.b.connect('p')

    def publish(self, topic='a', payload=b'x', retain=True):
        self.b.handle('p', encode(PUBLISH, topic, payload, retain=retain))

    def test_recovery(self):
        self.publish()
        self.b.connect('s')
        self.b.handle('s', encode(SUBSCRIBE, 'a'))
        r = restore(snapshot(self.b))
        self.assertEqual(r.stats(), dict(clients=0, topics=1, retained=1, queued=0, dropped=0))
        r.connect('s')
        self.assertEqual(r.handle('s', encode(SUBSCRIBE, 'a')), 1)
        self.assertEqual(decode(r.poll('s')), (DELIVERY, 'a', b'x', True))

    def test_clear_and_nonretained(self):
        self.publish(); self.publish(payload=b'y', retain=False)
        self.assertEqual(restore(snapshot(self.b))._retained, self.b._retained)
        self.publish(payload=b'')
        self.assertEqual(restore(snapshot(self.b)).stats()['topics'], 0)

    def test_canonical(self):
        self.publish('z'); self.publish('a')
        self.assertEqual(snapshot(restore(snapshot(self.b))), snapshot(self.b))

    def test_corruption(self):
        self.publish(); raw = snapshot(self.b)
        for bad in (raw[:-1], b'XXXX'+raw[4:], raw[:-1]+bytes([raw[-1]^1]), b'x'*(MAX_SIZE+1)):
            with self.assertRaises(ValueError): restore(bad)

    def test_semantics(self):
        def frame(entries, suffix=b''):
            body = len(entries).to_bytes(2,'big') + b''.join(len(w).to_bytes(2,'big')+w for w in entries)+suffix
            return MAGIC+crc32(body).to_bytes(4,'big')+body
        w = encode(DELIVERY,'a',b'x',retain=True)
        for raw in (frame([w,w]), frame([encode(DELIVERY,'a',b'x')]), frame([encode(PUBLISH,'a',b'x',retain=True)]), frame([encode(DELIVERY,'a',b'',retain=True)]), frame([w],b'x')):
            with self.assertRaises(ValueError): restore(raw)

    def test_capacity(self):
        for i in range(MAX_TOPICS): self.publish(str(i), b'x'*1024)
        r = restore(snapshot(self.b)); r.connect('p')
        with self.assertRaises(ValueError): r.handle('p',encode(PUBLISH,'extra',b'x',retain=True))

    def test_atomic_failure(self):
        self.publish()
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d,'state')
            save(path,self.b); old = snapshot(self.b)
            self.publish(payload=b'new')
            with patch('broker_durability.os.replace',side_effect=OSError('failure')):
                with self.assertRaises(OSError): save(path,self.b)
            self.assertEqual(snapshot(load(path)),old)
            self.assertEqual(os.listdir(d),['state'])
            save(path,self.b)
            self.assertEqual(snapshot(load(path)),snapshot(self.b))
