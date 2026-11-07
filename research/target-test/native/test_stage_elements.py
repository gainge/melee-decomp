#!/usr/bin/env python3
"""Stage elements without the engine: box unions merge into outlines with the
solid on each edge's right (holes included), transforms keep areas and undo
themselves, the alcove's default knobs rebuild Fox's alcove, every element
under random knobs and transforms (mirror, any angle, scale) makes a stage that
Geometry.validate accepts, each edge of the kind its direction implies, and the
generator's pieces and voids presets compose valid stages whose piece records
say where each piece's targets and spawn went."""
import json
import math
from pathlib import Path
import random

import stage_elements as E
import virtual_stage as V

ROOT = Path(__file__).resolve().parents[3]
ASSETS = ROOT / 'research/target-test/local/extracted/files'


def area(loop):
    pts = [p for p, _ in loop]
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1])) / 2


def edges(loops):
    return sorted((a[0], a[1], b[0], b[1], V.line_kind(a, b))
                  for loop in loops for (a, _), (b, _) in zip(loop, loop[1:] + loop[:1]))


def merge_cases():
    f = (False, False)
    one = E.merge([(0, 0, 20, 10, f), (10, 5, 30, 20, f)])
    assert len(one) == 1 and abs(area(one[0]) + (200 + 300 - 50)) < 1e-9, one   # clockwise: negative area
    ring = E.merge([(0, 0, 30, 10, f), (0, 20, 30, 30, f), (0, 10, 10, 20, f), (20, 10, 30, 20, f)])
    assert sorted(round(area(l)) for l in ring) == [-900, 100], [area(l) for l in ring]
    hole = next(l for l in ring if area(l) > 0)
    assert V.FLOOR in [V.line_kind(a, b) for (a, _), (b, _) in zip(hole, hole[1:] + hole[:1])]
    return {'union': len(one[0]), 'ring': [len(l) for l in ring]}


def transform_cases():
    element = E.ELEMENTS['alcove']
    base = E.instantiate(element)
    for tr in (E.Transform(angle=360), E.Transform(mirror=True, angle=0)):
        moved = E.instantiate(element, None, tr)
        if not tr.mirror:
            assert edges(moved.loops) == edges(base.loops)
        assert abs(sum(area(l) for l in moved.loops) - sum(area(l) for l in base.loops)) < 1, tr
    rotated = E.instantiate(element, None, E.Transform(angle=90))
    assert any('dropped' in n for n in rotated.notes) and not rotated.platforms, rotated.notes
    return {'rotated_notes': rotated.notes}


def fox_alcove():
    """The default alcove, placed at Fox's mouth, is Fox's alcove line for line
    once the course's collinear part seams are joined."""
    if not (ASSETS / 'GrTFx.dat').exists() and not any(ASSETS.glob('**/GrTFx.dat')):
        return 'skipped: course archives missing'
    mine = edges(E.instantiate(E.ELEMENTS['alcove'], None, E.Transform(offset=(60, 80))).loops)
    fox = V.from_course(ASSETS, 'fox-targets')
    rows = [((x0, y0), (x1, y1)) for x0, y0, x1, y1, k, plat, en in fox.expected_lines(0)
            if 34 <= min(x0, x1) and max(x0, x1) <= 86 and min(y0, y1) >= 64 and not plat]
    # Chain the course's segments into a loop and join its collinear seams.
    nxt = {a: b for a, b in rows}
    start, loop = rows[0][0], []
    at = start
    while True:
        loop.append((at, (False, False)))
        at = nxt[at]
        if at == start:
            break
    real = edges([E._simplify(loop)])
    assert mine == real, (mine, real)
    return {'lines': len(mine)}


def every_element(draws=12):
    rng = random.Random(7)
    count = 0
    for name, element in E.ELEMENTS.items():
        for _ in range(draws):
            knobs = {k: rng.uniform(v.low, v.high) for k, v in element.knobs.items()}
            tr = E.Transform(rng.random() < 0.5, rng.choice([0, 90, 180, 270, rng.uniform(0, 360)]),
                             (rng.uniform(0.8, 1.25), rng.uniform(0.8, 1.25)))
            try:
                geometry = E.preview(name, knobs, tr)
            except ValueError as error:
                raise AssertionError((name, knobs, tr, str(error)))
            for line in geometry.lines:
                a, b = geometry.vertices[line.v0], geometry.vertices[line.v1]
                assert a != b, (name, a)
                assert line.platform or line.kind == V.line_kind(a, b), (name, a, b, line.kind)
            count += 1
    return {'stages': count, 'elements': len(E.ELEMENTS)}


def floorless(geometry, target):
    """No static floor anywhere below the target."""
    x, y = target[0], target[1]
    for line in geometry.lines:
        (ax, ay), (bx, by) = geometry.vertices[line.v0], geometry.vertices[line.v1]
        if line.kind == V.FLOOR and not line.joint and min(ax, bx) <= x <= max(ax, bx) and ax != bx:
            if ay + (by - ay) * (x - ax) / (bx - ax) < y:
                return False
    return True


def composition(seeds=range(60)):
    """Pieces land whole and seat their targets; the voids presets leave
    targets with no floor beneath; piece records survive the stage's JSON."""
    placed, seated, spawns, voids = {}, 0, 0, 0
    for seed in seeds:
        geometry = V.generate(random.Random(seed), V.PIECES)
        again = V.generate(random.Random(seed), V.PIECES)
        assert geometry.to_json() == again.to_json(), seed
        assert V.Geometry.from_json(json.loads(json.dumps(geometry.to_json()))).pieces == \
            json.loads(json.dumps(geometry.pieces)), seed
        for piece in geometry.pieces:
            placed[piece['element']] = placed.get(piece['element'], 0) + 1
            x0, y0, x1, y1 = piece['bounds']
            for index in piece['targets']:
                target = geometry.targets[index]
                assert any(s['kind'] == 'target' and s['pos'] == list(target[:2]) for s in piece['sockets']), (seed, target)
                seated += 1
            if piece['spawn']:
                assert any(s['kind'] == 'spawn' and s['pos'] == list(geometry.spawn[:2]) for s in piece['sockets']), seed
                spawns += 1
        kept = V.generate(random.Random(seed), V.PIECES2)
        assert all(math.hypot(f[0] - kept.spawn[0], f[1] - kept.spawn[1]) >= V.PIECES2.flipper_spawn_clearance
                   for f in kept.flippers), seed
        open_stage = V.generate(random.Random(seed), V.VOIDS)
        voids += sum(floorless(open_stage, t) for t in open_stage.targets)
    assert len(placed) == len(E.ELEMENTS), placed
    assert seated and spawns and voids > 0.15 * 10 * len(seeds), (seated, spawns, voids)
    closed = [V.generate(random.Random(seed), V.STATIC) for seed in seeds[:10]]
    assert not any(floorless(g, t) for g in closed for t in g.targets)
    return {'pieces': sum(placed.values()), 'seated_targets': seated, 'piece_spawns': spawns,
            'floorless_share_voids': round(voids / (10 * len(seeds)), 3)}


def main():
    report = {'merge': merge_cases(), 'transforms': transform_cases(), 'fox_alcove': fox_alcove(),
              'elements': every_element(), 'composition': composition(), 'specs_are_data': len(json.dumps([e.to_json() for e in E.ELEMENTS.values()]))}
    print(json.dumps({'passed': True, **report}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
