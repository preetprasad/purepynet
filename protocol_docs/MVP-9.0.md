# MVP 9.0 — Distributed fault scenarios

Run `python distributed_faults.py` for a deterministic JSON report.
Run `python -m unittest discover -s tests` for the regression suite.
The matrix raises AssertionError on a violated invariant even with Python
optimization enabled. Each case creates a fresh three-node ReplicatedQueue.
Call `scenario('partial', 'leader', 'lost_reply')` to replay one schedule.

## Research behind the tests

Both papers appeared at USENIX OSDI, an [ICORE 2026 A* venue](https://portal.core.edu.au/conf-ranks/1842/).

* Ahmed Alquraan, Hatem Takruri, Mohammed Alfatafta and Samer Al-Kiswany,
  [An Analysis of Network-Partitioning Failures in Cloud Systems](https://www.usenix.org/system/files/osdi18-alquraan.pdf),
  OSDI 2018, findings 2, 3 and 6 and section 7. The authors examined 136
  failures and developed NEAT for ordered fault injection. Partial cuts
  accounted for 29% of their cases, and some damage survived healing.
  This motivates removing a single link as well as isolating a leader,
  then checking exact FIFO results and replica convergence after repair.
  Their partition-specific sample excluded failures explainable by crashes
  alone. Restart is therefore a separate experimental dimension here.
* Ding Yuan, Yu Luo, Xin Zhuang, Guilherme Renna Rodrigues, Xu Zhao,
  Yongle Zhang, Pranay U. Jain and Michael Stumm,
  [Simple Testing Can Prevent Most Critical Failures: An Analysis of Production Failures in Distributed Data-Intensive Systems](https://www.usenix.org/system/files/conference/osdi14/osdi14-paper-yuan.pdf),
  OSDI 2014, findings 2, 3 and 10. Their analysis of 198 reported failures
  found that small clusters often sufficed and event order frequently
  mattered. Error handling featured prominently in catastrophic cases.
  We exercise Unconfirmed, rejection at a former leader and a delayed
  reply arriving after retry. Their five-system sample does not establish
  a production failure rate for this simulator.

## Matrix and expected behavior

The 45 cases cross three network states (connected, link 0–2 removed,
leader 0 isolated), three restart choices (none, original leader, follower
2), and five delivery schedules (normal, lost request, lost reply, late
request, late reply). These are combinations of inputs. A minority cannot
send a successful response, so a planned reply fault may be preempted.

Two jobs commit before tick 1. A take at tick 2 can commit only with a
majority. Tick 3 checks every replica's visible prefix. A selected node
stops at tick 4. A follower restarts at tick 5. Node 1 wins election at
tick 6 and repeats the same take ID even in the successful control case.
Links heal at tick 7. The original leader, if stopped, restarts at tick 8
before synchronization. Late messages arrive at tick 10. The final drain
must return only the second job, then an empty result. All replicas must
agree on five committed entries and zero outstanding jobs.

Restart rebuilds the queue and retry results from the retained committed
log. Consensus metadata stays in memory. This models an application restart,
without disk failure or power-loss recovery. Delay and loss apply to client
requests and replies. Inter-replica rounds remain synchronous with symmetric
link cuts, explicit elections and fixed membership. The schedules cover
specific cases and do not constitute an exhaustive safety proof.
