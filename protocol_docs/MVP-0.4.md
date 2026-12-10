# MVP 0.4 — Tier 1.4: Simulated MAC addresses

Historical specification: for the current CRC-protected wire format see [MVP 0.5](MVP-0.5.md). These versions are not wire-compatible.

Python 3.9+, standard library only. This educational application-layer simulation uses the operating system's TCP/IP stack; it does not send Ethernet frames or change real network-interface MAC addresses. Both endpoints must use MVP 0.4; there is no version negotiation or fallback.

## Wire format

```
7e | STUFF(uint32_be(payload_length) || destination[6] || source[6] || ASCII payload) | 7e
```

The length is the decoded payload size (0–65,536), excluding addresses, length, flags and escaping. The decoded header is 16 bytes: four length bytes, six destination octets, six source octets. All body bytes, including addresses, are stuffed as in MVP 0.3: `7e` becomes `7d 5e`, `7d` becomes `7d 5d`. The raw flag always takes precedence over escape state. Consecutive flags are idle; closing and opening flags may be shared.

Example request: source `02:00:00:00:00:02`, destination `02:00:00:00:00:01`, payload `Hi`:

```
7e 00000002 020000000001 020000000002 4869 7e
```

Echo (addresses swapped):

```
7e 00000002 020000000002 020000000001 4869 7e
```

## Identity and delivery

- All addresses must be six octets of locally administered unicast form (`first_octet & 3 == 2`). Text input uses exactly six colon-separated hex pairs; formatting is lowercase. Broadcast, multicast, globally administered and self-addressed frames are rejected. There is no group delivery.
- The default server address is `02:00:00:00:00:01`. The client generates a 46-bit random locally administered unicast address for each `exchange_many` call (one connection), excluding the configured server address; `exchange` delegates to it. A fixed `client_mac` may be provided for repeatable experiments. Random generation is not an absolute uniqueness guarantee, and no persistent allocation registry exists. The low-level `encode_frame` helper defaults to the deterministic client address `02:00:00:00:00:02` for raw tests, not for normal client connections.
- The sequential server accepts only frames addressed to its configured MAC. The first valid, addressed request pins the source identity for that connection; later source changes and misaddressed frames are silently filtered, without changing the identity or sending a response. Identity resets on disconnect. Reusing an ID on a later connection is allowed. No cross-client forwarding, learning switch, discovery or handshake is implemented.
- Replies reverse source/destination. The client validates both addresses and payload equality, failing immediately on malformed or mismatched responses. A missing response or inactivity timeout is an error. The server separately logs counts of malformed candidates and address-filtered frames on connection exit.

## Parser and bounds

`FrameReader.read_frame()` returns an immutable `Frame(destination, source, message)` or `None` on clean EOF. The compatibility helper `read_message()` returns only the message (or None); it does not check endpoint identity. The receiver validates length after four decoded bytes, requires a complete 16-byte header and exact payload length at the closing flag, validates both MACs and ASCII, and retains the MVP 0.3 strict/recover modes. Invalid MACs are structural errors; valid but unexpected addresses are delivery-policy errors handled by the endpoints. The parser stores at most 65,552 decoded body bytes plus one 4,096-byte receive chunk, excluding transient copies and overhead. The largest encoded frame is 131,102 bytes (65,536 reserved payload bytes and twelve reserved address octets; the length field needs no escaping at that size). Runtime is linear in wire bytes. The server has a five-second default per-operation timeout, not a total processing deadline. The batch client still materializes all requests before connecting.

## Run

```sh
python3 purepynet_server.py
# Separate terminal:
python3 purepynet_client.py --mac 02:00:00:00:00:02 'Hello~World}' '' 'next'
# Custom server (run separately):
python3 purepynet_server.py --mac 06:00:00:00:00:01
python3 purepynet_client.py --server-mac 06:00:00:00:00:01 'Hello'
python3 -m unittest discover -s tests -v
```

```python
from purepynet_client import exchange_many
from protocol_utils import parse_mac

assert exchange_many(['hello', '~}', ''], client_mac=parse_mac('02:00:00:00:00:02')) == ['hello', '~}', '']
```

All previous test scenarios are retained with updated wire fixtures. Addressing tests cover canonical text, bit validation, generator exclusion, per-connection generation, exact wire order and escaping, worst-case expansion, strict/recover handling of malformed MACs, pre-connect validation, address filtering, source pinning, reconnects, custom server address, response identity and self-address rejection.

## Limitations and next tier

MAC addresses are claims, not credentials; source pinning cannot authenticate a peer. No global collision prevention, real Ethernet, CRC, encryption, retransmission, concurrency or absolute processing deadline is included. Do not expose this service publicly. MVP 0.5 will add CRC-based accidental corruption detection over the decoded addressed frame body (not cryptographic authentication).
