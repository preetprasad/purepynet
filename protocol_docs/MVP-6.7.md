# MVP 6.7 — IPv6 UDP (proposed engineering extension)

Implements RFC 768 UDP with RFC 8200 section 8.1 IPv6 pseudo-header:
16-byte source, 16-byte destination, 32-bit upper-layer length, three zero
bytes and next-header 17. The existing one's-complement checksum routine
handles odd byte counts; a computed zero is transmitted as 0xffff. Incoming
zero checksums, inconsistent lengths and checksum mismatches are rejected.

`udp6.Datagram` encodes and decodes wire bytes; `encapsulate` and `decapsulate`
operate on `IPv6Packet`. `python udp6.py` demonstrates delivery through NDHost
and a learning switch. IPv4 UDP is unchanged. No new dependencies.

Scope: direct UDP next header only; no extension headers, fragmentation,
jumbograms, zero-checksum tunnel exceptions or physical NIC interoperability.
Codec maximum payload is 65527 bytes; simulated Ethernet limits it to 1452.
UDP remains unreliable and checksums do not authenticate peers. No roadmap change.
