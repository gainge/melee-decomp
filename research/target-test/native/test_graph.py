#!/usr/bin/env python3
"""Floor goals and the floor graph: on Fox's origin a search from a
state partway through a recorded run toward every other floor is reproducible for its
seed, and its first landing replays onto the floor it reports, is cold-verified as an
edge, and is priced; an edge to another floor is refused; and a graph build from the
start, too short to find much, writes a report the search can read. Skips without cases."""
import argparse
import json
from pathlib import Path
from types import SimpleNamespace

import route as R
from geometry import floor_points, floor_under
import graph as G
from search import FLOOR_SLOT, Search

ROUNDS = 30


def run(session, prefix, floors):
    with Search(session, workers=3, seed=7, branches=16, prefix=prefix, floors=floors) as search:
        assert search.floors == frozenset(floors) and search.goal is None
        assert all(set(t) <= {FLOOR_SLOT + f for f in floors} for t in search.archive.track), 'guide still prices targets'
        for _ in range(ROUNDS):
            search.round()
            if search.landings:
                break
        landings = {f: (tick, pads) for f, (tick, pads, _) in search.landings.items()}
        report = search.report()
        if landings:
            floor, (tick, pads) = next(iter(landings.items()))
            with search.root.keep(pads) as replayed:
                assert replayed.tick == tick and not replayed.state['ground_or_air']
                assert floor_under(replayed.geometry(), replayed.state) == floor, 'landing floor mismatch'
            assert FLOOR_SLOT + floor in search.archive.excluded, 'reached floor still guides'
        return report['rounds'], report['branches'], report['cells'], {f: (t, [p.hex() for p in pads]) for f, (t, pads) in landings.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    line = (0, 10, 40, 10, 1, 0, 1)
    points = floor_points(line)
    assert points[0] == (0, 10) and points[-1] == (40, 10) and len(points) == 11
    assert floor_under([line], dict(ground_or_air=0, position=[20, 10.5])) == 0
    assert floor_under([line], dict(ground_or_air=0, position=[20, 15])) is None
    assert floor_under([line], dict(ground_or_air=1, position=[20, 10])) is None
    # A synthetic graph: all-pairs ticks, the floor check and nearest points.
    report = {'schema': G.SCHEMA, 'origin': 'x', 'nodes': {'0': {'x': [0, 40], 'y': [0, 0], 'platform': False},
                                                             '1': {'x': [60, 80], 'y': [20, 20], 'platform': False},
                                                             '2': {'x': [0, 20], 'y': [50, 50], 'platform': True}},
              'edges': [{'from': 0, 'to': 1, 'ticks': 30}, {'from': 0, 'to': 1, 'ticks': 20},
                        {'from': 1, 'to': 2, 'ticks': 40}, {'from': 2, 'to': 0, 'ticks': 10}]}
    fg = G.FloorGraph(report)
    assert fg.direct[(0, 1)] == 20 and fg.ticks[0] == {0: 0, 1: 20, 2: 60} and fg.ticks[2] == {2: 0, 0: 10, 1: 30}
    assert 1 not in fg.ticks[1] or fg.ticks[1][1] == 0
    assert fg.matches([(0, 0, 40, 0, 1, 0, 1), (80, 20, 60, 20, 1, 0, 1), (0, 50, 20, 50, 1, 1, 1)])
    assert not fg.matches([(0, 0, 40, 0, 1, 0, 1), (80, 20, 60, 20, 1, 0, 1), (0, 51, 20, 51, 1, 1, 1)])
    assert fg.nearest(0, 20, 10) == 10 and fg.nearest(1, 0, 20) == 60
    origin = R.completing_origin('fox')
    if origin is None:
        print('skip: no qualified Fox case')
        return
    with R.RouteSession(args.executable, args.asset_root, origin) as session:
        with R.RouteServer(session) as server:
            lines = server.geometry()
            stand = server.step((origin.neutral(),) * G.SETTLE)
            # A grounded state partway along the recording, outside the spawn
            # pit, where neighbouring floors are within a short search's reach.
            recorded = origin.recorded.pads
            state = server.step(recorded[G.SETTLE:250])
            while state['ground_or_air'] or state['input_disabled']:
                state = server.step(recorded[server.tick:server.tick + 1])
            prefix = recorded[:server.tick]
        spawn = floor_under(lines, stand)
        here = floor_under(lines, state)
        assert here is not None, 'no floor under the mid-route state'
        floors = [f for f in G.floors_of(lines) if f != here]
        first, again = run(session, prefix, floors), run(session, prefix, floors)
        assert first == again, 'floor-goal search is not reproducible'
        assert first[3], 'no landing found from the mid-route state'
        edges = [{'from': here, 'to': floor, 'ticks': len(pads), 'pads': ''.join(pads)} for floor, (_, pads) in first[3].items()]
        assert G.verify_edges(session, lines, edges, {here: prefix}) == len(edges) and all(edge['verified'] for edge in edges)
        paths = G.shortest(floors, edges, here)
        assert all(paths[edge['to']] == {'ticks': edge['ticks'], 'path': [here, edge['to']]} for edge in edges)
        elsewhere = next(floor for floor in floors if floor != edges[0]['to'])
        try:
            G.verify_edges(session, lines, [dict(edges[0], to=elsewhere)], {here: prefix})
        except ValueError as error:
            assert 'does not land on its floor' in str(error)
        else:
            raise AssertionError('an edge to a floor its route does not land on was verified')
        # A build from the start, for its report alone. Whether a search leaves the spawn pit turns on its seed and
        # takes up to a million program ticks: how well one searches is not this test's.
        settings = SimpleNamespace(workers=3, seed=7, branches=16, snapshot_cap=600, max_program_ticks=3000,
                                   minutes=2, max_floors=1, learn_guide=True, movement_options=True,
                                   movement_limit=120, launch_pool=True, launch_cap=64, approach_pool=True,
                                   approach_cap=64)
        report = G.build(session, settings, log=lambda *_: None)
        assert G.FloorGraph(report).matches(lines) and [search['floor'] for search in report['searches']] == [spawn]
        try:
            Search(session, workers=1, seed=7, graph=G.FloorGraph(dict(report, origin='other-mode')))
        except ValueError as error:
            assert 'another origin' in str(error)
        else:
            raise AssertionError('search accepted a floor graph from another origin')
        assert report['spawn_floor'] == spawn and report['verified_edges'] == len(report['edges'])
        assert report['shortest_from_spawn'][str(spawn)]['ticks'] == 0
        for edge in report['edges']:
            assert edge['from'] == spawn and str(edge['to']) in report['shortest_from_spawn']
    summary = {'passed': True, 'spawn_floor': spawn, 'launch_floor': here, 'prefix_ticks': len(prefix),
               'floors': len(floors), 'rounds': first[0], 'cells': first[2],
               'landings': {str(f): t for f, (t, _) in first[3].items()},
               'verified_edges': len(edges), 'build_reached': report['reached']}
    if args.report:
        args.report.write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps(summary))


if __name__ == '__main__':
    main()
