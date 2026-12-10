# MVP 0.6 — IPv4 header construction

The IPv4 codec uses a 20-byte header, version 4, IHL 5, zero DSCP/ECN and fragmentation fields, 16-bit total length and identification, TTL (default 64), protocol (default experimental 253), Internet checksum and two IPv4 addresses. Payload is binary, up to 65,515 bytes. Header checksum uses one's-complement addition; payload integrity remains covered by the outer CRC32. Options, fragmentation, forwarding and TTL decrement are deferred. TTL zero is rejected.

IPv4 packets are encapsulated in the existing MAC/CRC/stuffed frame using explicit binary mode. Legacy ASCII APIs remain unchanged. No on-wire mode negotiation: use matching endpoints. Run `python ipv4_echo.py server` and `python ipv4_echo.py client Hello`. Defaults use documentation-only simulated IPs and fixed simulated MACs; no real IP packets are emitted. The echo server binds the first valid source IP/MAC pair per connection. No authentication or routing is provided.
