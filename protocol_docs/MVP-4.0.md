# MVP 4.0 — Tier 9.3: Checkpointing and Recovery

At a quiescent simulation point, `snapshot(pool, monitor)` encodes the logical
load balancer queues (including binary payloads) and heartbeat clock, timeout,
registration order and already-reported expirations. The format is `PPN1`, a
four-byte big-endian CRC-32, then ASCII JSON (maximum 16 MiB). `restore(raw)`
validates the envelope and state and returns new independent objects. It never
mutates the original objects. CRC detects accidental corruption, not forgery.

`save(path, pool, monitor)` writes and fsyncs a temporary file in the same
directory, then atomically replaces the destination. `load(path)` bounds reads
and restores the checkpoint. Failed replacement preserves the old file. Parent
directory fsync is not performed; power-loss durability is not guaranteed.
No live sockets, threads, in-flight requests, authentication state or automatic
periodic checkpointing are captured. Callers must serialize access and schedule
checkpoints. The implementation uses standard-library JSON and filesystem APIs.

Run `python checkpoint.py` and `python -m unittest discover -s tests -v`.
