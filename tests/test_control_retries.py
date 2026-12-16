import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from purepycontrol import ControlCodec, ControlServer
from scoped_authorization import AuthorizationPolicy, Grant, ScopedControlServer
from stream_credentials import CredentialStore, CredentialError


class RetryTests(unittest.TestCase):
    def setUp(self):
        self.codec = ControlCodec(b'k'*32, b's'*16)
        self.server = ControlServer(self.codec, retry_capacity=2)
        self.request = self.codec.encode(1, 0, dict(command='status'))

    def configure(self, seq, enabled):
        return self.codec.encode(seq, 0, dict(command='configure', enabled=enabled))

    def test_lost_write_reply(self):
        wire = self.configure(0, False)
        reply = self.server.handle(wire)
        self.server.handle(self.configure(1, True))
        self.assertEqual(self.server.handle(wire), reply)
        self.assertTrue(self.server.enabled)
        self.assertEqual(self.server.sequence, 1)

    def test_snapshot(self):
        reply = self.server.handle(self.request)
        self.server.handle(self.configure(2, False))
        self.assertEqual(self.server.handle(self.request), reply)
        self.assertTrue(self.codec.decode(reply, 1)[1]['enabled'])

    def test_conflict(self):
        self.server.handle(self.request)
        with self.assertRaises(PermissionError):
            self.server.handle(self.configure(1, False))
        self.assertTrue(self.server.enabled)

    def test_fifo_and_gap(self):
        self.server.handle(self.request)
        self.server.handle(self.configure(3, True))
        self.server.handle(self.request)
        self.server.handle(self.configure(4, True))
        for wire in (self.request, self.configure(2, False)):
            with self.assertRaises(PermissionError):
                self.server.handle(wire)

    def test_default_strict(self):
        server = ControlServer(self.codec)
        server.handle(self.request)
        with self.assertRaises(PermissionError):
            server.handle(self.request)

    def test_bounds(self):
        for size in (-1, True, 1.5, 1025):
            with self.assertRaises(ValueError):
                ControlServer(self.codec, retry_capacity=size)

    def test_concurrent_route(self):
        wire = self.codec.encode(2, 0, dict(command='route', network='192.0.2.0/24',
                                           interface='eth0'))
        with patch.object(self.server, '_handle_decoded',
                          wraps=self.server._handle_decoded) as execute:
            with ThreadPoolExecutor(4) as pool:
                replies = list(pool.map(self.server.handle, [wire]*16))
            self.assertEqual(len(set(replies)), 1)
            execute.assert_called_once()

    def test_invalid_does_not_evict(self):
        self.server.handle(self.request)
        self.server.handle(self.configure(2, True))
        with self.assertRaises(ValueError):
            self.server.handle(self.codec.encode(3, 0, dict(command='invalid')))
        self.server.handle(self.request)
        self.server.handle(self.configure(3, False))

    def test_authentication_and_restart(self):
        self.server.handle(self.request)
        other = ControlCodec(b'x'*32, self.codec.session)
        with self.assertRaises(PermissionError):
            self.server.handle(other.encode(1, 0, dict(command='status')))
        fresh = ControlServer(ControlCodec(self.codec.key, b'n'*16), retry_capacity=2)
        with self.assertRaises(ValueError):
            fresh.handle(self.request)

    def test_scoped_retry_rechecks_access(self):
        store = CredentialStore(lambda: self.now)
        self.now = 0
        store.register('user', self.codec.key, not_before=0, expires_at=10)
        policy = AuthorizationPolicy()
        policy.replace('user', [Grant('status')])
        server = ScopedControlServer(store, 'user', self.codec.session, policy,
                                     retry_capacity=2)
        reply = server.handle(self.request)
        denied = self.configure(2, False)
        with self.assertRaises(PermissionError):
            server.handle(denied)
        self.assertEqual(server.handle(self.request), reply)
        policy.replace('user', [Grant('configure')])
        for wire in (self.request, denied):
            with self.assertRaises(PermissionError):
                server.handle(wire)
        self.assertEqual(server.sequence, 2)
        self.assertTrue(server.enabled)
        self.now = 10
        with self.assertRaises(CredentialError):
            server.handle(self.request)
