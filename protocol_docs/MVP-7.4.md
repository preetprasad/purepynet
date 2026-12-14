# MVP 7.4 — Receiver flow control (proposed extension)

Implements the saved roadmap's advertised capacity, zero-window handling and recovery. No runtime dependencies added. `FlowControlledStream` in `stream_flow.py` is an opt-in duplex adapter over `SelectiveStream`; existing endpoint/timer/SACK APIs keep their default behavior. Both peers must explicitly use this adapter. The simulator owns time and callbacks are synchronous.

## Credit and buffering

Capacity is 1–256 chunks, at most the local stream window. Each chunk is at most 1024 decoded bytes; the combined out-of-order buffer and ordered unread queue contain at most capacity chunks (256 KiB of retained payload at maximum capacity, excluding metadata and transient decoding allocations). Let C be the count of application-consumed chunks plus the initial absolute sequence, F the next contiguous receive sequence, and E the exclusive advertised edge `min(C + capacity, 2**64 - 1)`. Accepted new data must have absolute sequence below E and within the existing receive window. The invariant C <= F <= E holds. Out-of-order data and unread data occupy the same reserved sequence interval. ACKs acknowledge reception, not consumption; only `read(count)` releases capacity. No previously granted credit is revoked. The sender maintains the greatest valid advertised E and can only send if its next sequence is below that edge and its original send window permits it. Duplicate or reordered updates cannot shrink the edge or reopen already-used credit. No application data is silently queued on the sender: `send` raises `BufferError` when blocked; the caller retries the same data after credit or local send-window progress. `read` returns a tuple of up to count chunks. Closing cancels all timers and discards unread data.

## Wire format

Uses custom envelope layer 42, network byte order, non-nested. Data frames are unchanged (kind 0). Kind 3 window update header is 18 bytes: kind (1), existing SACK mode (1), absolute cumulative frontier (8), absolute exclusive edge (8). Payload is the existing canonical SACK range list (32-bit endpoints in mode 0, 64-bit endpoints in mode 1). Edge must be at least frontier and at most frontier + 256 and the 64-bit limit; all selective ranges must end strictly before edge. The existing SACK validator rejects ACKs claiming unsent data before timers or credit are modified. Flow-controlled peers reject legacy ACK kinds 1 and 2; no negotiation until a later milestone. Kind 4 probe is a two-byte header `04 00` and empty payload. It consumes no sequence or credit and elicits a current snapshot, never another probe. Each received data frame (including duplicates and valid out-of-credit frames) elicits a current snapshot; rejected data is not acknowledged as newly received.

## Zero-window recovery

Initially no peer capacity is assumed. `request_window()` or a blocked send starts one probe chain; a synchronous response can allow the original send to proceed. An asynchronous sender retries after running the simulator. The initial probe plus `probe_retries` additional probes are scheduled with capped exponential backoff starting from the current RTO. Positive usable credit cancels the chain. Exhausting the finite probe budget does not fail the stream; the caller may request again. This avoids an infinite simulation with a permanently stalled consumer. Data retransmission and Karn RTT sampling remain inherited; a data retransmission does not spend new credit. Window advertisements, including a lost reopening update, are recovered by probes. No actual congestion controller, pacing or socket integration is introduced.

## Example

```python
from simulation import Simulation
from stream_flow import FlowControlledStream
s = Simulation()
a = FlowControlledStream(s, b'key', lambda w: b.receive(w))
b = FlowControlledStream(s, b'key', lambda w: a.receive(w), capacity=1)
a.send(b'first')
# a.send(b'second') would raise BufferError until b.read() releases credit.
assert b.read() == (b'first',)
a.send(b'second')
assert b.read() == (b'second',)
```

Run `python stream_flow.py` and `python -m unittest discover -s tests -v`. Tests exercise loss, duplicate/reordered data and updates, full duplex, zero window, timer cancellation, malformed frames, rollover, 64-bit exhaustion, and eight deterministic random loss/reorder scenarios with a slow consumer.

## Limitations

Chunk-credit rather than TCP byte-credit. Custom educational protocol, not TCP interoperability or authentication. CRC detects accidental corruption only; inherited XOR is not secure. No session identity or epoch, so packets delayed by an entire 32-bit cycle remain ambiguous. Both peers must agree on the initial sequence; 64-bit absolute counters cannot wrap. `initial_sequence` is a simulation/test facility, not negotiated. Transmit callbacks must be non-throwing for normal operation; callback failure is not transactional. A malicious peer can forge credit/ACKs; authentication is a later roadmap milestone.
