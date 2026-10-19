#!/usr/bin/env python3
"""Virtual stages: synthetic static collision geometry run by the real engine.

A general movement model has to learn geometry rather than one course, which
needs a training distribution of stages the 25 real courses cannot supply. A
virtual stage is a collision map (vertices and linked, flagged lines) with a
spawn point and ten target positions, serialized into the same `BTTSTG5`
geometry block `prepare_stage.py` writes for a real course, plus a `BTTVST1`
trailer naming the world positions the host course's semantic joints must take
(slot 0 the spawn, 199 to 208 the targets, optionally 148 to 152 camera and
blast zone). The pairing's course archive stays the host for everything else:
the model trees whose semantic joints are overridden, the Mato article, the
GroundParam camera and blast zones. Fighter physics, item physics and target
breaking are the original engine on the original data; only the geometry is
invented. Virtual stages are training data only: nothing run on one is
captured in Dolphin or registered as a floor.

Conventions, read from the real courses: `hi_flags` is the line kind (1 floor,
2 ceiling, 4 right wall, 8 left wall); `lo_flags` carries the material in its
low bits, 0x100 for a pass-through platform and 0x200 for a floor whose ends
can be grabbed. Lines run clockwise around the solid they bound (floors left to
right, right walls top to bottom, ceilings right to left, left walls bottom to
top), so a vertex shared by two lines links them (`prev_id0` at `v0`,
`next_id0` at `v1`); platforms stand alone. A virtual map has one static
collision joint whose ranges are the global ranges and whose bounds enclose
every vertex, bound to no model joint: the original `mpLib` load and refresh
treat an unbound joint as static geometry.

Static geometry only. Moving collision (joints bound to animated model
joints), hazards and moving targets are a medium-term requirement.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field, replace
import json
import math
from pathlib import Path
import random
import struct

from definitions import COURSES, setup_for
from prepare_assets import Archive

FLOOR, CEILING, RIGHT_WALL, LEFT_WALL = 1, 2, 4, 8
GROUPS = (FLOOR, CEILING, RIGHT_WALL, LEFT_WALL)   # MapLineGroup order; the fifth group (dynamic) stays empty
PLATFORM, LEDGE = 0x100, 0x200
MATERIAL_MASK = 0xFF
TRAILER = b'BTTVST1\0'
SPAWN_SLOT, TARGET_SLOTS, EXTRA_SLOTS = 0, tuple(range(199, 209)), (148, 149, 150, 151, 152)
MAX_VERTICES, MAX_LINES = 4096, 4096
BOUND_PAD = 8.0   # the real courses pad a joint's bounds by eight units around its vertices
TAN60 = 1.7320508368950045
# Descriptor flags that leave HSD_JObjMakeMatrix's translation alone: classical
# scaling (unit along the chains used here) and the render-only root bits.
JOBJ_CLASSICAL_SCALE = 1 << 3
JOBJ_ROOT_MASK = (1 << 28) | (1 << 29) | (1 << 30)
TRANSLATION_SAFE_FLAGS = JOBJ_CLASSICAL_SCALE | JOBJ_ROOT_MASK


@dataclass(frozen=True)
class Line:
    v0: int
    v1: int
    kind: int
    lo_flags: int = 0

    @property
    def platform(self):
        return bool(self.lo_flags & PLATFORM)


@dataclass
class Geometry:
    """A virtual map: vertices, lines, the spawn and ten target world positions,
    and optional overrides for the host's camera and blast-zone points."""
    vertices: list
    lines: list
    spawn: tuple
    targets: list
    semantic: dict = field(default_factory=dict)
    name: str = 'virtual'
    # Real courses carry zero-length lines the original load prunes
    # (mpPruneEmptyLines; Zelda's course); generated stages never need them.
    empty_lines_ok: bool = False

    def __post_init__(self):
        self.vertices = [(float(x), float(y)) for x, y in self.vertices]
        self.spawn = _point(self.spawn)
        self.targets = [_point(t) for t in self.targets]
        self.semantic = {int(k): _point(v) for k, v in self.semantic.items()}
        self.validate()

    def validate(self):
        if not 0 < len(self.vertices) <= MAX_VERTICES or not 0 < len(self.lines) <= MAX_LINES:
            raise ValueError('virtual stage geometry outside engine capacity')
        if len(self.targets) != 10:
            raise ValueError('a virtual stage places exactly ten targets')
        if any(slot not in EXTRA_SLOTS for slot in self.semantic):
            raise ValueError('virtual stage overrides only camera and blast-zone semantics')
        if not all(math.isfinite(c) for v in self.vertices for c in v):
            raise ValueError('nonfinite virtual vertex')
        for i, line in enumerate(self.lines):
            if line.kind not in GROUPS or line.lo_flags & ~(MATERIAL_MASK | PLATFORM | LEDGE):
                raise ValueError(f'unsupported virtual line flags on line {i}')
            if not (0 <= line.v0 < len(self.vertices) and 0 <= line.v1 < len(self.vertices)):
                raise ValueError(f'virtual line {i} references a missing vertex')
            (x0, y0), (x1, y1) = self.vertices[line.v0], self.vertices[line.v1]
            dx, dy = x1 - x0, y1 - y0
            if dx == 0 and dy == 0:
                if self.empty_lines_ok:
                    continue
                raise ValueError(f'virtual line {i} has zero length')
            # The kind a line's direction implies (mpJointUpdateDynamics'
            # classification); a mismatch means the solid lies on the wrong side.
            if line.kind == FLOOR and not (dx > 0 and abs(dy) < TAN60 * dx):
                raise ValueError(f'virtual floor {i} does not run left to right')
            if line.kind == CEILING and not (dx < 0 and abs(dy) < -TAN60 * dx):
                raise ValueError(f'virtual ceiling {i} does not run right to left')
            if line.kind == RIGHT_WALL and not dy < 0:
                raise ValueError(f'virtual right wall {i} does not run downward')
            if line.kind == LEFT_WALL and not dy > 0:
                raise ValueError(f'virtual left wall {i} does not run upward')
            if line.platform and line.kind != FLOOR:
                raise ValueError(f'virtual platform {i} is not a floor')
        outgoing, incoming = {}, {}
        for i, line in enumerate(self.lines):
            if line.platform:
                continue
            if line.v0 in outgoing or line.v1 in incoming:
                raise ValueError(f'virtual vertex shared by more than two lines at line {i}')
            outgoing[line.v0] = i
            incoming[line.v1] = i

    def ordered(self):
        """Lines in package order: grouped by kind, stable within a group, with
        the original index of each."""
        return [(i, line) for kind in GROUPS for i, line in enumerate(self.lines) if line.kind == kind]

    def ranges(self):
        starts, out = 0, []
        for kind in GROUPS:
            count = sum(line.kind == kind for line in self.lines)
            out.append((starts, count))
            starts += count
        out.append((0, 0))
        return out

    def records(self):
        """The MapLine records (v0, v1, prev0, next0, prev1, next1, hi, lo) in
        package order, linked through shared vertices."""
        order = self.ordered()
        position = {original: new for new, (original, _) in enumerate(order)}
        outgoing = {line.v0: position[i] for i, line in enumerate(self.lines) if not line.platform}
        incoming = {line.v1: position[i] for i, line in enumerate(self.lines) if not line.platform}
        rows = []
        for _, line in order:
            prev0 = next0 = -1
            if not line.platform:
                prev0, next0 = incoming.get(line.v0, -1), outgoing.get(line.v1, -1)
            rows.append((line.v0, line.v1, prev0, next0, -1, -1, line.kind, line.lo_flags))
        return rows

    def bounds(self):
        xs, ys = [v[0] for v in self.vertices], [v[1] for v in self.vertices]
        return min(xs) - BOUND_PAD, min(ys) - BOUND_PAD, max(xs) + BOUND_PAD, max(ys) + BOUND_PAD

    def counts(self):
        return len(self.vertices), len(self.lines), 1

    def floor_flags(self):
        return [line.lo_flags for line in self.lines if line.kind == FLOOR]

    def geometry_block(self, host_semantic):
        """Everything after the BTTSTG5 tag: counts, spawn, the five camera and
        blast-zone points (the host's unless overridden), global ranges,
        vertices, lines and the one joint."""
        ranges = self.ranges()
        out = bytearray(struct.pack('<III3f', *self.counts(), *self.spawn))
        for slot in EXTRA_SLOTS:
            out += struct.pack('<3f', *self.semantic.get(slot, host_semantic[slot]))
        out += struct.pack('<10h', *(v for r in ranges for v in r))
        for x, y in self.vertices:
            out += struct.pack('<2f', x, y)
        for row in self.records():
            out += struct.pack('<2H4h2H', *row)
        out += struct.pack('<10h4f2h', *(v for r in ranges for v in r), *self.bounds(), 0, len(self.vertices))
        return bytes(out)

    def trailer(self):
        entries = [(SPAWN_SLOT, self.spawn)] + list(zip(TARGET_SLOTS, self.targets)) + sorted(self.semantic.items())
        out = bytearray(TRAILER + struct.pack('<I', len(entries)))
        for slot, point in entries:
            out += struct.pack('<I3f', slot, *point)
        return bytes(out)

    def expected_lines(self):
        """What the route server's geometry command should report once loaded:
        (x0, y0, x1, y1, kind, platform, enabled) per line in package order."""
        return [(*self.vertices[line.v0], *self.vertices[line.v1], line.kind, int(line.platform), 1)
                for _, line in self.ordered()]

    def floors(self):
        """Floor segments ((x0, y0), (x1, y1), platform) in package order."""
        return [(self.vertices[line.v0], self.vertices[line.v1], line.platform)
                for _, line in self.ordered() if line.kind == FLOOR]

    def describe(self):
        return {'name': self.name, 'vertices': len(self.vertices), 'lines': len(self.lines),
                'spawn': list(self.spawn), 'targets': [list(t) for t in self.targets],
                'semantic_overrides': {str(k): list(v) for k, v in self.semantic.items()}}

    def to_json(self):
        return {'name': self.name, 'vertices': [list(v) for v in self.vertices],
                'lines': [[l.v0, l.v1, l.kind, l.lo_flags] for l in self.lines],
                'spawn': list(self.spawn), 'targets': [list(t) for t in self.targets],
                'semantic': {str(k): list(v) for k, v in self.semantic.items()},
                'empty_lines_ok': self.empty_lines_ok}

    @classmethod
    def from_json(cls, data):
        return cls(data['vertices'], [Line(*row) for row in data['lines']], data['spawn'], data['targets'],
                   {int(k): v for k, v in data.get('semantic', {}).items()}, data.get('name', 'virtual'),
                   data.get('empty_lines_ok', False))


def _point(value):
    x, y, *z = value
    point = (float(x), float(y), float(z[0]) if z else 0.0)
    if not all(math.isfinite(c) for c in point):
        raise ValueError('nonfinite virtual stage point')
    return point


# ---------------------------------------------------------------------------
# Real courses as virtual stages (the round trip)

def host_semantics(archive):
    """World position of every semantic joint of a course archive, by slot,
    with the ancestor-identity reasoning prepare_stage.py applies: a joint's
    world origin is the sum of its chain's translations only when every
    ancestor has identity rotation and unit scale."""
    map_head = archive.public('map_head')
    mappings, mapping_count, objects, _ = archive.read(map_head, 'IiIi')
    roots = [archive.pointer(objects + 52 * i) for i in range(3)]
    out = {}
    for m in range(mapping_count):
        slot = mappings + 12 * m
        root, pairs = archive.pointer(slot), archive.pointer(slot + 4)
        count, = archive.read(slot + 8, 'i')
        rows = []

        def visit(offset, parent):
            if not offset:
                return
            if len(rows) >= 256 or any(row[0] == offset for row in rows):
                raise ValueError('cyclic or excessive stage joint tree')
            index = len(rows)
            class_name, flags = archive.read(offset, 'II')
            child = archive.pointer(offset + 8) if offset + 8 in archive.relocations else 0
            sibling = archive.pointer(offset + 12) if offset + 12 in archive.relocations else 0
            srt = archive.read(offset + 20, '9f')
            if class_name or not all(math.isfinite(v) for v in srt):
                raise ValueError('unsupported stage joint descriptor')
            rows.append((offset, parent, flags, srt))
            visit(child, index)
            visit(sibling, parent)
        visit(root, None)
        for j in range(count):
            index, semantic = archive.read(pairs + 4 * j, '2h')
            position, cursor = [0.0, 0.0, 0.0], index
            while cursor is not None:
                _, parent, flags, srt = rows[cursor]
                own = cursor == index
                if flags & ~TRANSLATION_SAFE_FLAGS or (
                        not own and (srt[:3] != (0.0, 0.0, 0.0) or srt[3:6] != (1.0, 1.0, 1.0))):
                    raise ValueError('stage semantic joint needs nonidentity world transform')
                position = [a + b for a, b in zip(position, srt[6:9])]
                cursor = parent
            if semantic in out:
                raise ValueError(f'duplicate stage semantic slot {semantic}')
            out[semantic] = (roots.index(root), index, tuple(position))
    return out


def from_course(root, course):
    """A real course's own collision map, spawn and target positions as a
    virtual stage, in the archive's own vertex and line order. Its package must
    load as the course does: only the collision joint partition differs (one
    joint instead of the course's), so a course whose joints move with model
    joints is not equivalent and raises."""
    definition = COURSES[course]
    archive = Archive((root / definition.archive).read_bytes())
    map_head = archive.public('map_head')
    _, _, objects, _ = archive.read(map_head, 'IiIi')
    for i in range(3):
        if archive.read(objects + 52 * i + 36, 'i')[0]:
            raise ValueError(f'{course} binds collision joints to model joints; not static')
    collision = archive.public('coll_data')
    vertices = archive.pointer(collision)
    vertex_count, = archive.read(collision + 4, 'i')
    lines = archive.pointer(collision + 8)
    line_count, = archive.read(collision + 12, 'i')
    points = [archive.read(vertices + 8 * i, '2f') for i in range(vertex_count)]
    rows = [archive.read(lines + 16 * i, '2H4h2H') for i in range(line_count)]
    semantics = host_semantics(archive)
    geometry = Geometry(points, [Line(r[0], r[1], r[6], r[7]) for r in rows],
                        semantics[SPAWN_SLOT][2], [semantics[s][2] for s in TARGET_SLOTS], name=course,
                        empty_lines_ok=True)
    if geometry.records() != rows:
        raise ValueError(f'{course} line links or order are not the shared-vertex convention')
    return geometry


# ---------------------------------------------------------------------------
# Generation

@dataclass(frozen=True)
class Params:
    """Scales from the real courses: spans of 220 to 340 units, floating blocks
    20 to 80 wide and 10 to 40 tall, pits 25 to 50 wide and 40 to 90 deep,
    platforms 20 to 50 wide; everything inside the host's blast zone (Fox's
    course: x in [-215, 220], y in [-224, 220])."""
    width: tuple = (220.0, 300.0)
    height: tuple = (200.0, 280.0)
    blocks: tuple = (3, 8)
    platforms: tuple = (0, 4)
    pits: tuple = (0, 2)
    ledge_probability: float = 0.3
    clearance: float = 28.0        # free space kept between solids: a fighter fits through
    target_height: tuple = (8.0, 45.0)
    easy: bool = False


EASY = Params(width=(200.0, 240.0), height=(120.0, 160.0), blocks=(0, 0), platforms=(1, 2), pits=(0, 0),
              ledge_probability=0.0, target_height=(8.0, 25.0), easy=True)


def generate(rng, params=Params(), name=None):
    """A random plausible static course: a ground surface with pits, floating
    solid blocks, pass-through platforms, ten targets above surfaces and a
    spawn above the ground. Deterministic for the rng's state."""
    rng = random.Random(rng) if not isinstance(rng, random.Random) else rng
    width = _unit(rng.uniform(*params.width))
    height = _unit(rng.uniform(*params.height))
    half_w, bottom, top = width / 2, -height / 2, height / 2
    ground_y = _unit(bottom + 30)
    builder = _Builder(rng, params)
    # The ground: one clockwise loop of floors and pit walls around a solid
    # slab, closed by its right end wall, its underside and its left end wall.
    pit_count = rng.randint(*params.pits)
    cuts = []
    cursor = -half_w + 40
    for _ in range(pit_count):
        pit_w = _unit(rng.uniform(25, 50))
        start = _unit(rng.uniform(cursor, max(cursor, half_w - 40 - pit_w)))
        if start + pit_w > half_w - 40:
            break
        cuts.append((start, start + pit_w, _unit(rng.uniform(40, 90))))
        cursor = start + pit_w + 40
    slab_bottom = ground_y - 20 - max([c[2] for c in cuts], default=0)
    surface = [(-half_w, ground_y)]
    for start, end, depth in cuts:
        surface += [(start, ground_y), (start, ground_y - depth), (end, ground_y - depth), (end, ground_y)]
    surface.append((half_w, ground_y))
    loop = surface + [(half_w, slab_bottom), (-half_w, slab_bottom)]
    builder.loop(loop, ledge=False)
    builder.solids.append((-half_w, slab_bottom, half_w, ground_y))
    for start, end, depth in cuts:
        builder.holes.append((start, ground_y - depth, end, ground_y))
    ground_floors = [((a, ground_y), (b, ground_y)) for a, b in
                     zip([-half_w] + [c[1] for c in cuts], [c[0] for c in cuts] + [half_w])]
    # Floating blocks.
    for _ in range(rng.randint(*params.blocks)):
        for _attempt in range(40):
            w, h = _unit(rng.uniform(20, 80)), _unit(rng.uniform(10, 40))
            x = _unit(rng.uniform(-half_w + 10, half_w - 10 - w))
            y = _unit(rng.uniform(ground_y + params.clearance, top - 30 - h))
            if builder.free(x, y, x + w, y + h):
                builder.block(x, y, x + w, y + h, ledge=rng.random() < params.ledge_probability)
                break
    # Pass-through platforms.
    for _ in range(rng.randint(*params.platforms)):
        for _attempt in range(40):
            w = _unit(rng.uniform(20, 50))
            x = _unit(rng.uniform(-half_w + 10, half_w - 10 - w))
            y = _unit(rng.uniform(ground_y + params.clearance, top - 30))
            if builder.free(x, y - 2, x + w, y + 2):
                builder.platform(x, y, x + w)
                break
    # Spawn above the widest ground segment, as the real courses place it a few
    # units above a floor.
    (ax, ay), (bx, _) = max(ground_floors, key=lambda f: f[1][0] - f[0][0])
    spawn = (_unit(rng.uniform(ax + 15, bx - 15)), ay + 15.0, 0.0)
    # Targets above surfaces, apart from each other and outside every solid.
    targets = []
    surfaces = ground_floors + builder.surfaces
    if params.easy:
        surfaces = [f for f in ground_floors if f[0][0] <= spawn[0] <= f[1][0]]
    for _attempt in range(4000):
        if len(targets) == 10:
            break
        (ax, ay), (bx, _) = rng.choice(surfaces)
        x = _unit(rng.uniform(ax + 5, bx - 5))
        y = _unit(ay + rng.uniform(*params.target_height))
        if params.easy and abs(x - spawn[0]) > 60:
            continue
        if y > top - 10 or not builder.free(x - 6, y - 6, x + 6, y + 6, margin=0):
            continue
        if any(math.hypot(x - tx, y - ty) < 15 for tx, ty, _ in targets):
            continue
        targets.append((x, y, 0.0))
    if len(targets) != 10:
        raise ValueError('could not place ten targets; loosen the parameters')
    return Geometry(builder.vertices, builder.lines, spawn, targets,
                    name=name or f'generated-{width:g}x{height:g}')


def _unit(value):
    """Real courses use coordinates at a quarter-unit grain."""
    return round(value * 4) / 4


class _Builder:
    def __init__(self, rng, params):
        self.rng, self.params = rng, params
        self.vertices, self.lines, self.solids, self.holes, self.surfaces = [], [], [], [], []

    def vertex(self, x, y):
        self.vertices.append((x, y))
        return len(self.vertices) - 1

    def free(self, x0, y0, x1, y1, margin=None):
        margin = self.params.clearance if margin is None else margin
        for sx0, sy0, sx1, sy1 in self.solids:
            if x0 - margin < sx1 and x1 + margin > sx0 and y0 - margin < sy1 and y1 + margin > sy0:
                # The ground slab is solid except inside its pits.
                if not any(hx0 <= x0 and x1 <= hx1 and hy0 <= y0 and y1 <= hy1
                           for hx0, hy0, hx1, hy1 in self.holes):
                    return False
        return True

    def loop(self, points, ledge):
        """A clockwise polygon around a solid: each edge's kind follows its
        direction."""
        ids = [self.vertex(x, y) for x, y in points]
        for i in range(len(points)):
            a, b = ids[i], ids[(i + 1) % len(points)]
            (x0, y0), (x1, y1) = points[i], points[(i + 1) % len(points)]
            if y0 == y1:
                kind = FLOOR if x1 > x0 else CEILING
            else:
                kind = RIGHT_WALL if y1 < y0 else LEFT_WALL
            self.lines.append(Line(a, b, kind, LEDGE if (ledge and kind == FLOOR) else 0))
            if kind == FLOOR:
                self.surfaces.append(((x0, y0), (x1, y1)))

    def block(self, x0, y0, x1, y1, ledge):
        self.loop([(x0, y1), (x1, y1), (x1, y0), (x0, y0)], ledge)
        self.solids.append((x0, y0, x1, y1))

    def platform(self, x0, y, x1):
        a, b = self.vertex(x0, y), self.vertex(x1, y)
        self.lines.append(Line(a, b, FLOOR, PLATFORM))
        self.surfaces.append(((x0, y), (x1, y)))
        self.solids.append((x0, y - 1, x1, y + 1))


# ---------------------------------------------------------------------------
# Running one

def open_session(executable, asset_root, origin, geometry, seed=None):
    """A RouteSession whose runs play on `geometry` with the origin's pairing as
    host; its runs are native-only training data."""
    import route as R
    return R.RouteSession(executable, asset_root, origin, seed=seed, virtual_stage=geometry)


MATO = 209   # It_Kind_Mato, the target item kind the server's item report names


def live_report(server):
    """The loaded map and target items as the live server sees them."""
    lines = server.geometry()
    targets = [item for item in server.items() if item[0] == MATO]
    return {'tick': server.tick, 'position': server.state['position'], 'lines': lines,
            'targets': sorted((item[2], item[3]) for item in targets)}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--fighter', default='fox', help='the origin pairing (its course hosts the stage)')
    source = parser.add_mutually_exclusive_group()
    source.add_argument('--seed', type=int, help='generate a stage from this seed')
    source.add_argument('--course', help='a real course as a virtual stage (round trip)')
    source.add_argument('--stage', type=Path, help='a stage JSON written by --write')
    parser.add_argument('--easy', action='store_true', help='generate with the easy parameters')
    parser.add_argument('--write', type=Path, help='write the stage as JSON')
    parser.add_argument('--ticks', type=int, default=0, help='neutral ticks to step before reporting')
    args = parser.parse_args()
    import route as R
    origin = R.origin_for(setup_for(args.fighter))
    if args.course:
        geometry = from_course(args.asset_root, args.course)
    elif args.stage:
        geometry = Geometry.from_json(json.loads(args.stage.read_text()))
    else:
        geometry = generate(random.Random(args.seed or 0), EASY if args.easy else Params())
    if args.write:
        args.write.write_text(json.dumps(geometry.to_json(), indent=1) + '\n')
    with open_session(args.executable, args.asset_root, origin, geometry) as session, R.RouteServer(session) as server:
        if args.ticks:
            server.step((origin.neutral(),) * args.ticks)
        report = live_report(server)
    report['expected_lines'] = geometry.expected_lines()
    report['spec_targets'] = sorted((t[0], t[1]) for t in geometry.targets)
    report['spec_spawn'] = list(geometry.spawn)
    report['stage'] = geometry.describe()
    print(json.dumps(report))


if __name__ == '__main__':
    main()
