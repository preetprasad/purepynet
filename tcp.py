"""Tier 3.3: TCP control, byte sequences and a fixed sliding window."""
import struct
from collections import deque
from dataclasses import dataclass
from ipaddress import IPv4Address
from ipv4 import IPv4Packet, checksum
from congestion import Reno

SYN, ACK, FIN = 2, 16, 1
PROTOCOL = 6
HEADER = struct.Struct('!HHIIHHHH')
MASK = 0xffffffff
HALF = 1 << 31
MAX_DATA = 65535 - 20 - HEADER.size

def distance(start, end):
    """Forward modular distance; windows must be smaller than HALF."""
    return (end - start) & MASK

@dataclass(frozen=True)
class Segment:
    source_port: int
    destination_port: int
    sequence: int
    acknowledgment: int
    flags: int
    window: int = 65535
    payload: bytes = b''

    def encode(self, source, destination):
        if self.flags not in (SYN, SYN|ACK, ACK, FIN|ACK):
            raise ValueError('unsupported flags')
        if not isinstance(self.payload, bytes) or len(self.payload) > MAX_DATA or (self.payload and self.flags != ACK):
            raise ValueError('invalid TCP payload')
        try:
            raw = HEADER.pack(self.source_port, self.destination_port, self.sequence,
                              self.acknowledgment, 0x5000|self.flags, self.window, 0, 0)
        except struct.error as exc:
            raise ValueError('invalid TCP field') from exc
        if not self.source_port or not self.destination_port:
            raise ValueError('zero TCP port')
        raw += self.payload
        pseudo = struct.pack('!4s4sBBH', IPv4Address(source).packed,
                             IPv4Address(destination).packed, 0, PROTOCOL, len(raw))
        return raw[:16]+checksum(pseudo+raw).to_bytes(2,'big')+raw[18:]

    @classmethod
    def decode(cls, raw, source, destination):
        if not HEADER.size <= len(raw) <= HEADER.size + MAX_DATA:
            raise ValueError('invalid TCP segment length')
        sp, dp, seq, ack, flags, win, check, urgent = HEADER.unpack_from(raw)
        if flags & 0xffe0 != 0x5000 or urgent:
            raise ValueError('unsupported TCP header')
        result = cls(sp, dp, seq, ack, flags & 31, win, bytes(raw[HEADER.size:]))
        if result.encode(source, destination) != raw:
            raise ValueError('TCP checksum mismatch')
        return result

class Connection:
    """One configured peer; cumulative ACKs and bounded in-order delivery."""
    def __init__(self, local, remote, local_port, remote_port, isn=0, *, passive=False, send_window=65535, receive_capacity=65535, congestion=None, flow_control=False):
        self.local, self.remote = str(IPv4Address(local)), str(IPv4Address(remote))
        if not all(type(p) is int and 1 <= p <= 65535 for p in (local_port, remote_port)) or type(isn) is not int or not 0 <= isn <= MASK:
            raise ValueError('invalid endpoint or ISN')
        self.local_port, self.remote_port = local_port, remote_port
        if any(type(n) is not int or not 1 <= n <= 65535 for n in (send_window, receive_capacity)):
            raise ValueError('invalid window or receive capacity')
        if congestion is not None and not isinstance(congestion, Reno):
            raise ValueError("expected Reno controller")
        self.congestion = congestion
        self.flow_control = flow_control
        self.peer_window = 65535
        self._window_seq = None
        self._window_ack = None
        self.send_window = send_window
        self.receive_capacity = receive_capacity
        self.snd = self.snd_una = isn
        self._outstanding = deque()
        self._received = bytearray()
        self.rcv = 0
        self.state = 'LISTEN' if passive else 'CLOSED'

    @property
    def snd_nxt(self):
        return self.snd

    @property
    def rcv_nxt(self):
        return self.rcv

    @property
    def in_flight(self):
        return distance(self.snd_una, self.snd)

    @property
    def available_window(self):
        limit = self.send_window if self.congestion is None else min(self.send_window, self.congestion.cwnd)
        if self.flow_control:
            limit = min(limit, self.peer_window)
        return max(0, limit - self.in_flight)

    def _packet(self, flags, sequence, payload=b''):
        segment = Segment(self.local_port, self.remote_port, sequence,
                          self.rcv if flags & ACK else 0, flags,
                          window=self.advertised_window if self.flow_control else 65535,
                          payload=payload)
        return IPv4Packet(self.local, self.remote, segment.encode(self.local,self.remote), protocol=PROTOCOL).encode()

    def _send(self, flags):
        raw = self._packet(flags, self.snd)
        if flags & (SYN|FIN):
            self.snd = (self.snd+1)&MASK
        return raw

    def send_data(self, payload):
        """Send one nonempty segment; caller manages segmentation and retry."""
        if self.state not in ('ESTABLISHED', 'CLOSE_WAIT'):
            raise ValueError('cannot send data in current state')
        if not isinstance(payload, bytes) or not 1 <= len(payload) <= MAX_DATA:
            raise ValueError('invalid data segment')
        if self.congestion is not None and len(payload) > self.congestion.mss:
            raise ValueError("segment exceeds MSS")
        if len(payload) > self.available_window:
            raise ValueError('send window exhausted')
        raw = self._packet(ACK, self.snd, payload)
        self._outstanding.append(payload)
        self.snd = (self.snd + len(payload)) & MASK
        return raw

    def read(self):
        """Drain the bounded application receive buffer."""
        data = bytes(self._received)
        self._received.clear()
        return data

    @property
    def advertised_window(self):
        return self.receive_capacity - len(self._received)

    def window_update(self):
        """Advertise freed buffer space after read(); caller delivers the ACK."""
        if not self.flow_control or self.state not in ('ESTABLISHED', 'CLOSE_WAIT', 'FIN_WAIT_2'):
            raise ValueError('window update unavailable')
        return self._send(ACK)

    def _update_window(self, segment):
        if not self.flow_control:
            return False
        seq, ack = segment.sequence, segment.acknowledgment
        if self._window_seq is not None:
            delta = distance(self._window_seq, seq)
            if delta >= HALF or (delta == 0 and distance(self._window_ack, ack) >= HALF):
                return False
        changed = self.peer_window != segment.window
        self.peer_window = segment.window
        self._window_seq, self._window_ack = seq, ack
        return changed

    def retransmit(self):
        """Explicitly replay unacknowledged data without consuming sequence space."""
        if self.state not in ('ESTABLISHED', 'CLOSE_WAIT'):
            raise ValueError('cannot retransmit in current state')
        packets = []
        seq = self.snd_una
        for payload in self._outstanding:
            packets.append(self._packet(ACK, seq, payload))
            seq = (seq + len(payload)) & MASK
        return packets

    def congestion_timeout(self):
        """Caller signals timeout; replay oldest outstanding segment."""
        if self.congestion is None or not self._outstanding:
            raise ValueError("no congestion-controlled outstanding data")
        self.congestion.timeout(self.in_flight)
        return self._packet(ACK, self.snd_una, self._outstanding[0])

    def _ack_distance(self, ack):
        advance = distance(self.snd_una, ack)
        if advance <= self.in_flight:
            return advance
        if advance > HALF:  # stale ACK; does not rewind the window
            return 0
        raise ValueError('acknowledgment beyond sent data or ambiguous')

    def _apply_ack(self, advance):
        self.snd_una = (self.snd_una + advance) & MASK
        while advance and self._outstanding:
            first = self._outstanding[0]
            if advance < len(first):
                self._outstanding[0] = first[advance:]
                break
            advance -= len(first)
            self._outstanding.popleft()

    def connect(self):
        if self.state != 'CLOSED':
            raise ValueError('not closed')
        if self._received:
            raise ValueError('read remaining data before reconnecting')
        self.peer_window = 65535
        self._window_seq = self._window_ack = None
        self.state = 'SYN_SENT'
        return self._send(SYN)

    def close(self):
        if self.state not in ('ESTABLISHED','CLOSE_WAIT'):
            raise ValueError('cannot close in current state')
        if self.in_flight:
            raise ValueError('acknowledge outstanding data before closing')
        self.state = 'FIN_WAIT_1' if self.state == 'ESTABLISHED' else 'LAST_ACK'
        return self._send(FIN|ACK)

    def expire_time_wait(self):
        if self.state != 'TIME_WAIT':
            raise ValueError('not in TIME_WAIT')
        self.state = 'CLOSED'

    def receive(self, raw):
        p = IPv4Packet.decode(raw)
        if (p.source,p.destination,p.protocol)!=(self.remote,self.local,PROTOCOL) or p.fragment_offset or p.more_fragments:
            raise ValueError('wrong TCP packet')
        s = Segment.decode(p.payload,p.source,p.destination)
        if (s.source_port,s.destination_port)!=(self.remote_port,self.local_port):
            raise ValueError('wrong TCP ports')
        state, flags = self.state, s.flags
        # Data-phase ACKs may be cumulative, duplicate or stale. Handshake
        # and close controls retain the previous exact-ACK validation.
        if flags == ACK and state in ('ESTABLISHED', 'CLOSE_WAIT', 'FIN_WAIT_2'):
            if s.payload and state == 'CLOSE_WAIT':
                raise ValueError('data after peer FIN')
            advance = self._ack_distance(s.acknowledgment)
            if not s.payload:
                # Pure ACKs can overtake earlier data in the simulator.
                # Restrict accepted sequence numbers to a bounded interval.
                if min(distance(self.rcv, s.sequence), distance(s.sequence, self.rcv)) > 65535:
                    raise ValueError('unexpected ACK sequence')
                changed = self._update_window(s) if s.acknowledgment == self.snd_una or advance else False
                if self.congestion is not None and self._outstanding:
                    if advance:
                        self.congestion.acknowledged(advance)
                    elif not changed and s.acknowledgment == self.snd_una and self.congestion.duplicate(self.in_flight):
                        return self._packet(ACK, self.snd_una, self._outstanding[0])
                self._apply_ack(advance)
                return None
            if s.sequence == self.rcv and (advance or s.acknowledgment == self.snd_una):
                self._update_window(s)
            if advance and self.congestion is not None and self._outstanding:
                self.congestion.acknowledged(advance)
            self._apply_ack(advance)
            # Go-back-N receiver: drop out-of-order or overlapping segments,
            # acknowledge the current contiguous prefix, and never redeliver.
            if s.sequence == self.rcv and len(self._received)+len(s.payload) <= self.receive_capacity:
                self._received.extend(s.payload)
                self.rcv = (self.rcv + len(s.payload)) & MASK
            return self._send(ACK)
        if s.payload:
            raise ValueError('unexpected TCP data segment')
        if flags & ACK and s.acknowledgment != self.snd:
            raise ValueError('unexpected acknowledgment')
        if state == 'LISTEN' and flags == SYN:
            self.rcv = (s.sequence+1)&MASK
            self._update_window(s)
            self.state = 'SYN_RECEIVED'
            return self._send(SYN|ACK)
        if state == 'SYN_SENT' and flags == SYN|ACK:
            self.rcv = (s.sequence+1)&MASK
            self.snd_una = self.snd
            self._update_window(s)
            self.state = 'ESTABLISHED'
            return self._send(ACK)
        if s.sequence != self.rcv:
            raise ValueError('unexpected sequence')
        transitions = {('SYN_RECEIVED',ACK):'ESTABLISHED', ('FIN_WAIT_1',ACK):'FIN_WAIT_2',
                       ('LAST_ACK',ACK):'CLOSED'}
        if (state,flags) in transitions:
            self.snd_una = self.snd
            self._update_window(s)
            self.state = transitions[state,flags]
            return None
        if flags == FIN|ACK and state in ('ESTABLISHED','FIN_WAIT_2'):
            self._apply_ack(self.in_flight)
            self.rcv = (self.rcv+1)&MASK
            self.state = 'CLOSE_WAIT' if state == 'ESTABLISHED' else 'TIME_WAIT'
            return self._send(ACK)
        raise ValueError('unexpected TCP control segment')

def demo():
    a = Connection('192.0.2.2','192.0.2.1',49152,9000,100)
    b = Connection('192.0.2.1','192.0.2.2',9000,49152,200,passive=True)
    b.receive(a.receive(b.receive(a.connect())))
    print(a.state,b.state)
    a.receive(b.receive(a.send_data(b'PurePyNet')))
    print(b.read().decode('ascii'))
    a.receive(b.receive(a.close()))
    b.receive(a.receive(b.close()))
    a.expire_time_wait()
    print(a.state,b.state)

if __name__ == '__main__':
    demo()
