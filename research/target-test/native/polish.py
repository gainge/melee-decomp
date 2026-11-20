#!/usr/bin/env python3
"""Stretch polish: a refined route searched again a stretch at a time, at settings too dear for a whole pass.

A pass along a whole route (frame_beam) at the settings that find the most (a finer cell, every niche's
best kept first) holds four thousand states and makes forty ticks in ten minutes: two hours and more for
a route, most of it on stretches with nothing left in them. On Zelda's course the record's splits put
the route three ticks behind on each of three stretches, and each of those was found, or all but, by a
search of the stretch alone in five to fifteen minutes.

Each stretch begins at the break before one of the route's targets and is searched until the targets
`--ahead` past its own are broken: judged there against the route, and not at its own target. A stretch
judged at its own end is won by the state that takes its target soonest from wherever, and what that
costs shows a target later (the same route's climb, two ticks sooner at its last target and three
units further left, came to four ticks more by the next). These screens run side by side. The stretches
furthest ahead where they are judged are then each searched from the same tick to the route's end, and
the soonest route that comes of it is kept; the pass is made again from that route until one keeps
nothing.

Every search has its own copy of the vocabulary and a seed of its own, so a stretch searched again
finds what it found: a search tries a kind of state's pads whole again at random, and one that reached
a target seven ticks sooner once was not seen again in three more runs.
"""
import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import frame_beam as F
import route as R
import sim as S
from dtm_intake import ROOT

HERE = Path(__file__).resolve().parent


def breaks(case, build, assets, path):
    """A route's targets in the order it breaks them, and the tick of each break."""
    origin = R.Origin(case)
    with R.RouteSession((build / 'scene-start-probe').resolve(), assets.resolve(), origin) as session, \
            S.World(session, ticks=500, calibrate=False) as world, world.root.keep() as walker:
        order, ticks, *_ = F.breaks_of(walker, R.load_route(path, origin).pads)
    return order, ticks


def reached(log, stage):
    """The tick a search first had `stage` targets down, from its log; None if it never did."""
    if not log.exists():
        return None
    for line in log.read_text().splitlines():
        row = json.loads(line)
        if row['event'] == 'stage' and row['stage'] >= stage:
            return row['tick']
    return None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--case', type=Path, required=True)
    parser.add_argument('--route', type=Path, required=True, help='a completing route, refined')
    parser.add_argument('--output', type=Path, required=True, help='a folder: each search, report.json and best.json')
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--vocabulary', type=Path, required=True, help='read, never written: each search has a copy')
    parser.add_argument('--arena', type=int, default=28, help='workers in all, shared by the searches running at once')
    parser.add_argument('--jobs', type=int, default=2, help='stretches searched at once')
    parser.add_argument('--ahead', type=int, default=2, help="targets past a stretch's own at which it is judged")
    parser.add_argument('--confirm', type=int, default=2, help='stretches a pass searches on to the end, those furthest ahead')
    parser.add_argument('--passes', type=int, default=3)
    parser.add_argument('--beam', type=int, default=1000)
    parser.add_argument('--ways', type=Path, nargs='*', default=[], help='as frame_beam --ways')
    parser.add_argument('settings', nargs=argparse.REMAINDER,
                        help="after --, what every search is given besides: -- --each 2 --grain 0.5,0.125 --steer --lift")
    args = parser.parse_args(argv)
    settings = [word for word in args.settings if word != '--']
    args.output.mkdir(parents=True, exist_ok=True)
    report = {'route': str(args.route), 'settings': settings, 'passes': []}
    best = args.output / 'best.json'
    shutil.copy(args.route, best)
    origin = R.Origin(args.case)
    ticks_of = lambda path: len(R.load_route(path, origin).pads)

    def search(name, start, seed, until=None):
        """A search along the best route from a tick, begun: (its process, its output, its log)."""
        output = args.output / f'{name}.json'
        vocabulary = args.output / f'{name}.vocabulary.pkl'
        shutil.copy(args.vocabulary, vocabulary)
        command = [sys.executable, '-B', str(HERE / 'frame_beam.py'), '--case', str(args.case), '--route', str(best),
                   '--output', str(output), '--build-dir', str(args.build_dir), '--asset-root', str(args.asset_root),
                   '--band', '2', '--beam', str(args.beam), '--arena', str(max(2, args.arena // args.jobs)),
                   '--vocabulary', str(vocabulary), '--seed', str(seed), '--from-tick', str(start),
                   *(['--until', str(until)] if until is not None else []),
                   *(['--ways', *map(str, args.ways)] if args.ways else []), *settings]
        with open(args.output / f'{name}.out', 'w') as out:
            return subprocess.Popen(command, stdout=out, stderr=subprocess.STDOUT), output, output.with_suffix('.log.jsonl')

    def batch(asked):
        """Searches run `--jobs` at a time: {name: (output, log)} once all have ended."""
        waiting, running, done = list(asked), {}, {}
        while waiting or running:
            while waiting and len(running) < args.jobs:
                name, start, seed, until = waiting.pop(0)
                running[name] = search(name, start, seed, until)
            for name, (process, output, log) in list(running.items()):
                if process.poll() is not None:
                    done[name] = (output, log)
                    vocabulary = args.output / f'{name}.vocabulary.pkl'
                    vocabulary.unlink(missing_ok=True)
                    del running[name]
            time.sleep(2)
        return done

    standing, same = {}, 0     # each stretch's last screen, and the tick up to which the best route is the one it was made on
    for number in range(args.passes):
        began = time.time()
        order, ticks = breaks(args.case, args.build_dir, args.asset_root, best)
        total, count = ticks_of(best), len(order)
        asked = []
        for index in range(count):
            start, until = (ticks[index - 1] if index else 0), min(index + 1 + args.ahead, count)
            # (A stretch judged before the tick the kept route was searched from saw the same route: its screen stands.)
            if not (index in standing and standing[index]['route'] < same and standing[index]['judged'] == until):
                asked.append((f'pass-{number}-stretch-{index:02d}', start, index, until))
        done = batch(asked)
        for name, start, index, until in asked:
            at = reached(done[name][1], until)
            standing[index] = {'stretch': index, 'from': start, 'judged': until, 'route': ticks[until - 1], 'at': at,
                               'ahead': None if at is None else ticks[until - 1] - at, 'tried': False}
        screens = [dict(standing[index]) for index in range(count)]
        # (A stretch judged at the last target was searched to the end: what it wrote is a whole route.)
        whole = [output for output, _ in done.values() if output.exists()]
        ahead = sorted((row for row in standing.values() if row['ahead'] and row['ahead'] > 0 and not row['tried'] and row['judged'] < count),
                       key=lambda row: -row['ahead'])[:args.confirm]
        for row in ahead:
            row['tried'] = True
        done = batch([(f"pass-{number}-whole-{row['stretch']:02d}", row['from'], row['stretch'], None) for row in ahead])
        starts = {str(args.output / f"pass-{number}-whole-{row['stretch']:02d}.json"): row['from'] for row in ahead}
        starts.update({str(args.output / f'{name}.json'): start for name, start, _, _ in asked})
        found = sorted((ticks_of(output), str(output)) for output in [*whole, *(output for output, _ in done.values() if output.exists())])
        entry = {'pass': number, 'ticks': total, 'screens': screens, 'confirmed': found, 'seconds': round(time.time() - began)}
        report['passes'].append(entry)
        if found and found[0][0] < total:
            shutil.copy(found[0][1], best)
            entry['kept'], same = found[0][0], starts[found[0][1]]
        report['ticks'] = ticks_of(best)
        (args.output / 'report.json').write_text(json.dumps(report, indent=1))
        print(json.dumps({key: entry[key] for key in ('pass', 'ticks', 'confirmed', 'seconds')} | {'ahead': [(row['stretch'], row['ahead']) for row in screens]}), flush=True)
        if 'kept' not in entry:
            break
    return report


if __name__ == '__main__':
    main()
