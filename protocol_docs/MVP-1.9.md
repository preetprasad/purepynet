# MVP 1.9 — Tier 5.1 Encoding and Decoding

Optional presentation envelope inside a Tier 4.3 dialogue payload: one octet encoding tag followed by encoded bytes. Tag 1 is strict UTF-8 (Python str), tag 2 raw binary (bytes), tag 3 canonical RFC 4648 standard padded Base64 (bytes). Unknown tags, invalid UTF-8, noncanonical Base64, and oversized envelopes are rejected. Empty values are valid. No implicit conversion or normalization occurs.

The dialogue payload limit is 4096 octets including the tag: raw and UTF-8 bodies may occupy 4095 octets, Base64 input at most 3069 octets. UTF-8 limits count encoded bytes, not characters. Base64 is not encryption. Both peers must opt into this envelope; existing raw dialogue behavior is unchanged. No encoding negotiation is provided.

Use `presentation.encode(value, Encoding.UTF8)` and `presentation.decode(payload)` (returns mode and value). Run `python presentation.py` for a demonstration and `python -m unittest discover -s tests -v` for regression tests.
