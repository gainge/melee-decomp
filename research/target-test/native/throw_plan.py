#!/usr/bin/env python3
"""The soonest ways through a course for a fighter that throws items, reckoned from what its throws were found to break.

The order model (frame_orders.Costs) adds up pairs of targets, each a place to go to and to go on from. A throw is neither:
it takes the fighter a pull and a moment, it can break several targets, and they fall behind the fighter as it goes on. On
Samus's course over a thousand places throw a Beam Sword that takes the three targets of the right side, and no sum of pairs
says so; the first of Peach's loop there ran two days of host time on orders that took them one at a time.

Here the whole course is reckoned at once. From where the fighter is, a target is gone to, or an item come by on a floor on the
way and thrown from a place the throw survey found (throw_survey's `volleys`), alone or with others; the soonest way to every
set of targets broken is kept, by where it leaves the fighter. A way ends when the fighter and the last item in flight both have.

Distances are the guide's plain ones at one pace, and nothing of the fighter's climb or momentum is in them: a plan is an
order worth searching and where its throws are made from (frame_beam --throw-plan), never evidence and never inputs.
"""
import argparse
import collections
import heapq
import json
import math
from pathlib import Path
import pickle

import geometry as G

LOCAL = Path(__file__).resolve().parents[1] / 'local'
PACE = 1.3          # units a tick: the walking legs of Peach's 673 on Samus's course come out within a tenth of what they took
STANDING = 23       # ticks from a throw made standing to acting again, and
DRIFTING = 10       # of one made in the air, which drifts on through it
STRIKE = 6          # ticks a target gone to takes, once in reach
FALL = 0.6          # of a unit across, a unit down
ABOUT = 24.0        # units about a planned throw's place whose like throws are the plan's as well
KEPT = 3            # ways kept to each set of targets and place: soonest for the fighter, or for what it has in the air
LONGEST = 1200      # ticks past which no way is followed


def flood(field, seeds, pace, forward):
    """Ticks for each cell from `seeds` ((cell, ticks)) to it, or with `forward` false from it to the nearest of them: a climb
    is dear the way it is climbed."""
    width, height, blocked = field.width, field.height, field.blocked
    ticks, queue = [math.inf] * (width * height), []
    for cell, at in seeds:
        if cell is not None and at < ticks[cell]:
            ticks[cell] = at
            queue.append((at, cell))
    heapq.heapify(queue)
    while queue:
        at, cell = heapq.heappop(queue)
        if at > ticks[cell]:
            continue
        i, j = cell % width, cell // width
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                a, b = i + di, j + dj
                if not (di or dj) or not (0 <= a < width and 0 <= b < height):
                    continue
                other = b * width + a
                if blocked[other] or (di and dj and (blocked[j * width + a] or blocked[b * width + i])):
                    continue
                rise = dj if forward else -dj
                on = at + G.CELL * math.hypot(di, dj * (G.UPWARD if rise > 0 else FALL if rise < 0 else 1.0)) / pace
                if on < ticks[other]:
                    ticks[other] = on
                    heapq.heappush(queue, (on, other))
    return ticks


def plans(field, targets, volleys, dear, place, moved, count, pace=PACE):
    """The `count` soonest orders by a way each: [{'ticks', 'order', 'breaks', 'throws': [{'item', 'targets', 'at', 'places'}]}].
    `targets`: {slot: (x, y)}, which stand still; `volleys`: {item: [(x, y, standing, {slot: ticks})]}; `dear`: the ticks of
    coming by each item; the fighter at `place`, free from the tick `moved`."""
    slots = sorted(targets)
    bit, full = {slot: 1 << index for index, slot in enumerate(slots)}, (1 << len(slots)) - 1
    struck = {slot: field.struck([targets[slot]]) for slot in slots}
    floors = [cell for cell, stands in enumerate(field.stands()) if stands]
    pull = min(dear.values())

    def ways(seeds):
        """Forward from some cells: the ticks to everywhere, and the same by a floor and the coming by an item there."""
        going = flood(field, seeds, pace, True)
        return going, flood(field, [(cell, going[cell] + pull) for cell in floors], pace, True)

    # Each set of targets one throw breaks, by the cell it is thrown from: the throw of the shortest longest flight.
    thrown = collections.defaultdict(dict)
    for item, rows in volleys.items():
        for x, y, standing, breaks in rows:
            breaks = {slot: ticks for slot, ticks in breaks.items() if slot in bit}
            cell = field.open_cell(x, y)
            if cell is None or not breaks:
                continue
            one = (max(breaks.values()), STANDING if standing else DRIFTING, item, breaks)
            known = thrown[tuple(sorted(breaks))].get(cell)
            if known is None or one[:3] < known[:3]:
                thrown[tuple(sorted(breaks))][cell] = one
    origin = [(field.open_cell(*place), 0.0)]
    made = {None: ways(origin), **{slot: ways([(cell, 0.0) for cell in struck[slot]]) for slot in slots}}
    toward = {slot: flood(field, [(cell, 0.0) for cell in struck[slot]], pace, False) for slot in slots}
    # Of the places a set is thrown from, those best between some target (or the start) and some other.
    throws = {}
    for key, places in thrown.items():
        for before in made:
            for after in (None, *(slot for slot in slots if slot not in key)):
                cell = min(places, key=lambda cell: made[before][1][cell] + places[cell][1] + (places[cell][0] if after is None else toward[after][cell]))
                if math.isfinite(made[before][1][cell]):
                    throws[key, cell] = places[cell]
    for _, cell in throws:
        made.setdefault(('from', cell), None)
    for node in [node for node in made if made[node] is None]:
        made[node] = ways([(node[1], 0.0)])
    steps = {}
    for node, (going, armed) in made.items():
        out = [(slot, bit[slot], min(going[cell] for cell in struck[slot]) + STRIKE, 0.0, None) for slot in slots]
        out += [(('from', cell), sum(bit[slot] for slot in key), armed[cell] + held, flight - held, (key, cell)) for (key, cell), (flight, held, *_) in throws.items()]
        steps[node] = [step for step in out if math.isfinite(step[2])]
    # The soonest ways to each set of targets, by where they leave the fighter.
    best = [{} for _ in range(full + 1)]
    best[0][None] = [(float(moved), 0.0, ())]
    for mask in sorted(range(full), key=lambda mask: bin(mask).count('1')):
        for node, labels in best[mask].items():
            for ticks, landing, path in labels:
                for goal, gained, took, late, throw in steps[node]:
                    if not gained & ~mask or (throw is None and gained & mask):
                        continue
                    at, last = ticks + took, max(landing, ticks + took + late)
                    if at > LONGEST:
                        continue
                    known = best[mask | gained].setdefault(goal, [])
                    if any(other[0] <= at and other[1] <= max(last, at) for other in known):
                        continue
                    known[:] = sorted([other for other in known if not (at <= other[0] and last <= other[1])] + [(at, last, path + ((goal, throw, at),))],
                                      key=lambda label: label[:2])[:KEPT]
    found = {}
    for ticks, landing, path in sorted((label for labels in best[full].values() for label in labels), key=lambda label: (max(label[:2]), label[0])):
        breaks, taken = {}, []
        for goal, throw, at in path:
            if throw is None:
                breaks.setdefault(goal, at)
                continue
            key, cell = throw
            _, held, item, flights = throws[throw]
            for slot, flight in flights.items():
                breaks[slot] = min(breaks.get(slot, math.inf), at - held + flight)
            x, y = field.centre(cell)
            like = [(px, py, {slot: flown[slot] for slot in key}) for px, py, _, flown in volleys[item]
                    if set(flown) >= set(key) and math.dist((px, py), (x, y)) <= ABOUT]
            taken.append({'item': item, 'targets': list(key), 'at': [x, y], 'places': like})
        order = tuple(sorted(breaks, key=lambda slot: (breaks[slot], slot)))
        if order not in found:
            found[order] = {'ticks': round(max(ticks, landing)), 'order': list(order), 'breaks': [round(breaks[slot]) for slot in order], 'throws': taken}
            if len(found) == count:
                break
    return list(found.values())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--case', type=Path, required=True)
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=LOCAL / 'extracted/files')
    parser.add_argument('--vocabulary', type=Path, required=True, help='with the throws of the course in it (throw_survey.py); read alone')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--count', type=int, default=12)
    parser.add_argument('--pace', type=float, default=PACE)
    args = parser.parse_args(argv)
    import frame_orders as O
    import route as R
    import sim as S
    origin = R.Origin(args.case)
    surveyed = pickle.loads(args.vocabulary.read_bytes()).get('throws', {}).get(origin.id)
    volleys = {item: kept.get('volleys', []) for item, kept in surveyed['items'].items()} if surveyed else {}
    found = []
    if any(volleys.values()):
        with R.RouteSession((args.build_dir / 'scene-start-probe').resolve(), args.asset_root.resolve(), origin) as session, \
                S.World(session, ticks=1500, calibrate=False) as world:
            _, _, moved, _, _, spots, track, _ = O.measure(session, world, None)
            moving = {slot for slot in track[0] if len({tuple(row[slot]) for row in track}) > 1}
            if not moving:
                found = plans(world.guide.field_at(moved), track[0], volleys, {item: way[0] for item, way in surveyed['ways'].items()}, spots[None], moved,
                              args.count, args.pace)
    args.output.write_text(json.dumps({'origin': origin.id, 'plans': found}) + '\n')
    for plan in found:
        print(json.dumps({'ticks': plan['ticks'], 'order': plan['order'], 'throws': [[throw['item'], throw['targets'], throw['at'], len(throw['places'])] for throw in plan['throws']]}))


if __name__ == '__main__':
    main()
