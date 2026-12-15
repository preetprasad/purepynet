# MVP 7.8 — transport authentication (proposed extension)

AuthenticatedStream is an opt-in NegotiatedStream subclass. It requires a
separate PSK of at least 32 bytes (generate with secrets.token_bytes(32)).
Layer 47 wraps every complete layer-46 message, including offers, both
confirmations, data, ACKs and window probes. Header: sender role (1 byte),
HMAC-SHA256 (32 bytes). Payload: exact inner envelope. Tag input is ASCII
`PurePyNet authenticated stream v1` followed by NUL, sender role and payload.
Verify outer envelope, opposite role and constant-time tag comparison before
passing anything to the negotiation state machine. No unauthenticated fallback.
The existing confirmation binds both offers and session ID; authenticating it
protects the negotiated transcript from modification by parties without the PSK.
Fresh nonces remain essential. Shared-key peers are not individually identified;
no forward secrecy, confidentiality upgrade, key rotation or independent replay
window is provided. Replayed valid offers can consume resources; same-session
retransmissions remain valid. Use separate keys per trust relationship. Legacy
NegotiatedStream remains unchanged. No third-party dependencies added.

Run `python stream_authentication.py` for a synchronous demonstration.
Baseline: 7.7 tree 2cf63124f1ecb32e3f1b10cf8d6d8ce23dfce4a3, 578 tests.
Release: 585 tests passed; authenticated, negotiated and UDP demos passed.
