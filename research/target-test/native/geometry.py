"""Travel distances around the course's own walls, for search guidance.

The route server reports every collision line where it is (route_server.c 'G').
Solid lines (every enabled line except pass-through platforms) are drawn onto a
grid; Dijkstra from the cells within hitting range of a target gives, for any
point, the length of the shortest path to that target that does not cross a
wall, rising costing UPWARD times as much as moving level or falling (gravity
helps one way only). Targets that move are reached from anywhere along their
track. Geometry that moves is sampled along a neutral run, and each sample whose
lines changed gets fields of its own.

The raster is deliberately thin (lines sampled at quarter cells) and a query
inside a blocked cell answers None, which the search prices as the straight
line: the field never pretends to know a path it cannot see. The search's own
learned corrections (search.py Archive.learn_round) raise the price where
expansion then makes no headway, which is how a wall the field prices through
stops absorbing picks.

Distances are guidance only: they order exploration and never enter the score.
They do not model fighter dimensions, attack reach or movement resources, and
never establish physical reachability. Fields are built in memory per search,
or with keep() their larger tables are files every search of the course maps.
"""
from array import array
import hashlib
import heapq
import math
import mmap
import multiprocessing
import os
from pathlib import Path
import resource
import struct

CELL = 4.0          # grid spacing, in stage units
MARGIN = 40.0       # free space kept around the geometry's bounds
REACH = 12.0        # a target counts as reached within this distance of its centre
UPWARD = 1.5        # cost of a unit of climb relative to a unit of level travel
SAMPLE = 60         # ticks between geometry samples along the neutral run
EPSILON = 1e-8
TABLES = None       # the folder of tables searches share (keep())
MAKERS = 16         # processes that make a guide's missing tables side by side


def keep(folder):
    """Tables made from here on are files of `folder`, mapped by whoever asks for the same one.

    A table is named for everything it is made from, so two searches of a course make each once
    between them and hold one copy, in the host's file cache, which the host can take back. Held
    by each search in its own memory, the climbing tables of Ice Climbers' course were 5.4 GB a
    search and six minutes in the making, and a route's ways another half megabyte for each
    arrangement, target and count of jumps in each of a search's nine processes: two passes side
    by side filled a host of 30 GB, and a narrower beam gave none of it back."""
    global TABLES
    TABLES = Path(folder)
    TABLES.mkdir(parents=True, exist_ok=True)
    # A mapped table holds a descriptor for as long as it is mapped, and a course with targets that move
    # has a table for each phase of each, at each height a fighter can still climb: past the thousand a
    # process is allowed until it asks for more, a search ended in the making of its guide.
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    if soft != hard:
        resource.setrlimit(resource.RLIMIT_NOFILE, (hard, hard))


def table(parts, make):
    """The doubles `make()` gives, as an array, or under keep() as a file named for `parts` (bytes that
    say all it is made from) and mapped: made here if no one has yet."""
    if TABLES is None:
        return array('d', make())
    name = hashlib.blake2b(digest_size=16)
    for part in parts:
        name.update(struct.pack('<Q', len(part)))
        name.update(part)
    path = TABLES / f'{name.hexdigest()}.f64'
    if not path.exists():
        # Whole before it has its name: another search may map it the moment it does.
        scratch = path.with_suffix(f'.{os.getpid()}')
        with open(scratch, 'wb') as out:
            array('d', make()).tofile(out)
        os.replace(scratch, path)
    with open(path, 'rb') as held:
        return memoryview(mmap.mmap(held.fileno(), 0, access=mmap.ACCESS_READ)).cast('d')


PREPARING = None    # (fields, lift) of the guide being prepared: a maker's from the fork that made it


def _prepare(asked):
    field, slot = asked
    PREPARING[0][field].climbed(slot, PREPARING[1])


class Field:
    """Distances to each target for one arrangement of the collision lines."""

    def __init__(self, lines, targets, reach=(), limit=None):
        """`reach`: (dx, dy, cost) offsets a projectile covers (envelopes.py),
        in forward coordinates and mirrored here: a target's field is also
        seeded, at that cost, from every point the target lies at such an
        offset from, so a firing position is priced like an approach.
        `limit`: the distance past which cells are left without one, for a
        goal only ever asked about from nearby."""
        self.lines = lines  # advisory surface association, including pass-through floors
        self.reach, self.limit = tuple(reach), limit
        solid = [line for line in lines if line[6] and not line[5]]
        self.solid, self.targets = solid, targets
        xs = [v for line in lines for v in (line[0], line[2])] + [x for track in targets.values() for x, _ in track]
        ys = [v for line in lines for v in (line[1], line[3])] + [y for track in targets.values() for _, y in track]
        self.x0, self.y0 = min(xs) - MARGIN, min(ys) - MARGIN
        self.width = int((max(xs) + MARGIN - self.x0) / CELL) + 1
        self.height = int((max(ys) + MARGIN - self.y0) / CELL) + 1
        self.blocked = bytearray(self.width * self.height)
        for line in solid:
            x0, y0, x1, y1 = line[:4]
            steps = max(1, int(math.hypot(x1 - x0, y1 - y0) / (CELL / 4)))
            for i in range(steps + 1):
                cell = self.cell(x0 + (x1 - x0) * i / steps, y0 + (y1 - y0) * i / steps)
                if cell is not None:
                    self.blocked[cell] = 1
        solid_cells = set(self.inside())
        for track in targets.values():
            # A target within one is struck through its surface, and is kept the way to it there is.
            cells = self.struck(track)
            if len([cell for cell in cells if cell not in solid_cells]) * 4 < len(cells):
                queue = [cell for cell in cells if cell in solid_cells]
                while queue:
                    cell = queue.pop()
                    if cell in solid_cells:
                        solid_cells.discard(cell)
                        queue += [cell - 1, cell + 1, cell - self.width, cell + self.width]
        for cell in solid_cells:
            self.blocked[cell] = 1
        self.shots = {}
        self.leaps, self.leaped = {}, b''   # {cell landed in: [(cell touched, cost)]} (leap)
        self.distances = {slot: self._dijkstra(track) for slot, track in targets.items()}
        self._lifted, self._stands = {}, None
        self.wall = ()      # the climb each jump off a wall in a row gives the fighter, most first (climbed)
        self.slow = (0.0, 1.0, 1.0, 0.0)    # (the climb of the fighter's moves that leave it able to act; what a unit of it and of its last move cost in ticks, over a jump's; the ticks its last move holds it after it lands) (climbed)
        self.launch = ()    # (how far from a wall, how far it rises, how far up it meets the wall) of each move begun away from a wall that ends in a jump off it (climbed)

    def cell(self, x, y):
        i, j = int((x - self.x0) / CELL), int((y - self.y0) / CELL)
        if 0 <= i < self.width and 0 <= j < self.height:
            return j * self.width + i
        return None

    def centre(self, cell):
        return (self.x0 + (cell % self.width + .5) * CELL,
                self.y0 + (cell // self.width + .5) * CELL)

    def inside(self):
        """The open cells inside a solid thing: under its top, a floor, and over its underside, a ceiling, with no line between. A block's outline
        alone is blocked by its lines. Open within, a survey placed fighters in the block beside the start of Fox's course and had them strike the
        target across its wall, and a search stood against the near side of it, as near as it could come to where they stood, until it was given up.
        (Not by what can be come to from outside: a room closed on every side but to the grid is a room.)"""
        out = []
        faces = [line for line in self.solid if line[4] in (1, 2) and line[0] != line[2]]
        for i in range(self.width):
            x = self.x0 + (i + .5) * CELL
            crossed = sorted((line[1] + (line[3] - line[1]) * (x - line[0]) / (line[2] - line[0]), line[4]) for line in faces
                             if min(line[0], line[2]) <= x <= max(line[0], line[2]))
            for (low, under), (high, over) in zip(crossed, crossed[1:]):
                if under == 2 and over == 1:
                    first, last = int((low - self.y0) / CELL), int((high - self.y0) / CELL)
                    out += [j * self.width + i for j in range(max(0, first), min(self.height, last + 1)) if not self.blocked[j * self.width + i]]
        return out

    def open(self, room, under=40.0, aside=2):
        """A place to measure a move from in the open: the highest, then the nearest the middle, with `room`
        units over it and `under` beneath clear of lines and of targets, `aside` cells to each side as
        well. A move measured under a ceiling or into a target reads as shorter than it is. The room asked
        for is given up by quarters where the course has no such place."""
        width, height, blocked = self.width, self.height, self.blocked
        near = {self.cell(x + dx * CELL, y + dy * CELL) for track in self.targets.values() for x, y in track
                for dx in range(-3, 4) for dy in range(-3, 4)}
        for part in (1.0, 0.75, 0.5, 0.25):
            over, beneath = int(room * part / CELL), int(under * part / CELL)
            found = [(j, -abs(self.centre(j * width + i)[0]), j * width + i)
                     for j in range(beneath, height - over) for i in range(aside, width - aside)
                     if not any(blocked[row * width + column] or row * width + column in near
                                for row in range(j - beneath, j + over + 1) for column in range(i - aside, i + aside + 1))]
            if found:
                return self.centre(max(found)[2])
        raise ValueError('no open place on the course')

    def _dijkstra(self, track, shots=()):
        width, height, blocked = self.width, self.height, self.blocked
        distance = [math.inf] * (width * height)
        queue = []
        for cell in self.struck(track):
            distance[cell] = 0.0
            queue.append((0.0, cell))
        if self.reach:
            points = {(math.floor(tx / CELL), math.floor(ty / CELL)): (tx, ty) for tx, ty in track}
            for tx, ty in points.values():
                for dx, dy, cost in self.reach:
                    for sign in (1, -1):
                        # A firing position on a floor lifts to the body's cell, as queries do.
                        cell = self.open_cell(tx - sign * dx, ty - dy)
                        if cell is not None and cost < distance[cell]:
                            distance[cell] = cost
                            queue.append((cost, cell))
        for cell, cost in shots:
            if cost < distance[cell]:
                distance[cell] = cost
                queue.append((cost, cell))
        # Packed: a list holds a float object per cell, four times the size, and a course whose lines
        # change has a field per arrangement and target.
        return array('d', self._flood(distance, queue, math.inf if self.limit is None else self.limit))

    def reseed(self, reach):
        """Every target's distances again, with `reach` (as the constructor's) seeded as well."""
        self.reach = tuple(reach)
        self.distances = {slot: self._dijkstra(track) for slot, track in self.targets.items()}

    def shoot(self, shots):
        """Places a target is known to break from at a distance, each at a cost of its own: `shots` is
        {target: [(x, y, cost)]}, the places a projectile fired there has broken it (frame_beam's promise)
        with the way that is still worth. A target's distances are then the least of the way to it and
        the way to such a place and its cost."""
        self.shots = {}
        for slot, seeds in shots.items():
            costs = {}
            for x, y, cost in seeds:
                cell = self.open_cell(x, y)
                if cell is not None and cost < costs.get(cell, math.inf):
                    costs[cell] = cost
            if slot in self.targets and costs:
                self.shots[slot] = sorted(costs.items())
                self.distances[slot] = self._dijkstra(self.targets[slot], self.shots[slot])
        self._lifted = {}

    def leap(self, edges):
        """Ways the course itself throws the fighter, each (x, y touched, x, y it can act again at, cost): a
        target's distance from where it is touched is at most its distance from where it lands and the
        cost. A flipper or a line that hurts is a long way in a few ticks that no step of the grid knows."""
        self.leaps = {}
        for x0, y0, x1, y1, cost in edges:
            touched, landed = self.open_cell(x0, y0), self.open_cell(x1, y1)
            if touched is not None and landed is not None and touched != landed:
                self.leaps.setdefault(landed, []).append((touched, cost))
        self.leaped = b''.join(struct.pack('<IId', landed, touched, cost) for landed, ways in sorted(self.leaps.items()) for touched, cost in sorted(ways))
        self.distances = {slot: self._dijkstra(self.targets.get(slot, []), self.shots.get(slot, ())) for slot in self.distances}
        self._lifted = {}

    def window(self, slot, seeds):
        """A goal of places alone, each (x, y, cost): somewhere to be at a time, with no target of its own
        to be near (a moving target's strike places in one phase of its cycle, frame_beam.Beam.windowed)."""
        costs = {}
        for x, y, cost in seeds:
            cell = self.open_cell(x, y)
            if cell is not None and cost < costs.get(cell, math.inf):
                costs[cell] = cost
        self.targets[slot], self.shots[slot] = [], sorted(costs.items())
        self.distances[slot] = self._dijkstra([], self.shots[slot])

    def add(self, slot, points):
        """One more thing to come to, at any of `points`: a floor to stand on is priced as a target is."""
        self.targets[slot] = list(points)
        self.distances[slot] = self._dijkstra(self.targets[slot])
        self._lifted = {key: value for key, value in self._lifted.items() if key[0] != slot} if isinstance(self._lifted, dict) else self._lifted

    def spread(self, seeds, scale=1.0, fall=1.0):
        """Least cost from every cell to any of `seeds`, each (x, y, the cost at it), a unit of the way
        to a seed costing `scale`, a unit of climb UPWARD times that and a unit of descent `fall` times
        it: distances as a target's, from places that each start at a cost of their own. A route's way
        to a target is such a set, each place it passed with the ticks it then had left (frame_beam)."""
        costs = {}
        for x, y, cost in seeds:
            cell = self.open_cell(x, y)
            if cell is not None and cost < costs.get(cell, math.inf):
                costs[cell] = cost

        def make():
            distance = [math.inf] * (self.width * self.height)
            for cell, cost in costs.items():
                distance[cell] = cost
            return self._flood(distance, list(zip(costs.values(), costs.keys())), math.inf, scale, fall)
        return table((b'spread', struct.pack('<IIdddd', self.width, self.height, scale, fall, CELL, UPWARD), bytes(self.blocked),
                      b''.join(struct.pack('<Id', cell, cost) for cell, cost in sorted(costs.items()))), make)

    def via(self, seeds):
        """For each cell, the least of the way to any of `seeds` and its cost, each (x, y, cost, what
        it leaves), and what the seed that gives that least leaves (math.inf where none is reached):
        `spread` that also says by which seed. A seed is a place to break a target from and what comes
        after the break, so the cost is the whole of both and what it leaves the part after."""
        costs, left = {}, {}
        for x, y, cost, after in seeds:
            cell = self.open_cell(x, y)
            if cell is not None and cost < costs.get(cell, math.inf):
                costs[cell], left[cell] = cost, after
        distance = [math.inf] * (self.width * self.height)
        labels = array('d', [math.inf]) * (self.width * self.height)
        for cell, cost in costs.items():
            distance[cell], labels[cell] = cost, left[cell]
        return array('d', self._flood(distance, list(zip(costs.values(), costs.keys())), math.inf, labels=labels)), labels

    def _flood(self, distance, queue, limit, scale=1.0, fall=1.0, labels=None):
        width, height, blocked = self.width, self.height, self.blocked
        heapq.heapify(queue)
        moves = [(di, dj) for di in (-1, 0, 1) for dj in (-1, 0, 1) if di or dj]
        while queue:
            d, cell = heapq.heappop(queue)
            if d > distance[cell] or d > limit:
                continue
            i, j = cell % width, cell // width
            for di, dj in moves:
                ni, nj = i + di, j + dj
                if not (0 <= ni < width and 0 <= nj < height):
                    continue
                neighbour = nj * width + ni
                # No corner cutting: a diagonal step needs both side cells open.
                if blocked[neighbour] or (di and dj and (blocked[j * width + ni] or blocked[nj * width + i])):
                    continue
                # The search runs from the target outward, so a step from
                # `neighbour` toward `cell` climbs when cell lies above it.
                climb = UPWARD if dj < 0 else fall if dj > 0 else 1.0
                step = scale * CELL * math.hypot(di, dj * climb)
                if d + step < distance[neighbour]:
                    distance[neighbour] = d + step
                    if labels is not None:
                        labels[neighbour] = labels[cell]
                    heapq.heappush(queue, (d + step, neighbour))
            for touched, cost in self.leaps.get(cell, ()):
                if d + scale * cost < distance[touched]:
                    distance[touched] = d + scale * cost
                    heapq.heappush(queue, (d + scale * cost, touched))
        return distance

    def struck(self, track):
        """The cells a target counts as reached from: the open cells within REACH of where it lies that
        are joined to its own cell through open cells within REACH.

        Within REACH alone, the cells across a wall from a boxed-in target are at it. The last target of
        Kirby's course lies fourteen units inside a wall with a closed room on the other side, and every
        state of every search was drawn into that room and against the wall, 400 ticks at a time. A
        target whose own cell is in a line has no side to be on, and counts from every open cell."""
        width, height, blocked, cells = self.width, self.height, self.blocked, set()
        radius = int(REACH / CELL) + 1
        for tx, ty in set(track):
            ci, cj = int((tx - self.x0) / CELL), int((ty - self.y0) / CELL)
            near = {(i, j) for j in range(cj - radius, cj + radius + 1) for i in range(ci - radius, ci + radius + 1)
                    if 0 <= i < width and 0 <= j < height and not blocked[j * width + i]
                    and math.hypot((i - ci) * CELL, (j - cj) * CELL) <= REACH}
            if (ci, cj) in near:
                joined, edge = {(ci, cj)}, [(ci, cj)]
                while edge:
                    i, j = edge.pop()
                    for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        step = (i + di, j + dj)
                        if step in near and step not in joined:
                            joined.add(step)
                            edge.append(step)
                near = joined
            cells.update(j * width + i for i, j in near)
        return sorted(cells)

    def open_cell(self, x, y):
        """The cell at a point, or the first open cell within three above it:
        a standing fighter's position lies on its floor line, whose cell is
        blocked; its body is above. None inside thicker geometry."""
        for lift in (0, 1, 2, 3):
            cell = self.cell(x, y + lift * CELL)
            if cell is None:
                return None
            if not self.blocked[cell]:
                return cell
        return None

    def distance(self, slot, x, y, left=None, lift=None):
        """Guidance distance, or None where the grid has no path to offer. With `lift` (climbed()) and the
        height a fighter can still climb (`left`), the distance by the way it can climb."""
        cell = self.open_cell(x, y)
        if cell is None:
            return None
        if lift is None or left is None:
            d = self.distances[slot][cell]
        else:
            # `left` alone, or with the jumps off walls this air has made (climbed's blocks, one to each count).
            left, used = left if isinstance(left, tuple) else (left, 0)
            levels = int((lift[0] + lift[1]) / CELL) + 1
            table = self.climbed(slot, lift)
            block = self.width * self.height * levels
            # From where in its cell the fighter is: rounded down with its place and again with its climb, a climb that
            # makes a floor by two units was out of reach from the tick the fighter left the ground for it.
            within = min(CELL, max(0.0, y - self.centre(cell)[1] + CELL / 2.0))
            d = table[min(used, len(table) // block - 1) * block + cell * levels + max(0, min(levels - 1, int((left + within) / CELL)))]
        return None if math.isinf(d) else d

    def headroom(self, x, y, height):
        """How far a fighter can rise straight up from a point, up to `height`, before a solid line."""
        cell = self.open_cell(x, y)
        if cell is None:
            return 0.0
        for step in range(1, int(height / CELL) + 1):
            above = cell + step * self.width
            if above >= len(self.blocked) or self.blocked[above]:
                return (step - 1) * CELL
        return height

    def stands(self):
        """The open cells a fighter standing on a floor occupies, pass-through floors included."""
        if self._stands is None:
            self._stands = bytearray(self.width * self.height)
            for line in self.lines:
                if line[6] and line[4] == 1:
                    for x, y in floor_points(line, CELL / 2):
                        cell = self.open_cell(x, y)
                        if cell is not None:
                            self._stands[cell] = 1
        return self._stands

    def climbed(self, slot, lift):
        """A target's distances for a fighter that can climb only so far above the floor it last stood
        on: indexed by cell and by the height it can still climb, in cells (cell * levels + left).
        `lift` is (what its jumps climb, what its special climbs after them), from the engine's
        measurements (sim.Attributes): standing on a floor gives back both, and a target is struck
        only with the special unspent, since it leaves the fighter helpless.

        The plain field prices a climb at a fixed rate however high it goes, and over the box under
        the high targets on Zelda's course it drew every state straight up, where Ganondorf's two
        jumps and the special after them reach the targets' height with nothing left to strike with.
        The way up is round by the floors beside, and only a field that knows the climb runs out
        sees it."""
        walled = tuple(cells for cells in (int(rise / CELL) for rise in self.wall) if cells)
        launched = tuple(sorted({(round(out / CELL), int(rise / CELL), round(contact / CELL)) for out, rise, contact in self.launch
                                 if round(out / CELL) and walled}))
        slow = (int(self.slow[0] / CELL), round(self.slow[1], 2), round(self.slow[2], 2), round(self.slow[3], 1))
        key = (slot, lift, walled, launched, slow, self.leaped)
        made = self._lifted.get(key)
        if made is None:
            levels = int((lift[0] + lift[1]) / CELL) + 1
            strike = min(levels - 1, math.ceil(lift[1] / CELL))     # the least climb left with the special unspent
            cells, shots = self.struck(self.targets[slot]), self.shots.get(slot, [])
            made = self._lifted[key] = table(
                (b'climb', struct.pack('<IIIIdd', self.width, self.height, levels, strike, CELL, UPWARD), bytes(self.blocked),
                 bytes(self.stands()), array('I', cells).tobytes(), *([b''.join(struct.pack('<Id', *shot) for shot in shots)] if shots else []),
                 *([array('I', walled).tobytes()] if walled else []),
                 *([array('I', [value for launch in launched for value in launch]).tobytes()] if launched else []),
                 *([struct.pack('<Iddd', *slow)] if slow[1:] != (1.0, 1.0, 0.0) else []),
                 *([b'leap' + self.leaped] if self.leaped else [])),
                lambda: self._climb(cells, levels, strike, shots, walled, launched, slow))
        return made

    def fallen(self, slot, lift, ratio):
        """A target's distances for a fighter in the air with its jumps spent, by cell: it falls, drifting
        at most `ratio` across for each unit down, until it is where the target breaks from (beside it,
        or a place a shot or a strike is known to break it from) or lands, and goes on from where it lands
        with its whole climb back (climbed()). Infinite where every fall ends in a pit.

        The climbing field lets a fighter with no climb left go any way that does not rise, at a unit of
        distance a unit: from where Mario breaks target 7 on Marth's course, his jumps spent, the floor
        over target 5 was fifty units off and the floor under him further, and every search drifted for
        the first and fell past its edge. At his fall of 1.7 a tick against his drift of 1 he reaches only
        half as far across as he falls; landing under 7 gives his jumps back, and the records do that."""
        key = ('fallen', slot, lift, round(ratio, 3))
        made = self._lifted.get(key)
        if made is not None:
            return made
        width, height, blocked, stands = self.width, self.height, self.blocked, self.stands()
        levels = int((lift[0] + lift[1]) / CELL) + 1
        climbed, plain = self.climbed(slot, lift), self.distances[slot]
        there = {cell: 0.0 for cell in self.struck(self.targets[slot])}
        for cell, cost in self.shots.get(slot, ()):
            there[cell] = min(cost, there.get(cell, cost))
        # Down `down` cells for each one across: the steepest drift the ratio allows, a cell at a time.
        down = max(1, math.ceil(1.0 / ratio - 1e-9)) if ratio > 0 else None
        made = array('d', [math.inf]) * (width * height)
        for j in range(height):
            for i in range(width):
                cell = j * width + i
                if blocked[cell]:
                    continue
                best = there.get(cell, math.inf)
                if plain[cell] <= 2 * CELL:
                    best = min(best, plain[cell])
                below = cell - width if j else None
                if stands[cell] or below is None or blocked[below]:
                    # On a floor (or a slope, or the bottom row): it lands here and stands with its climb back.
                    best = min(best, climbed[cell * levels + levels - 1])
                if below is not None and not blocked[below]:
                    best = min(best, made[below] + CELL)
                for side in (-1, 1) if down is not None else ():
                    ni = i + side
                    if not 0 <= ni < width or j < down:
                        continue
                    if all(not blocked[(j - step) * width + ni] for step in range(0, down + 1)) and \
                            all(not blocked[(j - step) * width + i] for step in range(1, down)):
                        best = min(best, made[(j - down) * width + ni] + CELL * down)
                made[cell] = best
        self._lifted[key] = made
        return made

    def _climb(self, cells, levels, strike, shots=(), walled=(), launched=(), slow=(0, 1.0, 1.0, 0.0)):
        """climbed()'s table. `walled` is the cells of climb each jump off a wall gives back, the first
        and those after it in the same air: at an open cell beside a wall, whatever climb is left.

        A fighter with such a jump goes higher than its other moves come to, beside a wall and nowhere
        else, and again off the next wall for a little less each time. On Yoshi's course the highest
        target stands in a cup whose rim is 94 units over the floor under it, and what the table knew of
        Mario came to 87: with no way up, every state was as far from that target as any other, and
        searches of ten orders each lost their states under the cup. A jump off a wall is not held to
        what the fighter did before it (some are made out of the end of a special that leaves the
        fighter otherwise helpless). The table is a block of cell * levels + left for each count of such
        jumps already made in this air. `launched` is the moves begun away from a wall that end in a jump
        off it, each (how many cells from the wall it is begun, how many it rises, how many up it meets
        the wall): a way up from that far out for a fighter with its special to spend."""
        width, height, blocked, stands = self.width, self.height, self.blocked, self.stands()
        size, blocks = width * height * levels, len(walled) + 1
        distance = array('d', [math.inf]) * (size * blocks)
        queue = []
        for cell in cells:
            for left in range(strike, levels):
                distance[cell * levels + left] = 0.0
                queue.append((0.0, cell * levels + left))
            # After a jump off a wall the fighter can strike, whatever its climb left says of its special.
            for at in range(size + cell * levels, size * blocks, size):
                for left in range(levels):
                    distance[at + left] = 0.0
                    queue.append((0.0, at + left))
        for cell, cost in shots:
            # Whatever climb is left: the place is one a shot was fired from, not one to strike from.
            for at in range(cell * levels, size * blocks, size):
                for left in range(levels):
                    if cost < distance[at + left]:
                        distance[at + left] = cost
                        queue.append((cost, at + left))
        heapq.heapify(queue)
        moves = [(di, dj, CELL * math.hypot(di, dj * (UPWARD if dj < 0 else 1.0)))
                 for di in (-1, 0, 1) for dj in (-1, 0, 1) if di or dj]
        top = levels - 1
        # What a cell of climb costs by which of the fighter's climbs it is taken to be: its jumps first,
        # then the moves that leave it able to act, and its last move with what is left. A cell climbed
        # is as far as any other, and not as long: Mario's down special carries him eighteen units in
        # the time his jumps carry him ninety, and priced alike a way up by it was as good as one by a
        # wall, which a search then took at three times the ticks.
        dear = [slow[2] if level <= strike else slow[1] if level <= strike + slow[0] else 1.0 for level in range(levels + 1)]
        beside = bytearray(width * height)      # open cells with a wall beside them: a blocked cell to a side, and another over or under that
        for cell in range(width * height) if walled else ():
            i, j = cell % width, cell // width
            beside[cell] = not blocked[cell] and any(
                0 <= i + di < width and blocked[j * width + i + di] and any(
                    0 <= j + dj < height and blocked[(j + dj) * width + i + di] for dj in (-1, 1)) for di in (-1, 1))

        def reach(at, d):
            if d < distance[at]:
                distance[at] = d
                heapq.heappush(queue, (d, at))

        while queue:
            d, state = heapq.heappop(queue)
            if d > distance[state]:
                continue
            used, state = divmod(state, size)
            cell, left = divmod(state, levels)
            for touched, cost in self.leaps.get(cell, ()):
                # Thrown, the fighter keeps what it had left of its climb.
                reach(used * size + touched * levels + left, d + cost)
            if left == top and not used and stands[cell]:
                # Standing gives the whole climb back, and the walls' jumps: from this cell with any climb
                # left and any of them made, it is as far.
                for at in range(cell * levels, size * blocks, size):
                    for less in range(levels):
                        reach(at + less, d)
            for out, rise, contact in launched if used and left + strike <= top else ():
                # From where a move was begun away from the wall, its special unspent, to where it left
                # the fighter: beside the wall and `rise` cells up, having met the wall `contact` cells up.
                # The wall has only to be where the fighter meets it. It need not come down to where the move
                # is begun (one that begins over a ledge or a bevel is met only from the side, part way
                # up), nor go on up to where the jump off it carries the fighter: a short face of wall with
                # room beside it is enough.
                i, j = cell % width, cell // width
                for side in (-1, 1):
                    oi, oj, mj = i - side * out, j - rise, j - rise + contact
                    if (0 <= oi < width and 0 <= oj and 0 <= mj < height and 0 <= i + side < width
                            and blocked[mj * width + i + side] and not blocked[mj * width + i] and not blocked[oj * width + oi]):
                        reach((used - 1) * size + (oj * width + oi) * levels + left + strike, d + CELL * (out + rise * UPWARD))
            if used and beside[cell]:
                # From before this jump off the wall to after it: the climb it gave, up to the whole.
                gave, before = walled[used - 1], (used - 1) * size + cell * levels
                if left - gave >= 0:
                    reach(before + left - gave, d)
                for less in range(max(0, top - gave + 1), levels) if left == top else ():
                    reach(before + less, d)
            i, j = cell % width, cell // width
            for di, dj, step in moves:
                ni, nj = i + di, j + dj
                if not (0 <= ni < width and 0 <= nj < height):
                    continue
                neighbour = nj * width + ni
                if blocked[neighbour] or (di and dj and (blocked[j * width + ni] or blocked[nj * width + i])):
                    continue
                # From `neighbour` to `cell`: a step up spends a cell of climb, which it must have had.
                before = left + 1 if dj < 0 else left
                if before > top:
                    continue
                if dj < 0 and dear[before] != 1.0:
                    step = CELL * math.hypot(di, UPWARD * dear[before])
                if dj < 0 and before == strike and slow[3]:
                    # Its last move begun: one that leaves it helpless holds it again where it lands, for
                    # as long as that move's landing does. (A jump off a wall out of the move is a way of
                    # its own, and is not charged for a landing it does not make.)
                    step += slow[3]
                reach(used * size + neighbour * levels + before, d + step)
        return distance


FLOOR_TOLERANCE = 2.0


def floor_under(lines, state):
    """Index of the enabled floor line a grounded state stands on, or None:
    the line whose span covers the fighter's x and whose height at that x is
    nearest the fighter's y (its position lies on its floor line)."""
    if state['ground_or_air']:
        return None
    x, y = state['position']
    best = None
    for i, (x0, y0, x1, y1, kind, _, enabled) in enumerate(lines):
        if not enabled or kind != 1 or abs(x1 - x0) < EPSILON or not min(x0, x1) - 1 <= x <= max(x0, x1) + 1:
            continue
        error = abs(y - (y0 + (y1 - y0) * (x - x0) / (x1 - x0)))
        if error <= FLOOR_TOLERANCE and (best is None or error < best[0]):
            best = (error, i)
    return None if best is None else best[1]


def floor_points(line, spacing=CELL):
    """Points along a floor line every `spacing` units, ends included."""
    x0, y0, x1, y1 = line[:4]
    count = max(1, int(math.hypot(x1 - x0, y1 - y0) / spacing))
    return [(x0 + (x1 - x0) * i / count, y0 + (y1 - y0) * i / count) for i in range(count + 1)]


class Guide:
    """Fields for the geometry along a neutral run: `samples` holds
    (first tick, field) pairs, a new field only where the lines changed."""

    def __init__(self, samples):
        self.samples = samples

    def field_at(self, tick):
        return next((f for start, f in reversed(self.samples) if start <= tick), self.samples[0][1])

    def lines_at(self, tick):
        return self.field_at(tick).lines

    @classmethod
    def build(cls, snapshot, neutral, track, ticks, reach=()):
        """From a snapshot: step it neutrally, sampling the lines, until `ticks`
        or the run ends (a search from a mid-route state may fall to its death
        under neutral input; the geometry seen until then still serves, since
        the stage animates on its own clock)."""
        targets = {slot: [tick_targets[slot] for tick_targets in track] for slot in track[0]}
        samples, previous, state, built = [], None, snapshot.state, {}
        # A root past the tracked ticks still gets one sample: its own geometry.
        for tick in range(snapshot.tick, max(ticks, snapshot.tick + 1), SAMPLE):
            if tick > snapshot.tick:
                if state['terminal']:
                    break
                state = snapshot.step((neutral,) * SAMPLE)
            lines = snapshot.geometry()
            if lines != previous:
                # A stage that moves on a cycle shows the same lines again: those samples share one field.
                key = tuple(lines)
                if key not in built:
                    built[key] = Field(lines, targets, reach)
                samples.append((tick, built[key]))
                previous = lines
        return cls(samples)

    @classmethod
    def along(cls, snapshot, pads, track, after=None):
        """From a snapshot stepped through a route's own inputs. What breaking
        a target opens or closes is in no neutral run: on Ice Climbers' course
        the blocks over the first target go a few ticks after it, and a guide
        that never sees them gone prices the way up round the far end of
        their platform, for every state, whatever is broken. Sampled as
        build() samples and at each tick a line is switched on or off. Past
        the route's end the samples of `after` (a guide of the neutral run)
        stand: the stage still moves on its own clock there."""
        targets = {slot: [tick_targets[slot] for tick_targets in track] for slot in track[0]}
        samples, built, flags, first = [], {}, None, snapshot.tick
        for tick in range(first, first + len(pads) + 1):
            if tick > first:
                if snapshot.step((pads[tick - first - 1],))['terminal']:
                    break
            lines = snapshot.geometry()
            now = tuple(line[6] for line in lines)
            if (tick - first) % SAMPLE == 0 or now != flags:
                key = tuple(lines)
                if key not in built:
                    built[key] = Field(lines, targets)
                if not samples or samples[-1][1] is not built[key]:
                    samples.append((tick, built[key]))
                flags = now
        return cls(samples + [sample for sample in (after.samples if after is not None else []) if sample[0] > tick])

    lift = None     # (jumps, special) climbs, for distances that know how far a fighter can climb (Field.climbed)
    pinned = None   # {goal: field}: goals kept on one field alone (frame_beam --pin: a moving target's phase, on its own time's)

    def field_for(self, slot, tick):
        """The field a goal is measured on: its own, if it is kept on one, else the one at `tick`."""
        return (self.pinned or {}).get(slot) or self.field_at(tick)

    def distance(self, slot, x, y, tick, left=None):
        return self.field_for(slot, tick).distance(slot, x, y, left, self.lift)

    def prepare(self, slots):
        """Every field's climbing distances to `slots` made now: in a process that forks scorers, a
        table made later is made again in each."""
        if self.lift is None:
            return
        fields = list({id(field): field for _, field in self.samples}.values())
        if TABLES is not None:
            # By makers side by side, each leaving a file: a table is a second's work, and a course of
            # forty arrangements has four hundred.
            global PREPARING
            PREPARING = (fields, self.lift)
            with multiprocessing.get_context('fork').Pool(min(MAKERS, os.cpu_count() or 1)) as makers:
                makers.map(_prepare, [(index, slot) for index in range(len(fields)) for slot in slots if self.kept(slot, fields[index])], chunksize=1)
            PREPARING = None
        for field in fields:
            for slot in slots:
                if self.kept(slot, field):
                    field.climbed(slot, self.lift)

    def kept(self, slot, field):
        """Whether `field` measures `slot`: every field does, but for a goal kept on one field alone."""
        return self.pinned is None or slot not in self.pinned or self.pinned[slot] is field
