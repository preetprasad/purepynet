# MVP 6.3 — Learning switch (proposed extension)

A simulated Ethernet bridge validates FCS before learning individual source MACs.
Unknown unicast and group traffic flood configured ports except ingress; known
unicast is forwarded only to the learned port, or filtered on the same port.
Frames are relayed byte-for-byte. Reserved bridge-local group addresses are filtered.
The table expires at age >= aging ticks on lookup/receive; capacity eviction is
least recently observed, with deterministic insertion order. MAC moves replace
old mappings. Invalid frames and failed egress submissions are counted separately.

Use `LearningSwitch(topology, name, ports, aging=300, capacity=1024)` before
connecting the named node to each port. `table()` returns a snapshot. Run
`python learning_switch.py` for a three-host demonstration.

Scope: loop-free topologies only; no STP, VLANs, multicast snooping, port security,
link-state-driven table flushing or live interfaces. Known destinations on failed
links are dropped until relearned or aged out. Counters measure accepted egress
submissions, not confirmed delivery. No existing protocol changes or dependencies.
