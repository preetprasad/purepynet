# PurePyNet

**A networking stack built for learning, in plain Python: every layer of the OSI model, from framed bytes on a socket to consensus and a TLS boundary, written from scratch with no third-party packages.**

PurePyNet is a teaching and engineering project. It starts with two programs exchanging ASCII text over a TCP socket and grows, one small verified release at a time, into framing, error detection, IPv4, routing, NAT, ICMP, UDP, TCP, sessions, presentation and application services, medium access control, fault tolerance, custom protocols, protocol tooling, distributed systems, a simulated Ethernet/IPv6 network, and a reliable stream transport with authentication and replay protection. Each release ships its own specification and its own tests.

> **Status: educational simulator, not production software.** Most protocols here are simulations that run inside one Python process or over a loopback socket. They are deliberately small, bounded and readable. The "encryption" in the early tiers is repeating-key XOR and is **not secure**. Nothing here has had an independent security review. **Do not put PurePyNet on a network you do not control, and do not use it to protect real data.**

This README covers the whole project: the idea, what "simulated" means and where its limits are, every concept the stack depends on, how the code is laid out, what is built and what is planned, how to run it, how it was built, and how it was verified. The original twelve-tier plan the project started from is kept in [`protocol_docs/ORIGINAL_TIER_PLAN.md`](protocol_docs/ORIGINAL_TIER_PLAN.md).

---

## Contents

1. [The idea in one paragraph](#1-the-idea-in-one-paragraph)
2. [What "simulated" means, and its limits](#2-what-simulated-means-and-its-limits)
3. [Concepts, explained from scratch](#3-concepts-explained-from-scratch)
4. [How data travels today](#4-how-data-travels-today)
5. [Architecture and code map](#5-architecture-and-code-map)
6. [The plan, and where the code differs from it](#6-the-plan-and-where-the-code-differs-from-it)
7. [What is built, simulated, and planned](#7-what-is-built-simulated-and-planned)
8. [Build and try it](#8-build-and-try-it)
9. [How PurePyNet was built](#9-how-purepynet-was-built)
10. [Verification status](#10-verification-status)
11. [Roadmap to 10.0](#11-roadmap-to-100)
12. [Further reading](#12-further-reading)
13. [License](#13-license)

---

## 1. The idea in one paragraph

Networking is usually learned from the outside: you call `socket.connect()`, and a stack you never see does the rest. PurePyNet turns that around. It rebuilds each layer as a small Python module you can read in one sitting, with the real wire layouts where a standard exists (IPv4, UDP, TCP, ICMP, Ethernet II, ARP, IPv6, NDP, classic PCAP) and with clearly labelled simplifications everywhere else. Every module is **bounded** (it refuses oversized or malformed input instead of growing without limit) and **deterministic** (simulations use explicit clocks and seeded randomness, so a test that passes once passes every time). The result is a stack you can step through, break on purpose, and extend.

---

## 2. What "simulated" means, and its limits

### What PurePyNet does not need

- **No third-party packages.** Everything imports only the Python standard library.
- **No root privileges or raw sockets.** IPv4, ICMP, Ethernet and ARP packets are built and parsed as bytes; they are never injected into a real network interface.
- **No changes to the host.** Routing tables, NAT mappings and neighbour caches live in Python objects. The operating system's own routes are never touched.

### What it runs on

Three kinds of code live side by side, and the difference matters:

| Kind | What it is | Examples |
|---|---|---|
| **Real sockets** | Programs that open operating-system sockets, bound to loopback by default | The framed echo client and server, the concurrent server, the UDP loopback carrier, the TLS carrier |
| **Real wire formats, simulated network** | Standard packet layouts encoded and decoded byte for byte, carried inside PurePyNet frames or passed between Python objects | IPv4, UDP, TCP, ICMP, Ethernet II, ARP, IPv6, NDP, PCAP |
| **Models** | Algorithms run on a logical clock with no packets on any wire | ALOHA and CSMA, load balancing, heartbeats, the DHT, consensus, role election, link-state routing |

### Limits you should know

- The simulated TCP is not the operating system's TCP. It will not talk to a real host.
- The consensus module is Raft-inspired, not wire-compatible Raft. The DHT is Kademlia-inspired, not a real Kademlia node.
- Simulations are single-threaded and synchronous. They show how an algorithm behaves, not how it performs.
- The security pieces come in two grades, and they must not be confused: the **educational** ones (XOR "encryption", CRC as the only integrity check) and the **standard-library** ones (HMAC-SHA256 authentication, TLS through Python's `ssl`). Section 3.9 says which is which.

---

## 3. Concepts, explained from scratch

Each subsection names the modules where the idea is implemented.

### 3.1 Layers and encapsulation

A network stack is a set of layers, each solving one problem and handing the result to the layer below. An application message is wrapped in a transport segment, which is wrapped in a network packet, which is wrapped in a link frame. Each wrapper adds a header the matching layer on the other side reads and removes. PurePyNet follows the seven-layer OSI model for its first seven tiers and then goes beyond it.

### 3.2 Framing, byte stuffing and error detection

A TCP connection delivers a stream of bytes with no message boundaries. **Framing** puts the boundaries back. PurePyNet's frame is:

```
0x7E | STUFF(length[4] | destination[6] | source[6] | payload[N] | CRC[4]) | 0x7E
```

The `0x7E` byte marks the start and end. **Byte stuffing** escapes any `0x7E` that appears inside the frame, so the receiver never mistakes data for a delimiter and can resynchronise after garbage. The six-byte addresses are **simulated MAC addresses**. The trailer is a **CRC-32** checksum: the receiver recomputes it and drops the frame if a bit was flipped in transit. A CRC detects accidents; it does not stop anyone who changes the data on purpose. (`protocol_utils.py`, `purepynet_client.py`, `purepynet_server.py`)

### 3.3 The network layer: IPv4, routing, fragmentation, NAT and ICMP

**IPv4** gives every host an address and every packet a 20-byte header with a checksum and a **TTL** (time to live), a counter each router decrements so a looping packet eventually dies. **Routing** picks the next hop by longest-prefix match. **Fragmentation** splits a packet that is larger than a link's **MTU** and reassembles it at the destination. **NAT** rewrites private source addresses to public ones and remembers the mapping so replies find their way back. **ICMP** is the network's error channel: echo (ping) and "time exceeded" messages are what `ping` and `traceroute` are built on. (`ipv4.py`, `routing.py`, `fragmentation.py`, `nat.py`, `icmp.py`, `ipv4_echo.py`)

### 3.4 The transport layer: UDP and TCP

**UDP** adds ports and a checksum and nothing else: datagrams may be lost, duplicated or reordered. **TCP** builds a reliable byte stream on top of unreliable packets. It opens with a **three-way handshake**, numbers every byte with **sequence numbers**, confirms receipt with **acknowledgements**, and resends what is not acknowledged. **Flow control** stops a fast sender overrunning a slow receiver (the receiver advertises a window). **Congestion control** stops senders overrunning the network: PurePyNet implements a Reno-style controller with slow start, congestion avoidance and fast retransmit. (`udp.py`, `udp_echo.py`, `tcp.py`, `congestion.py`)

### 3.5 Sessions and dialogues

A **session** is state that outlives a single message: who the peer is, whether they have authenticated, where a conversation has got to. PurePyNet adds logical sessions over a byte stream, password authentication with rotating resumption tokens, and ordered request/reply **dialogues** inside a session. (`session.py`, `auth_session.py`, `dialogue.py`)

### 3.6 Presentation: encoding, compression and format translation

The presentation layer decides what the bytes mean. PurePyNet has explicit text and binary encoding, bounded zlib compression, translation of one data model between JSON, INI and XML, and an "encryption" step that is repeating-key XOR. (`presentation.py`, `compression.py`, `data_format.py`, `encryption.py`)

### 3.7 Applications and operations

On top sit small application services: in-memory file transfer, a stateless key/value request service, chat rooms with private messaging, and accounts with role-based authorisation. Around them is what a real service needs to be operated: a bounded threaded server, logging and metrics, validated JSON configuration, an interactive admin console, and systemd and logrotate files. (`file_transfer.py`, `rest_service.py`, `chat.py`, `authentication.py`, `concurrent_server.py`, `server_metrics.py`, `server_config.py`, `admin_console.py`, `deployment/`)

### 3.8 Sharing a medium: ALOHA and CSMA

When many stations share one channel, two transmissions at once collide and both are lost. **Pure ALOHA** just transmits and hopes. **Slotted ALOHA** aligns transmissions to time slots, which halves the window in which a collision can happen. **CSMA** listens before talking. **CSMA/CD** also listens while talking and aborts on a collision, as classic Ethernet did. **p-persistent CSMA** transmits in an idle slot only with probability *p*. **Random backoff** spreads retries out so the same stations do not collide again. (`aloha.py`, `slotted_aloha.py`, `csma.py`, `csma_cd.py`, `p_persistent_csma.py`, `random_backoff.py`)

### 3.9 Integrity, authentication and encryption: which parts are real

| Mechanism | Where | Grade |
|---|---|---|
| CRC-32 | Frames and custom envelopes | Detects accidental corruption only |
| Repeating-key XOR | `encryption.py`, `purepystream.py` | **Educational. Not secure.** Leaks patterns, is malleable, has no authentication |
| HMAC-SHA256 tokens and frame tags | `purepycontrol.py`, `purepyweb.py`, `stream_authentication.py` | Standard-library cryptography; authenticates, does not hide content |
| Replay window | `stream_replay.py` | Rejects a captured packet sent a second time within a session |
| TLS 1.2+ with certificate and hostname checks | `stream_tls.py` | Python's `ssl`/OpenSSL; server authentication only, no mutual TLS |
| Pre-shared key expiry, rotation and revocation | `stream_credentials.py` | Local policy for one owner; keys are provisioned out of band |
| Deny-by-default command scopes | `scoped_authorization.py` | Binds each authenticated credential to the commands it may run |

### 3.10 Staying up: load balancing, health, checkpoints, faults and replication

A service that must survive failure needs to spread work (**load balancing**), notice dead peers (**heartbeats**), save and restore state (**checkpoints**), rehearse failure (**fault injection**), anticipate demand (**predictive scaling**) and keep a second copy (**primary/backup replication**). Each is a small deterministic model here. (`load_balancer.py`, `heartbeat.py`, `checkpoint.py`, `fault_injection.py`, `predictive_load.py`, `server_replication.py`)

### 3.11 Designing your own protocols

Tier 10 defines PurePyNet's own protocol family on a shared nested envelope: **PurePyStream** (reliable, selectively acknowledged datagrams), **PurePyControl** (authenticated administrative datagrams), **PurePyDatagram** (best-effort topic messages through a local broker) and **PurePyWeb** (stateless signed request/response). Beside them are a traffic anomaly monitor and a link energy and priority-scheduling model. (`custom_protocol.py`, `purepystream.py`, `purepycontrol.py`, `purepydatagram.py`, `purepyweb.py`, `anomaly_detection.py`, `energy_qos.py`)

### 3.12 Tools for looking at protocols

You cannot debug what you cannot see. PurePyNet can export packets as classic **PCAP** files that Wireshark opens, mutate inputs with a seeded **fuzzer** to find parser bugs, **record and replay** a capture on a logical clock, and draw packet fields and timelines as ASCII in a terminal. (`packet_capture.py`, `protocol_fuzzer.py`, `replay_engine.py`, `cli_analyzer.py`)

### 3.13 Distributed systems: DHT, consensus, election and discovery

A **distributed hash table** finds which node holds a key without any central index, by measuring XOR distance between identifiers. **Consensus** lets a group of nodes agree on an ordered log even when some crash or are cut off: terms, votes, majority acknowledgement. **Role election** picks a leader automatically and fences a stale one. **mDNS/DNS-SD** lets services announce themselves on a local network. **Adaptive routing** tunes routes from delivery feedback without machine learning. (`dht.py`, `consensus.py`, `role_election.py`, `mdns.py`, `adaptive_routing.py`)

### 3.14 A simulated network: events, links, Ethernet, ARP and IPv6

A **discrete-event simulation** keeps a queue of future events and jumps the clock from one to the next. On that clock PurePyNet builds point-to-point links with latency and failure, **Ethernet II** frames with padding and a frame check sequence, a **learning switch**, **ARP** (which turns an IPv4 address into a MAC address), the **IPv6** base header, **neighbour discovery** (IPv6's replacement for ARP), UDP over IPv6, **path MTU discovery** and **link-state routing** that recomputes shortest paths when a link changes. The integrated stack composes them: a UDP datagram is routed hop by hop across Ethernet links, with ARP resolving each next hop. (`simulation.py`, `topology.py`, `ethernet.py`, `learning_switch.py`, `arp.py`, `ipv6.py`, `ndp.py`, `udp6.py`, `pmtu.py`, `dynamic_routing.py`, `integrated_stack.py`)

### 3.15 A reliable stream, hardened step by step

The 7.x releases take PurePyStream and add what a real transport needs, each as an opt-in layer that leaves the earlier wire format working: retransmission timers with round-trip estimation and backoff, selective acknowledgement ranges, sequence-number rollover, receiver flow control, congestion control and pacing, a real UDP loopback carrier, version and feature negotiation, pre-shared-key authentication, replay protection, and finally a separate TLS carrier. (`stream_timers.py`, `stream_sack.py`, `stream_sequence.py`, `stream_flow.py`, `stream_congestion.py`, `stream_udp.py`, `stream_negotiation.py`, `stream_authentication.py`, `stream_replay.py`, `stream_tls.py`)

### 3.16 Hardening the services

The 8.1 to 8.9 releases harden what is already there rather than adding layers. Pre-shared keys get a **lifecycle**: expiry, rotation and revocation, checked before every send and read. Administrative commands get **scoped authorisation**: each credential may run only the commands it was granted, and anything not granted is refused. JSON parsing gets a shared **budget** on bytes, tokens, nesting and number length, so a hostile document cannot exhaust memory. On the simulated link, **deficit round robin** shares bandwidth fairly by bytes instead of by packets, **active queue management** marks or drops early before the queue is full, and an opt-in **energy calibration** turns abstract counters into joules. The broker can **save and restore** retained messages, control requests can be **retried safely** (a repeated request gets the cached reply instead of running twice), and a **replicated worker queue** puts the load balancer behind consensus so work survives a leader failure. (`stream_credentials.py`, `scoped_authorization.py`, `parser_budget.py`, `byte_fair_qos.py`, `active_queue.py`, `energy_calibration.py`, `broker_durability.py`, `purepycontrol.py`, `replicated_queue.py`)

### 3.17 Testing under failure, and measuring

Distributed code is only as good as its worst schedule. The 9.x releases add a **fault matrix** that runs the replicated queue through every combination of network cut, node restart and lost or late request or reply, checking invariants after each. A **structured trace** gives every event a run-local ID, so one request can be followed across the queue, consensus and network layers. **Metrics aggregation** collects counters, latency histograms and throughput over a run in bounded memory. A **benchmark harness** runs paired, seeded scheduling experiments on simulated ticks, so two policies are compared on exactly the same traffic and the report is reproducible byte for byte. (`distributed_faults.py`, `structured_trace.py`, `simulation_metrics.py`, `benchmark.py`, `benchmarks/`)

---

## 4. How data travels today

**The echo path (real sockets).** The client takes an ASCII message, builds a frame addressed from its simulated MAC to the server's, appends the CRC, stuffs the bytes and writes them to a TCP connection on loopback. The server reads until it sees a complete frame, unstuffs it, checks the length, the destination address and the CRC, and sends the payload back in a frame of its own. A corrupted or misaddressed frame is rejected, and the server resynchronises on the next delimiter.

**The integrated path (simulated network).** An application calls `send_udp` on a node of a logical topology. The stack wraps the payload in a UDP datagram and an IPv4 packet, looks up the route computed by link-state routing, resolves the next hop's MAC address with ARP on that link, and wraps the packet in an Ethernet frame. Each intermediate node strips the frame, decrements the TTL, and repeats the lookup. When a link goes down, routing reconverges and later packets take another path.

**The stream path (opt-in layers).** PurePyStream chunks carry sequence numbers and are selectively acknowledged. Negotiation fixes the version, features and session identity. Authentication wraps every message, including the handshake, in an HMAC-SHA256 tag. Replay protection rejects any authenticated packet seen before in the session. The carrier is either the simulation, a UDP loopback socket, or a TLS connection.

---

## 5. Architecture and code map

### 5.1 Layers

```
Applications      file_transfer  rest_service  chat  authentication
Presentation      presentation  compression  encryption  data_format
Session           session  auth_session  dialogue
Transport         udp  tcp  congestion        purepystream + stream_* adapters
Network           ipv4  routing  fragmentation  nat  icmp     ipv6  ndp  udp6  pmtu
Link              protocol_utils (frames)     ethernet  arp  learning_switch
Carriers          TCP loopback socket   UDP loopback socket   TLS   simulation clock
```

### 5.2 Repository layout

```
*.py              89 modules, one concept each, about 9,300 lines
tests/            91 test modules, about 6,900 lines, 717 tests
benchmarks/       the recorded benchmark report for MVP 9.3
protocol_docs/    one specification per release (MVP-0.1.md to MVP-9.3.md),
                  the roadmap to 10.0, and the original tier plan
deployment/       manage.sh, logrotate configuration, example file-logging config
purepynet.service systemd unit for the concurrent server
server.example.json   example configuration
```

The modules are flat on purpose: every file can be run directly (`python3 <module>.py` prints a short demonstration) and read without navigating packages.

### 5.3 Module groups

| Area | Modules |
|---|---|
| Framing and echo | `protocol_utils`, `purepynet_client`, `purepynet_server` |
| IPv4 network | `ipv4`, `ipv4_echo`, `routing`, `fragmentation`, `nat`, `icmp` |
| Transport | `udp`, `udp_echo`, `tcp`, `congestion` |
| Session | `session`, `auth_session`, `dialogue` |
| Presentation | `presentation`, `compression`, `encryption`, `data_format` |
| Application | `file_transfer`, `rest_service`, `chat`, `authentication` |
| Operations | `concurrent_server`, `server_metrics`, `server_config`, `admin_console`, `deployment/` |
| Medium access | `aloha`, `slotted_aloha`, `csma`, `csma_cd`, `p_persistent_csma`, `random_backoff` |
| Resilience | `load_balancer`, `heartbeat`, `checkpoint`, `fault_injection`, `predictive_load`, `server_replication` |
| Custom protocols | `custom_protocol`, `purepystream`, `purepycontrol`, `purepydatagram`, `purepyweb`, `anomaly_detection`, `energy_qos` |
| Tooling | `packet_capture`, `protocol_fuzzer`, `replay_engine`, `cli_analyzer` |
| Distributed systems | `dht`, `consensus`, `role_election`, `mdns`, `adaptive_routing` |
| Simulated network | `simulation`, `topology`, `ethernet`, `learning_switch`, `arp`, `ipv6`, `ndp`, `udp6`, `pmtu`, `dynamic_routing`, `integrated_stack` |
| Stream transport | `stream_timers`, `stream_sack`, `stream_sequence`, `stream_flow`, `stream_congestion`, `stream_udp`, `stream_negotiation`, `stream_authentication`, `stream_replay`, `stream_tls` |
| Service hardening | `stream_credentials`, `scoped_authorization`, `parser_budget`, `broker_durability`, `replicated_queue` |
| Queueing and energy | `byte_fair_qos`, `active_queue`, `energy_calibration` |
| Failure testing and measurement | `distributed_faults`, `structured_trace`, `simulation_metrics`, `benchmark` |

---

## 6. The plan, and where the code differs from it

PurePyNet began as a written plan of twelve tiers, preserved unchanged in [`protocol_docs/ORIGINAL_TIER_PLAN.md`](protocol_docs/ORIGINAL_TIER_PLAN.md):

| Tier | Subject |
|---|---|
| 1 | Physical and data link: sockets, framing, stuffing, MAC addresses, CRC |
| 2 | Network: IPv4, routing, fragmentation, NAT, ICMP |
| 3 | Transport: UDP, TCP handshake, sequencing, congestion and flow control |
| 4 | Session: sessions, authentication and resumption, dialogues |
| 5 | Presentation: encoding, compression, encryption, format translation |
| 6 | Application: file transfer, REST-like service, chat, accounts |
| 7 | Deployment and operations: concurrency, metrics, configuration, admin console, deployment |
| 8 | Medium access: ALOHA, CSMA and variants, backoff |
| 9 | Scaling and fault tolerance: load balancing, heartbeats, checkpoints, faults, replication |
| 10 | Custom protocols and intelligent networking |
| 11 | Tools and protocol verification: packet export, fuzzing, replay, analysis |
| 12 | Distributed and autonomous systems: DHT, consensus, election, discovery, routing optimisation |

All twelve tiers are implemented, in releases 0.1 to 5.9. Releases 6.0 onward are **extensions proposed during development**, not part of the original plan; the release documents label them as such.

**Where the code differs from the plan:**

- **The "progressive constraint" rule was relaxed.** The plan allowed external libraries in tiers 1 to 3, only the standard library in tiers 4 to 7, and no utility modules at all from tier 8. In practice no external library was ever used, and the standard library is used throughout, including `zlib`, `json`, `hashlib`, `hmac` and `ssl`. Core algorithms are still written by hand; vetted standard-library cryptography is used wherever real security is claimed.
- **Encryption stayed educational in tier 5.** The plan asked for XOR or Caesar with manual key exchange, and that is what `encryption.py` is. Real authentication and TLS arrive much later, in 7.8 and 8.0.
- **Configuration is JSON, not `config.ini`,** and deployment is a systemd unit with `manage.sh`, not a `deploy.sh` script.
- **Protocols are simulated above the operating system's stack.** The plan's "physical layer" is a TCP socket on loopback.

---

## 7. What is built, simulated, and planned

| Capability | Status |
|---|---|
| Framed, byte-stuffed, MAC-addressed, CRC-protected echo over TCP | **Built** (real loopback sockets) |
| IPv4 header codec, forwarding with TTL, fragmentation and reassembly | **Built** (real wire format, simulated network) |
| Dynamic one-to-one NAT | **Built**; address-only, not port translation or a firewall |
| ICMP echo and forwarding diagnostics | **Built**; no raw sockets |
| UDP and UDP echo | **Built** |
| TCP handshake, termination, sequencing, sliding window, flow control | **Built**; does not interoperate with real TCP |
| Reno-style congestion control | **Built** (opt-in) |
| Sessions, password authentication with resumption tokens, dialogues | **Built** |
| Encoding, zlib compression, JSON/INI/XML translation | **Built** |
| Repeating-key XOR "encryption" | **Built; educational, not secure** |
| File transfer, key/value service, chat, accounts and roles | **Built** (in memory) |
| Threaded server, metrics, JSON configuration, admin console, systemd and logrotate files | **Built**; deployment files not exercised on a real host here |
| Pure and slotted ALOHA, CSMA, CSMA/CD, p-persistent CSMA, random backoff | **Simulated** |
| Load balancing, heartbeats, checkpoints, fault injection, predictive scaling, replication | **Simulated** |
| Custom envelopes; PurePyStream, PurePyControl, PurePyDatagram, PurePyWeb | **Built** |
| Anomaly monitoring; energy and priority scheduling | **Simulated** |
| Classic PCAP export, seeded fuzzer, record and replay, ASCII analyser | **Built** |
| Kademlia-inspired DHT, Raft-inspired consensus, role election | **Simulated**; not wire-compatible with the real protocols |
| mDNS/DNS-SD codec and multicast cache | **Built** (codec), **simulated** (network) |
| Discrete-event simulator, topology and links | **Built** |
| Ethernet II, learning switch, ARP | **Built** (real wire format, simulated network) |
| IPv6 header, neighbour discovery, UDP over IPv6, path MTU discovery | **Built** (restricted subsets, simulated network) |
| Link-state routing; integrated Ethernet/ARP/IPv4/UDP stack | **Built** (simulated network) |
| Stream retransmission timers, selective ACKs, sequence rollover, flow and congestion control | **Built** (opt-in adapters) |
| UDP loopback carrier | **Built** (real sockets, loopback only) |
| Stream negotiation, HMAC-SHA256 authentication, replay protection | **Built** |
| TLS carrier with certificate and hostname verification | **Built**; server authentication only, no graceful shutdown, no certificate lifecycle |
| Credential expiry, rotation and revocation | **Built** (local, single owner) |
| Scoped authorisation, shared parser budgets | **Built** |
| Byte-fair QoS, active queue management, energy calibration | **Simulated** |
| Durable broker snapshots, safe request retries, queue replicated through consensus | **Built** (simulated cluster) |
| Distributed fault matrix, structured tracing, metrics aggregation | **Built** (simulation only) |
| Paired, seeded benchmark harness | **Built**; measures simulated ticks, not real performance |
| Anomaly detector robustness, feedback load controller | Planned (9.4, 9.5) |
| Interoperability vectors, state-machine property tests | Planned (9.6, 9.7) |
| Packaging, multi-node deployment demo, release validation | Planned (9.8 to 10.0) |
| Interoperability with real network stacks | Not planned |
| Independent security review | **Not done** |

---

## 8. Build and try it

### Requirements

- Python 3.9 or later is the stated target. The current tree was verified on Python 3.13.
- No packages to install.
- The OpenSSL command-line tool, only for the TLS tests (they generate throwaway certificates).

### Run the tests

```sh
python3 -m unittest discover -s tests
```

717 tests should pass in a few seconds.

### The echo client and server

In one terminal:

```sh
python3 purepynet_server.py --port 9000
```

In another:

```sh
python3 purepynet_client.py --port 9000 hello world
```

The client prints each message as the server echoes it back through a CRC-checked frame. Both default to `127.0.0.1` and to fixed simulated MAC addresses; `--help` lists the options.

### Demonstrations

Almost every module prints a short demonstration when run directly. A few to start with:

```sh
python3 aloha.py              # three stations; two collide, one gets through
python3 integrated_stack.py   # UDP routed over Ethernet with ARP, then a link fails and the route changes
python3 consensus.py          # a log entry commits, the leader fails, a new leader carries on
python3 dht.py                # lookup, replica placement, and a value surviving churn
python3 stream_replay.py      # an authenticated stream that rejects replayed packets
python3 distributed_faults.py # the replicated queue under every fault combination, as JSON
python3 benchmark.py          # paired scheduling experiments, as a reproducible JSON report
```

### Reading a release

Each release has a specification in `protocol_docs/`. Start with [`MVP-0.5.md`](protocol_docs/MVP-0.5.md) for the frame format, [`MVP-1.3.md`](protocol_docs/MVP-1.3.md) for TCP, [`MVP-7.0.md`](protocol_docs/MVP-7.0.md) for the integrated stack and [`MVP-8.0.md`](protocol_docs/MVP-8.0.md) for the TLS boundary.

---

## 9. How PurePyNet was built

### 9.1 The rule

One small release at a time. Each release implements exactly one item of the plan, ships a specification, adds tests, keeps every earlier test passing, and does not break an earlier wire format without saying so. A release is not called complete because related code exists; it is complete when its acceptance target is met and verified.

### 9.2 Prototyping in Codex

PurePyNet was developed in Codex (ChatGPT) sessions between 10 and 16 December 2026, as 93 consecutive releases numbered MVP 0.1 to MVP 9.3. Each run produced a source archive of the whole tree, and the release documents record test counts and, for some releases, the Git tree identifier of the result. Starting at 5.1 the work followed a written roadmap ([`protocol_docs/ROADMAP-5.1-to-10.0.md`](protocol_docs/ROADMAP-5.1-to-10.0.md)) that maps the remaining original sub-tiers and then lists proposed extensions up to 10.0.

### 9.3 Recovering the history

The Codex environment could not write to GitHub, and only 31 of the first 80 source archives (0.1 to 8.0) were kept. From 8.1 onward every release archive was kept, together with a verification note giving its test count, Git tree identifier and checksums. The 49 missing releases were recovered afterwards by rebuilding each tree from later archives and comparing its Git tree identifier with the one recorded when the release was made:

| Source | Releases | Meaning |
|---|---|---|
| **Original archive** | 44 (31 up to 8.0, and 8.1 to 9.3) | The archive produced when the release was made |
| **Reconstructed** | 45 | Rebuilt from later archives; the tree identifier matches the recorded original |
| **Unverified candidate** | 4 (2.7, 2.8, 2.9, 5.2) | Rebuilt and passing its tests, but the tree does not match the record (or no record survives) |

A reconstructed tree is the same files as the original release. It is not the original commit: no original timestamps or commit metadata were recovered for those releases.

### 9.4 Releases

Tests is the size of the suite at that release; every release passes its own suite. Tier is the sub-tier of the original plan; "extension" marks work proposed during development.

| Release | What it added | Tier | Tests | Source |
|---|---|---|---|---|
| [0.1](protocol_docs/MVP-0.1.md) | Raw TCP sockets | 1.1 | 11 | Original archive |
| [0.2](protocol_docs/MVP-0.2.md) | Custom framing protocol | 1.2 | 23 | Original archive |
| [0.3](protocol_docs/MVP-0.3.md) | Byte stuffing and resynchronisation | 1.3 | 34 | Original archive |
| [0.4](protocol_docs/MVP-0.4.md) | Simulated MAC addresses | 1.4 | 48 | Original archive |
| [0.5](protocol_docs/MVP-0.5.md) | CRC and error detection | 1.5 | 60 | Original archive |
| [0.6](protocol_docs/MVP-0.6.md) | IPv4 header construction | 2.1 | 68 | Reconstructed |
| [0.7](protocol_docs/MVP-0.7.md) | IPv4 routing and TTL | 2.2 | 78 | Reconstructed |
| [0.8](protocol_docs/MVP-0.8.md) | IPv4 fragmentation and reassembly | 2.3 | 90 | Reconstructed |
| [0.9](protocol_docs/MVP-0.9.md) | Dynamic IPv4 NAT | 2.4 | 103 | Reconstructed |
| [1.0](protocol_docs/MVP-1.0.md) | ICMP and diagnostics | 2.5 | 114 | Original archive |
| [1.1](protocol_docs/MVP-1.1.md) | UDP simulation | 3.1 | 127 | Original archive |
| [1.2](protocol_docs/MVP-1.2.md) | TCP handshake and termination | 3.2 | 136 | Reconstructed |
| [1.3](protocol_docs/MVP-1.3.md) | TCP sequence and ACK numbers | 3.3 | 150 | Original archive |
| [1.4](protocol_docs/MVP-1.4.md) | Congestion control | 3.4 | 156 | Reconstructed |
| [1.5](protocol_docs/MVP-1.5.md) | TCP flow control | 3.5 | 162 | Original archive |
| [1.6](protocol_docs/MVP-1.6.md) | Session management | 4.1 | 176 | Original archive |
| [1.7](protocol_docs/MVP-1.7.md) | Authentication and resumption | 4.2 | 181 | Reconstructed |
| [1.8](protocol_docs/MVP-1.8.md) | Stateful dialogues | 4.3 | 188 | Reconstructed |
| [1.9](protocol_docs/MVP-1.9.md) | Encoding and Decoding | 5.1 | 195 | Reconstructed |
| [2.0](protocol_docs/MVP-2.0.md) | Compression | 5.2 | 203 | Reconstructed |
| [2.1](protocol_docs/MVP-2.1.md) | Encryption (educational) | 5.3 | 211 | Reconstructed |
| [2.2](protocol_docs/MVP-2.2.md) | Data Format Translation | 5.4 | 217 | Reconstructed |
| [2.3](protocol_docs/MVP-2.3.md) | File Transfer | 6.1 | 225 | Reconstructed |
| [2.4](protocol_docs/MVP-2.4.md) | REST-like service | 6.2 | 232 | Reconstructed |
| [2.5](protocol_docs/MVP-2.5.md) | Chat system | 6.3 | 240 | Reconstructed |
| [2.6](protocol_docs/MVP-2.6.md) | Authentication system | 6.4 | 246 | Reconstructed |
| [2.7](protocol_docs/MVP-2.7.md) | Concurrency | 7.1 | 251 | Unverified candidate |
| [2.8](protocol_docs/MVP-2.8.md) | Logging and Metrics | 7.2 | 254 | Unverified candidate |
| [2.9](protocol_docs/MVP-2.9.md) | Configuration and daemonization | 7.3 | 256 | Unverified candidate |
| [3.0](protocol_docs/MVP-3.0.md) | CLI admin console | 7.4 | 258 | Reconstructed |
| [3.1](protocol_docs/MVP-3.1.md) | Deployment scripts | 7.5 | 260 | Reconstructed |
| [3.2](protocol_docs/MVP-3.2.md) | Pure ALOHA | 8.1 | 264 | Reconstructed |
| [3.3](protocol_docs/MVP-3.3.md) | Slotted ALOHA | 8.2 | 268 | Reconstructed |
| [3.4](protocol_docs/MVP-3.4.md) | CSMA | 8.3 | 272 | Reconstructed |
| [3.5](protocol_docs/MVP-3.5.md) | CSMA/CD | 8.4 | 276 | Reconstructed |
| [3.6](protocol_docs/MVP-3.6.md) | P-Persistent CSMA | 8.5 | 280 | Reconstructed |
| [3.7](protocol_docs/MVP-3.7.md) | Jitter and random backoff | 8.6 | 284 | Reconstructed |
| [3.8](protocol_docs/MVP-3.8.md) | Load Balancing Simulation | 9.1 | 288 | Reconstructed |
| [3.9](protocol_docs/MVP-3.9.md) | Heartbeat and Health Check | 9.2 | 292 | Reconstructed |
| [4.0](protocol_docs/MVP-4.0.md) | Checkpointing and Recovery | 9.3 | 296 | Reconstructed |
| [4.1](protocol_docs/MVP-4.1.md) | Fault Injection | 9.4 | 300 | Reconstructed |
| [4.2](protocol_docs/MVP-4.2.md) | Predictive Load Adjustment | 9.5 | 304 | Reconstructed |
| [4.3](protocol_docs/MVP-4.3.md) | Server Replication | 9.6 | 308 | Reconstructed |
| [4.4](protocol_docs/MVP-4.4.md) | Custom Protocol Builder | 10.1 | 312 | Reconstructed |
| [4.5](protocol_docs/MVP-4.5.md) | PurePyStream | 10.2 | 318 | Reconstructed |
| [4.6](protocol_docs/MVP-4.6.md) | PurePyControl | 10.3 | 324 | Reconstructed |
| [4.7](protocol_docs/MVP-4.7.md) | PurePyDatagram (PPD) | 10.4 | 331 | Original archive |
| [4.8](protocol_docs/MVP-4.8.md) | PurePyWeb (PPW) | 10.5 | 339 | Reconstructed |
| [4.9](protocol_docs/MVP-4.9.md) | Anomaly detection | 10.6 | 346 | Reconstructed |
| [5.0](protocol_docs/MVP-5.0.md) | Energy simulation and QoS | 10.7 | 353 | Original archive |
| [5.1](protocol_docs/MVP-5.1.md) | Wireshark-compatible packet export | 11.1 | 361 | Original archive |
| [5.2](protocol_docs/MVP-5.2.md) | Protocol fuzzer | 11.2 | 369 | Unverified candidate |
| [5.3](protocol_docs/MVP-5.3.md) | Record and replay | 11.3 | 377 | Original archive |
| [5.4](protocol_docs/MVP-5.4.md) | CLI Visual Analyzer | 11.4 | 386 | Original archive |
| [5.5](protocol_docs/MVP-5.5.md) | DHT and peer discovery | 12.1 | 395 | Original archive |
| [5.6](protocol_docs/MVP-5.6.md) | Consensus simulation | 12.2 | 403 | Original archive |
| [5.7](protocol_docs/MVP-5.7.md) | Dynamic role election | 12.3 | 413 | Original archive |
| [5.8](protocol_docs/MVP-5.8.md) | MDNS / service discovery | 12.4 | 423 | Reconstructed |
| [5.9](protocol_docs/MVP-5.9.md) | AI-less routing optimization | 12.5 | 431 | Reconstructed |
| [6.0](protocol_docs/MVP-6.0.md) | Discrete-event simulation | extension | 440 | Reconstructed |
| [6.1](protocol_docs/MVP-6.1.md) | Topology and links | extension | 448 | Reconstructed |
| [6.2](protocol_docs/MVP-6.2.md) | Ethernet wire frames | extension | 456 | Reconstructed |
| [6.3](protocol_docs/MVP-6.3.md) | Learning switch | extension | 465 | Reconstructed |
| [6.4](protocol_docs/MVP-6.4.md) | ARP | extension | 473 | Reconstructed |
| [6.5](protocol_docs/MVP-6.5.md) | IPv6 base header | extension | 481 | Reconstructed |
| [6.6](protocol_docs/MVP-6.6.md) | IPv6 neighbor discovery | extension | 489 | Reconstructed |
| [6.7](protocol_docs/MVP-6.7.md) | IPv6 UDP | extension | 497 | Reconstructed |
| [6.8](protocol_docs/MVP-6.8.md) | Path MTU discovery | extension | 505 | Original archive |
| [6.9](protocol_docs/MVP-6.9.md) | Dynamic link-state routing | extension | 514 | Original archive |
| [7.0](protocol_docs/MVP-7.0.md) | Integrated network stack | extension | 525 | Original archive |
| [7.1](protocol_docs/MVP-7.1.md) | Stream retransmission timers | extension | 533 | Original archive |
| [7.2](protocol_docs/MVP-7.2.md) | Selective ACK ranges | extension | 543 | Original archive |
| [7.3](protocol_docs/MVP-7.3.md) | Sequence rollover | extension | 547 | Original archive |
| [7.4](protocol_docs/MVP-7.4.md) | Receiver flow control | extension | 557 | Original archive |
| [7.5](protocol_docs/MVP-7.5.md) | Congestion and pacing | extension | 567 | Original archive |
| [7.6](protocol_docs/MVP-7.6.md) | UDP socket adapter | extension | 572 | Original archive |
| [7.7](protocol_docs/MVP-7.7.md) | Stream negotiation | extension | 578 | Original archive |
| [7.8](protocol_docs/MVP-7.8.md) | Transport authentication | extension | 585 | Original archive |
| [7.9](protocol_docs/MVP-7.9.md) | Replay protection | extension | 591 | Original archive |
| [8.0](protocol_docs/MVP-8.0.md) | Secure transport boundary | extension | 598 | Original archive |
| [8.1](protocol_docs/MVP-8.1.md) | Credential lifecycle | extension | 608 | Original archive |
| [8.2](protocol_docs/MVP-8.2.md) | Scoped authorization | extension | 619 | Original archive |
| [8.3](protocol_docs/MVP-8.3.md) | Bounded parsers | extension | 628 | Original archive |
| [8.4](protocol_docs/MVP-8.4.md) | Byte-fair QoS | extension | 637 | Original archive |
| [8.5](protocol_docs/MVP-8.5.md) | Active queue management | extension | 647 | Original archive |
| [8.6](protocol_docs/MVP-8.6.md) | Energy calibration | extension | 651 | Original archive |
| [8.7](protocol_docs/MVP-8.7.md) | Broker durability | extension | 658 | Original archive |
| [8.8](protocol_docs/MVP-8.8.md) | Retrying control requests | extension | 668 | Original archive |
| [8.9](protocol_docs/MVP-8.9.md) | Replicated worker queues | extension | 677 | Original archive |
| [9.0](protocol_docs/MVP-9.0.md) | Distributed fault scenarios | extension | 687 | Original archive |
| [9.1](protocol_docs/MVP-9.1.md) | Structured tracing | extension | 697 | Original archive |
| [9.2](protocol_docs/MVP-9.2.md) | Metrics aggregation | extension | 707 | Original archive |
| [9.3](protocol_docs/MVP-9.3.md) | Paired scheduler benchmarks | extension | 717 | Original archive |

### 9.5 This repository

This repository replays the release packages as ordered Git history, with a `vX.Y` tag for each release it holds and release-series branches (`mvp-0.x/…` to `mvp-9.x/…`) merged into `main`. Commit dates come from the archives where an original archive exists. The final tree is byte-for-byte the MVP 9.3 archive, plus this README, the licence, `.gitignore`, the preserved tier plan and one workflow that tags release commits.

---

## 10. Verification status

Checked on Linux with Python 3.13 on 17 December 2026:

- **Current tree:** all 717 tests pass.
- **Every release:** each of the 93 release trees, 0.1 to 9.3, passes its own test suite when run in isolation (11 tests at 0.1, 717 at 9.3).
- **No regressions in shape:** each release only adds or changes files relative to the one before; none removes a file.
- **Final tree:** identical to the original MVP 9.3 archive.
- **Tree identifiers:** the trees of 5.0, 7.7, 7.8 and 7.9 match the identifiers written into later release documents. The 45 reconstructed trees match the identifiers in the recovery notes. The trees of 8.1 and 9.3, and the archive checksums of 8.0, 8.1 and 9.3, match Codex's verification notes.
- **Demonstrations:** the echo client and server and the module demonstrations listed in section 8 were run by hand.

**Not verified:**

- Any Python version other than 3.13, including the stated 3.9 target.
- macOS and Windows.
- The systemd unit, `manage.sh` and logrotate configuration on a real host.
- The four unverified candidate releases against their originals.
- The original records that the reconstructed trees were compared with; they come from the Codex session history and were not independently re-derived.
- Interoperability of any wire format with real implementations or analysers, beyond the project's own golden vectors.
- Performance of anything. The benchmark harness compares policies on simulated ticks; it says nothing about wall-clock speed.
- Security of anything: there has been no fuzzing campaign beyond the built-in seeded fuzzer and no external review.

---

## 11. Roadmap to 10.0

MVP 9.4 is the next release. These are proposed extensions, from [`protocol_docs/ROADMAP-5.1-to-10.0.md`](protocol_docs/ROADMAP-5.1-to-10.0.md):

| Release | Scope | Acceptance target |
|---|---|---|
| 9.4 | anomaly detector robustness | Warm-up controls, drift handling and false-positive experiments |
| 9.5 | feedback load controller | Cooldown, hysteresis and safe backlog migration |
| 9.6 | interoperability vectors | Independent wire fixtures and optional external analyzer checks |
| 9.7 | state-machine property tests | Seeded invariants for transport, broker and consensus |
| 9.8 | package and configuration validation | Reproducible packaging and compatibility checks |
| 9.9 | end-to-end deployment demo | Local multi-node demonstration, diagnostics and failure recovery |
| 10.0 | release validation | Integration matrix, reproducible release, documented scope and final verification |

---

## 12. Further reading

- [Original twelve-tier plan](protocol_docs/ORIGINAL_TIER_PLAN.md) and the [roadmap from 5.1 to 10.0](protocol_docs/ROADMAP-5.1-to-10.0.md)
- Link layer: [frames and CRC](protocol_docs/MVP-0.5.md) · [byte stuffing](protocol_docs/MVP-0.3.md)
- Network: [IPv4](protocol_docs/MVP-0.6.md) · [fragmentation](protocol_docs/MVP-0.8.md) · [NAT](protocol_docs/MVP-0.9.md) · [ICMP](protocol_docs/MVP-1.0.md)
- Transport: [UDP](protocol_docs/MVP-1.1.md) · [TCP sequencing](protocol_docs/MVP-1.3.md) · [congestion control](protocol_docs/MVP-1.4.md) · [flow control](protocol_docs/MVP-1.5.md)
- Security grades: [educational XOR](protocol_docs/MVP-2.1.md) · [transport authentication](protocol_docs/MVP-7.8.md) · [replay protection](protocol_docs/MVP-7.9.md) · [TLS boundary](protocol_docs/MVP-8.0.md)
- Custom protocols: [envelope builder](protocol_docs/MVP-4.4.md) · [PurePyStream](protocol_docs/MVP-4.5.md) · [PurePyControl](protocol_docs/MVP-4.6.md) · [PurePyDatagram](protocol_docs/MVP-4.7.md) · [PurePyWeb](protocol_docs/MVP-4.8.md)
- Distributed systems: [DHT](protocol_docs/MVP-5.5.md) · [consensus](protocol_docs/MVP-5.6.md) · [role election](protocol_docs/MVP-5.7.md)
- Simulated network: [discrete-event simulation](protocol_docs/MVP-6.0.md) · [Ethernet](protocol_docs/MVP-6.2.md) · [ARP](protocol_docs/MVP-6.4.md) · [integrated stack](protocol_docs/MVP-7.0.md)
- Hardening: [credential lifecycle](protocol_docs/MVP-8.1.md) · [scoped authorisation](protocol_docs/MVP-8.2.md) · [parser budgets](protocol_docs/MVP-8.3.md) · [byte-fair QoS](protocol_docs/MVP-8.4.md) · [replicated queues](protocol_docs/MVP-8.9.md)
- Failure and measurement: [fault scenarios](protocol_docs/MVP-9.0.md) · [tracing](protocol_docs/MVP-9.1.md) · [metrics](protocol_docs/MVP-9.2.md) · [benchmarks](protocol_docs/MVP-9.3.md)

---

## 13. License

MIT. See [`LICENSE`](LICENSE).
