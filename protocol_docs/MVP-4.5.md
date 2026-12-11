# MVP 4.5 — Tier 10.2 PurePyStream

A logical datagram transport using custom_protocol layer 42. Six-byte header: kind (0 data, 1 selective ACK), compression mode (0 raw, 1 RLE), uint32 big-endian chunk sequence. Data is compressed only if smaller, then XORed with a manually shared repeating key offset by sequence. CRC covers the envelope. **XOR is educational obfuscation, not secure encryption; CRC and ACKs are unauthenticated.** Do not use on untrusted networks.

Chunks are 1–1024 bytes; RLE uses nonzero count/value pairs and bounded expansion. Both peers must agree on window (1–256) and key. Sequence starts at zero, never wraps. Sender bounds outstanding sequence span; receiver buffers within its window and delivers contiguous chunks exactly once within a session. Duplicate data is acknowledged again. Out-of-window data is discarded without ACK. ACKs remove individual pending frames. Caller schedules retransmit() and datagram delivery; no timers, socket adapter, handshake, congestion control, session identity or cryptographic authentication. Reliability assumes eventual successful delivery and no forged packets. State is not persisted. Use separate endpoint pairs for independent sessions.

Run `python purepystream.py` and `python -m unittest discover -s tests`.
