"""When a fighter can first meet a target that moves.

A course's targets move on fixed tracks (sim.target_track): where each will be at every tick is known
before a search begins. The guide (geometry.Field) seeds a target's distances from every place of its
track at once, which on a course whose targets cross the whole box prices every target as near from
everywhere; the window survey cuts a cycle into phases, and on Luigi's course (a 2400-tick cycle) a run
of 300 ticks saw two of them. Here a target is sought where it will be: for each sample tick T, a flood
of the course from the target's place at T gives how far every cell is from breaking it then, and the
ticks to meet it from a cell at tick t are those to the first T at which the fighter can be there in time:

    min T - t over T >= t with flood_T(cell) / pace <= T - t

(a fighter early to a place the target will pass waits there; one late to it has missed it). The same
flood is seeded from
places relative to the target at T that a break is known to come from: where known routes' fighters stood
to their hits, and where a projectile fired from breaks it (shot_survey's relative places, each at its
flight), so a shot is priced at the target's place when the shot arrives, not where a survey found it.

Guidance only: plain distance (geometry.UPWARD for climbing), no fighter's climb; callers bound it below by
the climbing guide. Built once per course, executable and inputs, and kept beside the guide's tables.
"""
from array import array
import bisect
import hashlib
import itertools
import math
import pickle

import geometry as G
import tidy

SPAN = 12           # ticks either side of a timed break that it is taken to hold for


def speed(world):
    """The fighter's fastest measured way of going, units a tick (sim.Attributes: running, drifting, falling),
    for a pace with no route to make one; a unit a tick where none is measured."""
    import sim as S
    attributes = S.Attributes.load_or_calibrate(world)
    return max((value for value in (attributes.run_speed, attributes.air_speed, attributes.fall_speed) if value), default=1.0)


def moving(track, first, last):
    """The targets whose place changes between `first` and `last`."""
    last = min(last, len(track) - 1)
    return sorted(slot for slot in track[first] if any(track[tick][slot] != track[first][slot] for tick in range(first, last + 1)))


def merged(*surveys):
    """The places of several (dx, dy, ticks) lists, the soonest of each cell of the grid, as Intercept takes them."""
    soonest = {}
    for places in surveys:
        for dx, dy, ticks in places:
            key = (math.floor(dx / G.CELL), math.floor(dy / G.CELL))
            if ticks < soonest.get(key, (0, 0, math.inf))[2]:
                soonest[key] = (round(dx, 1), round(dy, 1), ticks)
    return sorted(soonest.values())


def throws_of(surveyed, hand):
    """(relative, timed) of the throws open to a fighter with the item `hand`: that item's, or with nothing in hand
    any item's it has a way to, each later by the ticks of coming by it. `surveyed`: a course's of
    Vocabulary.throws (throw_survey.py)."""
    if hand:
        kept = surveyed['items'].get(hand)
        return (kept['relative'], kept['timed']) if kept else ((), {})
    relative, timed = [], {}
    for item, kept in surveyed['items'].items():
        cost = surveyed['ways'][item][0]
        relative += [(dx, dy, ticks + cost) for dx, dy, ticks in kept['relative']]
        for slot, rows in kept['timed'].items():
            timed.setdefault(slot, []).extend((at, x, y, ticks + cost) for at, x, y, ticks in rows)
    return relative, {slot: sorted(rows) for slot, rows in timed.items()}


class Intercept:
    """Ticks to meet each moving target, from any place at any tick in [first, last]."""

    def __init__(self, guide, track, slots, first, last, step, scale, seeds=(), relative=(), log=None, timed=None, strikes=True, most=2_000_000):
        """`scale`: units of distance a tick of a seed's cost is worth (a pace). `seeds`: (dx, dy, cost) as
        geometry.Field's reach, mirrored either way (where a fighter stood to a hit). `relative`: (dx, dy,
        ticks), the fighter's place less the target's at the break, as found, not mirrored (a shot). `timed`: {target:
        [(tick of the break, x, y, ticks)]}, breaks good from a place at one time and no other: an item that came off
        a floor. Each seeds the samples within SPAN of its break, about as far apart as they are surveyed.
        Not `strikes`: by those places alone, and never by the fighter's own reach. `most`: answers remembered at once."""
        self.most = most
        timed = {slot: tuple(rows) for slot, rows in (timed or {}).items() if rows and slot in slots}
        self.guide, self.track, self.step = guide, track, step
        self.first, self.last = first, min(last, len(track) - 1)
        self.slots = tuple(slots)
        self.times = list(range(self.first, self.last + 1, step))
        key = hashlib.sha256(pickle.dumps((
            [(tick, tuple(map(tuple, guide.field_at(tick).lines))) for tick in self.times],
            [[tuple(track[tick][slot]) for slot in self.slots] for tick in self.times],
            self.slots, step, round(scale, 3), sorted(seeds), sorted(relative), G.CELL, G.REACH, G.UPWARD, *([sorted(timed.items())] if timed else []), *(() if strikes else ('thrown',))))).hexdigest()[:24]
        path = G.TABLES / f'intercept-{key}.pkl' if G.TABLES is not None else None
        built = path is None or not path.exists()
        if not built:
            self.floods = pickle.loads(path.read_bytes())
        else:
            near = lambda slot, tick: [(x, y, ticks) for at, x, y, ticks in timed.get(slot, ()) if abs(at - tick) <= SPAN]
            self.floods = {slot: [self._flood(guide.field_at(tick), track[tick][slot], scale, seeds, relative, near(slot, tick), strikes) for tick in self.times]
                           for slot in self.slots}
            if path is not None:
                tidy.publish(path, pickle.dumps(self.floods))
        if log:
            log({'event': 'intercept', 'targets': list(self.slots), 'first': self.first, 'last': self.last, 'step': step,
                 'built': built})
        self.memo, self.nears = {}, {}

    @staticmethod
    def _flood(field, place, scale, seeds, relative, there=(), strikes=True):
        tx, ty = place
        distance, queue = [math.inf] * (field.width * field.height), []
        for cell in field.struck([(tx, ty)]) if strikes else ():
            distance[cell] = 0.0
            queue.append((0.0, cell))
        for dx, dy, cost in seeds:
            for sign in (1, -1):
                cell = field.open_cell(tx - sign * dx, ty - dy)
                if cell is not None and cost < distance[cell]:
                    distance[cell] = cost
                    queue.append((cost, cell))
        for x, y, ticks in itertools.chain(((tx + dx, ty + dy, ticks) for dx, dy, ticks in relative), there):
            cell = field.open_cell(x, y)
            if cell is not None and ticks * scale < distance[cell]:
                distance[cell] = ticks * scale
                queue.append((ticks * scale, cell))
        return array('f', field._flood(distance, queue, math.inf))

    def covers(self, slot, tick):
        return slot in self.floods and tick <= self.last

    def ticks(self, slot, x, y, tick, pace):
        """The ticks from `tick` until a fighter at (x, y) can first break `slot`, at `pace` units a tick,
        to within the samples' `step`; None where no sample is met (past the horizon, or no way)."""
        cell_key = (math.floor(x / G.CELL), math.floor(y / G.CELL))
        key = (slot, cell_key, tick, round(pace, 3))
        found = self.memo.get(key, False)
        if found is not False:
            return found
        floods, found = self.floods[slot], None
        index = max(0, -(-(tick - self.first) // self.step))
        while index < len(self.times):
            ahead = self.times[index] - tick
            field = self.guide.field_at(self.times[index])
            cell = field.open_cell(x, y)
            if cell is not None and floods[index][cell] / pace <= ahead:
                found = float(ahead)
                break
            index += 1
        if len(self.memo) > self.most:
            self.memo.clear()
        self.memo[key] = found
        return found

    def joint(self, one, other, x, y, tick, pace):
        """The ticks from `tick` until a fighter at (x, y) can first break `one` and `other` by one move (with
        `pace` as ticks()): the first sample at which the two are within twice the reach of a strike of each
        other (geometry.REACH) and a place there is in time for both, each by its own flood; None where none
        is.

        The same leg priced a target at a time is the way to the first, met where it is soonest, and on from
        there to the second: two targets whose tracks cross later are a long way apart then, and an order
        that takes both as they pass is priced as two legs, never as the one move it is."""
        if one not in self.floods or other not in self.floods:
            return None
        cell_key = (math.floor(x / G.CELL), math.floor(y / G.CELL))
        key = (min(one, other), max(one, other), cell_key, tick, round(pace, 3))
        found = self.memo.get(key, False)
        if found is not False:
            return found
        near = self.nears.get(key[:2])
        if near is None:
            near = self.nears[key[:2]] = [index for index, time in enumerate(self.times)
                                          if math.dist(self.track[time][one], self.track[time][other]) <= 2.0 * G.REACH]
        floods, others, found = self.floods[one], self.floods[other], None
        first = max(0, -(-(tick - self.first) // self.step))
        for index in near[bisect.bisect_left(near, first):]:
            ahead = self.times[index] - tick
            cell = self.guide.field_at(self.times[index]).open_cell(x, y)
            if cell is not None and max(floods[index][cell], others[index][cell]) / pace <= ahead:
                found = float(ahead)
                break
        if len(self.memo) > self.most:
            self.memo.clear()
        self.memo[key] = found
        return found

    def calibrate(self, legs, low=0.25, high=6.0):
        """The pace known legs say a fighter makes, for ticks(): each leg's least pace at which its target is
        met within the ticks the leg took, from where it began; the median of those. `legs`: (target, x, y,
        the tick it began, its ticks). None without a leg of a target sought here."""
        found = []
        for slot, x, y, tick, ticks in legs:
            if not self.covers(slot, tick) or self.ticks(slot, x, y, tick, high) is None or self.ticks(slot, x, y, tick, high) > ticks:
                continue
            lo, hi = low, high
            for _ in range(14):
                mid = (lo + hi) / 2.0
                met = self.ticks(slot, x, y, tick, mid)
                lo, hi = (lo, mid) if met is not None and met <= ticks else (mid, hi)
            found.append(hi)
        self.memo.clear()
        return sorted(found)[len(found) // 2] if found else None

    def place(self, slot, tick):
        """Where `slot` is at `tick` (its last tracked place past the track)."""
        return self.track[min(tick, len(self.track) - 1)][slot]
