# MVP 4.4 — Tier 10.1 Custom Protocol Builder

A dependency-free educational envelope supports arbitrary numeric layer IDs and opaque header bytes. Convention: 1 Ethernet, 2 IP, 3 TCP, 4 application; these are labels, not actual interoperable Ethernet/IP/TCP encodings.

Wire layout (big endian): magic `PP` (2 bytes), layer ID (1), nested flag (1, 0 or 1), header length (2), payload length (4), header, payload, CRC-32/ISO-HDLC (4, over all preceding bytes). Each layer has its own trailer. Maximum envelope size 65536 bytes, maximum nesting 16. Empty headers and payloads are allowed. CRC is error detection, not authentication.

`build(layers, payload)` takes outermost-to-innermost pairs; `parse(packet)` returns the pairs and original payload. `wrap` and `unwrap` operate on one envelope. Parsing rejects invalid magic, lengths, flags, IDs, CRCs and excess nesting; a nested flag requires a valid inner envelope. No new imports. Full-packet CRC at each layer costs O(depth × packet size). No streaming parser or real network interoperability is claimed.

Run `python custom_protocol.py` and `python -m unittest discover -s tests -v`.
