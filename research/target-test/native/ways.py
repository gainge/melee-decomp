"""How far it is to anything on a course, round its walls, for many places at once.

A table of distances is made the first time something is measured to a goal and kept on disk
(build/btt/ways), since a question asked of a course is mostly asked again, by the next script.
The way is geometry.Field's: a walk over a grid that knows walls and that climbing costs more
than falling, and nothing of what the fighter can do. It orders what to try; it proves nothing.
"""
from functools import cached_property
import hashlib
import json
import math
import os
from pathlib import Path

import numpy as np

from geometry import CELL, Field, floor_points, SAMPLE, UPWARD
import route as R

SLOTS = 199         # the first target's number in the game's own count
RIGHT_FACE, LEFT_FACE = 4, 8       # the kinds of the lines a solid has to its right and to its left
OFTEN = 10          # ticks between looks at the floors, some of which move
SOON = 40           # ticks ahead that a floor may come and still be one to land on
AHEAD = 120         # ticks of a moving target's path, from the sample on, that count as where it is


def cached(folder, name, make):
    """The array `make()` gives, from `folder` when it has been made before."""
    path = Path(folder) / f'{name}.npy'
    try:
        return np.load(path)
    except (OSError, ValueError):
        value = np.asarray(make())
    path.parent.mkdir(parents=True, exist_ok=True)
    scratch = path.with_name(f'.{path.stem}.{os.getpid()}.npy')
    np.save(scratch, value)
    os.replace(scratch, path)
    return value


class Grid(Field):
    """One arrangement of the course's lines, its tables made as they are asked for."""

    def __init__(self, lines, targets):
        """`targets`: {number: the places it is ever at}."""
        super().__init__(lines, targets)
        inside = self._inside().reshape(-1)
        # Ground with a target in it is somewhere to go, whatever its lines say.
        edge = [cell for cell in {self.cell(*place) for track in targets.values() for place in track} if cell is not None and inside[cell]]
        while edge:
            cell = edge.pop()
            if inside[cell]:
                inside[cell] = 0
                edge += [near for near in (cell - 1, cell + 1, cell - self.width, cell + self.width) if 0 <= near < len(inside)]
        self.blocked = bytearray((np.frombuffer(self.blocked, np.uint8) | inside).tobytes())

    def _inside(self):
        """Cells within solid ground, by the way its lines face. Some solids are open at the bottom, far
        under the course, and a way or a place to stand found inside one is no use to anybody.

        From inside, the first line overhead is a floor and the first to one side is that side's own face;
        both are asked for, as a floor may have nothing under it."""
        x = self.x0 + (np.arange(self.width) + .5) * CELL
        y = self.y0 + (np.arange(self.height) + .5) * CELL
        lines = np.array([line[:5] for line in self.solid], float)
        out = np.zeros((self.height, self.width), bool)
        if not len(lines):
            return out.astype(np.uint8)

        def first(along, across, faces, sign):
            """For each (row, column), whether the nearest line that way is one of `faces`."""
            a, b = lines[:, [across, 1 - across]], lines[:, [2 + across, 3 - across]]      # (where across, where along)
            low, high = np.minimum(a[:, 0], b[:, 0]), np.maximum(a[:, 0], b[:, 0])
            here, ahead = (x, y) if across == 0 else (y, x)
            hits = (low[:, None] <= here) & (here < high[:, None])
            with np.errstate(divide='ignore', invalid='ignore'):
                at = a[:, 1:] + (b[:, 1:] - a[:, 1:]) * (here - a[:, :1]) / (b[:, :1] - a[:, :1])
            gap = np.where(hits, 1.0, np.nan)[:, :, None] * sign * (at[:, :, None] - ahead)       # line, across, along
            gap = np.where(gap > 0, gap, np.inf)
            nearest = gap.argmin(0)
            found = np.isfinite(gap.min(0)) & np.isin(lines[nearest, 4], faces)
            return found.T if across == 0 else found
        overhead = first(1, 0, (1,), 1)
        return (overhead & (first(0, 1, (RIGHT_FACE,), 1) | first(0, 1, (LEFT_FACE,), -1))).astype(np.uint8)

    def _dijkstra(self, track, shots=()):
        return None

    def table(self, points, folder):
        """Distance from every cell to the nearest of `points`."""
        points = [(float(x), float(y)) for x, y in points]
        key = hashlib.blake2b(repr((self.width, self.height, self.x0, self.y0, self.struck(points))).encode() + bytes(self.blocked),
                              digest_size=16).hexdigest()
        return cached(folder, key, lambda: Field._dijkstra(self, points))

    def cells(self, x, y, lifts=4):
        """The cell of each place, or the first open one over it as Field.open_cell has it, or -1."""
        x, y = np.asarray(x, float), np.asarray(y, float)
        blocked = np.frombuffer(self.blocked, np.uint8)
        found, looking = np.full(x.shape, -1), np.ones(x.shape, bool)
        i = np.trunc((x - self.x0) / CELL).astype(int)
        for lift in range(lifts):
            j = np.trunc((y + lift * CELL - self.y0) / CELL).astype(int)
            looking &= (i >= 0) & (i < self.width) & (j >= 0) & (j < self.height)
            cell = np.where(looking, j * self.width + i, 0)
            clear = looking & (blocked[cell] == 0)
            found[clear] = cell[clear]
            looking &= ~clear
        return found


def climbed(width, height, blocked, stands, goals, levels):
    """[cell, climb left] = the distance to the nearest of `goals` (cells) for a fighter that can climb so many
    cells more, and `levels - 1` from a floor, where it has all of it back. With none left it only falls, and gets
    across no faster than down. geometry.Field.climbed is the same idea with walls and specials told apart, for one
    fighter in earnest; this is a guide made in a moment.

    From the goals outward, all states of a cell's length of distance at a time: no step is shorter, so none of
    them is behind another."""
    size = width * height
    far = np.full((size, levels), np.inf, np.float32)
    if not len(goals):
        return far
    open_ = ~blocked
    column = np.arange(size) % width
    steps = []
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            if di or dj:
                steps.append((di, dj, CELL * math.hypot(di, dj * (UPWARD if dj < 0 else 1.0))))
    far[goals] = 0.0
    waiting = {0: [(np.repeat(goals, levels), np.tile(np.arange(levels), len(goals)))]}
    while waiting:
        now = min(waiting)
        cell, left = (np.concatenate(part) for part in zip(*waiting.pop(now)))
        d = far[cell, left]
        fresh = (d // CELL).astype(int) == now
        cell, left, d = cell[fresh], left[fresh], d[fresh]
        # Standing gives all of the climb back: from here with any of it left it is as far.
        up = (left == levels - 1) & stands[cell]
        if up.any():
            whole, first = np.unique(cell[up], return_index=True)
            value = d[up][first][:, None]
            better = value < far[whole]
            far[whole] = np.where(better, value, far[whole])
            rows, lefts = np.nonzero(better)
            cell, left, d = np.concatenate([cell, whole[rows]]), np.concatenate([left, lefts]), np.concatenate([d, value[rows, 0]])
        cell, first = np.unique(cell * levels + left, return_index=True)
        cell, left, d = cell // levels, cell % levels, far[cell // levels, cell % levels]
        for di, dj, step in steps:
            # The place before this one; a step up from it spends a cell of climb.
            i, before = column[cell] + di, cell + di + dj * width
            had = left + (dj < 0)
            good = (i >= 0) & (i < width) & (before >= 0) & (before < size) & (had < levels)
            good[good] &= open_[before[good]]
            if di and dj:
                good[good] &= open_[(cell + di)[good]] & open_[(cell + dj * width)[good]]
            if dj == 0:
                good[good] &= (had[good] > 0) | stands[before[good]]
            at, has, value = before[good], had[good], d[good] + step
            better = value < far[at, has]
            at, has, value = at[better], has[better], value[better]
            np.minimum.at(far, (at, has), value.astype(np.float32))
            for bucket in np.unique((value // CELL).astype(int)).tolist():
                some = (value // CELL).astype(int) == bucket
                waiting.setdefault(bucket, []).append((at[some], has[some]))
    return far


class Ways:
    """A start's course over time: its lines and targets while nothing is pressed, and distances on them."""

    def __init__(self, session, folder, ticks):
        self.folder, self.session, self.ticks, self._floors = Path(folder), session, ticks, {}
        self.name = name = f'{session.origin.id}-{session.executable_sha256[:12]}-{ticks}'
        path = self.folder / f'{name}.json'
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            scratch = path.with_suffix(f'.{os.getpid()}')
            scratch.write_text(json.dumps(self._observe(session, ticks)))
            os.replace(scratch, path)
        seen = json.loads(path.read_text())
        self.track = np.array(seen['track'])                                  # [tick - 1][target] = x, y
        self.moving = {slot for slot in range(self.track.shape[1]) if np.ptp(self.track[:, slot], axis=0).any()}
        self.starts = np.array([tick for tick, _ in seen['lines']])
        self.lines = [[tuple(line) for line in lines] for _, lines in seen['lines']]
        self._grids, self._tables = {}, {}

    @staticmethod
    def _observe(session, ticks):
        neutral = session.origin.neutral()
        done = session.run(R.Route(session.origin.id, [neutral] * ticks), full=False)
        track = [[target['position'][:2] for target in sorted(json.loads(line)['targets'], key=lambda target: target['slot'])]
                 for line in done.stdout.splitlines() if line.startswith(b'{"course_tick":true')]
        lines = []
        with R.RouteServer(session) as server, server.keep(()) as walker:
            while True:
                now = walker.geometry()
                if not lines or lines[-1][1] != now:
                    lines.append((walker.tick, now))
                if walker.tick + SAMPLE > ticks or walker.step((neutral,) * SAMPLE)['terminal']:
                    break
        return {'track': track, 'lines': lines}

    @cached_property
    def moving_lines(self):
        """[look][line] = the course's lines every OFTEN ticks. A line keeps its place in the list as it moves."""
        def look():
            out = []
            with R.RouteServer(self.session) as server, server.keep(()) as walker:
                while walker.tick + OFTEN <= self.ticks and not walker.step((self.session.origin.neutral(),) * OFTEN)['terminal']:
                    out.append(walker.geometry())
            return np.array(out, float)
        return cached(self.folder, f'{self.name}-floors-{OFTEN}', look)

    def floor_sample(self, tick):
        return np.clip(np.asarray(tick) // OFTEN - 1, 0, len(self.moving_lines) - 1).astype(int)

    def floors(self, look):
        """[(x0, x1, y, solid)]: the floors there from a look at them until SOON after."""
        if look not in self._floors:
            from see import floors
            rows = {(x0, x1, max(y0, y1), 0.0 if passable else 1.0) for lines in self.moving_lines[look:look + SOON // OFTEN + 1:2]
                    for x0, x1, y0, y1, passable in floors(lines.tolist())}
            self._floors[look] = np.array(sorted(rows), float).reshape(-1, 4)
        return self._floors[look]

    @cached_property
    def _settled(self):
        """The course as one arrangement for all its time: what never moves is solid, and wherever a floor ever is
        is somewhere to stand: (its grid, its cells to stand in)."""
        looks = self.moving_lines
        still = (np.ptp(looks[:, :, :4], axis=0) == 0).all(1) & looks[:, :, 6].any(0)
        lines = [tuple(line) for line in looks[0][still].tolist()]
        ever = {tuple(line) for look in looks[::3] for line in look[~still].tolist() if line[6]}
        track = {slot: [tuple(place) for place in np.unique(self.track[::8, slot], axis=0)] for slot in range(self.track.shape[1])}
        # (The ones that move are let through, whatever they are; they still give the grid its size.)
        grid = Grid([(*line[:6], 1) for line in lines] + [(*line[:5], 1, 1) for line in ever], track)
        stands = np.zeros(grid.width * grid.height, bool)
        for line in [*lines, *ever]:
            if line[4] == 1:
                x, y = np.array(floor_points(line, CELL / 2)).T
                cells = grid.cells(x, y)
                stands[cells[cells >= 0]] = True
        return grid, stands

    def climb(self, goal, x, y, left, whole):
        """As `distance`, for a fighter with so much climb left (units) and `whole` of it from any floor. Where a
        course moves it is as if every platform were everywhere it goes."""
        grid, stands = self._settled
        levels = int(whole / CELL) + 1
        key = 'climb', goal if isinstance(goal, (int, np.integer)) else tuple(goal), levels
        if key not in self._tables:
            points = [tuple(place) for place in np.unique(self.track[::16, goal], axis=0).tolist()] if isinstance(goal, (int, np.integer)) else self.points(goal, 0)
            blocked = np.frombuffer(grid.blocked, np.uint8).astype(bool)
            goals = np.array(sorted(grid.struck([(float(x), float(y)) for x, y in points])), dtype=int)
            name = hashlib.blake2b(repr((grid.width, grid.height, grid.x0, grid.y0, levels, goals.tolist())).encode() + blocked.tobytes() + stands.tobytes(),
                                   digest_size=16).hexdigest()
            self._tables[key] = cached(self.folder, f'climb-{name}', lambda: climbed(grid.width, grid.height, blocked, stands, goals, levels))
        cells = grid.cells(x, y)
        level = np.clip(np.asarray(left) / CELL, 0, levels - 1).astype(int)
        return np.where(cells < 0, math.inf, self._tables[key][cells, level])

    def sample(self, tick):
        return np.maximum(0, np.searchsorted(self.starts, tick, side='right') - 1)

    def grid(self, sample):
        key = tuple(self.lines[sample])
        if key not in self._grids:
            self._grids[key] = Grid(self.lines[sample], {slot: [tuple(place) for place in np.unique(self.track[::8, slot], axis=0)] for slot in range(self.track.shape[1])})
        return self._grids[key]

    def points(self, goal, tick):
        """Where a goal is: a place, any of some places, or a target by its number, about a tick."""
        if not isinstance(goal, (int, np.integer)):
            return [tuple(place) for place in goal] if isinstance(goal[0], (tuple, list)) else [tuple(goal)]
        if goal not in self.moving:
            return [tuple(self.track[0, goal])]
        return sorted({tuple(place) for place in self.track[tick:tick + AHEAD:4, goal]} or {tuple(self.track[-1, goal])})

    def distance(self, goal, x, y, tick):
        """From each place at its tick to the goal, or inf where the grid knows no way."""
        x, y, tick = np.broadcast_arrays(np.asarray(x, float), np.asarray(y, float), np.asarray(tick))
        out, moves = np.full(x.shape, math.inf), isinstance(goal, (int, np.integer)) and goal in self.moving
        at = np.minimum(tick, len(self.track)) // SAMPLE if moves else np.zeros(tick.shape, int)
        samples = self.sample(tick)
        for sample, step in {*zip(samples.ravel().tolist(), at.ravel().tolist())}:
            these, grid = (samples == sample) & (at == step), self.grid(sample)
            key = id(grid), goal if isinstance(goal, (int, np.integer)) else tuple(goal), step
            if key not in self._tables:
                self._tables[key] = grid.table(self.points(goal, step * SAMPLE), self.folder)
            cells = grid.cells(x[these], y[these])
            out[these] = np.where(cells < 0, math.inf, self._tables[key][cells])
        return out
