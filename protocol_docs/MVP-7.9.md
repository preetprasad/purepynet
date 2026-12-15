# MVP 7.9 — replay protection (proposed extension)

ReplayProtectedStream retains authenticated layer-47 handshake messages, but
requires layer 48 for every established session frame (including ACKs and
probes). No legacy data fallback. Header: role (1 byte), session ID (16 bytes),
unsigned big-endian counter (8 bytes), HMAC-SHA256 (32 bytes). Payload: exact
layer-46 frame. HMAC input: `PurePyNet replay v1` plus NUL, the first 25 header
bytes and payload. Validate direction, session, tag and inner framing before
updating replay state. Each direction starts at zero; retransmissions receive
new counters. Exhaustion raises OverflowError; close and establish a fresh
session rather than wrapping. A bounded bitmap tracks the highest accepted
counter and preceding counters (default 128, configurable 1–4096). Duplicates
and stale frames are silently discarded; authenticated out-of-order frames
within the window are accepted. Large jumps do not allocate large integers.
The replay window is committed before inner delivery to prevent reentrant
replay. Authenticated malformed inner transport frames can consume a counter.
Handshake replay/resource exhaustion, nonce reuse, key rotation and forward
secrecy are not solved. Fresh session nonces and dedicated PSKs are required.
Both endpoints must opt in; no automatic negotiation of this layer. Counter
exhaustion is terminal for sending; outstanding transport state is not rolled
back. No new dependencies. Legacy stream classes remain unchanged.

Baseline: MVP 7.8 tree e0410ac0354b0f23c78274c7f8a69a75684d6e96;
585 tests passed. Release: 591 tests passed, including six replay tests;
replay, authentication, negotiation and UDP loopback demos passed.
