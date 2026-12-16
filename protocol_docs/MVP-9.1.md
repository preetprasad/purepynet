# MVP 9.1 — Structured tracing

Run `python structured_trace.py` for a JSON trace of a lost reply followed
by leader replacement. Run `python -m unittest discover -s tests` for tests.

    from distributed_faults import scenario
    from structured_trace import Trace
    trace = Trace(capacity=512, max_bytes=65536)
    scenario('partial', 'leader', 'lost_reply', trace=trace)
    raw = trace.export()

Pass a fresh trace per simulation. ReplicatedQueue(trace=trace) also works
directly. Call trace.at(tick) to advance its logical clock before operations.
The fault scenario does this automatically. Tracing defaults to off.

## Research and design

Both USENIX papers appeared at [OSDI, ranked A* by ICORE 2026](https://portal.core.edu.au/conf-ranks/1842/).

* Paul Barham, Austin Donnelly, Rebecca Isaacs and Richard Mortier,
  [Using Magpie for Request Extraction and Workload Modelling](https://www.usenix.org/legacy/event/osdi04/tech/full_papers/barham/barham.pdf),
  OSDI 2004. Magpie correlates typed events through temporal joins and
  application-specific schemas. Its experiments separated request classes
  by resource use, although caching complicated interpretation. We adopt a
  fixed event schema and test distinct operations sharing a tick. The queue
  already has stable request keys, so we can avoid reconstructing identities
  from overlapping time intervals.
* Michael Chow, David Meisner, Jason Flinn, Daniel Peek and Thomas F. Wenisch,
  [The Mystery Machine: End-to-end Performance Analysis of Large-scale Internet Services](https://www.usenix.org/system/files/conference/osdi14/osdi14-paper-chow.pdf),
  OSDI 2014. The authors unified heterogeneous logs using common request,
  host, time and event fields. Their analysis identified slack in service
  paths, but inferring dependencies requires many observations. Our simulator
  records node, layer and order directly. Tests follow a dropped response
  through retry on another leader. Recorded order alone cannot demonstrate
  causality or identify a critical path.

## Version 1 format

export() returns a compact ASCII JSON byte string containing version,
dropped and events. Each event has a one-based recorder-local id, logical
tick, layer, event label and nullable request, node and index fields.
Request is the first 128 bits of SHA-256 over the existing request key,
encoded as lowercase hex. This permits correlation across retries without
including raw keys, payloads or client names. Predictable keys can still be
guessed and correlated across runs. Treat traces as sensitive.

Queue events describe attempts and cache hits. Consensus events report
the leader's committed prefix length after append or retry. A pending
operation is not included in that length. Replica events report local
application progress, including replay on restart. Rebuilt replicas may
emit applied again for the same node and index. Client events report the
fault scenario's delivery outcomes. Scenario events lack a request ID.

The recorder keeps a suffix of at most 1–65536 configured events within
256–16777216 configured bytes, including JSON framing. When either limit
binds it evicts oldest rows and counts each eviction. A single oversized
row can evict the entire suffix including itself. The byte limit covers
serialized data, excluding Python object overhead. Export is non-destructive.
The recorder is single-threaded and volatile. No wire format changes,
external collector or production latency measurements are included.
