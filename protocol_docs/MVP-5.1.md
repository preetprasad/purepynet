# MVP 5.1 — Tier 11.1 Wireshark-compatible packet export

The original README explicitly specifies PCAP or PCAPNG export. This milestone
implements classic PCAP 2.4, little-endian, microsecond timestamps. The writer
uses Python integer byte conversions rather than struct or external libraries.

## Format

Global header (24 bytes): magic 0xa1b2c3d4 encoded little-endian, major/minor
2/4 (16 bits each), two reserved 32-bit fields set to zero, snaplen and LINKTYPE
(32 bits each). Each packet record has four little-endian uint32 fields:
seconds, microsecond fraction, captured length, original length; then captured
bytes. Snaplen defaults to 65535, maximum 262144. The record length is the
minimum of snaplen and supplied packet length. Full input is needed to report
original length correctly. The writer preserves capture order, even if timestamps
are out of order, and permits zero-byte and malformed captures for diagnostics.

Link types: 101 RAW (raw IP, use existing IPv4Packet.encode()), 1 Ethernet
(only actual Ethernet frames supplied by caller), 147 USER0 (opaque custom
protocol bytes; external dissector needed for semantic decoding). One link type
per file. The writer does not synthesize Ethernet headers or validate packets.
Timestamps are caller-supplied integer microseconds, 0 through 2^32 seconds
minus one microsecond. Use Unix epoch for wall-clock captures; simulated ticks
must be converted explicitly. No live capture, replay, PCAPNG or decryption.

## API and CLI

`PcapWriter(binary_stream, linktype=101, snaplen=65535)` writes the global header.
`write_packet(bytes, timestamp_us)` appends a record and returns captured length.
`count` reports successful writes. Caller owns stream, flush and close; short
writes or stream exceptions poison the writer because an incomplete record
cannot safely be undone. No append-to-existing-file or concurrent writing.

`python packet_capture.py NEW_FILE.pcap` creates two synthetic IPv4/UDP echo
packets (exclusive file creation, no overwrite). Open in Wireshark or tcpdump.
The automated tests check exact format bytes with a golden vector and a separate
struct-based reader, plus IPv4/UDP, QoS and fault-injection integration. External
analyzer verification depends on tool availability.

Reference: https://datatracker.ietf.org/doc/draft-ietf-opsawg-pcap/
and https://www.tcpdump.org/linktypes.html (classic PCAP and link-type registry).
