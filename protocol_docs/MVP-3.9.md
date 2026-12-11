# MVP 3.9 — Tier 9.2: Heartbeat and Health Check

`HeartbeatMonitor(timeout)` tracks client IDs using monotonic integer simulation ticks.
A client becomes disconnected when `now - last_seen >= timeout`. `advance(tick)`
returns newly expired IDs once, in registration order. `heartbeat(client, tick)`
first processes expirations (including at the exact deadline), then records the
arrival and restores the sender to healthy status. It returns any expirations
processed during that call; callers should consume both methods' return values.
`health(client)` reports unknown, healthy or disconnected. `forget(client)` removes
state. Invalid heartbeat input does not advance the clock.

Example: timeout 3, Alice last seen at 0, Bob at 2. At tick 3 Alice expires;
Bob remains healthy. Alice's next heartbeat restores health.

This is a logical failure detector, not a real socket keepalive or proof of failure.
Callers supply ticks and heartbeat arrivals; no automatic sending, wire format,
thread synchronization, authentication, or server shutdown is implemented.
Expired records remain until forgotten. A scan is O(number of registered clients).
The load-balancer integration test dispatches heartbeat payloads through logical
handler queues. Existing protocols are unchanged.

Run `python heartbeat.py` and `python -m unittest discover -s tests -v`.
