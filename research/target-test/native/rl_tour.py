#!/usr/bin/env python3
"""A course as a tour: segments between breaks, solved apart and chained exactly.

rl_course asks one policy to finish the whole course sooner than a known route
in a single episode. That stalls where the search's own routes stall: the policy
keeps the target order it started with, and a segment it improves counts only
if the same episode also matches every later segment. Here the two questions
are separate layers that share one currency, ticks.

The *controller* is a goal-conditioned policy with one job: from this exact
state, break target g as soon as possible. Its episodes are single segments
(a start state, a goal, a short horizon), so credit is local and every
(state, goal) pair is practised, not only the pairs one route passes through.

The *table* is the order layer and has no learned part: the earliest known
arrival at every (broken set, last broken target), each an exact state with the
pads that reach it from the origin. Segments start at table entries, and a
segment that reaches a key sooner than its entry replaces it, so each segment
keeps the best of all its trials and a route is a chain of entries. This is the
dynamic program over subsets that solves a travelling-salesman tour, with the
simulator as the cost of an edge: it scores orders by what the fighter can
actually do between two breaks, including a target broken on the way to
another, and it never compares positions.

A segment the controller cannot yet do from its entry is learned backwards.
The routes that seed the table are demonstrations: each of their segments shows
one way to a target. A share of episodes (`Config.demo_share`) starts partway
along such a segment with its target as the goal, so the controller first
finishes the last ticks of a climb, then more of it, and what it learns from one
route's states it can try from the table's. This uses the routes' states and
never their inputs, which the action vocabulary often cannot express. An arrival
made this way is an ordinary arrival: its pads are the route's up to the start
and the controller's after.

One controller can serve many courses (`Config.geometry`, `Config.course`). Its
observation then adds what does not depend on the course: the goal's offset,
the way round the collision geometry to it and rays to the surfaces nearby
(sim.observation). Trained on every course a fighter has at once, the shared
weights are the fighter's movement and a course's embedding and absolute
columns are what it knows of that course alone. With geometry the potential
also measures the guide's path to the goal in place of the straight line: on
Fox's course the top-right target is 157 units from the top-left one and 237
from the bottom, and by the guide 207 and 381, and a controller shaped by the
straight line never once crossed.

An entry is the earliest arrival, not the best: it may be falling to its death.
An entry no segment succeeds from, after as many trials as would have brought
a score of successes at the rate segments succeed overall, is dropped and the
arrival it displaced restored; the break states of a given route are exempt,
since a completing route leaves each of them. Nothing here is evidence: a chained route is a prediction until a
capture matches it.
"""
from __future__ import annotations

import bisect
from collections import OrderedDict
import itertools
from dataclasses import dataclass, field
import math
import random

import numpy as np

import route as R
import rl_course as C
import features as F
import rl_env as E
import sim as S

GROUNDED, JUMP_LEFT, NO_JUMP, HELPLESS = range(4)
ROOT_KEY = (0, C.NO_GOAL, GROUNDED, 0, 0)
POOL = 24                       # routes kept per course, one per order of the targets
PLACE = 32.0                    # units per cell of where an arrival stands, in a key
FALL_SPECIAL = (35, 36, 37)     # the common motions of a fighter that can only fall
# (case, track ticks) -> a guide built before the workers fork. Each worker's world otherwise builds its
# own: most of a worker's memory on a course whose lines change, and what bounds the workers on a host.
GUIDES = {}
AFTER_NAMES = tuple(f'after_{slot}' for slot in range(C.TARGETS)) + tuple(f'after_{name}' for name in S.GOAL_NAMES)
OBSERVATION_NAMES = C.OBSERVATION_NAMES + tuple(f'near_{name}' for name in S.OBSERVATION_NAMES) + AFTER_NAMES
OBSERVATION_SCHEMA = 'btt.tour-observation.v2'      # with Config.geometry; rl_course's without
EARLIER_WIDTHS = {'btt.tour-observation.v1': len(OBSERVATION_NAMES) - len(AFTER_NAMES)}   # v2 appends AFTER_NAMES
TABLE_SCHEMA = 'btt.tour-table.v1'
DEMO = 'demo'               # the entry name of a segment started along a seed route
DEMO_ANCHOR = 128           # ticks between a seed route's parked snapshots: twenty routes a worker must stay cheap


@dataclass(frozen=True)
class Config:
    case: str
    executable: str
    asset_root: str
    horizon: int = 400              # ticks a segment may take
    demo_share: float = 0.0         # segments started partway along a seed route's own segment
    geometry: bool = False          # observe the goal and surfaces relative to the fighter as well
    course: int = 0                 # this course's index among those the controller is trained on
    dig_share: float = 0.0          # segments started at a cell of a dig the worker was assigned
    follow_share: float = 0.0       # odds that an episode goes on to another goal after the one it is on
    order_share: float = 0.0        # episodes that run a whole order of the table's from the origin
    hop_share: float = 0.0          # episodes that first race a kept route between two places it stands
    teach_share: float = 0.0        # episodes that replay the best route, its decisions shown to the trainer
    dig_noise: float = 0.0          # odds that a decision of a dig's segment is drawn at random instead
    shaping: float = 1.0
    track_ticks: int = 6000


class Lead:
    """The pads from a dig's entry to a state, as the pads since the state it
    was reached from. Cells of one archive continue one another, and held
    whole each way repeats most of another: four kilobytes a cell where a
    window is a few hundred ticks, a gigabyte a worker before the archive is
    deep. A chain is folded when it grows long, so it can be walked and sent
    without regard to its depth."""
    __slots__ = ('before', 'pads', 'ticks', 'depth')
    DEEP = 24

    def __init__(self, before=None, pads=()):
        if before is not None and before.depth >= self.DEEP:
            before, pads = None, before.whole() + tuple(pads)
        self.before, self.pads = before, tuple(pads)
        self.ticks = len(self.pads) + (before.ticks if before is not None else 0)
        self.depth = before.depth + 1 if before is not None else 0

    def __len__(self):
        return self.ticks

    def __reduce__(self):
        return Lead, (self.before, self.pads)

    def whole(self):
        parts, node = [], self
        while node is not None:
            parts.append(node.pads)
            node = node.before
        return tuple(itertools.chain.from_iterable(reversed(parts)))


NO_LEAD = Lead()


@dataclass
class Segment:
    snap: R.Snapshot
    entry: str
    prefix: tuple
    pads: list
    goal: int
    tick: int
    deadline: int
    phi: float
    started: int
    ret: float = 0.0
    dig: Dig = None
    origin: tuple = (C.NO_GOAL, GROUNDED)   # where the segment began: the target last broken and what was left (key_of)
    lead: Lead = NO_LEAD            # pads from the dig's entry to where this segment started
    after: int = C.NO_GOAL          # the goal the episode goes on to once this one is broken
    first: int = C.NO_GOAL          # on the second goal of an episode, its first
    queue: tuple = ()               # the goals an episode running an order takes after `after`
    shown: int = -1                 # replaying a route: the index of its next pad
    script: tuple = ()              # the route replayed, which stays the episode's own when a better one is adopted
    joined: int = -1                # the best route's tick last tried as a place to join it
    edged: bool = False             # whether a join one tick ahead of the route was tried
    seen: dict = field(default_factory=dict)    # what the episode last saw of the stage's lines (Stage.near)
    home: Known = None              # the kept route whose order the episode runs
    point: tuple = None             # a hop: the place on the ground to reach before anything else
    pace: int = 0                   # a hop: the ticks its route takes to that place
    via: str = ''                   # what, beside the controller, had a hand in the episode: for the record


@dataclass
class Known:
    """A route a worker has walked (TourEnv.know)."""
    route: str
    whole: tuple
    order: tuple
    breaks: list
    joins: dict
    near: dict
    masks: list = None              # per tick, the targets broken after it
    stands: list = None             # (tick, x, y) wherever the route stands on the ground, once it can act


class Dig:
    """One entry and a goal, or a few goals in turn, explored as an archive: the
    earliest state seen in each cell of fighter state on the way, with the pads
    from the entry to it. Segments start at cells as well as at the entry, so a
    way to the goal is assembled across segments and no one of them has to make
    it whole, and a cell reached sooner shortens every way through it.

    Goals in turn are one dig because a segment is often decided by the break
    before it. The table keeps one arrival per key, the earliest, and on Fox's
    course the earliest at the low left target stands thirty units short of the
    only ledge that leads on to the next; a route that takes that ledge breaks
    the low target from its other side, with a jump kept since the target
    before. Cells past a break are kept apart from those before it, so every
    way of leaving a goal that was seen is somewhere to start the next segment
    from."""
    CELL = 8.0                  # units per position cell
    FAST = 1.0                  # units per tick sideways from which a state is carried, not placed
    PACE = 1.0                  # units per tick assumed for the rest of the way when cells are compared
    TEMPERATURE = 40.0          # ticks of promise per e-fold of a cell's weight
    UNIFORM = 0.1
    WEIGH = 64                  # cells per start between two weighings of an archive
    SPECIALS = 341              # motion ids from here are the fighter's own
    ATTACKS = range(44, 70)     # the common attacks, on the ground and in the air
    PHASE = 3                   # frames of an attack per cell

    def __init__(self, world, pads, goals):
        self.world, self.pads, self.goals = world, tuple(pads), tuple(goals)
        self.parked = world.root.keep(self.pads) if self.pads else world.root.keep()
        self.tick, self.cells, self.best = self.parked.state['tick'], {}, None
        self.far, self.stale, self.weighed = [0.0] * len(self.goals), 0, None
        self.origin = key_of(self.parked.state)[1:3]
        self.offer(self.parked.state, lambda: NO_LEAD, 0, self.origin)

    def close(self):
        self.parked.close()

    def stage(self, state):
        """Which of the goals a state is on its way to: the first still standing (the last, if none is)."""
        for stage, goal in enumerate(self.goals):
            if not state['broken_targets'] >> goal & 1:
                return stage
        return len(self.goals) - 1

    def cell(self, state):
        x, y = state['position']
        motion = state['motion_id']
        mode = motion if motion >= self.SPECIALS else -1 if motion in FALL_SPECIAL else 0
        if mode > 0 or motion in self.ATTACKS:
            # How far through an attack: of two states in one place at one tick, the one further through
            # can act sooner, and seen as one state the one found first keeps the cell. Attacks only: every
            # landing and dodge told apart the same way is several times the cells for no route so far.
            mode = (motion, int(state['anim_frame']) // self.PHASE)
        # Which way it is carried, too: a fighter sliding through a place can reach what one standing there cannot.
        speed = state['velocity'][0]
        # And what is broken: a state that took a later goal on its way stands among the others of its
        # stage, later than they are, and would lose its cell to the first of them to pass.
        return (self.stage(state), math.floor(x / self.CELL), math.floor(y / self.CELL), state['ground_or_air'],
                min(state['jumps_used'], 2), state['facing'] > 0, mode, (speed > self.FAST) - (speed < -self.FAST),
                state['broken_targets'])

    def offer(self, state, lead, since, origin):
        """Keep a state if it is the earliest in its cell. `lead` gives the Lead
        from the entry to it, `since` the ticks from the entry at which the
        segment it is part of began and `origin` that segment's (Segment.origin)."""
        key, tick = self.cell(state), state['tick'] - self.tick
        held = self.cells.get(key)
        if held is not None and tick >= held[0]:
            return
        x, y = state['position']
        goal = self.goals[key[0]]
        path = self.world.path(S.Goal.target(goal), x, y, state['tick'])[0] if self.world.guide is not None \
            else math.dist(self.world.track[0][goal], (x, y))
        if path is not None:
            self.far[key[0]] = max(self.far[key[0]], path)
        # [ticks from the entry, the Lead from the entry, guide distance left, segments started here, since, origin]
        self.cells[key] = [tick, lead(), path, held[3] if held is not None else 0, since, origin]

    def fork(self, rng):
        """(snapshot, pads from the entry, since, origin) at a cell. Each goal's
        cells share the starts equally: an assumed pace prices the goals ahead
        too cheaply or too dearly, and either way one end of a long dig would
        take them all, while a stretch is only as good as each segment of it.
        Among one goal's, a cell is weighted by the time it promises to that
        goal and by how seldom it was started from, with a uniform share: the
        promise is a guess, and the way to a goal can lead away from it first."""
        if self.stale <= 0:
            # Weighed once per so many starts: an archive of tens of thousands of cells costs more to weigh than a segment to run.
            rows = list(self.cells.values())
            stages = [key[0] for key in self.cells]
            promise = [cell[0] + (self.far[stage] if cell[2] is None else cell[2]) / self.PACE for stage, cell in zip(stages, rows)]
            least, total = {}, {}
            for stage, p in zip(stages, promise):
                least[stage] = min(least.get(stage, p), p)
            weights = [(math.exp(-(p - least[stage]) / self.TEMPERATURE) + self.UNIFORM) / math.sqrt(1 + cell[3])
                       for stage, p, cell in zip(stages, promise, rows)]
            for stage, weight in zip(stages, weights):
                total[stage] = total.get(stage, 0.0) + weight
            self.weighed = rows, list(itertools.accumulate(weight / total[stage] for stage, weight in zip(stages, weights)))
            self.stale = max(1, len(rows) // self.WEIGH)
        self.stale -= 1
        rows, heights = self.weighed
        chosen = rows[min(bisect.bisect(heights, rng.random() * heights[-1]), len(rows) - 1)]
        chosen[3] += 1
        snap = self.parked.keep(chosen[1].whole()) if chosen[1] else self.parked.keep()
        return snap, chosen[1], chosen[4], chosen[5]


def segments_of(arrivals):
    """(first tick, break tick, target) of each segment of a route, from its arrivals."""
    out, first = [], 0
    for found in arrivals:
        out.append((first, found['tick'], found['key'][1]))
        first = found['tick']
    return out


def arrivals_along(world, pads):
    """The state after every break of a route, as table arrivals. The last
    break's is the state at the terminal tick, which can follow the break: a
    route cut at the break itself does not complete."""
    base, mask = world.root.tick, world.root.state['broken_targets']
    with world.root.keep() as walker:
        for i, pad in enumerate(pads):
            state = walker.step((pad,))
            if state['remaining_targets']:
                if state['broken_targets'] != mask and not state['terminal']:
                    yield arrival(world, state, pads[:i + 1])
            elif state['terminal']:
                yield arrival(world, state, pads[:i + 1])
            mask = state['broken_targets']
            if state['terminal']:
                return


def after_columns(world, state, slot):
    """AFTER_NAMES: which target an episode goes on to, and where it lies by sim's goal columns."""
    out = [0.0] * len(AFTER_NAMES)
    if slot != C.NO_GOAL:
        out[slot] = 1.0
        goal = S.Goal.target(slot)
        x, y = state['position']
        gx, gy = goal.position(world, state['tick'])
        dx, dy = gx - x, gy - y
        distance = math.hypot(dx, dy)
        path, descent = world.path(goal, x, y, state['tick'])
        out[C.TARGETS:] = [dx / S.DISTANCE_SCALE, dy / S.DISTANCE_SCALE, distance / (2 * S.DISTANCE_SCALE),
                           dx / distance if distance else 0.0, dy / distance if distance else 0.0,
                           -1.0 if path is None else path / S.PATH_SCALE, 0.0 if path is None else 1.0, *descent]
    return out


def key_of(state):
    """The table key of a break state: the broken set, the last target broken,
    what the fighter has left to move with and the cell it stands in. The last
    two decide which segments can follow. The earliest arrival at a low target
    is often one that spent its double jump on the way down, and the only way
    on from there is a jump; a target broken from its far side, a few ticks
    later, can be the one arrival the next target is in reach of. Keeping the
    earliest of each lets a chain trade ticks at one break for more at the
    next. A completion has nothing to follow it."""
    if not state['remaining_targets']:
        return state['broken_targets'], C.last_broken(state), GROUNDED, 0, 0
    if not state['ground_or_air']:
        grade = GROUNDED
    elif state['motion_id'] in FALL_SPECIAL:
        grade = HELPLESS
    else:
        grade = JUMP_LEFT if state['jumps_used'] < 2 else NO_JUMP
    x, y = state['position']
    return state['broken_targets'], C.last_broken(state), grade, math.floor(x / PLACE), math.floor(y / PLACE)


def arrival(world, state, pads, parent=None, goal=C.NO_GOAL, via=''):
    """A table arrival. One with no parent lies on a route given whole, which
    proves it can be left. Where the world has a guide, `paths` holds its
    distance from the arrival to each standing target."""
    paths = {}
    if world.guide is not None:
        x, y = state['position']
        for slot in C.standing(state, world.track):
            path, _ = world.path(S.Goal.target(slot), x, y, state['tick'])
            if path is not None:
                paths[slot] = path
    return {'id': state['hash'], 'key': key_of(state),
            'tick': state['tick'] - world.root.tick, 'route': ''.join(pad.hex() for pad in pads),
            'complete': not state['remaining_targets'], 'parent': parent, 'goal': goal, 'paths': paths,
            'order': [int(digit, 16) - 1 for digit in state['break_order'] if digit != '0'], 'via': via}


class Stage:
    """A course's collision lines as a state has them, without asking each time.

    Most never move. Those that do follow the stage's own clock, so one idle
    walk tabulates them per tick. The rest change only when something breaks
    (a target's block on Ice Climbers' course goes a few ticks before its
    target counts), so each episode remembers which of them it last saw
    changed and asks its state again when its targets change, every CHECK-th
    look, and every OFTEN-th on a course where anything has ever broken. A
    ray is then cast at the few lines near it: the still ones from a grid,
    the moving ones of its tick. A course whose moving lines turn out not to
    follow the clock is asked every time from then on, so a wrong guess costs
    time and never what the controller sees for long."""
    CHECK, OFTEN = 100, 4

    def __init__(self, world, neutral, ticks):
        self.base_tick = world.root.tick
        base = [tuple(line) for line in world.root.geometry()]
        walked = [base]
        with world.root.keep() as walker:
            for _ in range(ticks):
                if walker.step((neutral,))['terminal']:
                    break
                walked.append([tuple(line) for line in walker.geometry()])
        count = len(base)
        self.moving = [i for i in range(count) if any(len(lines) != count or lines[i] != base[i] for lines in walked)]
        self.count, self.still = count, {i: base[i] for i in set(range(count)) - set(self.moving)}
        self.at = [[lines[i] for i in self.moving] if len(lines) == count else None for lines in walked]
        self.grid = {}
        for i, line in self.still.items():
            for a in range(math.floor(min(line[0], line[2]) / F.RAY_MAX) - 1, math.floor(max(line[0], line[2]) / F.RAY_MAX) + 2):
                for b in range(math.floor(min(line[1], line[3]) / F.RAY_MAX) - 1, math.floor(max(line[1], line[3]) / F.RAY_MAX) + 2):
                    self.grid.setdefault((a, b), []).append(i)
        self.breaks, self.always, self.asked = False, False, 0

    def near(self, snap, state, seen):
        """The lines to cast a state's rays at. `seen` is the episode's memory:
        (broken targets when last asked, still lines seen changed, looks since)."""
        mask, tick = state['broken_targets'], state['tick'] - self.base_tick
        moving = self.at[tick] if 0 <= tick < len(self.at) else None
        looks = seen.get('looks', 0) + 1
        seen['looks'] = looks
        if not self.always and moving is not None and seen.get('mask') == mask \
                and looks % (self.OFTEN if self.breaks else self.CHECK):
            x, y = state['position']
            changed = seen['changed']
            cell = (math.floor(x / F.RAY_MAX), math.floor((y + F.BODY_LIFT) / F.RAY_MAX))
            return [changed.get(i, self.still[i]) for i in self.grid.get(cell, ())] + moving
        actual = [tuple(line) for line in snap.geometry()]
        self.asked += 1
        if len(actual) != self.count or moving is not None and any(actual[i] != line for i, line in zip(self.moving, moving)):
            self.always = True
            return actual
        seen['mask'], seen['changed'] = mask, {i: actual[i] for i, line in self.still.items() if actual[i] != line}
        self.breaks = self.breaks or bool(seen['changed'])
        return actual


class TourEnv:
    """Segments of one worker: one route server, snapshots parked at the entries
    it was assigned, and `count` segment slots."""
    PARKED = 64

    def __init__(self, config, payload, count, seed):
        self.config, self.rng = config, random.Random(seed)
        self.origin = R.open_start(config.case)
        self.session = R.RouteSession(config.executable, config.asset_root, self.origin)
        self.world = S.World(self.session, ticks=config.track_ticks, calibrate=False, geometry=config.geometry,
                             guide=GUIDES.get((config.case, config.track_ticks)) if config.geometry else None)
        self.base = self.world.root.tick
        # A hop's place is asked about from a hop away: a field over the whole of a large course for each
        # was a fifth of a worker's time there.
        self.world.point_reach = self.POINT_REACH
        self.actions = E.ActionsV3(self.origin)
        self.stage = Stage(self.world, self.origin.neutral(), config.track_ticks) if config.geometry else None
        self.parked, self.found, self.native_stops, self.digs, self.opening = OrderedDict(), [], 0, {}, {}
        self.plan, self.orders, self.decoded = None, [], {}
        self.known, self.best, self.pool, self.cutoff = OrderedDict(), None, {}, 0
        self.parks = OrderedDict()
        entries, earliest, routes = payload
        self.routes = [(C.Lineage(self.world, C.pads_of(text), DEMO_ANCHOR), segments) for text, segments in routes]
        self.assign(entries, earliest)
        self.episodes = [self.start() for _ in range(count)]

    def close(self):
        for episode in self.episodes:
            episode.snap.close()
        for _, snapshot in self.parks.values():
            snapshot.close()
        for _, snapshot in self.parked.values():
            snapshot.close()
        for lineage, _ in self.routes:
            lineage.close()
        for dig in self.digs.values():
            dig.close()
        self.world.close()
        self.session.close()

    def assign(self, entries, earliest, digs=(), plan=None, orders=()):
        """Start segments at `entries` ((id, tick, route, goal weights) each)
        from now on, and offer only arrivals sooner than `earliest` holds for
        their key. A goal without a weight has weight one. `digs` ((id, route,
        goals) each) are what this worker keeps an archive for: one named
        again keeps its cells, one no longer named is dropped. `plan` is the
        table's (edge, to_go), by which a second goal is drawn, and `orders`
        are (route, order) pairs: an order of the targets to run whole from the
        origin, or with a route (pad hex) from one of that route's breaks. Returns the
        native stops so far and each dig's (id, goals, cells, quickest way)."""
        self.entries = {name: (tick, route, weights) for name, tick, route, weights in entries}
        self.order, self.earliest = list(self.entries), dict(earliest)
        self.plan, self.orders = plan or self.plan, list(orders) or self.orders
        if orders:
            # The routes kept, one per order: a completion in an order of theirs is news when sooner than
            # that route, and in another order when sooner than the slowest of them.
            self.best_route()
            self.pool = {tuple(order): len(route) // 16 for route, order in orders if route}
            self.cutoff = max(self.pool.values(), default=0) if len(self.pool) >= POOL else R.MAX_TICKS
        wanted = {(name, tuple(goals)): route for name, route, goals in digs}
        for key in [key for key in self.digs if key not in wanted]:
            self.digs.pop(key).close()
        for key, route in wanted.items():
            if key not in self.digs:
                self.digs[key] = Dig(self.world, C.pads_of(route), key[1])
        # A segment from a dig's entry toward its first goal adds to its cells wherever it started.
        self.opening = {(name, goals[0]): dig for (name, goals), dig in self.digs.items()}
        return self.native_stops, [(name, goals, len(dig.cells), dig.best) for (name, goals), dig in self.digs.items()]

    KNOWN = 32                      # routes a worker keeps walked at once
    PARKS = 24                      # states at kept routes' breaks a worker keeps parked
    POINT_REACH = 300.0             # units from a hop's place its guide field reaches

    def along(self, known, tick):
        """A snapshot `tick` ticks along a kept route. It is stepped from the
        route's last break before that, kept parked: episodes start along
        kept routes all the time, and stepped from the origin each start
        cost more than the episode that followed."""
        first = max(at for at in known.breaks if at <= tick)
        if not first:
            return self.world.root.keep(known.whole[:tick]) if tick else self.world.root.keep()
        held = self.parks.get((id(known), first))
        if held is None:
            # The route is held beside its snapshot: its id is the key, and must not pass to another.
            held = self.parks[id(known), first] = (known, self.world.root.keep(known.whole[:first]))
            while len(self.parks) > self.PARKS:
                self.parks.popitem(last=False)[1][1].close()
        self.parks.move_to_end((id(known), first))
        return held[1].keep(known.whole[first:tick]) if tick > first else held[1].keep()

    def know(self, route, order):
        """A route (pad hex) walked once: its pads, its break ticks, and where and when it last stands
        on the ground, exactly (`join`) and roughly (`carry_on`)."""
        known = self.known.get(route)
        if known is None:
            whole = C.pads_of(route)
            known = Known(route, whole, tuple(order), [0] + [found['tick'] for found in arrivals_along(self.world, whole)][:-1], {}, {},
                          [self.world.root.state['broken_targets']], [])
            with self.world.root.keep() as walker:
                for tick, pad in enumerate(whole[:-1], 1):
                    state = walker.step((pad,))
                    known.masks.append(state['broken_targets'])
                    if not state['ground_or_air'] and not state['terminal']:
                        known.joins[self.join_key(state)] = tick
                        known.near[self.near_key(state)] = tick
                        if not state['input_disabled']:
                            known.stands.append((tick, *state['position']))
            self.known[route] = known
            while len(self.known) > self.KNOWN:
                self.known.popitem(last=False)
        self.known.move_to_end(route)
        return known

    def best_route(self):
        """The best route (the first given with the orders), walked; or None."""
        route, order = next(((route, order) for route, order in self.orders if route), (None, None))
        self.best = None if route is None else self.know(route, order)
        return self.best

    JOIN = 3.0                      # units per cell of where a grounded state stands, to match the best route's

    def join_key(self, state):
        x, y = state['position']
        # The motion and how far through it. A route stands in one place through a landing or an attack for
        # many ticks, and the rest of it replays only from the tick that is as far through as the state is:
        # matched on the place alone, a state a tick ahead was offered the route's last tick there.
        return (state['broken_targets'], math.floor(x / self.JOIN), math.floor(y / self.JOIN), state['facing'] > 0,
                state['motion_id'], round(state['anim_frame'], 2))

    NEAR = 10.0                     # units per cell of roughly where the best route stands
    AHEAD = 5                       # ticks sooner than the route that make a state worth carrying on from

    def near_key(self, state):
        x, y = state['position']
        return state['broken_targets'], math.floor(x / self.NEAR), math.floor(y / self.NEAR)

    def carry_on(self, episode, state, known):
        """Have an episode that stands roughly where a route does, sooner,
        go on through the rest of the route's order. A stretch done quicker
        seldom lines up with what followed it; the controller is the bridge."""
        tick = known.near.get(self.near_key(state))
        if tick is None or tick - (state['tick'] - self.base) < self.AHEAD or episode.queue or episode.dig is not None:
            return
        rest = [goal for goal in known.order if not state['broken_targets'] >> goal & 1 and goal != episode.goal]
        if rest:
            episode.after, episode.queue, episode.via = rest[0], tuple(rest[1:]), episode.via + 'carry '

    def beyond(self, episode, state):
        """The episode a dig goes on as once its last goal is broken sooner
        than the best route had the same targets broken, or None: through
        the rest of that route's order, from where it stands. What a dig
        gains inside its goals is otherwise lost at their edge. The route
        can be joined further on, and a finish by the controller is a whole
        route as well."""
        known, now = self.best, state['tick'] - self.base
        if known is None or state['broken_targets'] not in known.masks or now >= known.masks.index(state['broken_targets']):
            return None
        rest = [goal for goal in known.order if not state['broken_targets'] >> goal & 1]
        if not rest:
            return None
        episode.snap.state = state
        return Segment(episode.snap, episode.entry, episode.prefix + tuple(episode.pads), [], rest[0], state['tick'],
                       state['tick'] + self.config.horizon, self.potential(state, rest[0]), state['tick'],
                       origin=key_of(state)[1:3], after=rest[1] if len(rest) > 1 else C.NO_GOAL, queue=tuple(rest[2:]),
                       home=known, via=episode.via + 'dig ')

    def sooner(self, state, total):
        """Whether a break state `total` ticks in is news: sooner than its key
        is held, or a completion sooner than its order's among the routes kept."""
        key = key_of(state)
        news = total < self.earliest.get(key, R.MAX_TICKS)
        if news:
            self.earliest[key] = total
        if not state['remaining_targets']:
            order = tuple(int(digit, 16) - 1 for digit in state['break_order'] if digit != '0')
            if total < self.pool.get(order, self.cutoff):
                self.pool[order], news = total, True
        return news

    def join(self, episode, state, known):
        """Try the rest of a route from a grounded state that stands where
        the route does, with the same targets broken, sooner than the route
        does: a stretch done another way, between two states that are alike, is
        worth the ticks it saves if what follows still works. The rest is
        replayed on a fork, and a completion sooner than the route is offered
        like any arrival. Likeness proposes; only the replay decides."""
        tick = known.joins.get(self.join_key(state))
        now, whole = state['tick'] - self.base, known.whole
        # A single tick sooner is tried once an episode: a fighter one tick ahead of its route stands in the
        # route's cells tick after tick, and a replay of the rest at each would cost more than the episode.
        if tick is None or tick <= now or tick == episode.joined or (tick - now == 1 and episode.edged):
            return
        episode.joined, episode.edged = tick, episode.edged or tick - now == 1
        with episode.snap.keep() as fork:
            try:
                end = fork.step(whole[tick:], self.world.binary)
            except (R.RouteExecutionError, ValueError):
                return
        total = end['tick'] - self.base
        if end['terminal'] and not end['remaining_targets'] and total < len(whole):
            if self.sooner(end, total):
                pads = episode.prefix + tuple(episode.pads) + whole[tick:tick + total - now]
                self.found.append(arrival(self.world, end, pads, episode.entry,
                                          episode.goal if episode.first == C.NO_GOAL else episode.first, episode.via + 'join'))

    def decision(self, whole, tick):
        """The decision (press, stick, wait) whose pads are the best route's from `tick` on, the longest
        that fits, or None: a route begun on a seed route's segment has pads no decision makes."""
        # The route is held with its decisions: once it is freed, its id alone is the next route's.
        kept = self.decoded.get(id(whole))
        if kept is None:
            kept = self.decoded[id(whole)] = (whole, {})
            while len(self.decoded) > self.KNOWN:
                del self.decoded[next(iter(self.decoded))]
        decoded = kept[1]
        if tick not in decoded:
            previous, left = whole[tick - 1] if tick else None, len(whole) - tick
            fits = None
            for wait in reversed(range(len(C.WAITS))):
                for press in range(len(C.PRESSES)):
                    for stick in range(len(C.STICKS)):
                        pads = self.actions.pads(C._PRESS_V3[press], C._STICK_V3[stick], wait, previous)
                        if pads[:left] == whole[tick:tick + len(pads)] and (len(pads) <= left or fits is None):
                            fits = (press, stick, wait)
                            if len(pads) <= left:
                                break
                    else:
                        continue
                    break
                else:
                    continue
                break
            decoded[tick] = fits
        return decoded[tick]

    HOP = (15, 80)                  # ticks of its route a hop covers, at least and at most
    HOP_REACH = 5.0                 # units from the place within which a grounded fighter has made its hop

    def hop(self):
        """A hop, or None: from a state on a kept route to where that route
        stands on the ground some ticks later with the same targets broken,
        to be reached sooner than the route does. Movement between two
        places is then a whole task, where a few ticks are a large share of
        the return, and how to move well can be found there rather than
        handed over. A hop made sooner goes on through the route's order."""
        routes = [(route, order) for route, order in self.orders if route]
        if not routes:
            return None
        known = self.know(*self.rng.choice(routes))
        if not known.stands:
            return None
        tick, x, y = self.rng.choice(known.stands)
        pace = self.rng.randrange(*self.HOP)
        first = tick - pace
        if first < 1 or known.masks[first] != known.masks[tick]:
            return None
        snap = self.along(known, first)
        state = snap.state
        rest = [goal for goal in known.order if not state['broken_targets'] >> goal & 1]
        if not rest or state['terminal']:
            snap.close()
            return None
        return Segment(snap, DEMO, known.whole[:first], [], rest[0], state['tick'], state['tick'] + pace * 3 // 2 + 20,
                       self.potential(state, rest[0], (x, y)), state['tick'], origin=key_of(state)[1:3],
                       after=rest[1] if len(rest) > 1 else C.NO_GOAL, queue=tuple(rest[2:]), home=known,
                       point=(x, y), pace=pace)

    def start(self):
        if self.rng.random() < self.config.hop_share:
            segment = self.hop()
            if segment is not None:
                return segment
        if self.rng.random() < self.config.teach_share and self.best is not None:
            # The best route replayed from somewhere along it, on its own order: the trainer is shown each
            # decision it is made of. A controller left to itself finishes a course a quarter slower than
            # the route its own luckiest segments were chained into, and cannot build on what it cannot repeat.
            order, whole = self.best.order, self.best.whole
            tick = self.rng.randrange(max(1, len(whole) - 30))
            snap = self.along(self.best, tick)
            state = snap.state
            rest = [goal for goal in order if not state['broken_targets'] >> goal & 1]
            if rest and not state['terminal']:
                return Segment(snap, DEMO, whole[:tick], [], rest[0], state['tick'], R.MAX_TICKS * self.config.horizon,
                               self.potential(state, rest[0]), state['tick'], origin=key_of(dict(state, break_order=state['break_order'] or '0'))[1:3],
                               after=rest[1] if len(rest) > 1 else C.NO_GOAL, queue=tuple(rest[2:]), shown=tick, script=whole)
            snap.close()
        if self.orders and self.rng.random() < self.config.order_share:
            # A whole course in one episode, in an order the table's prices favour: its arrivals show what
            # the order is worth with each break made for the next, which no chain of single segments does.
            route, order = self.rng.choice(self.orders)
            pads, home = (), None
            if route:
                # A kept route's own order, from one of its breaks: its later segments are run as often as
                # its first, each with the rest of the course after it.
                home = self.know(route, order)
                pads = home.whole[:self.rng.choice(home.breaks)]
            snap = self.along(home, len(pads)) if pads else self.world.root.keep()
            state = snap.state
            rest = [goal for goal in order if not state['broken_targets'] >> goal & 1]
            if rest:
                origin = key_of(state if pads else dict(state, break_order='0'))[1:3]
                return Segment(snap, state['hash'], pads, [], rest[0], state['tick'], state['tick'] + self.config.horizon,
                               self.potential(state, rest[0]), state['tick'], origin=origin,
                               after=rest[1] if len(rest) > 1 else C.NO_GOAL, queue=tuple(rest[2:]), home=home)
            snap.close()
        if self.digs and self.rng.random() < self.config.dig_share:
            name, goals = self.rng.choice(list(self.digs))
            dig = self.digs[name, goals]
            snap, lead, since, origin = dig.fork(self.rng)
            state = snap.state
            goal = goals[dig.stage(state)]
            # The segment is the one its cell lies on: its time and deadline count from where that began.
            return Segment(snap, name, dig.pads + lead.whole(), [], goal, state['tick'], dig.tick + since + self.config.horizon,
                           self.potential(state, goal), dig.tick + since, dig=dig, lead=lead,
                           origin=origin)
        if self.routes and self.rng.random() < self.config.demo_share:
            lineage, segments = self.rng.choice(self.routes)
            first, last, goal = self.rng.choice(segments)
            tick = self.rng.randrange(first, last)
            snap = lineage.fork(tick)
            state = snap.state
            if goal in C.standing(state, self.world.track):
                # The route's own pace, stretched, where its segment outlasts the horizon.
                horizon = max(self.config.horizon, math.ceil((last - tick) * 1.25) + 60)
                return Segment(snap, DEMO, lineage.pads[:tick], [], goal, state['tick'], state['tick'] + horizon,
                               self.potential(state, goal), state['tick'])
            snap.close()
        name = self.rng.choice(self.order)
        if name not in self.parked:
            pads = C.pads_of(self.entries[name][1])
            self.parked[name] = (pads, self.world.root.keep(pads))
            while len(self.parked) > self.PARKED:
                self.parked.popitem(last=False)[1][1].close()
        self.parked.move_to_end(name)
        pads, parked = self.parked[name]
        snap = parked.keep()
        state = snap.state
        goals = sorted(C.standing(state, self.world.track))
        weights = self.entries[name][2]
        goal = self.rng.choices(goals, [weights.get(slot, 1.0) for slot in goals])[0]
        dig, after = self.opening.get((name, goal)), C.NO_GOAL
        if dig is None and len(goals) > 1 and self.rng.random() < self.config.follow_share:
            after = self.following(state['broken_targets'], goal, [slot for slot in goals if slot != goal])
        return Segment(snap, name, pads, [], goal, state['tick'], state['tick'] + self.config.horizon,
                       self.potential(state, goal), state['tick'], dig=dig, origin=key_of(state)[1:3], after=after)

    FOLLOW_TEMPERATURE = 30.0       # ticks of promised finish per e-fold of a second goal's weight

    def following(self, mask, goal, rest):
        """A second goal for an episode: by the finish the table's plan promises through it, or any."""
        if self.plan is None:
            return self.rng.choice(rest)
        edge, to_go = self.plan
        via = [edge[goal, slot] + to_go[mask | 1 << goal | 1 << slot, slot] for slot in rest]
        return self.rng.choices(rest, [math.exp(-(ticks - min(via)) / self.FOLLOW_TEMPERATURE) for ticks in via])[0]

    def potential(self, state, goal, point=None):
        """rl_course's potential toward the goal (a hop's: toward its place), by the guide's path where there is one."""
        if self.config.geometry and state['remaining_targets'] and not state['broken_targets'] >> goal & 1:
            x, y = state['position']
            path, _ = self.world.path(S.Goal.target(goal) if point is None else S.Goal.point(*point), x, y, state['tick'])
            if path is not None:
                return -state['remaining_targets'] - self.config.shaping * min(1.0, path / C.SPEED / C.UNIT)
        return C.potential(state, self.world.track, self.config.shaping, goal)

    def observe(self):
        rows, motions = [], []
        for slot, episode in enumerate(self.episodes):
            previous = episode.pads[-1] if episode.pads else episode.prefix[-1] if episode.prefix else None
            state = episode.snap.state
            # A replay has no deadline of its own; it is observed with the one a segment begun there would have.
            row = C.observation(state, self.world.track, previous,
                                min(episode.deadline, episode.started + self.config.horizon), episode.goal)
            if self.config.geometry:
                aim = S.Goal.target(episode.goal) if episode.point is None else S.Goal.point(*episode.point)
                # Each state's own lines, as it has them: the world's are sampled every sixty ticks of an idle run, so
                # a moving platform is seen where it was up to a second ago and one a break removes is seen still.
                row += S.observation(self.world, state, aim, None, episode.started, self.stage.near(episode.snap, state, episode.seen))
                row += after_columns(self.world, state, episode.after)
            rows.append(row)
            motions.append((min(max(state['motion_id'], 0), C.MOTIONS - 1), self.config.course))
        return np.asarray(rows, np.float32), np.asarray(motions, np.int64)

    def step(self, actions):
        """One decision per segment, in rl_course's action vocabulary (the goal
        head is unused). Returns what CourseEnv.step returns: `finished` holds a
        summary per ended segment and `found` the arrivals sooner than known."""
        held, forced = [], np.full((len(self.episodes), 3), -1, np.int64)
        for i, (episode, (press, stick, wait, _)) in enumerate(zip(self.episodes, actions)):
            previous = episode.pads[-1] if episode.pads else episode.prefix[-1] if episode.prefix else None
            if episode.shown >= len(episode.script):
                # A route that ends short of the course: the controller takes over, on a segment's time.
                episode.shown, episode.deadline = -1, episode.tick + self.config.horizon
            shown = self.decision(episode.script, episode.shown) if episode.shown >= 0 else None
            if episode.shown < 0 and episode.dig is not None and self.rng.random() < self.config.dig_noise:
                # A dig explores past what the controller would do: a decision at random, and no sample of it.
                press, stick, wait = (self.rng.randrange(size) for size in C.SIZES[:3])
                forced[i] = -2
                pads = self.actions.pads(C._PRESS_V3[press], C._STICK_V3[stick], wait, previous)
            elif episode.shown >= 0 and shown is None:
                # A stretch no decision makes (pads of a seed route): replayed as it is, and nothing to imitate.
                forced[i], pads = -2, (episode.script[episode.shown],)
            else:
                if shown is not None:
                    press, stick, wait = forced[i] = shown
                pads = self.actions.pads(C._PRESS_V3[press], C._STICK_V3[stick], wait, previous)
            episode.snap.send_step(pads, self.world.binary)
            held.append(pads)
        rewards, dones, finished = np.zeros(len(held), np.float32), np.zeros(len(held), np.bool_), []
        for i, (episode, pads) in enumerate(zip(self.episodes, held)):
            before = episode.snap.state
            try:
                state = episode.snap.receive_step()
            except R.RouteExecutionError:
                # A native stop (an unported or excluded path): the segment fails where it stood.
                self.native_stops += 1
                state = dict(before, terminal=True)
            dt = state['tick'] - episode.tick
            episode.pads += pads[:dt]
            episode.tick = state['tick']
            if episode.shown >= 0:
                episode.shown += dt
            # A break the fighter does not survive is no arrival, and the last break is one only
            # at the terminal tick, which can follow it: a route cut short of that tick does not complete.
            broke = bool(state['broken_targets'] >> episode.goal & 1) and (
                bool(state['terminal']) == (not state['remaining_targets']))
            failed = not broke and (state['terminal'] or state['tick'] >= episode.deadline)
            reward = -dt / C.UNIT
            hopped = episode.point is not None and not broke and not failed and not state['ground_or_air'] \
                and math.dist(state['position'], episode.point) <= self.HOP_REACH
            if hopped:
                took = state['tick'] - episode.started
                finished.append({'entry': DEMO, 'goal': episode.goal, 'success': True, 'onward': True, 'cell': True,
                                 'hop': took / episode.pace, 'death': False, 'ticks': took, 'return': episode.ret})
                if took + 2 <= episode.pace:
                    # Sooner than its route: the episode goes on, toward the target it was shown, as any other.
                    episode.point, episode.via = None, episode.via + 'hop '
                    episode.started, episode.deadline = state['tick'], state['tick'] + self.config.horizon
                    episode.origin = key_of(state)[1:3]
            over = hopped and episode.point is not None      # no sooner: its time was the lesson
            onward = broke and not state['terminal'] and episode.after != C.NO_GOAL \
                and not state['broken_targets'] >> episode.after & 1
            if onward:
                # The episode goes on: how the fighter stands for the next goal is part of this break's worth.
                phi = self.potential(state, episode.after)
            elif broke or over:
                phi = -float(state['remaining_targets'])
            elif failed:
                phi = episode.phi
                reward -= max(0, episode.deadline - state['tick']) / C.UNIT + C.FAIL_MARGIN
            else:
                phi = self.potential(state, episode.goal, episode.point)
                known = episode.home or self.best
                if known is not None and episode.shown < 0 and not state['ground_or_air']:
                    self.join(episode, state, known)
                    self.carry_on(episode, state, known)
                if episode.dig is not None:
                    episode.dig.offer(state, lambda: Lead(episode.lead, episode.pads), episode.started - episode.dig.tick,
                                      episode.origin)
            reward += phi - episode.phi
            episode.phi, episode.ret = phi, episode.ret + reward
            rewards[i] = reward
            if over:
                dones[i] = True
                episode.snap.close()
                self.episodes[i] = self.start()
            elif broke or failed:
                dones[i] = True
                dig = episode.dig
                if broke and dig is not None and state['broken_targets'] >> dig.goals[-1] & 1:
                    dig.best = min(state['tick'] - dig.tick, dig.best or R.MAX_TICKS)
                finished.append({'entry': episode.entry, 'goal': episode.goal, 'last': episode.origin[0], 'left': episode.origin[1],
                                 'success': broke, 'onward': bool(onward),
                                 'cell': bool(episode.lead) or episode.first != C.NO_GOAL
                                 or episode.started != (dig.tick if dig else episode.started), 'death': bool(state['terminal']) and not broke,
                                 'ticks': state['tick'] - episode.started, 'return': episode.ret})
                if broke:
                    if self.sooner(state, state['tick'] - self.base):
                        self.found.append(arrival(self.world, state, episode.prefix + tuple(episode.pads), episode.entry,
                                                  episode.goal if episode.first == C.NO_GOAL else episode.first, episode.via))
                following = dig.goals[dig.stage(state)] if dig is not None else episode.goal
                if onward:
                    dones[i] = False
                    if episode.first == C.NO_GOAL:
                        episode.first = episode.goal
                    # It may go on again from there, with the same odds: a few goals in turn now and then.
                    rest = [slot for slot in C.standing(state, self.world.track) if slot != episode.after]
                    queue = tuple(slot for slot in episode.queue if slot in rest)
                    if queue:
                        episode.goal, episode.after, episode.queue = episode.after, queue[0], queue[1:]
                    else:
                        episode.goal, episode.after = episode.after, self.following(
                            state['broken_targets'], episode.after, rest) \
                            if rest and self.rng.random() < self.config.follow_share else C.NO_GOAL
                    # A route being replayed keeps its own pace, whatever the horizon.
                    episode.started = state['tick']
                    episode.deadline = state['tick'] + self.config.horizon * (1 if episode.shown < 0 else R.MAX_TICKS)
                    episode.origin = key_of(state)[1:3]
                    episode.snap.state = state
                elif broke and not state['terminal'] and not state['broken_targets'] >> following & 1:
                    # The dig's next segment begins in this very state, whatever arrival the table holds.
                    lead, since = Lead(episode.lead, episode.pads), state['tick'] - dig.tick
                    origin = key_of(state)[1:3]
                    dig.offer(state, lambda: lead, since, origin)
                    episode.snap.state = state
                    self.episodes[i] = Segment(episode.snap, episode.entry, episode.prefix + tuple(episode.pads), [], following, state['tick'],
                                               state['tick'] + self.config.horizon, self.potential(state, following),
                                               state['tick'], dig=dig, lead=lead, origin=origin)
                else:
                    onward = self.beyond(episode, state) if broke and dig is not None and not state['terminal'] else None
                    if onward is None:
                        episode.snap.close()
                        onward = self.start()
                    self.episodes[i] = onward
        observations, motions = self.observe()
        found, self.found = self.found, []
        return observations, motions, rewards, dones, finished, found, forced


def tour(config, payload, count, seed):
    return TourEnv(config, payload, count, seed)


class Table:
    """The earliest known arrival per key (key_of: broken set, last broken target,
    what the fighter has left to move with and where it stands), and which of
    them to start segments from.

    Entries are sampled level by level (a level is a count of broken targets),
    since every level of a chain has to improve for the route to: within a
    level, by arrival tick plus an estimate of the rest. The estimate is the
    cheapest order of the standing targets (to_go) priced by the quickest
    segment seen from each target to each other one, whatever else was broken
    at the time, and where none has been seen yet, by the guide's distance at
    an optimistic pace, raised as segments between the two keep failing. A
    table of thousands of entries has few on the way to a better route, and
    this is what tells them from the rest. It is no bound, so an entry is left
    alone only when the quickest segment of all, once per standing target,
    already puts it past the best completion.

    Trials are the budget, and a pair of entry and goal earns them by what it
    returns: arrivals the table took, per trial, with a prior that gives an
    untried pair the benefit of the doubt. Success is the wrong measure. A pair
    that always succeeds no sooner than the table already holds returns
    nothing, and weighted by success such pairs took nine trials in ten. An
    entry is weighted the same way, by the mean of its goals."""
    OPTIMISTIC = 10             # ticks assumed for a segment into a target none has reached yet
    TEMPERATURE = 60.0          # ticks per e-fold of sampling weight
    UNIFORM = 0.2
    PRIOR = 20                  # trials an untried pair of entry and goal is counted as having spent on one arrival
    PATH = 200.0                # guide distance to a goal that halves its weight: far goals rarely fit a horizon
    DIG_PACE = 1.5              # units per tick a segment could make at best, to price what a dig could gain
    DIG_GOALS = 3               # goals a dig takes in turn at most
    PLAN_TEMPERATURE = 20.0     # ticks of promised finish per e-fold of a goal's weight in a dig's plan
    DOUBT = 1000                # failed segments between two targets that double the pace-priced guess of one
    BARREN = 20                 # successes an entry was due, at the overall rate, when it is dropped for having none

    def __init__(self, slots):
        self.slots = tuple(slots)
        self.full = sum(1 << slot for slot in self.slots)
        self.entries, self.quickest, self.banned, self.best = {}, {}, set(), None
        self.trials = self.successes = 0
        # Per (last target, what was left, goal): the quickest whole segment and the failed ones;
        # per (last target, goal): the least guide distance.
        self.pairs, self.fails, self.reach, self._to_go = {}, {}, {}, None
        self.dug = {}               # digs begun per (target a segment left, its goal)

    def take(self, found):
        """Offer every arrival, soonest first, and credit each one taken to the
        pair of entry and goal that made it; returns how many were taken."""
        by_id = {entry['id']: entry for entry in self.entries.values()}
        taken = 0
        for arrival in sorted(found, key=lambda arrival: arrival['tick']):
            if self.offer(arrival):
                taken += 1
                if arrival['parent'] in by_id:
                    by_id[arrival['parent']]['goals'].setdefault(arrival['goal'], [0, 0, 0])[2] += 1
        return taken

    def offer(self, found):
        """Take an arrival if it is the earliest for its key; returns whether it was."""
        held = self.entries.get(found['key'])
        if found['id'] in self.banned or held is not None and found['tick'] >= held['tick']:
            return False
        self.entries[found['key']] = dict(found, trials=0, successes=0, goals={},
                                          displaced=held and dict(held, displaced=None))
        self.near(found)
        return True

    def near(self, entry):
        for goal, path in entry.get('paths', {}).items():
            pair = entry['key'][1], goal
            self.reach[pair] = min(path, self.reach.get(pair, math.inf))
        self._to_go = None

    def edge(self, last, goal, left=None):
        """The ticks a segment from one target to another is taken to need:
        from an arrival with `left` to move with, or from the best of arrivals.
        A segment that needs a jump has no time from an arrival without one,
        however quick it is with."""
        grades = range(HELPLESS + 1) if left is None else (left,)
        known = [self.pairs[last, grade, goal] for grade in grades if (last, grade, goal) in self.pairs]
        if known:
            return min(known)
        reach = self.reach.get((last, goal))
        base = self.OPTIMISTIC if reach is None else max(self.OPTIMISTIC, reach / self.DIG_PACE)
        return base * (1 + min(self.fails.get((last, grade, goal), 0) for grade in grades) / self.DOUBT)

    def to_go(self):
        """Per (broken set, last target), the ticks the cheapest order of the rest takes by `edge`."""
        if self._to_go is None:
            self._to_go = self.cheapest(self.edge)
        return self._to_go

    def cheapest(self, edge):
        """Per (broken set, last target), the ticks of the cheapest order of the rest, by `edge(last, goal)`."""
        lasts = (C.NO_GOAL, *self.slots)
        cost = {(last, goal): edge(last, goal) for last in lasts for goal in self.slots}
        out = {(self.full, last): 0.0 for last in lasts}
        for mask in range(self.full - 1, -1, -1):
            if mask & ~self.full:
                continue
            standing = [goal for goal in self.slots if not mask >> goal & 1]
            for last in lasts:
                out[mask, last] = min(cost[last, goal] + out[mask | 1 << goal, goal] for goal in standing)
        return out

    def hoped(self, last, goal):
        """The ticks a segment between two targets might take at best: DIG_PACE
        along the guide where that is under the quickest seen, believed less
        for each dig that has tried it."""
        pace = max(self.OPTIMISTIC, self.reach.get((last, goal), 0.0) / self.DIG_PACE) * (1 + self.dug.get((last, goal), 0) / 2)
        return min([pace, *(self.pairs[last, grade, goal] for grade in range(HELPLESS + 1) if (last, grade, goal) in self.pairs)])

    def via(self, entry, goal, ticks=None):
        """What an entry promises through a goal: the segment (`ticks`, or as `edge` has it) and the rest."""
        mask, last, left = entry['key'][:3]
        return (self.edge(last, goal, left) if ticks is None else ticks) + self.to_go()[(mask | 1 << goal) & self.full, goal]

    def record(self, finished):
        """Count the segments run from each entry; drop entries nothing succeeds from."""
        by_id = {entry['id']: entry for entry in self.entries.values()}
        for summary in finished:
            if summary['entry'] == DEMO:        # part of a segment: neither a whole one's time nor an entry's trial
                continue
            pair = summary.get('last', C.NO_GOAL), summary.get('left', GROUNDED), summary['goal']
            if summary['success']:
                self.quickest[summary['goal']] = min(summary['ticks'], self.quickest.get(summary['goal'], R.MAX_TICKS))
                if summary['ticks'] < self.pairs.get(pair, R.MAX_TICKS):
                    self.pairs[pair], self._to_go = summary['ticks'], None
            elif not summary.get('cell') and pair not in self.pairs:
                self.fails[pair], self._to_go = self.fails.get(pair, 0) + 1, None
            if summary.get('cell'):             # begun at a dig's cell: the segment's time, but no trial of the entry
                continue
            self.trials += 1
            self.successes += summary['success']
            entry = by_id.get(summary['entry'])
            if entry is not None:
                entry['trials'] += 1
                entry['successes'] += summary['success']
                tried = entry['goals'].setdefault(summary['goal'], [0, 0, 0])
                tried[0] += 1
                tried[1] += summary['success']
        dropped, rate = 0, self.successes / max(1, self.trials)
        for key, entry in list(self.entries.items()):
            if entry['parent'] is not None and not entry['successes'] and entry['trials'] * rate >= self.BARREN:
                self.banned.add(entry['id'])
                if entry['displaced'] is not None:
                    self.entries[key] = entry['displaced']
                else:
                    del self.entries[key]
                dropped += 1
        return dropped

    def live(self):
        """Incomplete entries that could still be on a route better than the best, by level, each with its promise."""
        floor = min(self.quickest.values(), default=self.OPTIMISTIC)
        levels = {}
        for key, entry in self.entries.items():
            standing = sum(not key[0] >> slot & 1 for slot in self.slots)
            if not entry['complete'] and (self.best is None or entry['tick'] + standing * floor < self.best):
                levels.setdefault(bin(key[0]).count('1'), []).append((entry['tick'] + min(
                    self.via(entry, goal) for goal in self.slots if not key[0] >> goal & 1), entry))
        return levels

    def worth(self, entry):
        """Per standing target, what a segment toward it from an entry is worth
        trying: arrivals taken per trial with the prior, less for a goal the
        guide puts far away and for one whose order promises a later finish."""
        mask, paths = entry['key'][0], entry.get('paths', {})
        goals = [goal for goal in self.slots if not mask >> goal & 1]
        via = {goal: self.via(entry, goal) for goal in goals}
        least, out = min(via.values()), {}
        for goal in goals:
            trials, _, taken = entry['goals'].get(goal, (0, 0, 0))
            out[goal] = (taken + 1) / (trials + self.PRIOR) / (1 + paths.get(goal, 0.0) / self.PATH) \
                * math.exp(-(via[goal] - least) / self.TEMPERATURE)
        return out

    def goal_weights(self, entry):
        """The sampling weight of each standing target as a goal from an entry."""
        worth = self.worth(entry)
        total = sum(worth.values())
        return {goal: (1 - self.UNIFORM) * value / total + self.UNIFORM / len(worth) for goal, value in worth.items()}

    def returns(self, entry):
        """The mean worth of an entry's goals: what a segment from it is worth trying."""
        worth = self.worth(entry)
        return sum(worth.values()) / len(worth)

    def assignments(self, rng, workers, per_worker):
        """Per worker, the (id, tick, route) entries its segments start from next."""
        levels = self.live()
        weighted = {}
        for level, rows in levels.items():
            least = min(promise for promise, _ in rows)
            weights = [(1 - self.UNIFORM) * math.exp(-(promise - least) / self.TEMPERATURE) * self.returns(entry)
                       for promise, entry in rows]
            total = sum(weights)
            weighted[level] = ([entry for _, entry in rows],
                               [weight / total + self.UNIFORM / len(rows) for weight in weights])
        names = sorted(weighted)
        if not names:                   # nothing can beat the best route any more: keep the origin's segments going
            root = min((entry for key, entry in self.entries.items() if not key[0]), key=lambda entry: entry['tick'])
            return [[(root['id'], root['tick'], root['route'], self.goal_weights(root))] for _ in range(workers)]
        out = []
        for _ in range(workers):
            chosen = {}
            for _ in range(per_worker):
                entries, weights = weighted[rng.choice(names)]
                entry = rng.choices(entries, weights)[0]
                chosen[entry['id']] = (entry['id'], entry['tick'], entry['route'], self.goal_weights(entry))
            out.append(list(chosen.values()))
        return out

    def dig(self, rng, horizon):
        """An entry and one or two goals to explore as an archive (Dig), or None.

        Digs follow a plan made in hope. Every segment between two targets is
        priced at DIG_PACE along the guide where that is under the quickest
        seen (`hoped`), however slow or failed the segments so far: the one
        way found to a goal is often the long way, and an order is only as
        good as its worst-known segment until someone digs it. From the
        origin, a goal is drawn at each entry by the finish of the cheapest
        order through it at those prices, and the walk goes on from one of the
        table's arrivals at that goal, to the end or to where the table has
        none. Each
        step is a candidate, alone from its entry and as the last of two or
        three goals from the entries before, since a segment is often decided by the break before
        it. One is drawn by how far its segment's time in the table (the
        horizon, where it has none) exceeds the hope, less for a segment dug
        before. Each dig of a segment raises its price, so the hoped-for
        orders are tried in turn and the plan settles on what was found."""
        roots = [entry for key, entry in self.entries.items() if not key[0]]
        if not roots:
            return None
        hoped, fronts = self.cheapest(self.hoped), []
        promise = lambda entry: entry['tick'] + hoped[entry['key'][0] & self.full, entry['key'][1]]
        def draw(entries):
            scores = [promise(entry) for entry in entries]
            return rng.choices(entries, [math.exp(-(score - min(scores)) / self.PLAN_TEMPERATURE) for score in scores])[0]
        entry, trail = draw(roots), []
        while entry is not None and not entry['complete']:
            mask, last, left = entry['key'][:3]
            goals = [goal for goal in self.slots if not mask >> goal & 1]
            pace = {goal: self.hoped(last, goal) for goal in goals}
            via = {goal: pace[goal] + hoped[(mask | 1 << goal) & self.full, goal] for goal in goals}
            soonest = min(via.values())
            goal = rng.choices(goals, [math.exp(-(via[goal] - soonest) / self.PLAN_TEMPERATURE) for goal in goals])[0]
            after = [held for key, held in self.entries.items()
                     if key[:2] == (mask | 1 << goal, goal) and held['tick'] > entry['tick']]
            following = draw(after) if after else None
            spent = horizon if following is None else following['tick'] - entry['tick']
            weight = max(1.0, spent - pace[goal]) / (1 + self.dug.get((last, goal), 0))
            trail.append((entry, goal))
            for back in range(min(len(trail), self.DIG_GOALS)):
                fronts.append((weight, trail[-1 - back][0], tuple(goal for _, goal in trail[-1 - back:])))
            entry = following
        _, entry, goals = rng.choices(fronts, [front[0] for front in fronts])[0]
        pair = (entry['key'][1], goals[0]) if len(goals) == 1 else goals[-2:]
        self.dug[pair] = self.dug.get(pair, 0) + 1
        return entry, goals

    def order(self, rng):
        """A whole order of the targets from the origin, each goal drawn by the
        finish of the cheapest order through it at the table's prices (`edge`)."""
        to_go, mask, last, out = self.to_go(), 0, C.NO_GOAL, []
        while mask != self.full:
            goals = [goal for goal in self.slots if not mask >> goal & 1]
            via = [self.edge(last, goal) + to_go[mask | 1 << goal, goal] for goal in goals]
            last = rng.choices(goals, [math.exp(-(ticks - min(via)) / self.PLAN_TEMPERATURE) for ticks in via])[0]
            mask |= 1 << last
            out.append(last)
        return out

    def earliest(self):
        return {key: entry['tick'] for key, entry in self.entries.items()}

    def dump(self):
        """Everything a later run needs to carry on from this table, as JSON."""
        return {'schema': TABLE_SCHEMA, 'slots': list(self.slots), 'best': self.best,
                'trials': self.trials, 'successes': self.successes, 'banned': sorted(self.banned),
                'quickest': {str(goal): ticks for goal, ticks in self.quickest.items()},
                **{name: [[*pair, value] for pair, value in getattr(self, name).items()]
                   for name in ('pairs', 'fails', 'reach', 'dug')},
                'entries': [dict(entry, key=list(entry['key']),
                                 goals={str(goal): tried for goal, tried in entry['goals'].items()},
                                 paths={str(goal): path for goal, path in entry.get('paths', {}).items()},
                                 displaced=None) for entry in self.entries.values()]}

    def restore(self, value, key_of=None):
        """Take a dumped table's entries where they are sooner than this one's,
        and its counts. A dump whose keys lack what the fighter has left to move
        with has each key made again by `key_of(entry)`."""
        assert value['schema'] == TABLE_SCHEMA and tuple(value['slots']) == self.slots
        self.banned |= set(value['banned'])
        self.trials, self.successes = self.trials + value['trials'], self.successes + value['successes']
        for goal, ticks in value['quickest'].items():
            self.quickest[int(goal)] = min(ticks, self.quickest.get(int(goal), R.MAX_TICKS))
        # A dump that told no arrivals apart by what they had left has no times a segment can be priced by.
        for *pair, ticks in (row for row in value.get('pairs', []) if len(row) == 4):
            self.pairs[tuple(pair)] = min(ticks, self.pairs.get(tuple(pair), R.MAX_TICKS))
        for *pair, count in (row for row in value.get('fails', []) if len(row) == 4):
            self.fails[tuple(pair)] = self.fails.get(tuple(pair), 0) + count
        for last, goal, count in value.get('dug', []):
            self.dug[last, goal] = self.dug.get((last, goal), 0) + count
        for last, goal, path in value.get('reach', []):
            self.reach[last, goal] = min(path, self.reach.get((last, goal), math.inf))
        self._to_go = None
        for entry in value['entries']:
            entry = dict(entry, key=tuple(entry['key']) if len(entry['key']) == len(ROOT_KEY) else key_of(entry), goals={int(goal): tried for goal, tried in entry['goals'].items()},
                         paths={int(goal): path for goal, path in entry['paths'].items()})
            held = self.entries.get(entry['key'])
            # The origin is this table's own: a dump may hold it under a key made another way.
            # A given route's last break is offered anew from the route, at its terminal tick.
            if entry['key'][0] and not (entry['complete'] and entry['parent'] is None) \
                    and (held is None or entry['tick'] < held['tick']):
                self.entries[entry['key']] = dict(entry, displaced=held and dict(held, displaced=None))
                self.near(entry)
        if value['best'] is not None:
            self.best = value['best'] if self.best is None else min(self.best, value['best'])

    def summary(self):
        """Every entry without its route, for inspection."""
        return [{'broken': [slot for slot in self.slots if key[0] >> slot & 1], 'last': key[1], 'left': key[2],
                 'tick': entry['tick'],
                 'complete': entry['complete'], 'trials': entry['trials'], 'successes': entry['successes'],
                 'goals': {str(goal): tried for goal, tried in sorted(entry['goals'].items())}}
                for key, entry in sorted(self.entries.items(), key=lambda item: (bin(item[0][0]).count('1'), item[1]['tick']))]

    def levels(self):
        """The earliest arrival tick at each count of broken targets."""
        out = {}
        for key, entry in self.entries.items():
            level = bin(key[0]).count('1')
            out[level] = min(entry['tick'], out.get(level, R.MAX_TICKS))
        return dict(sorted(out.items()))
