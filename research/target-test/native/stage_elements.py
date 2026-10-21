#!/usr/bin/env python3
"""Stage elements: declarative pieces of virtual-stage geometry, and the layer
that turns a transformed piece into canonical stage geometry.

An element is data: knobs with ranges, solids written as unions of rectangles
(or explicit polygons where faces slope), pass-through platforms, and target
and spawn sockets, all in the element's local frame, with coordinates that are
numbers or arithmetic over knob names. Data rather than code, so the stage
viewer and the generator read the same specs, and an element is identical
however it is placed.

Placement is a transform (mirror in x, rotation by any angle, scale per axis)
and a translation. The engine has no notion of a rotated piece: it walks lines
whose kind follows their direction (floors and ceilings up to 60 degrees from
horizontal, walls beyond; `virtual_stage.line_kind`). So the translation layer
works on the element's outline, not its parts: rectangles merge into outlines
with the solid on each edge's right, the transform moves them, and every edge
takes the kind its new direction implies. A rotated alcove is then a valid
stage whose former floors may be walls. What does not survive rotation is
handled explicitly: a pass-through platform tilted past a floor's angle is dropped
(as a solid it would be a wall, turning a way through into a dead end), and
sockets are checked against the new geometry (a target must sit in free space,
a spawn over a floor).

Elements are catalogued with their rationale in
research/target-test/stage-elements.md; probe results that set their ranges
are in that document's section 2. Virtual stages are training data, never
evidence.

    stage_elements.py list
    stage_elements.py preview alcove --angle 90 --mirror --knob w=40 --write stage.json
"""
from __future__ import annotations

import argparse
import ast
from dataclasses import dataclass, field, replace
import json
import math
from pathlib import Path
import random

import virtual_stage as V


# -- specs -----------------------------------------------------------------

@dataclass(frozen=True)
class Knob:
    low: float
    high: float
    default: float
    unit: str = 'u'
    doc: str = ''

    def to_json(self):
        return {'low': self.low, 'high': self.high, 'default': self.default, 'unit': self.unit, 'doc': self.doc}


@dataclass(frozen=True)
class Rect:
    """A solid box; boxes of one element merge into outlines."""
    x0: object
    y0: object
    x1: object
    y1: object
    ledge: bool = False
    hazard: bool = False
    when: object = 1      # an expression: the box exists while it is positive


@dataclass(frozen=True)
class Poly:
    """A solid with sloped faces, listed clockwise (solid on each edge's right).
    Polygons do not merge with boxes or with each other."""
    points: tuple
    ledge: bool = False
    hazard: bool = False
    when: object = 1


@dataclass(frozen=True)
class Platform:
    x0: object
    x1: object
    y: object
    when: object = 1


@dataclass(frozen=True)
class Socket:
    """A target or spawn point the element offers. `role` says what reaching
    it trains (stage-elements.md)."""
    kind: str            # 'target' or 'spawn'
    x: object
    y: object
    role: str = ''
    when: object = 1
    margin: float = 6.0  # free space a target needs around it (a sealed cell's void is smaller)


@dataclass
class Element:
    name: str
    doc: str
    knobs: dict
    parts: tuple
    provenance: str = 'physics'

    def to_json(self):
        """The spec as data (expressions stay strings)."""
        def part(p):
            row = {'type': type(p).__name__}
            row.update({k: (list(v) if isinstance(v, tuple) else v) for k, v in p.__dict__.items()})
            return row
        return {'name': self.name, 'doc': self.doc, 'provenance': self.provenance,
                'knobs': {k: v.to_json() for k, v in self.knobs.items()}, 'parts': [part(p) for p in self.parts]}


# -- expressions -----------------------------------------------------------

_FUNCTIONS = {'min': min, 'max': max, 'abs': abs, 'tan': lambda d: math.tan(math.radians(d))}


def evaluate(value, knobs):
    """A coordinate: a number, or arithmetic over knob names (+ - * /, unary
    minus, min, max, abs, tan of degrees, comparisons)."""
    if isinstance(value, (int, float)):
        return float(value)

    def walk(node):
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id not in knobs:
                raise ValueError(f'unknown knob {node.id!r} in {value!r}')
            return float(knobs[node.id])
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -walk(node.operand)
        if isinstance(node, ast.BinOp) and type(node.op) in (ast.Add, ast.Sub, ast.Mult, ast.Div):
            a, b = walk(node.left), walk(node.right)
            return {ast.Add: a + b, ast.Sub: a - b, ast.Mult: a * b, ast.Div: a / b if b else math.inf}[type(node.op)]
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in (ast.Lt, ast.Gt, ast.LtE, ast.GtE):
            a, b = walk(node.left), walk(node.comparators[0])
            return float({ast.Lt: a < b, ast.Gt: a > b, ast.LtE: a <= b, ast.GtE: a >= b}[type(node.ops[0])])
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCTIONS and not node.keywords:
            return float(_FUNCTIONS[node.func.id](*[walk(a) for a in node.args]))
        raise ValueError(f'unsupported expression {value!r}')
    return walk(ast.parse(str(value), mode='eval'))


# -- outlines --------------------------------------------------------------

def merge(boxes):
    """Outlines of a union of boxes: loops with the solid on each edge's right
    (outer loops clockwise, holes counter-clockwise), collinear runs joined
    while their flags agree. Each edge carries (ledge, hazard) from the box
    whose face it is."""
    xs = sorted({b[0] for b in boxes} | {b[2] for b in boxes})
    ys = sorted({b[1] for b in boxes} | {b[3] for b in boxes})
    ix, iy = {x: i for i, x in enumerate(xs)}, {y: j for j, y in enumerate(ys)}
    owner = {}
    for n, (x0, y0, x1, y1, flags) in enumerate(boxes):
        for i in range(ix[x0], ix[x1]):
            for j in range(iy[y0], iy[y1]):
                old = owner.get((i, j))
                owner[(i, j)] = flags if old is None else (old[0] or flags[0], old[1] or flags[1])
    covered = owner.__contains__
    # Directed unit edges between grid points, solid on the right.
    edges = {}
    for (i, j), flags in owner.items():
        if not covered((i, j + 1)):
            edges.setdefault((i, j + 1), []).append(((i + 1, j + 1), flags))        # top: left to right
        if not covered((i, j - 1)):
            edges.setdefault((i + 1, j), []).append(((i, j), (False, flags[1])))   # bottom: right to left
        if not covered((i - 1, j)):
            edges.setdefault((i, j), []).append(((i, j + 1), (False, flags[1])))   # left side: upward
        if not covered((i + 1, j)):
            edges.setdefault((i + 1, j + 1), []).append(((i + 1, j), (False, flags[1])))  # right side: downward
    loops = []
    while edges:
        start = next(iter(edges))
        loop, at, heading = [], start, None
        while True:
            outs = edges[at]
            if len(outs) > 1 and heading is not None:
                # A pinch (boxes touching at a corner): keep the solid's
                # boundary by turning right first.
                def turn(o):
                    d = (o[0][0] - at[0], o[0][1] - at[1])
                    return (heading[0] * d[1] - heading[1] * d[0])
                outs.sort(key=turn)
            nxt, flags = outs.pop(0)
            if not outs:
                del edges[at]
            loop.append((at, flags))
            heading = (nxt[0] - at[0], nxt[1] - at[1])
            at = nxt
            if at == start:
                break
        points = [((xs[i], ys[j]), flags) for (i, j), flags in loop]
        loops.append(_simplify(points))
    return [l for l in loops if len(l) >= 3]


def _simplify(points):
    """Join collinear consecutive edges whose flags agree; drop zero-length ones."""
    changed = True
    while changed and len(points) > 3:
        changed = False
        n = len(points)
        for k in range(n):
            (a, fa), (b, fb), (c, _) = points[k - 1], points[k], points[(k + 1) % n]
            cross = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
            if (a == b) or (abs(cross) < 1e-9 and fa == fb and (b[0] - a[0]) * (c[0] - b[0]) + (b[1] - a[1]) * (c[1] - b[1]) > 0):
                points = points[:k] + points[k + 1:]
                changed = True
                break
    return points


# -- transforms ------------------------------------------------------------

@dataclass(frozen=True)
class Transform:
    """Mirror in x first, then scale per axis, then rotate counter-clockwise by
    `angle` degrees about the element's origin, then translate."""
    mirror: bool = False
    angle: float = 0.0
    scale: tuple = (1.0, 1.0)
    offset: tuple = (0.0, 0.0)

    def point(self, p):
        x, y = p
        if self.mirror:
            x = -x
        x, y = x * self.scale[0], y * self.scale[1]
        c, s = math.cos(math.radians(self.angle)), math.sin(math.radians(self.angle))
        return (x * c - y * s + self.offset[0], x * s + y * c + self.offset[1])

    def vector(self, v):
        x, y = self.point(v)
        return (x - self.offset[0], y - self.offset[1])


def _grain(v):
    return round(v * 4) / 4


@dataclass
class Instance:
    """A transformed element in world coordinates: solid loops (each edge with
    its flags), platforms, sockets, and what the transform changed."""
    loops: list
    platforms: list
    sockets: list
    notes: list = field(default_factory=list)

    def bounds(self):
        pts = [p for loop in self.loops for p, _ in loop] + [p for pl in self.platforms for p in pl]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return min(xs), min(ys), max(xs), max(ys)


def _local(element, knobs):
    """The element's outlines, platforms and sockets in its own frame, unrounded."""
    values = {k: v.default for k, v in element.knobs.items()}
    for k, v in (knobs or {}).items():
        if k not in element.knobs:
            raise ValueError(f'{element.name} has no knob {k!r}')
        values[k] = float(v)
    ev = lambda e: evaluate(e, values)
    boxes, polys, platforms, sockets = [], [], [], []
    for part in element.parts:
        if ev(part.when) <= 0:
            continue
        if isinstance(part, Rect):
            x0, y0, x1, y1 = ev(part.x0), ev(part.y0), ev(part.x1), ev(part.y1)
            if x1 - x0 > 1e-6 and y1 - y0 > 1e-6:
                boxes.append((x0, y0, x1, y1, (part.ledge, part.hazard)))
        elif isinstance(part, Poly):
            pts = [(ev(x), ev(y)) for x, y in part.points]
            polys.append([(p, (part.ledge, part.hazard)) for p in pts])
        elif isinstance(part, Platform):
            platforms.append(((ev(part.x0), ev(part.y)), (ev(part.x1), ev(part.y))))
        elif isinstance(part, Socket):
            sockets.append({'kind': part.kind, 'pos': (ev(part.x), ev(part.y)), 'role': part.role, 'margin': part.margin})
    return (merge(boxes) if boxes else []) + polys, platforms, sockets


def instantiate(element, knobs=None, transform=Transform()):
    """The element at these knob values and this transform."""
    loops, platforms, sockets = _local(element, knobs)
    notes = []
    out_loops = []
    for loop in loops:
        moved = [(transform.point(p), flags) for p, flags in loop]
        if transform.mirror:
            # Mirroring reverses a loop's turning; reversing its order puts the
            # solid back on each edge's right. An edge's flags travel with it.
            pts = [p for p, _ in moved]
            flags = [f for _, f in moved]
            n = len(pts)
            moved = [(pts[(n - k) % n], flags[(n - k - 1) % n]) for k in range(n)]
        out_loops.append([((_grain(x), _grain(y)), f) for (x, y), f in moved])
    out_platforms = []
    for a, b in platforms:
        a, b = transform.point(a), transform.point(b)
        if b[0] < a[0]:
            a, b = b, a
        a, b = (_grain(a[0]), _grain(a[1])), (_grain(b[0]), _grain(b[1]))
        if V.line_kind(a, b) == V.FLOOR:
            out_platforms.append((a, b))
        else:
            notes.append(f'platform {a}-{b} tilted past a floor: dropped')
    out_sockets = [dict(s, pos=transform.point(s['pos'])) for s in sockets]
    instance = Instance([_dedupe(l) for l in out_loops], out_platforms, out_sockets, notes)
    instance.loops = [l for l in instance.loops if len(l) >= 3]
    return instance


def _dedupe(loop):
    """Drop vertices the grain made coincide with their neighbour."""
    out = []
    for p, f in loop:
        if not out or out[-1][0] != p:
            out.append((p, f))
    if len(out) > 1 and out[0][0] == out[-1][0]:
        out.pop()
    return out


def inside(loops, point):
    """Whether a point lies inside the solid (even-odd over every loop)."""
    x, y = point
    hit = False
    for loop in loops:
        pts = [p for p, _ in loop]
        for (ax, ay), (bx, by) in zip(pts, pts[1:] + pts[:1]):
            if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
                hit = not hit
    return hit


def floor_below(instance, point, reach=30.0):
    """The height of the nearest floor or platform under a point within `reach`."""
    x, y = point
    best = None
    segments = [(a, b) for a, b in instance.platforms]
    for loop in instance.loops:
        pts = [p for p, _ in loop]
        segments += [(a, b) for a, b in zip(pts, pts[1:] + pts[:1]) if V.line_kind(a, b) == V.FLOOR]
    for (ax, ay), (bx, by) in segments:
        if ax <= x <= bx and bx > ax:
            fy = ay + (by - ay) * (x - ax) / (bx - ax)
            if fy <= y and y - fy <= reach and (best is None or fy > best):
                best = fy
    return best


def check_sockets(instance):
    """Sockets the transformed geometry still honours: a target in free space
    (its margin clear), a spawn over a floor within 30."""
    good = []
    for s in instance.sockets:
        x, y = s['pos']
        margin = s['margin']
        if s['kind'] == 'target':
            ok = not any(inside(instance.loops, (x + dx, y + dy)) for dx in (-margin, 0, margin) for dy in (-margin, 0, margin))
        else:
            ok = not inside(instance.loops, (x, y)) and floor_below(instance, (x, y)) is not None
        if ok:
            good.append(s)
        else:
            instance.notes.append(f"{s['kind']} socket at ({x:.1f}, {y:.1f}) invalid after the transform")
    return good


# -- canonical geometry ----------------------------------------------------

def add_to(builder, instance):
    """Write an instance's solids and platforms into a virtual_stage._Builder:
    every edge takes the kind its direction implies."""
    for loop in instance.loops:
        ids = [builder.vertex(x, y) for (x, y), _ in loop]
        for k, ((a, flags), (b, _)) in enumerate(zip(loop, loop[1:] + loop[:1])):
            kind = V.line_kind(a, b)
            ledge, hazard = flags
            builder.lines.append(V.Line(ids[k], ids[(k + 1) % len(loop)], kind,
                                        V.LEDGE if ledge and kind == V.FLOOR else 0, 0,
                                        builder.record(kind) if hazard else -1))
            if kind == V.FLOOR and not hazard:
                builder.surfaces.append((a, b))
        builder.shapes.append([p for p, _ in loop])
    for a, b in instance.platforms:
        builder.lines.append(V.Line(builder.vertex(*a), builder.vertex(*b), V.FLOOR, V.PLATFORM))
        builder.surfaces.append((a, b))
        builder.shapes.append([a, b, (b[0], b[1] - 1), (a[0], a[1] - 1)])


def centred(element, knobs, transform):
    """The transform with its offset moved so the element's bounds centre on
    the frame's origin, where a preview puts it."""
    x0, y0, x1, y1 = instantiate(element, knobs, transform).bounds()
    return Transform(transform.mirror, transform.angle, transform.scale,
                     (transform.offset[0] + _grain(-(x0 + x1) / 2), transform.offset[1] + _grain(-(y0 + y1) / 2)))


def outline(name, knobs=None, transform=Transform()):
    """The previewed element's solid edges, each with the kind it had in the
    element's own frame and the kind it takes once transformed, so a viewer
    can show which floors became walls."""
    element = ELEMENTS[name]
    placed = centred(element, knobs, transform)
    loops, _, _ = _local(element, knobs)
    edges = []
    for loop in loops:
        for (a, flags), (b, _) in zip(loop, loop[1:] + loop[:1]):
            ta, tb = placed.point(a), placed.point(b)
            if placed.mirror:
                ta, tb = tb, ta
            ta, tb = (_grain(ta[0]), _grain(ta[1])), (_grain(tb[0]), _grain(tb[1]))
            if ta != tb:
                edges.append({'local': [a, b], 'world': [ta, tb], 'kind_local': V.line_kind(a, b),
                              'kind': V.line_kind(ta, tb), 'ledge': flags[0], 'hazard': flags[1]})
    return {'edges': edges, 'notes': instantiate(element, knobs, placed).notes}


def preview(name, knobs=None, transform=Transform()):
    """A standalone valid stage holding one element at the frame's centre: its
    sockets' targets first, spare targets high and apart (their indices in
    `geometry.parked`, placeholders a viewer can dim), and its spawn socket (or
    a spawn ledge below the element)."""
    element = ELEMENTS[name]
    instance = instantiate(element, knobs, centred(element, knobs, transform))
    sockets = check_sockets(instance)
    builder = V._Builder(random.Random(0), V.Params())
    add_to(builder, instance)
    x0, y0, x1, y1 = instance.bounds()
    spawns = [s['pos'] for s in sockets if s['kind'] == 'spawn']
    if spawns:
        spawn = spawns[0]
        spawn = (spawn[0], floor_below(instance, spawn) + 8)
    else:
        ledge_y = _grain(max(y0 - 40, -200))
        builder.block(_grain(x0 - 10), ledge_y - 10, _grain(min(x0 + 60, x1)), ledge_y, ledge=False)
        spawn = (_grain(x0 + 10), ledge_y + 8)
    targets = []
    for s in sockets:
        p = s['pos']
        if s['kind'] != 'target':
            continue
        # Targets spawn grounded and push apart when close in x (generate()).
        if all(math.hypot(p[0] - t[0], p[1] - t[1]) >= 24 and abs(p[0] - t[0]) >= 8 for t in targets):
            targets.append(p)
        else:
            instance.notes.append(f'target socket at ({p[0]:.1f}, {p[1]:.1f}) too close to another target')
    placed = len(targets)
    spare = [(-200.0 + 24 * i, 205.0) for i in range(17)]
    for p in spare:
        if len(targets) == 10:
            break
        if all(math.hypot(p[0] - t[0], p[1] - t[1]) >= 24 and abs(p[0] - t[0]) >= 8 for t in targets) \
                and not inside(instance.loops, p):
            targets.append(p)
    geometry = builder.geometry((spawn[0], spawn[1], 0.0), [(x, y, 0.0) for x, y in targets[:10]], [],
                                f'element-{name}')
    geometry.notes = instance.notes
    geometry.parked = list(range(placed, 10))
    return geometry


# -- placement in generated stages ------------------------------------------

def draw_knobs(element, rng):
    """Knob values uniform over their ranges; flags are coin flips."""
    return {k: float(rng.random() < 0.5) if v.unit == 'flag' else round(rng.uniform(v.low, v.high), 2)
            for k, v in element.knobs.items()}


def draw_transform(rng, turns):
    """Mirrored half the time; upright, a quarter turn or any angle by the
    weights in `turns`."""
    upright, quarter, _ = turns
    pick = rng.random()
    if pick < upright:
        angle = 0.0
    elif pick < upright + quarter:
        angle = 90.0 * rng.randint(1, 3)
    else:
        angle = round(rng.uniform(0, 360), 1)
    return Transform(rng.random() < 0.5, angle)


def place(builder, rng, params, region):
    """Pieces for virtual_stage.generate inside `region` (x0, y0, x1, y1):
    none for an `element_free` share of stages, else up to
    `params.elements` of them, each a random element tried with random
    knobs and transforms at random spots clear of everything placed so far,
    kept only while one of its target sockets survives the transform. Each piece's draws come
    from its own stream, so a piece that needs more attempts does not shift
    the next one. A piece claims its bounding box: primitives keep their
    clearance from it and other targets stay out of it.

    Returns the pieces as JSON-ready records; spawn socket positions are
    lifted to spawn height over the floor beneath them."""
    if rng.random() < params.element_free:
        return []
    names = sorted(params.element_names or ELEMENTS)
    streams = [random.Random(rng.getrandbits(64)) for _ in range(rng.randint(*params.elements))]
    x_lo, y_lo, x_hi, y_hi = region
    pieces = []
    for sub in streams:
        # The element is drawn once, so large ones are not crowded out by
        # small ones that fit more often.
        name = sub.choice(names)
        element = ELEMENTS[name]
        for _attempt in range(30):
            knobs = draw_knobs(element, sub)
            transform = draw_transform(sub, params.element_turns)
            x0, y0, x1, y1 = instantiate(element, knobs, transform).bounds()
            if x1 - x0 > x_hi - x_lo or y1 - y0 > y_hi - y_lo:
                continue
            transform = replace(transform, offset=(_grain(sub.uniform(x_lo - x0, x_hi - x1)),
                                                   _grain(sub.uniform(y_lo - y0, y_hi - y1))))
            instance = instantiate(element, knobs, transform)
            bounds = instance.bounds()
            if not builder.free(*bounds):
                continue
            sockets = check_sockets(instance)
            if not any(s['kind'] == 'target' for s in sockets):
                continue
            add_to(builder, instance)
            builder.solids.append(bounds)
            rows = []
            for socket in sockets:
                x, y = socket['pos']
                if socket['kind'] == 'spawn':
                    y = floor_below(instance, (x, y)) + 8
                rows.append({'kind': socket['kind'], 'pos': [_grain(x), _grain(y)], 'role': socket['role']})
            pieces.append({'element': name, 'knobs': knobs,
                           'transform': {'mirror': transform.mirror, 'angle': transform.angle,
                                         'offset': list(transform.offset)},
                           'bounds': list(bounds), 'sockets': rows, 'notes': instance.notes,
                           'spawn': False})
            break
    return pieces


# -- the catalogue ---------------------------------------------------------

K = Knob
ELEMENTS = {}


def element(name, doc, knobs, parts, provenance='physics'):
    ELEMENTS[name] = Element(name, doc, knobs, tuple(parts), provenance)


# Local frames put the element's working opening at the origin where one exists.
element('alcove', 'A hollow box entered through a mouth in its floor; the nearest standable surface to '
        'its target is the roof. Default knobs are Fox\'s alcove (interior 30 x 50, walls 10, right wall '
        '15 lower, platform 25 above the mouth).',
        {'w': K(20, 45, 30, doc='interior width'), 'h': K(20, 65, 50, doc='interior height'),
         't': K(5, 20, 10, doc='wall and roof thickness'), 'mouth': K(10, 45, 30, doc='mouth width'),
         'mouth_x': K(0, 1, 0.5, unit='fraction', doc='mouth position along the floor'),
         'lip': K(0, 20, 15, doc='how much lower the right wall hangs'),
         'shelf': K(0, 1, 1, unit='flag', doc='an inner pass-through platform'),
         'shelf_y': K(0.3, 0.7, 0.5, unit='fraction', doc='platform height in the interior'),
         'floor_t': K(5, 15, 10, doc='thickness of the floor beside a narrower mouth')},
        [Rect('-w/2 - t', '0', '-w/2', 'h + t'),
         Rect('w/2', '-lip', 'w/2 + t', 'h + t'),
         Rect('-w/2', 'h', 'w/2', 'h + t'),
         Rect('-w/2', '0', '-w/2 + (mouth_x * (w - min(mouth, w)))', 'floor_t', when='w - mouth'),
         Rect('-w/2 + mouth_x * (w - min(mouth, w)) + min(mouth, w)', '0', 'w/2', 'floor_t', when='w - mouth'),
         Platform('-w/2 - 2.5', 'w/2 + 2.5', 'shelf_y * h', when='shelf'),
         Socket('target', '0', 'shelf_y * h + 15', 'enter through the mouth'),
         Socket('target', '-w/2', 'h + t + 12', 'decoy on the roof')],
        provenance='seen:fox-targets target 6')

element('side-door-box', 'A box whose door faces away from the approach: circle it.',
        {'w': K(56, 120, 90), 'h': K(56, 104, 80), 't': K(8, 12, 10), 'door': K(28, 56, 36, doc='door height'),
         'door_y': K(0, 40, 0, doc='door sill above the floor')},
        [Rect('0', '0', 't', 'h'), Rect('t', 'h - t', 'w', 'h'), Rect('t', '0', 'w', 't'),
         Rect('w - t', 't + door_y + door', 'w', 'h - t'), Rect('w - t', 't', 'w', 't + door_y', when='door_y'),
         Rect('-60', '-10', 'w + 70', '0'),
         Socket('target', 'w / 2', 't + 20', 'inside: go around to the far door'),
         Socket('spawn', '-30', '8')])

element('hook-pocket', 'A drop shaft with a side hook under the rim: a cul-de-sac to leave.',
        {'shaft_w': K(16, 40, 32), 'shaft_d': K(24, 96, 56, doc='shaft depth above the hook'),
         'hook_len': K(40, 120, 90), 'hook_h': K(28, 48, 40)},
        [Rect('-hook_len - 30', '-shaft_d', '0', '0'),
         Rect('shaft_w', '-shaft_d - hook_h - 10', 'shaft_w + 60', '0'),
         Rect('-hook_len - 30', '-shaft_d - hook_h - 10', 'shaft_w', '-shaft_d - hook_h'),
         Rect('-hook_len - 30', '-shaft_d - hook_h', '-hook_len', '-shaft_d'),
         Socket('target', '-hook_len + 15', '-shaft_d - hook_h + 14', 'deep in the hook'),
         Socket('spawn', '-hook_len', '8')])

element('overhang-nook', 'A pocket under a projecting slab, entered low from the open side.',
        {'slab': K(32, 100, 80, doc='slab depth'), 'slab_t': K(10, 32, 24), 'pocket': K(20, 56, 32, doc='pocket height'),
         'back': K(0, 1, 1, unit='flag')},
        [Rect('0', 'pocket', 'slab + 10', 'pocket + slab_t'),
         Rect('slab', '0', 'slab + 10', 'pocket', when='back'),
         Rect('20', '-10', 'slab + 10', '0'),
         Socket('target', 'slab - 16', '12', 'under the slab'),
         Socket('target', 'slab / 2', 'pocket + slab_t + 14', 'decoy on the slab')])

element('pit-start', 'Spawn in a pit whose rim is above a single jump.',
        {'w': K(16, 56, 40, doc='pit width'), 'depth': K(40, 140, 96), 'lip': K(0, 12, 0, doc='inward lips'),
         'step': K(0, 32, 0, doc='how much lower the right rim is')},
        [Rect('-40', '-10', '0', 'depth'), Rect('w', '-10', 'w + 40', 'depth - step'), Rect('0', '-10', 'w', '0'),
         Rect('0', 'depth - 8', 'lip', 'depth', when='lip'), Rect('w - lip', 'depth - step - 8', 'w', 'depth - step', when='lip'),
         Socket('spawn', 'w / 2', '8'), Socket('target', 'w + 25', 'depth - step + 20', 'out over the rim')])

element('lip-climb', 'A tower with a lip at its rim: climb outside the lip and drift back over it.',
        {'rim': K(40, 150, 104), 'body': K(24, 64, 48), 'lip': K(0, 32, 16), 'lip_t': K(8, 16, 12),
         'canopy': K(0, 1, 0, unit='flag', doc='a roof over the run-up'), 'canopy_h': K(40, 70, 48)},
        [Rect('-80', '-10', 'body + 60', '0'), Rect('0', '0', 'body', 'rim'),
         Rect('-lip', 'rim - lip_t', '0', 'rim', when='lip'),
         Rect('-80', 'canopy_h', '-30', 'canopy_h + 8', when='canopy'),
         Socket('spawn', '-60', '8'), Socket('target', 'body / 2', 'rim + 24', 'over the rim')])

element('wall-jump-well', 'Two faces close enough to alternate wall jumps.',
        {'w': K(20, 48, 32), 'rim': K(60, 200, 96), 'tall': K(0, 80, 32, doc='how much taller the left face is')},
        [Rect('-24', '-10', '0', 'rim + tall'), Rect('w', '-10', 'w + 24', 'rim'), Rect('0', '-10', 'w', '0'),
         Socket('spawn', 'w / 2', '8'), Socket('target', 'w + 30', 'rim + 16', 'over the lower rim'),
         Socket('target', 'w / 2', 'rim / 2', 'in flight')])

element('divider-wall', 'A wall between the approach and its target: near in distance, far in path.',
        {'t': K(5, 16, 8, doc='wall thickness'), 'wall_h': K(24, 140, 100), 'gap_y': K(0, 40, 0, doc='gate sill'),
         'gap': K(0, 48, 0, doc='gate height (0: no gate)'), 'behind': K(4, 40, 14, doc='target behind the wall')},
        [Rect('-80', '-10', '120', '0'), Rect('0', '0', 't', 'gap_y', when='gap_y * gap'),
         Rect('0', 'gap_y + gap', 't', 'wall_h'),
         Socket('spawn', '-50', '8'), Socket('target', 't + behind', '12', 'behind the wall')])

element('reach-cell', 'A sealed cell: only a hit reaching through its shell breaks the target.',
        {'inner': K(10, 32, 10), 't': K(4, 12, 10)},
        [Rect('0', '0', 'inner + 2 * t', 't'), Rect('0', 'inner + t', 'inner + 2 * t', 'inner + 2 * t'),
         Rect('0', 't', 't', 'inner + t'), Rect('inner + t', 't', 'inner + 2 * t', 'inner + t'),
         Socket('target', 'inner / 2 + t', 'inner / 2 + t', 'inside the shell', margin=3.0)],
        provenance='seen:roy-targets targets 0 and 5')

element('low-corridor', 'A roof over a run: a full hop bonks.',
        {'h': K(6, 56, 30, doc='roof height'), 'length': K(48, 200, 120), 'lip': K(0, 18, 8, doc='a step inside')},
        [Rect('-60', '-10', 'length + 60', '0'), Rect('0', 'h', 'length', 'h + 10'),
         Rect('length / 2', '0', 'length / 2 + 12', 'lip', when='lip'),
         Socket('spawn', '-40', '8'), Socket('target', 'length * 0.8', '10', 'under the roof')])

element('ramp-dome', 'A ramp to a plateau and a dome of two slopes (sloped faces).',
        {'angle': K(6, 59, 30, unit='deg'), 'rise': K(10, 60, 40), 'top': K(20, 60, 40)},
        [Poly((('-60', '0'), ('0', '0'), ('rise / tan(angle)', 'rise'), ('rise / tan(angle) + top', 'rise'),
               ('rise / tan(angle) + top', '-10'), ('-60', '-10'))),
         Socket('spawn', '-40', '8'), Socket('target', 'rise + top / 2', 'rise + 20', 'on the plateau')])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('list')
    p = sub.add_parser('preview')
    p.add_argument('name', choices=sorted(ELEMENTS))
    p.add_argument('--knob', action='append', default=[], help='name=value')
    p.add_argument('--angle', type=float, default=0.0)
    p.add_argument('--mirror', action='store_true')
    p.add_argument('--scale', type=float, nargs=2, default=(1.0, 1.0))
    p.add_argument('--write', type=Path)
    args = parser.parse_args()
    if args.command == 'list':
        print(json.dumps({n: e.to_json() for n, e in ELEMENTS.items()}, indent=1))
        return 0
    knobs = dict(k.split('=', 1) for k in args.knob)
    geometry = preview(args.name, knobs, Transform(args.mirror, args.angle, tuple(args.scale)))
    if args.write:
        args.write.write_text(json.dumps(geometry.to_json(), indent=1) + '\n')
    print(json.dumps({'describe': geometry.describe(), 'notes': geometry.notes}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
