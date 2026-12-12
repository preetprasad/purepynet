# MVP 5.4 — CLI Visual Analyzer (original Tier 11.4)

`python cli_analyzer.py FILE.pcap [LIMIT]` displays a stable chronological ASCII
capture timeline with timestamps relative to the first record, captured/wire
lengths, protocol fields, and a capture-wide summary. The default display limit
is 100 records (0–10,000 supported); all records are validated before output.
`describe(packet, linktype, original_length=None)` returns text lines;
`analyze(reader, emit=print, *, limit=100)` emits lines and returns record count.
The PCAP reader's existing 100,000 record and 64 MiB captured-payload limits apply.

## Educational mapping (CITS3002 Computer Networks)

The relevant prior coursework discussions emphasized OSI/TCP-IP layering,
Ethernet addressing/framing, IPv4 TTL/checksums/fragmentation, TCP sequence and
ACK numbers, sliding windows, UDP ports and checksums, and Wireshark analysis.
This tool exposes those fields without requiring a GUI or third-party package.
Capture timeline and byte totals illustrate latency/overhead analysis; timestamp
span is not itself RTT, and capture truncation is not network packet loss.

## Supported fields and validation

- Ethernet II: source/destination MAC and EtherType; IPv4 payload (padding ignored).
- Raw IPv4: addresses, TTL, protocol, identification, header/total lengths,
  fragmentation flags and byte offsets, header checksum, options length.
- UDP: ports, length, checksum including pseudo-header; zero means not supplied.
- TCP: ports, sequence/ACK, flags, window, header length and pseudo-header checksum.
- ICMP: type/code, checksum and echo identifier/sequence.
- USER0: nested custom envelope IDs, flags, header/payload lengths and CRC-32.
  IDs 42–45 identify PPS/PPC/PPD/PPW; their private headers remain opaque.

Truncated records retain their original lengths; incomplete IP bodies and IP
fragments are never interpreted as complete transport segments. Malformed packet
bytes are reported rather than executed; bad PCAP record metadata rejects the
entire capture before display. Invalid checksums are diagnostic and not a claim
of malicious traffic. Invalid outer custom CRC stops nested parsing. All emitted
fields are numeric or fixed ASCII strings, avoiding terminal control injection.

## Limitations

Offline analysis only. No live capture, network injection, TCP stream or IP
fragment reassembly, VLAN/IPv6/ARP decoding, PCAPNG, FCS validation, decryption,
or cryptographic authentication checks. IPv4 and TCP option contents remain
opaque. This is a bounded educational field viewer, not a comprehensive protocol
conformance checker; a valid checksum alone does not establish packet validity.
Ethernet padding/trailers are not decoded. Sorting requires memory proportional
to the bounded capture. No new dependencies or utility imports in the core.
