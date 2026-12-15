"""Session-scoped authenticated packet replay protection."""
import hmac
from custom_protocol import wrap, unwrap
from stream_authentication import AuthenticatedStream
from stream_negotiation import LAYER

REPLAY_LAYER = 48
DOMAIN = b'PurePyNet replay v1\x00'


class ReplayProtectedStream(AuthenticatedStream):
    def __init__(self, *args, replay_window=128, **kwargs):
        if type(replay_window) is not int or not 1 <= replay_window <= 4096:
            raise ValueError('invalid replay window')
        self.replay_window = replay_window
        self.send_counter = 0
        self.highest_counter = -1
        self._seen = 0
        super().__init__(*args, **kwargs)

    def _authenticated_send(self, wire):
        _, header, _, _ = unwrap(wire)
        if header[:1] != b'\x02':
            return super()._authenticated_send(wire)
        if self.send_counter >= 2**64:
            raise OverflowError('packet counter exhausted')
        prefix = bytes((self.role,)) + self.session + self.send_counter.to_bytes(8, 'big')
        packet = wrap(REPLAY_LAYER, prefix + hmac.digest(self._auth_key, DOMAIN + prefix + wire, 'sha256'), wire)
        self.send_counter += 1
        self._carrier(packet)

    def receive(self, wire):
        if self.closed:
            return
        layer, header, payload, nested = unwrap(wire)
        if layer != REPLAY_LAYER:
            # Only handshake messages may use the previous authenticated format.
            _, inner, _, _ = unwrap(payload)
            if inner not in (b'\x00', b'\x01', b'\x03'):
                raise ValueError('replay protection required')
            return super().receive(wire)
        if nested or len(header) != 57 or not self.confirmed or header[:17] != bytes((1-self.role,)) + self.session:
            raise ValueError('invalid replay envelope')
        prefix = header[:25]
        if not hmac.compare_digest(header[25:], hmac.digest(self._auth_key, DOMAIN + prefix + payload, 'sha256')):
            raise ValueError('invalid replay tag')
        inner_layer, inner, _, inner_nested = unwrap(payload)
        if inner_layer != LAYER or inner_nested or inner != b'\x02' + self.session + bytes((1-self.role,)):
            raise ValueError('invalid replay payload')
        counter = int.from_bytes(prefix[17:], 'big')
        delta = self.highest_counter - counter
        if delta >= self.replay_window or (delta >= 0 and self._seen & (1 << delta)):
            return  # silent discard; retransmissions use fresh counters
        if delta < 0:
            shift = -delta
            self._seen = ((self._seen << shift) if shift < self.replay_window else 0) | 1
            self._seen &= (1 << self.replay_window) - 1
            self.highest_counter = counter
        else:
            self._seen |= 1 << delta
        # Commit before delivery to handle synchronous reentrant carriers.
        from stream_negotiation import NegotiatedStream
        NegotiatedStream.receive(self, payload)


if __name__ == '__main__':
    from simulation import Simulation
    sim = Simulation()
    a = ReplayProtectedStream(sim, b'key', lambda w: b.receive(w), auth_key=b'k'*32, initiator=True)
    b = ReplayProtectedStream(sim, b'key', a.receive, auth_key=b'k'*32, initiator=False)
    a.start(); a.stream.request_window(); a.send(b'replay protected')
    assert b.read() == (b'replay protected',)
    a.close(); b.close()
    print('Replay-protected stream delivered')
