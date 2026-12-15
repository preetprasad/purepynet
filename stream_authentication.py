"""PSK-authenticated negotiation and stream envelopes, with no legacy fallback."""
import hmac
from custom_protocol import wrap, unwrap
from stream_negotiation import NegotiatedStream

AUTH_LAYER = 47
DOMAIN = b'PurePyNet authenticated stream v1\x00'


class AuthenticatedStream(NegotiatedStream):
    """Authenticate all negotiation and session traffic before state mutation.

    Use a dedicated, randomly generated PSK of at least 32 bytes. The inner
    stream key is separate. This layer does not provide confidentiality.
    """
    def __init__(self, sim, key, transmit, *, auth_key, initiator, **options):
        if not isinstance(auth_key, bytes) or len(auth_key) < 32:
            raise ValueError('authentication key must contain at least 32 bytes')
        self._auth_key = auth_key
        self._carrier = transmit
        super().__init__(sim, key, self._authenticated_send,
                         initiator=initiator, **options)

    def _tag(self, role, wire):
        return hmac.digest(self._auth_key, DOMAIN + bytes((role,)) + wire, 'sha256')

    def _authenticated_send(self, wire):
        self._carrier(wrap(AUTH_LAYER, bytes((self.role,)) + self._tag(self.role, wire), wire))

    def receive(self, wire):
        if self.closed:
            return
        layer, header, payload, nested = unwrap(wire)
        if layer != AUTH_LAYER or nested or len(header) != 33 or header[0] != 1-self.role:
            raise ValueError('invalid authenticated envelope')
        if not hmac.compare_digest(header[1:], self._tag(header[0], payload)):
            raise ValueError('invalid authentication tag')
        super().receive(payload)


if __name__ == '__main__':
    from simulation import Simulation
    import secrets
    sim = Simulation()
    psk = secrets.token_bytes(32)
    a = AuthenticatedStream(sim, b'key', lambda w: b.receive(w), auth_key=psk, initiator=True)
    b = AuthenticatedStream(sim, b'key', a.receive, auth_key=psk, initiator=False)
    a.start(); a.send(b'authenticated'); assert b.read() == (b'authenticated',)
    a.close(); b.close()
    print('Authenticated stream delivered')
