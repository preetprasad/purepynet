# MVP 0.7 — IPv4 routing and TTL

`routing.py` implements a simulated forwarding plane for the existing fixed-header IPv4 codec. Routes specify a canonical IPv4 CIDR, logical interface, optional next hop and nonnegative metric. Lookup selects longest prefix, then lowest metric, then insertion order. A direct route uses the destination as next hop. A default route is optional.

`forward(raw, table)` validates the incoming IPv4 packet, rejects TTL 1 with `TTLExpired`, rejects missing routes with `NoRoute`, and returns serialized packet bytes with TTL decremented once and a fresh header checksum, plus logical egress interface and next hop. TTL zero is already rejected by the existing codec. Payload and other supported header fields remain unchanged. No ICMP, ARP, real interface transmission, dynamic routing or fragmentation is implemented. The caller can encapsulate the result in a new Tier 1 frame with appropriate MAC addresses and CRC. Existing echo modes remain unchanged.

Example: `python routing.py 198.51.100.7 --ttl 2 --route 198.51.100.0/24 lan` prints `lan next-hop=198.51.100.7 ttl=1`.

Tests: `python -m unittest discover -s tests -v`.
