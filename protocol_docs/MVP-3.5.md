# MVP 3.5 — Tier 8.4 CSMA/CD

`CSMACD(propagation=1, jam=1)` extends the ALOHA event engine. A carrier becomes visible after `propagation` integer ticks. Attempts before visibility collide; both transmissions terminate after a shared jam interval measured from the second attempt. During jam, further attempts defer. At the exact end boundary the medium is free. Minimum frame duration is twice propagation. `results()` drains outcomes; collided payloads are not successful deliveries.

`retry_tick(tick, collisions, draw)` computes binary exponential backoff with slot duration twice propagation, exponent capped at 10, and abandonment at 16 collisions. The caller supplies the slot draw and schedules retries after jam completion; no random library or automatic retry queue is used. This is a simplified global-clock model, not a physical Ethernet implementation: detection is instantaneous upon overlap, jam is globally visible, and spatial propagation and per-station sensing are not modeled.

Run `python3 csma_cd.py` and `python3 -m unittest discover -s tests -v`.
