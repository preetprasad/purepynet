# MVP 1.0 — ICMP and diagnostics

ICMPv4 protocol 1 uses an eight-byte fixed message header: type, code, 16-bit Internet checksum, and four type-specific bytes. Echo types 8 and 0 preserve identifier, sequence and data. Errors 3/0 (network unreachable) and 11/0 (time exceeded in transit) quote the original fixed IPv4 header and up to eight payload bytes. The checksum covers the complete ICMP message, including odd-length payload padding for calculation only.

`Router.process` wraps the existing forwarding API without changing its exceptions. Errors are suppressed for noninitial fragments, ICMP errors and certain invalid or multicast addresses. Directed broadcast detection is not implemented. `probe` and `traceroute` operate on an explicitly ordered simulated path, not a topology discovery engine; replies are returned directly, without reverse routing or timing measurements. NAT remains limited to experimental protocol 253. No raw sockets or OS routing changes.

Run `python icmp.py ping`, `python icmp.py traceroute`, and `python -m unittest discover -s tests -v`.
