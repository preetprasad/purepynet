"""Bounded educational mDNS/DNS-SD codec and logical multicast cache."""
PTR, TXT, A, SRV = 12, 16, 1, 33
MAX_PACKET = 9000


def name_wire(name):
    if not isinstance(name, str) or not name.endswith('.'):
        raise ValueError('absolute DNS name required')
    labels = name[:-1].split('.') if name != '.' else []
    out = bytearray()
    for label in labels:
        raw = label.encode('ascii')
        if not 1 <= len(raw) <= 63 or any(c < 33 or c > 126 for c in raw):
            raise ValueError('invalid label')
        out.extend(bytes([len(raw)]) + raw)
    out.append(0)
    if len(out) > 255:
        raise ValueError('name too long')
    return bytes(out)


def read_name(packet, pos):
    labels, seen, end, length = [], set(), None, 1
    while True:
        if pos >= len(packet) or pos in seen:
            raise ValueError('invalid DNS name pointer')
        seen.add(pos)
        n = packet[pos]
        if n & 192 == 192:
            if pos + 1 >= len(packet):
                raise ValueError('short pointer')
            target = ((n & 63) << 8) | packet[pos + 1]
            if target >= pos:
                raise ValueError('non-backward pointer')
            if end is None:
                end = pos + 2
            pos = target
            continue
        if n > 63 or pos + 1 + n > len(packet):
            raise ValueError('invalid label length')
        pos += 1
        if not n:
            return '.'.join(labels) + '.', end if end is not None else pos
        raw = packet[pos:pos+n]
        if any(c < 33 or c > 126 or c == 46 for c in raw):
            raise ValueError('unsupported label')
        labels.append(raw.decode('ascii').lower())
        length += n + 1
        if length > 255:
            raise ValueError('name too long')
        pos += n


def u(value, size):
    if type(value) is not int or not 0 <= value < 1 << (8*size):
        raise ValueError('integer out of range')
    return value.to_bytes(size, 'big')


def encode(questions=(), records=(), response=False):
    if len(questions) + len(records) > 128:
        raise ValueError('too many records')
    out = bytearray(b'\0\0' + u(0x8400 if response else 0, 2) + u(len(questions), 2) + u(len(records), 2) + b'\0'*4)
    for name, typ in questions:
        out.extend(name_wire(name) + u(typ, 2) + b'\0\1')
    for name, typ, ttl, data in records:
        if typ == PTR:
            raw = name_wire(data)
        elif typ == SRV:
            priority, weight, port, host = data
            raw = u(priority, 2) + u(weight, 2) + u(port, 2) + name_wire(host)
        elif typ == A:
            raw = bytes(data)
            if len(raw) != 4:
                raise ValueError('invalid A record')
        elif typ == TXT:
            raw = b''.join(u(len(s), 1) + s for s in data) or b'\0'
        else:
            raise ValueError('unsupported record type')
        out.extend(name_wire(name) + u(typ, 2) + b'\0\1' + u(ttl, 4) + u(len(raw), 2) + raw)
    if len(out) > MAX_PACKET:
        raise ValueError('packet too large')
    return bytes(out)


def decode(packet):
    if not 12 <= len(packet) <= MAX_PACKET:
        raise ValueError('invalid packet length')
    def num(p, n):
        if p+n > len(packet):
            raise ValueError('truncated field')
        return int.from_bytes(packet[p:p+n], 'big')
    flags = num(2, 2)
    counts = [num(p, 2) for p in (4, 6, 8, 10)]
    if num(0, 2) or flags & 0x7bff or sum(counts) > 128:
        raise ValueError('unsupported DNS header')
    pos, questions, records = 12, [], []
    for _ in range(counts[0]):
        name, pos = read_name(packet, pos)
        typ, cls = num(pos, 2), num(pos+2, 2)
        pos += 4
        if cls & 0x7fff == 1:
            questions.append((name, typ))
    for _ in range(sum(counts[1:])):
        name, pos = read_name(packet, pos)
        typ, cls, ttl, size = num(pos, 2), num(pos+2, 2), num(pos+4, 4), num(pos+8, 2)
        pos += 10
        end = pos + size
        if end > len(packet):
            raise ValueError('truncated RDATA')
        data = None
        if typ == PTR:
            data, stop = read_name(packet, pos)
            if stop != end:
                raise ValueError('invalid PTR length')
        elif typ == SRV:
            if size < 7:
                raise ValueError('short SRV')
            host, stop = read_name(packet, pos+6)
            if stop != end:
                raise ValueError('invalid SRV length')
            data = (num(pos, 2), num(pos+2, 2), num(pos+4, 2), host)
        elif typ == A:
            if size != 4:
                raise ValueError('invalid A length')
            data = packet[pos:end]
        elif typ == TXT:
            strings, cursor = [], pos
            while cursor < end:
                n = packet[cursor]
                cursor += 1
                if cursor+n > end:
                    raise ValueError('short TXT string')
                strings.append(packet[cursor:cursor+n])
                cursor += n
            data = tuple(strings)
        if data is not None and cls & 0x7fff == 1:
            records.append((name, typ, ttl, data))
        pos = end
    if pos != len(packet):
        raise ValueError('trailing bytes')
    return bool(flags & 0x8000), tuple(questions), tuple(records)


class Discovery:
    def __init__(self):
        self.now = 0
        self.cache = {}

    def advance(self, seconds):
        if type(seconds) is not int or seconds < 0:
            raise ValueError('invalid time')
        self.now += seconds
        self.cache = {k:v for k,v in self.cache.items() if v > self.now}

    def receive(self, packet):
        response, _, records = decode(packet)
        if not response:
            return
        updated = dict(self.cache)
        for name, typ, ttl, data in records:
            key = (name, typ, data)
            if ttl == 0:
                if key in updated:
                    updated[key] = min(updated[key], self.now+1)
            else:
                updated[key] = self.now + ttl
        if len(updated) > 1024:
            raise ValueError('cache capacity exceeded')
        self.cache = updated

    def lookup(self, service):
        service = service.lower()
        results = []
        for name, typ, instance in self.cache:
            if name != service or typ != PTR:
                continue
            for owner, kind, srv in self.cache:
                if owner == instance and kind == SRV:
                    for host, atype, addr in self.cache:
                        if host == srv[3] and atype == A:
                            results.append((instance, srv[2], addr))
        return tuple(sorted(set(results)))


def announce(service, instance, host, port, address, ttl=120, txt=()):
    return encode(records=((service, PTR, ttl, instance), (instance, SRV, ttl, (0,0,port,host)), (host,A,ttl,address), (instance,TXT,ttl,txt)), response=True)


if __name__ == '__main__':
    cache = Discovery()
    service = '_echo._udp.local.'
    cache.receive(announce(service, 'node.'+service, 'node.local.', 7, b'\xc0\x00\x02\x01', ttl=5))
    print('discovered', cache.lookup(service))
    cache.advance(5)
    print('expired', cache.lookup(service))
