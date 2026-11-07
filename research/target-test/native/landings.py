#!/usr/bin/env python3
"""Landing zones of a stage, and the moves between them a search made.

A landing zone is a surface a fighter can stand on and walk along without
leaving the ground: a chain of floor lines joined end to end (a slope into a
flat run is one zone), a pass-through platform, or a moving platform (its
own zone, judged at frame 0). Navigation decomposes into zones: macro, the
order of zones and targets a route visits; meso, getting from one zone to the
next, the unit a learned skill is trained on.

`moves` reads a search's grounded start cells (starts.json.gz: position,
tick and the full pad sequence of every grounded, free-moving archive cell),
links each cell to its nearest archived ancestor (the longest stored pad
sequence that prefixes its own) and reports every change of zone along those
links: (from zone, to zone, ticks), the fastest seen per pair. Only grounded
cells are stored, so a move is the search's own route between two landings,
however many air states lie between.

    landings.py STAGE_FOLDER [...]     a stage-suite stage: zones, moves, zones never stood on
"""
from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path

import virtual_stage as V

TOLERANCE = 1.0      # a grounded fighter stands on its floor line (geometry.FLOOR_TOLERANCE)


def zones(geometry):
    """Zones as {'id', 'segments' [((x0, y0), (x1, y1)), ...], 'kind'
    ('solid', 'platform' or 'moving'), 'bounds' (x0, y0, x1, y1)}, from the
    lines at frame 0."""
    ordered = [line for _, line in geometry.ordered()]
    floors = []
    for row, line in zip(geometry.expected_lines(0), ordered):
        x0, y0, x1, y1, kind, platform, enabled = row
        if enabled and kind == V.FLOOR:
            kind_name = 'moving' if line.joint in geometry.bindings else 'platform' if platform else 'solid'
            floors.append(((x0, y0), (x1, y1), kind_name, line.joint))
    parent = list(range(len(floors)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    ends = {}
    for i, (a, b, kind, joint) in enumerate(floors):
        for point in (a, b):
            key = (round(point[0], 3), round(point[1], 3), kind, joint)
            if key in ends:
                parent[find(i)] = find(ends[key])
            ends[key] = i
    groups = {}
    for i in range(len(floors)):
        groups.setdefault(find(i), []).append(i)
    out = []
    for members in sorted(groups.values(), key=lambda m: min(floors[i][0][0] for i in m)):
        segments = sorted((floors[i][0], floors[i][1]) for i in members)
        xs = [p[0] for s in segments for p in s]
        ys = [p[1] for s in segments for p in s]
        out.append({'id': len(out), 'segments': segments, 'kind': floors[members[0]][2],
                    'bounds': (min(xs), min(ys), max(xs), max(ys))})
    return out


def zone_at(zone_list, x, y):
    """The zone a grounded position stands on, or None."""
    best = None
    for zone in zone_list:
        for (x0, y0), (x1, y1) in zone['segments']:
            if x1 - x0 < 1e-6 or not x0 - TOLERANCE <= x <= x1 + TOLERANCE:
                continue
            error = abs(y - (y0 + (y1 - y0) * (min(max(x, x0), x1) - x0) / (x1 - x0)))
            if error <= TOLERANCE and (best is None or error < best[0]):
                best = (error, zone['id'])
    return None if best is None else best[1]


def ancestry(cells):
    """Each cell's nearest stored ancestor (index or None), by pad prefix."""
    order = sorted(range(len(cells)), key=lambda i: cells[i]['pads'])
    parent, stack = [None] * len(cells), []
    for i in order:
        pads = cells[i]['pads']
        while stack and not pads.startswith(cells[stack[-1]]['pads']):
            stack.pop()
        parent[i] = stack[-1] if stack else None
        stack.append(i)
    return parent


def links(zone_list, cells, spawn_zone=None):
    """Every zone change between linked grounded cells, in cell order:
    (parent index or None, child index, from zone, to zone, ticks), plus the
    zones stood on. The from zone is `spawn_zone` for a parentless cell."""
    where = [zone_at(zone_list, c['x'], c['y']) for c in cells]
    parent = ancestry(cells)
    out, stood = [], {z for z in where if z is not None}
    for i, p in enumerate(parent):
        a = where[p] if p is not None else spawn_zone
        b = where[i]
        if b is None or a == b:
            continue
        out.append((p, i, a, b, cells[i]['tick'] - (cells[p]['tick'] if p is not None else 0)))
    return out, stood


def moves(geometry, cells, spawn_zone=None):
    """Zone changes between linked grounded cells: {(a, b): fastest ticks},
    plus the zones stood on. `a` is None for the spawn's own first landing."""
    zone_list = zones(geometry)
    found, stood = links(zone_list, cells, spawn_zone)
    best = {}
    for _, _, a, b, ticks in found:
        if (a, b) not in best or ticks < best[(a, b)]:
            best[(a, b)] = ticks
    return zone_list, best, stood


def stage_report(folder):
    folder = Path(folder)
    geometry = V.Geometry.from_json(json.loads((folder / 'stage.json').read_text()))
    zone_list = zones(geometry)
    spawn_zone = None
    for zone in zone_list:
        (x0, y0, x1, y1) = zone['bounds']
        if x0 <= geometry.spawn[0] <= x1 and y1 <= geometry.spawn[1] + 1 and \
                (spawn_zone is None or y1 > zone_list[spawn_zone]['bounds'][3]):
            spawn_zone = zone['id']
    all_moves, stood = {}, set()
    for starts in sorted(folder.glob('oracle-s*/starts.json.gz')):
        cells = json.loads(gzip.open(starts, 'rt').read())['cells']
        _, found, seen = moves(geometry, cells, spawn_zone)
        stood |= seen
        for pair, ticks in found.items():
            all_moves[pair] = min(ticks, all_moves.get(pair, ticks))
    spawn_y = geometry.spawn[1]
    return {'stage': str(folder), 'zones': len(zone_list), 'spawn_zone': spawn_zone,
            'stood': sorted(stood), 'never_stood': [z['id'] for z in zone_list if z['id'] not in stood],
            'highest_stood': max((zone_list[z]['bounds'][3] - spawn_y for z in stood), default=None),
            'moves': [{'from': a, 'to': b, 'ticks': t} for (a, b), t in sorted(all_moves.items(), key=lambda kv: (str(kv[0][0]), kv[0][1]))]}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('folders', nargs='+', type=Path)
    args = parser.parse_args()
    for folder in args.folders:
        print(json.dumps(stage_report(folder)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
