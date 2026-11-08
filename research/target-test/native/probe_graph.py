#!/usr/bin/env python3
"""Probe which floors a fighter can reach from which, by simulation alone.

A smoke test of the probed navigation graph: nodes are the course's enabled
floor lines (platforms included), edges come from running a fixed grid of
movement options (navigation.Maneuver variants and drifting hops from the
technique vocabulary) from a few grounded launch states on each floor and
reading, through the simulation wrapper (sim.py), which floor the fighter lands
on and after how many ticks. Floors reached become launch floors in turn, a
breadth-first probe to `--depth`. Nothing names a course or a position: launch
states come from running along each floor, options from the fighter's own
state, and floors from the server's collision lines.

The report (btt.graph-probe.v1) lists nodes, every edge with the pads that
realise it, the launches, the floors never reached, and the settings; a sample
of edges is verified by replaying its pads from the root.
"""
import argparse
import math
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import random

import route as R
from dtm_intake import ROOT, require
from navigation import Maneuver
from puzzles import find_origin
import sim as S
import techniques as T

OUT = ROOT / 'research/target-test/local/search/graph'
LAUNCHES = 3          # grounded launch states kept per floor
RUNS = (12, 30)       # ticks of running along the floor before a launch state is kept
LIMIT = 180           # program budget: the option and the wait for landing
LAND_WAIT = 120


def floors(lines):
    return [i for i, line in enumerate(lines) if line[6] and line[4] == 1]


def describe(line):
    x0, y0, x1, y1, _, platform, _ = line
    return {'x': [round(min(x0, x1), 1), round(max(x0, x1), 1)], 'y': [round(min(y0, y1), 1), round(max(y0, y1), 1)],
            'platform': bool(platform)}


def options(origin, state, neutral):
    """(name, Program) for the fixed option grid from a grounded state."""
    out = []
    kinds = ['double', 'double-dodge']
    if state['can_wall_jump']:
        kinds += ['wall-double', 'wall-double-dodge', 'double-wall-dodge']
    for kind in kinds:
        for side in (-1, 1):
            for first in (4, 12, 24):
                for angle in ((45, 70, 90) if kind.endswith('dodge') else (45,)):
                    maneuver = Maneuver(kind, side, 1, first, 12, angle, 1, 16, False)
                    steps = maneuver.program(origin, state, LIMIT).steps + (R.Step(neutral, 0, LAND_WAIT, 'grounded'),)
                    out.append((f'{kind}/side{side:+d}/first{first}/angle{angle}', R.Program(steps, LIMIT, checkpoints=True)))
    # A special from the air, aimed by the stick: fighter-neutral in form (the
    # search's macros press B the same way); what it does is the fighter's own.
    squat = round(state['jumpsquat'])
    for side in (-1, 1):
        drift = origin.pad(stick=(side * 80, 0))
        for first in (4, 20):
            for angle in (90, 60, 120):
                aim = (round(80 * math.cos(math.radians(angle))),
                       round(80 * math.sin(math.radians(angle))))
                steps = (R.Step(drift, 0, 30, 'actionable'), R.Step(origin.pad(('X',), (side * 80, 0)), squat + 1, squat + 1),
                         R.Step(drift, first, first), R.Step(origin.pad(('B',), aim), 1, 1),
                         R.Step(origin.pad(stick=aim), 70, 70), R.Step(neutral, 0, LAND_WAIT, 'grounded'))
                out.append((f'jump-special/side{side:+d}/first{first}/angle{angle}', R.Program(steps, LIMIT + 60, checkpoints=True)))
    techniques = T.Techniques(origin)
    for name, pads in techniques.for_state(state):
        if name.startswith(('short-hop', 'full-hop')) and not name.endswith('neutral'):
            steps = tuple(R.Step(pad, 1, 1) for pad in pads) + (R.Step(pads[-1], 0, LAND_WAIT, 'grounded'),)
            out.append((name, R.Program(steps, LIMIT, checkpoints=True)))
    return out


def landing(result, launch_tick, squat):
    """The first grounded, input-enabled arrival after the fighter left the
    ground, or None."""
    if not any(result.motions.get(m) for m in (25, 26, 27, 28)):
        return None
    for state in result.arrivals():
        if (not state['ground_or_air'] and not state['terminal'] and not state['input_disabled'] and
                state['tick'] > launch_tick + squat + 1):
            return state
    return None


def launch_states(world, start, surface, neutral):
    """Up to LAUNCHES grounded launches on a floor: the start, then the states
    after running along the floor each way, kept while still on that floor."""
    launches = [start]
    programs, labels = [], []
    for side in (-1, 1):
        stick = T.STICKS['right' if side > 0 else 'left']
        for run in RUNS:
            programs.append(R.Program([R.Step(world.origin.pad(stick=stick), run, run),
                                       R.Step(neutral, 0, 20, 'actionable')], run + 20))
            labels.append((side, run))
    for label, result in zip(labels, start.snapshot.programs(programs)):
        if isinstance(result, R.RouteExecutionError) or len(launches) >= LAUNCHES:
            continue
        state = result.state
        if world.floor_under(state) == surface and not state['input_disabled'] and not state['terminal']:
            launches.append(world.start(start.pads + result.pads))
    return launches


def probe(world, depth, workers):
    origin, neutral = world.origin, world.origin.neutral()
    stand = world.start((neutral,) * S.SETTLE)
    require(not stand.state['ground_or_air'], 'the fighter does not stand after its entry')
    root_surface = world.floor_under(stand.state)
    require(root_surface is not None, 'no floor under the standing fighter')
    nodes = floors(world.lines)
    launches = {root_surface: launch_states(world, stand, root_surface, neutral)}
    edges, best = [], {}
    frontier, probed = [root_surface], set()
    for level in range(depth):
        new_frontier = []
        for surface in frontier:
            if surface in probed:
                continue
            probed.add(surface)
            for launch in list(launches[surface]):
                grid = options(origin, launch.state, neutral)
                squat = round(launch.state['jumpsquat'])
                batches = [grid[i::workers] for i in range(workers)]
                with ThreadPoolExecutor(workers) as pool:
                    results = list(pool.map(lambda batch: launch.snapshot.programs([p for _, p in batch]) if batch else [],
                                            batches))
                for batch, outcomes in zip(batches, results):
                    for (name, _), result in zip(batch, outcomes):
                        if isinstance(result, R.RouteExecutionError):
                            continue
                        state = landing(result, launch.tick, squat)
                        if state is None:
                            continue
                        to = world.floor_under(state)
                        if to is None:
                            continue
                        ticks = state['tick'] - launch.tick
                        pads = result.pads[:ticks]
                        edges.append({'from': surface, 'to': to, 'option': name, 'ticks': ticks,
                                      'launch': launch.pads and ''.join(p.hex() for p in launch.pads[len(stand.pads):]),
                                      'pads': ''.join(p.hex() for p in pads), 'hash': state['hash'],
                                      'landing': [round(v, 2) for v in state['position']]})
                        if to != surface and ticks < best.get((surface, to), (10 ** 9,))[0]:
                            best[(surface, to)] = (ticks, name)
                        if to not in launches:
                            launches[to] = [world.start(launch.pads + pads)]
                            new_frontier.append(to)
                        elif to != surface and len(launches[to]) < LAUNCHES and to not in probed:
                            launches[to].append(world.start(launch.pads + pads))
        frontier = new_frontier
        if not frontier:
            break
    return stand, nodes, launches, edges, best, probed


def verify(world, stand, launches, edges, rng, count):
    sample = rng.sample(edges, min(count, len(edges)))
    for edge in sample:
        pads = stand.pads + tuple(R.Pad.from_hex(edge['launch'][i:i + 16]) for i in range(0, len(edge['launch']), 16)) \
            + tuple(R.Pad.from_hex(edge['pads'][i:i + 16]) for i in range(0, len(edge['pads']), 16))
        with world.root.keep(pads) as replayed:
            require(replayed.state['hash'] == edge['hash'], f"edge does not replay: {edge['option']}")
    return len(sample)


def table(nodes, best, launches, probed):
    reached = sorted(launches)
    print('floor  x-range            y        platform  launches  probed')
    print('from \\ to: best ticks by option grid')
    header = 'from  ' + ''.join(f'{to:>6}' for to in reached)
    print(header)
    for src in reached:
        if src not in probed:
            continue
        print(f'{src:>4}  ' + ''.join(f'{best[(src, to)][0]:>6}' if (src, to) in best else '     .' for to in reached))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--origin', default='fox-fox-search-01')
    parser.add_argument('--depth', type=int, default=3)
    parser.add_argument('--workers', type=int, default=8)
    parser.add_argument('--verify', type=int, default=12, help='edges replayed from the root')
    parser.add_argument('--seed', type=int, default=1)
    args = parser.parse_args()
    origin = find_origin(args.origin)
    with R.RouteSession(args.build_dir / 'scene-start-probe', args.asset_root, origin) as session, \
            S.World(session) as world:
        stand, nodes, launches, edges, best, probed = probe(world, args.depth, args.workers)
        verified = verify(world, stand, launches, edges, random.Random(args.seed), args.verify)
        lines = world.lines
        report = {'schema': 'btt.graph-probe.v1', 'origin': origin.id, 'executable_sha256': session.executable_sha256,
                  'source_sha256': {name: hashlib.sha256((Path(__file__).parent / name).read_bytes()).hexdigest()
                                    for name in ('probe_graph.py', 'sim.py', 'navigation.py')},
                  'settings': {'depth': args.depth, 'launches': LAUNCHES, 'runs': RUNS, 'limit': LIMIT},
                  'stand_pads': ''.join(p.hex() for p in stand.pads),
                  'nodes': {str(i): describe(lines[i]) for i in nodes},
                  'launches': {str(k): [''.join(p.hex() for p in s.pads[len(stand.pads):]) for s in v] for k, v in launches.items()},
                  'edges': edges,
                  'best': [{'from': a, 'to': b, 'ticks': t, 'option': o} for (a, b), (t, o) in sorted(best.items())],
                  'probed': sorted(probed), 'reached': sorted(launches),
                  'unreached': [i for i in nodes if i not in launches], 'verified_edges': verified}
        for starts in launches.values():
            for start in starts:
                start.close()
        stand.close()
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{origin.id}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json"
    path.write_text(json.dumps(report, indent=1) + '\n')
    print(f'floors {len(nodes)}, reached {len(launches)}, probed {len(probed)}, edges {len(edges)}, verified {verified}')
    for i in nodes:
        d = report['nodes'][str(i)]
        print(f"{i:>4}  x {d['x'][0]:>7} .. {d['x'][1]:<7} y {d['y'][0]:>6}  {'platform' if d['platform'] else 'floor   '}"
              f"  {'reached' if i in launches else 'unreached'}")
    table(nodes, best, launches, probed)
    print(path)


if __name__ == '__main__':
    main()
