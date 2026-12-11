# MVP 3.6 — Tier 8.5: p-Persistent CSMA

`PPersistentCSMA(p=0.5, slot_ticks=1)` uses an ideal shared carrier and aligned decision slots. Submit all contenders for a slot in one `contend(tick, entries)` call. Each entry is `(sender, bytes_payload, duration_ticks, draw)` with a unique sender and independent uniform draw in [0,1). If busy, all defer; otherwise each transmits when draw < p. Multiple successful decisions in one slot collide. Results use the existing ALOHA frame format. `None` means defer, not collision. Callers retry in a later slot with a fresh draw. A single contender can use `transmit(..., draw=...)`. Slots cannot be reopened; invalid batches do not advance time. The model uses instantaneous carrier sensing, caller-provided randomness, no automatic queues or retries, and no external or standard-library imports. Existing protocols are unchanged.

Run `python3 p_persistent_csma.py` and `python3 -m unittest discover -s tests -v`.
