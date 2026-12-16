# MVP 8.8 — Retrying control requests

Pass retry_capacity=64 to ControlServer or ScopedControlServer to retain
the last 64 successful request and response pairs per session. The default
of zero preserves strict replay rejection. Valid capacities are integers
from 0 to 1024. No wire format change is required.

    server = ControlServer(codec, retry_capacity=64)
    request = codec.encode(1, 0, {"command": "status"})
    original = server.handle(request)
    assert server.handle(request) == original

Resend the exact authenticated bytes after a lost reply. A retry returns
the original snapshot, which may now be stale. Use a higher sequence for
fresh status. A different request at an old sequence, a skipped sequence
below the high-water mark, or an evicted entry raises PermissionError.
FIFO eviction counts successful commands. Hits do not extend retention.
The per-server lock serializes authentication, execution and cache updates.
Use one server per session and serialize external policy and key updates
with handling. Scoped requests recheck current grants and credentials on
every call. Denied scoped sequences stay consumed. Base validation failures
retain the original behavior and allow correction at the same sequence.

## Crash and recovery

The cache and high-water mark are volatile. Always provision a fresh unique
session ID on restart. Reusing a session could execute an old request again.
If a crash interrupts a write before its response arrives, the outcome is
unknown. Inspect the affected state before deciding whether to issue another
write. There is no cross-process deduplication or durable exactly-once guarantee.
