#!/usr/bin/env python3
"""Archive route search: a Go-Explore-style search over kept snapshots.

The archive bins states by which targets are broken and a coarse fighter state
(position cell, ground or air, jumps used, own live items, facing, motion), and keeps the
earliest state reaching each bin together with its route. Each round picks bins,
restores each one's kept snapshot (route_server.c 'K') and branches random
macros from it: one to three moves, each a press (jump, attack, c-stick, special,
shield, or nothing) with a stick direction from the technique vocabulary, then a
stick hold; some open with a technique the bin's state allows (techniques.py),
timed from the fighter's own jump squat. Every branch's end
state (and intermediate arrivals with --checkpoints) is offered back to the archive; a completion that beats the best route
replaces it. A new bin ahead of the best route's nearby states with the same
broken targets also tries the best route's remaining inputs from the nearest of
them (a splice), so an improvement partway through is carried to completion.

Each pick chooses a count of broken targets, mostly the deepest reached, then a
bin with that count, favouring an early tick plus the travel time to the nearest unbroken
target (targets move with the stage alone, so one neutral run tracks them) and
bins picked less often. Every depth of the route is explored, an earlier state at
one depth is carried to the next, and expansion leans toward the next target. Only completion time is scored; techniques and
quirks are moves to try, never rewards. Seed routes put every state along them in
the archive, so search starts from the best route known; each new best is trimmed
(trim.py) and seeded the same way.

Results are reproducible for a seed and worker count: branches run in parallel,
but rounds process their results in a fixed order. A native stop scores nothing
and is kept as an example, since it marks a path the port does not support yet.
Found routes are native predictions until their capture matches
(route_capture.py submit).
"""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
import json
import math
import os
from pathlib import Path
import random
from time import perf_counter

import route as R
from dtm_intake import ROOT, require
import techniques as T
import navigation
from geometry import CELL as GUIDE_CELL, Guide
from trim import trim

COMPLETED = 6
CSTICK = [(80, 0), (-80, 0), (0, 80), (0, -80)]
PRESSES = ('none', 'jump', 'attack', 'cstick', 'special', 'shield')
# Stick directions come from the technique vocabulary, weighted toward the
# cardinals and diagonals over the shallow angles.
DIRECTIONS = [T.STICKS[name] for name in ['neutral'] + [n for n in T.CARDINALS for _ in range(3)] +
              [n for n in T.DIAGONALS for _ in range(2)] + list(T.SHALLOW)]
# Ticks a strike holds after its press, long enough for the hit to land.
STRIKE_HOLD = 20
# The share of macros that open with a state-triggered move (Moves.triggered).
TRIGGERED_SHARE = 0.4
# The share of macros that open with a technique from the bin's own state.
TECHNIQUE_SHARE = 0.35
# How picks split between policies (Archive.select), normally and once the
# deepest progress has stalled for STALL_ROUNDS rounds.
SHARES = {'guided': 0.5, 'flood': 0.25, 'novel': 0.25}
STALLED_SHARES = {'guided': 0.2, 'flood': 0.3, 'novel': 0.5}
STALL_ROUNDS = 40
REGION = 30.0
# Bins within this path distance of their next target get strike macros once.
STRIKE_RADIUS = 30.0
# The estimated travel speed (units per tick) stays in this range, and is
# re-estimated every SPEED_ROUNDS rounds.
SPEED_RANGE = (0.5, 4.0)
SPEED_ROUNDS = 25
# Picks of a count of broken targets: LEVEL_DECAY per count below the deepest,
# with LEVEL_UNIFORM of them spread evenly.
LEVEL_DECAY = 0.5
LEVEL_UNIFORM = 0.25
# Below this much available memory (bytes), searches shed snapshots.
LOW_MEMORY = 2 << 30
# Ticks of target positions tracked; later ticks use the last.
TRACK_TICKS = 1000
# Horizontal speed (units per tick) below which the velocity key reads as still.
VELOCITY_DEAD_BAND = 0.3
# With --learn-guide, a region's pick weight is scaled by its yield (new cells
# per pick), never below this floor, so barren regions keep a trickle of picks.
YIELD_FLOOR = 0.05


class Moves:
    """Random macros as pad sequences for one origin's controller."""

    def __init__(self, origin, rng):
        self.origin, self.rng = origin, rng
        self.techniques = T.Techniques(origin)
        self._pads = {}

    def pad(self, buttons=(), stick=(0, 0), cstick=(0, 0), triggers=(0, 0)):
        key = (buttons, stick, cstick, triggers)
        if key not in self._pads:
            self._pads[key] = self.origin.pad(buttons, stick, cstick, triggers)
        return self._pads[key]

    def move(self, squat):
        """One press and a stick hold. A jump is a tap (short hop) or held
        through the fighter's own jump squat (full hop)."""
        rng = self.rng
        stick = rng.choice(DIRECTIONS)
        press = rng.choice(PRESSES)
        if press == 'none':
            pads = [self.pad(stick=stick)] * rng.randint(1, 12)
        elif press == 'jump':
            pads = [self.pad(('X',), stick)] * rng.choice((1, squat + 1))
        elif press == 'attack':
            pads = [self.pad(('A',), stick)]
        elif press == 'cstick':
            pads = [self.pad(stick=stick, cstick=rng.choice(CSTICK))] * rng.randint(1, 2)
        elif press == 'special':
            pads = [self.pad(('B',), stick)] * rng.randint(1, 3)
        else:
            pads = [self.pad(('L',), stick, triggers=(140, 0))]
        follow = rng.choice(DIRECTIONS) if rng.random() < 0.5 else stick
        return pads + [self.pad(stick=follow)] * rng.choice((0, 1, 2, 3, 4, 6, 8, 12, 16, 24))

    def strikes(self, state, toward, limit):
        """Every attack, once: A in each cardinal and diagonal direction and
        neutral, each c-stick direction, specials neutral and in each cardinal,
        and a short hop into each aerial; each then held still or drifting toward
        the target, long enough for the hit to land."""
        squat = round(state['jumpsquat'])
        hold = {'still': self.pad(), 'toward': self.pad(stick=T.STICKS[toward])}
        presses = [[self.pad(('A',), T.STICKS[d])] for d in ['neutral', *T.CARDINALS, *T.DIAGONALS]]
        presses += [[self.pad(cstick=c)] for c in CSTICK]
        presses += [[self.pad(('B',), T.STICKS[d])] for d in ['neutral', *T.CARDINALS]]
        presses += [[self.pad(('X',))] + [self.pad()] * squat + [self.pad(cstick=c)] for c in CSTICK]
        return [tuple((press + [after] * STRIKE_HOLD)[:limit]) for press in presses for after in hold.values()]

    def macro(self, limit, state):
        """One to three moves, opening with a technique the state allows
        (TECHNIQUE_SHARE of the time) in place of the first."""
        squat = round(state['jumpsquat'])
        pads, count = [], self.rng.randint(1, 3)
        if self.rng.random() < TECHNIQUE_SHARE:
            pads += self.rng.choice(self.techniques.for_state(state))[1]
            count -= 1
        for _ in range(count):
            pads += self.move(squat)
        return tuple(pads[:limit]) or (self.pad(),)

    def triggered(self, state):
        """A move whose timing the server decides from the fighter's state
        (route_server.c 'M'), with the conditions' parameters drawn here:
          waveland     drift until near the floor, air dodge at a landing angle
          apex         jump, drift until falling, then a double jump, air dodge,
                       fast fall or aerial
          wall jump    drift left or right until touching a wall, flick away
          land         drift until airborne then grounded, then a grounded technique
        Any of them may first wait until the fighter can act."""
        rng, S = self.rng, R.Step
        drift = self.pad(stick=rng.choice(DIRECTIONS))
        squat = round(state['jumpsquat'])
        kind = rng.choice(('waveland', 'apex', 'wall-jump', 'land'))
        if kind == 'waveland':
            angle = rng.choice(T.LANDING)
            steps = [S(drift, 0, 90, 'near-floor', rng.choice((2.0, 4.0, 8.0, 12.0))),
                     S(self.pad(('L',), T.STICKS[angle], triggers=(140, 0)), 1, 1)]
        elif kind == 'apex':
            then = rng.choice([[self.pad(('X',), T.STICKS[rng.choice(T.DRIFT)])],
                               [self.pad(('L',), rng.choice(DIRECTIONS), triggers=(140, 0))],
                               [self.pad(), self.pad(stick=T.STICKS['down'])],
                               [self.pad(cstick=rng.choice(CSTICK))]])
            steps = [S(self.pad(('X',)), 1, rng.choice((1, squat + 1))), S(drift, 1, 90, 'falling')]
            steps += [S(pad, 1, 1) for pad in then]
        elif kind == 'wall-jump':
            side = rng.choice((1, -1))
            away = (-side * 80, 0) if rng.random() < 0.5 else (-side * 75, 27)
            steps = [S(self.pad(stick=(side * 80, 0)), 0, 60, 'wall'), S(self.pad(stick=away), 1, 1)]
        else:
            steps = [S(drift, 0, 60, 'airborne'), S(drift, 1, 120, 'grounded')]
            grounded = dict(state, ground_or_air=0)
            steps += [S(pad, 1, 1) for pad in rng.choice(self.techniques.for_state(grounded))[1]]
        if rng.random() < 0.3:
            steps.insert(0, S(drift, 0, 60, 'actionable'))
        return steps

    def program(self, limit, state):
        """A macro as a program: TRIGGERED_SHARE of them open with a triggered
        move, the rest are plain input runs; at most `limit` ticks either way."""
        steps = []
        if self.rng.random() < TRIGGERED_SHARE:
            steps += self.triggered(state)
        steps += steps_of(self.macro(limit, state)[:self.rng.choice((0, 8, 16, 32))] if steps else
                          self.macro(limit, state))
        return fit(steps, limit)


def steps_of(pads):
    """Pads as program steps, each run of one pad a single step."""
    steps = []
    for pad in pads:
        if steps and steps[-1].pad == pad and steps[-1].max < 0xFFFF:
            steps[-1] = R.Step(pad, steps[-1].min + 1, steps[-1].max + 1)
        else:
            steps.append(R.Step(pad, 1, 1))
    return steps


def fit(steps, limit):
    """Keep conditional continuations; the server budgets actual elapsed ticks."""
    return R.Program(tuple(steps), limit)


@dataclass
class Cell:
    key: tuple
    tick: int
    pads: tuple
    state: dict
    parent: object = None        # the Cell this state was branched from
    macro: tuple = ()
    snapshot: R.Snapshot | None = None
    chosen: int = 0
    found: int = field(default=0)
    struck: bool = False         # strike macros already tried from here
    approach_distance: float = math.inf  # refreshed when selecting from the separate pool
    launch_context: tuple | None = None
    maneuver_goal: int | None = None
    maneuvers: list = field(default_factory=list)
    refinement_left: int = 0
    refinement_lease: bool = False
    guide: tuple | None = None   # (correction epoch, slot, distance) memo of Archive.next_target


def available_memory():
    """MemAvailable in bytes (Linux), or unlimited where it cannot be read."""
    try:
        for line in Path('/proc/meminfo').read_text().splitlines():
            if line.startswith('MemAvailable:'):
                return int(line.split()[1]) * 1024
    except OSError:
        pass
    return math.inf


# Common motion IDs (ftCo_MS_*, shared by every fighter) that change what a state
# can do next: knocked back, helpless after a recovery, or holding a ledge.
MOTION_CATEGORIES = [('damage', (38,) + tuple(range(75, 92)) + (156, 157)),
                     ('special-fall', (35, 36, 37)), ('ledge', tuple(range(252, 264)))]
CATEGORY = {motion: name for name, motions in MOTION_CATEGORIES for motion in motions}
# Free movement: Wait through the aerial falls, and squat through landing.
FREE = set(range(14, 35)) | set(range(39, 43))


def category(motion):
    """Free movement is one category; a committed action (attacks, specials,
    dodges, any fighter-specific motion) is its own, so an action that winds up
    in place (Fox's Fire Fox charges about 40 ticks) keeps its states until it
    launches instead of arriving later in its start's bin."""
    if motion in FREE:
        return 'free'
    return CATEGORY.get(motion, f'motion-{motion}')


def key_of(state, size, motion=False, velocity=False):
    """A state's bin. While the fighter ignores input (its entry), each tick has
    its own bin: those states differ only in how soon control starts, and one
    bin for all of them would keep only the first. Otherwise: broken targets,
    position cell, ground or air, jumps, own items, facing, and the movement
    category (category()), so a knockback, a recovery or a committed action is
    new ground rather than a later arrival where the fighter already was. With
    `motion` every motion, free movement included, is part of the key. With
    `velocity` the key also holds which way the fighter moves and whether its
    wall jump is spent: the earliest arrival at a wall is often falling away
    from it, and would otherwise shadow a later one poised to jump off it."""
    if state['input_disabled']:
        return (state['broken_targets'], 'entry', state['tick'])
    x, y = state['position']
    key = (state['broken_targets'], math.floor(x / size), math.floor(y / size), state['ground_or_air'],
           state['jumps_used'], state['own_items'] > 0, state['facing'] > 0,
           category(state['motion_id']))
    if velocity:
        vx, vy = state['velocity']
        heading = 0 if abs(vx) < VELOCITY_DEAD_BAND else (1 if vx > 0 else -1)
        rising = bool(state['ground_or_air']) and vy > 0
        key += (heading, rising, min(state['wall_jumps_used'], 1))
    return key + (state['motion_id'],) if motion else key


def target_track(session, ticks):
    """Each target's position at each tick. Targets move with the stage's own
    animation, independent of the fighter, so one observed neutral run gives it."""
    neutral = session.origin.neutral()
    result = session.run(R.Route(session.origin.id, (neutral,) * ticks), full=False)
    track = []
    for line in result.stdout.splitlines():
        if line.startswith(b'{"course_tick":true'):
            track.append({t['slot'] - 199: tuple(t['position'][:2]) for t in json.loads(line)['targets']})
    require(len(track) == ticks, 'target track does not cover every tick')
    return track


def toward_stick(cell, track, slot):
    """The vocabulary direction nearest the bearing from the cell to a target."""
    tx, ty = track[min(cell.tick, len(track)) - 1][slot]
    x, y = cell.state['position']
    bearing = math.atan2(ty - y, tx - x)
    return max((name for name in T.STICKS if name != 'neutral'),
               key=lambda name: math.cos(bearing - math.atan2(T.STICKS[name][1], T.STICKS[name][0])))


def opening_of(state):
    """Broken targets in the order they broke."""
    return tuple(int(digit, 16) - 1 for digit in state['break_order'].lstrip('0'))


class Archive:
    def __init__(self, cell_size, temperature, track, speed, motion=False, order=(), velocity=False,
                 learn=False, base=()):
        self.cells, self.seen, self.order = {}, set(), tuple(order)
        self.region_chosen, self.region_found, self.stalled, self.guide = Counter(), Counter(), False, None
        self.cell_size, self.temperature, self.motion, self.velocity = cell_size, temperature, motion, velocity
        self.track, self.speed, self.learn = track, speed, learn
        # Targets the root state had already broken: a search from a mid-route
        # state judges its opening on the breaks that follow them.
        self.base = tuple(base)
        # Learned guide corrections (units of path length) by target and guide
        # cell, added to the field's distance: next_target() reads them,
        # learn_round() raises them where expansion made no headway.
        self.correction = {}
        self.epoch = 0   # bumps when corrections change; invalidates Cell.guide memos

    def key(self, state):
        return key_of(state, self.cell_size, self.motion, self.velocity)

    def prior(self, slot, x, y, tick):
        """The field's own distance to a target, or the straight line where no
        path is known."""
        tx, ty = self.track[min(tick, len(self.track)) - 1][slot]
        around = self.guide.distance(slot, x, y, tick) if self.guide else None
        return math.hypot(tx - x, ty - y) if around is None else around

    def guide_cell(self, x, y):
        return (math.floor(x / GUIDE_CELL), math.floor(y / GUIDE_CELL))

    def estimate(self, slot, x, y, tick):
        """Path length to a target with any learned correction."""
        return self.prior(slot, x, y, tick) + self.correction.get((slot, self.guide_cell(x, y)), 0.0)

    def next_target(self, cell):
        """(slot, distance) of the next required opening target, or with the
        opening done the nearest unbroken target: the path around the course's
        walls (geometry.py), or the straight line where no path is known.
        Selection asks this of every live cell each round, so the answer is
        memoised on the cell until a learned correction changes."""
        if cell.guide is not None and cell.guide[0] == self.epoch:
            return cell.guide[1:]
        best = self._next_target(cell)
        cell.guide = (self.epoch,) + best
        return best

    def _next_target(self, cell):
        targets = self.track[min(cell.tick, len(self.track)) - 1]
        x, y = cell.state['position']
        mask = cell.state['broken_targets']
        broken = opening_of(cell.state)[len(self.base):]
        if len(broken) < len(self.order):
            targets = {self.order[len(broken)]: targets[self.order[len(broken)]]}
        best = (None, 0.0)
        for slot in targets:
            if not mask >> slot & 1:
                distance = self.estimate(slot, x, y, cell.tick)
                if best[0] is None or distance < best[1]:
                    best = (slot, distance)
        return best

    def reach(self, cell):
        """Ticks to the next target at the estimated speed: a guide for which
        bins to expand, never part of the score."""
        return self.next_target(cell)[1] / self.speed

    def calibrate_speed(self):
        """Estimate how fast search actually closes distance to its next target:
        within each count of broken targets, the rate at which bins got nearer
        than the count's first bin, at a high percentile. A fixed guess runs too
        fast for climbs, which makes near but late bins look worse than early
        far ones."""
        by_level = {}
        for cell in self.cells.values():
            if not cell.state['input_disabled']:
                by_level.setdefault(bin(cell.key[0]).count('1'), []).append(cell)
        rates = []
        for cells in by_level.values():
            first = min(cells, key=lambda c: c.tick)
            start = self.next_target(first)[1]
            for cell in cells:
                if cell.tick > first.tick:
                    rate = (start - self.next_target(cell)[1]) / (cell.tick - first.tick)
                    if rate > 0:
                        rates.append(rate)
        if len(rates) >= 20:
            rates.sort()
            self.speed = min(SPEED_RANGE[1], max(SPEED_RANGE[0], rates[int(len(rates) * 0.9)]))

    def learn_round(self, expansions, macro_limit):
        """Raise the guide where a round's expansions made no headway, as a
        real-time heuristic update (LRTA*): a cell's estimate becomes at least
        the cheapest of its successors' (ticks spent at the travel speed plus
        the successor's own estimate); a cell whose macros reached nothing at
        all costs a whole macro. The Dijkstra field prices a climb it cannot
        price (a wall above a jump's reach) as nearly free, so without this the
        guided policy keeps expanding the foot of such a wall. Each raised cell
        also raises its guide neighbours by what the triangle inequality
        requires, so the approaches to a barren region rise with it.
        `expansions` holds (cell, slot, successor states) per expanded cell."""
        before = len(self.correction), sum(self.correction.values())
        raised = {}
        for cell, slot, children in expansions:
            if slot is None:
                continue
            x, y = cell.state['position']
            here = self.estimate(slot, x, y, cell.tick)
            costs = []
            for state in children:
                if state['broken_targets'] >> slot & 1:
                    costs.append((state['tick'] - cell.tick) * self.speed)
                else:
                    cx, cy = state['position']
                    costs.append((state['tick'] - cell.tick) * self.speed + self.estimate(slot, cx, cy, state['tick']))
            observed = min(costs) if costs else macro_limit * self.speed + here
            if observed > here:
                key = (slot, self.guide_cell(x, y))
                self.correction[key] = self.correction.get(key, 0.0) + observed - here
                raised[key] = cell.tick
        for (slot, (i, j)), tick in raised.items():
            x, y = (i + 0.5) * GUIDE_CELL, (j + 0.5) * GUIDE_CELL
            here = self.estimate(slot, x, y, tick)
            for di in (-1, 0, 1):
                for dj in (-1, 0, 1):
                    if di or dj:
                        nx, ny = x + di * GUIDE_CELL, y + dj * GUIDE_CELL
                        step = GUIDE_CELL * math.hypot(di, dj)
                        short = here - step - self.estimate(slot, nx, ny, tick)
                        if short > 0:
                            key = (slot, (i + di, j + dj))
                            self.correction[key] = self.correction.get(key, 0.0) + short
        if (len(self.correction), sum(self.correction.values())) != before:
            self.epoch += 1

    def allowed(self, state):
        """Whether the state's targets broke in the required opening's order (the
        server's break order, so several breaks in one macro are judged exactly)."""
        order = opening_of(state)[len(self.base):]
        return order[:len(self.order)] == self.order[:len(order)]

    def settled(self, state):
        """The whole opening is broken in order, so any later order is allowed."""
        return opening_of(state)[len(self.base):len(self.base) + len(self.order)] == self.order

    def offer(self, pads, state, parent=None, macro=()):
        """True when the state is new to its bin or reaches it earlier."""
        if not self.allowed(state):
            return False
        if state['hash'] in self.seen:
            return False
        self.seen.add(state['hash'])
        key = self.key(state)
        old = self.cells.get(key)
        if old is not None and old.tick <= state['tick']:
            return False
        cell = Cell(key, state['tick'], pads, state, parent, macro)
        if old is not None:
            cell.chosen = old.chosen
            if old.snapshot is not None:
                old.snapshot.close()
                old.snapshot = None
        self.cells[key] = cell
        if parent is not None:
            self.region_found[self.region(parent)] += 1
        return True

    def levels(self):
        """Earliest tick reaching each count of broken targets."""
        best = {}
        for cell in self.cells.values():
            level = bin(cell.key[0]).count('1')
            best[level] = min(best.get(level, R.MAX_TICKS), cell.tick)
        return best

    def note_chosen(self, cell):
        cell.chosen += 1
        self.region_chosen[self.region(cell)] += 1

    def region(self, cell):
        """A coarse region (REGION units) at the cell's count of broken targets."""
        x, y = cell.state['position']
        return (bin(cell.key[0]).count('1'), math.floor(x / REGION), math.floor(y / REGION))

    def weight(self, policy, cell, first_tick, first_estimate, estimate):
        if policy == 'guided':
            weight = math.exp(-(estimate - first_estimate) / self.temperature) / math.sqrt(1 + cell.chosen)
        elif policy == 'flood':
            # Earliest arrivals first, each expanded about once: a uniform-cost
            # flood through everywhere reachable, around whatever walls there are.
            weight = math.exp(-(cell.tick - first_tick) / (self.temperature / 2)) / (1 + cell.chosen) ** 2
        else:
            weight = 1 / (1 + self.region_chosen[self.region(cell)]) / math.sqrt(1 + cell.chosen)
        if self.learn:
            # Regions whose picks stopped producing new cells yield to the rest
            # under every policy, not only the novelty one.
            region = self.region(cell)
            weight *= max(YIELD_FLOOR, (1 + self.region_found[region]) / (1 + self.region_chosen[region]))
        return weight

    def select(self, count, rng, bound, exclude=()):
        """Distinct cells: a count of broken targets (mostly the deepest), then a
        policy by its share and a cell of that count by the policy:
          guided  an early tick plus reach to the next target
          flood   the earliest arrivals, each expanded about once
          novel   cells in coarse regions picked least
        all discounted by how often the cell was picked; none at or past `bound`."""
        by_level = {}
        for cell in self.cells.values():
            if cell.tick < bound and cell.state['hash'] not in exclude:
                by_level.setdefault(bin(cell.key[0]).count('1'), []).append(cell)
        shares = STALLED_SHARES if self.stalled else SHARES
        picked, taken = [], set()
        levels = sorted(by_level)
        deepest = max(levels, default=0)
        if not levels:
            return []
        # Mostly the frontier: the deepest count, halving per count below it; a
        # uniform share keeps earlier counts improving.
        level_weights = [(1 - LEVEL_UNIFORM) * LEVEL_DECAY ** (deepest - level) /
                         sum(LEVEL_DECAY ** (deepest - other) for other in levels) + LEVEL_UNIFORM / len(levels)
                         for level in levels]
        for _ in range(count):
            level = rng.choices(levels, level_weights)[0]
            cells = [c for c in by_level[level] if id(c) not in taken]
            if not cells:
                continue
            policy = rng.choices(list(shares), list(shares.values()))[0]
            estimates = [c.tick + self.reach(c) for c in cells]
            first_tick, first_estimate = min(c.tick for c in cells), min(estimates)
            weights = [self.weight(policy, c, first_tick, first_estimate, e) for c, e in zip(cells, estimates)]
            cell = rng.choices(cells, weights)[0]
            taken.add(id(cell))
            picked.append(cell)
        return picked


class Approaches:
    """A bounded, separate pool of executable approach prefixes.

    Preserve ground/air, contact, jump-resource and drift alternatives rather
    than allowing the nearest falling state to displace every launch setup.
    Rank by existing geometry distance, with time only breaking ties. This is
    advisory exploration, not a claim of reachability or state dominance.
    """
    PER_CONTEXT = 8

    def __init__(self, archive, capacity):
        require(capacity > 0, 'approach capacity must be positive')
        self.archive, self.capacity = archive, capacity
        self.buckets = {}
        self.offers = self.picks = self.peak = 0

    def cells(self):
        return [c for bucket in self.buckets.values() for c in bucket.values()]

    @staticmethod
    def close_cell(cell):
        cell.maneuvers.clear()
        if cell.snapshot is not None:
            cell.snapshot.close()
            cell.snapshot = None

    def rank(self, cell):
        return cell.approach_distance, cell.tick

    def offer(self, pads, state, parent=None, macro=()):
        if state['terminal'] or state['input_disabled'] or not self.archive.allowed(state):
            return False
        if category(state['motion_id']) != 'free' and not state['allow_interrupt']:
            return False
        cell = Cell(self.archive.key(state), state['tick'], pads, state, parent, macro)
        slot, cell.approach_distance = self.archive.next_target(cell)
        if slot is None:
            return False
        vx, vy = state['velocity']
        heading = 0 if abs(vx) < VELOCITY_DEAD_BAND else (1 if vx > 0 else -1)
        phase = (1 if vy > 0 else -1) if state['ground_or_air'] else 0
        context = (state['broken_targets'], slot, state['ground_or_air'], state['wall'],
                   state['jumps_used'], state['wall_jumps_used'], heading, phase)
        x, y = state['position']
        region = (math.floor(x / self.archive.cell_size), math.floor(y / self.archive.cell_size),
                  state['facing'] > 0, state['own_items'] > 0)
        bucket = self.buckets.setdefault(context, {})
        old = bucket.get(region)
        if old is not None:
            if self.rank(old) <= self.rank(cell):
                return False
            cell.chosen = old.chosen
            self.close_cell(old)
        bucket[region] = cell
        if len(bucket) > self.PER_CONTEXT:
            worst = max(bucket, key=lambda key: self.rank(bucket[key]))
            self.close_cell(bucket.pop(worst))
        # Shrink the most populated context first so a mass of airborne states
        # cannot crowd out every grounded or differently resourced setup.
        while sum(map(len, self.buckets.values())) > self.capacity:
            key = max(self.buckets, key=lambda k: (len(self.buckets[k]),
                      -k[0].bit_count(), max(self.rank(c) for c in self.buckets[k].values())))
            crowded = self.buckets[key]
            worst = max(crowded, key=lambda k: self.rank(crowded[k]))
            self.close_cell(crowded.pop(worst))
            if not crowded:
                del self.buckets[key]
        accepted = self.buckets.get(context, {}).get(region) is cell
        self.offers += accepted
        self.peak = max(self.peak, sum(map(len, self.buckets.values())))
        return accepted

    def select(self, count, rng, bound, exclude=()):
        if self.archive.learn:
            for cell in self.cells():
                cell.approach_distance = self.archive.next_target(cell)[1]
        buckets = [[c for c in bucket.values() if c.tick < bound] for bucket in self.buckets.values()]
        buckets = [bucket for bucket in buckets if bucket]
        chosen, hashes = [], set(exclude)
        for _ in range(count):
            candidates = [[c for c in bucket if c.state['hash'] not in hashes] for bucket in buckets]
            candidates = [bucket for bucket in candidates if bucket]
            if not candidates:
                break
            deepest = max(bucket[0].state['broken_targets'].bit_count() for bucket in candidates)
            weights = [LEVEL_DECAY ** (deepest - bucket[0].state['broken_targets'].bit_count())
                       for bucket in candidates]
            bucket = sorted(rng.choices(candidates, weights)[0], key=self.rank)
            weights = [1 / ((rank + 1) * (1 + c.chosen)) for rank, c in enumerate(bucket)]
            cell = rng.choices(bucket, weights)[0]
            chosen.append(cell)
            hashes.add(cell.state['hash'])
        self.picks += len(chosen)
        return chosen


class Launches:
    """Protected grounded setups, with surface/position/momentum diversity.

    Surface association is advisory geometry, never a claim of reachability.
    A moving floor that does not match a sampled line uses a spatial fallback.
    Only exact native states and executable prefixes are retained.
    """
    PER_SURFACE = 32

    def __init__(self, archive, lines, capacity=256):
        require(capacity > 0, 'launch capacity must be positive')
        self.archive, self.lines, self.capacity = archive, lines, capacity
        self.buckets, self.selections = {}, Counter()
        self.offers = self.picks = self.peak = 0

    def cells(self):
        return [c for bucket in self.buckets.values() for c in bucket.values()]

    def surface(self, state):
        lines = self.lines
        if self.archive.guide is not None:
            samples = self.archive.guide.samples
            field = next((f for start, f in reversed(samples) if start <= state['tick']), samples[0][1])
            lines = field.lines
        x, y = state['position']
        candidates = []
        for i, (x0, y0, x1, y1, kind, _, active) in enumerate(lines):
            if not active or kind != 1 or abs(x1 - x0) < 1e-6 or not min(x0, x1)-1 <= x <= max(x0, x1)+1:
                continue
            error = abs(y - (y0 + (y1-y0) * (x-x0) / (x1-x0)))
            if error <= 2:
                candidates.append((error, i))
        return ('floor', min(candidates)[1]) if candidates else ('region', math.floor(x / REGION), math.floor(y / REGION))

    def offer(self, pads, state, parent=None, macro=()):
        if (state['terminal'] or state['input_disabled'] or state['ground_or_air'] or
                state['motion_id'] == 24 or not self.archive.allowed(state) or
                (category(state['motion_id']) != 'free' and not state['allow_interrupt'])):
            return False
        cell = Cell(self.archive.key(state), state['tick'], pads, state, parent, macro)
        slot, _ = self.archive.next_target(cell)
        if slot is None:
            return False
        context = (state['broken_targets'], slot, self.surface(state))
        cell.launch_context = context
        x, _ = state['position']
        vx = state['velocity'][0]
        speed = 0 if abs(vx) < VELOCITY_DEAD_BAND else (1 if vx > 0 else -1) * min(4, 1 + int(abs(vx) / .5))
        key = (math.floor(x / self.archive.cell_size), speed, state['facing'] > 0,
               state['own_items'] > 0, state['jumps_used'], state['wall_jumps_used'])
        bucket = self.buckets.setdefault(context, {})
        old = bucket.get(key)
        if old is not None:
            if old.tick <= cell.tick:
                return False
            cell.chosen = old.chosen
            # A different native state never inherits another state's elites.
            Approaches.close_cell(old)
        bucket[key] = cell
        while len(bucket) > self.PER_SURFACE:
            self.trim(bucket)
        while sum(map(len, self.buckets.values())) > self.capacity:
            crowded = max(self.buckets, key=lambda k: (len(self.buckets[k]), self.selections[k]))
            self.trim(self.buckets[crowded])
            if not self.buckets[crowded]:
                del self.buckets[crowded]
                self.selections.pop(crowded, None)
        accepted = self.buckets.get(context, {}).get(key) is cell
        self.offers += accepted
        self.peak = max(self.peak, sum(map(len, self.buckets.values())))
        return accepted

    @staticmethod
    def trim(bucket):
        # Keep spatial coverage before retaining many speed variants at one x.
        counts = Counter(key[0] for key in bucket)
        worst = max(bucket, key=lambda k: (counts[k[0]], bucket[k].chosen, bucket[k].tick))
        Approaches.close_cell(bucket.pop(worst))

    def select(self, count, rng, bound, exclude=()):
        picked, hashes = [], set(exclude)
        for _ in range(count):
            candidates = {key: [c for c in bucket.values() if c.tick < bound and c.state['hash'] not in hashes]
                          for key, bucket in self.buckets.items()}
            candidates = {key: cells for key, cells in candidates.items() if cells}
            if not candidates:
                break
            # Round-robin surface coverage; no target-distance term that could
            # starve run-ups farther from the target. Other pools stay guided.
            least = min(self.selections[key] for key in candidates)
            key = rng.choice([key for key in candidates if self.selections[key] == least])
            cells = candidates[key]
            cell = rng.choices(cells, [1 / (1 + c.chosen) for c in cells])[0]
            picked.append(cell)
            hashes.add(cell.state['hash'])
            self.selections[key] += 1
        self.picks += len(picked)
        return picked


class Refinements:
    """Small leases on exact launch states that produced useful continuations.

    Copies own their elites and lazy snapshots, so ordinary pool eviction cannot
    cancel an admitted lease. Only hashes survive retirement (for at-most-once
    admission); native states/snapshots are bounded by capacity. No extra branch
    work is hidden: selection replaces part of the existing launch share.
    """
    def __init__(self, archive, visits, capacity=16, diverse=False):
        require(visits > 0 and capacity > 0, 'invalid launch refinement budget')
        self.archive, self.visits, self.capacity = archive, visits, capacity
        self.active, self.seen = {}, set()
        self.picks = self.admitted = self.completed = self.expired = self.peak = 0
        self.surface_picks = Counter()
        self.diverse = diverse
        self.surface_admissions = Counter()
        self.quota_deferrals = 0
        self.surface_peak = 0

    def cells(self):
        return list(self.active.values())

    def promise(self, cell):
        slot = cell.maneuver_goal
        if slot is None or not cell.maneuvers:
            return -math.inf
        def cost(s):
            if s['terminal'] or not self.archive.allowed(s):
                return math.inf
            if s['broken_targets'] >> slot & 1:
                return -100000
            return self.archive.estimate(slot, *s['position'], s['tick']) + .25 * (s['tick'] - cell.tick)
        gain = cost(cell.state) - min(cost(s) for _, s in cell.maneuvers)
        return gain if math.isfinite(gain) else -math.inf

    def offer(self, cells):
        candidates = sorted(cells, key=self.promise, reverse=True)
        while candidates:
            if self.diverse:
                # Admission, not only selection, must leave space for other
                # surfaces. Re-evaluate after each admission in this batch.
                counts = Counter(c.launch_context for c in self.cells())
                positions = {(c.launch_context, math.floor(c.state['position'][0] / self.archive.cell_size))
                             for c in self.cells()}
                candidates.sort(key=lambda c: (self.surface_admissions[c.launch_context],
                                                counts[c.launch_context], -self.promise(c)))
            cell = candidates.pop(0)
            key = cell.state['hash']
            if (len(self.active) >= self.capacity or cell.refinement_lease or
                    cell.launch_context is None or key in self.seen or self.promise(cell) <= 0):
                continue
            if self.diverse and (counts[cell.launch_context] >= min(4, self.capacity) or
                    (cell.launch_context, math.floor(cell.state['position'][0] / self.archive.cell_size)) in positions):
                self.quota_deferrals += 1
                continue
            # The exact input prefix is retained, never a synthetic state or a
            # transfer of elites between superficially equivalent launch bins.
            self.active[key] = replace(cell, snapshot=None, maneuvers=list(cell.maneuvers),
                                       refinement_left=self.visits, refinement_lease=True)
            self.seen.add(key)
            self.admitted += 1
            self.surface_admissions[cell.launch_context] += 1
            self.peak = max(self.peak, len(self.active))
            self.surface_peak = max(self.surface_peak,
                                    sum(c.launch_context == cell.launch_context for c in self.cells()))

    def retire(self, bound):
        for key, cell in list(self.active.items()):
            if cell.refinement_left <= 0 or cell.tick >= bound:
                self.completed += cell.refinement_left <= 0
                self.expired += cell.refinement_left > 0
                Approaches.close_cell(cell)
                del self.active[key]

    def select(self, count, rng, bound):
        self.retire(bound)
        candidates = self.cells()
        picked = []
        for _ in range(min(count, len(candidates))):
            # Spend each admitted budget fairly, first across surfaces and then
            # across generations. Promise controls admission, not endless rank.
            rank = lambda c: (self.surface_picks[c.launch_context], -c.refinement_left)
            least = min(map(rank, candidates))
            cell = rng.choice([c for c in candidates if rank(c) == least])
            candidates.remove(cell)
            cell.refinement_left -= 1
            self.surface_picks[cell.launch_context] += 1
            self.picks += 1
            picked.append(cell)
        return picked


class Search:
    def __init__(self, session, workers, seed, cell_size=10.0, temperature=30.0,
                 branches=64, macro_limit=48, snapshot_cap=6000, speed=2.0, motion_key=False, order=(),
                 geometry=True, prefix=(), goal=None, key_velocity=False, learn=False,
                 movement_options=False, movement_limit=120, checkpoints=False,
                 approach_pool=False, approach_cap=256, wall_aware_guide=False, composable_movement=False,
                 launch_pool=False, launch_cap=256, persistent_movement=False, ground_options=False,
                 launch_refinements=0, diverse_refinements=False):
        """A search from the origin's start state, or from `prefix` ticks of
        inputs on it. With `goal` (a target slot) the search is a navigation
        puzzle: it records the first state that breaks the goal and then only
        looks for earlier ones; the goal is the required opening unless `order`
        says otherwise. The archive's pads are relative to the prefix."""
        require(workers >= 1, 'search needs at least one worker')
        require(0 < movement_limit <= R.MAX_TICKS, 'invalid movement program budget')
        require(0 <= launch_refinements <= 32, 'launch refinements must be between 0 and 32')
        if diverse_refinements and not launch_refinements:
            launch_refinements = 3
        persistent_movement = persistent_movement or bool(launch_refinements)
        self.session, self.workers = session, workers
        self.rng = random.Random(seed)
        self.moves = Moves(session.origin, self.rng)
        self.prefix, self.goal = tuple(prefix), goal
        if goal is not None and not order:
            order = (goal,)
        self.branch_count, self.macro_limit, self.snapshot_cap = branches, macro_limit, snapshot_cap
        self.movement_options = movement_options or composable_movement or persistent_movement
        self.movement_limit, self.composable_movement = movement_limit, composable_movement
        self.persistent_movement, self.ground_options = persistent_movement, ground_options
        self.checkpoints = checkpoints
        self.server = R.RouteServer(session)
        self.root = self.server.keep(self.prefix)
        if goal is not None:
            require(not self.root.state['broken_targets'] >> goal & 1, 'the prefix already broke the goal')
        self.archive = Archive(cell_size, temperature, target_track(session, TRACK_TICKS), speed, motion_key, order,
                               key_velocity, learn, opening_of(self.root.state))
        self.approaches = Approaches(self.archive, approach_cap) if approach_pool else None
        self.pool = ThreadPoolExecutor(workers)
        self.best = None                     # (frames, tick, pads, state)
        self.solved = None                   # (tick, pads, state): the goal's earliest break
        self.best_changed = False
        self.path = {}                       # a seeded best route's states by mask: (tick, position, velocity)
        self.path_pads = ()                  # that route's inputs (the best may be newer until reseeded)
        self.stats = {'rounds': 0, 'branches': 0, 'native_stops': 0, 'failures': 0, 'improvements': 0,
                      'splices': 0, 'memory_evictions': 0, 'stalled_rounds': 0,
                      'strikes': 0, 'movement_branches': 0, 'program_ticks': 0,
                      'checkpoints': 0, 'checkpoint_offers': 0}
        self.stats.update(ground_branches=0, persistent_expansions=0, persistent_reuses=0)
        self.ground_proposals, self.ground_executed = Counter(), Counter()
        self.program_stops = Counter()
        self.program_steps = Counter()
        self.motion_entries = Counter()
        self.progress, self.stalled_rounds = None, 0
        if geometry:
            with self.root.keep() as walker:
                self.archive.guide = Guide.build(walker, session.origin.neutral(), self.archive.track, TRACK_TICKS,
                                                wall_aware=wall_aware_guide)
        self.launches = Launches(self.archive, self.root.geometry(), launch_cap) if launch_pool or persistent_movement else None
        self.refinements = Refinements(self.archive, launch_refinements, diverse=diverse_refinements) if launch_refinements else None
        # The start state itself is a bin, so a search needs no seed route.
        self.archive.offer((), self.root.state)
        if self.launches:
            self.launches.offer((), self.root.state)
        self.stop_examples, self.stop_programs = {}, {}

    def close(self):
        self.pool.shutdown()
        for cell in self.retained_cells():
            if cell.snapshot is not None:
                cell.snapshot.close()
        self.root.close()
        self.server.close()

    def retained_cells(self):
        return (list(self.archive.cells.values()) + (self.approaches.cells() if self.approaches else []) +
                (self.launches.cells() if self.launches else []) +
                (self.refinements.cells() if self.refinements else []))

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def complete(self, pads, state):
        frames = state['match_frames']
        if self.best is None or frames < self.best[0]:
            self.best = (frames, state['tick'], pads, state)
            self.best_changed = True
            return True
        return False

    def seed_route(self, route):
        """Every state along a route that respects the opening enters the archive.
        A completion whose whole order respects it and is as fast as the best
        replaces the best, and splices follow it; another completion only gives
        splices a path until the search finds its own. It steps a snapshot of the
        search's own root, since state hashes include heap addresses and compare
        only within one server's process tree."""
        require(route.pads[:len(self.prefix)] == self.prefix, 'seed route does not start with the prefix')
        pads, path, respects = route.pads[len(self.prefix):], [], True
        if not pads:
            return
        with self.root.keep() as walker:
            for tick in range(len(pads)):
                state = walker.step(pads[tick:tick + 1])
                respects &= self.archive.allowed(state)
                if respects:
                    self.solve(pads[:tick + 1], state)
                if state['terminal']:
                    if state['outcome'] == COMPLETED:
                        best = respects and (self.best is None or state['match_frames'] <= self.best[0])
                        if best:
                            self.best = (state['match_frames'], state['tick'], pads[:tick + 1], state)
                        if best or not self.path:
                            self.path, self.path_pads = {}, pads[:tick + 1]
                            for row in path:
                                self.path.setdefault(row[1], []).append((row[0], row[2], row[3]))
                    break
                path.append((state['tick'], state['broken_targets'], tuple(state['position']),
                             tuple(state['velocity'])))
                self.archive.offer(pads[:tick + 1], state)
                if self.approaches:
                    self.approaches.offer(pads[:tick + 1], state)
                if self.launches:
                    self.launches.offer(pads[:tick + 1], state)

    def splices(self, cell, count=2, radius=20.0):
        """The seeded best route's remaining inputs from its states that have the
        cell's broken targets, lie within `radius` of it and come later than it,
        nearest (position, then velocity) first, cut at the current best's end."""
        if not self.path or not self.archive.settled(cell.state):
            return []
        x, y = cell.state['position']
        vx, vy = cell.state['velocity']
        near = []
        for tick, (px, py), (qx, qy) in self.path.get(cell.key[0], ()):
            distance = math.hypot(px - x, py - y)
            if tick > cell.tick and distance <= radius:
                near.append((distance + 5 * math.hypot(qx - vx, qy - vy), tick))
        # A completion earlier in the same round can leave the cell at or past
        # the best route's end before the path is reseeded.
        limit = (self.best[1] if self.best else R.MAX_TICKS) - cell.tick
        if limit <= 0:
            return []
        suffixes = (self.path_pads[tick:][:limit] for _, tick in sorted(near)[:count])
        return [suffix for suffix in suffixes if suffix]

    def snapshot(self, cell):
        """The cell's kept snapshot, kept from its parent's if that is live."""
        if cell.snapshot is None:
            parent = cell.parent
            if parent is not None and parent.snapshot is not None and parent.tick + len(cell.macro) == cell.tick:
                cell.snapshot = parent.snapshot.keep(cell.macro)
            else:
                cell.snapshot = self.root.keep(cell.pads)
        return cell.snapshot

    def evict(self):
        """Keep at most `snapshot_cap` snapshots, and fewer whenever the machine
        runs short of memory: a snapshot's private pages grow as its state
        diverges from the others, so the cap alone does not bound memory."""
        live = [c for c in self.retained_cells() if c.snapshot is not None]
        short = available_memory() < LOW_MEMORY
        if len(live) <= self.snapshot_cap and not short:
            return
        levels = self.archive.levels()
        live.sort(key=lambda c: (c.tick - levels.get(bin(c.key[0]).count('1'), self.root.tick), c.chosen))
        keep = min(len(live), self.snapshot_cap) * 3 // 4
        if short:
            self.stats['memory_evictions'] += 1
            keep = len(live) // 2
        for cell in live[keep:]:
            cell.snapshot.close()
            cell.snapshot = None

    def expand(self, cell, macros):
        try:
            return self.snapshot(cell).branches(macros)
        except R.RouteExecutionError as error:
            return [error] * len(macros)

    def run_programs(self, cell, programs):
        """Each program's (end state, inputs it held), or its native stop."""
        if self.checkpoints or self.approaches or self.launches:
            programs = [replace(p, checkpoints=True) if isinstance(p, R.Program) else
                        R.Program(tuple(p), R.MAX_TICKS - cell.tick, False, True) for p in programs]
        try:
            return self.snapshot(cell).programs(programs)
        except R.RouteExecutionError as error:
            return [error] * len(programs)

    def evaluate_plan(self, plan):
        cell, programs, movement_count, seed, limit, slot = plan[:6]
        outcomes = self.run_programs(cell, programs) if programs else []
        if movement_count:
            tx = self.archive.track[min(cell.tick, len(self.archive.track)) - 1][slot][0]
            toward = 1 if tx >= cell.state['position'][0] else -1

            def score(state):
                if not self.archive.allowed(state):
                    return math.inf
                if state['broken_targets'] >> slot & 1:
                    return -100000 + state['tick'] - cell.tick
                x, y = state['position']
                # Use the existing geometry guide locally; a slight time cost
                # distinguishes equally close arrivals without treating speed as dominance.
                return self.archive.estimate(slot, x, y, state['tick']) + 0.25 * (state['tick'] - cell.tick)

            extra, results = navigation.refine(lambda batch: self.run_programs(cell, batch),
                self.session.origin, cell.state, toward, movement_count, limit, random.Random(seed), score,
                composable=self.composable_movement,
                memory=cell.maneuvers if self.persistent_movement and cell.launch_context is not None else None)
            programs += extra
            outcomes += results
        return programs, outcomes

    def bound(self):
        """The tick no expansion may reach: the best route's completion, or the
        goal's earliest break. The ceiling only measures success: bounding by
        it before any route completes cuts off the deep exploration a first
        completion needs, and a first completion is what splices and trimming
        improve from."""
        if self.goal is not None and self.solved is not None:
            return self.solved[0]
        return self.best[1] if self.best else R.MAX_TICKS

    def solve(self, pads, state):
        """True when the state breaks the goal earlier than any seen."""
        if self.goal is None or not state['broken_targets'] >> self.goal & 1:
            return False
        if self.solved is None or state['tick'] < self.solved[0]:
            self.solved = (state['tick'], pads, state)
            return True
        return False

    def round(self):
        """One round of expansion; True when the best route or the goal's
        earliest break improved. `best_changed` says whether a completion did."""
        self.best_changed = False
        bound = self.bound()
        cells = []
        if self.launches:
            count = max(1, self.workers // 3)
            if self.refinements:
                # A single launch slot alternates fresh/revisit rounds. Larger
                # shares always keep at least half available for fresh setups.
                reuse = count // 2 if count > 1 else self.stats['rounds'] % 2
                cells = self.refinements.select(reuse, self.rng, bound)
            cells += self.launches.select(count - len(cells), self.rng, bound,
                                          {c.state['hash'] for c in cells})
        if self.approaches and self.approaches.buckets:
            count = sum(self.rng.random() < 1 / 3 for _ in range(self.workers - len(cells)))
            cells += self.approaches.select(count, self.rng, bound, {c.state['hash'] for c in cells})
        cells += self.archive.select(self.workers - len(cells), self.rng, bound,
                                     {c.state['hash'] for c in cells})
        require(cells, 'archive has nothing left to expand')
        plans = []
        for cell in cells:
            self.archive.note_chosen(cell)
            limit = min(self.macro_limit, bound - cell.tick)
            macros = []
            slot, distance = self.archive.next_target(cell)
            if not cell.struck and slot is not None and distance <= STRIKE_RADIUS:
                cell.struck = True
                self.stats['strikes'] += 1
                macros = [steps_of(m) for m in
                          self.moves.strikes(cell.state, toward_stick(cell, self.archive.track, slot), limit)]
            remaining = max(0, self.branch_count - len(macros))
            movement_count = remaining // 2 if self.movement_options and slot is not None else 0
            travel_count = remaining // 4 if self.ground_options and slot is not None else 0
            travel_kinds = {}
            for _ in range(travel_count):
                tx = self.archive.track[min(cell.tick, len(self.archive.track)) - 1][slot][0]
                toward = 1 if tx >= cell.state['position'][0] else -1
                option = navigation.GroundTravel.sample(cell.state, toward, self.rng)
                travel_kinds[len(macros)] = option.kind
                macros.append(option.program(self.session.origin, cell.state, min(self.movement_limit, bound-cell.tick)))
                self.ground_proposals[option.kind] += 1
            self.stats['ground_branches'] += travel_count
            macros += [self.moves.program(limit, cell.state) for _ in range(remaining - movement_count - travel_count)]
            seed = self.rng.randrange(1 << 63) if movement_count else 0
            self.stats['movement_branches'] += movement_count
            if self.persistent_movement and cell.launch_context is not None and movement_count:
                if cell.maneuver_goal != slot:
                    cell.maneuvers.clear()
                    cell.maneuver_goal = slot
                self.stats['persistent_expansions'] += 1
                self.stats['persistent_reuses'] += bool(cell.maneuvers)
            plans.append((cell, macros, movement_count, seed, min(self.movement_limit, bound - cell.tick), slot, travel_kinds))
        results = list(self.pool.map(self.evaluate_plan, plans))
        if self.refinements:
            # Copy new elites before child arrivals can evict their launch bins.
            self.refinements.offer([p[0] for p in plans])
        improved, ahead, expansions = False, [], []
        for plan, (programs, outcomes) in zip(plans, results):
            cell = plan[0]
            children = []
            expansions.append((cell, self.archive.next_target(cell)[0], children))
            for index, (program, outcome) in enumerate(zip(programs, outcomes)):
                self.stats['branches'] += 1
                if isinstance(outcome, R.RouteExecutionError):
                    state, macro = outcome, ()
                else:
                    state, macro = outcome
                    self.stats['program_ticks'] += len(macro)
                    self.motion_entries.update(outcome.motions)
                    self.program_stops[outcome.stop] += 1
                    if index in plan[6]:
                        kind = plan[6][index]
                        self.ground_executed[kind + '_dash_or_run'] += bool(outcome.motions.get(20) or outcome.motions.get(21))
                        if kind == 'waveland':
                            self.ground_executed['waveland_landed'] += bool(outcome.motions.get(236) and outcome.motions.get(43))
                    for step, ticks in zip(program, outcome.durations):
                        if ticks:
                            self.program_steps[step.until] += 1
                if isinstance(state, R.RouteExecutionError):
                    self.stats['native_stops'] += 1
                    line = state.stderr.decode(errors='replace').strip().splitlines()
                    reason = line[0] if line else f'exit {state.returncode}'
                    # The stopped program's durations died with it: keep the
                    # route to its bin and the program, which reproduce the stop.
                    self.stop_examples.setdefault(reason, cell.pads + macro)
                    self.stop_programs.setdefault(reason, dict(
                        limit=program.limit if isinstance(program, R.Program) else sum(s.max for s in program),
                        abort_on_timeout=program.abort_on_timeout if isinstance(program, R.Program) else False,
                        steps=[
                        {'pad': step.pad.hex(), 'min': step.min, 'max': step.max, 'until': step.until,
                         'param': step.param} for step in program]))
                    continue
                self.stats['checkpoints'] += len(outcome.checkpoints)
                for arrival in outcome.arrivals():
                    segment = macro[:arrival['tick'] - cell.tick]
                    pads = cell.pads + segment
                    if self.archive.allowed(arrival):
                        children.append(arrival)
                        improved |= self.solve(pads, arrival)
                    if arrival['terminal']:
                        # An out-of-order completion is not this order's route.
                        if arrival['outcome'] == COMPLETED and self.archive.settled(arrival):
                            improved |= self.complete(pads, arrival)
                        else:
                            self.stats['failures'] += 1
                        continue
                    if self.approaches:
                        self.approaches.offer(pads, arrival, cell, segment)
                    if self.launches:
                        self.launches.offer(pads, arrival, cell, segment)
                    # The separate pool observes intermediate approaches without
                    # flooding the ordinary archive. Always retain target progress.
                    keep = (arrival is outcome.state or self.checkpoints or
                            arrival['broken_targets'] != cell.state['broken_targets'])
                    if keep and self.archive.offer(pads, arrival, cell, segment):
                        cell.found += 1
                        self.stats['checkpoint_offers'] += arrival is not outcome.state
                        ahead.append(self.archive.cells[self.archive.key(arrival)])
        if self.refinements:
            self.refinements.retire(self.bound())
        # A new bin ahead of the best route's nearby states with the same broken
        # targets tries the rest of the best route from there.
        plans = [(cell, self.splices(cell)) for cell in ahead]
        plans = [(cell, suffixes) for cell, suffixes in plans if suffixes][:self.workers * 4]
        for (cell, suffixes), states in zip(plans, self.pool.map(lambda plan: self.expand(*plan), plans)):
            for suffix, state in zip(suffixes, states):
                self.stats['splices'] += 1
                if isinstance(state, dict) and state['terminal'] and state['outcome'] == COMPLETED:
                    improved |= self.complete(cell.pads + suffix[:state['tick'] - cell.tick], state)
        # Progress is the deepest count of broken targets and how early it came.
        levels = self.archive.levels()
        deepest = max(levels, default=0)
        progress = (deepest, -levels.get(deepest, 0), self.best[0] if self.best else None,
                    self.solved[0] if self.solved else None)
        if progress != self.progress:
            self.progress, self.stalled_rounds = progress, 0
        else:
            self.stalled_rounds += 1
        self.archive.stalled = self.stalled_rounds >= STALL_ROUNDS
        if self.stats['rounds'] % SPEED_ROUNDS == 0:
            self.archive.calibrate_speed()
        if self.archive.learn:
            self.archive.learn_round(expansions, self.macro_limit)
        self.stats['stalled_rounds'] += self.archive.stalled
        self.stats['rounds'] += 1
        self.stats['improvements'] += improved
        self.evict()
        return improved

    def route(self, pads):
        """A route from the origin: the prefix and the archive-relative pads."""
        return R.Route(self.session.origin.id, self.prefix + tuple(pads))

    def save_stops(self, folder, prefix=''):
        """Preserve one exact prefix/program reproducer per native-stop reason."""
        rows = []
        for index, (reason, pads) in enumerate(self.stop_examples.items()):
            name = f'{prefix}stop-{index:02d}'
            route = f'{name}.json'
            (Path(folder) / route).write_text(json.dumps(self.route(pads).to_json()) + '\n')
            program = None
            if reason in self.stop_programs:
                program = f'{name}-program.json'
                (Path(folder) / program).write_text(json.dumps(self.stop_programs[reason], indent=1) + '\n')
            rows.append(dict(reason=reason, route=route, program=program))
        return rows

    def report(self):
        frames, tick, pads, state = self.best if self.best else (None, None, None, None)
        masks = {cell.key[0] for cell in self.archive.cells.values()}
        return {'best_frames': frames, 'best_tick': tick,
                'best_centiseconds': state['timer_seconds'] * 100 + 99 * state['timer_subframes'] // 59 if state else None,
                'goal': self.goal, 'solved_tick': self.solved[0] if self.solved else None,
                'solved_ticks': self.solved[0] - self.root.tick if self.solved else None,
                'cells': len(self.archive.cells), 'masks': len(masks),
                'levels': self.archive.levels(), 'speed': round(self.archive.speed, 2),
                'corrections': len(self.archive.correction),
                'live_snapshots': sum(c.snapshot is not None for c in self.retained_cells()),
                'approach_cells': len(self.approaches.cells()) if self.approaches else 0,
                'approach_offers': self.approaches.offers if self.approaches else 0,
                'approach_picks': self.approaches.picks if self.approaches else 0,
                'approach_peak': self.approaches.peak if self.approaches else 0,
                'launch_cells': len(self.launches.cells()) if self.launches else 0,
                'launch_picks': self.launches.picks if self.launches else 0,
                'launch_offers': self.launches.offers if self.launches else 0,
                'launch_peak': self.launches.peak if self.launches else 0,
                'launch_surfaces': len(self.launches.buckets) if self.launches else 0,
                'maneuver_elites': sum(len(c.maneuvers) for c in self.launches.cells()) if self.launches else 0,
                'refinement': (dict(active=len(self.refinements.active), admitted=self.refinements.admitted,
                                   picks=self.refinements.picks, completed=self.refinements.completed,
                                   expired=self.refinements.expired, peak=self.refinements.peak,
                                   visits=self.refinements.visits,
                                   diverse=self.refinements.diverse,
                                   surface_peak=self.refinements.surface_peak,
                                   quota_deferrals=self.refinements.quota_deferrals,
                                   surfaces=[dict(context=k, admitted=n, picks=self.refinements.surface_picks[k])
                                             for k, n in self.refinements.surface_admissions.items()],
                                   elites=sum(len(c.maneuvers) for c in self.refinements.cells()))
                               if self.refinements else None),
                'ground_proposals': dict(self.ground_proposals), 'ground_executed': dict(self.ground_executed),
                'program_stops': dict(self.program_stops), 'program_steps': dict(self.program_steps),
                'motion_entries': dict(self.motion_entries),
                'executed_moves': {name: sum(self.motion_entries[m] for m in ids) for name, ids in
                                   {'dash': (20,), 'run': (21,), 'ground_jump': (25, 26), 'double_jump': (27, 28),
                                    'wall_jump': (203,), 'air_dodge': (236,)}.items()},
                **self.stats}

    def dump(self, path):
        """The archive as JSON for heatmap.py: every cell's position, tick,
        picks and finds, the collision lines at the root, the targets at the
        root's tick and the learned corrections."""
        tick = self.root.tick
        cells = [{'x': c.state['position'][0], 'y': c.state['position'][1], 'tick': c.tick,
                  'mask': c.key[0], 'chosen': c.chosen, 'found': c.found,
                  'air': c.state['ground_or_air'], 'category': category(c.state['motion_id'])}
                 for c in self.archive.cells.values() if not c.state['input_disabled']]
        targets = self.archive.track[min(tick, len(self.archive.track)) - 1]
        value = {'schema': 'btt.archive-dump.v1', 'origin': self.session.origin.id, 'root_tick': tick,
                 'goal': self.goal, 'solved_tick': self.solved[0] if self.solved else None,
                 'best_tick': self.best[1] if self.best else None,
                 'lines': self.root.geometry(), 'targets': {str(slot): list(p) for slot, p in targets.items()},
                 'guide_cell': GUIDE_CELL,
                 'corrections': [{'slot': slot, 'i': i, 'j': j, 'value': v}
                                 for (slot, (i, j)), v in self.archive.correction.items()],
                 'cells': cells}
        value['approaches'] = [dict(x=c.state['position'][0], y=c.state['position'][1], tick=c.tick,
                                   velocity=c.state['velocity'], jumps=c.state['jumps_used'],
                                   air=c.state['ground_or_air'], wall=c.state['wall'],
                                   chosen=c.chosen, distance=self.approaches.rank(c)[0])
                               for c in self.approaches.cells()] if self.approaches else []
        value['launches'] = [dict(x=c.state['position'][0], y=c.state['position'][1], tick=c.tick,
                                  velocity=c.state['velocity'], chosen=c.chosen, context=c.launch_context,
                                  elites=len(c.maneuvers), jumps=c.state['jumps_used'])
                             for c in self.launches.cells()] if self.launches else []
        value['refinements'] = [dict(hash=c.state['hash'], tick=c.tick, position=c.state['position'],
                                     context=c.launch_context, remaining=c.refinement_left,
                                     elites=len(c.maneuvers)) for c in self.refinements.cells()] if self.refinements else []
        Path(path).write_text(json.dumps(value) + '\n')


def main():
    import shortcuts as S
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    S.add_arguments(parser)
    parser.add_argument('--max-program-ticks', type=int,
                        help='discovery work cap checked at round boundaries; excludes optional refinement')
    parser.add_argument('--first-solution', action='store_true',
                        help='end discovery at first goal/completion, before optional post-refinement')
    parser.add_argument('--case', type=Path, required=True, help='origin case')
    parser.add_argument('--seed-route', type=Path, action='append', default=[],
                        help='route whose states seed the archive (none by default: the search starts from the start state alone)')
    parser.add_argument('--seed-recorded', action='store_true', help="also seed the case's recorded route")
    parser.add_argument('--ceiling-frames', type=int,
                        help='success: a route completing within this many timer frames (reported, never a bound)')
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--output', type=Path, required=True, help='directory for the best route and the log')
    parser.add_argument('--workers', type=int, default=os.cpu_count() or 1)
    parser.add_argument('--seed', type=int, default=1)
    parser.add_argument('--minutes', type=float, default=10)
    parser.add_argument('--target-frames', type=int, help='stop once a route completes within this many frames')
    parser.add_argument('--branches', type=int, default=64, help='macros per picked bin per round')
    parser.add_argument('--cell-size', type=float, default=10.0)
    parser.add_argument('--temperature', type=float, default=30.0)
    parser.add_argument('--snapshot-cap', type=int, default=6000)
    parser.add_argument('--speed', type=float, default=2.0, help='units per tick when guiding toward targets')
    parser.add_argument('--no-geometry', dest='geometry', action='store_false',
                        help='guide by straight lines instead of paths around the walls')
    parser.add_argument('--wall-aware-guide', action='store_true',
                        help='experimental: connect raster-boundary queries without crossing solid collision lines')
    parser.add_argument('--motion-key', action='store_true', help='bin by motion too')
    parser.add_argument('--order', default='', help='required opening: target slots (stage joint minus 199) in order, e.g. 4,0')
    parser.add_argument('--no-trim', dest='trim', action='store_false', help='do not trim each new best route')
    parser.add_argument('--prefix-route', type=Path, help='route whose first --prefix-ticks inputs precede the search')
    parser.add_argument('--prefix-ticks', type=int, default=0)
    parser.add_argument('--goal', type=int, help='target slot to break: a navigation puzzle rather than a full route')
    parser.add_argument('--key-velocity', action='store_true', help='bin by heading, rise or fall and wall jump too')
    parser.add_argument('--learn-guide', action='store_true',
                        help='raise the guide where expansion makes no headway, and let barren regions yield picks')
    parser.add_argument('--movement-options', action='store_true',
                        help='sample sustained jump chains and refine their parameters from each selected snapshot')
    parser.add_argument('--composable-movement', action='store_true',
                        help='experimental: use editable movement phases; implies --movement-options')
    parser.add_argument('--launch-pool', action='store_true', help='reserve expansion effort for grounded surface setups')
    parser.add_argument('--launch-cap', type=int, default=256)
    parser.add_argument('--diverse-refinements', action='store_true', help='cap leases per surface/position and balance admission; implies three refinements if unset')
    parser.add_argument('--launch-refinements', type=int, default=0,
                        help='extra expansions per promising exact launch (0 disables; implies persistent movement)')
    parser.add_argument('--persistent-movement', action='store_true',
                        help='keep maneuver elites at exact launch snapshots; implies --launch-pool and --movement-options')
    parser.add_argument('--ground-options', action='store_true', help='reserve proposals for dash, landing and waveland travel')
    parser.add_argument('--movement-limit', type=int, default=120, help='tick budget for compound movement programs')
    parser.add_argument('--checkpoints', action='store_true',
                        help='retain intermediate motion/contact arrivals and target breaks within programs')
    parser.add_argument('--approach-pool', action='store_true',
                        help='observe checkpoints into a bounded approach pool with a separate expansion share')
    parser.add_argument('--approach-cap', type=int, default=256)
    args = parser.parse_args()
    require(args.max_program_ticks is None or args.max_program_ticks > 0, 'program tick budget must be positive')
    require(not args.output.exists(), 'preserve existing search output')
    args.output.mkdir(parents=True)
    origin = R.Origin(args.case)
    order = tuple(int(slot) for slot in args.order.split(',')) if args.order else ()
    require(len(set(order)) == len(order) and all(0 <= slot < 10 for slot in order), 'invalid opening order')
    seeds = [R.load_route(path, origin) for path in args.seed_route] + ([origin.recorded] if args.seed_recorded else [])
    prefix = R.load_route(args.prefix_route, origin).pads[:args.prefix_ticks] if args.prefix_route else ()
    require(len(prefix) == args.prefix_ticks, 'prefix route is shorter than --prefix-ticks')
    log = (args.output / 'log.jsonl').open('w')
    started = perf_counter()
    first = None
    first_route = found_route = None
    with R.RouteSession(args.build_dir / 'scene-start-probe', args.asset_root, origin) as session, \
            Search(session, args.workers, args.seed, args.cell_size, args.temperature,
                   args.branches, snapshot_cap=args.snapshot_cap, speed=args.speed,
                   motion_key=args.motion_key, order=order,
                   geometry=args.geometry, prefix=prefix, goal=args.goal,
                   key_velocity=args.key_velocity, learn=args.learn_guide,
                   movement_options=args.movement_options, movement_limit=args.movement_limit,
                   checkpoints=args.checkpoints, approach_pool=args.approach_pool,
                   approach_cap=args.approach_cap, wall_aware_guide=args.wall_aware_guide,
                   composable_movement=args.composable_movement, launch_pool=args.launch_pool,
                   launch_cap=args.launch_cap, persistent_movement=args.persistent_movement,
                   ground_options=args.ground_options, launch_refinements=args.launch_refinements,
                   diverse_refinements=args.diverse_refinements) as search:
        for route in seeds:
            search.seed_route(route)
        if search.best is not None or search.solved is not None:
            first = dict(tick=search.solved[0] if args.goal is not None else search.best[1],
                         frames=search.best[0] if search.best else None,
                         seconds=round(perf_counter() - started, 3), program_ticks=0, branches=0, seeded=True)
            first_route = search.route(search.solved[1] if args.goal is not None else search.best[2])
        while perf_counter() - started < 60 * args.minutes:
            if args.max_program_ticks is not None and search.stats['program_ticks'] >= args.max_program_ticks:
                break
            if args.first_solution and (search.best is not None or search.solved is not None):
                break
            improved = search.round()
            if first is None and (search.best is not None or search.solved is not None):
                first = dict(tick=search.solved[0] if args.goal is not None else search.best[1],
                             frames=search.best[0] if search.best else None,
                             seconds=round(perf_counter() - started, 3),
                             program_ticks=search.stats['program_ticks'], branches=search.stats['branches'], seeded=False)
                first_route = search.route(search.solved[1] if args.goal is not None else search.best[2])
            if improved or search.stats['rounds'] % 50 == 0:
                row = dict(search.report(), seconds=round(perf_counter() - started, 1))
                log.write(json.dumps(row) + '\n')
                log.flush()
                print(json.dumps(row), flush=True)
            completed = improved and search.best is not None and search.best_changed
            if completed and not args.trim:
                search.seed_route(search.route(search.best[2]))
            if completed and args.trim and not args.first_solution:
                # Trimming removes the slack random macros leave; its states seed
                # the archive, so search continues from the trimmed route.
                trimmed, trim_report = trim(session, search.route(search.best[2]), args.workers)
                search.seed_route(trimmed)
                row = {'trimmed_frames': trim_report['final']['match_frames'], 'trim_seconds': trim_report['seconds']}
                log.write(json.dumps(row) + '\n')
                print(json.dumps(row), flush=True)
            if completed:
                (args.output / 'best.json').write_text(json.dumps(search.route(search.best[2]).to_json()) + '\n')
            if improved and search.solved is not None:
                (args.output / 'solved.json').write_text(json.dumps(search.route(search.solved[1]).to_json()) + '\n')
            if args.target_frames and search.best and search.best[0] <= args.target_frames:
                break
        search.dump(args.output / 'archive.json')
        report = dict(search.report(), seconds=round(perf_counter() - started, 1), seed=args.seed,
                      workers=args.workers, origin=origin.id, order=list(order), prefix_ticks=len(prefix),
                      ceiling_frames=args.ceiling_frames,
                      beat_ceiling=bool(search.best and args.ceiling_frames and search.best[0] < args.ceiling_frames),
                      native_stops=[{'reason': reason, 'ticks': len(pads)}
                                    for reason, pads in search.stop_examples.items()])
        report.update(first=first, max_program_ticks=args.max_program_ticks,
                      first_solution=args.first_solution, native_stop_count=search.stats['native_stops'],
                      executable_sha256=session.executable_sha256,
                      seed_route_sha256=[r.sha256() for r in seeds],
                      settings=json.loads(json.dumps(vars(args), default=str)))
        if args.goal is not None and search.solved is not None:
            found_route = search.route(search.solved[1])
        elif args.goal is None and search.best is not None:
            found_route = search.route(search.best[2])
        # Seeded first-solution runs may execute zero rounds. Persist their raw
        # result too, and retain the literal first success before later edits.
        if found_route is not None:
            raw_name = 'solved.json' if args.goal is not None else 'best.json'
            (args.output / raw_name).write_text(json.dumps(found_route.to_json()) + '\n')
        if first_route is not None:
            (args.output / 'first.json').write_text(json.dumps(first_route.to_json()) + '\n')
        report['first_route'] = 'first.json' if first_route is not None else None
        # The earliest state of each count of broken targets, as a route a later
        # run can seed from (portfolio.py resumes arms that have not completed).
        frontier = {}
        for cell in search.archive.cells.values():
            level = bin(cell.key[0]).count('1')
            if level not in frontier or cell.tick < frontier[level].tick:
                frontier[level] = cell
        for level, cell in frontier.items():
            if not cell.pads:
                continue
            (args.output / f'frontier-{level:02d}.json').write_text(
                json.dumps(search.route(cell.pads).to_json()) + '\n')
        search.save_stops(args.output)
    if args.shortcut_passes and found_route is not None:
        # Search owns many snapshots. Release them before post-refinement, and
        # retain the discovered artifacts and discovery cost independently.
        name = 'solved-refined.json' if args.goal is not None else 'best-refined.json'
        with R.RouteSession(args.build_dir / 'scene-start-probe', args.asset_root, origin) as session:
            refined, refinement = S.refine_route(session, found_route, output=args.output / name,
                goal=args.goal, start_tick=len(prefix), workers=min(args.workers, 4),
                discovery_seconds=report['seconds'],
                discovery_work={k: report[k] for k in ('program_ticks', 'branches')},
                discovery_native_stops=report['native_stop_count'], **S.options(args))
        report['shortcut_refinement'] = refinement
        if args.goal is not None:
            report['discovery_solved_ticks'] = report['solved_ticks']
            report.update(solved_tick=refinement['final']['tick'], solved_ticks=refinement['refined_ticks'])
        else:
            report['discovery_best_frames'] = report['best_frames']
            report['discovery_best_tick'] = report['best_tick']
            state = refinement['final']
            report.update(best_frames=state['match_frames'], best_tick=state['tick'],
                          best_centiseconds=state['timer_seconds'] * 100 + 99 * state['timer_subframes'] // 59,
                          beat_ceiling=bool(args.ceiling_frames and state['match_frames'] < args.ceiling_frames))
        report['refined_route'] = name
    report['pipeline_seconds'] = round(perf_counter() - started, 3)
    (args.output / 'report.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))


if __name__ == '__main__':
    main()
