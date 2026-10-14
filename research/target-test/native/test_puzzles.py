#!/usr/bin/env python3
"""Navigation puzzles: Fox's recording cuts into one puzzle per break with the
human's ticks as the reference; a short search on the quickest one, binning by
velocity and learning the guide, is reproducible for its seed, judges its
opening on the breaks after the prefix, and a solving route replays from the
origin to a state with the goal broken at the tick it reported."""
import argparse
import json
from pathlib import Path

import route as R
from puzzles import recorded_puzzles
from search import Search

ROUNDS = 12


def run(session, puzzle, checkpoints=False, approach_pool=False, wall_aware_guide=False):
    prefix = tuple(R.Pad.from_hex(text) for text in puzzle['prefix'])
    with Search(session, workers=3, seed=7, branches=16, prefix=prefix, goal=puzzle['goal'],
                key_velocity=True, learn=True, checkpoints=checkpoints, approach_pool=approach_pool,
                wall_aware_guide=wall_aware_guide) as search:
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
    origin = next((R.Origin(p) for p in R.origin_cases() if p.is_file() and
                   json.loads(p.read_text())['id'] == 'fox-fox11-18'), None)
    if origin is None:
        print('skip: no qualified Fox case')
        return
    with R.RouteSession(args.executable, args.asset_root, origin) as session:
        puzzles = recorded_puzzles(session, origin)
        assert len(puzzles) == 10 and sorted(p['goal'] for p in puzzles) == list(range(10)), puzzles
        assert all(p['reference_ticks'] > 0 for p in puzzles)
        # References telescope to the last break's tick, inside the recording.
        assert sum(p['reference_ticks'] for p in puzzles) <= len(origin.recorded.pads)
        puzzle = min(puzzles, key=lambda p: p['reference_ticks'])
        first, again = run(session, puzzle), run(session, puzzle)
        assert first == again, 'puzzle search is not reproducible for its seed and worker count'
        checkpoint, repeated = run(session, puzzle, True), run(session, puzzle, True)
        assert checkpoint == repeated and checkpoint[0]['checkpoint_offers'] > 0, 'checkpoint puzzle reproducibility'
        approach, repeated = run(session, puzzle, approach_pool=True), run(session, puzzle, approach_pool=True)
        assert approach == repeated and approach[0]['approach_picks'] > 0, 'approach puzzle reproducibility'
        walls = run(session, puzzle, approach_pool=True, wall_aware_guide=True)
        repeated = run(session, puzzle, approach_pool=True, wall_aware_guide=True)
        assert walls == repeated and walls[0]['approach_picks'] > 0, 'wall-aware puzzle reproducibility'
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
               'checkpoint_solved_tick': checkpoint[1], 'checkpoint_offers': checkpoint[0]['checkpoint_offers'],
               'approach_solved_tick': approach[1], 'approach_picks': approach[0]['approach_picks'],
               'wall_aware_solved_tick': walls[1], 'wall_aware_approach_picks': walls[0]['approach_picks']}
    if args.report:
        args.report.write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps(summary))


if __name__ == '__main__':
    main()
