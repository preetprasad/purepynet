# MVP 2.1 — Tier 5.3 Encryption (educational)

The README calls for XOR or Caesar and manual key exchange. This implementation selects repeating-key XOR. Both endpoints manually provision identical 1–256 byte keys, represented as contiguous hexadecimal via `ManualKey.from_hex`. No key is sent on the wire; use an independent trusted channel to provision it. There is no negotiation or automatic key exchange.

Pipeline: presentation encode → compression envelope → XOR → dialogue payload. For byte index i, ciphertext[i] = plaintext[i] XOR key[i mod key length]. The key offset resets for each message. Ciphertext has exactly the same length as the compression envelope (2–4096 bytes); no new header is added. Both endpoints must explicitly agree on this mode. Decryption reverses XOR and validates the inner compression and presentation formats. Existing APIs are unchanged.

**Not secure encryption.** Repeating-key XOR leaks patterns and is malleable; it has no authentication, nonce, replay protection or reliable wrong-key detection. A valid inner envelope does not establish authenticity. Do not use it for passwords, tokens or real confidential data. Compression may also leak lengths. Use an established authenticated encryption protocol for real security. The tests intentionally demonstrate undetected tampering.

Run `python encryption.py` and `python -m unittest discover -s tests -v`. The CLI uses a public example key, not a secret.
