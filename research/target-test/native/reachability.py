#!/usr/bin/env python3
"""An optimistic reachability fill for a virtual stage: which targets a Fox
could plausibly break, from the geometry alone, in a fraction of a second.

The fill walks a grid of free-space cells from the spawn. A cell over a floor
or platform restores the rise budget (full hop, double jump and up-special:
146 units for Fox). Rising spends it, a horizontal step in the air spends a
share of a step (`glide`: an air drift, a side-special or an angled
up-special), and falling, with drift, is free. Touching a wall in the air
refunds a wall jump's rise when the wall is on the other side from the last
one, so a well climbs without limit, as Fox's chains do, while a lone wall
does not. Solid edges block every move; pass-through platforms block none.
Moving geometry is optimistic: moving and appearing platforms are floors at
every sampled phase and never block.

A target counts as breakable when a reached cell holds an attack within reach
of it (hitboxes pass through walls with their open-air reach, so a wall in the
way does not matter), or when a reached cell sees it level along a clear line
for the blaster (projectiles stop at walls).

The fill is necessary, not sufficient: it ignores timing, momentum, the
fighter's body and every hazard. A target it calls unreachable is very likely
unreachable for Fox; one it calls reachable may still be beyond any route.
`check` validates it against oracle runs: every target an oracle broke must
come out reachable.

    reachability.py STAGE.json [...]
    reachability.py --check SUITE_FOLDER [...]
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import heapq
import json
import math
from pathlib import Path

import virtual_stage as V


@dataclass(frozen=True)
class Envelope:
    """An optimistic movement envelope, in units (stage-elements.md section 2
    and the reach ladder of section 4: full hop 31, double jump 36, up-special
    79, wall jump 21 up)."""
    rise: float = 146.0
    wall_rise: float = 21.0
    glide: float = 0.75          # rise spent per unit of level air travel
    reach: float = 20.0          # attack reach from the body's centre to a target's centre (6.6 hurt sphere included)
    blaster: float = 200.0       # level range of a projectile
    blaster_band: float = 6.0    # height difference a level shot tolerates


FOX = Envelope()
CELL = 4.0
TARGET_RADIUS = 6.6              # the target's hurt sphere (stage_view.py: MATO_HURT_RADIUS)


def _crosses(a, b, c, d):
    """Whether segments ab and cd touch (endpoints included, so a move
    through a vertex counts as blocked)."""
    def orient(p, q, r):
        v = (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
        return 0 if abs(v) < 1e-9 else (1 if v > 0 else -1)

    def on(p, q, r):
        return min(p[0], r[0]) - 1e-9 <= q[0] <= max(p[0], r[0]) + 1e-9 and \
            min(p[1], r[1]) - 1e-9 <= q[1] <= max(p[1], r[1]) + 1e-9
    o1, o2, o3, o4 = orient(a, b, c), orient(a, b, d), orient(c, d, a), orient(c, d, b)
    if o1 != o2 and o3 != o4:
        return True
    return (o1 == 0 and on(a, c, b)) or (o2 == 0 and on(a, d, b)) or \
        (o3 == 0 and on(c, a, d)) or (o4 == 0 and on(c, b, d))


class _Grid:
    def __init__(self, left, bottom, right, top, cell):
        self.x0, self.y0, self.cell = left, bottom, cell
        self.w, self.h = int((right - left) / cell), int((top - bottom) / cell)

    def centre(self, i, j):
        return (self.x0 + (i + 0.5) * self.cell, self.y0 + (j + 0.5) * self.cell)

    def index(self, x, y):
        return int((x - self.x0) // self.cell), int((y - self.y0) // self.cell)

    def bucket(self, segments):
        """Segments by the cells their bounding boxes touch, a cell's margin wide."""
        out = {}
        for n, ((ax, ay), (bx, by)) in enumerate(segments):
            i0, j0 = self.index(min(ax, bx), min(ay, by))
            i1, j1 = self.index(max(ax, bx), max(ay, by))
            for i in range(i0 - 1, i1 + 2):
                for j in range(j0 - 1, j1 + 2):
                    out.setdefault((i, j), []).append(n)
        return out


def _frame(geometry, frame):
    """The blast zone (left, bottom, right, top): the stage's own corners when
    it carries them (generated stages, jitters), else the course frame given,
    else the geometry's bounds with a margin."""
    semantic = dict(frame or {})
    semantic.update(geometry.semantic)
    if 151 in semantic and 152 in semantic:
        (left, top, _), (right, bottom, _) = semantic[151], semantic[152]
        return left, bottom, right, top
    xs = [v[0] for v in geometry.vertices] + [geometry.spawn[0]]
    ys = [v[1] for v in geometry.vertices] + [geometry.spawn[1]]
    return min(xs) - 80, min(ys) - 80, max(xs) + 80, max(ys) + 80


def _phases(geometry, samples=8):
    if not geometry.bindings and not any(geometry.animated(geometry.pairs[s]) for s in V.TARGET_SLOTS):
        return [0.0]
    return [geometry.end_frame * k / samples for k in range(samples)]


def analyse(geometry, envelope=FOX, cell=CELL, frame=None):
    """The fill and each target's verdict: {'cell', 'origin', 'reachable'
    (cell indices), 'targets' [{index, reachable, how}]}, `how` being 'attack'
    (a clear reach), 'through-wall' (a hitbox through a solid), 'blaster' or
    None."""
    ordered = [line for _, line in geometry.ordered()]
    blockers, floors = [], []
    for phase in _phases(geometry):
        for row, line in zip(geometry.expected_lines(phase), ordered):
            x0, y0, x1, y1, kind, platform, enabled = row
            moving = line.joint in geometry.bindings
            if not enabled or (moving and phase) and kind != V.FLOOR:
                continue
            segment = ((x0, y0), (x1, y1))
            if kind == V.FLOOR and (phase == 0 or moving):
                floors.append(segment)
            if not moving and not platform and phase == 0:
                blockers.append(segment)
    grid = _Grid(*_frame(geometry, frame), cell)
    block_at, floor_at = grid.bucket(blockers), grid.bucket(floors)

    def blocked(a, b, cells):
        seen = set()
        for c in cells:
            for n in block_at.get(c, ()):
                if n not in seen:
                    seen.add(n)
                    if _crosses(a, b, *blockers[n]):
                        return True
        return False

    grounded_memo = {}

    def grounded(i, j):
        if (i, j) not in grounded_memo:
            x, y = grid.centre(i, j)
            grounded_memo[(i, j)] = any(_crosses((x, y), (x, y - cell), *floors[n]) for n in floor_at.get((i, j), ()))
        return grounded_memo[(i, j)]

    # A real course's spawn sits on its floor and may sit just under a
    # ceiling, so its own cell's centre can lie in a solid: start from the
    # nearest cell whose centre the spawn sees.
    spawn = (geometry.spawn[0], geometry.spawn[1] + 0.5)
    home = grid.index(*spawn)
    candidates = [home, (home[0], home[1] + 1), (home[0], home[1] - 1), (home[0] - 1, home[1]), (home[0] + 1, home[1])]
    start = next((c for c in candidates if not blocked(spawn, grid.centre(*c), (home, c))), home)
    best = {}
    heap = [(-envelope.rise, start[0], start[1], 0)]
    reached = set()
    while heap:
        negative, i, j, side = heapq.heappop(heap)
        budget = -negative
        if best.get((i, j, side), -1) >= budget:
            continue
        best[(i, j, side)] = budget
        reached.add((i, j))
        here = grid.centre(i, j)
        on_floor = grounded(i, j)
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                if not di and not dj:
                    continue
                ni, nj = i + di, j + dj
                if not (0 <= ni < grid.w and 0 <= nj < grid.h):
                    continue
                there = grid.centre(ni, nj)
                if blocked(here, there, ((i, j), (ni, nj))):
                    if dj == 0 and not on_floor and di != side:
                        # A wall jump off the wall on the other side.
                        refund = min(envelope.rise, budget + envelope.wall_rise)
                        if best.get((i, j, di), -1) < refund:
                            heapq.heappush(heap, (-refund, i, j, di))
                    continue
                cost = 0.0
                if dj > 0:
                    cost = cell * (1 + envelope.glide * abs(di))
                elif dj == 0 and not on_floor:
                    cost = envelope.glide * cell
                left = budget - cost
                if left < 0:
                    continue
                nside = side
                if grounded(ni, nj):
                    left, nside = envelope.rise, 0
                if best.get((ni, nj, nside), -1) < left:
                    heapq.heappush(heap, (-left, ni, nj, nside))

    verdicts = []
    phases = _phases(geometry)
    for k in range(10):
        how = None
        for phase in phases:
            tx, ty = geometry.target_positions(phase)[k]
            ti, tj = grid.index(tx, ty)
            span = int(envelope.reach / cell) + 1
            for i in range(ti - span, ti + span + 1):
                for j in range(tj - span, tj + span + 1):
                    if (i, j) not in reached:
                        continue
                    c = grid.centre(i, j)
                    if math.hypot(c[0] - tx, c[1] - ty) <= envelope.reach:
                        clear = not blocked(c, (tx, ty), _cells_along(grid, c, (tx, ty)))
                        how = 'attack' if clear else (how or 'through-wall')
                        if clear:
                            break
                if how == 'attack':
                    break
            if how is None:
                how = _blaster(grid, reached, (tx, ty), envelope, blocked)
            if how == 'attack':
                break
        verdicts.append({'index': k, 'reachable': how is not None, 'how': how})
    return {'cell': cell, 'origin': [grid.x0, grid.y0], 'reachable': sorted([list(c) for c in reached]),
            'targets': verdicts}


def _cells_along(grid, a, b):
    """The cells a segment passes near, for the blocker lookup."""
    steps = max(1, int(math.hypot(b[0] - a[0], b[1] - a[1]) / (grid.cell / 2)))
    return {grid.index(a[0] + (b[0] - a[0]) * t / steps, a[1] + (b[1] - a[1]) * t / steps) for t in range(steps + 1)}


def _blaster(grid, reached, target, envelope, blocked):
    tx, ty = target
    ti, tj = grid.index(tx, ty)
    band = int(envelope.blaster_band / grid.cell) + 1
    span = int(envelope.blaster / grid.cell)
    for direction in (-1, 1):
        for j in range(tj - band, tj + band + 1):
            for step in range(1, span + 1):
                i = ti + direction * step
                if (i, j) in reached:
                    c = grid.centre(i, j)
                    if abs(c[1] - ty) <= envelope.blaster_band and \
                            not blocked((c[0], ty), (tx, ty), _cells_along(grid, (c[0], ty), (tx, ty))):
                        return 'blaster'
    return None


def check(folders):
    """Every target an oracle broke must be reachable by the fill; also how
    many targets no oracle broke the fill rules out."""
    rows, violations = [], []
    for folder in folders:
        for labels_path in sorted(Path(folder).glob('*/labels.json'), key=lambda p: p.parent.name):
            labels = json.loads(labels_path.read_text())
            if 'generator_failure' in labels:
                continue
            stage = V.Geometry.from_json(json.loads((labels_path.parent / 'stage.json').read_text()))
            broken = set()
            for run in labels['oracle']:
                broken |= {int(k) for k in run.get('earliest_breaks', {})}
            result = analyse(stage)
            verdict = {t['index']: t['reachable'] for t in result['targets']}
            bad = sorted(k for k in broken if not verdict[k])
            if bad:
                violations.append({'stage': str(labels_path.parent), 'targets': bad})
            rows.append({'stage': str(labels_path.parent), 'broken': len(broken),
                         'unbroken': 10 - len(broken),
                         'unbroken_unreachable': sum(1 for k in range(10) if k not in broken and not verdict[k]),
                         'solvable': labels['solvable'], 'fill_all': all(verdict.values())})
    summary = {'stages': len(rows), 'violations': violations,
               'targets_broken': sum(r['broken'] for r in rows),
               'targets_unbroken': sum(r['unbroken'] for r in rows),
               'unbroken_ruled_out': sum(r['unbroken_unreachable'] for r in rows),
               'unknown_stages_ruled_out': sum(1 for r in rows if r['solvable'] != 'yes' and not r['fill_all']),
               'unknown_stages': sum(1 for r in rows if r['solvable'] != 'yes')}
    return summary, rows


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('paths', nargs='+', type=Path)
    parser.add_argument('--check', action='store_true', help='validate against stage-suite folders')
    args = parser.parse_args()
    if args.check:
        summary, _ = check(args.paths)
        print(json.dumps(summary, indent=1))
        return 1 if summary['violations'] else 0
    for path in args.paths:
        result = analyse(V.Geometry.from_json(json.loads(path.read_text())))
        print(json.dumps({'stage': str(path), 'cells': len(result['reachable']),
                          'targets': [t['how'] for t in result['targets']]}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
