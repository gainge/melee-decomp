#!/usr/bin/env python3
"""Compound movement really executes jumps/dodges, replays exactly, and its
local refinement is deterministic. Uses the qualified Fox origin, no seed route.
"""
import argparse
from collections import Counter
from dataclasses import replace
import json
from pathlib import Path
import random

import route as R
from navigation import Maneuver, refine


def transfer(session, origin):
    """The same observations and exact replay contract on a mismatch pairing.
    Neither proposals nor checks contain pairing-specific positions or timings.
    """
    rng = random.Random(7)
    with R.RouteServer(session) as server:
        state = server.step((origin.neutral(),) * 110)
        programs = [Maneuver.sample(state, side, rng).program(origin, state, 120)
                    for side in (-1, 1) for _ in range(24)]
        plain = server.programs(programs)
        observed = server.programs([replace(p, checkpoints=True) for p in programs])
        count = 0
        for expected, result in zip(plain, observed):
            assert not isinstance(expected, R.RouteExecutionError), expected
            assert not isinstance(result, R.RouteExecutionError), result
            assert replace(result, checkpoints=()) == expected, (origin.id, 'observation changed execution')
            for arrival in result.checkpoints:
                prefix = result.pads[:arrival['tick'] - server.tick]
                with server.keep(prefix) as checkpoint:
                    assert checkpoint.state == arrival, (origin.id, 'checkpoint replay')
                    remaining = result.pads[len(prefix):]
                    assert checkpoint.branches([remaining])[0] == result.state, (origin.id, 'checkpoint continuation')
                count += 1
        assert count, (origin.id, 'no intermediate arrivals observed')
        return {'branches': len(programs), 'checkpoints_replayed': count}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--report', type=Path)
    parser.add_argument('--transfer-origin', action='append', default=[],
                        help='additional qualified/calibrated pairing id for checkpoint replay')
    args = parser.parse_args()
    origin = next((R.Origin(p) for p in R.origin_cases() if p.is_file() and
                   json.loads(p.read_text())['id'] == 'fox-fox11-18'), None)
    if origin is None:
        print('skip: no qualified Fox origin')
        return
    with R.RouteSession(args.executable, args.asset_root, origin) as session, R.RouteServer(session) as server:
        state = server.step((origin.neutral(),) * 110)
        options = [Maneuver('double-dodge', side, 1, first, 10, 70, 1, 16, False)
                   for side in (-1, 1) for first in (5, 12, 20)]
        programs = [o.program(origin, state, 120) for o in options]
        motions = Counter()
        for outcome in server.programs(programs):
            assert not isinstance(outcome, R.RouteExecutionError), outcome
            motions.update(outcome.motions)
            assert server.branches([outcome.pads])[0]['hash'] == outcome.state['hash']
            # Independently count entries by replaying each frame. This catches
            # telemetry that counts requested inputs rather than executed moves.
            actual = Counter()
            previous = state['motion_id']
            with server.keep() as walker:
                for pad in outcome.pads:
                    motion = walker.step((pad,))['motion_id']
                    if motion != previous:
                        actual[motion] += 1
                    previous = motion
            assert actual == outcome.motions, (actual, outcome.motions)
        assert motions[25] + motions[26] > 0, 'no ground jump executed'
        assert motions[27] + motions[28] > 0, 'no double jump executed'
        assert motions[236] > 0, 'no air dodge executed'
        score = lambda s: -s['position'][1]
        with server.keep() as snapshot:
            first = refine(snapshot.programs, origin, state, 1, 16, 120, random.Random(7), score)
            again = refine(snapshot.programs, origin, state, 1, 16, 120, random.Random(7), score)
        assert first == again, 'movement refinement is not reproducible'
        assert len(first[0]) == len(first[1]) == 16
    result = {'passed': True, 'motions': dict(motions), 'refinement_branches': 16}
    from puzzles import find_origin
    result['transfer'] = {}
    for origin_id in args.transfer_origin:
        other = find_origin(origin_id)
        with R.RouteSession(args.executable, args.asset_root, other) as session:
            result['transfer'][origin_id] = transfer(session, other)
    if args.report:
        args.report.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
