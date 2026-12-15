# MVP 8.4 — Byte-fair QoS (proposed extension)

The saved roadmap calls for deficit round robin (DRR) and mixed-size fairness experiments. This is a local simulation, not a wire protocol or a production traffic shaper. `EnergyLink` preserves its legacy weighted packet round-robin behavior and API; `ByteFairEnergyLink` is opt-in and shares its tick, energy, capacity and token-bucket accounting. No new runtime dependencies.

## Scheduling contract

Three FIFO classes (0, 1, 2) have configurable positive integer weights, default 4:2:1, and a base quantum of 256 bytes. Each logical visit grants quantum × weight bytes. A packet is eligible if its full byte size fits the class deficit. Successful transmission subtracts its size; an empty queue discards its residual credit. A class retains unused deficit while backlogged and rotates after the next head no longer fits. The existing link transmits at most one packet per tick. If the selected head lacks tokens, its visit remains open until sufficient tokens arrive, without credit inflation or bypass by smaller packets. This deliberately trades immediate work conservation for large-head progress. Idle logical rounds are skipped arithmetically: after one unsuccessful sweep, advance all active classes by the number of whole rounds in which no head could be eligible. Selection therefore takes at most two three-class sweeps and constant-size arithmetic, even with very small quanta. Queue storage is bounded by inherited packet capacity and burst size; deque removal is constant time. Per-class transmitted bytes, packets, quanta and deficits are exposed by `stats()`.

## Reproducible experiment

Run `python byte_fair_qos.py`. Continuously backlogged queues contain 128, 512 and 1024-byte packets in classes 0, 1 and 2, respectively. 7,000 ticks, rate/burst 2,048 bytes, capacity 12, default weights 4:2:1. Refill each dequeued class immediately, keeping four packets per class. Jain fairness is calculated on bytes divided by class weights (1 is ideal).

| Scheduler | Class 0 bytes | Class 1 bytes | Class 2 bytes | Weighted Jain index |
|---|---:|---:|---:|---:|
| Legacy packet WRR | 512000 | 1024000 | 1024000 | 0.695473251 |
| Byte DRR | 775040 | 387072 | 193536 | 0.999999703 |

The latter approaches the intended 4:2:1 *byte* ratio; the former approaches a 4:2:1 *packet* ratio. Total bytes differ because one packet per tick is the inherited abstraction, not because DRR is intrinsically less efficient on a physical link. Energy results are not comparable at equal delivered work; energy parameters remain uncalibrated. The experiment does not measure real network throughput or latency. Active queue count is fixed at three, and no queue management or congestion marking is added yet (MVP 8.5).

## Regression scope

Nine new tests cover FIFO and capacity, equal and weighted fairness with mixed sizes, idle-credit reset, token stalls and large-packet progress, tiny-quantum fast-forward, legacy energy parity, invalid input atomicity and equivalence to an unoptimized visit-by-visit reference across eight seeded workloads. The saved roadmap is unchanged.
