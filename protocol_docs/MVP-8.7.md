# MVP 8.7 — Broker durability (proposed roadmap extension)

Explicit save/load of retained PurePyDatagram deliveries at quiescent points.
PPB1 format: four-byte magic/version, big-endian CRC32 of body, uint16 count,
then count entries of uint16 length and existing retained DELIVERY wire bytes.
Canonical topic order on write; bounded size/count, duplicate topics, invalid
flags, empty retained values, truncation and trailing bytes rejected on read.
Recovery creates a fresh broker with empty client/subscription queues and counters.
No wire changes or dependencies. Save uses same-directory temporary file,
file fsync and atomic replace; directory fsync is not provided, so power-loss
persistence of rename is not guaranteed. CRC detects accidental corruption,
not malicious tampering. Single-threaded, explicit checkpoints only; no WAL,
automatic publish persistence, exactly-once delivery or concurrent writer support.
Run `python broker_durability.py` for a restart demonstration.
