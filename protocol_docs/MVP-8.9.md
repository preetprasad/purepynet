# MVP 8.9 — Replicated worker queues

Run `python replicated_queue.py` for a failover and recovery example.
ReplicatedQueue combines consensus.Cluster with one LoadBalancer per replica.
Existing primary/backup and control APIs are unchanged.

## Research informing this milestone

Both papers appeared in USENIX OSDI, rated A* by
[ICORE 2026](https://portal.core.edu.au/conf-ranks/1842/).

* Mike Burrows, [The Chubby lock service for loosely-coupled distributed systems](https://www.usenix.org/legacy/events/osdi06/tech/full_papers/burrows/burrows_html/),
  OSDI 2006, sections 2.2, 2.9 and 4.1. Chubby acknowledges writes after
  majority replication and relies on leases for master reads. Its observed
  recovery delays motivate testing lost replies across elections. Here a
  minority leader can append locally but must leave the queue unchanged
  until commitment. Tests cover both eventual commitment and replacement
  of an uncommitted suffix. We do not assume a valid read lease.
* James C. Corbett et al., [Spanner: Google's Globally-Distributed Database](https://www.usenix.org/system/files/conference/osdi12/osdi12-final-16.pdf),
  OSDI 2012, sections 2.1, 4.1.3 and 5.2. Spanner orders application of
  replicated writes and checks whether replicas are current enough for
  timestamped reads. Its experiments show a sharper read disruption on
  abrupt leader loss than on follower loss. Our single log permits a simpler
  progress check using an applied index. Tests exercise a lagging follower,
  repeated synchronization and leader loss during a client retry.

Chubby focuses on coordination and Spanner on transactional data. We use
their ordering and visibility principles with the project's Raft-inspired
simulator. Neither physical clocks nor cross-group transactions are modeled.

## Contract

Elect a leader through queue.cluster.elect(i). Use set_link and set_online
for connectivity, then queue.sync(leader) to propagate the leader log.
Do not append directly to the cluster. Use a globally unique 16-byte key
per logical operation. Keep the same key and arguments after Unconfirmed.
A pending operation may commit later or disappear on leader change.

* submit(leader, key, client, payload) returns the assigned worker.
* take(leader, key, worker) returns a client and payload pair or None.
  Empty takes also consume a log entry and have a replayable result.
* pending(member, minimum=0) returns the applied index and queue depths.
  An offline or insufficiently current member raises Unconfirmed.
  A local snapshot can be stale even when the minimum is met.

Entries contain the key, then S, a two-byte big-endian UTF-8 name length,
the name and payload, or T and one worker byte. The maximum entry is 4096
bytes. A same-term retry reuses a pending entry. A new term can append
another copy to commit an inherited operation. Each replica applies the
first occurrence only and remembers its response. Conflicting key reuse
in the leader's log is rejected. Clients must never reuse keys across
divergent histories.

The simulation is single-threaded with fixed membership. Offline nodes
retain memory. No disk recovery, automatic election, compaction or external
worker execution guarantee is provided. Results live for the log lifetime
(up to 4096 entries). A full log rejects new appends.
