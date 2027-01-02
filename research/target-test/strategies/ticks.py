"""Every input on every tick, along a route or an order of targets: the course loop's own refiner.

The strongest search here for how to do something, once what to do is settled (frame_beam.py):
it holds states by a fine cell and tries the fighter's whole vocabulary on each tick. Give it
a route with --route and it looks for a sooner one that breaks the targets in about that order,
from --from-tick on; or an order with --order, from the start or after that tick of the route.
It is slow: one to two seconds a tick of the route at a --beam of a hundred or two, more in
proportion, and first some measuring for a course or a fighter it has not met (half a minute with eight workers, more with fewer). It
says how fast it goes. At each target it comes to, the way so far is written (`ticks.leader-N.json`, N targets broken) and the rest of
the route it was given is tried from there (`lab.join`), so one that is stopped has not been for nothing.

    ./btt search fox@mario --strategy ticks --route R --from-tick 520 --minutes 3
    ./btt search fox@mario --strategy ticks --order 1,4,2,0,3,7,9,5,6,8 --beam 300

With --until N it stops where N targets are first broken, and what it finds is a piece of a
route: the file `until.json` it names, to go on from with `lab.load`. Anything after `--` goes
to frame_beam.py as written; `--band 2` lets neighbours in the order change places.
"""
import json
from pathlib import Path
import subprocess
import sys
import time

PASSES_ON = 'frame_beam.py'        # what a bare `--` is followed by goes to this tool
NATIVE = Path(__file__).resolve().parents[1] / 'native'


def arguments(parser):
    parser.add_argument('--order', help='every target, as 3,9,7,...: the order to search')
    parser.add_argument('--from-tick', type=int, default=0, help="the route's inputs before this tick are kept")
    parser.add_argument('--until', type=int, help='stop where this many targets are first broken')
    parser.add_argument('--beam', type=int, default=300, help='states kept per stage and tick')


def begin(lab, out, *, minutes, beam, workers, route=None, from_tick=0, order=None, until=None, rest=()):
    """frame_beam.py started on this: the process. What it writes begins with `out`, a .json file."""
    import tidy
    # Its tables of the course are the next search's as well.
    tables = lab.build.parent / 'tables'
    command = [sys.executable, '-B', NATIVE / 'frame_beam.py', '--case', lab.start.id, '--build-dir', lab.build, '--output', out,
               '--arena', workers, '--scorers', workers, '--beam', beam, '--lift', '--steer', '--tables', tables, '--minutes', max(0.1, minutes)]
    if route is not None:
        command += ['--route', lab.write(out.with_suffix('.seed.json'), route), '--from-tick', from_tick]
    if order:
        command += ['--order', order]
    if until is not None:
        command += ['--until', until]
    with open(out.with_suffix('.log'), 'w') as stream:
        return subprocess.Popen([*map(str, [*command, *rest])], stdout=stream, stderr=subprocess.STDOUT, preexec_fn=tidy.tethered)


def search(lab, args, best):
    import route as R
    if best is None and not args.order:
        raise SystemExit('ticks needs a route to better (--route) or an order to search (--order)')
    out = args.output / 'ticks.json'
    print(f'its log is {out.with_suffix(".log.jsonl")}', flush=True)
    running = begin(lab, out, minutes=args.minutes - 0.2, beam=args.beam, workers=lab.workers, route=best, from_tick=args.from_tick,
                    order=args.order, until=args.until, rest=args.rest)
    try:
        began, told, leader, seen = time.monotonic(), 0.0, out.with_suffix('.leader.json'), 0
        while running.poll() is None:
            time.sleep(0.2)
            if time.monotonic() - began > told + 20:
                told = time.monotonic() - began
                rows = [json.loads(line) for line in out.with_suffix('.log.jsonl').read_text().splitlines()[-40:] if line.endswith('}')]
                at = next((row for row in reversed(rows) if row.get('event') == 'tick'), None)
                print(f'{told / 60:6.1f} min  ' + (f'{at["depth"]} ticks past tick {args.from_tick}, {at["seconds"] / max(1, at["depth"]):.1f} s a tick'
                                                    if at else 'measuring the course and the fighter'), flush=True)
            if leader.exists() and leader.stat().st_mtime_ns != seen:
                seen = leader.stat().st_mtime_ns
                pads = R.Route.from_json(json.loads(leader.read_text())).pads
                breaks = lab.breaks(pads)
                if breaks:
                    # One to each target: a lead may be lost by the next, and is still somewhere to go on from.
                    lab.write(out.with_suffix(f'.leader-{len(breaks)}.json'), pads)
                    print(f'{(time.monotonic() - began) / 60:6.1f} min  ' + ', '.join(f'{target} at {tick}' for target, tick in breaks.items()), flush=True)
                    yield pads
                    if best is not None:
                        here = lab.play(pads)
                        ends = lab.join(here, best, seconds=8) if not here.over else []
                        if ends:
                            yield ends[0].pads
                        lab.free(here, *ends)
        if running.returncode:
            raise SystemExit(f'frame_beam.py stopped:\n{out.with_suffix(".log").read_text()[-1500:]}')
        for name in ('.json', '.until.json', '.reached.json'):
            path = out.with_suffix(name)
            if path.exists():
                print(f'{name[1:-5] or "whole"}: {path}', flush=True)
                yield R.Route.from_json(json.loads(path.read_text())).pads
    finally:
        if running.poll() is None:
            running.terminate()
            running.wait()
