"""Tier 3.2: TCP control segments and a deterministic connection FSM."""
import struct
from dataclasses import dataclass
from ipaddress import IPv4Address
from ipv4 import IPv4Packet, checksum

SYN, ACK, FIN = 2, 16, 1
PROTOCOL = 6
HEADER = struct.Struct('!HHIIHHHH')

@dataclass(frozen=True)
class Segment:
    source_port: int
    destination_port: int
    sequence: int
    acknowledgment: int
    flags: int
    window: int = 65535

    def encode(self, source, destination):
        if self.flags not in (SYN, SYN|ACK, ACK, FIN|ACK):
            raise ValueError('unsupported control flags')
        try:
            raw = HEADER.pack(self.source_port, self.destination_port, self.sequence,
                              self.acknowledgment, 0x5000|self.flags, self.window, 0, 0)
        except struct.error as exc:
            raise ValueError('invalid TCP field') from exc
        if not self.source_port or not self.destination_port:
            raise ValueError('zero TCP port')
        pseudo = struct.pack('!4s4sBBH', IPv4Address(source).packed,
                             IPv4Address(destination).packed, 0, PROTOCOL, len(raw))
        return raw[:16]+checksum(pseudo+raw).to_bytes(2,'big')+raw[18:]

    @classmethod
    def decode(cls, raw, source, destination):
        if len(raw) != HEADER.size:
            raise ValueError('expected fixed control header')
        sp, dp, seq, ack, flags, win, check, urgent = HEADER.unpack(raw)
        if flags & 0xffe0 != 0x5000 or urgent:
            raise ValueError('unsupported TCP header')
        result = cls(sp, dp, seq, ack, flags & 31, win)
        if result.encode(source, destination) != raw:
            raise ValueError('TCP checksum mismatch')
        return result

class Connection:
    """One configured peer; no data transfer or retransmission yet."""
    def __init__(self, local, remote, local_port, remote_port, isn=0, *, passive=False):
        self.local, self.remote = str(IPv4Address(local)), str(IPv4Address(remote))
        if not all(type(p) is int and 1 <= p <= 65535 for p in (local_port, remote_port)) or not 0 <= isn <= 0xffffffff:
            raise ValueError('invalid endpoint or ISN')
        self.local_port, self.remote_port = local_port, remote_port
        self.snd = isn
        self.rcv = 0
        self.state = 'LISTEN' if passive else 'CLOSED'

    def _send(self, flags):
        segment = Segment(self.local_port, self.remote_port, self.snd,
                          self.rcv if flags & ACK else 0, flags)
        raw = IPv4Packet(self.local, self.remote, segment.encode(self.local,self.remote), protocol=PROTOCOL).encode()
        if flags & (SYN|FIN):
            self.snd = (self.snd+1)&0xffffffff
        return raw

    def connect(self):
        if self.state != 'CLOSED':
            raise ValueError('not closed')
        self.state = 'SYN_SENT'
        return self._send(SYN)

    def close(self):
        if self.state not in ('ESTABLISHED','CLOSE_WAIT'):
            raise ValueError('cannot close in current state')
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
        if flags & ACK and s.acknowledgment != self.snd:
            raise ValueError('unexpected acknowledgment')
        if state == 'LISTEN' and flags == SYN:
            self.rcv = (s.sequence+1)&0xffffffff
            self.state = 'SYN_RECEIVED'
            return self._send(SYN|ACK)
        if state == 'SYN_SENT' and flags == SYN|ACK:
            self.rcv = (s.sequence+1)&0xffffffff
            self.state = 'ESTABLISHED'
            return self._send(ACK)
        if s.sequence != self.rcv:
            raise ValueError('unexpected sequence')
        transitions = {('SYN_RECEIVED',ACK):'ESTABLISHED', ('FIN_WAIT_1',ACK):'FIN_WAIT_2',
                       ('LAST_ACK',ACK):'CLOSED'}
        if (state,flags) in transitions:
            self.state = transitions[state,flags]
            return None
        if flags == FIN|ACK and state in ('ESTABLISHED','FIN_WAIT_2'):
            self.rcv = (self.rcv+1)&0xffffffff
            self.state = 'CLOSE_WAIT' if state == 'ESTABLISHED' else 'TIME_WAIT'
            return self._send(ACK)
        raise ValueError('unexpected TCP control segment')

def demo():
    a = Connection('192.0.2.2','192.0.2.1',49152,9000,100)
    b = Connection('192.0.2.1','192.0.2.2',9000,49152,200,passive=True)
    b.receive(a.receive(b.receive(a.connect())))
    print(a.state,b.state)
    a.receive(b.receive(a.close()))
    b.receive(a.receive(b.close()))
    a.expire_time_wait()
    print(a.state,b.state)

if __name__ == '__main__':
    demo()
