# MVP 7.6 — UDP socket adapter (proposed roadmap extension)

`UDPAdapter` carries unchanged PurePyStream datagrams over real IPv4 loopback
UDP. Bind a numeric loopback address (port zero selects an ephemeral port),
configure one immutable peer, and pass `transmit` to FlowControlledStream or
PacedStream. Call `poll(stream.receive)` to dispatch incoming packets and advance
Simulation explicitly to drive retransmission and pacing. Close streams before
closing adapters. `python stream_udp.py` demonstrates the integration.

Default datagram limit is 4096 bytes, sufficient for current stream frames and
extended ACKs. Receive reads at most limit+1 bytes to detect truncation; foreign
sources and oversized packets are discarded. Poll budget bounds work even for
invalid packets. ValueError from the receive callback is counted as malformed;
other errors propagate. Nonblocking send queue exhaustion counts as loss.
No new dependencies or wire format changes. No background threads, DNS, IPv6,
wall-clock scheduler, authentication, or remote network support. Source filtering
is not authentication. OS socket buffers and scheduling remain platform-dependent.
Tests use actual loopback sockets and deliberate receive-side packet loss, with
logical timer advancement; they do not establish WAN performance.
