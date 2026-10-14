"""Travel distances around the course's own walls, for search guidance.

The route server reports every collision line where it is (route_server.c 'G').
Solid lines (every enabled line except pass-through platforms) are drawn onto a
grid; Dijkstra from the cells within hitting range of a target gives, for any
point, the length of the shortest path to that target that does not cross a
wall, rising costing UPWARD times as much as moving level or falling (gravity
helps one way only). Targets that move are reached from anywhere along their
track. Geometry that moves is sampled along a neutral run, and each sample whose
lines changed gets fields of its own.

The opt-in wall-aware mode uses a conservative raster, visible target seeds,
and visible connections from boundary queries to nearby free cells. Unresolved
queries receive a finite penalty instead of a straight-line shortcut.

Distances are guidance only: they order exploration and never enter the score.
They do not model fighter dimensions, attack reach or movement resources, and
never establish physical reachability. Fields are built in memory per search.
"""
import heapq
import math
from functools import lru_cache

CELL = 4.0          # grid spacing, in stage units
MARGIN = 40.0       # free space kept around the geometry's bounds
REACH = 12.0        # a target counts as reached within this distance of its centre
UPWARD = 1.5        # cost of a unit of climb relative to a unit of level travel
SAMPLE = 60         # ticks between geometry samples along the neutral run
EPSILON = 1e-8


def intersects_box(line, left, bottom, right, top):
    """Closed segment/rectangle overlap, including grid-edge and corner touches."""
    lo, hi = 0.0, 1.0
    for start, end, lower, upper in ((line[0], line[2], left, right),
                                     (line[1], line[3], bottom, top)):
        delta = end - start
        if abs(delta) <= EPSILON:
            if not lower - EPSILON <= start <= upper + EPSILON:
                return False
        else:
            a, b = (lower - start) / delta, (upper - start) / delta
            lo, hi = max(lo, min(a, b)), min(hi, max(a, b))
            if lo > hi + EPSILON:
                return False
    return True


class Field:
    """Distances to each target for one arrangement of the collision lines."""

    def __init__(self, lines, targets, wall_aware=False):
        self.lines = lines  # advisory surface association, including pass-through floors
        solid = [line for line in lines if line[6] and not line[5]]
        self.solid, self.targets, self.wall_aware = solid, targets, wall_aware
        xs = [v for line in lines for v in (line[0], line[2])] + [x for track in targets.values() for x, _ in track]
        ys = [v for line in lines for v in (line[1], line[3])] + [y for track in targets.values() for _, y in track]
        self.x0, self.y0 = min(xs) - MARGIN, min(ys) - MARGIN
        self.width = int((max(xs) + MARGIN - self.x0) / CELL) + 1
        self.height = int((max(ys) + MARGIN - self.y0) / CELL) + 1
        self.blocked = bytearray(self.width * self.height)
        for line in solid:
            x0, y0, x1, y1 = line[:4]
            if wall_aware:
                # Supercover: every cell touched by the segment. Sampling can
                # miss a short diagonal sliver and let a grid edge cross it.
                for j in range(math.floor((min(y0, y1) - self.y0) / CELL) - 1,
                               math.floor((max(y0, y1) - self.y0) / CELL) + 1):
                    for i in range(math.floor((min(x0, x1) - self.x0) / CELL) - 1,
                                   math.floor((max(x0, x1) - self.x0) / CELL) + 1):
                        left, bottom = self.x0 + i * CELL, self.y0 + j * CELL
                        if (0 <= i < self.width and 0 <= j < self.height and
                                intersects_box(line, left, bottom, left + CELL, bottom + CELL)):
                            self.blocked[j * self.width + i] = 1
                continue
            steps = max(1, int(math.hypot(x1 - x0, y1 - y0) / (CELL / 4)))
            for i in range(steps + 1):
                cell = self.cell(x0 + (x1 - x0) * i / steps, y0 + (y1 - y0) * i / steps)
                if cell is not None:
                    self.blocked[cell] = 1
        self.distances = {slot: self._dijkstra(track) for slot, track in targets.items()}
        if wall_aware:
            diagonal = CELL * math.hypot(self.width, self.height) * UPWARD
            self.unresolved = {slot: max((d for d in distances if math.isfinite(d)), default=0) + diagonal
                               for slot, distances in self.distances.items()}
            # Exact positions: rounding coordinates can alias opposite sides of
            # a wall. Bounded, per-field and target-independent for moving stages.
            self.connections = lru_cache(maxsize=8192)(self._connections)

    def cell(self, x, y):
        convert = math.floor if self.wall_aware else int
        i, j = convert((x - self.x0) / CELL), convert((y - self.y0) / CELL)
        if 0 <= i < self.width and 0 <= j < self.height:
            return j * self.width + i
        return None

    def centre(self, cell):
        return (self.x0 + (cell % self.width + .5) * CELL,
                self.y0 + (cell // self.width + .5) * CELL)

    def visible(self, x, y, xx, yy, departure=False):
        """Straight connector avoids solids, including endpoint touches.

        A query exactly on a surface may depart into its outward half-plane.
        Native collision vertices are oriented with the free-side normal
        (-dy, dx); this also handles slopes and contacts at shared corners.
        Target seeding does not get this departure exception.
        """
        rx, ry = xx - x, yy - y
        for a, b, c, d, *_ in self.solid:
            if max(x, xx) < min(a, c) or min(x, xx) > max(a, c) or max(y, yy) < min(b, d) or min(y, yy) > max(b, d):
                continue
            sx, sy = c - a, d - b
            length = math.hypot(sx, sy)
            cross = sx * (y - b) - sy * (x - a)
            on_start = (abs(cross) <= EPSILON * max(1, length) and
                        min(a, c) - EPSILON <= x <= max(a, c) + EPSILON and
                        min(b, d) - EPSILON <= y <= max(b, d) + EPSILON)
            if departure and on_start and sx * ry - sy * rx > EPSILON * max(1, length):
                continue
            denominator = rx * sy - ry * sx
            if abs(denominator) <= EPSILON:
                # Parallel, collinear segments overlap (bounding boxes above).
                if abs(cross) <= EPSILON * max(1, length):
                    return False
                continue
            t = ((a - x) * sy - (b - y) * sx) / denominator
            u = ((a - x) * ry - (b - y) * rx) / denominator
            if -EPSILON <= t <= 1 + EPSILON and -EPSILON <= u <= 1 + EPSILON:
                return False
        return True

    def _connections(self, x, y):
        cell = self.cell(x, y)
        if cell is None:
            return ()
        if not self.blocked[cell]:
            candidates = (cell,)
        else:
            i, j = cell % self.width, cell // self.width
            candidates = (nj * self.width + ni
                          for nj in range(max(0, j - 3), min(self.height, j + 4))
                          for ni in range(max(0, i - 3), min(self.width, i + 4)))
        result = []
        for candidate in candidates:
            if self.blocked[candidate]:
                continue
            xx, yy = self.centre(candidate)
            if math.hypot(xx - x, yy - y) > 3 * CELL or not self.visible(x, y, xx, yy, departure=True):
                continue
            result.append((candidate, math.hypot(xx - x, (yy - y) * (UPWARD if yy > y else 1))))
        return tuple(result)

    def _dijkstra(self, track):
        width, height, blocked = self.width, self.height, self.blocked
        distance = [math.inf] * (width * height)
        queue = []
        radius = int(REACH / CELL) + 1
        for tx, ty in set(track):
            ci, cj = int((tx - self.x0) / CELL), int((ty - self.y0) / CELL)
            for j in range(cj - radius, cj + radius + 1):
                for i in range(ci - radius, ci + radius + 1):
                    if 0 <= i < width and 0 <= j < height and not blocked[j * width + i]:
                        xx, yy = self.centre(j * width + i)
                        d = (math.hypot(xx - tx, yy - ty) if self.wall_aware else
                             math.hypot((i - ci) * CELL, (j - cj) * CELL))
                        if (d <= REACH and distance[j * width + i] > 0 and
                                (not self.wall_aware or self.visible(xx, yy, tx, ty))):
                            distance[j * width + i] = 0.0
                            queue.append((0.0, j * width + i))
        heapq.heapify(queue)
        moves = [(di, dj) for di in (-1, 0, 1) for dj in (-1, 0, 1) if di or dj]
        while queue:
            d, cell = heapq.heappop(queue)
            if d > distance[cell]:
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
                climb = UPWARD if dj < 0 else 1.0
                step = CELL * math.hypot(di, dj * climb)
                if d + step < distance[neighbour]:
                    distance[neighbour] = d + step
                    heapq.heappush(queue, (d + step, neighbour))
        return distance

    def distance(self, slot, x, y):
        """Guidance distance. Legacy mode returns None for unresolved queries;
        wall-aware mode instead gives them a finite conservative penalty."""
        if self.wall_aware:
            distances = self.distances[slot]
            best = min((cost + distances[cell] for cell, cost in self.connections(x, y)), default=math.inf)
            if math.isfinite(best):
                return best
            # A finite, deliberately expensive unknown, not physical
            # unreachability. Never offer a cheap straight path through a wall.
            return self.unresolved[slot] + min(math.hypot(x - tx, y - ty) for tx, ty in self.targets[slot])
        # A standing fighter's position lies on its floor line, whose cell is
        # blocked; its body is above, so the cells just above stand in for it.
        for lift in (0, 1, 2, 3):
            cell = self.cell(x, y + lift * CELL)
            if cell is None:
                return None
            if not self.blocked[cell]:
                d = self.distances[slot][cell]
                return None if math.isinf(d) else d
        return None


class Guide:
    """Fields for the geometry along a neutral run: `samples` holds
    (first tick, field) pairs, a new field only where the lines changed."""

    def __init__(self, samples):
        self.samples = samples

    @classmethod
    def build(cls, snapshot, neutral, track, ticks, wall_aware=False):
        """From a snapshot: step it neutrally, sampling the lines, until `ticks`
        or the run ends (a search from a mid-route state may fall to its death
        under neutral input; the geometry seen until then still serves, since
        the stage animates on its own clock)."""
        targets = {slot: [tick_targets[slot] for tick_targets in track] for slot in track[0]}
        samples, previous, state = [], None, snapshot.state
        for tick in range(snapshot.tick, ticks, SAMPLE):
            if tick > snapshot.tick:
                if state['terminal']:
                    break
                state = snapshot.step((neutral,) * SAMPLE)
            lines = snapshot.geometry()
            if lines != previous:
                samples.append((tick, Field(lines, targets, wall_aware=wall_aware)))
                previous = lines
        return cls(samples)

    def distance(self, slot, x, y, tick):
        field = next((f for start, f in reversed(self.samples) if start <= tick), self.samples[0][1])
        return field.distance(slot, x, y)
