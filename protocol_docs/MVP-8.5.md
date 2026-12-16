# MVP 8.5 — Active queue management

Proposed roadmap extension; no wire-format or existing class changes.
`ActiveQueueLink` extends MVP 8.4 DRR with deterministic, aggregate
packet-count admission control. A prospective depth at or above the configured
threshold (default ceil(0.75 * capacity)) marks ECN-capable arrivals; other
arrivals are dropped early. At hard capacity all arrivals are tail-dropped.
Capability is an explicit simulation-only boolean; it does not inspect IP bits.
Threshold 1 rejects every non-capable arrival, intentionally; choose a higher
threshold for normal non-ECN traffic. All queues and metadata are bounded by
capacity. Marks are carried beside immutable payloads in per-class FIFO queues.

`step()` retains its existing pair-or-None return; `step_delivery()` advances
one tick and returns an immutable Delivery with priority, payload, mark and
sojourn time. `last_delivery` is cleared on idle/token-wait ticks. Delay is
measured from enqueue tick to successful departure tick (minimum one), includes
token waiting, and excludes propagation. Statistics include per-class early
and tail drops, admitted/delivered marks, delay sum/max/mean (None if no
sample). Rejected or invalid packets do not enter the queues. No new dependency.

Run `python active_queue.py` for a deterministic 1000-tick overload experiment:
two 64-byte arrivals per tick, one departure maximum, one class, capacity 32,
threshold 24. Drain after input stops. It compares non-ECN early drop with
legacy DRR tail drop; results are scenario-specific and do not establish
real-world latency or closed-loop congestion control. Mark-capable senders
are not automatically rate-controlled; a nonresponsive sender can fill the
queue and incur tail drops. No RED/CoDel, real IP ECN, byte-based admission,
or transport feedback in this milestone.
