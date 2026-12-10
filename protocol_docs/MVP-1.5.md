# MVP 1.5 — TCP flow control (Tier 3.5)

Enable `flow_control=True` on both Connection endpoints. The TCP window field advertises remaining application buffer capacity, including zero. The sender limits new data to max(0, min(local send window, congestion window if enabled, peer advertised window) - bytes in flight). Handshake segments initialize peer windows; valid ACKs update them. Older ACKs and older window sequence numbers cannot rewind the advertisement. Window changes do not count as duplicate ACKs for Reno.

After reading buffered data, call `window_update()` and deliver its returned IPv4 packet to the peer. Repeat if the update is lost. No automatic persist timer, zero-window probe, window scaling or partial segment acceptance is implemented. Equal sequence/ACK window updates cannot be ordered on the wire. Legacy fixed-window mode remains the default to preserve existing simulations. Both endpoints must opt in for full bidirectional flow control.

Run `python -m unittest discover -s tests -v` and `python tcp.py`.
