#!/usr/bin/env python3
"""Archive route search: a Go-Explore-style search over kept snapshots.

The archive bins states by which targets are broken and a coarse fighter state
(position cell, ground or air, jumps used, own live items, facing, motion), and keeps the
earliest state reaching each bin together with its route. Each round picks bins,
restores each one's kept snapshot (route_server.c 'K') and branches random
macros from it: one to three moves, each a press (jump, attack, c-stick, special,
shield, or nothing) with a stick direction from the technique vocabulary, then a
stick hold; some open with a technique the bin's state allows (techniques.py),
timed from the fighter's own jump squat. Half the branches are sustained
movement options (navigation.py): jump chains with wall jumps and air dodges,
sampled broadly and then refined around the best of the batch. Every branch's
end state is offered back to the archive, and every intermediate arrival the
server observes is offered to two bounded side pools that the main archive's
earliest-arrival rule would otherwise discard: the approach pool keeps
near-target states by contact, momentum and jump resources, and the launch
pool keeps grounded setups spread over the course's surfaces. A completion that
beats the best route replaces it. A new bin ahead of the best route's nearby
states with the same broken targets also tries the best route's remaining
inputs from the nearest of them (a splice), so an improvement partway through
is carried to completion.

Each pick chooses a count of broken targets, mostly the deepest reached, then a
bin with that count, favouring an early tick plus the travel time to the nearest unbroken
target (targets move with the stage alone, so one neutral run tracks them) and
bins picked less often. The guide's distance is corrected as the search runs: a
cell whose expansions make no headway is priced at least as far as its best
successor (an LRTA* update), so the foot of a wall the field prices as nearly
free stops absorbing picks. A third of each round's picks come from the launch
pool and about a third of the rest from the approach pool. Every depth of the
route is explored, an earlier state at one depth is carried to the next, and
expansion leans toward the next target. Only completion time is scored;
techniques and quirks are moves to try, never rewards. Seed routes put every state along them in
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
import gzip
import itertools
import json
import math
import os
from pathlib import Path
import random
from time import perf_counter

import route as R
from dtm_intake import ROOT, require
import techniques as T
import features as X
import navigation
import families as F
import mined as M
from geometry import CELL as GUIDE_CELL, Guide, UPWARD as CLIMB, floor_points, floor_under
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
# Floor goals (Search floors=) take guide slots from here up, above the ten targets.
FLOOR_SLOT = 100
# Horizontal speed (units per tick) below which a pool's momentum context reads as still.
VELOCITY_DEAD_BAND = 0.3
# With the learned guide, a region's pick weight is scaled by its yield (new
# cells per pick), never below this floor, so barren regions keep a trickle of picks.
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

    def move(self, squat, press=None, stick=None):
        """One press and a stick hold. A jump is a tap (short hop) or held
        through the fighter's own jump squat (full hop). A family fixes the
        press and stick (families.py); otherwise both are random."""
        rng = self.rng
        stick = rng.choice(DIRECTIONS) if stick is None else stick
        press = rng.choice(PRESSES) if press is None else press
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

    def triggered(self, state, kind=None):
        """A move whose timing the server decides from the fighter's state
        (route_server.c 'M'), with the conditions' parameters drawn here:
          waveland     drift until near the floor, air dodge at a landing angle
          apex         jump, drift until falling, then a double jump, air dodge,
                       fast fall, aerial or special
          apex chain   jump, and at each apex the next resource: a double jump,
                       then a special, then an upward air dodge
          wall jump    drift left or right until touching a wall, flick away
          land         drift until airborne then grounded, then a grounded technique
        Any of them may first wait until the fighter can act."""
        rng, S = self.rng, R.Step
        direction = rng.choice(DIRECTIONS)
        drift = self.pad(stick=direction)
        squat = round(state['jumpsquat'])
        kind = rng.choice(('waveland', 'apex', 'apex-chain', 'wall-jump', 'land')) if kind is None else kind
        if kind == 'waveland':
            angle = rng.choice(T.LANDING)
            steps = [S(drift, 0, 90, 'near-floor', rng.choice((2.0, 4.0, 8.0, 12.0))),
                     S(self.pad(('L',), T.STICKS[angle], triggers=(140, 0)), 1, 1)]
        elif kind == 'apex':
            side = T.STICKS['right' if state['facing'] > 0 else 'left']
            then = rng.choice([[self.pad(('X',), T.STICKS[rng.choice(T.DRIFT)])],
                               [self.pad(('L',), rng.choice(DIRECTIONS), triggers=(140, 0))],
                               [self.pad(), self.pad(stick=T.STICKS['down'])],
                               [self.pad(cstick=rng.choice(CSTICK))],
                               [self.pad(('B',), rng.choice(((0, 0), T.STICKS['up'], side, T.STICKS['down'])))]])
            steps = [S(self.pad(('X',)), 1, rng.choice((1, squat + 1))), S(drift, 1, 90, 'falling')]
            steps += [S(pad, 1, 1) for pad in then]
        elif kind == 'apex-chain':
            # Every resource at its own apex, each to full extent: the shape of
            # a maximal climb, with no fighter named (which special rises is
            # the engine's business, so its direction is drawn). Each stage
            # drifts its own way, since a climb may have to lean away from a
            # ceiling and then back over an edge.
            side = T.STICKS['right' if state['facing'] > 0 else 'left']
            special = self.pad(('B',), rng.choice((T.STICKS['up'], (0, 0), side)))
            drifts = [rng.choice(T.DRIFT) for _ in range(3)]
            lean = [T.STICKS[d] for d in drifts]
            steps = [S(self.pad(('X',), lean[0]), squat + 1, squat + 1), S(self.pad(stick=lean[0]), 1, 90, 'falling'),
                     S(self.pad(('X',), lean[1]), 1, 1), S(self.pad(stick=lean[1]), 1, 90, 'falling'),
                     S(special, 1, 1), S(self.pad(stick=lean[2]), 1, 90, 'falling'),
                     S(self.pad(('L',), T.STICKS[rng.choice(('up', 'up-left', 'up-right'))], triggers=(140, 0)), 1, 1)]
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


    def candidates(self, state):
        """Every family (families.py) the state allows."""
        names = [name for name, _ in self.techniques.for_state(state)]
        return [(opening, press, direction) for opening in F.openings_for(state, names)
                for press in PRESSES for direction in F.DIRECTION_CLASSES]

    def program_for(self, limit, state, family):
        """A macro of the family: its opening, then a first move with its press
        and a stick of its direction class, then up to two random moves."""
        opening, press, direction = family
        facing = state['facing']
        squat = round(state['jumpsquat'])
        sticks = [d for d in DIRECTIONS if F.direction_class(d, facing) == direction] or [(0, 0)]
        steps = []
        pads = []
        if opening.startswith('trig:'):
            steps += self.triggered(state, opening[5:])
        elif opening.startswith('tech:'):
            options = [p for name, p in self.techniques.for_state(state) if F.technique_class(name) == opening[5:]]
            if options:
                pads += self.rng.choice(options)
        pads += self.move(squat, press, self.rng.choice(sticks))
        for _ in range(self.rng.randint(0, 2)):
            pads += self.move(squat)
        if steps:
            pads = pads[:self.rng.choice((8, 16, 32))]
        return fit(steps + steps_of(tuple(pads[:limit]) or (self.pad(),)), limit)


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


# Cell ids name archive states in branch logs and tree dumps; they follow the
# creation order, which a seed fixes, and never enter the search's decisions.
CELL_IDS = itertools.count()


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
    fired: bool = False          # projectile strikes (envelopes.py) already tried from here
    approach_distance: float = math.inf  # refreshed when selecting from the separate pool
    guide: tuple | None = None   # (correction epoch, slot, distance) memo of Archive.next_target
    learned: tuple | None = None  # (slot, value) memo of Archive.learned_values
    id: int = field(default_factory=lambda: next(CELL_IDS))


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


def key_of(state, size, motion=False):
    """A state's bin. While the fighter ignores input (its entry), each tick has
    its own bin: those states differ only in how soon control starts, and one
    bin for all of them would keep only the first. Otherwise: broken targets,
    position cell, ground or air, jumps, own items, facing, and the movement
    category (category()), so a knockback, a recovery or a committed action is
    new ground rather than a later arrival where the fighter already was. With
    `motion` every motion, free movement included, is part of the key."""
    if state['input_disabled']:
        return (state['broken_targets'], 'entry', state['tick'])
    x, y = state['position']
    key = (state['broken_targets'], math.floor(x / size), math.floor(y / size), state['ground_or_air'],
           state['jumps_used'], state['own_items'] > 0, state['facing'] > 0,
           category(state['motion_id']))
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
    def __init__(self, cell_size, temperature, track, speed, motion=False, order=(), learn=True, base=()):
        self.cells, self.seen, self.order = {}, set(), tuple(order)
        self.region_chosen, self.region_found, self.stalled, self.guide = Counter(), Counter(), False, None
        self.cell_size, self.temperature, self.motion = cell_size, temperature, motion
        self.track, self.speed, self.learn = track, speed, learn
        # Targets the root state had already broken: a search from a mid-route
        # state judges its opening on the breaks that follow them.
        self.base = tuple(base)
        # Learned guide corrections (units of path length) by target and guide
        # cell, added to the field's distance: next_target() reads them,
        # learn_round() raises them where expansion made no headway.
        self.correction = {}
        self.epoch = 0   # bumps when corrections change; invalidates Cell.guide memos
        self.excluded = set()   # guide slots no longer sought (floor goals already landed on)
        # Floor-graph guidance (graph.py FloorGraph): a grounded state is priced
        # by the ticks the graph needs from its floor to the floor nearest the
        # target plus the field from there; an airborne state by the nearest
        # floor it could land on. The field alone prices a climb it cannot see
        # as nearly free; the graph knows what the search has actually done.
        self.graph, self.graph_lines, self.land, self._floor_cost = None, None, {}, {}
        # A learned critic (set_critic) adds a selection policy; without one
        # the shares and the random stream are the defaults'.
        self.critic, self.shares, self.stalled_shares = None, SHARES, STALLED_SHARES
        # Reach pricing (set_reach): a state is priced by the best of its own
        # position and the positions its unspent jumps, wall jump and special
        # can still lift it to, each lift costed as a climb, so the field's
        # missing paths (a ledge above a wall) stop pricing as unreachable.
        self.attributes, self.reach_pricing = None, False
        # A macro planner (set_planner, macro.py) chooses the next target by
        # the cheapest planned order of the rest rather than by nearness; the
        # guide still prices the distance to it, so it is a soft prior.
        self.planner = None

    def set_reach(self, attributes):
        self.attributes, self.reach_pricing = attributes, True

    def set_planner(self, planner):
        self.planner = planner

    def set_critic(self, critic, attributes, jumps_max, share, macro_limit):
        """A learned critic (rl_model.NumpyCritic) as one more selection
        policy, taking `share` of the picks from the others in proportion."""
        self.critic, self.critic_attributes, self.critic_jumps = critic, attributes, jumps_max
        self.critic_macro = macro_limit
        self.shares = {k: v * (1 - share) for k, v in SHARES.items()} | {'learned': share}
        self.stalled_shares = {k: v * (1 - share) for k, v in STALLED_SHARES.items()} | {'learned': share}
        self._line_indices = {}
        self.critic_calls = self.critic_rows = 0

    def learned_values(self, cells):
        """The critic's value of each cell toward its next target (memoised
        per cell and slot; computed for the missing ones in one batch): ticks
        to break it for a target critic, the expected advantage of expanding
        it for a pick critic. None where the cell has no target."""
        missing, rows = [], []
        for cell in cells:
            slot = self.next_target(cell)[0]
            if cell.learned is not None and cell.learned[0] == slot:
                continue
            if slot is None:
                cell.learned = (None, None)
                continue
            state = cell.state
            x, y = state['position']
            tick = state['tick']
            start = next((t for t, _ in reversed(self.guide.samples) if t <= tick), self.guide.samples[0][0])                 if self.guide else 0
            index = self._line_indices.get(start)
            if index is None:
                index = self._line_indices[start] = X.LineIndex(self.guide.lines_at(tick) if self.guide else ())
            actionable = not state['input_disabled'] and (state['motion_id'] in FREE or bool(state['allow_interrupt']))
            kind = X.kind_of(category(state['motion_id']), state['allow_interrupt'])
            target = self.track[min(tick, len(self.track)) - 1][slot]
            remaining = 10 - bin(state['broken_targets']).count('1')
            rows.append(X.critic(state, kind, actionable, target, self.prior(slot, x, y, tick), index,
                                 self.critic_attributes, self.critic_jumps, remaining))
            missing.append((cell, slot))
        if rows:
            values = self.critic.ticks(rows) if self.critic.kind == 'target' else self.critic.predict(rows)
            for (cell, slot), value in zip(missing, values):
                cell.learned = (slot, value if math.isfinite(value) else None)
            self.critic_calls += 1
            self.critic_rows += len(rows)
        return [cell.learned[1] for cell in cells]

    def lifts(self, state):
        """Cumulative heights the fighter can still gain from this state by its
        measured attributes: each remaining aerial jump (a full hop first when
        grounded), then an unspent wall jump, then the best special while it
        is still available (free movement, not special fall)."""
        a = self.attributes
        heights, total = [], 0.0
        if not state['ground_or_air']:
            total += a.full_hop or 0.0
            heights.append(total)
        left = max(0, (a.jumps_max or 1) - state['jumps_used'])
        for _ in range(min(left, 5)):
            total += a.double_jump or 0.0
            heights.append(total)
        if state['can_wall_jump'] and not state['wall_jumps_used'] and a.wall_jump_dy:
            total += a.wall_jump_dy
            heights.append(total)
        if a.special_rise and state['motion_id'] in FREE:
            total += a.special_rise
            heights.append(total)
        return [h for h in heights if h > 0]

    def set_graph(self, graph, lines, attributes):
        """Price every target from every floor by the field, but only where the
        target is no higher above the floor than the fighter's measured reach
        from the ground (`attributes`, sim.py: full hop, every aerial jump, a
        wall jump): the field prices any climb as cheap, and that optimism is
        what the graph is for. Floors are the lines at the root; moving floors
        are priced where they start. The track already carries a guide slot
        per floor (FLOOR_SLOT + floor), which airborne states are priced by."""
        self.graph, self.graph_lines, self._floor_cost, self.attributes = graph, lines, {}, attributes
        self.excluded.update(FLOOR_SLOT + floor for floor in graph.nodes)
        jumps = max(0, (attributes.jumps_max or 1) - 1)
        self.climb = (attributes.full_hop or 0.0) + (attributes.double_jump or 0.0) * jumps + (attributes.wall_jump_dy or 0.0)
        for slot in self.track[0]:
            if slot >= FLOOR_SLOT:
                continue
            self.land[slot] = {}
            target_y = self.track[0][slot][1]
            for floor in graph.nodes:
                points = floor_points(lines[floor])
                if target_y - min(y for _, y in points) > self.climb:
                    self.land[slot][floor] = math.inf
                else:
                    self.land[slot][floor] = min(self.prior(slot, x, y + 1.0, 0) for x, y in points)

    def air_reach(self, state):
        """How much higher an airborne fighter can still get: its aerial jumps
        left and an unspent wall jump, by the measured attributes."""
        a = self.attributes
        left = max(0, (a.jumps_max or 1) - state['jumps_used'])
        reach = (a.double_jump or 0.0) * left
        if state['can_wall_jump'] and not state['wall_jumps_used']:
            reach += a.wall_jump_dy or 0.0
        return reach

    def floor_cost(self, slot, floor):
        """Distance-equivalent of the cheapest way from a floor to a target:
        graph ticks at the estimated speed to a floor, then the field."""
        key = (slot, floor, self.speed)
        cost = self._floor_cost.get(key)
        if cost is None:
            reach = self.graph.ticks[floor]
            cost = self._floor_cost[key] = min((self.speed * reach[other] + self.land[slot][other]
                                                for other in reach if other in self.land[slot]), default=math.inf)
        return cost

    def estimate_state(self, slot, state):
        """Path length to a target from a state: by the floor graph when one
        is set, else the field; with any learned correction."""
        x, y = state['position']
        if self.graph is None:
            if not self.reach_pricing:
                return self.estimate(slot, x, y, state['tick'])
            best = self.prior(slot, x, y, state['tick'])
            for lift in self.lifts(state):
                best = min(best, self.prior(slot, x, y + lift, state['tick']) + lift * CLIMB)
            return best + self.correction.get((slot, self.guide_cell(x, y)), 0.0)
        direct = self.prior(slot, x, y, state['tick'])
        floor = floor_under(self.graph_lines, state)
        if floor is not None:
            cost = self.floor_cost(slot, floor)
        else:
            # Airborne: the field to each floor it can still rise to, then the
            # floor's own price.
            ceiling = y + self.air_reach(state)
            prices = {f: self.prior(FLOOR_SLOT + f, x, y, state['tick']) + self.floor_cost(slot, f)
                      for f in self.graph.nodes}
            within = [prices[f] for f, node in self.graph.nodes.items() if node['y'][0] <= ceiling]
            # Below every floor (falling out of the course) the price stays
            # finite so selection weights do; such states die soon anyway.
            cost = min(within) if within else min(prices.values())
        # A target within striking distance is near whatever the graph says.
        if direct <= STRIKE_RADIUS:
            cost = min(cost, direct)
        return cost + self.correction.get((slot, self.guide_cell(x, y)), 0.0)

    def key(self, state):
        return key_of(state, self.cell_size, self.motion)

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
        opening done the macro planner's next target when one is set, else
        the nearest unbroken target: the path around the course's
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
        elif self.planner is not None:
            slot, _ = self.planner.next_target(x, y, mask, cell.tick, grounded=not cell.state['ground_or_air'])
            if slot is not None and slot in targets and slot not in self.excluded:
                return slot, self.estimate_state(slot, cell.state)
        best = (None, 0.0)
        for slot in targets:
            if not mask >> slot & 1 and slot not in self.excluded:
                distance = self.estimate_state(slot, cell.state)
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
                    if rate > 0 and math.isfinite(rate):
                        rates.append(rate)
        if len(rates) >= 20:
            rates.sort()
            speed = min(SPEED_RANGE[1], max(SPEED_RANGE[0], rates[int(len(rates) * 0.9)]))
            if speed != self.speed:
                self.speed = speed
                self.epoch += 1     # graph-priced estimates depend on the speed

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
            here = self.estimate_state(slot, cell.state)
            costs = []
            for state in children:
                if state['broken_targets'] >> slot & 1:
                    costs.append((state['tick'] - cell.tick) * self.speed)
                else:
                    costs.append((state['tick'] - cell.tick) * self.speed + self.estimate_state(slot, state))
            observed = min(costs) if costs else macro_limit * self.speed + here
            if observed > here and math.isfinite(observed) and math.isfinite(here):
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
                        if short > 0 and math.isfinite(short):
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

    def weight(self, policy, cell, first_tick, first_estimate, estimate, learned=None):
        if policy == 'learned':
            # `learned` is (the cell's learned estimate, the least among the
            # candidates), priced as the guided policy prices its own; a cell
            # the critic cannot price gets a negligible weight.
            value, best = learned
            if value is None:
                weight = 1e-9
            else:
                weight = math.exp(-(value - best) / self.temperature) / math.sqrt(1 + cell.chosen)
        elif policy == 'guided':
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
        shares = self.stalled_shares if self.stalled else self.shares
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
            if policy == 'learned':
                # A target critic estimates the cell's own ticks to the break;
                # a pick critic the advantage its best proposal will realize,
                # so the cell's best child is expected at its estimate less
                # that many macros' worth of headway (Search.advantage): a
                # learned one-step lookahead on the guided estimate.
                values = self.learned_values(cells)
                learned = [None if v is None else c.tick + v if self.critic.kind == 'target' else e - v * self.critic_macro
                           for c, e, v in zip(cells, estimates, values)]
                known = [v for v in learned if v is not None]
                if not known:
                    policy = 'guided'
                else:
                    best = min(known)
                    weights = [self.weight(policy, c, first_tick, first_estimate, e, (v, best))
                               for c, e, v in zip(cells, estimates, learned)]
            if policy != 'learned':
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
        self.size = 0               # cells across every bucket, kept as they change
        self.offers = self.picks = self.peak = 0

    def cells(self):
        return [c for bucket in self.buckets.values() for c in bucket.values()]

    @staticmethod
    def close_cell(cell):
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
        if old is None:
            self.size += 1
        bucket[region] = cell
        if len(bucket) > self.PER_CONTEXT:
            worst = max(bucket, key=lambda key: self.rank(bucket[key]))
            self.close_cell(bucket.pop(worst))
            self.size -= 1
        # Shrink the most populated context first so a mass of airborne states
        # cannot crowd out every grounded or differently resourced setup. Only
        # the fullest buckets can hold the maximum, so the full key (the
        # costly part) is ranked among them alone, in the same order, which
        # picks the same bucket as ranking every one.
        while self.size > self.capacity:
            fullest = max(map(len, self.buckets.values()))
            key = max((k for k, b in self.buckets.items() if len(b) == fullest),
                      key=lambda k: (-k[0].bit_count(), max(self.rank(c) for c in self.buckets[k].values())))
            crowded = self.buckets[key]
            worst = max(crowded, key=lambda k: self.rank(crowded[k]))
            self.close_cell(crowded.pop(worst))
            self.size -= 1
            if not crowded:
                del self.buckets[key]
        accepted = self.buckets.get(context, {}).get(region) is cell
        self.offers += accepted
        self.peak = max(self.peak, self.size)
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


class Search:
    def __init__(self, session, workers, seed, cell_size=10.0, temperature=30.0,
                 branches=64, macro_limit=48, snapshot_cap=6000, speed=2.0, motion_key=False, order=(),
                 geometry=True, prefix=(), goal=None, floors=(), learn=True,
                 movement_options=True, movement_limit=120,
                 approach_pool=True, approach_cap=256, launch_pool=True, launch_cap=256, graph=None,
                 any_order=False, projectiles=False, families=False, reach_pricing=False, branch_log=None,
                 mined=None, critic=None, critic_share=0.25, policy=None, policy_share=0.25, policy_limit=240,
                 policy_temperature=1.0, macro_prior=False, meso_policy=None, meso_share=0.25, meso_limit=None,
                 meso_temperature=1.0, asset_root=None):
        """A search from the origin's start state, or from `prefix` ticks of
        inputs on it. With `goal` (a target slot) the search is a navigation
        puzzle: it records the first state that breaks the goal and then only
        looks for earlier ones; the goal is the required opening unless `order`
        says otherwise. With `floors` (indices into the root's collision lines)
        the search is a travel puzzle: it records the first grounded,
        input-enabled state on each of those floors (`landings`) and the guide
        prices distance to the floors still unreached rather than to targets.
        The archive's pads are relative to the prefix. The learned guide,
        movement options and both pools are on by default and switched off
        only for ablations. `graph` (a graph.py FloorGraph or its report path)
        prices targets by the floors the search has already found routes
        between, and seeds its routes where the prefix lets them replay. With
        `any_order` a goal is not the required opening: other targets may break
        first, as they do on the graph's routes. With `projectiles` the
        fighter's measured projectile envelope (envelopes.py) seeds the guide
        from every firing position and a cell whose offset to a target an
        envelope covers tries the covering special as a strike. With
        `families` ordinary macros are drawn by family (families.py), each
        family resampled by the advantage its proposals realized in this run.
        With `mined` (a mined.py library, its file, or a directory of one per
        origin) a share of each pick's ordinary macros replays segments mined
        from earlier branch logs for the cell's state class. With `policy` (an
        exported rl_train navigator, rl_policy.py) a share of them are the
        policy's closed-loop rollouts toward the cell's next target, each up to
        `policy_limit` ticks rather than the macro limit, as it was trained.
        With `meso_policy` (an exported rl_meso_train skill) a share of them
        are its rollouts toward the macro planner's next landing for the cell
        (`meso_limit` ticks, by default its training horizon)."""
        require(workers >= 1, 'search needs at least one worker')
        require(0 < movement_limit <= R.MAX_TICKS, 'invalid movement program budget')
        require(goal is None or not floors, 'a search has a target goal or floor goals, not both')
        if graph is not None:
            from graph import FloorGraph
            graph = graph if isinstance(graph, FloorGraph) else FloorGraph.load(graph)
            require(graph.origin == session.origin.id, 'the floor graph belongs to another origin')
        self.session, self.workers = session, workers
        self.rng = random.Random(seed)
        self.moves = Moves(session.origin, self.rng)
        self.prefix, self.goal, self.floors = tuple(prefix), goal, frozenset(floors)
        self.landings = {}                   # floor index: (tick, pads, state), the first landing on each
        if goal is not None and not order and not any_order:
            order = (goal,)
        self.branch_count, self.macro_limit, self.snapshot_cap = branches, macro_limit, snapshot_cap
        self.movement_options, self.movement_limit = movement_options, movement_limit
        self.server = R.RouteServer(session)
        self.root = self.server.keep(self.prefix)
        if goal is not None:
            require(not self.root.state['broken_targets'] >> goal & 1, 'the prefix already broke the goal')
        track = target_track(session, TRACK_TICKS)
        if graph is not None:
            # Guide slots for every floor, so airborne states can be priced to
            # the floors they can land on (Archive.set_graph excludes them as goals).
            lines = self.root.geometry()
            require(graph.matches(lines), 'the floor graph was built on different floors')
            points = {f: floor_points(lines[f]) for f in graph.nodes}
            track = [{**targets, **{FLOOR_SLOT + f: points[f][tick % len(points[f])] for f in graph.nodes}}
                     for tick, targets in enumerate(track)]
        if self.floors:
            # Each floor is a guide target of its own, seeded along its whole
            # length; the real targets leave the guide so it pulls toward floors.
            lines = self.root.geometry()
            require(all(0 <= f < len(lines) and lines[f][4] == 1 for f in self.floors), 'floor goals must index floor lines')
            points = {f: floor_points(lines[f]) for f in self.floors}
            track = [{FLOOR_SLOT + f: points[f][tick % len(points[f])] for f in self.floors} for tick in range(len(track))]
        self.archive = Archive(cell_size, temperature, track, speed, motion_key, order,
                               learn, opening_of(self.root.state))
        self.approaches = Approaches(self.archive, approach_cap) if approach_pool else None
        self.pool = ThreadPoolExecutor(workers)
        self.best = None                     # (frames, tick, pads, state)
        self.solved = None                   # (tick, pads, state): the goal's earliest break
        self.best_changed = False
        self.path = {}                       # a seeded best route's states by mask: (tick, position, velocity)
        self.path_pads = ()                  # that route's inputs (the best may be newer until reseeded)
        self.stats = {'rounds': 0, 'branches': 0, 'native_stops': 0, 'failures': 0, 'improvements': 0,
                      'splices': 0, 'memory_evictions': 0, 'stalled_rounds': 0,
                      'strikes': 0, 'fires': 0, 'envelope_probes': 0, 'envelope_ticks': 0,
                      'movement_branches': 0, 'program_ticks': 0}
        self.program_stops = Counter()
        self.program_steps = Counter()
        self.motion_entries = Counter()
        self.progress, self.stalled_rounds = None, 0
        # The projectile envelope starts from the cached spawn calibration and
        # grows during the search: each new launch-pool surface is probed once
        # (grow_envelope), since walls near the spawn truncate what one probe sees.
        self.envelope, self.probed_surfaces, self.speed, self.geometry = None, set(), speed, geometry
        if projectiles:
            from envelopes import Envelope
            self.envelope = Envelope.load_or_calibrate(self.root, session.origin, session)
        if geometry:
            self.build_guide()
        self.launches = Launches(self.archive, self.root.geometry(), launch_cap) if launch_pool else None
        if self.launches and self.envelope is not None and not self.root.state['ground_or_air']:
            self.probed_surfaces.add(self.launches.surface(self.root.state))
        if graph is not None:
            # The fighter's reach, measured by sim.py's calibration probes.
            from types import SimpleNamespace
            from sim import Attributes
            attributes = Attributes.load_or_calibrate(SimpleNamespace(root=self.root, origin=session.origin,
                                                                      session=session, lines=lines))
            self.archive.set_graph(graph, lines, attributes)
            # The graph's routes to every floor are the search's own earlier
            # discoveries: seeded, their states are stepping stones from the
            # first round, where the prefix lets them replay.
            self.stats['seeded_launches'] = 0
            for floor, pads in sorted(graph.launches.items()):
                if len(pads) > len(self.prefix) and pads[:len(self.prefix)] == self.prefix:
                    self.seed_route(R.Route(session.origin.id, pads))
                    self.stats['seeded_launches'] += 1
        # The start state itself is a bin, so a search needs no seed route.
        self.archive.offer((), self.root.state)
        if self.launches:
            self.launches.offer((), self.root.state)
        self.stop_examples, self.stop_programs = {}, {}
        self.bandit = F.Bandit() if families else None
        # The branch log (`--log-branches`): one gzip JSON line per executed
        # ordinary proposal, with the cell it left, the family drawn, the
        # program, its arrivals and the realized advantage, so a run's own
        # branches are the dataset mined macros and a learned proposer read.
        self.branch_log = gzip.open(branch_log, 'at') if branch_log else None
        self.branch_rows = 0
        # Mined segments (`--mined`) are matched to a cell by the geometry
        # around it at the root: a moving stage's later lines only shift the
        # preference, never what the engine runs.
        self.mined, self.mined_lines = None, None
        if mined is not None:
            self.mined = mined if isinstance(mined, M.Library) else M.Library.resolve(mined, session.origin.id)
            self.mined_lines = self.root.geometry()
            self.stats.update(mined_branches=0, mined_signature_hits=0, mined_class_misses=0)
        if critic is not None:
            # A learned critic (rl_model.py) trained under the declared split,
            # with the attributes it was trained on: measured on the real
            # course, never calibrated here on a virtual one.
            import rl_model
            from ledger import split_sha256
            from rl_offline import attributes_for
            loaded = rl_model.NumpyCritic(critic, split_sha256())
            vector, jumps = attributes_for(session.origin.id, session.executable_sha256)
            self.archive.set_critic(loaded, vector, jumps, critic_share, self.macro_limit)
        # A trained navigator (rl_policy.py, `--policy`) takes a share of each
        # pick's ordinary proposals, played closed-loop from the cell toward its
        # next target; its rollout ticks are the proposals' cost.
        self.proposer, self.policy_share = None, policy_share
        if policy is not None:
            import rl_policy
            self.proposer = rl_policy.Proposer(self, policy, policy_limit, policy_temperature)
        if reach_pricing:
            from types import SimpleNamespace
            from sim import Attributes
            self.archive.set_reach(Attributes.load_or_calibrate(SimpleNamespace(
                root=self.root, origin=session.origin, session=session, lines=self.root.geometry())))
        planner = self.macro_planner(asset_root) if macro_prior or meso_policy is not None else None
        if macro_prior:
            self.archive.set_planner(planner)
        # The meso skill (rl_policy.MesoProposer, `--meso-policy`) takes a
        # share of each pick's ordinary proposals, played toward the landing
        # the same planner crosses to next; its rollout ticks are their cost.
        self.meso, self.meso_share = None, meso_share
        if meso_policy is not None:
            import rl_policy
            self.meso = rl_policy.MesoProposer(self, meso_policy, planner, meso_limit, meso_temperature)

    def macro_planner(self, asset_root):
        """The macro planner (macro.py) over the virtual stage, or the course
        with its frame, priced by the origin's calibrated attributes."""
        import macro
        import sim
        import virtual_stage as V
        from definitions import COURSES
        session = self.session
        geometry, frame = session.virtual_stage, None
        if geometry is None:
            course = next(name for name, c in COURSES.items() if c.stage == session.setup['stage'])
            geometry, frame = V.from_course(asset_root, course), V.course_frame(asset_root, course)
        calibration = sim.CALIBRATION / f'{session.origin.id}-{session.executable_sha256[:12]}.json'
        require(calibration.is_file(), f'the macro planner needs the calibration {calibration.name} (sim.py --origin)')
        return macro.MacroPlanner(geometry, macro.load_physics(session.origin.id, session.executable_sha256),
                                  frame=frame)

    def meso_goal(self, cell):
        """(zone, sim.Goal) of the landing the cell crosses to next on the
        macro plan, or None (rl_policy.MesoProposer.landing). A pending
        required opening, or a puzzle's goal, fixes the next target;
        otherwise the plan chooses it, as `--macro-prior` does."""
        state = cell.state
        broken = opening_of(state)[len(self.archive.base):]
        order = self.archive.order
        target = order[len(broken)] if len(broken) < len(order) else self.goal
        if target is not None and state['broken_targets'] >> target & 1:
            target = None
        x, y = state['position']
        return self.meso.landing(cell.id, x, y, state['broken_targets'], cell.tick,
                                 not state['ground_or_air'], target)

    def close(self):
        if self.branch_log:
            self.branch_log.close()
        self.pool.shutdown()
        for cell in self.retained_cells():
            if cell.snapshot is not None:
                cell.snapshot.close()
        self.root.close()
        self.server.close()

    def retained_cells(self):
        return (list(self.archive.cells.values()) + (self.approaches.cells() if self.approaches else []) +
                (self.launches.cells() if self.launches else []))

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

    def advantage(self, cell, slot, here, outcome):
        """How much nearer a proposal's best arrival came than the guide
        expected, in macros at the guide's speed (families.py); None without
        a target or a finite estimate."""
        if here is None or slot is None:
            return None
        speed = self.archive.speed
        costs = []
        for state in outcome.arrivals():
            ticks = (state['tick'] - cell.tick) * speed
            if state['broken_targets'] >> slot & 1:
                costs.append(ticks)
            elif not state['terminal']:
                costs.append(ticks + self.archive.estimate_state(slot, state))
        observed = min(costs) if costs else self.macro_limit * speed + here
        if not (math.isfinite(observed) and math.isfinite(here)):
            return None
        return (here - observed) / (self.macro_limit * speed)

    def log_branch(self, cell, slot, here, family, program, outcome, mined=None, learned=None):
        state = cell.state
        steps = [{'pad': step.pad.hex(), 'min': step.min, 'max': step.max, 'until': step.until, 'param': step.param}
                 for step in program]
        row = {'round': self.stats['rounds'], 'cell': cell.id, 'parent': cell.parent.id if cell.parent else None,
               'tick': cell.tick, 'mask': state['broken_targets'],
               'position': state['position'], 'velocity': state['velocity'], 'facing': state['facing'],
               'air': state['ground_or_air'], 'jumps_used': state['jumps_used'], 'wall': state['wall'],
               'wall_jumps_used': state['wall_jumps_used'], 'motion': state['motion_id'],
               'category': category(state['motion_id']), 'percent': state['percent'],
               'on_platform': state['on_platform'], 'can_wall_jump': state['can_wall_jump'],
               'anim_frame': state['anim_frame'], 'allow_interrupt': state['allow_interrupt'],
               'input_disabled': state['input_disabled'], 'jumpsquat': state['jumpsquat'],
               'slot': slot, 'estimate': here,
               # The guide's own path length, without the learned correction
               # the estimate carries (the critic's stationary prior).
               'prior': None if slot is None or self.archive.guide is None else
                        round(self.archive.prior(slot, *state['position'], state['tick']), 3),
               'family': list(family) if family else None, 'program': steps, 'durations': list(outcome.durations),
               'stop': outcome.stop, 'pads': len(outcome.pads),
               'arrivals': [{'tick': a['tick'], 'position': a['position'], 'velocity': a['velocity'],
                             'mask': a['broken_targets'], 'air': a['ground_or_air'], 'motion': a['motion_id'],
                             'terminal': a['terminal']} for a in outcome.arrivals()],
               'advantage': self.advantage(cell, slot, here, outcome)}
        if mined is not None:
            row['mined'] = {'library': self.mined.id, 'segment': mined}
        if learned is not None and learned[0] == 'policy':
            row['policy'] = {'checkpoint': self.proposer.policy.meta['source_sha256']}
        elif learned is not None:
            row['meso'] = {'checkpoint': self.meso.policy.meta['source_sha256'], 'zone': learned[1]}
        self.branch_log.write(json.dumps(row) + '\n')
        self.branch_rows += 1

    def credit(self, cell, slot, here, family, outcome):
        """Credit the family with the proposal's advantage (families.py)."""
        advantage = self.advantage(cell, slot, here, outcome)
        if advantage is not None:
            self.bandit.observe(F.state_class(cell.state), family, advantage)

    def build_guide(self):
        """The guide's fields, seeded from the envelope's firing positions when
        there is one: a projectile's flight is priced at the guide's nominal speed."""
        reach = ()
        if self.envelope is not None and not self.envelope.empty:
            reach = [(dx, dy, dt * self.speed) for dx, dy, dt in self.envelope.reach(GUIDE_CELL)]
        with self.root.keep() as walker:
            self.archive.guide = Guide.build(walker, self.session.origin.neutral(), self.archive.track, TRACK_TICKS, reach)

    def grow_envelope(self, per_round=1):
        """Probe the projectile vocabulary from a launch-pool state on each
        surface not yet probed, at most `per_round` surfaces a round. New
        trajectories reseed the guide.
        """
        if self.envelope is None or not self.launches:
            return
        from envelopes import Envelope
        probed = 0
        for cell in self.launches.cells():
            if probed >= per_round:
                break
            surface = self.launches.surface(cell.state)
            if surface in self.probed_surfaces:
                continue
            self.probed_surfaces.add(surface)
            probed += 1
            try:
                grown, report = Envelope.calibrate(self.snapshot(cell), self.session.origin)
            except (R.RouteExecutionError, ValueError):
                continue
            self.stats['envelope_probes'] += 1
            self.stats['envelope_ticks'] += report['ticks']
            if self.envelope.merge(grown):
                # New trajectories reseed the guide; cells that already fired
                # keep their mark, since retrying every cell after each
                # growth spent hundreds of strikes per run for nothing measurable.
                if self.geometry:
                    self.build_guide()
                self.archive.epoch += 1

    def fires(self, cell, bound, per_target=2):
        """Projectile strikes from a cell: for each unbroken target whose offset
        the envelope covers, the covering specials (nearest arrival first),
        each held until the projectile is due; a longer budget than a macro,
        bounded by the best route."""
        state = cell.state
        facing = 1 if state['facing'] > 0 else -1
        x, y = state['position']
        squat = round(state['jumpsquat'])
        targets = self.archive.track[min(cell.tick, len(self.archive.track)) - 1]
        broken = opening_of(state)[len(self.archive.base):]
        wanted = self.archive.order[len(broken)] if len(broken) < len(self.archive.order) else None
        programs = []
        for slot, (tx, ty) in targets.items():
            if state['broken_targets'] >> slot & 1 or slot >= FLOOR_SLOT or (wanted is not None and slot != wanted):
                continue
            for name, dt in self.envelope.covering((tx - x) * facing, ty - y)[:per_target]:
                limit = min(max(self.macro_limit, dt + 40), bound - cell.tick)
                if limit > 0:
                    programs.append(self.envelope.strike(self.session.origin, name, facing, squat, dt, limit))
        return programs

    def run_programs(self, cell, programs):
        """Each program's (end state, inputs it held), or its native stop. The
        pools observe every intermediate arrival the server reports."""
        if self.approaches or self.launches:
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
                self.session.origin, cell.state, toward, movement_count, limit, random.Random(seed), score)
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
        """True when the state breaks the goal earlier than any seen, or is the
        first landing on one of the goal floors."""
        if self.floors:
            if (state['ground_or_air'] or state['input_disabled'] or state['terminal'] or
                    state['tick'] <= self.root.tick or len(self.landings) == len(self.floors)):
                return False
            lines = self.archive.guide.lines_at(state['tick']) if self.archive.guide else self.root.geometry()
            floor = floor_under(lines, state)
            if floor not in self.floors or floor in self.landings:
                return False
            self.landings[floor] = (state['tick'], pads, state)
            # The guide stops pulling toward a floor once it is reached.
            self.archive.excluded.add(FLOOR_SLOT + floor)
            self.archive.epoch += 1
            return True
        if self.goal is None or not state['broken_targets'] >> self.goal & 1:
            return False
        if self.solved is None or state['tick'] < self.solved[0]:
            self.solved = (state['tick'], pads, state)
            return True
        return False

    @property
    def floors_done(self):
        return bool(self.floors) and len(self.landings) == len(self.floors)

    def round(self):
        """One round of expansion; True when the best route or the goal's
        earliest break improved. `best_changed` says whether a completion did."""
        self.best_changed = False
        bound = self.bound()
        cells = []
        if self.launches:
            cells = self.launches.select(max(1, self.workers // 3), self.rng, bound)
        if self.approaches and self.approaches.buckets:
            count = sum(self.rng.random() < 1 / 3 for _ in range(self.workers - len(cells)))
            cells += self.approaches.select(count, self.rng, bound, {c.state['hash'] for c in cells})
        cells += self.archive.select(self.workers - len(cells), self.rng, bound,
                                     {c.state['hash'] for c in cells})
        require(cells, 'archive has nothing left to expand')
        plans, requests, meso_requests = [], [], []
        for cell in cells:
            self.archive.note_chosen(cell)
            limit = min(self.macro_limit, bound - cell.tick)
            macros = []
            slot, distance = self.archive.next_target(cell)
            if not cell.struck and slot is not None and distance <= STRIKE_RADIUS and not self.floors:
                cell.struck = True
                self.stats['strikes'] += 1
                macros = [steps_of(m) for m in
                          self.moves.strikes(cell.state, toward_stick(cell, self.archive.track, slot), limit)]
            if self.envelope is not None and not self.envelope.empty and not cell.fired and not self.floors:
                cell.fired = True
                fires = self.fires(cell, bound)
                self.stats['fires'] += len(fires)
                macros += fires
            remaining = max(0, self.branch_count - len(macros))
            movement_count = remaining // 2 if self.movement_options and slot is not None else 0
            tags = [None] * len(macros)
            ordinary = remaining - movement_count
            if self.mined is not None and ordinary:
                picks, matched = self.mined.draw(cell.state, self.mined_lines, self.rng, round(ordinary * M.SHARE))
                macros += [self.mined.program(index, limit) for index in picks]
                tags += [('mined', index) for index in picks]
                self.stats['mined_branches'] += len(picks)
                self.stats['mined_signature_hits'] += len(picks) if matched else 0
                self.stats['mined_class_misses'] += not picks
                ordinary -= len(picks)
            shared = ordinary
            if self.proposer is not None and ordinary and slot is not None:
                count = round(ordinary * self.policy_share)
                if count:
                    requests.append((len(plans), slot, bound - cell.tick, count))
                    ordinary -= count
            if self.meso is not None and ordinary and slot is not None and not self.floors:
                # Both learned shares are of the same ordinary count.
                count = min(ordinary, round(shared * self.meso_share))
                landing = self.meso_goal(cell) if count else None
                if landing is not None:
                    meso_requests.append((len(plans), landing, bound - cell.tick, count))
                    ordinary -= count
            if self.bandit is not None:
                chosen = self.bandit.choose(F.state_class(cell.state), self.moves.candidates(cell.state),
                                            self.rng, ordinary)
                macros += [self.moves.program_for(limit, cell.state, family) for family in chosen]
                tags += chosen
            else:
                macros += [self.moves.program(limit, cell.state) for _ in range(ordinary)]
            seed = self.rng.randrange(1 << 63) if movement_count else 0
            self.stats['movement_branches'] += movement_count
            plans.append((cell, macros, movement_count, seed, min(self.movement_limit, bound - cell.tick), slot, tags))
        if requests:
            asks = [(plans[i][0].pads, self.snapshot(plans[i][0]), plans[i][0].state, slot, limit)
                    for i, slot, limit, count in requests for _ in range(count)]
            rolled = iter(self.proposer.rollouts(asks, self.rng))
            for i, _, _, count in requests:
                found = [pads for pads in (next(rolled) for _ in range(count)) if pads]
                self.stats['program_ticks'] += sum(map(len, found))
                # Tags index the plan's programs, and ordinary macros carry
                # none without families, so a learned tag needs them padded.
                plans[i][6].extend([None] * (len(plans[i][1]) - len(plans[i][6])))
                plans[i][1].extend(steps_of(pads) for pads in found)
                plans[i][6].extend([('policy', None)] * len(found))
        if meso_requests:
            asks = [(plans[i][0].pads, self.snapshot(plans[i][0]), plans[i][0].state, goal, limit)
                    for i, (_, goal), limit, count in meso_requests for _ in range(count)]
            rolled = iter(self.meso.rollouts(asks, self.rng))
            for i, (zone, _), _, count in meso_requests:
                found = [pads for pads in (next(rolled) for _ in range(count)) if pads]
                self.stats['program_ticks'] += sum(map(len, found))
                plans[i][6].extend([None] * (len(plans[i][1]) - len(plans[i][6])))
                plans[i][1].extend(steps_of(pads) for pads in found)
                plans[i][6].extend([('meso', zone)] * len(found))
        results = list(self.pool.map(self.evaluate_plan, plans))
        improved, ahead, expansions = False, [], []
        for plan, (programs, outcomes) in zip(plans, results):
            cell, slot, tags = plan[0], plan[5], plan[6]
            children = []
            expansions.append((cell, self.archive.next_target(cell)[0], children))
            here = self.archive.estimate_state(slot, cell.state) if (self.bandit is not None or self.branch_log) and slot is not None else None
            for index, (program, outcome) in enumerate(zip(programs, outcomes)):
                self.stats['branches'] += 1
                tag = tags[index] if index < len(tags) else None
                learned = tag if tag is not None and tag[0] in ('policy', 'meso') else None
                mined = tag[1] if tag is not None and tag[0] == 'mined' else None
                family = None if mined is not None or learned is not None else tag
                if here is not None and family is not None and self.bandit is not None and not isinstance(outcome, R.RouteExecutionError):
                    self.credit(cell, slot, here, family, outcome)
                if self.branch_log and not isinstance(outcome, R.RouteExecutionError):
                    self.log_branch(cell, slot, here, family, program, outcome, mined, learned)
                if isinstance(outcome, R.RouteExecutionError):
                    state, macro = outcome, ()
                else:
                    state, macro = outcome
                    # A learned proposal's ticks were counted as its rollout ran.
                    self.stats['program_ticks'] += 0 if learned is not None else len(macro)
                    self.motion_entries.update(outcome.motions)
                    self.program_stops[outcome.stop] += 1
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
                    # The pools observe intermediate arrivals; the archive keeps
                    # only end states and target progress, so that one program's
                    # trail does not flood it.
                    keep = arrival is outcome.state or arrival['broken_targets'] != cell.state['broken_targets']
                    if keep and self.archive.offer(pads, arrival, cell, segment):
                        cell.found += 1
                        ahead.append(self.archive.cells[self.archive.key(arrival)])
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
                    self.solved[0] if self.solved else None, len(self.landings))
        if progress != self.progress:
            self.progress, self.stalled_rounds = progress, 0
        else:
            self.stalled_rounds += 1
        self.archive.stalled = self.stalled_rounds >= STALL_ROUNDS
        if self.stats['rounds'] % SPEED_ROUNDS == 0:
            self.archive.calibrate_speed()
        if self.archive.learn:
            self.archive.learn_round(expansions, self.macro_limit)
        self.grow_envelope()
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
                'floors': sorted(self.floors), 'landings': {str(f): t for f, (t, _, _) in self.landings.items()},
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
                'program_stops': dict(self.program_stops), 'program_steps': dict(self.program_steps),
                'motion_entries': dict(self.motion_entries),
                'executed_moves': {name: sum(self.motion_entries[m] for m in ids) for name, ids in
                                   {'dash': (20,), 'run': (21,), 'ground_jump': (25, 26), 'double_jump': (27, 28),
                                    'wall_jump': (203,), 'air_dodge': (236,)}.items()},
                **self.stats, 'families': self.bandit.summary() if self.bandit else None,
                **({'critic_calls': self.archive.critic_calls, 'critic_rows': self.archive.critic_rows}
                   if self.archive.critic is not None else {}),
                **(self.proposer.stats if self.proposer is not None else {}),
                **({**self.meso.stats, 'meso_checkpoint': self.meso.policy.meta['source_sha256']}
                   if self.meso is not None else {}),
                'branch_rows': self.branch_rows}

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
                                  velocity=c.state['velocity'], chosen=c.chosen, jumps=c.state['jumps_used'])
                             for c in self.launches.cells()] if self.launches else []
        if self.bandit is not None:
            value['families'] = self.bandit.dump()
        if self.envelope is not None:
            value['envelope'] = {'probed_surfaces': sorted(map(list, self.probed_surfaces)),
                                 'reach': self.envelope.reach(GUIDE_CELL),
                                 'variants': {name: points for name, points in self.envelope.variants.items() if points}}
        Path(path).write_text(json.dumps(value) + '\n')

    def dump_tree(self, path):
        """Every archived and pooled cell with its ancestors, gzip-compressed:
        id, parent id and the pads from the parent (`segment`), so a cell's
        route from the root is its chain of segments. With the branch log's
        cell and parent ids this rebuilds the search tree exactly, for
        hindsight-relabelled training (any descendant is a goal its ancestor
        reached in the ticks between them)."""
        live = list(self.archive.cells.values())
        live += self.approaches.cells() if self.approaches else []
        live += self.launches.cells() if self.launches else []
        found = {}
        for cell in live:
            while cell is not None and cell.id not in found:
                found[cell.id] = cell
                cell = cell.parent
        def row(c):
            state = c.state
            x, y = state['position']
            out = {'id': c.id, 'parent': c.parent.id if c.parent else None, 'tick': c.tick,
                   'segment': ''.join(p.hex() for p in c.macro), 'x': x, 'y': y,
                   'mask': state['broken_targets'], 'air': state['ground_or_air'],
                   'category': category(state['motion_id']), 'terminal': state['terminal'],
                   'state': {k: state[k] for k in X.STATE_FIELDS},
                   'kind': X.kind_of(category(state['motion_id']), state['allow_interrupt']),
                   'actionable': not state['input_disabled'] and
                                 (state['motion_id'] in FREE or bool(state['allow_interrupt']))}
            # The guide's own path length to each unbroken target (no learned
            # correction: those change as the search runs), the critic's prior.
            if self.archive.guide is not None and not state['terminal']:
                out['priors'] = [None if state['broken_targets'] >> s & 1 else
                                 round(self.archive.prior(s, x, y, state['tick']), 3) for s in range(10)]
            return out
        rows = [row(c) for c in sorted(found.values(), key=lambda c: c.id)]
        track = self.archive.track
        value = {'schema': 'btt.archive-tree.v2', 'origin': self.session.origin.id,
                 'prefix': [p.hex() for p in self.prefix], 'root_tick': self.root.tick, 'cells': rows,
                 # What the features read beside each cell: the guide's sampled
                 # lines (rays) and the target track the search priced by.
                 'samples': [[tick, field.lines] for tick, field in self.archive.guide.samples]
                            if self.archive.guide is not None else [],
                 'track': [{str(k): list(v) for k, v in t.items()} for t in track]}
        with gzip.open(path, 'wt') as out:
            out.write(json.dumps(value) + '\n')

    def dump_starts(self, path):
        """Grounded, input-enabled, free-movement archive cells with their pads,
        gzip-compressed: start states for sim.py (World.start_archive)."""
        cells = [{'x': c.state['position'][0], 'y': c.state['position'][1], 'tick': c.tick, 'mask': c.key[0],
                  'pads': ''.join(p.hex() for p in c.pads)}
                 for c in self.archive.cells.values()
                 if not c.state['input_disabled'] and not c.state['ground_or_air'] and
                 category(c.state['motion_id']) == 'free' and not c.state['terminal']]
        value = {'schema': 'btt.archive-starts.v1', 'origin': self.session.origin.id,
                 'prefix': [p.hex() for p in self.prefix], 'cells': cells}
        with gzip.open(path, 'wt') as out:
            out.write(json.dumps(value) + '\n')


def add_ablation_arguments(parser):
    """The mechanisms a search runs with by default, each with an opt-out for
    ablations, and their sizes (search.py, puzzles.py and portfolio.py share them)."""
    parser.add_argument('--no-learn-guide', dest='learn_guide', action='store_false',
                        help='ablation: keep the Dijkstra guide fixed instead of raising it where expansion makes no headway')
    parser.add_argument('--no-movement-options', dest='movement_options', action='store_false',
                        help='ablation: random macros only, no sustained jump chains')
    parser.add_argument('--movement-limit', type=int, default=120, help='tick budget for movement options')
    parser.add_argument('--no-launch-pool', dest='launch_pool', action='store_false',
                        help='ablation: no protected pool of grounded setups')
    parser.add_argument('--launch-cap', type=int, default=256)
    parser.add_argument('--no-approach-pool', dest='approach_pool', action='store_false',
                        help='ablation: no pool of intermediate arrivals near the next target')
    parser.add_argument('--approach-cap', type=int, default=256)
    parser.add_argument('--projectiles', action='store_true',
                        help='measured projectile envelope (envelopes.py): seeds the guide from firing positions and tries covering specials as strikes')
    parser.add_argument('--families', action='store_true',
                        help='advantage-weighted proposal families (families.py): resample macro families by the headway they realize')
    parser.add_argument('--log-branches', dest='log_branches', action='store_true',
                        help='write every ordinary proposal and its arrivals to branches.jsonl.gz in the output (the dataset for mined macros and learned proposers)')
    parser.add_argument('--reach-pricing', dest='reach_pricing', action='store_true',
                        help="price states by what their unspent jumps, wall jump and special can still reach (sim.py attributes)")
    parser.add_argument('--mined', type=Path,
                        help='mined-macro library (mined.py), or a directory with <origin id>.json: replay its segments as a share of ordinary macros')
    parser.add_argument('--critic', type=Path,
                        help='learned critic checkpoint (rl_model.py, rl_offline.py train): one more selection policy')
    parser.add_argument('--critic-share', type=float, default=0.25, help="the critic policy's share of archive picks")
    parser.add_argument('--policy', type=Path,
                        help='trained navigator (rl_train.py, exported by rl_policy.py): a share of ordinary proposals played closed-loop')
    parser.add_argument('--policy-share', type=float, default=0.25, help="the policy's share of each pick's ordinary proposals")
    parser.add_argument('--policy-limit', type=int, default=240, help='tick budget of one policy rollout')
    parser.add_argument('--policy-temperature', type=float, default=1.0, help='sampling temperature (0: greedy)')
    parser.add_argument('--macro-prior', dest='macro_prior', action='store_true',
                        help="choose each cell's next target by the macro planner's cheapest order (macro.py) rather than nearness")
    parser.add_argument('--meso-policy', type=Path,
                        help="meso skill (rl_meso_train.py's policy.json): a share of ordinary proposals played toward the macro planner's next landing")
    parser.add_argument('--meso-share', type=float, default=0.25, help="the meso skill's share of each pick's ordinary proposals")
    parser.add_argument('--meso-limit', type=int, help='tick budget of one meso rollout (default: its training horizon, rl_meso.HORIZON)')
    parser.add_argument('--meso-temperature', type=float, default=1.0, help='meso sampling temperature (0: greedy)')


def ablation_options(args):
    """Search keyword arguments from add_ablation_arguments()."""
    # The opt-in mechanisms default off for callers that build their own
    # argument objects (graph.py, the tests) without the newer flags.
    return dict(learn=args.learn_guide, movement_options=args.movement_options,
                movement_limit=args.movement_limit, launch_pool=args.launch_pool, launch_cap=args.launch_cap,
                approach_pool=args.approach_pool, approach_cap=args.approach_cap,
                projectiles=getattr(args, 'projectiles', False), families=getattr(args, 'families', False),
                reach_pricing=getattr(args, 'reach_pricing', False), mined=getattr(args, 'mined', None),
                critic=getattr(args, 'critic', None), critic_share=getattr(args, 'critic_share', 0.25),
                policy=getattr(args, 'policy', None), policy_share=getattr(args, 'policy_share', 0.25),
                policy_limit=getattr(args, 'policy_limit', 240),
                policy_temperature=getattr(args, 'policy_temperature', 1.0),
                macro_prior=getattr(args, 'macro_prior', False), meso_policy=getattr(args, 'meso_policy', None),
                meso_share=getattr(args, 'meso_share', 0.25), meso_limit=getattr(args, 'meso_limit', None),
                meso_temperature=getattr(args, 'meso_temperature', 1.0), asset_root=getattr(args, 'asset_root', None))


def branch_log_path(args, output):
    """Where a run's branch log goes, or None without --log-branches."""
    return str(Path(output) / 'branches.jsonl.gz') if args.log_branches else None


def argument_parser():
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
    parser.add_argument('--motion-key', action='store_true', help='bin by motion too')
    parser.add_argument('--order', default='', help='required opening: target slots (stage joint minus 199) in order, e.g. 4,0')
    parser.add_argument('--no-trim', dest='trim', action='store_false', help='do not trim each new best route')
    parser.add_argument('--prefix-route', type=Path, help='route whose first --prefix-ticks inputs precede the search')
    parser.add_argument('--prefix-ticks', type=int, default=0)
    parser.add_argument('--goal', type=int, help='target slot to break: a navigation puzzle rather than a full route')
    parser.add_argument('--graph', type=Path, help='floor graph report (graph.py) to price targets by')
    parser.add_argument('--any-order', action='store_true', help='a --goal need not break first')
    parser.add_argument('--virtual-stage', type=Path,
                        help="stage JSON (virtual_stage.py, stage_suite.py) to search instead of the case's course, "
                             "hosted by the case's pairing: native-only training and evaluation data, never evidence")
    add_ablation_arguments(parser)
    return parser


def main(argv=None):
    import shortcuts as S
    args = argument_parser().parse_args(argv)
    require(args.max_program_ticks is None or args.max_program_ticks > 0, 'program tick budget must be positive')
    require(not args.output.exists(), 'preserve existing search output')
    args.output.mkdir(parents=True)
    origin = R.Origin(args.case)
    order = tuple(int(slot) for slot in args.order.split(',')) if args.order else ()
    require(len(set(order)) == len(order) and all(0 <= slot < 10 for slot in order), 'invalid opening order')
    seeds = [R.load_route(path, origin) for path in args.seed_route] + ([origin.recorded] if args.seed_recorded else [])
    prefix = R.load_route(args.prefix_route, origin).pads[:args.prefix_ticks] if args.prefix_route else ()
    require(len(prefix) == args.prefix_ticks, 'prefix route is shorter than --prefix-ticks')
    virtual = None
    if args.virtual_stage:
        import virtual_stage as V
        require(not args.seed_recorded and not args.seed_route and not args.prefix_route,
                "a virtual stage has no recording or routes of the case's course")
        virtual = V.Geometry.from_json(json.loads(args.virtual_stage.read_text()))
    log = (args.output / 'log.jsonl').open('w')
    started = perf_counter()
    first = None
    first_route = found_route = None
    with R.RouteSession(args.build_dir / 'scene-start-probe', args.asset_root, origin, virtual_stage=virtual) as session, \
            Search(session, args.workers, args.seed, args.cell_size, args.temperature,
                   args.branches, snapshot_cap=args.snapshot_cap, speed=args.speed,
                   motion_key=args.motion_key, order=order,
                   geometry=args.geometry, prefix=prefix, goal=args.goal, graph=args.graph,
                   any_order=args.any_order, branch_log=branch_log_path(args, args.output),
                   **ablation_options(args)) as search:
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
        search.dump_starts(args.output / 'starts.json.gz')
        if args.log_branches:
            search.dump_tree(args.output / 'tree.json.gz')
        report = dict(search.report(), seconds=round(perf_counter() - started, 1), seed=args.seed,
                      workers=args.workers, origin=origin.id, ibg=origin.ibg, order=list(order), prefix_ticks=len(prefix),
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
        with R.RouteSession(args.build_dir / 'scene-start-probe', args.asset_root, origin, virtual_stage=virtual) as session:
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
