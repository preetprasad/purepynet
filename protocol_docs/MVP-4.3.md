# MVP 4.3 — Tier 9.6 Server Replication

`ReplicatedServer` models a centrally controlled primary and synchronous backups.
Each operation restores a private working copy, applies the operation, serializes
using the existing checkpoint format, and commits the same immutable bytes and
monotonic version to all online members. Invalid operations do not commit.
Failover chooses the lowest online member ID. Recovery copies the current primary;
after a total outage only a member with the latest committed version may restart.
`state()` returns independent objects; explicit member reads may be stale.

Run `python3 server_replication.py` and `python3 -m unittest discover -s tests -v`.

This is a single-process simulation, not a consensus protocol, network transport,
quorum system or durable replicated database. Failed members retain memory.
No concurrent calls, partitions, Byzantine failures or exactly-once client retries
are modeled. Full snapshots cost O(state size) per operation; restore validates CRC.
