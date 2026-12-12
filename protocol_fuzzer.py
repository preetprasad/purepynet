"""Bounded, deterministic mutation testing of local protocol codecs."""
from random_backoff import RandomBackoff

MAX_SIZE = 65536
MAX_CASES = 4096
OPERATIONS = ('flip', 'replace', 'delete', 'insert', 'truncate', 'duplicate')


def mutations(packet, seed, cases=100):
    if not isinstance(packet, bytes) or len(packet) > MAX_SIZE:
        raise ValueError('invalid seed packet')
    if type(cases) is not int or not 1 <= cases <= MAX_CASES:
        raise ValueError('invalid case count')
    rng = RandomBackoff(seed)
    for index in range(cases):
        op = OPERATIONS[rng._below(len(OPERATIONS))]
        pos = rng._below(len(packet)) if packet else 0
        value = rng._below(256)
        if op == 'flip' and packet:
            wire = packet[:pos] + bytes((packet[pos] ^ (1 << (value % 8)),)) + packet[pos+1:]
        elif op == 'replace' and packet:
            wire = packet[:pos] + bytes((value,)) + packet[pos+1:]
        elif op == 'delete':
            wire = packet[:pos] + packet[pos+1:]
        elif op == 'truncate':
            wire = packet[:pos]
        elif op == 'duplicate' and packet:
            wire = packet[:pos] + packet[pos:pos+1] + packet[pos:]
        else:
            wire = packet[:pos] + bytes((value,)) + packet[pos:]
        yield index, op, wire[:MAX_SIZE]


def fuzz(packet, decode, encode, *, seed=1, cases=100):
    """Require canonical round trips for accepted packets; ValueError is rejection.

    Return counts and exact failing bytes, with seed/index for reproduction.
    Other decoder exceptions and all encoder exceptions are findings.
    """
    if not callable(decode) or not callable(encode):
        raise ValueError('codec callbacks required')
    if encode(decode(packet)) != packet:
        raise ValueError('seed must be a canonical valid packet')
    report = {'seed': seed, 'accepted': 0, 'rejected': 0, 'failures': []}
    for index, op, wire in mutations(packet, seed, cases):
        try:
            decoded = decode(wire)
        except ValueError:
            report['rejected'] += 1
            continue
        except Exception as exc:
            reason = 'decode:' + type(exc).__name__
        else:
            try:
                if encode(decoded) == wire:
                    report['accepted'] += 1
                    continue
                reason = 'noncanonical round trip'
            except Exception as exc:
                reason = 'encode:' + type(exc).__name__
        report['failures'].append({'index': index, 'operation': op, 'wire': wire, 'reason': reason})
    return report


def demo():
    from custom_protocol import wrap, unwrap
    from udp import Datagram, encapsulate, decapsulate
    from ipv4 import IPv4Packet
    packet = wrap(42, b'header', b'hello')
    def encode_envelope(value):
        layer, header, payload, nested = value
        return wrap(layer, header, payload, nested=nested)
    ip = encapsulate(Datagram(12345, 7, b'hello'), '192.0.2.2', '192.0.2.1').encode()
    def decode_udp(wire):
        p = IPv4Packet.decode(wire)
        decapsulate(p)
        return p
    for name, wire, decode, encode in (
        ('envelope', packet, unwrap, encode_envelope),
        ('IPv4/UDP', ip, decode_udp, lambda p: p.encode()),
    ):
        result = fuzz(wire, decode, encode, seed=42, cases=256)
        print(name, 'accepted', result['accepted'], 'rejected', result['rejected'], 'failures', len(result['failures']))
        if result['failures']:
            raise SystemExit(1)


if __name__ == '__main__':
    demo()
