# MVP 8.1 — Credential lifecycle (proposed roadmap extension)

`CredentialStore` manages explicitly selected, randomly generated PSKs of at
least 32 bytes. No wire-format change: `ManagedCredentialStream` extends
`ReplayProtectedStream` (layers 47/48), pins a key at construction, and checks
local policy before negotiation, transmission (including retransmission),
receive and application read. Expired or revoked credentials close the stream
and raise CredentialError on the operation that discovers invalidity. An
already closed stream ignores inbound packets. Existing fixed-key streams and
TLSCarrier remain unchanged.

Validity is half-open [not_before, expires_at). Rotation validates all inputs
before installing the new credential, shortens the old lifetime to the lesser
of its original expiry and current time plus overlap, and never extends it.
Both peers must provision the same PSK and select its identifier explicitly;
new sessions use the new credential, old sessions are not silently rekeyed.
There is no fallback to other active credentials. Revocation is permanent for
that identifier in this store; secret reuse is rejected using SHA-256
fingerprints. Identifiers are local metadata and never transmitted. The clock
is injectable for deterministic simulation; default Unix seconds, rollback
rejected. The store is single-owner, in-memory and not a credential vault;
state does not survive restart, old credential records/fingerprints consume
memory, and Python cannot guarantee secret erasure. Revocation is checked on
activity, not an asynchronous notification; other peers must update policy
independently. Timer callbacks can propagate CredentialError after closing the
stream. No distributed revocation, automatic key agreement, mutual TLS or
certificate lifecycle/OCSP changes. TLS still performs normal certificate and
hostname validation via OpenSSL. No new dependencies.

Verification: baseline 8.0 tree 3365500daec1df48d43ca7939589321c83748807,
598 tests passed. MVP 8.1: 608 tests passed, including 10 new tests. CLI demos
for credential lifecycle, replay, authentication, negotiation and UDP passed.
