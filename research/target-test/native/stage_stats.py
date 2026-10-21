#!/usr/bin/env python3
"""Realism statistics: the same target and geometry measures on the seen
courses and on generator presets, so a training mix can be balanced against
what real courses contain rather than against one course's shape.

Measures, per target unless noted (static lines at frame 0; pass-through
platforms never block a ray):
- floorless: no floor or platform within 400 below
- below_spawn: 50 or more below the spawn
- pocket: 13 or more of 16 rays from the target blocked within 60
- side_wall: a solid within 15 to the left or right
- ceiling: a solid within 20 above
- hidden: the straight line from the spawn is blocked
- sloped (per stage): the share of floors and ceilings that are not level
- pieces (per stage): stage elements placed

Only seen courses are measured (the split's jitter sources minus its held-out
courses), at frame 0 as `from_course` reads them; courses it cannot represent
are skipped and listed.

    stage_stats.py [--seeds 200] [--preset NAME ...] [--fill]
"""
from __future__ import annotations

import argparse
import json
import math
import random

import ledger as L
import stage_suite as SS
import virtual_stage as V
from dtm_intake import ROOT

ASSETS = ROOT / 'research/target-test/local/extracted/files'
MEASURES = ('floorless', 'below_spawn', 'pocket', 'side_wall', 'ceiling', 'hidden')


def _hit(a, b, c, d):
    """Distance along ab to where it meets cd, as a fraction, or None."""
    rx, ry, sx, sy = b[0] - a[0], b[1] - a[1], d[0] - c[0], d[1] - c[1]
    den = rx * sy - ry * sx
    if abs(den) < 1e-12:
        return None
    t = ((c[0] - a[0]) * sy - (c[1] - a[1]) * sx) / den
    u = ((c[0] - a[0]) * ry - (c[1] - a[1]) * rx) / den
    return t if 0 <= t <= 1 and 0 <= u <= 1 else None


def _ray(origin, angle, length, segments):
    end = (origin[0] + length * math.cos(angle), origin[1] + length * math.sin(angle))
    return any(_hit(origin, end, a, b) is not None for a, b in segments)


def measure(geometry):
    """Per-target measures and per-stage shares for one stage."""
    rows = geometry.expected_lines(0)
    solids = [((x0, y0), (x1, y1)) for x0, y0, x1, y1, kind, platform, enabled in rows if enabled and not platform]
    floors = [((x0, y0), (x1, y1)) for x0, y0, x1, y1, kind, platform, enabled in rows if enabled and kind == V.FLOOR]
    surfaces = [((x0, y0), (x1, y1)) for x0, y0, x1, y1, kind, platform, enabled in rows
                if enabled and kind in (V.FLOOR, V.CEILING) and not platform]
    spawn = geometry.spawn[:2]
    targets = []
    for x, y in geometry.target_positions(0):
        p = (x, y)
        targets.append({
            'floorless': not _ray(p, -math.pi / 2, 400, floors),
            'below_spawn': y <= spawn[1] - 50,
            'pocket': sum(_ray(p, 2 * math.pi * k / 16, 60, solids) for k in range(16)) >= 13,
            'side_wall': _ray(p, 0, 15, solids) or _ray(p, math.pi, 15, solids),
            'ceiling': _ray(p, math.pi / 2, 20, solids),
            'hidden': any(_hit(spawn, p, a, b) is not None for a, b in solids),
        })
    sloped = sum(1 for a, b in surfaces if abs(a[1] - b[1]) > 1e-6)
    return {'targets': targets, 'sloped': sloped / len(surfaces) if surfaces else 0.0,
            'pieces': len(geometry.pieces)}


def summarize(stages, fill=False):
    targets = [t for s in stages for t in s['measures']['targets']]
    out = {m: round(sum(t[m] for t in targets) / len(targets), 3) for m in MEASURES}
    out['sloped_lines'] = round(sum(s['measures']['sloped'] for s in stages) / len(stages), 3)
    out['stages_with_pieces'] = round(sum(s['measures']['pieces'] > 0 for s in stages) / len(stages), 3)
    if fill:
        import reachability
        verdicts = [t['reachable'] for s in stages for t in reachability.analyse(s['geometry'], frame=s.get('frame'))['targets']]
        out['fill_reachable'] = round(sum(verdicts) / len(verdicts), 3)
    out['stages'] = len(stages)
    return out


def seen_courses():
    split = json.loads(L.SPLIT.read_text())
    stages, skipped = [], []
    for course in split['jitter_sources']:
        if course in split['held_out_courses']:
            continue
        try:
            geometry = V.from_course(ASSETS, course)
        except ValueError:
            skipped.append(course)
            continue
        stages.append({'geometry': geometry, 'frame': V.course_frame(ASSETS, course), 'measures': measure(geometry)})
    return stages, skipped


def preset(name, seeds):
    stages = []
    for seed in seeds:
        try:
            geometry = V.generate(random.Random(seed), SS.PARAMS[name])
        except ValueError:
            continue
        stages.append({'geometry': geometry, 'measures': measure(geometry)})
    return stages


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--seeds', type=int, default=200, help='generator seeds per preset (training range)')
    parser.add_argument('--preset', action='append', choices=sorted(SS.PARAMS))
    parser.add_argument('--fill', action='store_true', help='also the reachability fill (about 0.5 s a stage)')
    args = parser.parse_args()
    low, _ = SS.split_range('training')
    seen, skipped = seen_courses()
    report = {'seen': summarize(seen, args.fill), 'seen_skipped': skipped}
    for name in args.preset or sorted(SS.PARAMS):
        report[name] = summarize(preset(name, range(low, low + args.seeds)), args.fill)
    print(json.dumps(report, indent=1))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
