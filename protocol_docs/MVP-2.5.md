# MVP 2.5 — Tier 6.3 Chat system

A UTF-8 JSON request object contains `command` and exactly the fields below. Replies are ASCII JSON objects with `status` and optional `delivered` or `message`. Each request/reply fits the 4096-byte dialogue payload.

| Command | Fields | Effect |
|---|---|---|
| JOIN | room | Join or create room |
| LEAVE | room | Leave room; remove empty room |
| SEND | target, text | Deliver to other members of target room |
| PRIVATE | target, text | Deliver only to target user |
| POLL | none | Pop oldest queued message, or null |

Names are 1–32 ASCII alphanumeric/hyphen/underscore characters, starting alphanumeric. Text is 1–512 UTF-8 bytes. Messages contain sender, kind, target and text. Status values: ok, bad_request, not_member, not_found, full, disconnected. Limits: 64 connected users, 32 rooms, 32 queued messages per user. Fanout is all-or-nothing on queue exhaustion. No sender echo for room messages. Private messages may target self.

`ChatService.connect(user)` returns a handler for an externally established identity; bind it to the corresponding dialogue endpoint. `disconnect(user)` clears membership and queued messages and invalidates old handlers. Authentication is not provided by this module; callers must establish identity and manage lifecycle. Polling rather than server push is used to fit the existing request/reply dialogue. Dialogue replay suppresses duplicate side effects for the last turn. In-memory, single-threaded service; no persistence, delivery acknowledgments, or network listener. Private means routing isolation, not encryption.

Run `python chat.py` and `python -m unittest discover -s tests -v`.
