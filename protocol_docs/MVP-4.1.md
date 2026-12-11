# MVP 4.1 — Tier 9.4: Fault Injection

`FaultInjector(seed, disconnect=0, drop=0, corrupt=0)` uses the existing
scratch-built xorshift32 generator. Rates are integer parts per million and
must sum to at most one million. Each online delivery draws one mutually
exclusive outcome in disconnect/drop/corrupt order. Corruption flips one
uniformly selected bit; empty payloads cannot be corrupted and pass unchanged.
`deliver(client, payload)` returns an outcome and bytes or None. Disconnected
clients remain offline until `reconnect(client)`; reconnect does not change
fault probabilities. `counts()` returns a copy of outcome counters.

Callers decide whether to forward returned bytes, validate CRC, or refresh
heartbeats. A dropped heartbeat can cause timeout; queued requests and health
state can be restored using MVP 4.0. Fault injector state itself is not included
in checkpoints. No actual socket closure, latency injection, thread safety or
cryptographic randomness is provided. No new standard utility imports.

Run `python fault_injection.py` and `python -m unittest discover -s tests -v`.
