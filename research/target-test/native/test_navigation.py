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
from navigation import Continuation, GroundTravel, Maneuver, Phase, refine


def grounded_travel(server, origin, state):
    dash = GroundTravel('dash', 1, 0, 90, 4, 6, 0).program(origin, state, 120)
    result = server.programs([dash])[0]
    assert not isinstance(result, R.RouteExecutionError), result
    assert result.motions.get(20) and not any(result.motions.get(i) for i in (24, 25, 26, 27, 28))
    assert server.branches([result.pads])[0] == result.state, 'dash replay'
    with server.keep() as air:
        air.step((origin.pad(('X',)),) * (round(state['jumpsquat']) + 10))
        assert air.state['ground_or_air']
        programs = [GroundTravel(kind, 1, 0, 90, 4, 6, 0).program(origin, air.state, 120)
                    for kind in ('land', 'waveland')]
        results = air.programs(programs)
        for result in results:
            assert not isinstance(result, R.RouteExecutionError), result
            assert result.motions.get(20), ('landing did not continue to dash', result)
            assert not any(result.motions.get(i) for i in (24, 25, 26, 27, 28)), 'landing added a jump'
            assert air.branches([result.pads])[0] == result.state, 'landing continuation replay'
        assert results[1].motions.get(236) and results[1].motions.get(43), 'waveland not executed'
    score = lambda s: -s['position'][1]
    def generations():
        memory, reports = [], []
        for seed in (17, 18, 19):
            reports.append(refine(server.programs, origin, state, 1, 32, 120,
                                  random.Random(seed), score, composable=True, memory=memory))
            assert 0 < len(memory) <= 8
            for _, arrival in memory:
                assert not arrival['terminal']
        return reports, memory
    first, again = generations(), generations()
    assert first == again, 'persistent refinement not deterministic'
    return {'dash':True, 'land_then_dash':True, 'waveland_then_dash':True, 'persistent_generations':3}


def composable(server, origin, state):
    """Observe real input effects, including a continuation with no aerial jump.
    The same compiler must work on grounded and already airborne snapshots.
    """
    options = [Continuation(1, side * 80, (Phase('dodge', 8, side * 40),),
                            16, 0, (0, 0), bool(state['can_wall_jump'])) for side in (-1, 1)]
    programs = [o.program(origin, state, 120) for o in options]
    results = server.programs(programs)
    for result in results:
        assert not isinstance(result, R.RouteExecutionError), result
        assert result.motions.get(236), 'ground jump + dodge did not execute'
        assert not (result.motions.get(27) or result.motions.get(28)), 'unrequested aerial jump'
        assert server.branches([result.pads])[0] == result.state, 'composable replay'
    with server.keep() as airborne:
        airborne.step((origin.neutral(),))
        airborne.step((origin.pad(('X',), stick=(-80, 0)),) * (round(state['jumpsquat']) + 2))
        assert airborne.state['ground_or_air'], 'test did not reach an airborne state'
        option = replace(options[0], phases=(Phase('dodge', 0, 0),))
        immediate = airborne.programs([option.program(origin, airborne.state, 120)])[0]
        assert not isinstance(immediate, R.RouteExecutionError), immediate
        assert immediate.motions.get(236) and not immediate.motions.get(27), 'immediate airborne dodge'
        assert len(immediate.pads) <= 18, 'unrequested run-up/delay'
        assert airborne.branches([immediate.pads])[0] == immediate.state
    rng = random.Random(7)
    candidates = [Continuation.sample(state, side, rng) for side in (-1, 1) for _ in range(16)]
    mutated = [c.mutate(rng) for c in candidates for _ in range(8)]
    assert any(a.kind != b.kind for a in candidates for b in [a.mutate(rng)]), 'structure never mutated'
    assert any(0 < abs(p.drift) < 80 for c in mutated for p in c.phases), 'no partial drift'
    score = lambda s: -s['position'][1]
    first = refine(server.programs, origin, state, 1, 32, 120, random.Random(11), score, composable=True)
    again = refine(server.programs, origin, state, 1, 32, 120, random.Random(11), score, composable=True)
    assert first == again and len(first[0]) == 32, 'composable refinement reproducibility'
    return {'direct_dodges': len(results) + 1, 'refinement_branches': len(first[0])}


def transfer(session, origin):
    """The same observations and exact replay contract on a mismatch pairing.
    Neither proposals nor checks contain pairing-specific positions or timings.
    """
    rng = random.Random(7)
    with R.RouteServer(session) as server:
        state = server.step((origin.neutral(),) * 110)
        programs = [proposal.sample(state, side, rng).program(origin, state, 120)
                    for proposal in (Maneuver, Continuation, GroundTravel) for side in (-1, 1) for _ in range(8)]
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
        composed = composable(server, origin, state)
        travel = grounded_travel(server, origin, state)
    result = {'passed': True, 'motions': dict(motions), 'refinement_branches': 16,
              'composable': composed, 'grounded_travel':travel}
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
