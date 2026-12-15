# MVP 7.5 — Congestion and pacing

Proposed extension in `ROADMAP-5.1-to-10.0.md`, not an original README tier. Builds on 7.4 without changing its wire format or existing classes. No additional runtime dependencies.

## API and invariants

`PacedStream(sim, key, transmit, window=16, initial_cwnd=1, ssthresh=8, initial_rtt=4, min_spacing=1, **flow_options)` extends `FlowControlledStream`. Either peer may use the 7.4 flow adapter. The caller owns any chunk rejected with `BufferError` and retries after advancing the simulation; `send_credit` exposes the minimum of receiver credit, remaining sequence-span capacity and congestion-window capacity (it does not include the pacing deadline). `next_send_tick`, `spacing`, and `congestion.cwnd`, `.ssthresh`, `.losses` expose sender state. A newly sent chunk has a unique absolute sequence; prior wire rollover and window-update validation apply unchanged.

Slow start increases the chunk-counted congestion window by one per newly acknowledged chunk until the threshold. Congestion avoidance accumulates one credit per newly ACKed chunk and grows by one for every current-window-sized credit accumulation. Growth is capped by the configured send window. ACK snapshots count only previously pending sequences, so duplicate or reordered snapshots do not inflate the window. On a timeout, threshold becomes half the current outstanding flight (floor of two, capped at the local window), cwnd resets to one, and ACK growth for the affected sequence flight is suppressed until that flight drains. First timeouts within an existing loss epoch share one reduction; a timeout of a retransmitted frame can begin a new reduction. In-flight data is not revoked after a reduction; new sends stop until permitted, while existing frames remain eligible for retries.

Data and retransmission attempts share a pacing deadline with interval `max(min_spacing, ceil(SRTT / cwnd))`, in logical ticks; before the first RTT sample, the configured initial RTT is used. The deadline is reserved before calling the synchronous transmitter. Timeout callbacks wait for the next eligible pacing slot if necessary; deferred retransmissions have priority over new data. Waiting does not consume a retry. A valid late ACK cancels the deferred timer. Control traffic (window probes and ACKs) is exempt. No new timers survive close; the existing bounded retries and probe policy remain in force.

## Reproducible bottleneck experiment

Run `python stream_congestion.py` for seed 0, or import `congested_experiment(paced, chunks=60, queue_limit=4, seed=...)`. A deterministic FIFO forward bottleneck serializes one data frame per three ticks, with capacity four including the frame in service, then one propagation tick. The reverse path has seeded one-to-two-tick delivery; probes bypass the data queue. Both variants use the same receiver, send window, input and retry configuration. The application drains on each tick; the sender attempts as much as permitted before each tick. Completion is in-order delivery plus no outstanding data. The experiment counts data attempts, queue drops, retransmissions, peak queue and minimum spacing; it does not count control packets as data. Horizon is bounded and incomplete delivery is reported explicitly.

Observed results (60 chunks per run; four seeds, all delivered in order):

| Seed | Unpaced ticks | Paced ticks | Unpaced drops | Paced drops | Unpaced retransmits | Paced retransmits |
|---|---:|---:|---:|---:|---:|---:|
| 0 | 497 | 254 | 57 | 7 | 57 | 9 |
| 1 | 495 | 245 | 57 | 7 | 57 | 8 |
| 2 | 503 | 263 | 57 | 8 | 57 | 9 |
| 3 | 485 | 261 | 60 | 6 | 60 | 9 |

Both reached peak queue 4; paced data attempts were separated by at least one tick. These results are scenario-specific, not a general performance guarantee. Some retries occurred without queue drops (timeout before ACK arrival).

## Limits

Educational chunk-counted, loss/timeout-driven congestion control, not TCP Reno compliance or byte fairness. The earlier separate `congestion.Reno` implementation is intentionally unchanged. No fast retransmit, ECN, multi-flow fairness evaluation, idle cwnd restart, real network timing, authentication or negotiation is introduced. The sender remains application-polled, not an asynchronous queued writer. The existing 7.4 flow protocol and educational XOR are not secure. No claim of production readiness.

Tests cover growth, caps, stale and invalid ACKs, selective ACK accounting, synchronous callbacks, delayed ACKs, deferred retry priority/cancellation, receiver backpressure, rollover, failure cleanup and four reproducible bottleneck scenarios.
