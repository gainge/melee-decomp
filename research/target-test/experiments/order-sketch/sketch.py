#!/usr/bin/env python3
"""An order priced as a line through the course, with no search.

Each target is given the places it is known to break from: beside it, for a hit, and wherever a survey
or a search has seen a projectile break it from, with the projectile's flight and the targets that must
be gone first. An order is then a walk from place to place, a hit costing a move and a shot only the
press: its target breaks later, while the fighter is on its way to the next. Travel is the guide's
distance between the places at one pace. The walk that ends soonest, over the choice of a place for each
target, is the order's price.

Usage: sketch.py CASE BUILD_DIR VOCABULARY [--orders FILE] (FILE: JSON [[order, ticks, label]])
"""
import argparse
import heapq
import itertools
import json
import math
from pathlib import Path
import pickle
import sys
import time

import numpy

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'native'))
import route as R       # noqa: E402
import sim as S         # noqa: E402

LOCAL = Path(__file__).resolve().parents[2] / 'local'
COARSE = 12.0       # the grain shots' places are gathered at: one place of each, its soonest
PACE = 1.1          # units of the guide's distance a tick
HIT = 14.0          # ticks a hit costs the fighter
PRESS = 17.0        # ticks a shot costs the fighter beyond its travel (the press to the projectile)
HELD = 57.0         # ticks a shot holds the fighter from acting again
START = 88          # the tick the fighter first acts at


def nodes_of(field, targets, shots, behind):
    """[(target, cells arrived at, cell left from, ticks of the fighter, ticks more to the break, mask of
    targets that must be gone)]"""
    out = []
    for slot, (x, y) in targets.items():
        cells = field.struck([(x, y)])
        centre = field.open_cell(x, y)
        out.append((slot, cells, centre if centre is not None else cells[0], HIT, 0.0, 0))
        found = {}
        for known, blocked in ((shots, False), (behind, True)):
            for (px, py, target), value in known.items():
                if target != slot:
                    continue
                ticks, mask = value if blocked else (value, 0)
                cell = field.open_cell(px, py)
                if cell is None:
                    continue
                key = (round(px / COARSE), round(py / COARSE), mask)
                if key not in found or ticks < found[key][1]:
                    found[key] = (cell, ticks, mask)
        out += [(slot, [cell], cell, PRESS, float(ticks), mask) for cell, ticks, mask in found.values()]
    return out


def distances(field, nodes, start):
    """D[a][b]: the guide's distance from where node a is left to node b; row len(nodes) is from `start`."""
    size = field.width * field.height
    leave = [node[2] for node in nodes] + [start]
    table = numpy.full((len(nodes) + 1, len(nodes)), numpy.inf)
    for index, node in enumerate(nodes):
        distance = [math.inf] * size
        for cell in node[1]:
            distance[cell] = 0.0
        field._flood(distance, [(0.0, cell) for cell in node[1]], math.inf)
        table[:, index] = [distance[cell] for cell in leave]
    return table


class Sketch:
    def __init__(self, field, targets, shots, behind, start):
        self.nodes = nodes_of(field, targets, shots, behind)
        self.slots = sorted(targets)
        self.table = distances(field, self.nodes, field.open_cell(*start)) / PACE
        self.of = {slot: numpy.array([index for index, node in enumerate(self.nodes) if node[0] == slot]) for slot in self.slots}
        self.cost = numpy.array([node[3] for node in self.nodes])
        self.flight = numpy.array([node[4] for node in self.nodes])
        self.held = numpy.array([HELD if node[4] or node[5] or node[3] == PRESS else node[3] for node in self.nodes])
        self.mask = numpy.array([node[5] for node in self.nodes])

    def price(self, order):
        """(ticks, [node of each target]) of an order: the walk through a place of each target in turn that
        ends soonest, a shot's target breaking in its own time."""
        at, clock, owed, gone, back = numpy.array([len(self.nodes)]), numpy.array([float(START)]), numpy.array([0.0]), 0, []
        busy = clock.copy()
        for slot in order:
            here = self.of[slot]
            here = here[(self.mask[here] & ~gone) == 0]
            # Under way from the last place as soon as its press is made, and able to act again only when
            # its move is over: a shot holds the fighter long past the press, and travels meanwhile.
            reach = numpy.maximum(clock[:, None] + self.table[at][:, here], busy[:, None])
            best = reach.argmin(0)
            began = reach.min(0)
            clock, busy = began + self.cost[here], began + self.held[here]
            owed = numpy.maximum(owed[best], clock + self.flight[here])
            back.append((here, best))
            at, gone = here, gone | 1 << slot
        ends = numpy.maximum(busy, owed)
        last, picks = int(ends.argmin()), []
        for here, best in reversed(back):
            picks.append(int(here[last]))
            last = int(best[last])
        return float(ends.min()), picks[::-1]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('case', type=Path)
    parser.add_argument('build_dir', type=Path)
    parser.add_argument('vocabulary', type=Path)
    parser.add_argument('--orders', type=Path)
    parser.add_argument('--every', action='store_true', help='price every order of the course and list the soonest')
    args = parser.parse_args()
    origin = R.Origin(args.case)
    with R.RouteSession((args.build_dir / 'scene-start-probe').resolve(), (LOCAL / 'extracted/files').resolve(), origin) as session:
        with S.World(session, calibrate=False) as world:
            field, targets = world.guide.field_at(130), dict(world.track[130])
            with world.root.keep() as walker:
                for _ in range(START):
                    state = walker.step((origin.neutral(),))
                start = tuple(state['position'])
    learned = pickle.loads(args.vocabulary.read_bytes())
    began = time.time()
    sketch = Sketch(field, targets, learned.get('shots', {}).get(origin.id, {}), learned.get('behind', {}).get(origin.id, {}), start)
    print(f'{len(sketch.nodes)} places, {time.time() - began:.1f} s to measure between them', file=sys.stderr)
    if args.orders:
        rows = json.loads(args.orders.read_text())
        priced = [(sketch.price(order)[0], ticks, label, order) for order, ticks, label in rows]
        for price, ticks, label, order in sorted(priced):
            print(f'{price:7.1f}  {ticks!s:>5}  {label:<18} {order}')
        for group in sorted({label.split(':')[0] for _, _, label, _ in priced}):
            pairs = [(price, ticks) for price, ticks, label, _ in priced if label.split(':')[0] == group and ticks]
            if len(pairs) > 3:
                rank = lambda values: [sorted(values).index(value) for value in values]
                a, b = rank([p for p, _ in pairs]), rank([t for _, t in pairs])
                n = len(pairs)
                print(f'{group}: {n} orders, rank correlation {1 - 6 * sum((x - y) ** 2 for x, y in zip(a, b)) / (n * (n * n - 1)):.2f}')
    if args.every:
        began, found = time.time(), []
        for order in itertools.permutations(sketch.slots):
            found.append((sketch.price(order)[0], order))
        found.sort()
        print(f'every order priced in {time.time() - began:.0f} s', file=sys.stderr)
        for price, order in found[:25]:
            print(f'{price:7.1f}  {list(order)}')
        json.dump([[price, list(order)] for price, order in found[:2000]], open('every.json', 'w'))


if __name__ == '__main__':
    main()
