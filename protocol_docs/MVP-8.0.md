# MVP 8.0 — secure transport boundary (proposed extension)

TLSCarrier is an opt-in blocking TCP carrier using Python ssl/OpenSSL, with
TLS 1.2 minimum and TLS 1.3 where supported. The client verifies certificate
trust and hostname using the default trust store or an explicit CA file.
The server loads a certificate and private key supplied by the operator.
Numeric loopback addresses only; no plaintext fallback. Server authentication
only; no mutual TLS. Each application packet is framed with a four-byte
unsigned network-order length followed by that many bytes. Default maximum
65535 bytes, configurable up to 1 MiB. Invalid inbound lengths, truncated
frames and I/O errors close the connection; invalid outgoing lengths do not.
The caller owns scheduling, listener timeout and certificate lifecycle.
Socket timeouts are per operation, not absolute frame deadlines. Close is
not a graceful TLS shutdown. This is a separate TCP boundary, not DTLS or
an upgrade of the simulated/UDP stream. No runtime third-party dependencies;
loopback tests require the OpenSSL CLI to generate ephemeral certificates.

Baseline: MVP 7.9 tree 52c336586da014043a3dd7875e63f37d86ccd16c;
591 tests passed. Release: 598 tests passed, including seven TLS tests;
replay, authentication, negotiation and UDP CLI demos passed.
