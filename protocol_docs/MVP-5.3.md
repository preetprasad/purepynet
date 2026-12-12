# MVP 5.3 — Record and replay (original Tier 11.3)

Use the existing PcapWriter to record opaque packet bytes and integer microsecond timestamps. PcapReader reads classic PCAP 2.4 in either byte order, validates record lengths and timestamps, and preserves original wire length even for truncated captures. It supports the writer's three link types. Reserved global fields are ignored. The caller owns the stream.

`replay(PcapReader(stream), callback)` validates the entire capture before invoking callbacks, sorts by timestamp with stable file order for ties, and passes `(elapsed_us, captured_bytes, original_length)` relative to the earliest timestamp. Empty captures return zero. Callback errors propagate; prior callback effects are not rolled back. Replay uses a logical clock, not wall-clock delays or live packet injection. Use a fresh reader for a complete session.

Limits: 100,000 records, 64 MiB captured payload, 262,144 bytes per packet. Sorting requires memory proportional to the capture. Nanosecond PCAP, PCAPNG, multi-interface captures and reconstruction of truncated bytes are unsupported. No new runtime dependencies.

CLI: `python replay_engine.py capture.pcap` prints elapsed microseconds, captured length and original length for each record. Tests cover endian variants, stable ordering, truncation, malformed input, bounds and IPv4/UDP delivery.
