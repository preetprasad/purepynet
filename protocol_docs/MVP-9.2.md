# MVP 9.2 — Metrics aggregation

Run `python simulation_metrics.py` for a JSON snapshot of 45 sequential
simulations. Run `python -m unittest discover -s tests` for tests.

    from distributed_faults import scenario
    report = scenario('partial', 'leader', 'late_reply', metrics=True)
    print(report['metrics'])

## Research and design

Both papers appeared at [USENIX OSDI, ICORE 2026 A*](https://portal.core.edu.au/conf-ranks/1842/).

* Adam Belay, George Prekas, Ana Klimovic, Samuel Grossman, Christos Kozyrakis
  and Edouard Bugnion, [IX: A Protected Dataplane Operating System for High Throughput and Low Latency](https://www.usenix.org/system/files/conference/osdi14/osdi14-paper-belay.pdf),
  OSDI 2014, Figure 5. IX compares mean and 99th-percentile response times
  against achieved throughput under two memcached workloads. Bounded batching
  improved the tradeoff in those experiments. We pair latency bins with
  successful logical completions per tick. Tests verify that duplicate replies
  cannot increase the completion count.
* Joshua Fried, Zhenyuan Ruan, Amy Ousterhout and Adam Belay,
  [Caladan: Mitigating Interference at Microsecond Timescales](https://www.usenix.org/system/files/osdi20-fried.pdf),
  OSDI 2020, Figures 1 and 7. Their time series show how contention changes
  tail latency and throughput during brief load shifts. They evaluate
  dynamic CPU placement under colocated workloads. We preserve per-case
  snapshots so an aggregate cannot be the only view of a transient delay.
  Tests cover unequal window durations and high-latency overflow.

The studies use physical systems and different workload assumptions.
Our examples use discrete ticks and scripted failures. Their performance
numbers cannot be extrapolated to this model.

## Contract

Metrics accepts 1–128 strictly increasing unsigned 64-bit tick bounds.
complete(latency) updates one noncumulative bin using inclusive upper
bounds. The last bin counts overflow. count(name) increments one of seven
fixed counters. advance(duration) adds elapsed ticks including idle time.
The caller records each logical completion once. The aggregator retains
no per-request data. Use one instance per sequential window.

snapshot() returns independent JSON-ready data. Mean, maximum and nearest
rank p50/p99 tick ranges are null without samples. Percentile intervals
start one tick above the previous bound (zero in the first bin) and end
at the current bound capped by the observed maximum. Overflow uses the
maximum. Throughput is null at zero duration. merge(other) combines matching
histograms and sums elapsed time, totals and counters. Only merge disjoint
sequential windows once. Parallel windows would double-count time.

The fault adapter consumes a complete scenario event list independently of
the bounded trace. Each case measures one client take sent at tick 2 until
its first confirmed reply. A planned retry runs at tick 6 even after a
successful initial response. Queue setup and drain are excluded from the
completion count. The throughput denominator covers the whole simulation
from tick 0 through drain. A late original reply counts as a duplicate.
This workload measures simulated recovery behavior, not server capacity.
Legacy CLI output is unchanged. Metrics are opt-in and single-threaded.
