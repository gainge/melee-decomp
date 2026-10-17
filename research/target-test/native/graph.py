#!/usr/bin/env python3
"""Floor graph of a pairing: which floors the fighter can reach from which,
found by the archive search itself.

Nodes are the course's enabled floor lines. From the floor the fighter stands
on after its entry, one search per launch floor (search.py with `floors=`:
every other floor is a goal, the guide prices distance to the floors still
unreached) runs under a branch-tick budget and records the first grounded,
input-enabled landing on each floor it reaches, with the pads that got there.
Each floor reached becomes a launch floor from that landing state, breadth
first, until no probed floor reaches a new one. The result is a graph whose
edges are replayable routes (floor i to floor j in n ticks), a shortest-path
table from the spawn floor, and the floors nothing reached under the budget.

Edges are the search's own discoveries under its own allocation, which is what
a fixed option grid lacked (probe_graph.py): nothing names a course, a
position or a fighter. Every edge is cold-run and its landing floor checked on
a fresh server before it is written. Moving floors are priced by the guide at
their start-of-run positions; landings are judged on the geometry at their tick.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import heapq
import json
import math
from pathlib import Path
from time import perf_counter

import route as R
from dtm_intake import ROOT, require
from geometry import floor_under
from puzzles import find_origin
from search import Search, ablation_options, add_ablation_arguments

OUT = ROOT / 'research/target-test/local/search/graph'
SCHEMA = 'btt.floor-graph.v1'
SETTLE = 110          # neutral ticks until every fighter stands after its entry (test_techniques)


def floors_of(lines):
    return [i for i, line in enumerate(lines) if line[6] and line[4] == 1]


class FloorGraph:
    """A built graph as search guidance: floors, the best direct edge ticks
    between them, and all-pairs shortest ticks over those edges."""

    def __init__(self, report):
        require(report.get('schema') == SCHEMA, 'not a floor graph report')
        self.origin = report['origin']
        self.nodes = {int(k): v for k, v in report['nodes'].items()}
        self.direct = {}
        for edge in report['edges']:
            key = (edge['from'], edge['to'])
            self.direct[key] = min(self.direct.get(key, float('inf')), edge['ticks'])
        self.ticks = {i: self._from(i) for i in self.nodes}
        # The route that first reached each floor, from the origin's start.
        self.launches = {int(k): unhex(v) for k, v in report.get('launches', {}).items()}

    @classmethod
    def load(cls, path):
        return cls(json.loads(Path(path).read_text()))

    def _from(self, source):
        best, queue = {source: 0}, [(0, source)]
        while queue:
            cost, node = heapq.heappop(queue)
            if cost > best[node]:
                continue
            for (a, b), ticks in self.direct.items():
                if a == node and cost + ticks < best.get(b, float('inf')):
                    best[b] = cost + ticks
                    heapq.heappush(queue, (cost + ticks, b))
        return best

    def matches(self, lines):
        """True when the course's floor lines are the ones the graph was built
        on: the same indices with the same endpoints."""
        for i, node in self.nodes.items():
            if i >= len(lines):
                return False
            x0, y0, x1, y1 = lines[i][:4]
            if ([round(min(x0, x1), 1), round(max(x0, x1), 1)] != node['x'] or
                    [round(min(y0, y1), 1), round(max(y0, y1), 1)] != node['y']):
                return False
        return floors_of(lines) == sorted(self.nodes)

    def nearest(self, floor, x, y):
        """Distance from a point to the nearest point of a floor."""
        node = self.nodes[floor]
        (ax, bx), (ay, by) = node['x'], node['y']
        # Floors are drawn by x range and y range; a sloped floor runs corner to
        # corner, which the report cannot tell apart, so the span is used flat.
        px = min(max(x, ax), bx)
        py = min(max(y, ay), by)
        return math.hypot(x - px, y - py)


def describe(line):
    x0, y0, x1, y1, _, platform, _ = line
    return {'x': [round(min(x0, x1), 1), round(max(x0, x1), 1)], 'y': [round(min(y0, y1), 1), round(max(y0, y1), 1)],
            'platform': bool(platform)}


def hexpads(pads):
    return ''.join(p.hex() for p in pads)


def unhex(text):
    return tuple(R.Pad.from_hex(text[i:i + 16]) for i in range(0, len(text), 16))


def probe_floor(session, launch_pads, floor, targets, args, log):
    """One search from a launch state toward every floor in `targets`; the
    landings it found (floor: (ticks from launch, pads)) and its statistics."""
    started = perf_counter()
    with Search(session, args.workers, args.seed, branches=args.branches, snapshot_cap=args.snapshot_cap,
                prefix=launch_pads, floors=targets, **ablation_options(args)) as search:
        while perf_counter() - started < 60 * args.minutes and not search.floors_done:
            if search.stats['program_ticks'] >= args.max_program_ticks:
                break
            search.round()
            if search.stats['rounds'] % 25 == 0:
                log(f'  floor {floor}: round {search.stats["rounds"]}, landings {sorted(search.landings)}, '
                    f'{search.stats["program_ticks"]} ticks, {perf_counter() - started:.0f} s')
        report = search.report()
        landings = {f: (tick - search.root.tick, pads) for f, (tick, pads, _) in search.landings.items()}
    stats = {'floor': floor, 'targets': sorted(targets), 'landed': sorted(landings), 'rounds': report['rounds'],
             'branches': report['branches'], 'program_ticks': report['program_ticks'], 'cells': report['cells'],
             'native_stops': report['native_stops'], 'seconds': round(perf_counter() - started, 1)}
    return landings, stats


def verify_edges(session, lines_at_root, edges, launches):
    """Cold-run every edge's route and check its landing floor on a fresh server."""
    with R.RouteServer(session) as server, server.keep() as root:
        for edge in edges:
            pads = launches[edge['from']] + unhex(edge['pads'])
            route = R.Route(session.origin.id, pads)
            cold = session.run(route, full=False)
            require(cold.ticks == len(pads), f"edge {edge['from']}->{edge['to']} cold run stopped early: {R.summary(cold)}")
            with root.keep(pads) as replayed:
                state = replayed.state
                lines = replayed.geometry()
            require(not state['ground_or_air'] and not state['input_disabled'] and
                    floor_under(lines, state) == edge['to'], f"edge {edge['from']}->{edge['to']} does not land on its floor")
            edge['verified'] = True
    return len(edges)


def shortest(nodes, edges, source):
    """Dijkstra over the edges by ticks: (ticks, path of floors) per floor."""
    adjacent = {}
    for edge in edges:
        adjacent.setdefault(edge['from'], []).append((edge['ticks'], edge['to']))
    best, queue, parent = {source: 0}, [(0, source)], {}
    while queue:
        cost, node = heapq.heappop(queue)
        if cost > best.get(node, float('inf')):
            continue
        for ticks, to in adjacent.get(node, ()):
            if cost + ticks < best.get(to, float('inf')):
                best[to], parent[to] = cost + ticks, node
                heapq.heappush(queue, (cost + ticks, to))
    out = {}
    for node, cost in best.items():
        path, cursor = [node], node
        while cursor in parent:
            cursor = parent[cursor]
            path.append(cursor)
        out[node] = {'ticks': cost, 'path': path[::-1]}
    return out


def build(session, args, log=print):
    origin = session.origin
    with R.RouteServer(session) as server, server.keep() as root:
        lines = root.geometry()
        stand_pads = (origin.neutral(),) * SETTLE
        with root.keep(stand_pads) as stand:
            state = stand.state
        require(not state['ground_or_air'] and not state['input_disabled'], 'the fighter does not stand after its entry')
        spawn = floor_under(lines, state)
        require(spawn is not None, 'no floor under the standing fighter')
    nodes = floors_of(lines)
    launches = {spawn: stand_pads}
    edges, searches, queue, probed = [], [], [spawn], set()
    while queue:
        floor = queue.pop(0)
        if floor in probed or (args.max_floors and len(probed) >= args.max_floors):
            continue
        probed.add(floor)
        targets = [f for f in nodes if f != floor]
        log(f'probing floor {floor} toward {len(targets)} floors from a {len(launches[floor])}-tick launch')
        landings, stats = probe_floor(session, launches[floor], floor, targets, args, log)
        searches.append(stats)
        for to, (ticks, pads) in sorted(landings.items(), key=lambda item: item[1][0]):
            edges.append({'from': floor, 'to': to, 'ticks': ticks, 'pads': hexpads(pads), 'seed': args.seed})
            if to not in launches:
                launches[to] = launches[floor] + pads
                queue.append(to)
        log(f'  floor {floor}: landed on {sorted(landings)} in {stats["seconds"]} s; reached so far {sorted(launches)}')
    verified = verify_edges(session, lines, edges, launches)
    paths = shortest(nodes, edges, spawn)
    return {'schema': SCHEMA, 'origin': origin.id, 'executable_sha256': session.executable_sha256,
            'source_sha256': {name: hashlib.sha256((Path(__file__).parent / name).read_bytes()).hexdigest()
                              for name in ('graph.py', 'search.py', 'navigation.py', 'geometry.py')},
            'settings': {k: (str(v) if isinstance(v, Path) else v) for k, v in vars(args).items()},
            'spawn_floor': spawn, 'nodes': {str(i): describe(lines[i]) for i in nodes},
            'launches': {str(f): hexpads(p) for f, p in launches.items()},
            'edges': edges, 'searches': searches, 'verified_edges': verified,
            'shortest_from_spawn': {str(f): v for f, v in paths.items()},
            'reached': sorted(launches), 'unreached': [f for f in nodes if f not in launches]}


def table(report):
    nodes = sorted(int(k) for k in report['nodes'])
    paths = report['shortest_from_spawn']
    print(f"floors {len(nodes)}, reached {len(report['reached'])}, edges {len(report['edges'])}, "
          f"verified {report['verified_edges']}, searches {len(report['searches'])}, "
          f"{sum(s['program_ticks'] for s in report['searches'])} branch ticks, "
          f"{sum(s['seconds'] for s in report['searches']):.0f} s")
    print('floor   x-range             y     kind      from spawn (ticks, path)')
    for i in nodes:
        d = report['nodes'][str(i)]
        path = paths.get(str(i))
        via = f"{path['ticks']:>5}  {' > '.join(map(str, path['path']))}" if path else '    unreached'
        print(f"{i:>4}  x {d['x'][0]:>7} .. {d['x'][1]:<7} y {d['y'][0]:>6}  {'platform' if d['platform'] else 'floor   '}  {via}")
    best = {}
    for e in report['edges']:
        best[(e['from'], e['to'])] = min(best.get((e['from'], e['to']), 10 ** 9), e['ticks'])
    reached = report['reached']
    print('direct edges (ticks), from \\ to')
    print('      ' + ''.join(f'{to:>6}' for to in reached))
    for src in reached:
        if any(k[0] == src for k in best):
            print(f'{src:>4}  ' + ''.join(f'{best[(src, to)]:>6}' if (src, to) in best else '     .' for to in reached))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    build_parser = sub.add_parser('build', help='search the floor graph of a pairing')
    build_parser.add_argument('--origin', required=True, help='qualified or calibrated case id')
    build_parser.add_argument('--build-dir', type=Path, required=True)
    build_parser.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    build_parser.add_argument('--workers', type=int, default=15)
    build_parser.add_argument('--seed', type=int, default=1)
    build_parser.add_argument('--branches', type=int, default=64)
    build_parser.add_argument('--snapshot-cap', type=int, default=6000)
    build_parser.add_argument('--max-program-ticks', type=int, default=1000000, help='branch-tick budget per launch floor')
    build_parser.add_argument('--minutes', type=float, default=3, help='wall-clock backstop per launch floor')
    build_parser.add_argument('--max-floors', type=int, default=0, help='probe at most this many launch floors (0: all)')
    build_parser.add_argument('--output', type=Path, help='report path (default: local/search/graph/<origin>-graph-<stamp>.json)')
    add_ablation_arguments(build_parser)
    show = sub.add_parser('show', help='print a graph report')
    show.add_argument('report', type=Path)
    args = parser.parse_args()
    if args.command == 'show':
        table(json.loads(args.report.read_text()))
        return
    origin = find_origin(args.origin)
    with R.RouteSession(args.build_dir / 'scene-start-probe', args.asset_root, origin) as session:
        report = build(session, args)
    path = args.output or OUT / f"{origin.id}-graph-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=1) + '\n')
    table(report)
    print(path)


if __name__ == '__main__':
    main()
