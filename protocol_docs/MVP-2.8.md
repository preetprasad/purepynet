# MVP 2.8 — Tier 7.2 Logging and Metrics

Run `python concurrent_server.py --log-level INFO --log-file server.log --metrics`.
Connection open, close and handled error events are logged without payloads or credentials.
On shutdown the CLI prints a JSON snapshot. Embedders can pass a `ServerMetrics`
instance to `serve` and call `snapshot()` while running. Counters and latency aggregates
are protected by a lock; storage is constant size. Uptime uses a monotonic clock and
starts at metrics construction. Echo latency measures server encoding and sendall,
not network RTT or frame receive time. Only successful sends count. Filtered, CRC and
malformed counters are collected when each connection ends; categories can overlap.
Failures count handled socket/value exceptions, including inactivity timeout; normal
EOF is not a failure. No wire changes. Metrics are process-local, with no persistence,
percentiles, rotation or remote endpoint. Existing sequential CLI is unchanged.
