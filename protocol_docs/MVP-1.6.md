# MVP 1.6 — Session management (Tier 4.1)

`session.py` provides a connection-owned, bounded session registry and an incremental fixed-length control stream over ordered TCP application bytes. No previous protocol APIs or wire formats change. Each session control message is 17 bytes: one opcode followed by a 16-byte opaque ID. IDs are generated using `secrets.token_bytes(16)` and checked against active entries; all-zero is reserved. Collision retries are bounded. IDs are unique among active sessions, not guaranteed globally or across restarts.

| Opcode | Meaning | ID |
|---|---|---|
| 1 OPEN | Create session | zero |
| 2 OPENED | Session allocated | allocated ID |
| 3 KEEPALIVE | Refresh inactivity deadline | session ID |
| 4 ALIVE | Refresh acknowledged | session ID |
| 5 CLOSE | Delete session | session ID |
| 6 CLOSED | Deletion acknowledged | session ID |
| 7 UNKNOWN | Expired, missing or wrong-owner ID | requested ID |
| 8 FULL | Registry capacity reached | zero |

Default idle timeout is 30 seconds and default capacity is 64 active sessions. Expiration occurs at `now - last_activity >= timeout` using a monotonic clock; `expire()` supports explicit cleanup. Only successful keep-alive refreshes existing session activity. Requests at or after expiry never revive the session. A trusted local owner object binds sessions to a transport stream. Disconnect releases all that owner's sessions. No authentication, resumable session, persistence, application dialogue, timer thread or cryptographic access control is provided. The caller schedules keep-alive requests before expiry and calls disconnect on transport teardown. The fixed-size parser retains at most 16 incomplete bytes between calls, and invalid input closes the session endpoint. Replies and returned message lists scale with supplied chunk size; the transport caller must bound reads and segment replies according to the send window. No request deduplication or retries are implemented for OPEN. All code is single-threaded and standard-library only.

Example: `python session.py` establishes two simulated TCP peers with flow control, transmits fragmented OPEN, KEEPALIVE and CLOSE messages, then gracefully terminates the transport. Run `python -m unittest discover -s tests -v` for regression and integration tests.
