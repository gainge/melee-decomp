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

A difference that changes no result would pass by that alone, so coverage/run-digests.json holds
what every tick of each run came to on a host whose build matches the captures themselves, as a
running hash of all the engine reports, noted every few ticks. Every run must agree with it too.
`--record` writes it anew, on such a host, after runs are registered or the engine reports
something else; a run it does not hold yet is counted and passed over.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache, partial
import hashlib
import json
import os
from pathlib import Path
import sys
import time

from course_replay import GROUP_KEYS
from definitions import resolve_setup
import route as R

RUNS = R.ROOT / 'research/target-test/runs'
SEEDS = Path(__file__).resolve().parent / 'coverage/run-seeds.json'
DIGESTS = SEEDS.with_name('run-digests.json')
EVERY, DIGEST = 10, 8       # a digest each so many ticks, of so many hex digits
TICK = b'{"' + GROUP_KEYS[0].encode() + b'"'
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


def digests(start, stdout):
    """What a run's every tick came to: the start's id, then the running hash of the output at the end of
    every EVERYth tick and of the run."""
    running, ticks, out = hashlib.sha256(), 0, []
    for line in stdout.splitlines():
        if line.startswith(TICK):
            if ticks and ticks % EVERY == 0:
                out.append(running.hexdigest()[:DIGEST])
            ticks += 1
        running.update(line + b'\n')
    return [start, ''.join([*out, running.hexdigest()[:DIGEST]])]


def parted(held, here):
    """Where a run parts from its digests, in words, or None."""
    if held == here:
        return None
    if held[0] != here[0]:
        return f'recorded from another start, {held[0]}'
    first = next((i for i in range(0, min(len(held[1]), len(here[1])), DIGEST) if held[1][i:i + DIGEST] != here[1][i:i + DIGEST]), 0) // DIGEST
    return f'its ticks differ from those recorded, first between {first * EVERY + 1} and {(first + 1) * EVERY}'


def replay(path, executable, asset_root, seeds):
    """(the run's file under runs/, its claim, what it came to here, its digests), the third a dict of FIELDS or {'error'}."""
    run = json.loads(Path(path).read_text())
    claim = {name: run['claimed'].get(name) for name in FIELDS}
    start, name = start_of(run, seeds), str(Path(path).relative_to(RUNS).with_suffix(''))     # (a run's own name may be another pairing's too)
    try:
        with R.RouteSession(executable, asset_root, start) as session:
            result = session.run(R.Route(start.id, [R.Pad.from_hex(text) for text in run['route']['pads']]), full=False)
    except R.RouteExecutionError as error:
        lines = error.stderr.decode(errors='replace').strip().splitlines()
        return name, claim, {'error': lines[-1] if lines else f'exit {error.returncode}'}, None
    return name, claim, dict(stop_reason=result.stop_reason, scene_ticks=result.ticks, match_frames=result.match_frames,
                                    outcome=result.outcome, remaining_targets=result.remaining_targets), digests(start.id, result.stdout)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=R.ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--report', type=Path)
    parser.add_argument('--match', default='', help='only runs whose path holds this text')
    parser.add_argument('--record', action='store_true', help='write the digests of every run from this build, which should be one that matches the captures')
    parser.add_argument('--jobs', type=int, default=os.cpu_count() or 1)
    args = parser.parse_args()
    if not args.asset_root.is_dir():
        print(f'skip: no assets at {args.asset_root}')
        return 0
    paths = [path for path in sorted(RUNS.glob('*/*/*.json')) if args.match in str(path)]
    seeds = json.loads(SEEDS.read_text())['seeds']
    if not paths:
        parser.error(f'no run matches {args.match!r}')
    if args.record and args.match:
        parser.error('--record is of every run')
    started = time.monotonic()
    with ProcessPoolExecutor(args.jobs) as pool:
        rows = list(pool.map(partial(replay, executable=args.executable, asset_root=args.asset_root, seeds=seeds), paths))
    wrong = {name: dict(claim=claim, here=here) for name, claim, here, _ in rows if here != claim}
    if args.record and not wrong:
        held = {name: found for name, _, _, found in rows}
        DIGESTS.write_text(json.dumps({'schema': 'btt.run-digests.v1', 'every': EVERY, 'runs': held}, indent=0) + '\n')
    held = json.loads(DIGESTS.read_text())['runs']
    apart = {name: why for name, _, _, found in rows if name in held and name not in wrong and (why := parted(held[name], found))}
    without = sorted(name for name, *_ in rows if name not in held)
    report = dict(schema='btt.replayed-runs.v1', executable=str(args.executable), runs=len(rows),
                  reached_claim=len(rows) - len(wrong),
                  ticks=sum(here.get('scene_ticks', 0) for _, _, here, _ in rows), wrong=wrong, apart=apart, without_digests=without)
    if args.report:
        args.report.write_text(json.dumps(report, indent=1) + '\n')
    for name, row in wrong.items():
        print(f"{name}\n  claimed {row['claim']}\n  here    {row['here']}")
    for name, why in apart.items():
        print(f'{name}: {why}')
    print(f"{len(rows) - len(wrong) - len(apart) - len(without)} agree with the recorded digests of every tick"
          + (f'; {len(without)} have none yet (--record)' if without else ''))
    print(f"{report['reached_claim']} of {len(rows)} runs reach their claims, "
          f"{report['ticks']} ticks ({time.monotonic() - started:.1f}s)")
    return 1 if wrong or apart else 0


if __name__ == '__main__':
    sys.exit(main())
