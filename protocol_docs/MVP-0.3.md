# MVP 0.3 — Tier 1.3: Byte stuffing and resynchronisation

Historical specification. For the current addressed wire protocol, see [MVP 0.4](MVP-0.4.md).

Python 3.9+, standard library only. This is an educational application-layer simulation over the operating system's TCP/IP stack, not a physical or Ethernet implementation. It replaces the MVP 0.2 wire format; both peers must upgrade. No negotiation or fallback is provided.

## Wire format

```
0x7e | STUFF(uint32_be(payload_length) || ASCII payload) | 0x7e
```

The four-byte unsigned length counts decoded payload bytes only (0–65,536). Stuff the entire body, including the header: replace `7e` with `7d 5e` and `7d` with `7d 5d` (XOR 0x20). All other bytes remain unchanged. Only those two escape pairs are canonical. A raw `7e` is always a delimiter, even following an escape byte. Consecutive flags are idle, not empty frames; a closing flag can also open the next frame. The encoder always emits both flags. Example wire vectors (hex):

| Message | Frame |
|---|---|
| empty | `7e 00 00 00 00 7e` |
| Hello | `7e 00 00 00 05 48 65 6c 6c 6f 7e` |
| ~} | `7e 00 00 00 02 7d 5e 7d 5d 7e` |
| 125 copies of x | `7e 00 00 00 7d 5d` then 125 copies of `78`, then `7e` |

## Parser and recovery

A FrameReader is bound to a connection. It processes one raw byte at a time, preserving the current receive chunk, offset, opening-flag state, escape state, bounded decoded body, and expected decoded length across TCP reads. It returns one complete ASCII message per call. Empty string is a real frame; None is clean EOF. It checks the maximum length as soon as four decoded header bytes arrive, and rejects excess body bytes before storing them. A closing flag is required even after the announced body length has arrived. Repeated flags are allowed.

The server uses `FrameReader(connection, recover=True)`: noise before the opening flag, invalid escape sequences, dangling escapes, incorrect lengths, oversized bodies and non-ASCII payloads are rejected. For an error before a boundary, discard bytes until the next raw flag; for an error at a boundary, reuse that flag immediately. No echo is sent for rejected candidates. Subsequent well-formed frames on the same socket are processed normally. A summary of the error count is logged at connection end. EOF within an unfinished candidate or while awaiting a recovery boundary raises ProtocolError; the server closes the connection. EOF following a flag with no pending body is clean. An isolated opening flag cannot be distinguished from idle flags. A missing closing flag followed by another opening flag can be accepted as a shared boundary if the preceding body is valid.

The client uses strict parsing (the default): malformed responses terminate the exchange rather than being silently skipped, which could misassociate request/response pairs. A missing or mismatching echo is an error. Socket errors/timeouts terminate the session. The client remains lockstep, while the server accepts pipelined requests.

Decoded receive storage is at most 65,540 bytes plus one 4,096-byte receive chunk, excluding transient copies, Python overhead and kernel buffers. A 65,536-byte payload consisting entirely of reserved bytes produces a 131,078-byte frame. Discard mode does not accumulate rejected data. Processing time is linear in consumed wire bytes. The batch client materializes all requests before connecting. The default five-second socket inactivity timeout is not a total connection or frame deadline; a persistent or trickling peer can monopolise the sequential server. There is no checksum, authentication or cryptographic integrity; structurally valid corruption may go undetected. Do not expose the service publicly.

## Run and test

```sh
python3 purepynet_server.py
# Separate terminal:
python3 purepynet_client.py 'Hello~World}' '' 'next'
python3 -m unittest discover -s tests -v
```

`exchange(message)` and `exchange_many(iterable)` retain their Python API. Tests cover exact wire vectors, all ASCII bytes, header and payload escapes, max expansion, every split position in a representative multi-frame stream, seeded random chunking, bounded discard, strict rejection, shared flags and recovery on an actual loopback TCP connection. Next: Tier 1.4, simulated MAC addresses; Tier 1.5 will introduce CRC error detection.
