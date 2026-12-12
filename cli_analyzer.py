"""Offline ASCII packet and capture timeline analyzer (Tier 11.4)."""
from packet_capture import LINKTYPE_RAW, LINKTYPE_ETHERNET, LINKTYPE_USER0, MAX_SNAPLEN
from replay_engine import PcapReader
from ipv4 import checksum as ip_checksum
from custom_protocol import checksum as crc32, MAX_DEPTH, MAX_PACKET


def _uint(data, start, end):
    return int.from_bytes(data[start:end], 'big')


def _address(data):
    return '.'.join(str(b) for b in data)


def _mac(data):
    return ':'.join('%02x' % b for b in data)


def _transport(data, protocol, pseudo, lines):
    if protocol == 17:
        if len(data) < 8:
            lines.append('  UDP: malformed (short header)')
            return
        length = _uint(data, 4, 6)
        check = _uint(data, 6, 8)
        valid_length = length == len(data)
        status = ('not supplied' if not check else 'valid' if ip_checksum(pseudo + data) == 0 else 'invalid') if valid_length else 'not checked'
        lines.append('  UDP: src=%d dst=%d length=%d checksum=0x%04x (%s)' % (_uint(data, 0, 2), _uint(data, 2, 4), length, check, status))
        if not valid_length:
            lines.append('  UDP: malformed (length mismatch)')
            return
        lines.append('  Payload: %d bytes' % (len(data) - 8))
    elif protocol == 6:
        if len(data) < 20:
            lines.append('  TCP: malformed (short header)')
            return
        size = (data[12] >> 4) * 4
        if not 20 <= size <= len(data):
            lines.append('  TCP: malformed (data offset)')
            return
        bits = ((data[12] & 1) << 8) | data[13]
        flags = ','.join(name for i, name in enumerate(('FIN','SYN','RST','PSH','ACK','URG','ECE','CWR','NS')) if bits & (1 << i)) or 'none'
        lines.append('  TCP: src=%d dst=%d seq=%d ack=%d flags=%s window=%d header=%d checksum=0x%04x (%s)' % (_uint(data,0,2), _uint(data,2,4), _uint(data,4,8), _uint(data,8,12), flags, _uint(data,14,16), size, _uint(data,16,18), 'valid' if ip_checksum(pseudo + data) == 0 else 'invalid'))
        lines.append('  Payload: %d bytes' % (len(data) - size))
    elif protocol == 1:
        if len(data) < 8:
            lines.append('  ICMP: malformed (short header)')
            return
        lines.append('  ICMP: type=%d code=%d checksum=0x%04x (%s)' % (data[0], data[1], _uint(data,2,4), 'valid' if ip_checksum(data) == 0 else 'invalid'))
        if data[0] in (0, 8):
            lines.append('  Echo: identifier=%d sequence=%d' % (_uint(data,4,6), _uint(data,6,8)))
    else:
        lines.append('  Transport: protocol %d not decoded' % protocol)


def _ipv4(data, lines, truncated):
    if len(data) < 20:
        lines.append('  IPv4: %s (short header)' % ('incomplete' if truncated else 'malformed'))
        return
    if data[0] >> 4 != 4:
        lines.append('  IP: unsupported version %d' % (data[0] >> 4))
        return
    size = (data[0] & 15) * 4
    length = _uint(data, 2, 4)
    if size < 20 or length < size:
        lines.append('  IPv4: malformed (header or total length)')
        return
    if size > len(data):
        lines.append('  IPv4: %s (short options/header)' % ('incomplete' if truncated else 'malformed'))
        return
    frag = _uint(data, 6, 8)
    offset = (frag & 8191) * 8
    lines.append('  IPv4: %s -> %s ttl=%d protocol=%d id=%d header=%d total=%d' % (_address(data[12:16]), _address(data[16:20]), data[8], data[9], _uint(data,4,6), size, length))
    lines.append('  IPv4: DF=%d MF=%d offset=%d bytes checksum=0x%04x (%s)' % (bool(frag & 0x4000), bool(frag & 0x2000), offset, _uint(data,10,12), 'valid' if ip_checksum(data[:size]) == 0 else 'invalid'))
    if length > len(data):
        lines.append('  IPv4: %s (declared length exceeds captured bytes); transport not decoded' % ('incomplete' if truncated else 'malformed'))
        return
    if frag & 0x8000 or (frag & 0x4000 and (offset or frag & 0x2000)):
        lines.append('  IPv4: malformed (fragment flags)')
        return
    if offset or frag & 0x2000:
        lines.append('  Fragment: transport not decoded until reassembly')
        return
    body = data[size:length]
    pseudo = data[12:20] + bytes((0, data[9])) + len(body).to_bytes(2, 'big')
    _transport(body, data[9], pseudo, lines)


def _custom(data, lines, truncated):
    names = {42: 'PPS', 43: 'PPC', 44: 'PPD', 45: 'PPW'}
    for depth in range(MAX_DEPTH):
        prefix = '  ' * (depth + 1)
        if len(data) < 10 or data[:2] != b'PP':
            lines.append(prefix + 'Custom: %s (prefix)' % ('incomplete' if truncated and len(data) < 10 else 'malformed'))
            return
        layer, flag = data[2:4]
        h, p = _uint(data,4,6), _uint(data,6,10)
        length = 14 + h + p
        lines.append(prefix + 'Custom: layer=%d (%s) nested=%d header=%d payload=%d' % (layer,names.get(layer,'generic'),flag,h,p))
        if not layer or flag not in (0,1) or length > MAX_PACKET:
            lines.append(prefix + 'Custom: malformed (fields)')
            return
        if len(data) != length:
            lines.append(prefix + 'Custom: %s (length mismatch)' % ('incomplete' if truncated and len(data) < length else 'malformed'))
            return
        check = _uint(data,len(data)-4,len(data))
        valid = crc32(data[:-4]) == check
        lines.append(prefix + 'CRC-32=0x%08x (%s)' % (check,'valid' if valid else 'invalid'))
        if not valid or not flag:
            return
        data = data[10+h:-4]
        truncated = False
    lines.append('  Custom: malformed (nesting limit)')


def describe(packet, linktype, original_length=None):
    """Return ASCII field lines; inspect opaque bytes without executing payloads."""
    if not isinstance(packet, bytes) or len(packet) > MAX_SNAPLEN:
        raise ValueError('invalid packet')
    if original_length is None:
        original_length = len(packet)
    if type(original_length) is not int or not len(packet) <= original_length <= 0xffffffff:
        raise ValueError('invalid original length')
    truncated = original_length > len(packet)
    lines = ['  Capture: %d/%d bytes%s' % (len(packet),original_length,' (truncated)' if truncated else '')]
    if linktype == LINKTYPE_ETHERNET:
        if len(packet) < 14:
            lines.append('  Ethernet: %s (short header)' % ('incomplete' if truncated else 'malformed'))
            return tuple(lines)
        kind = _uint(packet,12,14)
        lines.append('  Ethernet: %s -> %s type=0x%04x' % (_mac(packet[6:12]),_mac(packet[:6]),kind))
        if kind == 0x0800:
            _ipv4(packet[14:],lines,truncated)
        else:
            lines.append('  Ethernet payload: unsupported EtherType')
    elif linktype == LINKTYPE_RAW:
        _ipv4(packet,lines,truncated)
    elif linktype == LINKTYPE_USER0:
        _custom(packet,lines,truncated)
    else:
        raise ValueError('unsupported link type')
    return tuple(lines)


def analyze(reader, emit=print, *, limit=100):
    """Validate all records; display a bounded, stable chronological timeline."""
    if type(limit) is not int or not 0 <= limit <= 10000 or not callable(emit):
        raise ValueError('invalid display limit or callback')
    records = sorted(reader, key=lambda r: r[0])
    start = records[0][0] if records else 0
    duration = records[-1][0] - start if records else 0
    for i, (time, packet, wire) in enumerate(records[:limit]):
        emit('#%d +%d us | captured=%d wire=%d' % (i+1,time-start,len(packet),wire))
        for line in describe(packet,reader.linktype,wire):
            emit(line)
    captured = sum(len(p) for _,p,_ in records)
    original = sum(w for _,_,w in records)
    emit('Summary: %d packets, %d captured bytes, %d wire bytes, %d us span; %d omitted' % (len(records),captured,original,duration,max(0,len(records)-limit)))
    return len(records)


if __name__ == '__main__':
    import sys
    if len(sys.argv) not in (2,3):
        sys.exit('usage: python cli_analyzer.py FILE.pcap [LIMIT]')
    try:
        with open(sys.argv[1],'rb') as stream:
            analyze(PcapReader(stream),limit=int(sys.argv[2]) if len(sys.argv)==3 else 100)
    except (OSError, ValueError) as exc:
        sys.exit('analysis error: ' + str(exc))
