# MVP 0.1 — Tier 1.1: Raw TCP sockets

Historical specification: these commands describe the v0.1 implementation. For the current wire protocol, see [MVP 0.2](MVP-0.2.md). The two versions are not wire-compatible.

This first implementation is an educational TCP echo service over IPv4 using Python 3.9+ and the standard library. It uses the operating system's existing TCP/IP stack; it does not implement OSI physical/data-link layers or TCP itself.

## Run

From the repository root, start the server in one terminal:

```sh
python3 purepynet_server.py
```

In a second terminal:

```sh
python3 purepynet_client.py 'Hello, PurePyNet!'
```

Both programs accept `--host` and `--port`. The server defaults to loopback (`127.0.0.1`) and TCP port 5000. Stop it with Ctrl+C.

## Wire behavior

1. The client opens a TCP connection and sends zero or more ASCII bytes, at most 65,536.
2. The client half-closes its write side (FIN). The server reads until EOF, accumulating arbitrary TCP chunks; no assumption is made about `recv()` boundaries.
3. The server echoes the exact bytes, half-closes its write side, and closes the socket.
4. The client reads to EOF, checks the echo against its request and closes.

An empty echo cannot distinguish successful processing from a peer closing without a response; explicit response status is deferred to a later protocol. There are no delimiters, length fields, checksums, or persistent multi-message connections yet. Invalid ASCII, oversize input, and socket errors terminate the individual connection. An idle read/write times out after five seconds by default (a per-operation timeout, not an absolute connection deadline). The server handles one connection at a time and continues after a failed connection. It is not intended for public or production deployment; there is no authentication or encryption.

## Tests

```sh
python3 -m unittest discover -s tests -v
```

Tests use ephemeral loopback ports and standard-library unittest. They cover ASCII round trips, empty and maximum-size messages, partial reads, sequential clients, invalid ASCII, size bounds and idle timeout recovery.

## Next: Tier 1.2

Introduce a documented length-prefixed or delimiter-based framing protocol, persistent connections, an incremental receive buffer and tests for fragmented/coalesced frames. Keep concurrency, byte stuffing, MAC identifiers and CRC in their respective roadmap tiers.
