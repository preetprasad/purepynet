# MVP 7.7 — stream negotiation (proposed extension)

Opt-in `NegotiatedStream` wraps PacedStream without changing legacy frames.
Layer 46 uses the existing CRC envelope. Offer (kind 0) contains role (one
byte), 16-byte nonce, 32-bit version bitmap and 32-bit feature bitmap, in
network byte order. Highest common version bit wins; features intersect;
locally required features must be present. Version and feature values are
metadata, not alternative implementations of the underlying stream codec.
Confirmation (kind 1) and final confirmation (kind 3) carry the sender offer
and 16-byte session identifier, derived from SHA-256 of a domain label and
initiator/responder offers in role order. Data (kind 2) carries session ID
and sender role in its header and the unchanged inner stream frame as payload.
Wrong sessions, reflected frames, conflicting offers and invalid transcripts
are rejected. Nonces default to OS randomness; deterministic injection is
for tests. Call start again to recover lost handshake messages; caller owns
retry budget and deadline. A peer may be confirmed before the other; data
sent during that interval can be lost and relies on existing retransmission.
No authentication, downgrade protection, encryption upgrade, or replay
protection within a session is claimed. Use a fresh instance for each session.
The handshake is not safe against active attackers. No dependencies added.
Run `python stream_negotiation.py` for a synchronous integration demo.
