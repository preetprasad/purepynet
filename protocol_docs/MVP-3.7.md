# MVP 3.7 — Tier 8.6: jitter and random backoff

`RandomBackoff(seed, slot_ticks=1, jitter_ticks=0, exponent_cap=10,
max_attempts=16)` provides reproducible retry scheduling without library imports.
After collision n, choose a uniform slot from 0 through 2^min(n, cap)-1
and independent pseudorandom jitter from 0 through jitter_ticks inclusive.
Return the supplied earliest retry tick plus slot times slot_ticks plus jitter.
At or above max_attempts return None without consuming randomness.

The scratch-built xorshift32 generator requires a nonzero 32-bit seed and
uses rejection sampling to avoid modulo bias. It is not cryptographically
secure. Use distinct seeds for independent stations or a shared generator
for deterministic experiments; identical seeds produce identical sequences.
The caller owns retry queues, collision counts and carrier sensing. For
slotted protocols use zero jitter and aligned earliest ticks, or round up
before contention. No existing protocol API is changed. This is a discrete
simulation, not a real-time Ethernet implementation.

Run `python3 random_backoff.py` and `python3 -m unittest discover -s tests -v`.
