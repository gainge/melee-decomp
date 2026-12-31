"""Every input on every tick, along several stretches of a route at once.

`ticks` is the strongest search here for how to do something and takes a second or two a tick, so along a
whole route it is slow and what it finds early waits for the end. This runs a few of them beside each other, each
through a target or two of the route. What ways it finds are
joined to the rest of the best route so far (`lab.join`), or where none fits searched on from through the
targets after for as long as they are not behind, and a better route is trimmed a little and is what the next stretch is cut from.

    ./btt search fox@peach --strategy relay --route R --minutes 15

For a route whose way round is settled and that `rework` and `tweak` have done with. The first run for a course or
a fighter measures it before anything else, half a minute with eight workers. Stretches are taken with the longest first, then by turns; --from-tick leaves
the route alone before a tick.
"""
import json
import random
import time

import ticks
import tweak


def arguments(parser):
    parser.add_argument('--beam', type=int, default=80, help='states each keeps per stage and tick')
    parser.add_argument('--each', type=int, default=2, help='workers to a stretch: as many stretches at once as there is room for')
    parser.add_argument('--most', type=int, default=2, help='targets in a stretch')
    parser.add_argument('--more', type=int, default=6, help='ticks a stretch goes on past the first way through it, for others')
    parser.add_argument('--longest', type=float, default=4, help='minutes a stretch is given')
    parser.add_argument('--from-tick', type=int, default=0)
    parser.add_argument('--seed', type=int, default=0, help='of its own dice')


def search(lab, args, best):
    import route as R
    if best is None:
        raise SystemExit('relay needs a route to better: --route FILE')
    pads, rng, began = lab.whole(best), random.Random(args.seed), time.monotonic()
    if lab.check(pads).remaining_targets:
        raise SystemExit('relay betters a route that breaks all ten targets, and this one does not')
    read = lambda path: R.Route.from_json(json.loads(path.read_text())).pads
    minutes = lambda: (time.monotonic() - began) / 60
    running, taken, count, leads = [], {}, 0, []

    def onward(here, breaks):
        """The ends of routes that go on from ways that do not fit what follows: searched through the targets after for
        as long as they are not behind, and joined to the route where they can be."""
        order = list(breaks)
        while left := [target for target in order if target not in here[0].broken]:
            latest = breaks[left[0]]
            here = lab.reach(here, left[0], toward=lab.way(left[0], then=left[1] if len(left) > 1 else None), width=200, spare=6, seconds=8,
                             ticks=latest - min(state.tick for state in here) + 12)
            here = [state for state in here if state.tick <= latest + 8]
            if not here:
                return []
            whole = [state for state in here if state.won] or lab.along(here, pads, slack=1, seconds=6)
            if whole:
                return whole
        return []

    def judge(ways, carry=False):
        """The best route that goes on from some ways that came to a target, yielded if it is one."""
        nonlocal pads
        breaks = lab.breaks(pads)
        soonest = max(breaks.values())
        # One that is behind the route by more than trimming gives is of no use to it.
        when = sorted(breaks.values())
        here = [state for state in lab.keep(lab.root, ways) if state is not None and (state.won or not state.over and state.tick <= when[9 - state.targets] + 1)]
        ends = [state for state in here if state.won] or (lab.join(here, pads, seconds=10) if carry else lab.along(here, pads, seconds=5))
        if not ends and here and carry:
            ends = onward(here, breaks)
        if not ends:
            return
        through = min((end.pads for end in ends), key=lambda route: max(lab.breaks(route).values()))
        # A join is a tick or two late, and one that is as late as what it is to better may be the sooner when tidied.
        if max(lab.breaks(through).values()) > soonest + 3:
            return
        for _ in range(20):
            if (shorter := tweak.shorter(lab, rng, through, 400, batches=4)) is None:
                break
            through = shorter
        if max(lab.breaks(through).values()) < soonest:
            pads = lab.whole(through)
            yield pads

    def launch(at, end, start, seed, longest, rest, breaks):
        nonlocal count
        count += 1
        out = args.output / f'stretch-{count}.json'
        running.append({'at': at, 'end': end, 'out': out, 'seen': 0, 'count': count, 'process': ticks.begin(
            lab, out, minutes=longest, beam=args.beam, workers=lab.workers if count == 1 else args.each, route=seed, from_tick=start, until=None if end == 10 else end,
            rest=['--until-more', args.more, '--until-grain', 3, *rest])})
        print(f'{minutes():6.1f} min  stretch {count}: from tick {start}{" of a lead" if rest else ""} to {end} targets, now at {breaks[end - 1]}', flush=True)

    def measured():
        log = args.output / 'stretch-1.log.jsonl'
        return not count or not running or log.exists() and '"tick"' in log.read_text()

    try:
        while True:
            # What is measured of a course and a fighter is kept for all: the first does it, with every worker, and the others wait.
            while measured() and len(running) < max(1, lab.workers // args.each):
                longest = min(args.longest, args.minutes - minutes() - 0.2)
                if longest < 0.3:
                    break
                order, breaks = zip(*lab.breaks(pads).items())
                if leads:
                    # Ahead of the route and at odds with the rest of it: gone on from by itself, as far as it stays ahead.
                    leads.sort(key=lambda lead: breaks[len(lead[1]) - 1] - len(lead[0]))
                    way, broken = leads.pop()
                    at, start, seed = len(broken), len(way), way
                    if len(way) >= breaks[at - 1] - 1:
                        continue        # the route has come as far since
                    end = min(at + args.most, 10)
                    rest = ['--order', ','.join(map(str, [*broken, *(target for target in order if target not in broken)]))]
                    launch(at, end, start, seed, longest, rest, breaks)
                    continue
                begins = [lab.begin.tick, *breaks[:-1]]
                # By the number of targets broken where it begins: the least often taken, and of those the longest.
                busy = {one['at'] for one in running}
                choices = [at for at in range(len(begins)) if at not in busy and breaks[min(at + args.most, 10) - 1] > args.from_tick]
                if not choices:
                    break
                at = min(choices, key=lambda at: (taken.get(at, 0), begins[at] - breaks[min(at + args.most, 10) - 1]))
                end = min(at + args.most, 10)
                # Later goes begin elsewhere: what a stretch comes to turns on what it is entered with.
                start = max(lab.begin.tick, args.from_tick, begins[at] - (rng.randint(0, 25) if taken.get(at) else 0))
                taken[at] = taken.get(at, 0) + 1
                launch(at, end, start, pads, longest, [], breaks)
            if not running:
                return
            time.sleep(0.5)
            for one in list(running):
                over, out = one['process'].poll() is not None, one['out']
                leader = out.with_suffix('.leader.json')
                if leader.exists() and leader.stat().st_mtime_ns != one['seen']:
                    one['seen'] = leader.stat().st_mtime_ns
                    way = read(leader)
                    broke = lab.breaks(way)
                    if len(broke) > one['at']:
                        was = list(lab.breaks(pads).values())[len(broke) - 1]
                        print(f'{minutes():6.1f} min  stretch {one["count"]}: {len(broke)} broken by {max(broke.values())}, by {was} in the route', flush=True)
                    yield from judge([way])
                if over:
                    ways = [read(path) for path in (out, *sorted(out.parent.glob(f'{out.stem}.arrival-*.json'))) if path.exists()]
                    if ways:
                        print(f'{minutes():6.1f} min  stretch {one["count"]}: {len(ways)} ways through it', flush=True)
                        soonest = max(lab.breaks(pads).values())
                        yield from judge(ways, carry=True)
                        broke = min((lab.breaks(way) for way in ways), key=lambda breaks: max(breaks.values()))
                        ahead = list(lab.breaks(pads).values())[len(broke) - 1] - max(broke.values())
                        if len(broke) < 10 and ahead > 1 and soonest == max(lab.breaks(pads).values()):
                            way = min(ways, key=lambda way: max(lab.breaks(way).values()))
                            leads.append((way, list(broke)))
                if over:
                    running.remove(one)
                    if one['process'].returncode:
                        print(f'stretch {one["count"]} stopped: {out.with_suffix(".log").read_text()[-600:]}', flush=True)
    finally:
        for one in running:
            if one['process'].poll() is None:
                one['process'].terminate()
        for one in running:
            one['process'].wait()
