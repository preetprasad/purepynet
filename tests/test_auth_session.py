import unittest
from auth_session import Credentials, AuthenticatedSessions
from session import Message, Op

class AuthTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.credentials = Credentials()
        cls.credentials.register('alice', b'password')

    def setUp(self):
        self.now = 0
        self.m = AuthenticatedSessions(self.credentials, timeout=10, clock=lambda: self.now)
        self.a, self.b = object(), object()

    def login(self):
        return self.m.login(self.a, 'alice', b'password')

    def test_credentials(self):
        self.assertTrue(self.credentials.verify('alice', b'password'))
        self.assertFalse(self.credentials.verify('alice', b'wrong'))
        self.assertFalse(self.credentials.verify('unknown', b'password'))
        with self.assertRaises(ValueError): self.credentials.register('alice', b'other')

    def test_login_required(self):
        with self.assertRaises(PermissionError): self.m.handle(self.a, Message(Op.OPEN))
        with self.assertRaises(PermissionError): self.m.login(self.a, 'alice', b'wrong')
        self.assertEqual(self.m.active_count, 0)

    def test_resume_rotation(self):
        sid, token = self.login()
        self.assertEqual(self.m.principal(self.a, sid), 'alice')
        with self.assertRaises(PermissionError): self.m.resume(self.b, sid, token)
        self.m.disconnect(self.a)
        new = self.m.resume(self.b, sid, token)
        self.assertNotEqual(new, token)
        self.assertEqual(self.m.handle(self.a, Message(Op.KEEPALIVE, sid)).op, Op.UNKNOWN)
        self.m.disconnect(self.b)
        with self.assertRaises(PermissionError): self.m.resume(self.a, sid, token)
        self.m.resume(self.a, sid, new)
        self.assertEqual(self.m.handle(self.a, Message(Op.CLOSE, sid)).op, Op.CLOSED)
        self.assertNotIn(sid, self.m._auth)

    def test_expiry(self):
        sid, token = self.login()
        self.m.disconnect(self.a)
        self.now = 10
        with self.assertRaises(PermissionError): self.m.resume(self.b, sid, token)
        self.assertEqual(self.m.active_count, 0)
        self.assertNotIn(sid, self.m._auth)

    def test_wrong_token(self):
        sid, token = self.login()
        self.m.disconnect(self.a)
        with self.assertRaises(PermissionError): self.m.resume(self.b, sid, bytes(32))
        self.m.resume(self.b, sid, token)
        self.assertEqual(self.m.principal(self.b, sid), 'alice')
