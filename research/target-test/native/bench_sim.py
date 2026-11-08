#!/usr/bin/env python3
"""Throughput of the simulation wrapper (sim.py) on this host: tick-level
decisions per second by worker count and ticks per action, with and without
observations; movement-option programs per second (the fork-only run the search
uses, and the fork-then-advance an episode pays); resets per second; and the
resident memory of a snapshot process. Results depend on the host: record it
with the numbers. The native vectorised step is only worth building if the
decision rate at k=6 with every worker and observations on is below
DECISION_FLOOR, or if observing costs more than half the wall time."""
import argparse
import json
import os
from pathlib import Path
import random
import statistics
from time import perf_counter

from bench_route import physical_cores, rss_kb
import route as R
from dtm_intake import ROOT
from navigation import Maneuver
from puzzles import find_origin
import sim as S

DECISION_FLOOR = 5000


def timed(calls):
    """Seconds per call, in order."""
    out = []
    for call in calls:
        start = perf_counter()
        call()
        out.append(perf_counter() - start)
    return out


def tick_level(world, start, workers, k, steps, observe, rng):
    goals = [S.Goal.target(0)] * workers
    with S.SimBatch(world, [start] * workers, goals, k=k, observe=observe) as batch:
        batch.step_all([0] * workers)      # warm-up
        seconds = []
        for _ in range(steps):
            actions = [rng.randrange(world.actions.size) for _ in batch.sims]
            seconds.extend(timed([lambda: batch.step_all(actions)]))
            for sim in batch.sims:
                if sim.done:
                    sim.reset()
        total = sum(seconds)
        return {'workers': workers, 'k': k, 'observe': observe, 'steps': steps,
                'decisions_per_second': round(workers * steps / total, 1),
                'ticks_per_second': round(workers * steps * k / total, 1),
                'ms_per_batch_median': round(1000 * statistics.median(seconds), 3),
                'ms_per_batch_p95': round(1000 * sorted(seconds)[int(0.95 * (len(seconds) - 1))], 3)}


def option_level(world, start, workers, rounds, rng):
    origin = world.origin
    with S.SimBatch(world, [start] * workers, observe=False) as batch:
        fork_only, advance, ticks = [], [], 0
        for _ in range(rounds):
            programs = [Maneuver.sample(sim.state, 1, rng).program(origin, sim.state, 120) for sim in batch.sims]
            fork_only.extend(timed([lambda: list(batch.pool.map(lambda pair: pair[0].snap.programs([pair[1]]),
                                                                 zip(batch.sims, programs)))]))
            results = None
            def run():
                nonlocal results
                results = batch.programs_all(programs)
            advance.extend(timed([run]))
            ticks += sum(len(result.pads) for _, result in results)
            for sim in batch.sims:
                if sim.done:
                    sim.reset()
        return {'workers': workers, 'rounds': rounds,
                'programs_per_second_fork_only': round(workers * rounds / sum(fork_only), 1),
                'programs_per_second_advanced': round(workers * rounds / sum(advance), 1),
                'program_ticks_per_second_advanced': round(ticks / sum(advance), 1)}


def resets(world, start, workers, count):
    with S.SimBatch(world, [start] * workers, observe=False) as batch:
        seconds = timed([batch.reset_all] * count)
        rss = [rss_kb(sim.snap.pid) for sim in batch.sims if sim.snap.pid]
        return {'workers': workers, 'resets_per_second': round(workers * count / sum(seconds), 1),
                'snapshot_rss_kb': round(statistics.mean(rss)) if rss else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--origin', default='fox-fox-search-01')
    parser.add_argument('--workers', default='1,4,8,15')
    parser.add_argument('--k', default='1,4,6,8')
    parser.add_argument('--steps', type=int, default=300)
    parser.add_argument('--rounds', type=int, default=30, help='option-level rounds per worker count')
    parser.add_argument('--seed', type=int, default=1)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    workers = [int(w) for w in args.workers.split(',')]
    ks = [int(k) for k in args.k.split(',')]
    origin = find_origin(args.origin)
    rng = random.Random(args.seed)
    report = {'schema': 'btt.sim-bench.v1', 'origin': origin.id, 'seed': args.seed,
              'host': {'physical_cores': physical_cores(), 'logical_threads': os.cpu_count()},
              'tick_level': [], 'option_level': [], 'resets': []}
    with R.RouteSession(args.build_dir / 'scene-start-probe', args.asset_root, origin) as session:
        report['executable_sha256'] = session.executable_sha256
        with S.World(session) as world:
            start = world.start((origin.neutral(),) * S.SETTLE)
            for count in workers:
                for k in ks:
                    for observe in (False, True):
                        row = tick_level(world, start, count, k, args.steps, observe, rng)
                        report['tick_level'].append(row)
                        print(json.dumps(row), flush=True)
                row = option_level(world, start, count, args.rounds, rng)
                report['option_level'].append(row)
                print(json.dumps(row), flush=True)
                row = resets(world, start, count, 10)
                report['resets'].append(row)
                print(json.dumps(row), flush=True)
            start.close()
    best = max((r for r in report['tick_level'] if r['k'] == 6 and r['observe']), key=lambda r: r['workers'], default=None)
    report['verdict'] = {'decision_floor': DECISION_FLOOR,
                         'native_step_warranted': bool(best and best['decisions_per_second'] < DECISION_FLOOR),
                         'measured': best}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=1) + '\n')
    print(json.dumps(report['verdict']))


if __name__ == '__main__':
    main()
