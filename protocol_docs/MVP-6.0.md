# MVP 6.0 — discrete-event simulation (proposed extension)

A scratch-built binary min-heap orders callbacks by integer tick and monotonic
insertion sequence. Equal-time events execute FIFO, including newly scheduled
zero-delay events. `schedule(delay, callback, *args)` returns a simulation-local
integer token; `cancel(token)` lazily invalidates pending events. `run(until=None,
max_events=100000)` processes an inclusive horizon, with a callback budget to
bound zero-delay loops. If due work remains at budget exhaustion the clock stays
at the last executed tick. Otherwise an explicit horizon advances the clock.
Callback exceptions propagate and consume that event; later work remains pending.
Recursive runs and backward time are rejected. No wall-clock or external imports
are needed by the engine. Scheduling and popping are O(log n); cancellation is
O(1), with cancelled entries retained until they reach the heap root.

The CLI (`python simulation.py`) and regression test integrate the existing role
election coordinator through scheduled logical ticks and failure events. Other
legacy clocks are unchanged. This is single-threaded, not a real-time scheduler;
callback runtime and queue memory are not bounded, and tokens are local to each
simulation. Topology and link transmission are reserved for 6.1.
