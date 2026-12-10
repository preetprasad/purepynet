# MVP 2.3 — Tier 6.1 File Transfer

Requests occupy one dialogue payload (maximum 4096 bytes). LIST is exactly
ASCII `LIST`; GET is `GET ` followed by a filename; PUT is `PUT ` followed
by a filename, LF, then arbitrary bytes (including LF and NUL). The dialogue
length provides framing; no text decoding is applied to file contents.
Responses begin with status byte 0 (success) or 1 (ASCII error). LIST returns
sorted LF-separated names, GET returns bytes, PUT returns an empty body.
Names are flat ASCII identifiers of 1–64 bytes, starting alphanumeric, with
subsequent alphanumeric, dot, underscore or hyphen characters. Files are at
most 4000 bytes; up to 64 files, with listing size additionally bounded.
PUT replaces existing content only after validation. No filesystem access,
chunking, durability, authorization, or concurrency is provided. The service
is shared by callers and is intended for trusted educational simulations.
Use FileService.handle as a DialogueSessions exchange handler. Existing
protocols are unchanged. Run `python3 file_transfer.py` and
`python3 -m unittest discover -s tests -v`.
