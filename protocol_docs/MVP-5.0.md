# MVP 5.0 — Tier 10.7 Energy simulation and QoS

EnergyLink models one logical output link. enqueue(bytes, priority) accepts
nonempty packets no larger than burst, with priorities 0 (high), 1 (normal),
2 (low). A shared bounded queue drops new arrivals when full. step() advances
one tick, refills a byte token bucket capped at burst, and transmits at most one
packet. Weighted round robin uses 4:2:1 packet slots, skipping empty classes;
if the selected head lacks tokens it waits, preventing large-packet starvation.
FIFO is preserved within each class. The ratio is packet-based, not byte-based.

States are idle, active and sleep. After idle_ticks consecutive empty ticks,
the link sleeps; queued traffic wakes it immediately with a wake cost. A blocked
nonempty queue remains idle. Energy is an integer in configurable abstract units:
idle/sleep cost per tick, active cost plus per-byte cost per transmission, and
additional wake cost. Defaults are illustrative, not calibrated hardware values.
The initial token bucket is full. stats() returns counters and queue lengths.
The model is single-threaded, caller-driven, and does not implement real power
management, latency guarantees, receiver feedback or network-wide scheduling.
Integrate by passing emitted bytes to existing logical protocol/fault modules.
Run python energy_qos.py and python -m unittest discover -s tests -v.
