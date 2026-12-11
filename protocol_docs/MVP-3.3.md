# MVP 3.3 — Tier 8.2: Slotted ALOHA

`SlottedAloha(slot_ticks=1)` reuses the Pure ALOHA interval engine with a shared integer clock and fixed frame duration. Slot n occupies [n*T, (n+1)*T). `next_slot(tick)` rounds an arrival up to the next boundary without changing the clock. Callers submit attempts in nondecreasing time order using `transmit(sender, payload, tick)`. Off-boundary attempts and non-slot durations are rejected without mutation. Multiple attempts in one slot all collide; adjacent slots do not. `advance` and `results` retain the previous semantics. Payload bytes are opaque and unchanged.

For equal-length frames and Poisson attempts, theoretical normalized throughput is G exp(-G), maximized at G=1 (1/e). This is analytical, not a measured benchmark. The simulator assumes perfect synchronization, no propagation delay and no capture effect. It does not automatically queue arrivals or retry collisions. Existing Pure ALOHA remains unchanged. The only import is the project's own interval engine.

Run `python3 slotted_aloha.py` and `python3 -m unittest discover -s tests -v`.
