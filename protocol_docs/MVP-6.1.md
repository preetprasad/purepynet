# MVP 6.1 — Topology and links (proposed extension)

Topology uses the MVP 6.0 Simulation scheduler. Named nodes receive immutable byte payloads and source names. Links are full duplex with independent serialization queues. Bandwidth is bits per tick; transmission takes ceil(8 * bytes / bandwidth) ticks, followed by propagation latency. A direction's capacity counts queued and in-flight packets. Send returns acceptance, not delivery confirmation. Link transitions invalidate all previously accepted packets using a generation counter; invalidated packets occupy capacity until their scheduled arrival. Same-tick events follow scheduler insertion order. No automatic routing, Ethernet framing, random loss, or live sockets yet. Applications may forward via receive callbacks. No new external dependencies.

Run `python topology.py` and `python -m unittest discover -s tests -v`.
