import json
import unittest
from authentication import AuthenticationService, request
from dialogue import DialogueSessions, Turn
from session import Message, Op


class AuthenticationTests(unittest.TestCase):
    def setUp(self):
        self.service = AuthenticationService('root', 'root-password')

    def call(self, cmd, **fields):
        return json.loads(self.service.handle(None, request(cmd, **fields)))

    def login(self, username='alice', password='alice-password'):
        return self.call('LOGIN', username=username, password=password)

    def register(self):
        return self.call('REGISTER', username='alice', password='alice-password')

    def test_registration_login(self):
        self.assertEqual(self.register()['status'], 'ok')
        token = self.login()['token']
        self.assertEqual(self.call('WHOAMI', token=token)['role'], 'user')
        self.assertEqual(self.register()['status'], 'bad_request')

    def test_wrong_credentials(self):
        self.register()
        self.assertEqual(self.login(password='wrong-password')['status'], 'denied')
        self.assertEqual(self.login(username='unknown')['status'], 'denied')

    def test_roles(self):
        self.register()
        self.assertEqual(self.call('ADMIN', token=self.login()['token'])['status'], 'denied')
        self.assertEqual(self.call('ADMIN', token=self.login('root', 'root-password')['token'])['accounts'], 2)
        self.assertEqual(self.call('REGISTER', username='evil', password='evil-password', role='admin')['status'], 'bad_request')

    def test_logout(self):
        self.register()
        a, b = self.login()['token'], self.login()['token']
        self.assertNotEqual(a, b)
        self.assertEqual(self.call('LOGOUT', token=a)['status'], 'ok')
        self.assertEqual(self.call('WHOAMI', token=a)['status'], 'denied')
        self.assertEqual(self.call('WHOAMI', token=b)['status'], 'ok')

    def test_invalid(self):
        for wire in (b'{}', b'[]', b'\xff', b'x'*4097, b'{"command":"LOGIN","command":"ADMIN"}'):
            self.assertEqual(json.loads(self.service.handle(None, wire))['status'], 'bad_request')
        self.assertEqual(self.call('WHOAMI', token='0'*64)['status'], 'denied')

    def test_dialogue(self):
        manager = DialogueSessions()
        owner = object()
        sid = manager.handle(owner, Message(Op.OPEN)).session_id
        turn = Turn(sid, 1, request('LOGIN', username='root', password='root-password'))
        first = manager.exchange(owner, turn, self.service.handle)
        second = manager.exchange(owner, turn, self.service.handle)
        self.assertEqual(first.payload, second.payload)
        self.assertEqual(len(self.service._tokens), 1)
        self.assertEqual(self.service.authorize(json.loads(first.payload)['token'], 'admin'), 'root')
