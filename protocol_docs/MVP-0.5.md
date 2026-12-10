# MVP 0.5 — Tier 1.5: CRC and error detection

This completes the Tier 1 connection foundations. The simulated data-link frame travels over the operating system's TCP/IP stack. Python 3.9+ is the intended target; Python 3.13.5 was used for verification. Only standard-library modules are used.

## Wire format

```
0x7E | STUFF(length[4] | destination[6] | source[6] | payload[N] | CRC[4]) | 0x7E
```

* The unsigned big-endian length counts ASCII payload bytes only (0–65,536).
* Source and destination are distinct locally administered unicast MAC addresses.
* CRC-32/ISO-HDLC (`zlib.crc32`) covers the decoded length, destination, source and payload, in that order. It excludes delimiters, escape expansion and the CRC itself.
* Store the unsigned 32-bit checksum in big-endian order. Polynomial 0x04C11DB7, reflected polynomial 0xEDB88320, reflected input/output, internal initial and final XOR values 0xFFFFFFFF. `zlib.crc32` uses its default API seed of zero. Check vector `123456789` gives `0xCBF43926`.
* Escape every interior 0x7E as 0x7D 0x5E and every 0x7D as 0x7D 0x5D, including the checksum bytes.
* Minimum frame length is at least 22 wire bytes; actual length depends on escaping. Maximum decoded body is 65,556 bytes; conservative encoded upper bound is 131,114 bytes including flags. Receiver stores at most one decoded body plus a receive chunk (and temporary validation copies).

## Validation and recovery

The receiver unescapes bytes and checks the bounded announced length, including the four-byte trailer. At the closing delimiter, validate exact length then CRC before decoding ASCII or validating MACs. A CRC mismatch raises `ChecksumError`, a subclass of `ProtocolError`, in strict mode. The server uses recovery mode and counts checksum mismatches separately from total malformed candidates. A raw delimiter resynchronises the parser, including after a CRC mismatch; the same delimiter may begin the next frame. Length, escape and truncation errors may be detected before CRC and do not increment the checksum mismatch counter.

Invalid frames never reach address filtering or identity binding. The server drops corrupted requests without a reply and continues on the same connection. The client rejects corrupted responses and does not silently skip them or retransmit. EOF mid-frame is terminal. Neither CRC nor simulated MAC binding supplies cryptographic authentication; a sender can recompute CRC after deliberately changing data. CRC collisions are possible. No delivery recovery, retransmission, broadcast, concurrency or absolute frame deadline is added in this milestone.

## Usage

```sh
python3 purepynet_server.py
# In another terminal:
python3 purepynet_client.py --mac 02:00:00:00:00:02 'Hello~World}' '' 'PurePyNet'
python3 -m unittest discover -s tests -v
```

Both endpoints must run MVP 0.5; previous wire formats are incompatible. Public echo APIs are unchanged.

## Verification

48 prior tests retained with version-specific wire vectors and malformed-frame fixtures updated. 12 new tests cover reference vectors, every single-bit mutation of a sample decoded frame, checksum precedence, strict failure, shared-boundary recovery, escaped CRC bytes, missing/extra/truncated trailers, maximum payload, client rejection and live server recovery/identity binding. A length mutation can be rejected structurally before the CRC check. The next milestone (0.6 / Tier 2.1) introduces simulated IPv4 headers.
