#!/usr/bin/env python3
"""Start-pool refinement: a route searched on from states it never held, each judged targets later.

Every refinement before this one searches from the route's own states: a pass along it, or polish's
stretches from its breaks. On Ganondorf's IBG course a hand-steered refinement took the loop's 393 to
373, and the first gain came from a state the route never held (target 4 broken at 209 from another
opening against the route's 216, then 1 and 0+7 sooner, 379 in all), the next from a pass begun earlier
with that route as a way, which re-shaped the stretch before for the new one after (375).
`experiments/manual-refinement-proposals.md` sets out the evidence.

For each count k of the route's targets, from the route's first to its second last:

  pool     a search from the route's break two targets before (`frame_beam --until k --until-more`),
           with the route as a way: the states through its k-th target that can soonest act again,
           told apart by where and with what (on the ground or not, jumps left, helpless or not).
           The route's own state is usually among them; the others are what no pass along it starts
           from.
  screens  a search from each of the `--pool` arrivals that can soonest act, to `--ahead` targets
           further, judged by the tick it reaches there against the route's: what an arrival hands on,
           not how soon it broke its own target (a lead at a target is often a shot from afar that
           costs the next leg its walk).
  carry    the `--carry` screens furthest ahead, each searched on from its arrival to the end.
  back     a route sooner than the best is kept, and searched along again from the break `--back`
           targets before the one its pool was made at, with the route it replaced as a way: the part
           before is re-shaped for the new part after.

After a gain the sweep goes on from the next count, on the new route; a sweep that keeps nothing ends
the run, as does `--hours`. Every search reads one vocabulary frozen, so a search asked again finds
what it found.
"""
import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import route as R
import tidy
from dtm_intake import ROOT
from polish import breaks, reached

HERE = Path(__file__).resolve().parent


def argument_parser():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--case', type=R.start_argument, required=True)
    parser.add_argument('--route', type=Path, required=True, help='a completing route')
    parser.add_argument('--output', type=Path, required=True, help='a folder: every search, report.json and best.json')
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--vocabulary', type=Path, required=True, help='read, never written')
    parser.add_argument('--ways', type=Path, nargs='*', default=[], help='routes given to every search as ways, besides the best')
    parser.add_argument('--arena', type=int, default=30, help='workers in all, shared by the searches running at once')
    parser.add_argument('--jobs', type=int, default=3, help='screens and carries searched at once')
    parser.add_argument('--pool', type=int, default=6, help='arrivals screened at each count of targets')
    parser.add_argument('--more', type=int, default=25, help="ticks the pool's search goes on past its first arrival")
    parser.add_argument('--ahead', type=int, default=2, help='targets past the arrival at which a screen is judged')
    parser.add_argument('--carry', type=int, default=2, help='screens searched on to the end at each count')
    parser.add_argument('--slack', type=int, default=0, help='ticks behind the route a screen may be and still be carried')
    parser.add_argument('--back', type=int, default=3, help='targets before the pool the pass after a gain begins')
    parser.add_argument('--beam', type=int, default=1500, help='for the pool, carries and passes')
    parser.add_argument('--screen-beam', type=int, default=1000)
    parser.add_argument('--screen-minutes', type=float, default=20.0)
    parser.add_argument('--minutes', type=float, default=90.0, help='for a carry or a pass')
    parser.add_argument('--first', type=int, default=1, help='the count of targets the first sweep begins at')
    parser.add_argument('--sweeps', type=int, default=3)
    parser.add_argument('--hours', type=float, default=24.0)
    parser.add_argument('settings', nargs=argparse.REMAINDER,
                        help='after --, what every search is given besides: -- --steer --lift --tables DIR')
    return parser


def main(argv=None):
    args = argument_parser().parse_args(argv)
    tidy.mortal()
    settings = [word for word in args.settings if word != '--']
    args.output.mkdir(parents=True, exist_ok=True)
    best = args.output / 'best.json'
    if not best.exists():
        shutil.copy(args.route, best)
    origin = R.open_start(args.case)
    ticks_of = lambda path: len(R.load_route(path, origin).pads)
    report_path = args.output / 'report.json'
    report = json.loads(report_path.read_text()) if report_path.exists() else {'route': str(args.route), 'settings': settings, 'steps': []}
    began = time.time()

    def log(entry):
        report['steps'].append(entry)
        report['ticks'] = ticks_of(best)
        report_path.write_text(json.dumps(report, indent=1))
        print(json.dumps(entry), flush=True)

    def command(name, route, start, *, order=None, until=None, more=0, beam=None, minutes=None, ways=(), arena=None):
        output = args.output / f'{name}.json'
        words = [sys.executable, '-B', str(HERE / 'frame_beam.py'), '--case', str(args.case), '--route', str(route),
                 '--from-tick', str(start), '--output', str(output), '--build-dir', str(args.build_dir),
                 '--asset-root', str(args.asset_root), '--band', '2', '--beam', str(beam or args.beam),
                 '--arena', str(arena or max(2, args.arena // args.jobs)), '--vocabulary', str(args.vocabulary), '--frozen',
                 '--minutes', str(minutes or args.minutes),
                 *(['--order', ','.join(map(str, order))] if order is not None else []),
                 *(['--until', str(until)] if until is not None else []),
                 *(['--until-more', str(more)] if more else []),
                 *(['--ways', *map(str, ways)] if ways else []), *settings]
        return words, output

    def batch(asked):
        """Searches run `--jobs` at a time: {name: output} once all have ended."""
        waiting, running, done = list(asked), {}, {}
        while waiting or running:
            while waiting and len(running) < args.jobs:
                name, (words, output) = waiting.pop(0)
                with open(args.output / f'{name}.out', 'w') as out:
                    running[name] = (subprocess.Popen(words, stdout=out, stderr=subprocess.STDOUT, preexec_fn=tidy.tethered), output)
            for name, (process, output) in list(running.items()):
                if process.poll() is not None:
                    done[name] = output
                    del running[name]
            time.sleep(2)
        return done

    def rooms(output):
        log_path = output.with_suffix('.log.jsonl')
        return sum('"event": "room"' in line for line in log_path.read_text().splitlines()) if log_path.exists() else 0

    def screened(output):
        """The route a screen made to the count it was judged at, if it got there."""
        path = output.with_suffix('.until.json')
        return [path] if path.exists() else []

    first = args.first
    for sweep in range(args.sweeps):
        kept_any = False
        count = first
        while True:
            order, ticks = breaks(args.case, args.build_dir, args.asset_root, best)
            total = ticks_of(best)
            if count >= len(order) or time.time() - began > args.hours * 3600:
                break
            tag = f'{sweep}-{count:02d}'
            ways = [best, *args.ways]
            # The pool: from two breaks before, so the state through the target before is the search's own too.
            start = ticks[count - 3] if count >= 3 else 0
            words, pool = command(f'pool-{tag}', best, start, order=order, until=count, more=args.more, ways=ways, arena=args.arena)
            batch([(f'pool-{tag}', (words, pool))])
            index = pool.with_suffix('.arrivals.json')
            arrivals = json.loads(index.read_text()) if index.exists() else []
            arrivals = sorted(arrivals, key=lambda row: (row['acts'], row['tick']))[:args.pool]
            until = min(count + args.ahead, len(order))
            asked = []
            for number, row in enumerate(arrivals):
                route = args.output / row['route']
                asked.append((f'screen-{tag}-{number:02d}', command(f'screen-{tag}-{number:02d}', route, ticks_of(route), order=order,
                                                                     until=until, beam=args.screen_beam,
                                                                     minutes=args.screen_minutes, ways=ways)))
            done = batch(asked)
            screens = []
            for (name, _), row in zip(asked, arrivals):
                at = reached(done[name].with_suffix('.log.jsonl'), until)
                screens.append({'screen': name, 'arrival': row['route'], 'broke': row['tick'], 'acts': row['acts'], 'place': row['place'],
                                'at': at, 'ahead': None if at is None else ticks[until - 1] - at, 'rooms': rooms(done[name])})
            # A screen judged at the last target searched to the end: what it wrote is a whole route.
            found = [(ticks_of(done[name]), str(done[name])) for name, _ in asked if until == len(order) and done[name].exists()]
            chosen = sorted((row for row in screens if row['ahead'] is not None and row['ahead'] >= -args.slack),
                            key=lambda row: -row['ahead'])[:args.carry] if until < len(order) else []
            # A carry rides the screen that chose it: from the arrival alone, with the route as its only way, the
            # screen that had 4 down 66 ticks ahead on the 605 was carried to a 4 forty-eight ticks later.
            carried = batch([(f"carry-{row['screen'][7:]}", command(f"carry-{row['screen'][7:]}", args.output / row['arrival'],
                                                                     ticks_of(args.output / row['arrival']), order=order,
                                                                     ways=[*screened(done[row['screen']]), *ways]))
                             for row in chosen])
            found += [(ticks_of(output), str(output)) for output in carried.values() if output.exists()]
            found.sort()
            entry = {'sweep': sweep, 'count': count, 'target': order[count - 1], 'route': total, 'break': ticks[count - 1],
                     'judged': until, 'route_there': ticks[until - 1], 'pool_rooms': rooms(pool), 'screens': screens,
                     'found': found, 'minutes': round((time.time() - began) / 60, 1)}
            if found and found[0][0] < total:
                gained = Path(found[0][1])
                was = args.output / f'was-{tag}.json'
                shutil.copy(best, was)
                shutil.copy(gained, best)
                entry['kept'] = found[0][0]
                # Searched along again from earlier, the route it replaced a way: the part before re-shaped for the part after.
                _, new_ticks = breaks(args.case, args.build_dir, args.asset_root, best)
                back = new_ticks[count - 1 - args.back] if count - 1 - args.back >= 0 else 0
                words, output = command(f'back-{tag}', best, back, ways=[was, *args.ways], arena=args.arena)
                batch([(f'back-{tag}', (words, output))])
                if output.exists() and ticks_of(output) < ticks_of(best):
                    shutil.copy(output, best)
                    entry['back'] = ticks_of(output)
                entry['back_from'] = back
                kept_any = True
            log(entry)
            count += 1
        first = 1
        if not kept_any:
            break
    log({'end': ticks_of(best), 'hours': round((time.time() - began) / 3600, 2)})
    return report


if __name__ == '__main__':
    main()
