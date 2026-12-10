# MVP 1.2 — TCP handshake and termination

Tier 3.2 implements a fixed 20-byte TCP control header (IPv4 protocol 6), pseudo-header checksum, configured endpoint identity, three-way handshake and sequential graceful close. SYN and FIN consume one sequence number modulo 2^32. ACKs must match the next send sequence; incoming control segments must match the expected receive sequence after initial synchronization.

Run `python tcp.py` for a deterministic two-peer demonstration. Run `python -m unittest discover -s tests -v` for regression tests.

This is a control-only simulator: no application data, retransmission, simultaneous open/close, RST, options, timers, or sliding windows. TIME_WAIT expiry is explicit. Each connection is configured for one peer; no listener multiplexing. No OS TCP state is changed. NAT remains unsupported for protocol 6.
