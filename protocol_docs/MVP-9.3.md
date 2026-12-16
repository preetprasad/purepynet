# MVP 9.3 — Paired scheduler benchmarks

Run `python benchmark.py` to print a compact JSON report equivalent to
`benchmarks/mvp-9.3.json`. For a shorter comparison run
`python benchmark.py --seeds 7 99 --ticks 128 --profiles burst saturated`.
Run `python -m unittest discover -s tests` for tests. No external packages
or wall-clock inputs are needed.

## Research

Both papers appeared at [USENIX OSDI, ICORE 2026 A*](https://portal.core.edu.au/conf-ranks/1842/).

* Aleksander Maricq, Dmitry Duplyakin, Ivo Jimenez, Carlos Maltzahn,
  Ryan Stutsman and Robert Ricci, [Taming Performance Variability](https://www.usenix.org/system/files/osdi18-maricq.pdf),
  OSDI 2018. Their measurements show how machine and temporal variation can
  distort comparisons. Section 7 discusses repetition and systematic bias.
  This simulator varies the traffic seed while holding each pair's inputs
  identical, records individual results and checks reversed policy order.
  Replaying one seed checks determinism. It adds no independent evidence
  about performance on other traffic or physical hosts.
* Paul Barham, Austin Donnelly, Rebecca Isaacs and Richard Mortier,
  [Using Magpie for Request Extraction and Workload Modelling](https://www.usenix.org/legacy/event/osdi04/tech/full_papers/barham/barham.pdf),
  OSDI 2004. Section 6 uses known synthetic demands to evaluate whether
  extracted workload classes match the inputs. Their experiments separated
  different resource demands, with additional complexity from concurrency
  and caching. Here we generate inspectable arrivals and validate the
  workload shape, fingerprint and per-class packet conservation. These
  synthetic classes have no claim to represent production traces.

## Method

Each nonzero unsigned 32-bit seed initializes the project's xorshift32
generator afresh per profile. Each tick offers zero or one packet for light,
four in the first eight ticks of every 32 for burst, or two for saturated.
Packet class (0–2), size (64, 256, 512 or 1024 bytes) and ECN capability
are drawn uniformly. Hash the compact JSON of ordered batches with SHA-256.
Use 1–16 distinct seeds and 1–10000 ticks. Defaults are 1, 42, 2026 and 512.

Replay the same immutable batches through fresh ActiveQueueLink instances
with equal (1,1,1) and weighted (4,2,1) deficit round robin. Arrivals precede
service. Both use quantum 256 bytes, rate 512 bytes/tick, burst 1024 bytes,
capacity 32 packets and marking threshold 24. No warm-up or source feedback.
Window byte rates exclude subsequent drain. The MVP 9.2 histogram and
completed packet rate include drain. Only delivered packets have latency
samples. Each enqueue is an attempt. Queue drops are recorded separately
from the generic client fault counters. Marks count delivered marked packets.

Compare weighted minus equal within each seed, then take unweighted means
and extrema by profile. Default saturated runs drop 1–9 fewer packets with
weighting. The corresponding rate differences span -5.875 to +5 bytes/tick.
Three seeds illustrate variability and cannot establish a universal winner.
The report measures simulated scheduling behavior. It does not measure
host execution speed or physical network capacity.
