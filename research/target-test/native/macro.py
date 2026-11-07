#!/usr/bin/env python3
"""Macro planning: which targets to break in what order, and which landings
to cross between them, priced in ticks.

The search's failures split by scale (navigation-search.md, open problems):
meso, it never makes the committed climb to some landing; macro, it breaks
every target somewhere but never links them into one route within budget.
This module is the macro layer: a planner over a stage's landing zones that a
meso skill (rl_meso.py, landing A to landing B) or the search's own guide can
follow.

Landing graph. Each zone (landings.zones) reached by the reachability fill
from the spawn carries stations every STATION_SPACING units along it. Running
joins neighbouring stations; an air move joins a station to the nearest
landing point and the inset ends of every other zone, when a clear path
exists (straight, or across to a column beside either zone's ends, up or down
to a crossing height and across) and the cost model can price it, the
detour's length included. With `pairwise_fill` an air move also needs the fill from its
start zone (a spawn moved onto it, as rl_meso.zones_reached does) to reach
the landing zone, and a rise beyond the jump budget that the fill still
allows (a well of wall jumps) is priced as a wall climb. Observed moves
(`observed_moves`, a search's grounded cells linked by pad prefix) add edges
at the ticks the search took, so a climb the cost model cannot price is
still usable once a search has made it.

Cost model. `PhysicalCost` prices runs, rises, falls and drifts from the
fighter's measured attributes (`Physics.from_attributes`, sim.Attributes):
gravity from the fall speed, each jump tier's rise time from its apex
height, the rising special's time from its calibration probe, horizontal air
travel at a running jump's carry, and a range limit from the longest
airtime the jump budget buys. A learned estimator replaces it by
implementing the same `air`, `run` and `land_ticks` methods.

Target sites. A target breaks from a body point within reach of it (the
fill's Fox reach, through walls as hitboxes go): a strike point left, right,
below or above it in reached free space, entered by an air move from any
zone (or standing, when the point stands on a zone), and left by a fall or
drift to any zone with the rise its least-rising entry left unspent (a pit
target keeps its recovery). A blaster site fires a level shot from a zone,
standing or from a hop; the fighter is busy for the shot's commitment and
the target breaks when the shot arrives, so a route can strike another
target while it flies. A moving target gets a site per sampled phase of its track,
valid while the target stays near that position; arriving outside the
window waits for the next one.

Planning. Pairwise site-to-site costs come from all-pairs station distances
plus each site's entries and exits, or a direct airborne chain between two
strike points. A backward Held-Karp DP over (broken mask, last site) gives
every state's exact cost-to-go over this abstraction, so the plan from the
spawn is optimal for the abstraction (no heuristic gap for static targets)
and re-planning from any state is one row of costs against the table. The
abstraction's own approximations are the gap: stations every 30 units, at
most MAX_AIR_SITES strike points per target, an airborne break's unspent
rise taken from its least-rising entry whichever entry the plan uses, and
moving targets priced in the DP by their expected wait (the plan's
cumulative ticks then use the exact wait along its order).

Search integration. The search builds one MacroPlanner per run
(`Search.macro_planner`, from the virtual stage or the course with its frame
and the origin's calibrated attributes) when either opt-in needs it:
- target choice (`--macro-prior`): `Archive._next_target` takes the planner's
  next target for the cell's (position, mask, tick) (`next_target`) in place
  of the nearest unbroken target, so guided picks and strikes follow the
  planned order; the distance stays the guide's. `--order` enforces a full
  opening and is the hard form of this; with the whole plan as `--order` on
  12 macro-failure training stages (seed 1, 3M branch ticks) it completed 4
  the default missed and missed 3 the default completed, and an order the
  model misprices traps the search at its first hard leg, so the plan
  belongs in the soft prior.
- proposals (`--meso-policy`): the first landing the plan crosses to before
  its next break (`next_landing`, `Replan.next_zone` when the plan picks the
  target) is the goal of the meso skill's rollouts (`rl_policy.MesoProposer`
  in `Search.round`). A pending required opening fixes that target. A cell
  whose plan reaches the break without landing first gets no meso proposal.
Not wired in: pricing. `Archive.estimate_state` could add the plan's
cost-to-go after the next target (`Replan.after_next`, in ticks times
`Archive.speed`), so a cell that broke targets in a costly order prices worse
than one on the plan, which `select`'s guided weights and `learn_round` would
read unchanged.
Observed moves from the archive's grounded cells (`Search.dump_starts`'s
cells) can be fed back every few rounds (`MacroPlanner.observe`, then
`refresh`), which re-prices the stations and the DP: about the cost of the
first build less the fills, under a second on most stages. A query from a
state costs one row against the table (grounded: a few hundred additions;
airborne: a fall to each zone first).

    macro.py plan STAGE_FOLDER [--observed]          the plan for a stage-suite stage
    macro.py oracle-breaks SUITE... --out FILE       re-run each solved stage's oracle route (engine)
    macro.py validate SUITE... --breaks FILE         plans against the oracle routes
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field, replace
import gzip
import heapq
import json
import math
from operator import add, itemgetter
from pathlib import Path

import landings as LZ
import reachability as RE
import virtual_stage as V

INF = math.inf
ENTRY_TICKS = 84            # Fox's entry: input enables on tick 84 on all 217 solved training oracle routes
STATION_SPACING = 30.0
INSET = 3.0                 # stations and landing points stay this far inside a zone's ends, off its walls
LIFT = 8.0                  # the body point a strike reaches from, above the position
REACH_FRACTION = 0.75       # strike points sit at this share of the fill's reach, for a hitbox's margin
CLEARANCE = 6.0             # an air move clears a landing's surface by this much before descending
FOOT = 2.0                  # path checks run this far above a floor, so a floor under foot never blocks
STRIKE_TICKS = 8            # a standing attack's startup to its hit
AERIAL_TICKS = 6            # an aerial's startup to its hit
LAND_TICKS = 4              # landing lag
TERMINAL_TICKS = 14         # ticks a fall takes to reach its terminal speed, which sets gravity
AIR_CARRY = 0.6             # a running jump's horizontal speed as a share of the run speed
WALL_TICKS = 22             # one wall jump's cycle, for climbs past the jump budget
# Fox's blaster as its envelope probe measured it (envelopes.py): the shot
# appears 12 ticks after the press, 7.7 above the feet, and flies 7 units a
# tick; the fighter is free again well before a far shot lands, which routes
# use by striking another target while it flies.
BLASTER_STARTUP = 12
BLASTER_COMMIT = 20         # ticks from the press until the fighter acts again
BLASTER_LIFT = 7.7
LASER_SPEED = 7.0
PHASES = 8                  # samples of a moving target's track
PHASE_TOLERANCE = 6.0       # a moving target is at a sampled position while within this of it
MAX_AIR_SITES = 4           # strike points per target and phase
AIR_CELL = 8.0              # airborne queries share a priced row per cell of this size
RISE_STEP = 10.0            # and per this much rise left (rounded down)
MAX_BLASTER_SITES = 2

# fox-fox-on-fox-cal-01 on executable 383287797f4c (sim.py calibration v2):
# the defaults, so the planner runs without the engine.
FOX_ATTRIBUTES = {'short_hop': 10.65, 'full_hop': 31.28, 'double_jump': 36.018, 'jumps_max': 2, 'run_speed': 2.2,
                  'air_speed': 0.83, 'fall_speed': 2.8, 'fast_fall_speed': 3.4, 'wall_jump_dx': 19.68,
                  'wall_jump_dy': 21.52, 'full_hop_reach': 18, 'special_rise': 78.88,
                  'specials': {'neutral': {'rise': -0.23, 'dx': 0, 'ticks': 19},
                               'up': {'rise': 78.88, 'dx': 0, 'ticks': 123},
                               'forward': {'rise': 0.0, 'dx': 17.041, 'ticks': 58},
                               'back': {'rise': 0.0, 'dx': 83.74, 'ticks': 105},
                               'down': {'rise': 0.0, 'dx': 0, 'ticks': 48}}}


# -- cost model -------------------------------------------------------------

@dataclass(frozen=True)
class Physics:
    """The movement constants the physical cost model reads."""
    run_speed: float
    air_speed: float
    fall_speed: float
    fast_fall_speed: float
    full_hop: float
    double_jump: float
    jumps_max: int
    wall_jump_dy: float = 0.0
    special_rise: float = 0.0
    special_ticks: float = 0.0     # the rising special's time to deliver its rise
    side_reach: float = 0.0        # the best sideways carry of a special that does not lose height
    squat: int = 3
    entry: int = ENTRY_TICKS

    @property
    def gravity(self):
        return self.fall_speed / TERMINAL_TICKS

    @classmethod
    def from_attributes(cls, attributes, **overrides):
        """From sim.Attributes (or a dict of its fields). The rising special's
        time is its probe's ticks to landing less the fall from its peak, the
        probe having pressed it at the top of a full hop."""
        a = attributes if isinstance(attributes, dict) else vars(attributes)
        fall = a.get('fall_speed') or 2.0
        full = a.get('full_hop') or 0.0
        specials = a.get('specials') or {}
        rising = max(specials.values(), key=lambda s: s['rise'], default=None)
        rise, ticks = 0.0, 0.0
        if rising is not None and rising['rise'] > 0:
            rise = rising['rise']
            ticks = max(10.0, rising['ticks'] - _fall_normal(full + rise, fall, fall / TERMINAL_TICKS))
        side = max((s['dx'] for s in specials.values() if s['rise'] > -5), default=0.0)
        values = dict(run_speed=a.get('run_speed') or 1.5, air_speed=a.get('air_speed') or 0.8, fall_speed=fall,
                      fast_fall_speed=a.get('fast_fall_speed') or fall, full_hop=full,
                      double_jump=a.get('double_jump') or 0.0, jumps_max=a.get('jumps_max') or 2,
                      wall_jump_dy=a.get('wall_jump_dy') or 0.0, special_rise=rise, special_ticks=ticks,
                      side_reach=side)
        values.update(overrides)
        return cls(**values)



def _fall_normal(d, terminal, gravity):
    """Ticks to fall `d` from rest, accelerating to a terminal speed."""
    if d <= 0:
        return 0.0
    accelerating = terminal * terminal / (2 * gravity)
    if d <= accelerating:
        return math.sqrt(2 * d / gravity)
    return terminal / gravity + (d - accelerating) / terminal


FOX = Physics.from_attributes(FOX_ATTRIBUTES)


class PhysicalCost:
    """Ticks for the planner's moves from Physics alone. `air` prices an
    airborne move by its offset; a learned estimator implements the same
    three methods."""

    def __init__(self, physics=FOX):
        self.p = physics
        self.g = physics.gravity
        self.carry = max(physics.air_speed, AIR_CARRY * physics.run_speed)
        self.land_ticks = LAND_TICKS

    def tiers(self, grounded, left=None):
        """Rise tiers in the order a climb spends them: (height, kind)."""
        p = self.p
        out = [(p.full_hop, 'jump')] if grounded else []
        out += [(p.double_jump, 'jump')] * max(0, p.jumps_max - 1)
        if p.special_rise > 0:
            out.append((p.special_rise, 'special'))
        if left is not None:
            # Airborne with only `left` to go: the tiers still unspent are the last ones.
            while out and sum(h for h, _ in out) > left + 1e-6:
                out.pop(0)
        return [t for t in out if t[0] > 0]

    def _up(self, h, apex):
        v0 = math.sqrt(2 * self.g * apex)
        return (v0 - math.sqrt(max(0.0, v0 * v0 - 2 * self.g * h))) / self.g

    def rise_time(self, h, tiers):
        t = 0.0
        for apex, kind in tiers:
            if h <= 0:
                break
            use = min(h, apex)
            t += self.p.special_ticks if kind == 'special' else self._up(use, apex)
            h -= use
        return t

    def fall(self, d):
        """A fall of `d`, fast-falling after the first tick."""
        if d <= 0:
            return 0.0
        return min(_fall_normal(d, self.p.fall_speed, self.g), 1.0 + d / self.p.fast_fall_speed)

    def run(self, dx):
        return abs(dx) / self.p.run_speed

    def air(self, dx, dy, grounded=True, left=None, walls=False):
        """(ticks, rise left) to move the body by (dx, dy) through the air,
        from standing (`grounded`, a jump squat first) or from the air with
        `left` rise unspent; (INF, 0) when the jump budget cannot cover it.
        `walls` allows a climb past the budget at wall-jump cost."""
        tiers = self.tiers(grounded, left)
        budget = sum(h for h, _ in tiers)
        dx = abs(dx)
        climb, extra = 0, 0.0
        if dy > budget:
            if not walls or not self.p.wall_jump_dy:
                return INF, 0.0
            climb = math.ceil((dy - budget) / self.p.wall_jump_dy)
            extra = climb * WALL_TICKS
        rise = min(max(dy, 0.0), budget)
        squat = self.p.squat if grounded and (dy > 0 or dx > 0) else 0
        # Horizontal range: the longest airtime the budget buys, every tier
        # spent and the fall back down to the destination taken slowly.
        airtime = self.rise_time(budget, tiers) + _fall_normal(budget - min(dy, budget), self.p.fall_speed, self.g) + extra
        if dx > self.carry * airtime + self.p.side_reach + climb * 20.0:
            return INF, 0.0
        vertical = squat + self.rise_time(rise, tiers) + extra if dy > 0 else self.fall(-dy)
        return max(vertical, squat + dx / self.carry), budget - rise


# -- geometry helpers -------------------------------------------------------

class _Lines:
    """Solid segments bucketed on a coarse grid for segment-crossing tests."""

    def __init__(self, segments, cell=24.0):
        self.segments, self.cell, self.buckets = segments, cell, {}
        for n, ((ax, ay), (bx, by)) in enumerate(segments):
            for i in range(math.floor(min(ax, bx) / cell) - 1, math.floor(max(ax, bx) / cell) + 2):
                for j in range(math.floor(min(ay, by) / cell) - 1, math.floor(max(ay, by) / cell) + 2):
                    self.buckets.setdefault((i, j), []).append(n)

    def clear(self, a, b):
        steps = max(1, int(math.hypot(b[0] - a[0], b[1] - a[1]) / (self.cell / 2)))
        seen = set()
        for k in range(steps + 1):
            x, y = a[0] + (b[0] - a[0]) * k / steps, a[1] + (b[1] - a[1]) * k / steps
            for n in self.buckets.get((math.floor(x / self.cell), math.floor(y / self.cell)), ()):
                if n not in seen:
                    seen.add(n)
                    if RE._crosses(a, b, *self.segments[n]):
                        return False
        return True

    def path(self, points):
        return all(self.clear(a, b) for a, b in zip(points, points[1:]))


def _extent(zone):
    return zone['segments'][0][0][0], zone['segments'][-1][1][0]


def _floor_y(zone, x):
    for (x0, y0), (x1, y1) in zone['segments']:
        if x0 - 1e-6 <= x <= x1 + 1e-6:
            return y0 if x1 - x0 < 1e-9 else y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return None


def _landing_points(zone):
    """Where an air move may come down on a zone: its inset ends (the clamp
    of the mover's x is added per move)."""
    lo, hi = _extent(zone)
    if hi - lo <= 2 * INSET:
        return [(lo + hi) / 2]
    return [lo + INSET, hi - INSET]


def _fill_has(fill, x, y):
    cell, (ox, oy) = fill['cell'], fill['origin']
    return (int((x - ox) // cell), int((y - oy) // cell)) in fill['cells']


def _analyse(geometry, frame=None):
    fill = RE.analyse(geometry, frame=frame)
    fill['cells'] = {tuple(c) for c in fill['reachable']}
    return fill


def _zone_reached(fill, zone):
    """A reached fill cell stands just above one of the zone's segments
    (rl_meso.zones_reached's test)."""
    for (x0, y0), (x1, y1) in zone['segments']:
        steps = max(1, int((x1 - x0) / fill['cell']))
        for k in range(steps + 1):
            if _fill_has(fill, x0 + (x1 - x0) * k / steps, y0 + (y1 - y0) * k / steps + 2):
                return True
    return False


def observed_moves(geometry, cells, zone_list=None):
    """A search's zone changes with their endpoints: [(from zone, to zone,
    ticks, (x, y) from, (x, y) to)], the fastest per pair. `cells` are
    grounded archive cells (starts.json.gz), linked to their nearest stored
    ancestor by pad prefix as landings.moves links them."""
    zone_list = zone_list or LZ.zones(geometry)
    where = [LZ.zone_at(zone_list, c['x'], c['y']) for c in cells]
    best = {}
    for i, p in enumerate(LZ.ancestry(cells)):
        if p is None or where[p] is None or where[i] is None or where[p] == where[i]:
            continue
        ticks = cells[i]['tick'] - cells[p]['tick']
        key = (where[p], where[i])
        if key not in best or ticks < best[key][2]:
            best[key] = (where[p], where[i], ticks, (cells[p]['x'], cells[p]['y']), (cells[i]['x'], cells[i]['y']))
    return list(best.values())


# -- the planner ------------------------------------------------------------

@dataclass
class Station:
    zone: int
    x: float
    y: float


@dataclass
class Site:
    """Where a target breaks: `kind` 'stand' (a standing strike on `zone`),
    'air' (an airborne strike) or 'blaster'; (x, y) is the fighter's
    position at the break. `enter` and `exits` are (station, ticks) lists;
    `window` is (first frame, last frame, period) for a moving target's phase."""
    target: int
    kind: str
    x: float
    y: float
    zone: int | None = None
    window: tuple | None = None
    left: float = 0.0           # rise still unspent after an airborne break
    flight: float = 0.0         # ticks from the fighter acting again to the break (a projectile's)
    enter: list = field(default_factory=list)
    exits: list = field(default_factory=list)

    def wait(self, tick):
        """Ticks from `tick` until the target is at this site's position."""
        if self.window is None:
            return 0.0
        first, last, period = self.window
        phase = tick % period
        if (phase - first) % period <= (last - first) % period:
            return 0.0
        return (first - phase) % period

    @property
    def expected_wait(self):
        if self.window is None:
            return 0.0
        first, last, period = self.window
        gap = period - ((last - first) % period + 1)
        return gap * gap / (2 * period)


@dataclass
class Waypoint:
    kind: str                   # 'start', 'zone' (arrival on a landing) or 'target' (a break)
    tick: float                 # cumulative estimated ticks from the origin's start
    x: float
    y: float
    zone: int | None = None
    target: int | None = None
    how: str | None = None      # a target's site kind, or 'chain' for an airborne link from the last break

    def to_json(self):
        return {k: (round(v, 1) if isinstance(v, float) else v) for k, v in vars(self).items() if v is not None}


@dataclass
class Plan:
    order: list                 # targets in the order the fighter goes for them (a shot's break lands its flight later)
    total: float                # estimated tick of the last break
    waypoints: list
    unreachable: list           # targets with no site the planner can price
    moving: list                # targets priced by phase

    def to_json(self):
        return {'order': self.order, 'total': round(self.total, 1), 'unreachable': self.unreachable,
                'moving': self.moving, 'waypoints': [w.to_json() for w in self.waypoints]}


@dataclass
class Replan:
    """A plan from an arbitrary state, with what a search reads from it."""
    plan: Plan
    next_target: int | None
    next_zone: int | None       # the first landing the plan crosses to (None: strike from here)
    after_next: float           # estimated ticks from the next break to the last


class MacroPlanner:
    """The landing graph, target sites and cost-to-go table for one stage.

    `geometry` is a virtual_stage.Geometry; `physics` the fighter's Physics;
    `cost` a cost model (PhysicalCost by default); `envelope` the fill's
    reach (reachability.FOX); `frame` a real course's blast-zone frame for
    the fills (virtual_stage.course_frame; generated stages carry their
    own); `pairwise_fill` gates air moves by a fill from each static zone
    (about half a second per zone; on the training suites it changed one
    plan in 253 at eight times the build time, but it is what prices a well
    of wall jumps, which real courses have); `observed` adds observed_moves
    rows as edges."""

    def __init__(self, geometry, physics=FOX, cost=None, envelope=RE.FOX, pairwise_fill=True, observed=(),
                 frame=None):
        self.geometry, self.physics, self.envelope, self.frame = geometry, physics, envelope, frame
        self.cost = cost or PhysicalCost(physics)
        self.zones = LZ.zones(geometry)
        self.fill = _analyse(geometry, frame)
        self.zone_ok = {z['id'] for z in self.zones if _zone_reached(self.fill, z)}
        self.reach = {}             # zone -> (zones its fill reaches, targets it can break)
        if pairwise_fill:
            for zone in self.zones:
                if zone['id'] in self.zone_ok and zone['kind'] != 'moving':
                    self.reach[zone['id']] = self._zone_fill(zone)
        blockers = []
        ordered = [line for _, line in geometry.ordered()]
        for row, line in zip(geometry.expected_lines(0), ordered):
            x0, y0, x1, y1, kind, platform, enabled = row
            if enabled and not platform and line.joint not in geometry.bindings:
                blockers.append(((x0, y0), (x1, y1)))
        self.lines = _Lines(blockers)
        self.observed = list(observed)
        self.refresh()

    # -- construction -------------------------------------------------------

    def _zone_fill(self, zone):
        (x0, y0), (x1, y1) = max(zone['segments'], key=lambda s: s[1][0] - s[0][0])
        x = (x0 + x1) / 2
        moved = replace(self.geometry, spawn=(x, _floor_y(zone, x) + 4.0, 0.0), targets=None)
        fill = _analyse(moved, self.frame)
        return ({z['id'] for z in self.zones if _zone_reached(fill, z)},
                {t['index'] for t in fill['targets'] if t['reachable']})

    def observe(self, rows):
        """More observed_moves rows; `refresh` re-prices with them."""
        self.observed.extend(rows)

    def refresh(self):
        self._air_rows = {}
        self._stations()
        self._station_graph()
        self._sites()
        self._site_costs()
        self._cost_to_go()

    def _stations(self):
        self.stations, self.by_zone = [], {}
        for zone in self.zones:
            if zone['id'] not in self.zone_ok:
                continue
            lo, hi = _extent(zone)
            if hi - lo <= 2 * INSET:
                xs = [(lo + hi) / 2]
            else:
                n = max(1, math.ceil((hi - lo - 2 * INSET) / STATION_SPACING))
                xs = [lo + INSET + (hi - lo - 2 * INSET) * k / n for k in range(n + 1)]
            ids = []
            for x in xs:
                ids.append(len(self.stations))
                self.stations.append(Station(zone['id'], x, _floor_y(zone, x)))
            self.by_zone[zone['id']] = ids

    def nearest_station(self, zone, x):
        """(station, run ticks to it) on a zone from a point at x."""
        best = min(self.by_zone[zone], key=lambda s: abs(self.stations[s].x - x))
        return best, self.cost.run(self.stations[best].x - x)

    def _air_path(self, a, b, landing, columns=()):
        """The horizontal length of a clear air path from a (a position) to
        b, or None: straight, or across to a column, up (or down) to a
        crossing height, across to b and down to it. Columns are a's and b's
        own x and `columns` (beside a zone's ends, so an alcove that opens
        sideways is entered around its lip, and a target under a floor is
        reached by dropping past the floor's edge); crossing heights are the
        higher end, a full hop over it and the lower end. With `landing` the
        move ends by descending CLEARANCE onto b's floor."""
        ax, ay = a[0], a[1] + FOOT
        bx, by = b[0], b[1] + (CLEARANCE if landing else FOOT)
        tail = [(bx, b[1] + FOOT)] if landing else []
        if self.lines.path([(ax, ay), (bx, by)] + tail):
            return abs(bx - ax)
        shapes = []
        for top in (max(ay, by), max(ay, by) + self.physics.full_hop, min(ay, by)):
            for cx in (ax, bx) + tuple(columns):
                shapes.append((abs(cx - ax) + abs(bx - cx), [(ax, ay), (cx, ay), (cx, top), (bx, top), (bx, by)]))
        for length, shape in sorted(shapes, key=lambda item: item[0]):
            if self.lines.path(shape + tail):
                return length
        return None

    def _columns(self, *zone_ids):
        out = []
        for zid in zone_ids:
            if zid is not None:
                lo, hi = _extent(self.zones[zid])
                out += [lo - 2 * INSET, hi + 2 * INSET]
        return out

    def _air_moves(self, a, zone_ids, grounded, left, walls_from=None):
        """Air moves from position a (standing on `walls_from` when grounded)
        to every zone in zone_ids: {station: ticks} for the cheapest landing
        on each zone's stations."""
        out = {}
        for zid in zone_ids:
            zone = self.zones[zid]
            lo, hi = _extent(zone)
            candidates = _landing_points(zone)
            if lo + INSET < a[0] < hi - INSET:
                candidates.append(a[0])
            walls = walls_from is not None and zid in self.reach.get(walls_from, ((), ()))[0]
            for x in candidates:
                y = _floor_y(zone, x)
                ticks, _ = self.cost.air(x - a[0], y + CLEARANCE - a[1], grounded, left, walls)
                if ticks == INF:
                    continue
                ticks += self.cost.fall(CLEARANCE) + self.cost.land_ticks
                station, run = self.nearest_station(zid, x)
                if ticks + run >= out.get(station, INF):
                    continue
                length = self._air_path(a, (x, y), True, self._columns(zid, walls_from))
                if length is not None and length > abs(x - a[0]) + 1:
                    ticks, _ = self.cost.air(length, y + CLEARANCE - a[1], grounded, left, walls)
                    ticks += self.cost.fall(CLEARANCE) + self.cost.land_ticks
                if length is not None and ticks + run < out.get(station, INF):
                    out[station] = ticks + run
        return out

    def _station_graph(self):
        n = len(self.stations)
        edges = [dict() for _ in range(n)]
        for ids in self.by_zone.values():
            for a, b in zip(ids, ids[1:]):
                ticks = self.cost.run(self.stations[b].x - self.stations[a].x)
                edges[a][b] = edges[b][a] = ticks
        for s, station in enumerate(self.stations):
            zone = self.zones[station.zone]
            targets = [z for z in self.by_zone if z != station.zone]
            if zone['kind'] != 'moving' and station.zone in self.reach:
                targets = [z for z in targets if z in self.reach[station.zone][0]]
            moves = self._air_moves((station.x, station.y), targets, True, None, station.zone)
            for t, ticks in moves.items():
                if ticks < edges[s].get(t, INF):
                    edges[s][t] = ticks
        for a_zone, b_zone, ticks, (ax, ay), (bx, by) in self.observed:
            if a_zone in self.by_zone and b_zone in self.by_zone:
                s, run_a = self.nearest_station(a_zone, ax)
                t, run_b = self.nearest_station(b_zone, bx)
                if ticks + run_a + run_b < edges[s].get(t, INF):
                    edges[s][t] = ticks + run_a + run_b
        self.edges = edges
        self.dist, self.pred = [], []
        for source in range(n):
            dist, pred = [INF] * n, [-1] * n
            dist[source] = 0.0
            heap = [(0.0, source)]
            while heap:
                d, u = heapq.heappop(heap)
                if d > dist[u]:
                    continue
                for v, w in edges[u].items():
                    if d + w < dist[v]:
                        dist[v], pred[v] = d + w, u
                        heapq.heappush(heap, (d + w, v))
            self.dist.append(dist)
            self.pred.append(pred)

    def station_path(self, a, b):
        path = [b]
        while path[-1] != a:
            path.append(self.pred[a][path[-1]])
        return path[::-1]

    def _track(self, k):
        """The target's positions per frame, or None when it does not move."""
        g = self.geometry
        first = g.target_positions(0)[k]
        if not g.animated(g.pairs[V.TARGET_SLOTS[k]]):
            return None
        frames = max(1, int(g.end_frame))
        track = [g.target_positions(f)[k] for f in range(frames)]
        if max(math.hypot(x - first[0], y - first[1]) for x, y in track) < 1.0:
            return None
        return track

    def _standing(self, x, y):
        """The zone a position stands on (within LIFT of its floor, either
        side) and that floor's height."""
        for zid in self.by_zone:
            zone = self.zones[zid]
            lo, hi = _extent(zone)
            if lo + INSET <= x <= hi - INSET:
                f = _floor_y(zone, x)
                if f - LIFT <= y <= f + LIFT:
                    return zid, f
        return None, None

    def _strike_points(self, tx, ty):
        """Positions from which a body point reaches the target, in free
        space the fill reached, nearest the target's own height first."""
        reach = self.envelope.reach * REACH_FRACTION
        out = []
        for dx, dy in ((0, -1), (-1, 0), (1, 0), (0, 1), (-0.7, -0.7), (0.7, -0.7)):
            bx, by = tx + dx * reach, ty + dy * reach
            x, y = bx, by - LIFT
            zid, f = self._standing(x, y)
            if zid is not None and math.hypot(tx - x, ty - f - LIFT) <= self.envelope.reach:
                out.append(('stand', x, f, zid))
            elif _fill_has(self.fill, bx, by) and _fill_has(self.fill, x, y + FOOT):
                out.append(('air', x, y, None))
            if len(out) >= MAX_AIR_SITES:
                break
        if not out:
            # Sealed in (the fill broke it through a wall): any reached cell within full reach.
            reach = self.envelope.reach
            for angle in range(0, 360, 30):
                bx, by = tx + reach * math.cos(math.radians(angle)), ty + reach * math.sin(math.radians(angle))
                if _fill_has(self.fill, bx, by):
                    out.append(('air', bx, by - LIFT, None))
                    break
        return out

    def _sites(self):
        self.sites, self.moving, self.unreachable = [], [], []
        verdicts = {t['index']: t['reachable'] for t in self.fill['targets']}
        for k in range(10):
            if not verdicts[k]:
                self.unreachable.append(k)
                continue
            track = self._track(k)
            if track is None:
                tx, ty = self.geometry.target_positions(0)[k]
                found = [self._site(k, kind, x, y, zid) for kind, x, y, zid in self._strike_points(tx, ty)]
                found += self._blaster_sites(k, tx, ty)
            else:
                self.moving.append(k)
                found = []
                period = len(track)
                for p in range(PHASES):
                    frame = p * period // PHASES
                    tx, ty = track[frame]
                    first = last = frame
                    while first - frame > -period and math.dist(track[(first - 1) % period], (tx, ty)) <= PHASE_TOLERANCE:
                        first -= 1
                    while last - first < period - 1 and math.dist(track[(last + 1) % period], (tx, ty)) <= PHASE_TOLERANCE:
                        last += 1
                    window = (first % period, last % period, period)
                    for kind, x, y, zid in self._strike_points(tx, ty)[:1]:
                        found.append(replace(self._site(k, kind, x, y, zid), window=window))
            found = [s for s in found if s.enter and s.exits]
            if not found:
                self.unreachable.append(k)
            self.sites += found
        self.unreachable.sort()
        self.of_target = {k: [i for i, s in enumerate(self.sites) if s.target == k] for k in range(10)}

    def _breakable_from(self, zid, k):
        return zid not in self.reach or k in self.reach[zid][1]

    def _site(self, k, kind, x, y, zid):
        site = Site(k, kind, x, y, zid)
        if kind == 'stand':
            station, run = self.nearest_station(zid, x)
            site.enter = [(s, self.dist[s][station] + run + STRIKE_TICKS) for s in self.by_zone[zid]]
            site.exits = [(station, run)]
            return site
        # A climb past the jump budget is priced as wall jumps only where no
        # zone reaches the point within it and the zone's own fill breaks the
        # target (a well the fill climbs).
        rise = INF
        for walls in (False, True):
            if site.enter or (walls and not self.reach):
                break
            for zid in self.by_zone:
                if not self._breakable_from(zid, k) or (walls and zid not in self.reach):
                    continue
                zone = self.zones[zid]
                lo, hi = _extent(zone)
                launches = _landing_points(zone)
                if lo + INSET < x < hi - INSET:
                    launches.append(x)
                best = {}
                for lx in launches:
                    ly = _floor_y(zone, lx)
                    ticks, _ = self.cost.air(x - lx, y - ly, True, None, walls)
                    if ticks == INF:
                        continue
                    station, run = self.nearest_station(zid, lx)
                    if ticks + run + AERIAL_TICKS >= best.get(station, INF):
                        continue
                    length = self._air_path((lx, ly), (x, y), False, self._columns(zid))
                    if length is None:
                        continue
                    if length > abs(x - lx) + 1:
                        ticks, _ = self.cost.air(length, y - ly, True, None, walls)
                    if ticks + run + AERIAL_TICKS < best.get(station, INF):
                        best[station] = ticks + run + AERIAL_TICKS
                        rise = min(rise, max(0.0, y - ly - self.physics.full_hop))
                site.enter += best.items()
        # What is left after the break: the air tiers less the climb of the
        # least-rising entry, so a target dropped to (a pit, a floorless
        # target) keeps its recovery, and one jumped to falls back down.
        air_budget = sum(h for h, _ in self.cost.tiers(False))
        site.left = max(0.0, air_budget - rise) if rise < INF else 0.0
        site.exits = list(self._air_moves((x, y), list(self.by_zone), False, site.left).items())
        return site

    def _blaster_sites(self, k, tx, ty):
        """Level shots from a zone's stations and ends, standing or from a
        hop; the fighter is busy for the hop and the shot's commitment, and
        the target breaks when the shot arrives."""
        e = self.envelope
        if e.blaster <= 0:
            return []
        found = []
        jumps = self.physics.full_hop + self.physics.double_jump * max(0, self.physics.jumps_max - 1)
        for zid in self.by_zone:
            if not self._breakable_from(zid, k):
                continue
            zone = self.zones[zid]
            for lx in _landing_points(zone) + [self.stations[s].x for s in self.by_zone[zid]]:
                ly = _floor_y(zone, lx)
                rise = ty - BLASTER_LIFT - ly
                if not REACH_FRACTION * e.reach < abs(lx - tx) <= e.blaster or not -e.blaster_band <= rise <= jumps:
                    continue
                rise = max(0.0, rise)
                if not self.lines.clear((lx, ty), (tx, ty)) or not self.lines.clear((lx, ly + FOOT), (lx, ly + rise + BLASTER_LIFT)):
                    continue
                hop = rise > e.blaster_band
                up = self.cost.air(0, rise, True)[0] if hop else 0.0
                down = self.cost.fall(rise) + self.cost.land_ticks if hop else 0.0
                station, run = self.nearest_station(zid, lx)
                busy = up + BLASTER_COMMIT
                site = Site(k, 'blaster', lx, ly, zid, flight=BLASTER_STARTUP + abs(lx - tx) / LASER_SPEED - BLASTER_COMMIT)
                site.enter = [(s, self.dist[s][station] + run + busy) for s in self.by_zone[zid]]
                site.exits = [(station, run + down)]
                found.append((busy + run + max(0.0, site.flight), site))
        found.sort(key=lambda f: f[0])
        return [s for _, s in found[:MAX_BLASTER_SITES]]

    def _from_exits(self, exits):
        """Ticks from an exit list to every station."""
        n = len(self.stations)
        out = [INF] * n
        for u, c in exits:
            row = self.dist[u]
            for v in range(n):
                if c + row[v] < out[v]:
                    out[v] = c + row[v]
        return out

    def _to_site(self, reach_row, site):
        """Ticks to break at `site` given ticks to each station."""
        return min((reach_row[v] + c for v, c in site.enter), default=INF)

    def _chain(self, a, b):
        """An airborne strike at site a straight on to site b, no landing."""
        if a.kind != 'air' or b.kind != 'air':
            return INF
        ticks, _ = self.cost.air(b.x - a.x, b.y - a.y, False, a.left)
        if ticks == INF or self._air_path((a.x, a.y), (b.x, b.y), False) is None:
            return INF
        return ticks + AERIAL_TICKS

    def _site_costs(self):
        n = len(self.sites)
        self.exit_rows = [self._from_exits(s.exits) for s in self.sites]
        self.D = [[INF] * n for _ in range(n)]
        self.chained = [[False] * n for _ in range(n)]
        for i, a in enumerate(self.sites):
            row = self.exit_rows[i]
            for j, b in enumerate(self.sites):
                if a.target == b.target:
                    continue
                via = self._to_site(row, b)
                direct = self._chain(a, b)
                self.D[i][j] = min(via, direct)
                self.chained[i][j] = direct < via
        # Each station's ticks to every site: re-plans from a grounded state read one row.
        self.station_to_site = [[min((self.dist[u][v] + c for v, c in s.enter), default=INF) for s in self.sites]
                                for u in range(len(self.stations))]

    def _cost_to_go(self):
        """G[mask][site]: the least ticks to break every reachable target not
        in mask after breaking at `site` (whose target is in mask)."""
        reachable = [k for k in range(10) if self.of_target[k]]
        self.full = sum(1 << k for k in reachable)
        n = len(self.sites)
        weights = [s.expected_wait for s in self.sites]
        masks = [m for m in range(1 << 10) if m & self.full == m]
        masks.sort(key=lambda m: -bin(m).count('1'))
        self.G = {}
        for mask in masks:
            row = [INF] * n
            if mask == self.full:
                for k in reachable:
                    for i in self.of_target[k]:
                        row[i] = self.sites[i].flight
                self.G[mask] = row
                continue
            candidates, base = [], []
            for k in reachable:
                if not mask >> k & 1:
                    nxt = self.G[mask | 1 << k]
                    for j in self.of_target[k]:
                        candidates.append(j)
                        base.append(weights[j] + nxt[j])
            pick = itemgetter(*candidates) if len(candidates) > 1 else (lambda r, c=candidates[0]: (r[c],))
            for k in reachable:
                if mask >> k & 1:
                    for i in self.of_target[k]:
                        row[i] = min(map(add, pick(self.D[i]), base))
            self.G[mask] = row

    # -- queries ------------------------------------------------------------

    def _start_row(self, x, y, grounded=True, zone=None, left=None):
        """Ticks from a state to every site, and how each is reached:
        (row, exits) with exits the (station, ticks) the state leaves by. An
        airborne state has `left` rise unspent (None: every air tier)."""
        if zone is None and grounded:
            zone = LZ.zone_at(self.zones, x, y)
            if zone is None:
                zone, _ = self._standing(x, y)
        if zone is not None and zone in self.by_zone:
            station, run = self.nearest_station(zone, x)
            exits = [(station, run)]
            row = [self.station_to_site[station][i] + run for i in range(len(self.sites))]
            return row, exits
        if left is None:
            left = sum(h for h, _ in self.cost.tiers(False))
        # An airborne row needs a fall to every zone (path checks), but no
        # mask: it is kept per AIR_CELL cell and RISE_STEP of rise left,
        # priced from the cell's centre, until the next refresh.
        key = (math.floor(x / AIR_CELL), math.floor(y / AIR_CELL), math.floor(left / RISE_STEP))
        found = self._air_rows.get(key)
        if found is None:
            cx, cy = (key[0] + 0.5) * AIR_CELL, (key[1] + 0.5) * AIR_CELL
            exits = list(self._air_moves((cx, cy), list(self.by_zone), False, key[2] * RISE_STEP).items())
            reach_row = self._from_exits(exits)
            here = Site(-1, 'air', cx, cy, left=key[2] * RISE_STEP)
            row = [min(self._to_site(reach_row, s), self._chain(here, s)) for s in self.sites]
            found = self._air_rows[key] = (row, exits)
        return found

    def spawn_state(self):
        """(x, y, zone) where the fighter first stands: on the highest zone
        under the spawn, or None for a spawn over a void."""
        sx, sy = self.geometry.spawn[:2]
        best = None
        for zid in self.by_zone:
            zone = self.zones[zid]
            lo, hi = _extent(zone)
            if lo <= sx <= hi:
                f = _floor_y(zone, sx)
                if f <= sy + 1 and (best is None or f > best[1]):
                    best = (zid, f)
        if best is None:
            return sx, sy, None
        return sx, best[1], best[0]

    def plan(self):
        x, y, zone = self.spawn_state()
        return self.replan(x, y, 0, self.physics.entry, grounded=zone is not None, zone=zone).plan

    def replan(self, x, y, mask, tick, grounded=True, zone=None, left=None):
        """The plan from a state: position (x, y), broken-target mask, tick,
        and whether it stands (on `zone` when known) or, airborne, how much
        rise it has left (None: every air tier). Targets broken or out of
        reach are left out.

        The order follows the cost-to-go table, each step taking the site
        that arrives soonest after its exact wait plus the table's value
        beyond it; with a moving target left, relocations and swaps of the
        order then improve it under exact waits. The sites along the final
        order are the cheapest for it (`_viterbi`), so the plan's total is
        `evaluate_order` of its order."""
        mask &= self.full
        row, exits = self._start_row(x, y, grounded, zone, left)
        order, costs, t = [], row, tick
        while mask != self.full:
            best = None
            for k in range(10):
                if mask >> k & 1 or not self.full >> k & 1:
                    continue
                nxt = self.G[mask | 1 << k]
                for j in self.of_target[k]:
                    arrive = t + costs[j]
                    if arrive == INF:
                        continue
                    arrive += self.sites[j].wait(arrive)
                    if best is None or arrive + nxt[j] < best[0]:
                        best = (arrive + nxt[j], arrive, j)
            if best is None or best[0] == INF:
                break
            _, t, j = best
            order.append(self.sites[j].target)
            mask |= 1 << self.sites[j].target
            costs = self.D[j]
        if any(k in self.moving for k in order):
            order = self._improve(order, row, tick)
        _, chosen, _ = self._viterbi(order, row, tick)
        plan = self._walk(x, y, zone, tick, exits, row, chosen)
        first_zone = next((w.zone for w in plan.waypoints[1:] if w.kind == 'zone'), None)
        if chosen and plan.waypoints[1].kind == 'target':
            first_zone = None
        breaks = [w.tick for w in plan.waypoints if w.kind == 'target']
        return Replan(plan, order[0] if order else None, first_zone,
                      (breaks[-1] - breaks[0]) if breaks else 0.0)

    def next_landing(self, x, y, mask, tick, grounded=True, target=None):
        """(zone, next target): the first landing the plan from a state
        crosses to before its next break, the meso skill's goal. The next
        target is `target` when given (a required opening, planned alone),
        else the plan's own (`replan`). Zone is None when the plan reaches
        the break without landing first. A grounded state's own zone is
        passed down, so it never comes back as its next landing."""
        zone = None
        if grounded:
            zone = LZ.zone_at(self.zones, x, y)
            if zone is None:
                zone, _ = self._standing(x, y)
        if target is None:
            found = self.replan(x, y, mask, tick, grounded, zone)
            return found.next_zone, found.next_target
        row, exits = self._start_row(x, y, grounded, zone)
        _, chosen, _ = self._viterbi([target], row, tick)
        for w in self._walk(x, y, zone, tick, exits, row, chosen).waypoints[1:]:
            if w.kind == 'target':
                break
            if w.kind == 'zone':
                return w.zone, target
        return None, target

    def _improve(self, order, row, tick, rounds=20):
        """Relocations and swaps of single targets, kept while they lower the
        exact total: the DP prices moving targets by expected waits only."""
        best = self._viterbi(order, row, tick)[0]
        for _ in range(rounds):
            improved = False
            n = len(order)
            moves = [(i, j, 'move') for i in range(n) for j in range(n) if i != j]
            moves += [(i, j, 'swap') for i in range(n) for j in range(i + 1, n)]
            for i, j, kind in moves:
                trial = list(order)
                if kind == 'move':
                    trial.insert(j, trial.pop(i))
                else:
                    trial[i], trial[j] = trial[j], trial[i]
                total = self._viterbi(trial, row, tick)[0]
                if total < best - 1e-9:
                    best, order, improved = total, trial, True
            if not improved:
                break
        return order

    def _viterbi(self, order, row, tick):
        """(tick of the last break, sites, break ticks) for a fixed order: the
        earliest time the fighter is done at each of a target's sites, exact
        waits, which is the best site sequence because waiting never makes a
        later arrival earlier. A projectile's break comes its flight after."""
        if not order:
            return tick, [], []
        layers = []
        arrival = {}
        for j in self.of_target.get(order[0], []):
            t = tick + row[j]
            arrival[j] = (t + self.sites[j].wait(t) if t < INF else INF, None)
        layers.append(arrival)
        for k in order[1:]:
            nxt = {}
            for j in self.of_target.get(k, []):
                t, back = min(((a + self.D[i][j], i) for i, (a, _) in arrival.items()), default=(INF, None))
                nxt[j] = (t + (self.sites[j].wait(t) if t < INF else 0.0), back)
            arrival = nxt
            layers.append(arrival)
        if not arrival:
            return INF, [], []
        j = min(arrival, key=lambda i: arrival[i][0] + self.sites[i].flight)
        if arrival[j][0] == INF:
            return INF, [], []
        chosen = []
        for layer in reversed(layers):
            chosen.append((j, layer[j][0] + self.sites[j].flight))
            j = layer[j][1]
        ticks = [t for _, t in reversed(chosen)]
        return max(ticks), [j for j, _ in reversed(chosen)], ticks

    def next_target(self, x, y, mask, tick, grounded=True, zone=None, left=None):
        """(target, estimated tick of the last break) from a state, without
        waypoints: the first step of `replan`."""
        mask &= self.full
        row, _ = self._start_row(x, y, grounded, zone, left)
        best = None
        for k in range(10):
            if mask >> k & 1 or not self.full >> k & 1:
                continue
            nxt = self.G[mask | 1 << k]
            for j in self.of_target[k]:
                arrive = tick + row[j]
                if arrive == INF:
                    continue
                value = arrive + self.sites[j].wait(arrive) + nxt[j]
                if best is None or value < best[0]:
                    best = (value, k)
        return (None, tick) if best is None else (best[1], best[0])

    def _walk(self, x, y, zone, tick, exits, row, chosen):
        """Waypoints along chosen sites, with exact waits for moving targets."""
        waypoints = [Waypoint('start', tick, x, y, zone)]
        t, prev = tick, None
        for j in chosen:
            site = self.sites[j]
            if prev is None:
                leave, reach_row = exits, self._from_exits(exits)
                chained = row[j] < self._to_site(reach_row, site) - 1e-9
            else:
                leave, reach_row = self.sites[prev].exits, self.exit_rows[prev]
                chained = self.chained[prev][j]
            if chained:
                t += row[j] if prev is None else self.D[prev][j]
            else:
                v, enter = min(site.enter, key=lambda e: reach_row[e[0]] + e[1])
                u, out = min(leave, key=lambda e: e[1] + self.dist[e[0]][v])
                t0 = t + out
                last_zone = waypoints[-1].zone
                for s in self.station_path(u, v):
                    st = self.stations[s]
                    if st.zone != last_zone:
                        waypoints.append(Waypoint('zone', t0 + self.dist[u][s], st.x, st.y, st.zone))
                        last_zone = st.zone
                t = t0 + self.dist[u][v] + enter
            t += site.wait(t)
            waypoints.append(Waypoint('target', t + site.flight, site.x, site.y, site.zone, site.target,
                                      'chain' if chained else site.kind))
            prev = j
        order = [w.target for w in waypoints if w.kind == 'target']
        total = max((w.tick for w in waypoints if w.kind == 'target'), default=tick)
        return Plan(order, total, waypoints, list(self.unreachable), list(self.moving))

    def evaluate_order(self, order, x=None, y=None, tick=None, zone=None, grounded=None, left=None):
        """The estimated tick of the last break for a fixed target order from
        a state (the spawn by default), the cheapest sites for it with exact
        waits; INF when a target in it has no site."""
        return self.order_breaks(order, x, y, tick, zone, grounded, left)[-1]

    def order_breaks(self, order, x=None, y=None, tick=None, zone=None, grounded=None, left=None):
        """Each break's estimated tick along a fixed order (INF throughout
        when a target in it has no site), as `evaluate_order` prices it."""
        if x is None:
            x, y, zone = self.spawn_state()
            tick = self.physics.entry
        row, _ = self._start_row(x, y, zone is not None if grounded is None else grounded, zone, left)
        total, _, ticks = self._viterbi(list(order), row, tick)
        return (ticks or [total]) if total < INF else [INF] * max(1, len(order))

    def summary(self):
        return {'zones': len(self.zones), 'zones_reached': len(self.zone_ok), 'stations': len(self.stations),
                'edges': sum(len(e) for e in self.edges), 'sites': len(self.sites),
                'observed': len(self.observed), 'unreachable': self.unreachable, 'moving': self.moving}


# -- stage-suite tooling ----------------------------------------------------

def stage_planner(folder, physics=FOX, observed=False, **options):
    folder = Path(folder)
    geometry = V.Geometry.from_json(json.loads((folder / 'stage.json').read_text()))
    rows = []
    if observed:
        for starts in sorted(folder.glob('oracle-s*/starts.json.gz')):
            cells = json.loads(gzip.open(starts, 'rt').read())['cells']
            rows += observed_moves(geometry, cells)
    return MacroPlanner(geometry, physics, observed=rows, **options)


def load_physics(origin_id, executable_sha256):
    """Physics from sim.py's calibration of an origin on an executable."""
    import sim as S
    path = S.CALIBRATION / f'{origin_id}-{executable_sha256[:12]}.json'
    value = json.loads(path.read_text())
    return Physics.from_attributes(value['attributes'])


def oracle_breaks(folder, executable, asset_root, origin):
    """Re-run a stage's oracle best route: (tick, slot, x, y, airborne) per
    break, and the zones it stood on in order with their first ticks."""
    import route as R
    from search import opening_of
    folder = Path(folder)
    geometry = V.Geometry.from_json(json.loads((folder / 'stage.json').read_text()))
    # The completing oracle seed's route: a second seed runs only where the first failed.
    route = R.load_route(sorted(folder.glob('oracle-s*/best.json'))[0], origin)
    zone_list = LZ.zones(geometry)
    breaks, stood, order = [], [], ()
    with R.RouteSession(executable, asset_root, origin, virtual_stage=geometry) as session, \
            R.RouteServer(session) as server, server.keep() as walker:
        for i, pad in enumerate(route.pads):
            state = walker.step((pad,))
            now = opening_of(state)
            x, y = state['position'][:2]
            for slot in now[len(order):]:
                breaks.append([i + 1, slot, round(x, 2), round(y, 2), int(bool(state['ground_or_air']))])
            order = now
            if not state['ground_or_air']:
                zone = LZ.zone_at(zone_list, x, y)
                if zone is not None and (not stood or stood[-1][0] != zone):
                    stood.append([zone, i + 1])
            if state['terminal']:
                break
    return {'stage': str(folder), 'ticks': i + 1, 'breaks': breaks, 'stood': stood}


def _ranks(order):
    return {k: i for i, k in enumerate(order)}


def spearman(a, b):
    """Rank correlation of two orders of the same items."""
    common = [k for k in a if k in set(b)]
    n = len(common)
    if n < 2:
        return None
    ra = _ranks([k for k in a if k in common])
    rb = _ranks([k for k in b if k in common])
    return 1 - 6 * sum((ra[k] - rb[k]) ** 2 for k in common) / (n * (n * n - 1))


def kendall(a, b):
    common = [k for k in a if k in set(b)]
    ra, rb = _ranks([k for k in a if k in common]), _ranks([k for k in b if k in common])
    pairs = [(i, j) for i in common for j in common if ra[i] < ra[j]]
    if not pairs:
        return None
    return sum(1 if rb[i] < rb[j] else -1 for i, j in pairs) / len(pairs)


def suite_stages(suites, require_split='training'):
    for suite in suites:
        suite = Path(suite)
        split = json.loads((suite / 'suite.json').read_text()).get('split')
        if require_split and split != require_split:
            raise SystemExit(f'{suite} is a {split} suite; pass --heldout for a labelled final evaluation')
        for labels_path in sorted(suite.glob('*/labels.json'), key=lambda p: p.parent.name):
            labels = json.loads(labels_path.read_text())
            if 'generator_failure' not in labels and (labels_path.parent / 'stage.json').is_file():
                yield labels_path.parent, labels


def load_breaks(path):
    """oracle-breaks rows by resolved stage folder."""
    known = {}
    if path and Path(path).is_file():
        for line in Path(path).read_text().splitlines():
            if line.strip():
                row = json.loads(line)
                known[str(Path(row['stage']).resolve())] = row
    return known


def validate_stage(folder, labels, oracle=None, observed=False, physics=FOX, **options):
    """One stage's validation row, or None when the stage is neither solved
    with a re-run oracle route (`oracle`, an oracle-breaks row) nor a macro
    failure (unsolved, every zone stood on)."""
    folder = Path(folder)
    is_solved = any(o.get('completed') for o in labels['oracle'])
    if is_solved and oracle is None:
        return None
    if not is_solved and LZ.stage_report(folder)['never_stood']:
        return None
    planner = stage_planner(folder, physics, observed, **options)
    plan = planner.plan()
    row = {'stage': str(folder), 'kind': folder.parent.name, 'solved': is_solved, 'plan_order': plan.order,
           'plan_total': round(plan.total, 1), 'unreachable': plan.unreachable, 'moving': plan.moving,
           **planner.summary()}
    if is_solved:
        order = [b[1] for b in oracle['breaks']]
        row.update(oracle_order=order, oracle_ticks=oracle['breaks'][-1][0],
                   oracle_break_ticks=[b[0] for b in oracle['breaks']],
                   oracle_break_estimates=[round(t, 1) for t in planner.order_breaks(order)],
                   oracle_order_estimate=round(planner.evaluate_order(order), 1),
                   spearman=spearman(plan.order, order), kendall=kendall(plan.order, order),
                   first_match=bool(plan.order) and plan.order[0] == order[0])
    else:
        earliest = {}
        for o in labels['oracle']:
            for k, t in o.get('earliest_breaks', {}).items():
                earliest[int(k)] = min(t, earliest.get(int(k), t))
        row.update(broken=sorted(earliest), earliest_breaks=earliest,
                   deepest=max((o.get('targets', 0) for o in labels['oracle']), default=0),
                   plan_waypoints=[w.to_json() for w in plan.waypoints])
    return row


def validate(suites, breaks_path, observed=False, heldout=False, physics=FOX):
    """Plans against oracle runs: on solved stages the planned order's rank
    correlation with the oracle's break order and estimated against actual
    ticks; on unsolved stages where every zone was stood on (the macro
    failure), what the plan says."""
    known = load_breaks(breaks_path)
    rows = []
    for folder, labels in suite_stages(suites, None if heldout else 'training'):
        row = validate_stage(folder, labels, known.get(str(folder.resolve())), observed, physics)
        if row is not None:
            rows.append(row)
    return [r for r in rows if r['solved']], [r for r in rows if not r['solved']]


def _median(values):
    values = sorted(v for v in values if v is not None)
    if not values:
        return None
    mid = len(values) // 2
    return values[mid] if len(values) % 2 else (values[mid - 1] + values[mid]) / 2


def summarize(solved, macro):
    complete = [r for r in solved if not r['unreachable'] and len(r['plan_order']) == 10]
    ratios = [r['plan_total'] / r['oracle_ticks'] for r in complete]
    own = [r['oracle_order_estimate'] / r['oracle_ticks'] for r in complete if r['oracle_order_estimate'] < INF]
    return {'solved_stages': len(solved), 'planned_all_ten': len(complete),
            'spearman_median': _median([r['spearman'] for r in complete]),
            'spearman_mean': round(sum(r['spearman'] for r in complete) / len(complete), 3) if complete else None,
            'kendall_mean': round(sum(r['kendall'] for r in complete) / len(complete), 3) if complete else None,
            'first_target_match': sum(r['first_match'] for r in complete),
            'estimate_over_actual_median': _median(ratios),
            'oracle_order_estimate_over_actual_median': _median(own),
            'plan_below_oracle_order_estimate': sum(r['plan_total'] <= r['oracle_order_estimate'] + 1e-6 for r in complete),
            'macro_failure_stages': len(macro),
            'macro_failures_planned_all_ten': sum(not r['unreachable'] and len(r['plan_order']) == 10 for r in macro)}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('plan', help="a stage-suite stage's plan")
    p.add_argument('folder', type=Path)
    p.add_argument('--observed', action='store_true', help="add the stage's oracle moves as edges")
    b = sub.add_parser('oracle-breaks', help="re-run each solved stage's oracle route for its break order (engine)")
    b.add_argument('suites', nargs='+', type=Path)
    b.add_argument('--out', type=Path, required=True)
    b.add_argument('--origin', default='fox-fox-on-fox-cal-01')
    b.add_argument('--executable', type=Path)
    b.add_argument('--asset-root', type=Path)
    b.add_argument('--heldout', action='store_true', help='allow held-out suites (final evaluation only)')
    v = sub.add_parser('validate', help='plans against oracle routes')
    v.add_argument('suites', nargs='+', type=Path)
    v.add_argument('--breaks', type=Path, required=True)
    v.add_argument('--observed', action='store_true')
    v.add_argument('--heldout', action='store_true', help='allow held-out suites (final evaluation only)')
    v.add_argument('--rows', type=Path, help='write per-stage rows here')
    args = parser.parse_args()
    if args.command == 'plan':
        planner = stage_planner(args.folder, observed=args.observed)
        print(json.dumps({**planner.summary(), **planner.plan().to_json()}, indent=1))
        return 0
    if args.command == 'oracle-breaks':
        from dtm_intake import ROOT
        from puzzles import find_origin
        origin = find_origin(args.origin)
        executable = args.executable or ROOT / 'build/learn-01/native-gate/scene-start-probe'
        assets = args.asset_root or ROOT / 'research/target-test/local/extracted/files'
        done = set()
        if args.out.is_file():
            done = {json.loads(line)['stage'] for line in args.out.read_text().splitlines() if line.strip()}
        with args.out.open('a') as sink:
            for folder, labels in suite_stages(args.suites, None if args.heldout else 'training'):
                if str(folder) in done or not any(o.get('completed') for o in labels['oracle']):
                    continue
                if not any(folder.glob('oracle-s*/best.json')):
                    continue
                sink.write(json.dumps(oracle_breaks(folder, executable, assets, origin)) + '\n')
                sink.flush()
        return 0
    solved, macro = validate(args.suites, args.breaks, args.observed, args.heldout)
    if args.rows:
        args.rows.write_text(json.dumps({'solved': solved, 'macro': macro}, indent=1) + '\n')
    print(json.dumps({**summarize(solved, macro),
                      'split': 'held-out (final evaluation)' if args.heldout else 'training'}, indent=1))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
