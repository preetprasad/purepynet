# MVP 5.8 — mDNS / service discovery (original Tier 12.4)

Implements an educational subset of RFC 6762 and RFC 6763: DNS header,
questions and PTR/SRV/A/TXT records, backward compression pointers on read,
absolute ASCII names, case-insensitive lookup, logical TTL expiry, refresh,
and one-second goodbye grace. Announcements are encoded as DNS responses and
fed to independent receiver caches; no real multicast sockets are opened.
The standard mDNS IPv4 destination is 224.0.0.251 UDP port 5353.

Run `python mdns.py` and `python -m unittest discover -s tests -v`.
The codec rejects truncated fields, invalid pointers and oversized packets;
cache updates are atomic and limited to 1024 records. Unknown record types
are skipped. The encoder emits uncompressed names. The decoder accepts a
restricted header subset, not all legal DNS messages. No probing, conflict
resolution, cache-flush processing, known-answer suppression, query responder,
IPv6, authentication or real multicast interoperability is claimed. TXT
records are retained but not included in endpoint lookup. Logical time is
advanced explicitly. No external dependencies.
