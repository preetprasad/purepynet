# MVP 2.0 — Tier 5.2 Compression

Opt-in compression wraps a valid MVP 1.9 presentation envelope. The first byte is 0 for stored bytes or 1 for a single RFC 1950 zlib stream (default compression level). The sender selects zlib only when its body is strictly smaller. Both peers must agree to use this wrapper; existing presentation APIs and wire formats are unchanged.

The complete wrapper and decompressed presentation envelope are each limited to 4096 bytes. Stored mode therefore permits at most 4095 bytes of presentation envelope; a full-size incompressible envelope is rejected, not silently truncated. Split application data or use the original presentation protocol by prior agreement. The decoder bounds expansion to 4097 bytes to detect overflow and rejects incomplete streams, trailing bytes, concatenated streams, unknown modes and invalid inner presentation data. No dictionary or streaming compression state is shared across messages.

Compression is not encryption or authentication. Do not compress secrets together with attacker-controlled data where compressed lengths are observable. Integration is tested with fragmented dialogue frames and cached replies; no live socket benchmark is included.

Run `python3 compression.py` and `python3 -m unittest discover -s tests -v`.
