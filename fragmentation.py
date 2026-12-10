"""IPv4 MTU fragmentation and bounded, strict datagram reassembly."""
from dataclasses import replace
from time import monotonic
from ipv4 import IPv4Packet, HEADER


def fragment(packet, mtu):
    if type(mtu) is not int or not 68 <= mtu <= 65535:
        raise ValueError('MTU must be 68..65535')
    if len(packet.encode()) <= mtu:
        return [packet]
    if packet.dont_fragment:
        raise ValueError('DF set: fragmentation required')
    step = (mtu - HEADER.size) // 8 * 8
    return [replace(packet, payload=packet.payload[i:i+step],
                    fragment_offset=packet.fragment_offset+i//8,
                    more_fragments=packet.more_fragments or i+step<len(packet.payload))
            for i in range(0,len(packet.payload),step)]


class Reassembler:
    """Reject overlaps, bound pending datagrams, expire from first arrival."""
    def __init__(self, timeout=30, max_pending=64, clock=monotonic):
        if timeout <= 0 or type(max_pending) is not int or max_pending < 1:
            raise ValueError('invalid reassembly limits')
        self.timeout, self.max_pending, self.clock = timeout, max_pending, clock
        self.pending = {}

    def expire(self):
        now = self.clock()
        for key, (created, _) in list(self.pending.items()):
            if now-created >= self.timeout:
                del self.pending[key]

    def push(self, raw):
        p = IPv4Packet.decode(raw)
        self.expire()
        if not p.more_fragments and not p.fragment_offset:
            return p
        key = (p.source,p.destination,p.protocol,p.identification)
        if key not in self.pending:
            if len(self.pending) >= self.max_pending:
                raise ValueError('reassembly capacity exceeded')
            self.pending[key] = (self.clock(), {})
        parts = self.pending[key][1]
        start = p.fragment_offset*8
        end = start+len(p.payload)
        try:
            for offset, old in parts.items():
                old_end = offset+len(old.payload)
                if offset == start and old.payload == p.payload and old.more_fragments == p.more_fragments:
                    return None
                if start < old_end and offset < end:
                    raise ValueError('overlapping fragments')
                if (not old.more_fragments and end > old_end) or (not p.more_fragments and old_end > end) or (not old.more_fragments and not p.more_fragments):
                    raise ValueError('conflicting final fragment')
            parts[start] = p
            cursor = 0
            ordered = []
            for offset, part in sorted(parts.items()):
                if offset != cursor:
                    return None
                ordered.append(part.payload)
                cursor += len(part.payload)
                if not part.more_fragments:
                    result = replace(parts[0], payload=b''.join(ordered), more_fragments=False)
                    result.encode()
                    del self.pending[key]
                    return result
            return None
        except ValueError:
            del self.pending[key]
            raise


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mtu', type=int, default=68)
    parser.add_argument('--size', type=int, default=200)
    args = parser.parse_args()
    p = IPv4Packet('192.0.2.2','192.0.2.1',b'x'*args.size)
    pieces = fragment(p,args.mtu)
    r = Reassembler()
    for piece in reversed(pieces):
        result = r.push(piece.encode())
    assert result == p
    print(f'{len(pieces)} fragments; {len(result.payload)} bytes reassembled')
