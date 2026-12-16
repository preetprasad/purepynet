"""Deterministic fault matrix for the MVP 8.9 queue. Run directly for JSON."""
from itertools import product
import json

from replicated_queue import ReplicatedQueue, Unconfirmed
from simulation import Simulation
from simulation_metrics import measure_case


CUTS = {'connected': (), 'partial': (2,), 'isolated': (1, 2)}
RESTARTS = ('none', 'leader', 'follower')
DELIVERIES = ('normal', 'lost_request', 'lost_reply', 'late_request', 'late_reply')


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def scenario(topology, restart, delivery, *, trace=None, metrics=False):
    """Try one destructive take, change leaders and retry the same request."""
    if topology not in CUTS or restart not in RESTARTS or delivery not in DELIVERIES:
        raise ValueError('unknown scenario')
    if type(metrics) is not bool:
        raise ValueError("metrics must be boolean")
    sent_at = 2
    q = ReplicatedQueue(trace=trace)
    c = q.cluster
    clock = Simulation()
    events = []
    key = b't' * 16
    first = ('alice', b'first')
    require(c.elect(0), 'initial election failed')
    q.submit(0, b'a'*16, *first)
    q.submit(0, b'b'*16, 'bob', b'second')

    def stamp():
        if trace is not None:
            trace.at(clock.now)

    def record(event):
        stamp()
        if trace is not None:
            related = event in ('request_dropped', 'reply_dropped', 'original_reply',
                                'retry_confirmed', 'unconfirmed', 'stale_destination')
            trace.emit('client' if related else 'scenario', event, key if related else None)
        events.append((clock.now, event))

    def links(heal):
        for peer in CUTS[topology]:
            c.set_link(0, peer, heal)
        record('heal' if heal else topology)

    def reply(result):
        require(result == first, 'inconsistent response')
        record('original_reply')

    def attempt():
        stamp()
        if delivery == 'lost_request':
            record('request_dropped')
            return
        try:
            result = q.take(0, key, 0)
        except ValueError:
            if delivery != 'late_request' or c.nodes[0].role == 'leader':
                raise
            record('stale_destination')
            return
        except Unconfirmed:
            require(topology == 'isolated', 'unexpected loss of quorum')
            record('unconfirmed')
            return
        require(topology != 'isolated', 'minority acknowledged a take')
        if delivery == 'lost_reply':
            record('reply_dropped')
        elif delivery == 'late_reply':
            clock.schedule(8, reply, result)
        else:
            reply(result)

    def check_visibility():
        committed = topology != 'isolated' and delivery not in ('late_request', 'lost_request')
        for member in range(3):
            visible = committed and member not in CUTS[topology]
            expected = (3, (1,)) if visible else (2, (2,))
            require(q.pending(member) == expected, 'incorrect pre-election visibility')
        record('visibility_checked')

    def failover():
        stamp()
        require(c.elect(1), 'replacement election failed')
        require(q.take(1, key, 0) == first, 'retry lost original result')
        record('retry_confirmed')

    def recover():
        stamp()
        if restart == 'leader':
            q.restart(0)
        q.sync(1)
        record('synchronized')

    clock.schedule(1, links, False)
    clock.schedule(sent_at + 8 if delivery == 'late_request' else sent_at, attempt)
    clock.schedule(3, check_visibility)
    if restart != 'none':
        member = 0 if restart == 'leader' else 2
        clock.schedule(4, c.set_online, member, False)
        clock.schedule(4, record, restart + '_stopped')
        if member == 2:
            clock.schedule(5, q.restart, member)
    clock.schedule(6, failover)
    clock.schedule(7, links, True)
    clock.schedule(8, recover)
    clock.run()
    stamp()

    require(q.take(1, b'c'*16, 0) == ('bob', b'second'), 'FIFO or duplicate error')
    require(q.take(1, b'd'*16, 0) is None, 'unexpected remaining work')
    for member in range(3):
        require(c.committed(member) == c.committed(1), 'replica log divergence')
        require(q.pending(member) == (5, (0,)), 'replica state divergence')
    record('drained')
    report = dict(topology=topology, restart=restart, delivery=delivery, events=events)
    if metrics:
        report['metrics'] = measure_case(events, sent_at).snapshot()
    return report


def matrix():
    return [scenario(*case) for case in product(CUTS, RESTARTS, DELIVERIES)]


if __name__ == '__main__':
    cases = matrix()
    print(json.dumps({'passed': len(cases), 'cases': cases}, sort_keys=True))
