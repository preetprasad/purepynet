"""Opt-in, role-bound stream negotiation and session framing (not authentication)."""
import hashlib
import secrets
import struct
from custom_protocol import wrap, unwrap
from stream_congestion import PacedStream

LAYER = 46
OFFER = struct.Struct('!B16sII')
# Version bitmap; feature bitmap describes optional application capabilities.

class NegotiatedStream:
    def __init__(self, sim, key, transmit, *, initiator, versions=2,
                 features=0, required=0, nonce=None, **options):
        if type(initiator) is not bool or any(type(x) is not int or not 0 <= x < 2**32 for x in (versions, features, required)) or not versions or required & ~features:
            raise ValueError('invalid negotiation configuration')
        self.nonce = secrets.token_bytes(16) if nonce is None else nonce
        if not isinstance(self.nonce, bytes) or len(self.nonce) != 16:
            raise ValueError('invalid nonce')
        self.role = int(not initiator)
        self.offer = OFFER.pack(self.role, self.nonce, versions, features)
        self.versions, self.features, self.required = versions, features, required
        self.transmit = transmit
        self.peer_offer = self.session = self.version = self.selected_features = None
        self.closed = False
        self.confirmed = False
        self.stream = PacedStream(sim, key, self._send_frame, **options)

    def start(self):
        """Send/retry offer; caller drives handshake retries and deadline."""
        if self.closed:
            raise RuntimeError('closed')
        self.transmit(wrap(LAYER, b'\x00', self.offer))

    def _send_frame(self, wire):
        if not self.confirmed or self.closed:
            raise RuntimeError('session not established')
        self.transmit(wrap(LAYER, b'\x02'+self.session+bytes((self.role,)), wire))

    def receive(self, wire):
        if self.closed:
            return
        layer, header, payload, nested = unwrap(wire)
        if layer != LAYER or nested:
            raise ValueError('invalid negotiation envelope')
        if header == b'\x00':
            if len(payload) != OFFER.size:
                raise ValueError('invalid offer')
            role, nonce, versions, features = OFFER.unpack(payload)
            common = versions & self.versions
            selected = features & self.features
            if role != 1-self.role or nonce == self.nonce or not common or self.required & ~selected:
                raise ValueError('incompatible offer')
            if self.peer_offer is not None and payload != self.peer_offer:
                raise ValueError('conflicting offer')
            self.peer_offer = payload
            self.version = common.bit_length()-1
            self.selected_features = selected
            transcript = self.offer+payload if self.role == 0 else payload+self.offer
            self.session = hashlib.sha256(b'PPS negotiation v1'+transcript).digest()[:16]
            self.transmit(wrap(LAYER, b'\x01', self.offer+self.session))
        elif header in (b'\x01', b'\x03'):
            if len(payload) != OFFER.size+16:
                raise ValueError('invalid confirmation')
            # A confirmation also carries the offer, allowing recovery when
            # the peer's initial offer was lost. Validate before committing.
            offer, session = payload[:-16], payload[-16:]
            role, nonce, versions, features = OFFER.unpack(offer)
            common, selected = versions & self.versions, features & self.features
            transcript = self.offer+offer if self.role == 0 else offer+self.offer
            expected = hashlib.sha256(b'PPS negotiation v1'+transcript).digest()[:16]
            if role != 1-self.role or nonce == self.nonce or not common or self.required & ~selected or session != expected or (self.peer_offer is not None and offer != self.peer_offer):
                raise ValueError('invalid confirmation transcript')
            self.peer_offer, self.session = offer, session
            self.version, self.selected_features = common.bit_length()-1, selected
            self.confirmed = True
            if header == b'\x01':
                self.transmit(wrap(LAYER, b'\x03', self.offer+self.session))
        elif self.confirmed and header == b'\x02'+self.session+bytes((1-self.role,)):
            self.stream.receive(payload)
        else:
            raise ValueError('unexpected or foreign session frame')

    def send(self, data):
        if not self.confirmed or self.closed:
            raise RuntimeError('session not established')
        return self.stream.send(data)

    def read(self, *args):
        return self.stream.read(*args)

    def close(self):
        self.closed = True
        self.stream.close()

if __name__ == '__main__':
    from simulation import Simulation
    sim = Simulation()
    a = NegotiatedStream(sim, b'key', lambda w: b.receive(w), initiator=True)
    b = NegotiatedStream(sim, b'key', a.receive, initiator=False)
    a.start(); a.send(b'negotiated'); assert b.read() == (b'negotiated',)
    print('Negotiated stream delivered'); a.close(); b.close()
