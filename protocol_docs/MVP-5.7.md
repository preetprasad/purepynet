# MVP 5.7 — Dynamic role election (original Tier 12.3)

`RoleElection(size=3, timeout=5, heartbeat=2)` wraps the existing synchronous
`consensus.Cluster`. Logical time starts at zero. Node i times out after
`timeout+i` ticks since its latest valid heartbeat, granted vote or retry.
Heartbeats run before elections at each tick; simultaneous deadlines are
processed in node-ID order. Successful election sends an immediate heartbeat.
A leader periodically synchronizes reachable follower logs and resets their
timers. Offline nodes do not participate; recovery preserves logs, terms and
votes and starts a fresh timer. A prospective candidate with fewer than a
majority of directly reachable nodes postpones its election rather than
inflating the term. Log freshness and vote counting remain in Cluster.

Before every scheduled heartbeat and every wrapper write, the coordinator
checks directly reachable quorum and reachable higher terms. A leader without
a quorum or with a higher-term peer demotes itself before any new append.
This is a synchronous simulated preflight, not a real-world lease or fencing
certificate. Existing Cluster API and behavior are unchanged. Use the wrapper
rather than mutating its underlying cluster for normal operations.

The leader designates one responsive follower as advisory backup (most recent
log term/index, then smallest ID), renewed at successful heartbeat. This is a
reported role only: the node remains a consensus follower and must win a
majority vote before becoming leader. Loss of quorum or connectivity removes
the displayed backup; no automatic authority is conferred. A displayed
leader can be stale between ticks, but wrapper writes recheck quorum and term.

API: `step(ticks=1)` (1..100000 ticks), `roles()`, `set_online(i, bool)`,
`set_link(a,b,bool)`, `append(i,bytes)`, `committed(i)`. Fixed membership
3..31; heartbeat 1..timeout-1; timeout at most 4096. No new utility imports or
third-party libraries; reuses consensus. No real RPC latency, randomized
timeouts, disk persistence, Byzantine tolerance or formal liveness proof.
Deterministic schedules and partial topologies can prevent progress even if
some nodes are online; the simulation does not model all Raft interleavings.

Run `python role_election.py` and `python -m unittest discover -s tests`.
