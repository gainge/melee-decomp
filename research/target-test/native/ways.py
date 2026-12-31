"""How far it is to anything on a course, round its walls, for many places at once.

A table of distances is made the first time something is measured to a goal and kept on disk
(build/btt/ways), since a question asked of a course is mostly asked again, by the next script.
The way is geometry.Field's: a walk over a grid that knows walls and that climbing costs more
than falling, and nothing of what the fighter can do. It orders what to try; it proves nothing.
"""
import hashlib
import json
import math
import os
from pathlib import Path

import numpy as np

from geometry import CELL, Field, SAMPLE
import route as R

SLOTS = 199         # the first target's number in the game's own count
RIGHT_FACE, LEFT_FACE = 4, 8       # the kinds of the lines a solid has to its right and to its left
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


class Ways:
    """A start's course over time: its lines and targets while nothing is pressed, and distances on them."""

    def __init__(self, session, folder, ticks):
        self.folder = Path(folder)
        name = f'{session.origin.id}-{session.executable_sha256[:12]}-{ticks}'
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
