"""Local PSK lifecycle policy for replay-protected streams (single owner)."""
from dataclasses import dataclass, field, replace
import hashlib
import hmac
import math
import time
from stream_replay import ReplayProtectedStream


class CredentialError(ValueError):
    """Credential is unavailable, invalid or no longer permitted."""


@dataclass(frozen=True)
class Credential:
    identifier: str
    secret: bytes = field(repr=False)
    not_before: float
    expires_at: float


class CredentialStore:
    """Explicit key selection, half-open validity intervals and permanent revocation.

    Times use the supplied clock's units; default is Unix seconds. No fallback
    or secret reuse. Store mutation and stream access must be serialized.
    """
    def __init__(self, clock=time.time):
        if not callable(clock):
            raise TypeError('clock must be callable')
        self._clock = clock
        self._last = -math.inf
        self._records = {}
        self._revoked = set()
        self._fingerprints = set()

    @staticmethod
    def _time(value):
        if type(value) not in (int, float) or (type(value) is float and not math.isfinite(value)):
            raise CredentialError('invalid credential time')
        return value

    def now(self):
        value = self._time(self._clock())
        if value < self._last:
            raise CredentialError('credential clock moved backwards')
        self._last = value
        return value

    def _validate(self, identifier, secret, start, end):
        if not isinstance(identifier, str) or not 1 <= len(identifier) <= 128:
            raise CredentialError('invalid credential identifier')
        if identifier in self._records or identifier in self._revoked:
            raise CredentialError('credential identifier already used')
        if not isinstance(secret, bytes) or len(secret) < 32:
            raise CredentialError('credential must contain at least 32 bytes')
        fingerprint = hashlib.sha256(secret).digest()
        if fingerprint in self._fingerprints:
            raise CredentialError('credential secret already used')
        start, end = self._time(start), self._time(end)
        if start >= end:
            raise CredentialError('invalid validity interval')
        return Credential(identifier, secret, start, end), fingerprint

    def register(self, identifier, secret, *, not_before, expires_at):
        record, fingerprint = self._validate(identifier, secret, not_before, expires_at)
        self._records[identifier] = record
        self._fingerprints.add(fingerprint)

    def _active(self, identifier, now):
        if not isinstance(identifier, str):
            raise CredentialError('invalid credential identifier')
        record = self._records.get(identifier)
        if record is None or not record.not_before <= now < record.expires_at:
            raise CredentialError('credential unavailable or inactive')
        return record

    def resolve(self, identifier):
        return self._active(identifier, self.now()).secret

    def rotate(self, old_id, new_id, secret, *, expires_at, overlap=0):
        """Install new key now; shorten old validity to at most now + overlap."""
        now = self.now()
        old = self._active(old_id, now)
        overlap = self._time(overlap)
        if overlap < 0:
            raise CredentialError('negative rotation overlap')
        cutoff = self._time(now + overlap)
        record, fingerprint = self._validate(new_id, secret, now, expires_at)
        # Validate everything before updating either record.
        self._records[old_id] = replace(old, expires_at=min(old.expires_at, cutoff))
        self._records[new_id] = record
        self._fingerprints.add(fingerprint)

    def revoke(self, identifier):
        if not isinstance(identifier, str) or (identifier not in self._records and identifier not in self._revoked):
            raise CredentialError('unknown credential')
        self._records.pop(identifier, None)
        self._revoked.add(identifier)


class ManagedCredentialStream(ReplayProtectedStream):
    """Pin an explicitly selected PSK for a session; fail closed on policy loss.

    Both peers must provision the same key out of band and choose its ID.
    Rotation never changes the key or replay counters of an existing session.
    """
    def __init__(self, *args, credentials, credential_id, **kwargs):
        if not isinstance(credentials, CredentialStore):
            raise TypeError('CredentialStore required')
        self._credentials = credentials
        self.credential_id = credential_id
        super().__init__(*args, auth_key=credentials.resolve(credential_id), **kwargs)

    def _check(self):
        try:
            if not hmac.compare_digest(self._credentials.resolve(self.credential_id), self._auth_key):
                raise CredentialError('pinned credential changed')
        except CredentialError:
            self.close()
            raise

    def start(self):
        self._check()
        return super().start()

    def send(self, data):
        self._check()
        return super().send(data)

    def read(self, *args):
        self._check()
        if self.closed:
            raise RuntimeError('closed')
        return super().read(*args)

    def receive(self, wire):
        if self.closed:
            return
        self._check()
        return super().receive(wire)

    def _authenticated_send(self, wire):
        self._check()
        return super()._authenticated_send(wire)


if __name__ == '__main__':
    from simulation import Simulation
    import secrets
    sim = Simulation()
    store = CredentialStore(lambda: sim.now)
    store.register('first', secrets.token_bytes(32), not_before=0, expires_at=100)
    a = ManagedCredentialStream(sim, b'key', lambda w: b.receive(w), credentials=store, credential_id='first', initiator=True)
    b = ManagedCredentialStream(sim, b'key', a.receive, credentials=store, credential_id='first', initiator=False)
    a.start(); a.stream.request_window(); a.send(b'managed'); assert b.read() == (b'managed',)
    store.revoke('first')
    try:
        a.send(b'blocked')
    except CredentialError:
        assert a.closed
    else:
        raise AssertionError('revoked key accepted')
    b.close()
    print('Credential lifecycle verified')
