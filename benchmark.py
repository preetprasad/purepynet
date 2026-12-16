"""Paired, deterministic packet scheduling experiments. No wall clock inputs."""
import argparse
import hashlib
import json
from itertools import chain
from statistics import mean

from active_queue import ActiveQueueLink
from random_backoff import RandomBackoff
from simulation_metrics import Metrics

PROFILES = ('light', 'burst', 'saturated')
POLICIES = (('equal', (1, 1, 1)), ('weighted', (4, 2, 1)))
SIZES = (64, 256, 512, 1024)
LINK = dict(rate=512, burst=1024, capacity=32, mark_threshold=24, quantum=256)


def workload(seed, ticks, profile):
    """Immutable batches. Each packet is (priority, byte length, ECN capability)."""
    if profile not in PROFILES or type(ticks) is not int or not 1 <= ticks <= 10000:
        raise ValueError('invalid profile or tick count')
    rng = RandomBackoff(seed)
    draw = rng._below
    batches = []
    for tick in range(ticks):
        if profile == 'light':
            count = draw(2)
        elif profile == 'burst':
            count = 4 if tick % 32 < 8 else 0
        else:
            count = 2
        batches.append(tuple((draw(3), SIZES[draw(len(SIZES))], bool(draw(2)))
                             for _ in range(count)))
    return tuple(batches)


def encode(report):
    return json.dumps(report, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _run(batches, weights):
    link = ActiveQueueLink(weights=weights, **LINK)
    metrics = Metrics([1, 2, 4, 8, 16, 32, 64, 128, 256])
    offered = [0]*3
    delivered = [0]*3
    byte_counts = [0]*3

    def step():
        packet = link.step_delivery()
        if packet is not None:
            metrics.complete(packet.sojourn_ticks)
            delivered[packet.priority] += 1
            byte_counts[packet.priority] += len(packet.payload)

    for batch in batches:
        for p, size, ecn in batch:
            offered[p] += 1
            metrics.count('attempts')
            link.enqueue(bytes(size), p, ecn_capable=ecn)
        step()

    window = dict(packets=delivered.copy(), bytes=byte_counts.copy(),
                  bytes_per_tick=sum(byte_counts)/len(batches))
    # No new arrivals during drain. Even a maximum packet needs at most two ticks.
    for _ in range(2 * LINK['capacity']):
        if not any(link.stats()['queued']):
            break
        step()
    stats = link.stats()
    metrics.advance(link.ticks)
    classes = []
    for p in range(3):
        early, tail = stats['early_drops'][p], stats['tail_drops'][p]
        if offered[p] != delivered[p] + early + tail:
            raise RuntimeError('packet accounting mismatch')
        classes.append(dict(priority=p, offered=offered[p], delivered=delivered[p],
                            early_drops=early, tail_drops=tail,
                            marks=stats['delivered_marks'][p],
                            mean_ticks=stats['sojourn_mean'][p]))
    if sum(byte_counts) != link.sent_bytes or any(stats['queued']):
        raise RuntimeError('incomplete drain or byte accounting mismatch')
    return dict(window=window, classes=classes, drops=link.dropped,
                delivered_bytes=link.sent_bytes, drain_ticks=link.ticks-len(batches),
                metrics=metrics.snapshot())


def compare(seed, ticks, profile):
    batches = workload(seed, ticks, profile)
    runs = {name: _run(batches, weights) for name, weights in POLICIES}
    base, candidate = runs['equal'], runs['weighted']
    delta = {field: candidate[field] - base[field] for field in ('drops', 'delivered_bytes')}
    delta['window_bytes_per_tick'] = (candidate['window']['bytes_per_tick']
                                      - base['window']['bytes_per_tick'])
    return dict(seed=seed, profile=profile, ticks=ticks,
                workload_sha256=hashlib.sha256(encode(batches).encode()).hexdigest(),
                offered_bytes=sum(size for _, size, _ in chain.from_iterable(batches)),
                runs=runs, weighted_minus_equal=delta)


def benchmark(seeds=(1, 42, 2026), ticks=512, profiles=PROFILES):
    if (not isinstance(seeds, (tuple, list)) or not 1 <= len(seeds) <= 16
            or any(type(s) is not int or not 0 < s < 2**32 for s in seeds)
            or len(set(seeds)) != len(seeds)):
        raise ValueError('supply 1..16 distinct nonzero uint32 seeds')
    if (not isinstance(profiles, (tuple, list)) or not 1 <= len(profiles) <= 3
            or any(p not in PROFILES for p in profiles) or len(set(profiles)) != len(profiles)):
        raise ValueError('expected distinct supported profiles')
    cases = [compare(s, ticks, p) for p in profiles for s in seeds]
    summary = {}
    for p in profiles:
        values = [c['weighted_minus_equal'] for c in cases if c['profile'] == p]
        summary[p] = {}
        for field in values[0]:
            samples = [v[field] for v in values]
            summary[p][field] = dict(min=min(samples), mean=mean(samples), max=max(samples))
    return dict(version=1, generator='xorshift32-v1', link=LINK.copy(),
                policies={k: list(v) for k, v in POLICIES}, cases=cases,
                weighted_minus_equal_summary=summary)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seeds', nargs='+', type=int, default=[1, 42, 2026])
    parser.add_argument('--ticks', type=int, default=512)
    parser.add_argument('--profiles', nargs='+', choices=PROFILES, default=PROFILES)
    args = parser.parse_args()
    try:
        print(encode(benchmark(args.seeds, args.ticks, args.profiles)))
    except ValueError as error:
        parser.error(str(error))
