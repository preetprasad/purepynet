# MVP 1.3 — TCP sequence and ACK numbers (Tier 3.3)

The existing 20-byte TCP header now supports binary data in ACK segments. The
IPv4 pseudo-header checksum covers the full segment, including odd-length data.
Maximum segment payload is 65,495 bytes (65,535 minus 20-byte IPv4 and TCP headers).
Control-only packets from MVP 1.2 remain unchanged.

## State and API

`Connection(..., send_window=65535, receive_capacity=65535)` sets independent
local limits in bytes (1–65,535). `snd_una`, `snd_nxt`, `rcv_nxt`, `in_flight`
and `available_window` expose sequence state; `snd` and `rcv` remain compatible.
Sequence arithmetic is modulo 2^32; SYN and FIN each consume one sequence number.

After the existing handshake, `send_data(bytes)` returns one encoded IPv4 packet.
`receive(packet)` delivers contiguous data to the receive buffer and returns a
cumulative ACK packet. Deliver that ACK back to the sender. Pure ACKs return None.
`read()` drains contiguous application bytes, not message boundaries. A sender
can send multiple segments before ACKs arrive, within its fixed window.

Cumulative ACKs retire all acknowledged bytes, including partial segments;
duplicate and stale ACKs do not rewind state. Future and half-space ambiguous
ACKs raise ValueError. The receive policy is Go-Back-N: discard out-of-order,
overlapping or duplicate segments and ACK the last contiguous byte boundary.
`retransmit()` explicitly replays outstanding segments (with acknowledged
prefixes trimmed), without advancing the sequence counter. Retransmission is
caller-driven, not timed. A full receive buffer drops the new segment; the
application must drain it and the caller retry. Configure segment sizes to fit
receiver capacity; dynamic advertised-window negotiation is deferred to 1.5.

Close requires all locally transmitted data to be acknowledged. The passive
closer may send in CLOSE_WAIT, and the active closer may receive in FIN_WAIT_2.
Concurrent FIN/data in FIN_WAIT_1, simultaneous close, lost control recovery,
RST, TCP options, timers, congestion control and automatic retries remain out of
scope. Pure ACKs permit a bounded sequence deviation for simulated reordering.
This is a simulated TCP protocol, not a production TCP stack or raw socket service.

## Run

`python3 tcp.py` demonstrates handshake, data transfer and termination.
`python3 -m unittest discover -s tests -v` runs all regression and data tests.
The socketpair integration test carries TCP data and ACK packets inside the
existing CRC-protected binary data-link frames; it is not a new network daemon.
