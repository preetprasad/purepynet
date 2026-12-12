# MVP 5.6 — consensus simulation (original Tier 12.2)

Fixed membership, explicit election and replication rounds, monotonically increasing terms, one vote per term, lexicographic last-term/last-index voting, majority acknowledgement and current-term commit rule. Nodes retain term, vote, log and commit index across simulated crashes. Partitions block bidirectional logical RPCs. A new leader repairs divergent uncommitted suffixes using whole-log transfer; committed prefixes cannot be overwritten. Committed values are exposed separately from speculative entries.

This is an educational synchronous model, not a wire-compatible Raft implementation. No timers, disk persistence, Byzantine faults, membership changes, snapshots or real RPCs. Whole-log transfer is bounded to 4096 entries of at most 4096 bytes. Explicit elections are used so the next milestone can introduce automatic role election. Existing primary/backup and DHT APIs remain unchanged.

Run `python consensus.py` and `python -m unittest discover -s tests`.
