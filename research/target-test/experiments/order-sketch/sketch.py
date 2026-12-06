#!/usr/bin/env python3
"""An order priced as a line through the course, with no search.

Each target is given the places it is known to break from: beside it, for a hit, and wherever a survey
or a search has seen a projectile break it from, with the projectile's flight and the targets that must
be gone first. An order is then a walk from place to place, a hit costing a move and a shot holding the
fighter for its move while it travels on: its target breaks later. Travel is in ticks at the fighter's
own speeds, with the climb it has off a floor. The walk that ends soonest, over the choice of a place
for each target, is the order's price.

A course that moves is walked as it moves. A target on a cycle has a place for each part of its cycle,
good only then: a walk that comes early waits for it. And the way between two places is that of the
lines as they stand when the fighter sets out.

Usage: sketch.py CASE BUILD_DIR VOCABULARY [--orders FILE] [--every] (FILE: JSON [[order, ticks, label]])
"""
import argparse
import hashlib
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
import shot_survey as SS    # noqa: E402
import sim as S         # noqa: E402

LOCAL = Path(__file__).resolve().parents[2] / 'local'
COARSE = 12.0       # the grain shots' places are gathered at: one place of each, its soonest
HIT = 14.0          # ticks a hit costs the fighter
PARTS = 10          # parts a moving target's cycle is walked in (shot_survey.STEPS)
FIELDS = 6          # arrangements of a course's lines the ways are measured in, at the most: its commonest


class Node:
    """A place a target breaks from: the cells arrived at, the cell left from, the ticks of the fighter
    until it is under way again and until it can act again, the ticks more to the break, the targets
    that must be gone, and for a target on a cycle the part of the cycle the move may begin in."""

    def __init__(self, slot, cells, leave, cost, held, flight, mask=0, shot=False, cycle=(0, 0, 0), source=None):
        self.slot, self.cells, self.leave, self.cost, self.held, self.flight = slot, cells, leave, cost, held, flight
        self.mask, self.shot, self.cycle, self.source = mask, shot, cycle, source


def gathered(field, slot, places, press, held, cycle=None):
    """A target's shots as nodes, one of each coarse place and set of targets in its way, its soonest:
    `places` is [(x, y, ticks from the projectile to the break, mask, (press, held) of its special or
    None for the fighter's first)], `cycle` (period, when the break may come, for how long) for a target
    that moves. A special holds the fighter its own while, so one place keeps a shot of each."""
    found = {}
    for px, py, ticks, mask, cost in places:
        cell = field.open_cell(px, py)
        key = (round(px / COARSE), round(py / COARSE), mask, cost or (press, held))
        if cell is not None and (key not in found or ticks < found[key][1]):
            found[key] = (cell, ticks, mask)
    out = []
    for key, (cell, ticks, mask) in found.items():
        press, held = key[3]
        # (The press may begin in the part of the cycle that lands the break in its own.)
        begin = (cycle[0], (cycle[1] - press - ticks) % cycle[0], cycle[2]) if cycle else (0, 0, 0)
        out.append((key[:2], Node(slot, [cell], cell, press, held, float(ticks), mask, True, begin)))
    return out


def nodes_of(field, track, first, periods, shots, behind, windows, volleys, press, held, aims=None, specials=None):
    """([Node], {(node, node)}: the shots of two targets that are one shot, fired from one place and
    breaking both)."""
    out, group = [], {}
    for slot, (x, y) in track[first].items():
        if slot in periods:
            period = periods[slot]
            step = max(1, period // PARTS)
            for part in range(0, period, step):
                # Beside the target where it is in the middle of this part of its cycle, and then only.
                at = track[min(len(track) - 1, first + (part + step // 2 - first) % period)][slot]
                cells = field.struck([at])
                centre = field.open_cell(*at)
                out.append(Node(slot, cells, centre if centre is not None else cells[0], HIT, HIT, 0.0, cycle=(period, part, step)))
                # (A survey's ticks for a target that moves are from the press: shot_survey.survey.)
                places = [(px, py, max(0.0, ticks - press), 0, None) for px, py, ticks in windows.get(slot, {}).get('phases', {}).get(part // step, ())]
                for key, node in gathered(field, slot, places, press, held, (period, part, step)):
                    group.setdefault(key, []).append(len(out))
                    out.append(node)
            continue
        cells = field.struck([(x, y)])
        centre = field.open_cell(x, y)
        out.append(Node(slot, cells, centre if centre is not None else cells[0], HIT, HIT, 0.0))
        # A survey's shots by the special that fired each, which costs the fighter its own while; a
        # search's own, of no known special, as the fighter's first.
        aimed = {key: by for key, by in (aims or {}).items() if key[2] == slot}
        places = [(px, py, entry[0], entry[5], (float(specials[special]['lead']), float(specials[special]['held'])))
                  for (px, py, _), by in aimed.items() for special, entry in by.items()]
        places += [(px, py, ticks, 0, None) for (px, py, target), ticks in shots.items() if target == slot and (px, py, target) not in aimed]
        places += [(px, py, ticks, mask, None) for (px, py, target), (ticks, mask) in behind.items() if target == slot and (px, py, target) not in aimed]
        for key, node in gathered(field, slot, places, press, held):
            group.setdefault(key, []).append(len(out))
            out.append(node)
    # One press at one place that a survey or a search saw break both (`volleys`: {(x, y): {targets}}): the
    # second target is the first's shot. Each target's places are kept apart, and two targets that break
    # from one place are not thereby one press's: counted so, a jolt, a Thunder and a hit from one floor
    # were a single move that broke four targets, and every order came to 350 ticks.
    paired = {}
    for (px, py), sets in volleys.items():
        paired.setdefault((round(px / COARSE), round(py / COARSE)), set()).update(
            (a, b) for together in sets for a in together for b in together if a != b)
    # (And by one special: a jolt and a Thunder from one place are two presses.)
    one = {(m, n) for key, members in group.items() for m in members for n in members
           if m != n and (out[m].slot, out[n].slot) in paired.get(key, ()) and (out[m].cost, out[m].held) == (out[n].cost, out[n].held)}
    return out, one


def flood(field, seeds, across, up, down, levels, stands):
    """The ticks to the nearest of `seeds` from every open cell with each climb left (cell * levels + cells
    of climb left), at the fighter's own speeds: a cell across, up and down each take what the fighter
    takes over them, and a step that is both takes the longer of the two, since it moves both ways at once.
    A cell climbed spends one of the cells of climb the fighter has, which standing on a floor gives back.

    The guide's distance counts a unit of climb as a unit and a half of level ground, which at one pace
    made the forty ticks of a jump to a target sixty units up a hundred and forty: the sketch took every
    high target by a shot from below and never by the jump the record takes it with."""
    width, height, blocked = field.width, field.height, field.blocked
    ticks, top = [math.inf] * (width * height * levels), levels - 1
    queue = []
    for cell in seeds:
        if blocked[cell]:
            continue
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


def _flooded(job):
    which, index = job
    fields, nodes, leave, across, up, down, levels = FLOODING
    field = fields[which]
    stands = field.stands()
    # Places are cells of the first arrangement's grid, and a grid is laid over its own lines' bounds:
    # where a line moves out past them the grid begins somewhere else, and a cell's number is another place.
    here = (lambda cell: cell) if field is fields[0] else (lambda cell: field.cell(*fields[0].centre(cell)))
    ticks = flood(field, [cell for cell in map(here, nodes[index].cells) if cell is not None], across, up, down, levels, stands)
    return [ticks[cell * levels + (levels - 1 if stands[cell] else levels // 2)] if cell is not None and not field.blocked[cell] else math.inf
            for cell in map(here, leave)]


def distances(fields, nodes, start, speeds, climb):
    """T[k][a][b]: the ticks from where node a is left to node b with the lines of arrangement k; row
    len(nodes) is from `start`. `speeds` are the units a tick the fighter makes across, up and down, and
    `climb` the units it can rise off a floor. A place on a floor is left with the whole climb, and one in
    the air with half of it."""
    global FLOODING
    across, up, down = (G.CELL / speed for speed in speeds)
    levels = int(climb / G.CELL) + 1
    leave = [node.leave for node in nodes] + [start]
    FLOODING = (fields, nodes, leave, across, up, down, levels)
    jobs = [(which, index) for which in range(len(fields)) for index in range(len(nodes))]
    with multiprocessing.get_context('fork').Pool(min(28, os.cpu_count() or 1)) as makers:
        columns = makers.map(_flooded, jobs, chunksize=4)
    FLOODING = None
    return numpy.array(columns).reshape(len(fields), len(nodes), len(leave)).transpose(0, 2, 1)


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


SOON = 8            # ticks sooner than a shot is known to take that a break may still be its
NEAR = 30.0         # units from a target within which the move that broke it was a hit


def legs_of(walker, pads, track, periods, press, fires):
    """What a searched route did, as the sketch would say it: [(target, where the fighter was when it made
    the move that broke it, the tick it began the move, the tick the target broke, whether it was a
    shot)], in the order the moves were made.

    A move is a hit where the fighter is beside the target as it breaks. Otherwise it is the last
    projectile of its own to appear, before the break, at a place the target is known to break from
    (`fires(target, x, y)`), begun `press` ticks sooner; a break that no such projectile answers for is
    left out, and the route's ways on either side of it with it. With two projectiles out, the last to
    appear is not the one that broke the target: taken so, a Thunder cast as a jolt came in was the
    jolt's target's too, from where no shot reaches it."""
    places, appeared, breaks, mask, items = [tuple(walker.state['position'])], [], [], walker.state['broken_targets'], walker.state['own_items']
    for tick, pad in enumerate(pads, 1):
        state = walker.step((pad,))
        places.append(tuple(state['position']))
        if state['own_items'] > items:
            appeared.append(tick)
        items = state['own_items']
        new = state['broken_targets'] & ~mask
        breaks += [(slot, tick) for slot in range(new.bit_length()) if new >> slot & 1]
        mask = state['broken_targets']
        if state['terminal']:
            break
    out = []
    for slot, tick in breaks:
        target = track[min(tick, len(track) - 1)][slot]
        if math.dist(places[tick], target) <= NEAR:
            out.append((slot, places[tick], tick - HIT, tick, False))
            continue
        # (And no sooner after it than a shot from there is known to take: a later projectile from a place
        # the target does break from, out for a tenth of that, is another's.)
        fired = [at for at in appeared if at <= tick and tick - at >= fires(slot, *places[at]) - SOON]
        if fired:
            began = max(0, fired[-1] - int(press))
            out.append((slot, places[began], began, tick, True))
        else:
            out.append((slot, None, tick, tick, True))
    return sorted(out, key=lambda leg: (leg[2], leg[3]))


class Sketch:
    def __init__(self, case, build_dir, vocabulary, log=lambda *_: None, routes=()):
        origin = R.Origin(Path(case))
        with R.RouteSession((Path(build_dir) / 'scene-start-probe').resolve(), (LOCAL / 'extracted/files').resolve(), origin) as session:
            with S.World(session, calibrate=False) as world:
                with world.root.keep() as walker:
                    # (Where and when the fighter first takes input: the course holds it still until then.)
                    state, self.start = walker.state, 0
                    while state['input_disabled'] and self.start < 400:
                        state, self.start = walker.step((origin.neutral(),)), self.start + 1
                    start = tuple(state['position'])
                speeds, climb = speeds_of(world, self.start), sum(F.climbing(world)[0])
                track, first = list(world.track), max(self.start, 130)
                periods = SS.periods(track, first)
                # The course's lines as they stand through the run: its commonest arrangements, and for
                # each tick the one of those that stands then (or stood last).
                samples, spans = world.guide.samples, {}
                for index, (began, field) in enumerate(samples):
                    until = samples[index + 1][0] if index + 1 < len(samples) else len(track)
                    spans[id(field)] = spans.get(id(field), 0) + until - began
                # (Evenly through the run where there are more than are kept: a line that moves all the
                # while stands differently at every sample, and the first few of those are its start alone.)
                distinct = list(dict.fromkeys(id(field) for _, field in samples))
                kept = [distinct[round(index * (len(distinct) - 1) / max(1, FIELDS - 1))] for index in range(min(FIELDS, len(distinct)))]
                kept = list(dict.fromkeys(kept))
                fields = [next(field for _, field in samples if id(field) == key) for key in kept]
                when = {key: next(began for began, field in samples if id(field) == key) for key in distinct}
                self.standing = numpy.zeros(len(track) + 1, dtype=int)
                for began, field in samples:
                    self.standing[began:] = min(range(len(kept)), key=lambda index: abs(when[kept[index]] - when[id(field)]))
                press = float(pickle.loads(Path(vocabulary).read_bytes()).get('commit', {}).get(origin.id, {}).get('lead', 17))
                told = pickle.loads(Path(vocabulary).read_bytes())
                where = {}
                for name in ('shots', 'behind'):
                    for (px, py, target), value in told.get(name, {}).get(origin.id, {}).items():
                        key, ticks = (target, round(px / COARSE), round(py / COARSE)), value if name == 'shots' else value[0]
                        where[key] = min(ticks, where.get(key, ticks))
                for target, entry in told.get('windows', {}).get(origin.id, {}).items():
                    for found in entry['phases'].values():
                        for px, py, ticks in found:
                            key = (target, round(px / COARSE), round(py / COARSE))
                            where[key] = min(ticks - press, where.get(key, ticks - press))
                # The least ticks a shot from about a place is known to take to a target: endless where none is.
                fires = lambda target, px, py: min((where.get((target, round(px / COARSE) + dx, round(py / COARSE) + dy), math.inf)
                                                    for dx in (-1, 0, 1) for dy in (-1, 0, 1)))
                walked = []
                for path in routes:
                    with world.root.keep() as walker:
                        walked.append(legs_of(walker, R.load_route(Path(path), origin).pads, track, periods, press, fires))
        learned = pickle.loads(Path(vocabulary).read_bytes())
        pick = lambda name: learned.get(name, {}).get(origin.id, {})
        press, held = float(pick('commit').get('lead', 17)), float(pick('commit').get('held', 57))
        self.field, self.targets = fields[0], dict(track[first])
        self.nodes, one = nodes_of(fields[0], track, first, periods, pick('shots'), pick('behind'), pick('windows'), pick('volleys'), press, held,
                                    pick('aims'), pick('commit').get('specials'))
        log(f'first acts at tick {self.start}; speeds across, up, down {[round(speed, 2) for speed in speeds]}, climb off a floor {climb:.0f}; '
            f'a shot is out {press:.0f} ticks after its press and holds the fighter {held:.0f}; targets that move {sorted(periods)}; '
            f'{len(fields)} of {len(spans)} arrangements of the lines; {len(self.nodes)} places')
        # What searched routes did: each move of theirs a place of its target's, with the break as it came,
        # and from the place of the move before it the ticks the route took between the two (self.known).
        # The ways the sketch measures are a fighter's speeds over open cells; a route's are what the
        # fighter did, and stand for every order that goes the same way between the same two targets.
        learned_legs = []
        for source, legs in enumerate(walked):
            last = None
            for slot, place, began, broke, shot in legs:
                cell = fields[0].open_cell(*place) if place is not None else None
                if cell is None:
                    last = None
                    continue
                period = periods.get(slot, 0)
                step = max(1, period // PARTS) if period else 0
                cycle = (period, (began - step // 2) % period, step) if period else (0, 0, 0)
                cost = press if shot else HIT
                self.nodes.append(Node(slot, [cell], cell, cost, held if shot else HIT, float(max(0.0, broke - began - cost)), 0, shot, cycle, source))
                learned_legs.append((source, last, len(self.nodes) - 1, began))
                last = (slot, cell, began)
        self.slots = sorted(track[first])
        # (The ways are a minute and a half of thirty cores to measure, and the same until the vocabulary learns.)
        kept = LOCAL / 'sketch' / (hashlib.sha256(Path(vocabulary).read_bytes() + origin.id.encode() + repr((speeds, climb, len(fields), [str(path) for path in routes], [(node.slot, node.leave) for node in self.nodes])).encode()).hexdigest()[:16] + '.npy')
        if kept.exists():
            self.table = numpy.load(kept)
        else:
            self.table = distances(fields, self.nodes, fields[0].open_cell(*start), speeds, climb)
            kept.parent.mkdir(exist_ok=True)
            numpy.save(kept, self.table)
        self.of = {slot: numpy.array([index for index, node in enumerate(self.nodes) if node.slot == slot]) for slot in self.slots}
        self.cost = numpy.array([node.cost for node in self.nodes])
        self.flight = numpy.array([node.flight for node in self.nodes])
        self.held = numpy.array([node.held for node in self.nodes])
        self.mask = numpy.array([node.mask for node in self.nodes])
        self.period = numpy.array([float(node.cycle[0]) for node in self.nodes])
        self.opens = numpy.array([float(node.cycle[1]) for node in self.nodes])
        self.open = numpy.array([float(node.cycle[2]) for node in self.nodes])
        self.one = numpy.zeros((len(self.nodes) + 1, len(self.nodes)), dtype=bool)
        for m, n in one:
            self.one[m, n] = True
        self.source = numpy.array([-1 if node.source is None else node.source for node in self.nodes])
        # The climb from each place to each other, in ticks: a move that holds the fighter lets it drift
        # and fall on its way meanwhile, and climb only when it is over. (A Thunder at the right of
        # Samus's course priced as travelling up and across the course while it was cast put target 2,
        # sixty units higher, eleven ticks after it.)
        high = numpy.array([fields[0].centre(node.leave)[1] for node in self.nodes] + [start[1]])
        self.rise = numpy.maximum(0.0, high[None, :-1] - high[:, None]) / speeds[1]
        self.known = {}     # by route: (m, n, the ticks from the move at m beginning to the move at n beginning)
        width = fields[0].width
        near = lambda a, b: math.hypot((a % width - b % width) * G.CELL, (a // width - b // width) * G.CELL) <= 1.5 * COARSE
        for source, last, n, began in learned_legs:
            if last is None:
                self.known.setdefault(source, []).append((len(self.nodes), n, began - self.start))
                continue
            slot, cell, before = last
            for m in self.of[slot]:
                if near(self.nodes[m].leave, cell):
                    self.known.setdefault(source, []).append((int(m), n, began - before))
        self.legs = numpy.full((len(self.nodes) + 1, len(self.nodes)), numpy.inf)
        self.learn()

    def learn(self, without=None):
        """Take the searched routes' own ticks between their moves, all but `without`'s (a route left out to
        see what the others say of its order)."""
        self.without = without
        self.legs[:] = numpy.inf
        for source, rows in self.known.items():
            if source != without:
                for m, n, ticks in rows:
                    self.legs[m, n] = min(self.legs[m, n], ticks)

    def cost_of(self, at):
        return numpy.where(at < len(self.nodes), self.cost[numpy.minimum(at, len(self.nodes) - 1)], 0.0)

    def begun(self):
        """A walk with no target taken: (the nodes it may stand at, the tick each is reached, the tick the
        fighter can next act there, the last break owed by a shot in flight, the targets gone)."""
        clock = numpy.array([float(self.start)])
        return numpy.array([len(self.nodes)]), clock, clock.copy(), numpy.array([0.0]), 0

    def step(self, walk, slot):
        """A walk gone on to a target: the walk after it, and for each place of the target (the places, the
        place before each, when its move begins, when it breaks, whether it is the move before's)."""
        at, clock, busy, owed, gone = walk
        here = self.of[slot]
        here = here[((self.mask[here] & ~gone) == 0) & (self.source[here] != (-2 if self.without is None else self.without))]
        # Under way from the last place as soon as its press is made, by the lines as they then stand,
        # and able to act again only when its move is over: a shot holds the fighter long past the
        # press, and travels meanwhile.
        lines = self.standing[numpy.minimum(numpy.nan_to_num(clock, posinf=0.0), len(self.standing) - 1).astype(int)]
        began = numpy.maximum(clock[:, None] + self.table[lines[:, None], at[:, None], here[None, :]], busy[:, None] + self.rise[at][:, here])
        # (Or as a searched route went between the two: from its move there beginning to its move here.)
        began = numpy.minimum(began, (clock - self.cost_of(at))[:, None] + self.legs[at][:, here])
        # A target on a cycle: the move waits for the part of the cycle it is good in.
        period = self.period[here]
        if period.any():
            turns = numpy.where(period > 0, period, 1.0)
            late = (began - self.opens[here]) % turns
            began = began + numpy.where((period > 0) & (late >= self.open[here]), turns - late, 0.0)
        reach = began + self.cost[here]
        # (Or no move at all: the shot just made is this target's too, where one press there breaks both.)
        one = self.one[at][:, here]
        reach = numpy.where(one, clock[:, None], reach)
        best = reach.argmin(0)
        shared = one[best, numpy.arange(len(here))]
        clock = reach.min(0)
        busy = numpy.where(shared, busy[best], clock - self.cost[here] + self.held[here])
        owed = numpy.maximum(owed[best], clock + self.flight[here])
        return (here, clock, busy, owed, gone | 1 << slot), (here, best, clock - self.cost[here], clock + self.flight[here], shared)

    def price(self, order):
        """(ticks, [node of each target], [the tick each move begins]) of an order: the walk through a
        place of each target in turn that ends soonest, a shot's target breaking in its own time."""
        walk, back = self.begun(), []
        for slot in order:
            walk, row = self.step(walk, slot)
            back.append(row)
        ends = numpy.maximum(walk[2], walk[3])
        last, picks = int(ends.argmin()), []
        for here, best, began, breaks, shared in reversed(back):
            picks.append((int(here[last]), float(began[last]), float(breaks[last]), bool(shared[last])))
            last = int(best[last])
        return float(ends.min()), picks[::-1]

    def soonest(self, first, keep):
        """The `keep` soonest orders that begin with `first`, [(ticks, order)].

        Orders that begin alike are one walk as far as they agree, and a walk only grows later: one whose
        soonest place is already past the last order worth keeping is given up with every order that
        begins as it does. The nearest target next is tried first, so that the bar is set low early."""
        found = []

        def go(walk, order, left):
            if not left:
                ticks = float(numpy.maximum(walk[2], walk[3]).min())
                if len(found) < keep:
                    heapq.heappush(found, (-ticks, order))
                elif -ticks > found[0][0]:
                    heapq.heapreplace(found, (-ticks, order))
                return
            ahead = sorted(((self.step(walk, slot)[0], slot) for slot in left), key=lambda pair: float(pair[0][1].min()))
            for after, slot in ahead:
                if len(found) == keep and float(after[1].min()) >= -found[0][0]:
                    break
                go(after, order + (slot,), left - {slot})

        go(self.step(self.begun(), first)[0], (first,), frozenset(self.slots) - {first})
        return sorted((-ticks, order) for ticks, order in found)


SKETCH = None       # the sketch a pool's workers price with: theirs from the fork that made them


def soonest_from(job):
    return SKETCH.soonest(*job)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('case', type=Path)
    parser.add_argument('build_dir', type=Path)
    parser.add_argument('vocabulary', type=Path)
    parser.add_argument('--orders', type=Path)
    parser.add_argument('--learn', type=Path, nargs='*', default=[], help='searched routes whose own ways between their moves are taken')
    parser.add_argument('--leave', action='store_true',
                        help='with --orders and --learn: an order whose row names its route (a fourth entry, an index into --learn) '
                             'is priced with that route left out')
    parser.add_argument('--plans', type=Path, help='a folder each walked order\'s plan is written to, for frame_beam --plan')
    parser.add_argument('--every', action='store_true', help='price every order of the course and list the soonest')
    parser.add_argument('--walk', type=lambda text: [int(slot) for slot in text.split(',')], nargs='*', default=[],
                        help='orders whose walks are shown, place by place')
    args = parser.parse_args()
    began = time.time()
    sketch = Sketch(args.case, args.build_dir, args.vocabulary, lambda text: print(text, file=sys.stderr), args.learn)
    print(f'{time.time() - began:.1f} s to measure the ways', file=sys.stderr)
    for order in args.walk:
        price, picks = sketch.price(order)
        print(order, round(price, 1))
        if args.plans:
            args.plans.mkdir(parents=True, exist_ok=True)
            plan = {slot: [*sketch.field.centre(sketch.nodes[index].leave), sketch.nodes[index].shot] for slot, (index, *_) in zip(order, picks)}
            (args.plans / ('-'.join(map(str, order)) + '.json')).write_text(json.dumps(plan))
        for slot, (index, begins, breaks, shared) in zip(order, picks):
            node = sketch.nodes[index]
            x, y = sketch.field.centre(node.leave)
            print(f'  target {slot}: {"shot" if node.shot else "hit "} from ({x:.0f},{y:.0f}) begins {begins:4.0f} breaks {breaks:4.0f}'
                  + (' (the same shot)' if shared else '') + (f' (in its cycle of {node.cycle[0]} from {node.cycle[1]})' if node.cycle[0] else ''))
    if args.orders:
        rows = json.loads(args.orders.read_text())
        priced = []
        for order, ticks, label, *route in rows:
            sketch.learn(route[0] if route and args.leave else None)
            priced.append((sketch.price(order)[0], ticks, label, order))
        sketch.learn()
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
        global SKETCH
        SKETCH, began = sketch, time.time()
        with multiprocessing.get_context('fork').Pool(len(sketch.slots)) as pool:
            found = [row for rows in pool.map(soonest_from, [(first, 2000) for first in sketch.slots]) for row in rows]
        found.sort()
        print(f'every order priced in {time.time() - began:.0f} s', file=sys.stderr)
        for price, order in found[:25]:
            print(f'{price:7.1f}  {list(order)}')
        json.dump([[price, list(order)] for price, order in found[:2000]], open('every.json', 'w'))


if __name__ == '__main__':
    main()
