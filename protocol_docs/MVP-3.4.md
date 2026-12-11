# MVP 3.4 — Tier 8.3: CSMA

`CSMA` extends `PureAloha` with ideal instantaneous carrier sensing.
`busy(tick)` advances the monotonic integer clock and reports whether any
transmission remains active. `transmit(sender, payload, tick, duration=1)`
returns an integer ID on admission or `None` on a busy channel. A rejected
attempt does not allocate an ID or create an outcome; the caller retains
its payload and chooses a later retry. Invalid arguments do not advance time.
Intervals are half-open, so a new frame can begin exactly at the prior end.
Same-tick calls are serialized in caller order; there is no propagation delay,
collision detection during transmission, automatic retry or fairness guarantee.
The model is single-threaded and uses the existing ALOHA outcome format.
Run `python csma.py` and `python -m unittest discover -s tests -v`.
