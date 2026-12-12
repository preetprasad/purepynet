# PurePyNet extended development roadmap (5.1–10.0)

Starting baseline: MVP 5.0, 353 tests, tree e31198309ba5f77241d41cd3d4694893c3da35e7.
Original roadmap source: https://github.com/preetprasad/purepynet/blob/main/README.md
README blob 7ac29985cd0d3a9ab9087c91b31f80ac6cbc367b, retrieved for MVP 5.1.
Original sub-tiers 11.1–12.5 are mapped in order below. Remaining milestones are
assistant-proposed engineering extensions, not original README requirements.
Implement exactly one consecutively verified MVP per run. Preserve compatibility
and educational scratch-built core algorithms; use vetted standard cryptography
for actual security, documenting exceptions to utility restrictions. No external
runtime dependencies by default. Each milestone requires documentation, meaningful
regression/integration tests, CLI checks where applicable and verified artifacts.
Do not mark proposed milestones complete merely because related code exists.

| MVP | Scope | Acceptance target |
|---|---|---|
| 5.1 | Original 11.1 — packet export | Classic PCAP writer, golden wire vector and IPv4/UDP capture |
| 5.2 | Original 11.2 — protocol fuzzer | Seeded bounded mutation, invariant checks and reproducible failure corpus |
| 5.3 | Original 11.3 — record and replay | Bounded capture reader and deterministic time-ordered session replay |
| 5.4 | Original 11.4 — CLI visual analyzer | ASCII protocol field and capture timeline display |
| 5.5 | Original 12.1 — DHT and peer discovery | XOR-distance buckets, lookup and churn simulation |
| 5.6 | Original 12.2 — consensus simulation | Term, voting and replicated log safety under crash/partition simulation |
| 5.7 | Original 12.3 — dynamic role election | Deterministic role transitions, timeout and stale leader fencing |
| 5.8 | Original 12.4 — mDNS/service discovery | DNS wire codec and simulated announcements, expiry and lookup |
| 5.9 | Original 12.5 — AI-less routing optimization | Bounded feedback-driven route/retry tuning with comparative simulation |
| 6.0 | Proposed — discrete-event simulation | Deterministic event ordering, cancel and clock invariants |
| 6.1 | Proposed — topology and links | Multi-node topology with latency, bandwidth and link-down events |
| 6.2 | Proposed — Ethernet wire frames | MAC addresses, EtherType, padding and FCS golden vectors |
| 6.3 | Proposed — learning switch | MAC learning, aging and controlled flooding |
| 6.4 | Proposed — ARP | Request/reply, expiring cache and bounded unresolved queues |
| 6.5 | Proposed — IPv6 base header | Encode/decode, address handling and payload length validation |
| 6.6 | Proposed — IPv6 neighbor discovery | Simulated neighbor cache and solicitation/advertisement |
| 6.7 | Proposed — IPv6 UDP | Mandatory checksum and pseudo-header round trips |
| 6.8 | Proposed — path MTU discovery | Simulated ICMP feedback and safe packet sizing |
| 6.9 | Proposed — dynamic routing | Link-state graph, deterministic shortest paths and convergence |
| 7.0 | Proposed — integrated network stack | End-to-end Ethernet/ARP/IP/UDP through simulated routed topology |
| 7.1 | Proposed — stream retransmission timers | RTT/RTO, exponential backoff and timer cancellation |
| 7.2 | Proposed — selective ACK ranges | Bounded range handling, loss/reorder and duplicate ACK tests |
| 7.3 | Proposed — sequence rollover | Modular sequence comparisons and wraparound window invariants |
| 7.4 | Proposed — receiver flow control | Advertised capacity, zero-window and recovery |
| 7.5 | Proposed — congestion and pacing | Adaptive send windows and reproducible congested-link experiments |
| 7.6 | Proposed — UDP socket adapter | Loopback-only integration and bounded datagram handling |
| 7.7 | Proposed — stream negotiation | Version/features and session identity negotiation |
| 7.8 | Proposed — transport authentication | HMAC-based authenticated transcript and frame validation |
| 7.9 | Proposed — replay protection | Session-scoped counter window and duplicate rejection |
| 8.0 | Proposed — secure transport boundary | TLS via vetted standard library, certificate validation and loopback tests |
| 8.1 | Proposed — credential lifecycle | Expiry, rotation and revocation semantics |
| 8.2 | Proposed — scoped authorization | Resource/command permissions and deny-by-default tests |
| 8.3 | Proposed — bounded parsers | Shared resource budgets and malformed-input tests |
| 8.4 | Proposed — byte-fair QoS | Deficit round robin and mixed-size fairness experiments |
| 8.5 | Proposed — queue management | Explicit congestion marking/drop policy and latency statistics |
| 8.6 | Proposed — energy model calibration interface | Unit-aware parameters and energy/latency comparisons |
| 8.7 | Proposed — broker durability | Recover retained messages from versioned atomic snapshots |
| 8.8 | Proposed — idempotent request handling | Bounded duplicate request cache and crash semantics |
| 8.9 | Proposed — replicated service integration | Replicate application operations through consensus simulation |
| 9.0 | Proposed — distributed fault scenarios | Partition, restart, delay and loss test matrix |
| 9.1 | Proposed — structured tracing | Correlated cross-layer event IDs and bounded trace export |
| 9.2 | Proposed — metrics aggregation | Latency histograms, counters and throughput snapshots |
| 9.3 | Proposed — benchmark harness | Seeded workloads and reproducible comparative reports |
| 9.4 | Proposed — anomaly detector robustness | Warm-up controls, drift handling and false-positive experiments |
| 9.5 | Proposed — feedback load controller | Cooldown, hysteresis and safe backlog migration |
| 9.6 | Proposed — interoperability vectors | Independent wire fixtures and optional external analyzer checks |
| 9.7 | Proposed — state-machine property tests | Seeded invariants for transport, broker and consensus |
| 9.8 | Proposed — package and configuration validation | Reproducible packaging and compatibility checks |
| 9.9 | Proposed — end-to-end deployment demo | Local multi-node demonstration, diagnostics and failure recovery |
| 10.0 | Proposed — release validation | Integration matrix, reproducible release, documented scope and final verification |
