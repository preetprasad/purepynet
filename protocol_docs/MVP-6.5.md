# MVP 6.5 — IPv6 base header (proposed roadmap extension)

RFC 8200 fixed 40-byte header: version (4 bits), traffic class (8), flow label (20), payload length (16), next header (8), hop limit (8), source and destination (128 each). Network byte order; no IPv6 header checksum. Payload length excludes the base header. Standard-library address parsing canonicalizes unscoped addresses; zone identifiers are interface metadata, not wire addresses. Hop limit zero is representable; forwarding policy is outside this codec.

IPv6Packet.encode/decode enforce exact packet length, field bounds and version. Extension headers and upper-layer payloads are opaque; no extension-chain validation, fragmentation, jumbograms, routing or neighbor discovery yet. Empty payloads are supported. Ethernet integration uses EtherType 0x86DD and strips only minimum-frame padding using the declared IPv6 length; Ethernet FCS is checked by EthernetFrame.decode first. No new dependencies or changes to previous modules. Physical interfaces are not tested.

Run `python ipv6.py` and `python -m unittest discover -s tests`. The roadmap remains unchanged.
