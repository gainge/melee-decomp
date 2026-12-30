#!/usr/bin/env python3
"""The route arena against the fork server: states kept along a recorded route
are the server's own at the same ticks, whether kept from the origin or one from
another (their hashes equal, so the memory behind them is), and by whichever
worker; branches from a kept state end as the server's forks do, also after
branches that were stopped as the game stops itself; a program's end, stop and
checkpoints are the server's, asked for once or again; and a slot holds what it
held after everything run from it."""
import argparse
import json
import os
from pathlib import Path

import arena as A
import route as R

# As test_route_server: articles (Peach), stage-object items (Ice Climbers), a
# plain moveset (Fox) and Link's bombs, each of which allocates as it plays.
FIGHTERS = ('fox', 'peach', 'ice-climbers', 'link')
WINDOW = 1400
WINDOWS = {'ice-climbers': 600}
# Where no capture is held, registered runs with the like in them: turnips, ice blocks and flippers,
# sausages, and a plain moveset.
REGISTERED = ('peach@luigi:ibg', 'ice-climbers@luigi:plain:seed=0x9e3779b1', 'game-and-watch@ganondorf:ibg', 'bowser@ice-climbers')


def plain(state):
    return {key: value for key, value in state.items() if key != 'hash'}


def check(session, origin):
    name = next((n for n in FIGHTERS if origin.id.startswith(n + '-')), None)
    recorded = origin.recorded.pads[:WINDOWS.get(name, WINDOW)]
    points = sorted({30, 120, len(recorded) // 4, len(recorded) // 2, len(recorded) - 80})
    delayed = lambda tick: recorded[:tick] + (origin.neutral(),) * 30 + recorded[tick:]
    stops = pages = 0
    with A.Arena(session, workers=3, slots=64) as arena, R.RouteServer(session) as server:
        pages = arena.pages
        root = arena.keep()
        assert plain(root.state) == plain(dict(server.state, route_server='state')), (origin.id, 'origin')
        previous = root
        for tick in points:
            server.step(recorded[server.tick:tick])
            kept = arena.keep(recorded[previous.tick:tick], previous.slot)
            direct = arena.keep(recorded[:tick])
            assert plain(kept.state) == plain(dict(server.state, route_server='state')), (origin.id, tick, 'kept state')
            assert direct.state == kept.state, (origin.id, tick, 'path-dependent state')
            families = [recorded[tick:tick + 60], delayed(tick)[tick:tick + 200], recorded[tick:tick + 1], ()]
            theirs = server.branches(families[:3])
            # A stop in a branch, the game's own being few: the worker comes back from it to the slot's state.
            halted = arena.run([(b'S', kept.slot, [recorded[tick:tick + 40], ()])] * 3)
            assert all(reply == [(1, None), (1, None)] for reply in halted), (origin.id, tick, 'a stop asked for did not stop')
            stops += 6
            # Three requests at once: each goes to a worker of its own, from the one slot.
            for mine in arena.run([(b'B', kept.slot, families)] * 3):
                for (status, state), other in zip(mine, theirs):
                    if isinstance(other, R.RouteExecutionError):
                        assert status == 1 and state is None, (origin.id, tick, 'a stop the arena ran through')
                    else:
                        assert status == 0 and plain(state) == plain(other), (origin.id, tick, 'branch')
                assert mine[3] == (0, kept.state), (origin.id, tick, 'slot changed by its branches')
            stops += sum(isinstance(other, R.RouteExecutionError) for other in theirs)
            programs = [R.Program((R.Step(recorded[tick], 1, 1), R.Step(origin.neutral(), 0, 90, until)), 91, False, True)
                        for until in ('free', 'grounded', 'airborne', 'target-broke')]
            asked = arena.run([(b'N', kept.slot, programs)] * 2)
            assert asked[0] == asked[1], (origin.id, tick, 'a program sent as first packed is not the program')
            for (status, state, stop, marks), other in zip(asked[0], server.programs(programs)):
                if isinstance(other, R.RouteExecutionError):
                    assert status == 1, (origin.id, tick, 'a stop the arena ran a program through')
                    continue
                assert status == 0 and plain(state) == plain(other.state) and stop == other.stop, (origin.id, tick, 'program')
                seen = [mark for mark in marks if mark[0] < state['tick']] + [(state['tick'], state['broken_targets'])]
                assert seen == [(s['tick'], s['broken_targets']) for s in other.arrivals()], (origin.id, tick, 'checkpoints')
            with arena.keep((), kept.slot) as again:
                assert again.state == kept.state, (origin.id, tick, 'slot changed')
            direct.close()
            if previous is not root:
                previous.close()
            previous = kept
    # A freed slot keeps its pages and is the next one taken, whatever it held; past RETAIN of them, and all of them
    # when trimmed, their pages go back.
    with A.Arena(session, workers=2, slots=8) as arena:
        # (Where the host takes no page back, only which slots are counted as holding any.)
        held = lambda: os.fstat(arena._memory).st_blocks
        far, near = arena.keep(recorded[:points[-1]]), arena.keep(recorded[:points[0]])
        slot, known, full = far.slot, near.state, held()
        far.close()
        assert held() == full and arena._held == 1, (origin.id, 'a freed slot gave its pages back')
        again = arena.keep(recorded[:points[0]])
        assert again.slot == slot and again.state == known and arena._held == 0, (origin.id, 'a slot used again')
        ((_, state),), = arena.run([(b'B', again.slot, [()])])
        assert state == known, (origin.id, 'what a slot held before shows in it')
        again.close()
        near.close()
        arena.trim()
        low = held()
        assert (low < full or not A.GIVES_BACK) and arena._held == 0 and sorted(arena._free) == list(range(8)), (origin.id, 'a trimmed arena holds pages')
        retain, A.RETAIN = A.RETAIN, 1
        try:
            for park in [arena.keep(recorded[:tick]) for tick in points[:3]]:
                park.close()
            assert arena._held == 1 and (low < held() < full or not A.GIVES_BACK), (origin.id, 'more slots hold pages than may')
        finally:
            A.RETAIN = retain
        assert arena.keep(recorded[:points[0]]).state == known, (origin.id, 'a slot after its pages went back')
    # A job given a millisecond of processor time: stopped as a crash is, and the worker serves the next.
    session.environment['BTT_ARENA_JOB_MS'] = '1'
    try:
        with A.Arena(session, workers=1, slots=8) as arena:
            (first, _), second = arena.run([(b'B', A.ORIGIN, [(origin.neutral(),) * 400, ()])])[0]
            assert first == 1 and second[0] == 0 and plain(second[1]) == plain(root.state), (origin.id, 'a job past its time')
            stops += 1
    finally:
        del session.environment['BTT_ARENA_JOB_MS']
    return {'points': points, 'native_stops': stops, 'tracked_pages': pages}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    origins = {path: R.Origin(path) for path in R.origin_cases() if path.is_file()}
    chosen = [next((o for o in origins.values() if o.id.startswith(name + '-')), None) for name in FIGHTERS]
    if not all(chosen):
        if not args.asset_root.is_dir():
            print('skip: neither captured cases nor assets')
            return
        chosen = [R.open_start(name) for name in REGISTERED]
    results = R.map_origins(check, args.executable, args.asset_root, [o.case_path for o in chosen])
    report = dict(zip((o.id for o in chosen), results))
    if args.report:
        args.report.write_text(json.dumps({'passed': True, 'origins': report}, indent=2) + '\n')
    print(json.dumps({'passed': True, 'origins': report}))


if __name__ == '__main__':
    main()
