# MVP 0.8 — IPv4 fragmentation and reassembly

Fixed 20-byte headers now support DF, MF and 13-bit offsets in eight-byte units. The reserved flag is rejected. `fragment(packet, mtu)` supports MTUs 68–65535, aligns nonfinal payloads and preserves identification and existing offsets when refragmenting. DF packets requiring fragmentation raise ValueError.

`Reassembler.push(raw)` validates each header and groups fragments by source, destination, protocol and identification. It returns None until contiguous coverage reaches the final fragment. Exact duplicates are ignored; overlaps and conflicting final boundaries discard the pending datagram. Pending state is limited to 64 datagrams by default and expires 30 seconds after first arrival, on push or explicit expire(). The first fragment supplies the reconstructed header. The caller must allocate distinct IDs for concurrent datagrams with the same endpoints and protocol. No background timer or replay cache is provided.

The IPv4 echo server reassembles incoming fragments before replying. The client still sends unfragmented requests and expects unfragmented replies. Routing preserves fragment fields; automatic egress MTU enforcement is not implemented. No raw sockets or external dependencies.

Demo: `python fragmentation.py --mtu 68 --size 200`.
