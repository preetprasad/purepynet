# MVP 1.8 — Stateful dialogues (Tier 4.3)

A dedicated ordered dialogue stream carries a 16-byte session ID, unsigned 32-bit turn number and unsigned 16-bit payload length (network byte order), followed by 0–4096 bytes. Requests and replies use the same format; direction distinguishes them. The stream must be bound to an established session owner by the application. It is not multiplexed with the existing session control stream.

`DialogueSessions` and `AuthenticatedDialogues` retain the most recent request/reply and turn number per session. The handler receives immutable previous context and the new payload. Turns start at 1, advance by one, and do not wrap. An identical retry of the most recent turn returns the cached reply without invoking the handler. Conflicting duplicates, gaps and older turns are rejected. Handler failures do not commit context; external handler side effects are not transactional. Accepted turns refresh inactivity deadlines. Close/expiry removes context; authenticated detach preserves it until resumption or expiry. The registry is single-threaded and in-memory. No encryption, automatic retries, or arbitrary history is provided. Use a confidential authenticated transport for sensitive data.

Run `python dialogue.py` and `python -m unittest discover -s tests -v`.
