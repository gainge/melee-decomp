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
import multiprocessing
import os
from pathlib import Path
import pickle
import sys
import time

import numpy

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'native'))
import frame_beam as F  # noqa: E402
import geometry as G    # noqa: E402
import route as R       # noqa: E402
import sim as S         # noqa: E402

LOCAL = Path(__file__).resolve().parents[2] / 'local'
COARSE = 12.0       # the grain shots' places are gathered at: one place of each, its soonest
HIT = 14.0          # ticks a hit costs the fighter
PRESS = 17.0        # ticks a shot costs the fighter beyond its travel (the press to the projectile)
HELD = 57.0         # ticks a shot holds the fighter from acting again
START = 88          # the tick the fighter first acts at


def nodes_of(field, targets, shots, behind, volleys):
    """([(target, cells arrived at, cell left from, ticks of the fighter, ticks more to the break, mask of
    targets that must be gone, whether it is a shot)], {(node, node)}: the shots of two targets that are
    one shot, fired from one place and breaking both)."""
    out, group = [], {}
    for slot, (x, y) in targets.items():
        cells = field.struck([(x, y)])
        centre = field.open_cell(x, y)
        out.append((slot, cells, centre if centre is not None else cells[0], HIT, 0.0, 0, False))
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
        for key, (cell, ticks, mask) in found.items():
            group.setdefault(key[:2], []).append(len(out))
            out.append((slot, [cell], cell, PRESS, float(ticks), mask, True))
    # One press at one place that a survey or a search saw break both (`volleys`: {(x, y): {targets}}): the
    # second target is the first's shot. Each target's places are kept apart, and two targets that break
    # from one place are not thereby one press's: counted so, a jolt, a Thunder and a hit from one floor
    # were a single move that broke four targets, and every order came to 350 ticks.
    paired = {}
    for (px, py), sets in volleys.items():
        paired.setdefault((round(px / COARSE), round(py / COARSE)), set()).update(
            (a, b) for together in sets for a in together for b in together if a != b)
    one = {(m, n) for key, members in group.items() for m in members for n in members
           if m != n and (out[m][0], out[n][0]) in paired.get(key, ())}
    return out, one


def flood(field, seeds, across, up, down, levels, stands):
    """The ticks to the nearest of `seeds` from every open cell with each climb left (cell * levels + cells
    of climb left), at the fighter's own speeds: a cell across, up and down each take what the fighter
    takes over them, and a step that is both takes the longer of the two, since it moves both ways at once.
    A cell climbed spends one of the cells of climb the fighter has, which standing on a floor gives back.

    The guide's distance counts a unit of climb as a unit and a half of level ground, which at one pace
    made the forty ticks of a jump to a target sixty units up a hundred and forty: the sketch took every
    high target by a shot from below and never by the jump the record takes it with. And a climb with no
    end to it made a target over open air as near as one over a floor: on Link's course the sketch led
    Mario sixty units up from under a target, and the search of that order spent 264 ticks there."""
    width, height, blocked = field.width, field.height, field.blocked
    ticks, top = [math.inf] * (width * height * levels), levels - 1
    queue = []
    for cell in seeds:
        for left in range(levels):
            ticks[cell * levels + left] = 0.0
            queue.append((0.0, cell * levels + left))
    heapq.heapify(queue)
    # (Outward from the seeds: a step from `neighbour` to `cell` climbs when the cell lies above it.)
    moves = [(di, dj, max(abs(di) * across, up if dj < 0 else down if dj > 0 else 0.0)) for di in (-1, 0, 1) for dj in (-1, 0, 1) if di or dj]
    while queue:
        d, state = heapq.heappop(queue)
        if d > ticks[state]:
            continue
        cell, left = divmod(state, levels)
        if left == top and stands[cell]:
            for less in range(cell * levels, cell * levels + top):
                if d < ticks[less]:
                    ticks[less] = d
                    heapq.heappush(queue, (d, less))
        i, j = cell % width, cell // width
        for di, dj, step in moves:
            ni, nj = i + di, j + dj
            if not (0 <= ni < width and 0 <= nj < height):
                continue
            neighbour = nj * width + ni
            if blocked[neighbour] or (di and dj and (blocked[j * width + ni] or blocked[nj * width + i])):
                continue
            before = left + 1 if dj < 0 else left
            if before > top:
                continue
            at = neighbour * levels + before
            if d + step < ticks[at]:
                ticks[at] = d + step
                heapq.heappush(queue, (d + step, at))
    return ticks


FLOODING = None     # what a pool's makers flood with: theirs from the fork that made them


def _flooded(index):
    field, nodes, leave, across, up, down, levels, stands = FLOODING
    ticks = flood(field, nodes[index][1], across, up, down, levels, stands)
    return [ticks[cell * levels + left] for cell, left in leave]


def distances(field, nodes, start, speeds, climb):
    """T[a][b]: the ticks from where node a is left to node b; row len(nodes) is from `start`. `speeds` are
    the units a tick the fighter makes across, up and down, and `climb` the units it can rise off a floor.
    A place on a floor is left with the whole climb, and one in the air with half of it."""
    global FLOODING
    across, up, down = (G.CELL / speed for speed in speeds)
    levels, stands = int(climb / G.CELL) + 1, field.stands()
    leave = [(cell, levels - 1 if stands[cell] else levels // 2) for cell in [node[2] for node in nodes] + [start]]
    FLOODING = (field, nodes, leave, across, up, down, levels, stands)
    with multiprocessing.get_context('fork').Pool(min(24, os.cpu_count() or 1)) as makers:
        columns = makers.map(_flooded, range(len(nodes)), chunksize=4)
    FLOODING = None
    return numpy.array(columns).T


def speeds_of(world, start):
    """(across, up, down): the units a tick the fighter makes from where it first acts, run and then
    drifted across; in a jump to its top; and falling as fast as it can."""
    origin = world.origin
    neutral, far = origin.neutral(), 0.0
    for stick in ((127, 0), (-127, 0)):
        with world.root.keep() as walker:
            for _ in range(start):
                state = walker.step((neutral,))
            x0 = state['position'][0]
            for _ in range(40):
                state = walker.step((origin.pad((), stick),))
            far = max(far, abs(state['position'][0] - x0))
    with world.root.keep() as walker:
        for _ in range(start):
            state = walker.step((neutral,))
        y0, top, took, fell = state['position'][1], 0.0, 0, 0.0
        for tick in range(1, 90):
            state = walker.step((origin.pad(('X',)) if not fell else origin.pad((), (0, -127)),))
            if state['position'][1] - y0 > top:
                top, took = state['position'][1] - y0, tick
            elif top and state['ground_or_air']:
                fell = max(fell, -state['velocity'][1])
    return far / 40.0, top / max(1, took), fell or 2.0


class Sketch:
    def __init__(self, field, targets, shots, behind, start, speeds, climb, volleys=None):
        self.nodes, one = nodes_of(field, targets, shots, behind, volleys or {})
        self.slots = sorted(targets)
        self.table = distances(field, self.nodes, field.open_cell(*start), speeds, climb)
        self.of = {slot: numpy.array([index for index, node in enumerate(self.nodes) if node[0] == slot]) for slot in self.slots}
        self.cost = numpy.array([node[3] for node in self.nodes])
        self.flight = numpy.array([node[4] for node in self.nodes])
        self.held = numpy.array([HELD if node[6] else node[3] for node in self.nodes])
        self.mask = numpy.array([node[5] for node in self.nodes])
        self.one = numpy.zeros((len(self.nodes) + 1, len(self.nodes)), dtype=bool)
        for m, n in one:
            self.one[m, n] = True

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
            reach = numpy.maximum(clock[:, None] + self.table[at][:, here], busy[:, None]) + self.cost[here]
            # (Or no move at all: the shot just made is this target's too, where one press there breaks both.)
            one = self.one[at][:, here]
            reach = numpy.where(one, clock[:, None], reach)
            best = reach.argmin(0)
            shared = one[best, numpy.arange(len(here))]
            clock = reach.min(0)
            busy = numpy.where(shared, busy[best], clock - self.cost[here] + self.held[here])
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
            global START, PRESS, HELD
            with world.root.keep() as walker:
                # (Where and when the fighter first takes input: the course holds it still until then.)
                state, START = walker.state, 0
                while state['input_disabled'] and START < 400:
                    state, START = walker.step((origin.neutral(),)), START + 1
                start = tuple(state['position'])
            speeds = speeds_of(world, START)
            climb = sum(F.climbing(world)[0])
            print('speeds across, up, down:', [round(speed, 2) for speed in speeds], 'climb off a floor:', round(climb, 1), file=sys.stderr)
    learned = pickle.loads(args.vocabulary.read_bytes())
    commit = learned.get('commit', {}).get(origin.id, {})
    PRESS, HELD = float(commit.get('lead', PRESS)), float(commit.get('held', HELD))
    print(f'first acts at tick {START}; a shot is out {PRESS:.0f} ticks after its press and holds the fighter {HELD:.0f}', file=sys.stderr)
    began = time.time()
    sketch = Sketch(field, targets, learned.get('shots', {}).get(origin.id, {}), learned.get('behind', {}).get(origin.id, {}), start, speeds, climb,
                    learned.get('volleys', {}).get(origin.id, {}))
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
