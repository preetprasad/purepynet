# MVP 5.5 — DHT and peer discovery (Tier 12.1)

Original README requirement: Kademlia-like hash table and peer-to-peer routing.
This module models a distributed overlay, not a production Kademlia implementation.
It is separate from the IPv4 forwarding table; XOR distance is a logical identifier
metric and does not measure physical latency or IP hop count.

## Model

- IDs and keys are unsigned 160-bit integers. Distance is `a XOR b`.
- The bucket index is `floor(log2(distance))`, computed by `bit_length()-1`.
  Each of 160 buckets holds at most k contacts (default 4), in least-recently-seen
  order. A full bucket probes the oldest entry and retains it if responsive;
  otherwise the new peer replaces it. Self is never a routing-table contact.
- Nodes explicitly bootstrap with `connect(a,b)`. An iterative lookup starts from
  the caller's closest known contacts, queries candidates in XOR order, and
  incorporates each responsive peer's closest contacts. No global registry scan
  is used for discovery. At most 64 candidate queries by default (1–256 allowed);
  bucket-maintenance probes are separate. `exhausted` means the candidate queue
  was drained, not proof that the globally closest nodes were discovered.
- Results include up to k responsive peers, including the initiating node if
  online, sorted by XOR distance. `put` stores bytes on those peers if a fresh
  probe succeeds and storage permits; `get` returns the first available copy
  from the newly discovered closest set. Empty bytes are a valid stored value;
  `None` means not found. Successful stores can be partial; returned IDs identify
  the actual replicas. No automatic replica repair or version conflict resolution.
- The registry is only the simulator's transport/delivery mechanism. Individual
  nodes have independent routing tables and value dictionaries. Offline nodes
  retain state and can rejoin. `set_link` models a symmetric direct reachability
  failure. Failed lookup contacts are removed locally and may be relearned.
- Optional existing `FaultInjector` integration models bidirectional RPC probes.
  Dropped/corrupted/disconnected probes are treated as timeouts. Probe bytes are
  not a DHT wire codec. A reconnect clears the injector's per-destination block.

## Bounds and constraints

256 registered nodes; k 1–32; 128 keys per node; maximum value/key input 4096
bytes. `key_id(bytes)` combines five domain-separated FNV-1a 32-bit computations
for deterministic educational identifiers; it is not collision-resistant and
must not be used for security or content authentication. Explicit IDs are
recommended for reproducible topology exercises. No new runtime utility imports
or dependencies. All RPCs are synchronous logical operations, without real socket
I/O, parallel alpha queries, periodic refresh, expiry, persistence, adversarial
peer protection, NAT traversal, or consensus. Lookup can miss peers when bounded
contact lists or query budgets restrict discovery. Updates can leave stale copies
if some replicas are unavailable; MVP 5.6 addresses separate consensus concepts.

## Run

```sh
python3 dht.py
python3 -m unittest discover -s tests -p test_dht.py -v
```

`DHTNetwork.add`, `connect`, `lookup`, `put`, `get`, `set_online`, `set_link`
provide a deterministic topology API. The CLI demonstrates multi-hop contact
 discovery, replicated storage, and successful retrieval after one replica fails.
