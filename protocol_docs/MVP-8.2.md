# MVP 8.2 — Scoped authorization (proposed roadmap extension)

`ScopedControlServer` is an opt-in PurePyControl endpoint using the existing
layer 43 HMAC-SHA256 envelope and MVP 8.1 local `CredentialStore`. Each
instance pins an explicitly provisioned credential ID, PSK and 16-byte
session ID. Requests cannot choose their own identity. Peers must provision
unique session IDs out of band, including after restart. Legacy ControlServer
behavior and wire format remain unchanged; it is not an authorized endpoint.

`AuthorizationPolicy.replace(id, grants)` atomically replaces explicit local
permissions. No grants means deny, and no command implies another command.
`Grant('status')` permits status reads, `Grant('configure')` permits changing
that endpoint's enabled flag, and `Grant('route', network, interface)` permits
installing or replacing that exact IPv4 destination network with that target
interface. Network representations are canonicalized; there is no wildcard,
subnet containment or interface-prefix matching. A route grant authorizes
replacing any existing route for that destination with the permitted target;
it does not constrain the former interface. The original 64-route capacity
and request schema are retained. Invalid or denied commands raise an error
without changing service or route state. No extra identity field is accepted.

Credential validity is checked before decode; expiry, revocation or clock
rollback closes the endpoint. HMAC and session validation precede sequence
advancement. Once a well-formed authenticated JSON object is decoded, its
fresh sequence is consumed even if authorization or command validation fails,
so it cannot be replayed after a policy update. Invalid authentication or
undecodable JSON does not advance the sequence. Policy changes apply on the
next request; rotation requires explicit new grants, with no inheritance.
Errors are local exceptions, not new wire messages. Only the existing
successful response format is emitted. No extra dependencies.

The server, policy and credential store are single-owner in-memory objects;
callers must serialize policy edits and requests. Different endpoints have
separate service/route state. There is no shared multi-user resource registry,
remote policy administration, confidentiality, persistent replay state,
certificate mapping or audit log. Do not reuse session IDs with the same PSK.
This is an educational local control endpoint, not a production IAM system.
