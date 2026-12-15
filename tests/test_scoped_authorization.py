import unittest
from custom_protocol import wrap, unwrap
from purepycontrol import ControlCodec
from scoped_authorization import AuthorizationError, AuthorizationPolicy, Grant, ScopedControlServer
from stream_credentials import CredentialError, CredentialStore


class ScopedAuthorizationTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.store = CredentialStore(lambda: self.now)
        self.store.register('reader', b'r'*32, not_before=0, expires_at=50)
        self.store.register('writer', b'w'*32, not_before=0, expires_at=50)
        self.policy = AuthorizationPolicy()
        self.server = ScopedControlServer(self.store, 'reader', b's'*16, self.policy)
        self.client = ControlCodec(b'r'*32, b's'*16)

    def call(self, seq, **data):
        return self.client.decode(self.server.handle(self.client.encode(seq, 0, data)), 1)

    def test_default_deny_and_no_mutation(self):
        for seq, data in enumerate([dict(command='status'), dict(command='configure', enabled=False), dict(command='route', network='192.0.2.0/24', interface='eth0')]):
            with self.assertRaises(AuthorizationError): self.call(seq, **data)
        self.assertTrue(self.server.enabled); self.assertEqual(self.server.table.routes, ())

    def test_read_only(self):
        self.policy.replace('reader', [Grant('status')])
        self.assertTrue(self.call(0, command='status')[1]['enabled'])
        with self.assertRaises(AuthorizationError): self.call(1, command='configure', enabled=False)
        self.assertTrue(self.server.enabled)

    def test_explicit_configure_does_not_grant_status(self):
        self.policy.replace('reader', [Grant('configure')])
        self.call(0, command='configure', enabled=False)
        self.assertFalse(self.server.enabled)
        with self.assertRaises(AuthorizationError): self.call(1, command='status')

    def test_exact_route_scope(self):
        self.policy.replace('reader', [Grant('route', '192.0.2.0/255.255.255.0', 'eth0')])
        self.call(0, command='route', network='192.0.2.0/24', interface='eth0')
        for seq, network, interface in [(1,'192.0.2.0/25','eth0'),(2,'192.0.2.0/24','eth1'),(3,'198.51.100.0/24','eth0'),(4,'0.0.0.0/0','eth0')]:
            with self.assertRaises(AuthorizationError): self.call(seq, command='route', network=network, interface=interface)
        self.assertEqual(len(self.server.table.routes), 1)
        self.assertEqual(self.server.table.routes[0].interface, 'eth0')

    def test_live_policy_and_denied_replay(self):
        with self.assertRaises(AuthorizationError): self.call(0, command='configure', enabled=False)
        self.policy.replace('reader', [Grant('configure')])
        with self.assertRaises(PermissionError): self.call(0, command='configure', enabled=False)
        self.call(1, command='configure', enabled=False)
        self.policy.replace('reader', [])
        with self.assertRaises(AuthorizationError): self.call(2, command='configure', enabled=True)
        self.assertFalse(self.server.enabled)

    def test_identity_cannot_be_claimed_in_body(self):
        self.policy.replace('writer', [Grant('configure')])
        with self.assertRaises(AuthorizationError): self.call(0, command='configure', enabled=False, credential_id='writer')
        with self.assertRaises(AuthorizationError): self.call(1, command='configure', enabled=False)
        self.assertTrue(self.server.enabled)

    def test_authentication_and_session_checked_before_sequence(self):
        self.policy.replace('reader', [Grant('status')])
        for codec in [ControlCodec(b'w'*32,b's'*16), ControlCodec(b'r'*32,b'x'*16)]:
            with self.assertRaises((ValueError, PermissionError)): self.server.handle(codec.encode(999,0,{'command':'status'}))
        layer, header, payload, _ = unwrap(self.client.encode(999,0,{'command':'status'}))
        with self.assertRaises(PermissionError): self.server.handle(wrap(layer,header,payload[:-1]+bytes([payload[-1]^1])))
        self.assertEqual(self.server.sequence,-1)
        self.call(0, command='status')

    def test_malformed_requests_fail_closed(self):
        self.policy.replace('reader', [Grant('configure'), Grant('status'), Grant('route','192.0.2.0/24','eth0')])
        for seq,data in enumerate([dict(command='configure',enabled=1),dict(command='status',extra=True),dict(command=['status']),dict(command='route',network='192.0.2.1/24',interface='eth0'),dict(command='route',network='192.0.2.0/24',interface=[])]):
            with self.assertRaises(AuthorizationError): self.call(seq, **data)
        self.assertTrue(self.server.enabled); self.assertFalse(self.server.table.routes)

    def test_revocation_and_expiry_close(self):
        self.policy.replace('reader', [Grant('status')])
        self.store.revoke('reader')
        with self.assertRaises(CredentialError): self.call(0, command='status')
        self.assertTrue(self.server.closed); self.assertEqual(self.server.sequence,-1)
        writer = ScopedControlServer(self.store,'writer',b'x'*16,self.policy)
        self.now = 50
        with self.assertRaises(CredentialError): writer.handle(ControlCodec(b'w'*32,b'x'*16).encode(0,0,{'command':'status'}))
        self.assertTrue(writer.closed)

    def test_rotation_does_not_inherit_permissions(self):
        self.policy.replace('reader',[Grant('status')]); self.store.rotate('reader','new',b'n'*32,expires_at=100,overlap=5)
        self.call(0,command='status')
        new = ScopedControlServer(self.store,'new',b'n'*16,self.policy)
        with self.assertRaises(AuthorizationError): new.handle(ControlCodec(b'n'*32,b'n'*16).encode(0,0,{'command':'status'}))
        self.now=5
        with self.assertRaises(CredentialError): self.call(1,command='status')

    def test_policy_replacement_validation_atomic(self):
        self.policy.replace('reader',[Grant('status')])
        with self.assertRaises(TypeError): self.policy.replace('reader',[Grant('configure'),'status'])
        self.call(0,command='status')
        for args in [('all',),('status','192.0.2.0/24','eth0'),('route','*','eth0'),('route','192.0.2.0/24','')]:
            with self.assertRaises(ValueError): Grant(*args)
