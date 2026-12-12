# MVP 4.8 — Tier 10.5 PurePyWeb (PPW)

Stateless logical GET/POST request-response over layer 45 of the custom envelope. Resource state is the existing bounded RestService; no per-client session is needed. An authority issues a 57-byte token (expiry uint64 big endian, scope byte, random 16 bytes, HMAC-SHA256) and a separate 32-byte proof key derived with a distinct HMAC domain. Provision both securely out of band. The token is visible on the wire; the proof key is not. Expiry is exclusive and uses caller-supplied integer seconds. Read-only tokens cannot POST.

Frame header: direction byte (0 request, 1 response), 16-byte random correlation nonce, 57-byte token. Payload: existing REST request/response bytes (1–4096), followed by a 32-byte HMAC-SHA256 over domain `PPW-frame-v1`, header and body. Outer envelope supplies CRC-32. Fixed overhead 120 bytes. Responses must match the request nonce and token. Authentication failures raise exceptions before dispatch. No confidentiality, replay cache, revocation, real HTTP interoperability, socket adapter or automatic retries. Captured valid requests can be replayed until expiry; POST replaces a value but is not guaranteed exactly-once. Symmetric proof holders can forge responses. Clock and key provisioning are trusted. Educational simulation only.

Run `python purepyweb.py` and `python -m unittest discover -s tests -v`.
