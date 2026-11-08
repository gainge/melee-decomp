#!/usr/bin/env python3
"""Navigation puzzles: Fox's recording cuts into one puzzle per break with the
human's ticks as the reference; a short search on the quickest one is
reproducible for its seed with the defaults and without the pools, judges its
opening on the breaks after the prefix, and a solving route replays from the
origin to a state with the goal broken at the tick it reported."""
import argparse
import json
from pathlib import Path

import route as R
from puzzles import recorded_puzzles
from search import Search

ROUNDS = 12


MIN_REFERENCE_TICKS = 60


def run(session, puzzle, **ablation):
    prefix = tuple(R.Pad.from_hex(text) for text in puzzle['prefix'])
    with Search(session, workers=3, seed=7, branches=16, prefix=prefix, goal=puzzle['goal'], **ablation) as search:
        assert search.root.tick == len(prefix), 'root is not at the prefix'
        assert search.archive.allowed(search.root.state), 'the prefix state breaks its own opening'
        assert search.archive.order == (puzzle['goal'],), 'the goal is not the implied opening'
        for _ in range(ROUNDS):
            search.round()
            if search.solved is not None:
                break
        for cell in search.retained_cells():
            assert search.archive.allowed(cell.state), 'archived state broke another target first'
            assert not cell.state['broken_targets'] >> puzzle['goal'] & 1 or cell.tick >= search.bound()
        if search.solved is not None:
            tick, pads, state = search.solved
            with search.root.keep(pads) as replayed:
                assert replayed.state['hash'] == state['hash'] and replayed.tick == tick, 'solving route replay'
            route = search.route(pads)
            assert route.pads[:len(prefix)] == prefix and len(route.pads) == tick
        return (search.report(), search.solved[0] if search.solved else None, len(search.archive.correction),
                search.route(search.solved[1]).to_json() if search.solved else None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    origin = R.completing_origin('fox')
    if origin is None:
        print('skip: no qualified Fox case')
        return
    with R.RouteSession(args.executable, args.asset_root, origin) as session:
        puzzles = recorded_puzzles(session, origin)
        assert len(puzzles) == 10 and sorted(p['goal'] for p in puzzles) == list(range(10)), puzzles
        assert all(p['reference_ticks'] > 0 for p in puzzles)
        # References telescope to the last break's tick, inside the recording.
        assert sum(p['reference_ticks'] for p in puzzles) <= len(origin.recorded.pads)
        # The shortest leg that needs movement: a leg of a few ticks is solved
        # before either side pool is drawn from.
        puzzle = min((p for p in puzzles if p['reference_ticks'] >= MIN_REFERENCE_TICKS),
                     key=lambda p: p['reference_ticks'])
        first, again = run(session, puzzle), run(session, puzzle)
        assert first == again, 'puzzle search is not reproducible for its seed and worker count'
        assert first[0]['approach_picks'] > 0 and first[0]['launch_picks'] > 0
        no_pools = dict(approach_pool=False, launch_pool=False)
        bare, repeated = run(session, puzzle, **no_pools), run(session, puzzle, **no_pools)
        assert bare == repeated and bare[0]['approach_picks'] == bare[0]['launch_picks'] == 0, 'pool-free puzzle reproducibility'
        report, solved, corrections, found = first
        route = R.Route.from_json(found) if found else None
        if solved is not None:
            # A fresh server from the origin reaches the goal at the reported tick.
            with R.RouteServer(session) as server:
                state = server.step(route.pads)
            assert state['tick'] == solved and state['broken_targets'] >> puzzle['goal'] & 1, 'origin replay'
    summary = {'passed': True, 'puzzle': puzzle['name'], 'reference_ticks': puzzle['reference_ticks'],
               'solved_tick': solved, 'solved_ticks': report['solved_ticks'], 'cells': report['cells'],
               'branches': report['branches'], 'corrections': corrections, 'native_stops': report['native_stops'],
               'approach_picks': report['approach_picks'], 'launch_picks': report['launch_picks'],
               'pool_free_solved_tick': bare[1]}
    if args.report:
        args.report.write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps(summary))


if __name__ == '__main__':
    main()
