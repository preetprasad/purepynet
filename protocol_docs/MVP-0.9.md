# MVP 0.9 — Dynamic IPv4 NAT

`NAT(private_network, public_pool, timeout=60, clock=monotonic)` implements dynamic one-to-one address translation for experimental protocol 253. `outbound(raw)` rewrites the source and `inbound(raw)` reverses the destination using an active mapping. Both validate IPv4 and regenerate its checksum; TTL is unchanged (routing decrements it separately). Re-encapsulate translated packets with encode_frame(binary=True) to regenerate link CRC.

Mappings are allocated in pool order, refreshed in either direction, and expire at the idle timeout. Pool exhaustion and unknown inbound addresses raise NATError. State is bounded by pool size. Expiration is lazy or explicit via expire(). The clock must be monotonic. This is single-threaded address-only NAT, not PAT or a firewall: any external peer may reach an active mapping, and delayed traffic after address reuse can reach the new owner. No OS network settings are modified. TCP/UDP and other protocols are rejected because transport checksums are not implemented. Fragmented packets must be reassembled first; fragment after translation if needed. Hairpin translation is unsupported.

Run `python nat.py` for a round-trip demonstration and `python -m unittest discover -s tests -v` for regression tests.
