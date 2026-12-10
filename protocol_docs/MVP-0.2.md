# MVP 0.2 — Tier 1.2: Custom framing protocol

> Historical specification: the current implementation uses MVP 0.3. See [MVP-0.3.md](MVP-0.3.md).

## Scope

Python 3.9+, standard library only. The operating system still supplies TCP/IP. This is an educational application protocol, not an implementation of Ethernet or TCP itself.

## Frame format

| Offset | Size | Meaning |
|---|---|---|
| 0 | 4 bytes | Unsigned payload length, network byte order (big-endian) |
| 4 | 0–65,536 bytes | ASCII payload (each byte 0x00–0x7f) |

The length excludes the header. Empty frames are valid: `00 00 00 00`. `Hello` is `00 00 00 05 48 65 6c 6c 6f`. Lengths above 65,536 are rejected immediately after the header is read. No delimiter, escaping, checksum, version field or authentication is present. MVP 0.1 is not wire-compatible; upgrade both endpoints together.

## Connection lifecycle

The client connects, sends a frame, and waits for its matching echo frame; repeat as needed on the same socket. The client then closes the connection. The server accepts one connection at a time and echoes every valid frame in order until EOF or an error. The server does not require a half-close to delimit a message. Pipelined frames are accepted, but the supplied client uses request/response lockstep to avoid send-buffer deadlocks.

FrameReader retains surplus bytes between calls, reading only until a complete header and payload are available. TCP may split or combine frames arbitrarily. Clean EOF at a frame boundary returns None; a zero-length payload returns an empty string. EOF during a header or payload, invalid ASCII, and oversize lengths raise ProtocolError. A missing or mismatching echo is also an error. On error, close the connection rather than attempting resynchronization; subsequent clients can connect normally. Receive buffering is bounded by the maximum frame size plus at most one receive chunk (excluding interpreter overhead and socket buffers). The batch client materializes all requests before connecting, so its total memory use grows with the batch size.

Default loopback address: 127.0.0.1, port 5000. Socket operations time out after five seconds of inactivity; this is not an absolute frame or connection deadline. A slow or persistent client can monopolize the sequential server. Do not expose this service publicly: no authentication, encryption or concurrency.

## Run

```sh
python3 purepynet_server.py
# In a separate terminal:
python3 purepynet_client.py 'first' 'second' '' 'Hello, PurePyNet!'
python3 -m unittest discover -s tests -v
```

`exchange(message)` remains the single-request Python API; `exchange_many(iterable)` returns echoes in order over one connection.

## Next: Tier 1.3

Introduce reserved-byte escaping and resynchronization as a separate protocol revision. Length framing currently needs no escaping; the next tier must explicitly define how escaped wire bytes interact with the length field. MAC simulation, CRC and concurrency remain deferred.
