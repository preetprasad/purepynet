"""Credential-bound, deny-by-default authorization for PurePyControl (MVP 8.2)."""
from dataclasses import dataclass
import hmac
from purepycontrol import ControlCodec, ControlServer
from routing import Route
from stream_credentials import CredentialStore, CredentialError


class AuthorizationError(PermissionError):
    """An authenticated request is not permitted by local policy."""


@dataclass(frozen=True)
class Grant:
    """Exact command and resource; no wildcard, prefix or implied privileges."""
    command: str
    network: str = None
    interface: str = None

    def __post_init__(self):
        if self.command in ('status', 'configure'):
            if self.network is not None or self.interface is not None:
                raise ValueError('service command cannot include a route resource')
        elif self.command == 'route':
            if not isinstance(self.network, str) or not isinstance(self.interface, str) or len(self.interface) > 64:
                raise ValueError('route grant requires network and interface')
            route = Route(self.network, self.interface)
            object.__setattr__(self, 'network', str(route.network))
        else:
            raise ValueError('unknown command')

    @classmethod
    def from_request(cls, data):
        command = data.get('command')
        if command == 'status' and set(data) == {'command'}:
            return cls('status')
        if command == 'configure' and set(data) == {'command', 'enabled'} and type(data['enabled']) is bool:
            return cls('configure')
        if command == 'route' and set(data) == {'command', 'network', 'interface'}:
            return cls('route', data['network'], data['interface'])
        raise ValueError('invalid command')


class AuthorizationPolicy:
    """Local administrator replaces explicit grants atomically; absent IDs deny."""
    def __init__(self):
        self._grants = {}

    def replace(self, credential_id, grants):
        if not isinstance(credential_id, str) or not 1 <= len(credential_id) <= 128:
            raise ValueError('invalid credential identifier')
        grants = frozenset(grants)
        if not all(isinstance(grant, Grant) for grant in grants):
            raise TypeError('Grant objects required')
        if grants:
            self._grants[credential_id] = grants
        else:
            self._grants.pop(credential_id, None)

    def allows(self, credential_id, grant):
        return grant in self._grants.get(credential_id, ())


class ScopedControlServer(ControlServer):
    """Single authenticated control session, bound to one locally selected PSK ID.

    Both ends provision a unique session ID and credential out of band. Never
    derive identity from request data. Policy and credential updates are local,
    synchronous and must be serialized with request handling.
    """
    def __init__(self, credentials, credential_id, session, policy):
        if not isinstance(credentials, CredentialStore) or not isinstance(policy, AuthorizationPolicy):
            raise TypeError('CredentialStore and AuthorizationPolicy required')
        self._credentials, self._credential_id, self._policy = credentials, credential_id, policy
        super().__init__(ControlCodec(credentials.resolve(credential_id), session))
        self.closed = False

    def handle(self, wire):
        if self.closed:
            raise CredentialError('control session closed')
        try:
            if not hmac.compare_digest(self._credentials.resolve(self._credential_id), self.codec.key):
                raise CredentialError('pinned credential changed')
        except CredentialError:
            self.closed = True
            raise
        seq, data = self.codec.decode(wire, 0)
        if seq <= self.sequence:
            raise PermissionError('replayed or stale request')
        # Consume authenticated sequence before validation/authorization. A denied
        # request must not become executable if a later policy change grants it.
        self.sequence = seq
        try:
            grant = Grant.from_request(data)
        except (ValueError, TypeError) as exc:
            raise AuthorizationError('command not permitted') from exc
        if not self._policy.allows(self._credential_id, grant):
            raise AuthorizationError('command not permitted')
        return self._handle_decoded(seq, data)


if __name__ == '__main__':
    import secrets
    store = CredentialStore(lambda: 0)
    store.register('observer', secrets.token_bytes(32), not_before=0, expires_at=60)
    policy = AuthorizationPolicy()
    policy.replace('observer', [Grant('status')])
    session = secrets.token_bytes(16)
    server = ScopedControlServer(store, 'observer', session, policy)
    client = ControlCodec(store.resolve('observer'), session)
    assert client.decode(server.handle(client.encode(0, 0, {'command': 'status'})), 1)[1]['enabled']
    try:
        server.handle(client.encode(1, 0, {'command': 'configure', 'enabled': False}))
    except AuthorizationError:
        assert server.enabled
    else:
        raise AssertionError('unauthorized command executed')
    print('Scoped authorization verified')
