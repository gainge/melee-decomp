#!/usr/bin/env python3
"""Replay the registered runs from fixed starts and hold each to its claimed result.

The runs under research/target-test/runs/ carry their inputs and what they came to, most
of them matched in Dolphin through completion. Replaying them needs a build and the game's
assets, no capture: it is the check of a new host's build, compiler or port that anyone
can make.

A fixed start has a seed of its own (fixed_start.py), not the one the run was found with,
so a run that turns on a random draw can come out differently on a perfect build. Those
few are listed in coverage/run-seeds.json with a seed that gives them the draws they need,
found by trying seeds here: it is not the seed of their capture. Every run must reach its claim.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache, partial
import json
import os
from pathlib import Path
import sys
import time

from definitions import resolve_setup
import route as R

RUNS = R.ROOT / 'research/target-test/runs'
SEEDS = Path(__file__).resolve().parent / 'coverage/run-seeds.json'
FIELDS = ('stop_reason', 'scene_ticks', 'match_frames', 'outcome', 'remaining_targets')


def start_of(run, seeds):
    """The fixed start with the run's pairing and rules, which its origin's name states, and its seed
    where the capture set one or the run is listed with one."""
    words = run['route']['origin'].split('-')
    options = [] if 'rng' in words else ['plain']
    options += [mode for mode in R.fixed_start.SWITCHES if mode in words]
    if 'seed' in words:
        options.append('seed=0x' + words[words.index('seed') + 1])
    elif run['name'] in seeds:
        options.append('seed=' + seeds[run['name']])
    return R.open_start(':'.join([f"{run['fighter']}@{run['course']}", *options]))


def soonest(start):
    """The route of the soonest registered run that plays from a fixed start, or None."""
    seeds, best = json.loads(SEEDS.read_text())['seeds'], None
    fighter, course = (item.name for item in resolve_setup(start.setup))
    for path in sorted((RUNS / fighter / course).glob('*.json')):
        run = json.loads(path.read_text())
        if start_of(run, seeds).id == start.id and (best is None or run['claimed']['scene_ticks'] < best['claimed']['scene_ticks']):
            best = run
    return best and R.Route(start.id, [R.Pad.from_hex(text) for text in best['route']['pads']])


@lru_cache(maxsize=1)
def _starts():
    """{route's hash or its origin's id: fixed start's id} of the registered runs."""
    seeds, starts = json.loads(SEEDS.read_text())['seeds'], {}
    for path in sorted(RUNS.glob('*/*/*.json')):
        run = json.loads(path.read_text())
        start = start_of(run, seeds).id
        starts[run['route_sha256']] = start
        # A run's own seed serves it alone; the origin's others start as their pairing does.
        if run['name'] not in seeds:
            starts.setdefault(run['route']['origin'], start)
    return starts


def stand_in(route):
    """The fixed start to play a route from where its captured origin is not on this host, or None
    when no registered run says what the origin was."""
    start = _starts().get(route.sha256()) or _starts().get(route.origin_id)
    return start and R.open_start(start)


def replay(path, executable, asset_root, seeds):
    """(the run's name, its claim, what it came to here), the last a dict of FIELDS or {'error'}."""
    run = json.loads(Path(path).read_text())
    claim = {name: run['claimed'].get(name) for name in FIELDS}
    start = start_of(run, seeds)
    try:
        with R.RouteSession(executable, asset_root, start) as session:
            result = session.run(R.Route(start.id, [R.Pad.from_hex(text) for text in run['route']['pads']]), full=False)
    except R.RouteExecutionError as error:
        lines = error.stderr.decode(errors='replace').strip().splitlines()
        return run['name'], claim, {'error': lines[-1] if lines else f'exit {error.returncode}'}
    return run['name'], claim, dict(stop_reason=result.stop_reason, scene_ticks=result.ticks, match_frames=result.match_frames,
                                    outcome=result.outcome, remaining_targets=result.remaining_targets)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=R.ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--report', type=Path)
    parser.add_argument('--match', default='', help='only runs whose path holds this text')
    parser.add_argument('--jobs', type=int, default=os.cpu_count() or 1)
    args = parser.parse_args()
    if not args.asset_root.is_dir():
        print(f'skip: no assets at {args.asset_root}')
        return 0
    paths = [path for path in sorted(RUNS.glob('*/*/*.json')) if args.match in str(path)]
    seeds = json.loads(SEEDS.read_text())['seeds']
    if not paths:
        parser.error(f'no run matches {args.match!r}')
    started = time.monotonic()
    with ProcessPoolExecutor(args.jobs) as pool:
        rows = list(pool.map(partial(replay, executable=args.executable, asset_root=args.asset_root, seeds=seeds), paths))
    wrong = {name: dict(claim=claim, here=here) for name, claim, here in rows if here != claim}
    report = dict(schema='btt.replayed-runs.v1', executable=str(args.executable), runs=len(rows),
                  reached_claim=len(rows) - len(wrong),
                  ticks=sum(here.get('scene_ticks', 0) for _, _, here in rows), wrong=wrong)
    if args.report:
        args.report.write_text(json.dumps(report, indent=1) + '\n')
    for name, row in wrong.items():
        print(f"{name}\n  claimed {row['claim']}\n  here    {row['here']}")
    print(f"{report['reached_claim']} of {len(rows)} runs reach their claims, "
          f"{report['ticks']} ticks ({time.monotonic() - started:.1f}s)")
    return 1 if wrong else 0


if __name__ == '__main__':
    sys.exit(main())
