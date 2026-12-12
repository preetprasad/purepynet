# MVP 5.2 — Tier 11.2 protocol fuzzer

`mutations(packet, seed, cases)` generates independent single-operation mutations
from an immutable seed packet using the existing scratch-built xorshift PRNG.
Operations are bit flip, byte replacement, deletion, insertion, truncation and
single-byte duplication. Empty inputs fall back to insertion where necessary;
no-op mutations are possible. Inputs and outputs are capped at 65536 bytes and
campaigns at 4096 cases. The seed must be a nonzero 32-bit integer.

`fuzz(packet, decode, encode, seed=1, cases=100)` first checks the canonical seed
round trip. Decoder ValueError means expected rejection; other exceptions are
findings. Accepted inputs must encode to the identical wire bytes. Encoder
exceptions and noncanonical round trips are findings. The returned in-memory
corpus includes exact wire bytes, mutation index, operation and reason; retain
it together with the seed packet and campaign seed to reproduce findings.
Counts of accepted, rejected and failures sum to the requested case count.

Run `python3 protocol_fuzzer.py` for deterministic 256-case campaigns against
custom envelopes and complete IPv4/UDP packets. No live network traffic is sent.
This is a mutation smoke test, not coverage-guided fuzzing, a security audit,
or a proof of parser correctness. Canonical round trips are only appropriate
for codecs that promise byte preservation. Callbacks are trusted local code;
there is no process isolation or timeout. Corpus storage is bounded by the
case and packet caps but can still be large. No new utility imports are used.
