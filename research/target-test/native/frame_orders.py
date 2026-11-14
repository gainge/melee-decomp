#!/usr/bin/env python3
"""Search a course's orders of targets with the frame beam.

A tour run's orders are those its table has chains for, and they grow out
from the route it was seeded with: after an hour on Bowser's course every
one of its twenty-four orders took the upper targets, then the lower left,
then climbed to the right side, a third of the route in that one climb.
Moving a group of targets to another part of the route is a different
course to the controller, and nothing pays it for the first tries.

The frame beam needs no controller, and searching an order on the guide
alone it completes a course from its origin about as fast as a tour run's
first hour. So an order can simply be tried, and the question is which.

A model says what each order should take: the sum over its consecutive
targets of what the pair takes. A pair some searched route has taken costs
the fewest ticks it took. Any other costs what a fit to those pairs says:
so many ticks a unit across, a unit up and a unit down between the two
targets (Ganondorf's first sixteen pairs gave 0.86, 0.81 and 0.13: a fall
is nearly free and nothing else is), less half the fit's error, so that
what is untried is seen a little hopefully. The order the model likes best
among those not yet searched is searched next. What the search finds is
learned, pair by pair, and the model is asked again.
The orders are few enough (ten targets, 3.6 million) to rank outright; an
order one swap away from a good one and three moves away from a better one
are the same to it, which no walk from neighbour to neighbour is.

An order shares its first targets with the kept route and is searched only
from where they part: the route's inputs to that break are kept and the
rest of the order is searched from its state there (frame_beam --order),
going by the ways to each target of every route searched so far. It is
compared not with the kept route's time but with the kept route's own
order searched the same way from the same tick: a refined route is ahead
of any first search, and against it no order would ever look better. An
order ahead of its control is searched once more along the route just
found and becomes the kept route. Most orders are not, and most of those
show it early: a search is given up at the first target it breaks too late
to finish by its control's time even if every pair after went as well as
the model hopes, and what it had measured by then is learned all the same.

What it writes is the route of each order searched, a report, and
`best.json`: a first search of the best order, to be refined like any
route (frame_beam, trim) and compared with the refined route it started
from.
"""
import argparse
import json
import math
import time
from pathlib import Path

import frame_beam as F
import geometry as G
import route as R
import sim as S
from dtm_intake import ROOT, require

def ranked(slots, costs, count, skip=()):
    """The `count` orders of the targets with the least estimates, least first, leaving out those in `skip`:
    a walk of every order that drops a beginning already costlier than the last whole order kept."""
    import heapq
    kept, slots = [], tuple(slots)

    def walk(order, left, total):
        if len(kept) == count and total >= -kept[0][0]:
            return
        if not left:
            if order not in skip:
                heapq.heappush(kept, (-total, order))
                if len(kept) > count:
                    heapq.heappop(kept)
            return
        before = order[-1] if order else None
        for cost, slot in sorted((costs.leg(before, slot), slot) for slot in left):
            walk(order + (slot,), left - {slot}, total + cost)

    walk((), frozenset(slots), 0.0)
    return [order for _, order in sorted(kept, reverse=True)]


class Costs:
    """What each pair of consecutive targets is expected to take, in ticks (`None` stands for the place the
    fighter first moves from). A pair some searched route has taken costs the fewest ticks it took. Any
    other costs what a fit to the pairs taken so far gives it: so much a unit across, so much a unit up
    and so much a unit down between the two, less MARGIN of the fit's error, so that what is untried is
    seen a little hopefully. A fighter's climb and its fall are far from the same price, and until there
    are pairs enough to fit, guide distance at the starting route's pace stands in, which knows walls and
    prices both alike."""
    ENOUGH, MARGIN, LEAST = 8, 0.5, 5.0

    def __init__(self, distance, pace, spots):
        self.distance, self.pace, self.spots, self.taken, self.fitted = distance, pace, spots, {}, None

    def features(self, before, after):
        (ax, ay), (bx, by) = self.spots[before], self.spots[after]
        return [abs(bx - ax), max(0.0, by - ay), max(0.0, ay - by), 1.0]

    def learn(self, order, breaks, first):
        for before, after, since, tick in zip((None,) + tuple(order), order, (first,) + tuple(breaks), breaks):
            self.took(before, after, tick - since)
        self.fit()

    def took(self, before, after, ticks):
        self.taken[before, after] = min(self.taken.get((before, after), ticks), ticks)

    def fit(self):
        if len(self.taken) < self.ENOUGH:
            return
        import numpy
        rows = numpy.array([self.features(*pair) for pair in self.taken])
        ticks = numpy.array(list(self.taken.values()), float)
        weights = numpy.linalg.lstsq(rows, ticks, rcond=None)[0]
        error = float(numpy.sqrt(numpy.mean((rows @ weights - ticks) ** 2)))
        self.fitted = ([float(weight) for weight in weights], error)

    def leg(self, before, after):
        taken = self.taken.get((before, after))
        if taken is not None:
            return taken
        if self.fitted is None:
            return self.distance[before, after] / self.pace
        weights, error = self.fitted
        return max(self.LEAST, sum(weight * value for weight, value in zip(weights, self.features(before, after))) - self.MARGIN * error)

    def estimate(self, order):
        return sum(self.leg(before, after) for before, after in zip((None,) + tuple(order), order))

    def deadlines(self, order, bound):
        """The tick by which each of an order's targets must be broken for it to finish by `bound` at all,
        every pair after it going as well as it ever has (or as is hoped)."""
        out, left = [], 0.0
        for before, after in reversed(list(zip((None,) + tuple(order), order))):
            out.append(math.floor(bound - left))
            left += self.leg(before, after)
        return out[::-1]


def measure(session, world, pads):
    """A route's order and break ticks, the tick it first moves, the guide distances between every two
    targets (and from where it first moves to each) with the pace it makes over them, and where each
    target is when it breaks (`None`: where the fighter first moves from)."""
    with world.root.keep() as walker:
        guide = S.Guide.along(walker, pads, world.track, world.guide)
    with world.root.keep() as walker:
        order, breaks, places, _ = F.breaks_of(walker, pads)
    with world.root.keep() as walker:
        # The course holds the fighter still at first; its first leg is timed from when it takes input.
        moved = next((tick for tick, pad in enumerate(pads) if not walker.step((pad,))['input_disabled']), 0)

    def reach(slot, x, y, tick):
        distance = guide.distance(slot, x, y, tick)
        if distance is None:
            tx, ty = world.track[min(tick, len(world.track) - 1)][slot]
            distance = math.hypot(tx - x, (ty - y) * (G.UPWARD if ty > y else 1.0)) + F.OFF_GRID
        return distance

    distance = {(None, slot): reach(slot, *places[moved], moved) for slot in order}
    for before, tick in zip(order, breaks):
        at = world.track[min(tick, len(world.track) - 1)][before]
        distance.update({(before, slot): reach(slot, *at, tick) for slot in order if slot != before})
    covered = sum(distance[pair] for pair in zip((None,) + tuple(order), order))
    spots = {None: places[moved], **{slot: world.track[min(tick, len(world.track) - 1)][slot] for slot, tick in zip(order, breaks)}}
    return order, breaks, moved, distance, covered / (breaks[-1] - moved), spots


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--case', type=Path, required=True, help="the origin's case.json")
    parser.add_argument('--route', type=Path, required=True, help='a completing route: its order is where the search starts')
    parser.add_argument('--output', type=Path, required=True, help='a folder for the routes searched and the report')
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--tries', type=int, default=12, help='orders searched')
    parser.add_argument('--resume', type=Path, help="an earlier search's report.json: its pairs' ticks, its orders (not searched again) and its routes' ways")
    parser.add_argument('--beam', type=int, default=500, help='states kept per stage and tick in each search')
    parser.add_argument('--vocabulary', type=Path, help='as frame_beam --vocabulary')
    parser.add_argument('--track-ticks', type=int, default=1500)
    args = parser.parse_args(argv)
    require(not args.output.exists() or not any(args.output.iterdir()), 'preserve existing output')
    args.output.mkdir(parents=True, exist_ok=True)
    origin = R.Origin(args.case.resolve())
    shared = ['--case', str(args.case), '--build-dir', str(args.build_dir), '--asset-root', str(args.asset_root),
              '--beam', str(args.beam), '--track-ticks', str(args.track_ticks)]
    if args.vocabulary is not None:
        shared += ['--vocabulary', str(args.vocabulary)]
    report = {'searched': []}

    def measured(path):
        with R.RouteSession((args.build_dir / 'scene-start-probe').resolve(), args.asset_root.resolve(), origin) as session, \
                S.World(session, ticks=args.track_ticks, calibrate=False) as world:
            return measure(session, world, R.load_route(path, origin).pads)

    def search(order, kept, tick, name, bound=None):
        """A first search of an order from a tick of the kept route: (its ticks, its route's path), or
        (None, None) where it gave up. With `bound`, it is given up as soon as it cannot finish by then."""
        path = args.output / f'{name}.json'
        late = [] if bound is None else ['--deadlines', ','.join(map(str, costs.deadlines(order, bound)))]
        ticks = F.main(shared + ['--route', str(kept), '--from-tick', str(tick), '--output', str(path),
                                 '--order', ','.join(map(str, order)), *late, '--ways', *map(str, ways)])
        return (ticks, path) if ticks is not None else (None, None)

    def reached(name, order):
        """What a search that was given up still measured: the ticks between the stages it reached in turn."""
        ticks = {}
        for line in (args.output / f'{name}.log.jsonl').read_text().splitlines():
            row = json.loads(line)
            if row['event'] == 'stage':
                ticks[row['stage']] = row['tick']
        for stage in sorted(ticks):
            if stage and stage - 1 in ticks:
                costs.took(order[stage - 2] if stage > 1 else None, order[stage - 1], ticks[stage] - max(ticks[stage - 1], moved))
        costs.fit()

    def again(path, tick):
        """A route searched once more, along itself: (its ticks, the path of the better of the two)."""
        better = path.with_suffix('.again.json')
        ticks = F.main(shared + ['--route', str(path), '--from-tick', str(tick), '--output', str(better),
                                 '--ways', *map(str, ways)])
        return ticks, better if better.exists() else path

    kept = args.route
    order, breaks, moved, distance, pace, spots = measured(kept)
    costs = Costs(distance, pace, spots)
    costs.learn(order, breaks, moved)
    report.update(route=str(kept), order=list(order), pace=round(pace, 3), estimate=round(costs.estimate(order)))
    searched, controls, ways, started = {tuple(order)}, {}, [kept], time.perf_counter()
    if args.resume is not None:
        earlier = json.loads(args.resume.read_text())
        for before, after, ticks in earlier.get('taken', []):
            costs.took(before, after, ticks)
        costs.fit()
        for entry in earlier['searched']:
            searched.add(tuple(entry['order']))
            if entry.get('route') and Path(entry['route']).exists():
                ways.append(Path(entry['route']))
    for number in range(args.tries):
        candidate, = ranked(order, costs, 1, searched)
        estimate = costs.estimate(candidate)
        together = next((k for k, (a, b) in enumerate(zip(order, candidate)) if a != b), len(order))
        tick = breaks[together - 1] if together else 0
        if (kept, tick) not in controls:
            # The kept order under the same search from the same tick: what a first search of it is worth.
            controls[kept, tick] = search(order, kept, tick, f'control-{number:02d}')[0]
        control = controls[kept, tick]
        first, path = search(candidate, kept, tick, f'order-{number:02d}', control)
        if path is None:
            reached(f'order-{number:02d}', candidate)
        entry = {'order': list(candidate), 'estimate': round(estimate), 'kept': list(order), 'from': tick,
                 'control': control, 'first': first, 'route': path and str(path)}
        report['searched'].append(entry)
        searched.add(candidate)
        if path is not None:
            found = measured(path)
            costs.learn(found[0], found[1], found[2])
            ways.append(path)
            entry['found'] = list(found[0])
            if control is not None and first < control:
                entry['again'], path = again(path, tick)
                found = measured(path)
                costs.learn(found[0], found[1], found[2])
                kept, order, breaks = path, found[0], found[1]
                searched.add(tuple(order))
                entry['route'] = str(path)
                (args.output / 'best.json').write_text(Path(kept).read_text())
        entry['seconds'] = round(time.perf_counter() - started)
        report['taken'] = [[before, after, ticks] for (before, after), ticks in costs.taken.items()]
        report['fitted'] = costs.fitted
        (args.output / 'report.json').write_text(json.dumps(report, indent=1))
    return report


if __name__ == '__main__':
    main()
