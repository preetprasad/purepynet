# MVP 3.8 — Tier 9.1: Load Balancing Simulation

`LoadBalancer(workers)` maps a nonempty UTF-8 client ID to a logical handler
thread index using 32-bit FNV-1a modulo the fixed worker count (1–256).
`handler(client_id)` is deterministic across processes; `submit(client_id,
payload)` enqueues immutable bytes and returns the handler index. `pending()`
returns per-handler queue depths; `take(worker)` removes the oldest queued
request or returns None. Invalid requests do not mutate queues.

This is a single-threaded simulation of handler assignment, not a live thread
pool or a change to concurrent_server.py. Queues are unbounded; caller owns
execution and synchronization. Hashing provides affinity, not guaranteed even
load, and changing the worker count may remap clients. FNV-1a is not a security
hash. No external or standard-library dependencies are introduced.

Run `python3 load_balancer.py` and `python3 -m unittest discover -s tests -v`.
