"""Tier 10.1: bounded, nested custom packet envelopes (not real OSI wire formats)."""

MAX_PACKET = 65536
MAX_DEPTH = 16


def checksum(data):
    """Scratch-built CRC-32/ISO-HDLC."""
    value = 0xffffffff
    for byte in data:
        value ^= byte
        for _ in range(8):
            value = (value >> 1) ^ (0xedb88320 if value & 1 else 0)
    return value ^ 0xffffffff


def _validate_layer(layer):
    if type(layer) is not int or not 1 <= layer <= 255:
        raise ValueError('layer ID must be 1..255')


def wrap(layer, header, payload, *, nested=False):
    _validate_layer(layer)
    if not isinstance(header, bytes) or not isinstance(payload, bytes):
        raise ValueError('header and payload must be bytes')
    if type(nested) is not bool or len(header) > 65535 or len(header) + len(payload) + 14 > MAX_PACKET:
        raise ValueError('invalid envelope size or nesting flag')
    body = b'PP' + bytes((layer, int(nested))) + len(header).to_bytes(2, 'big') + len(payload).to_bytes(4, 'big') + header + payload
    return body + checksum(body).to_bytes(4, 'big')


def unwrap(packet):
    if not isinstance(packet, bytes) or not 14 <= len(packet) <= MAX_PACKET or packet[:2] != b'PP':
        raise ValueError('invalid envelope')
    layer, flag = packet[2:4]
    _validate_layer(layer)
    h = int.from_bytes(packet[4:6], 'big')
    p = int.from_bytes(packet[6:10], 'big')
    if flag not in (0, 1) or 14 + h + p != len(packet):
        raise ValueError('invalid envelope lengths or flags')
    if checksum(packet[:-4]) != int.from_bytes(packet[-4:], 'big'):
        raise ValueError('envelope CRC mismatch')
    return layer, packet[10:10+h], packet[10+h:-4], bool(flag)


def build(layers, payload):
    """Build outer-to-inner (layer ID, header bytes) sequence around payload."""
    if not isinstance(layers, (tuple, list)) or not 1 <= len(layers) <= MAX_DEPTH:
        raise ValueError('invalid layer count')
    for index, (layer, header) in enumerate(reversed(layers)):
        payload = wrap(layer, header, payload, nested=index != 0)
    return payload


def parse(packet):
    layers = []
    for _ in range(MAX_DEPTH):
        layer, header, packet, nested = unwrap(packet)
        layers.append((layer, header))
        if not nested:
            return tuple(layers), packet
    raise ValueError('nesting depth exceeded')


if __name__ == '__main__':
    packet = build([(1, b'Ethernet'), (2, b'IP'), (3, b'TCP'), (4, b'APP')], b'hello')
    print(parse(packet))
