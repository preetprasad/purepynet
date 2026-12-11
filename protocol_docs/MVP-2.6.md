# MVP 2.6 — Tier 6.4 Authentication system

UTF-8 JSON requests (maximum 4096 bytes), JSON responses. REGISTER and LOGIN require username and password. WHOAMI, LOGOUT and ADMIN require token. Extra or duplicate fields are rejected. Public registration always creates user role; the constructor provisions the sole administrator. ADMIN returns account count and requires admin role. authorize(token, role) permits integration with other services; existing services are not automatically protected.

Passwords are 8–1024 UTF-8 bytes, stored using the existing salted PBKDF2-SHA256 credential implementation (600,000 iterations). Tokens are random 32-byte bearer secrets encoded as 64 lowercase hex characters; only SHA-256 digests are stored in the service token registry. Logout revokes the presented token. Limits: 64 accounts, 128 active tokens. Status values: ok, denied, bad_request, full. Username is 1–32 restricted ASCII characters.

Single-threaded educational implementation, in-memory only. No token expiry, rate limiting, account deletion, password reset or TLS; use a confidential authenticated transport. Dialogue replay can retain login responses, so protect dialogue state too. Never expose this service directly to untrusted networks. CLI: python3 authentication.py.
