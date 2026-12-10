# MVP 1.1 — Tier 3.1: UDP simulation

`udp.py` implements the fixed eight-byte UDP header (source port, destination
port, UDP length, checksum; four unsigned 16-bit network-order fields).
IPv4 protocol number 17 identifies UDP. Length includes the header and must
exactly match the datagram; the maximum payload is 65,507 bytes given the
existing fixed 20-byte IPv4 header. Ports 0–65535 are accepted by the codec;
local services bind only ports 1–65535. Payloads are arbitrary bytes.

The checksum uses the IPv4 pseudo-header (source, destination, zero, protocol,
UDP length) plus the UDP header with checksum zero and the payload, padded only
for arithmetic when odd-length. A computed zero is transmitted as 0xffff.
The receiver requires checksums by default; `allow_zero_checksum=True` permits
IPv4's optional checksum omission at the codec boundary. Fragmented packets
must be reassembled before decoding UDP. TTL changes do not affect UDP checksums.

`Dispatcher` provides a local destination-IP and port registry, with no peer
connection, ordering, retransmission or acknowledgement state. Unknown ports
are silently dropped; echo is an optional application handler, not a UDP ACK.
`udp_echo.py` provides a live socket demo using the existing CRC/MAC frame
codec and IPv4 reassembler. It uses TCP as an underlying simulation carrier,
so it does not reproduce real UDP loss, reordering or latency. Requests may be
fragmented with `--mtu`; replies are sent as one packet. The link pins the first
eligible IPv4/MAC identity, including before checksum validation of UDP, for
fragment isolation; this is not authentication. The echo client verifies ports,
IP addresses, link addresses, identification and payload without retransmission.
NAT still rejects UDP because transport-aware translation is not implemented.
No OS-level UDP sockets, ICMP port-unreachable generation or congestion control.

```sh
python3 udp_echo.py server --port 5000 --udp-port 7
python3 udp_echo.py client --port 5000 --udp-port 7 --mtu 68 'Hello' '~}'
python3 -m unittest discover -s tests -v
```

Prior MVPs are unchanged. Python standard library only.
