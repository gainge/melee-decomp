#!/usr/bin/env python3
"""Native grounded-window regression on the qualified Mario alcove route.

The route is a test fixture, not search policy. Windows and replacement inputs
are discovered without specifying its coordinates or edit boundaries.
"""
import argparse
import json
from pathlib import Path

import route as R
import shortcuts as S
from dtm_intake import ROOT



def state(tick=0, **changes):
    value = {'tick': tick, 'terminal': False, 'outcome': 0, 'input_disabled': 0,
             'ground_or_air': 0, 'motion_id': 14, 'allow_interrupt': 1,
             'broken_targets': 0, 'break_order': '0', 'match_frames': tick,
             'position': [0, 0], 'velocity': [0, 0], 'facing': 1}
    value.update(changes)
    return value


def contracts():
    assert S.grounded(state())
    for motion in (24, 42, 43, 29, 347):
        assert not S.grounded(state(motion_id=motion)), motion
    assert not S.grounded(state(input_disabled=1))
    assert not S.grounded(state(terminal=True))
    rows = [state(i, ground_or_air=int(8 <= i < 40), motion_id=29 if 8 <= i < 40 else 14)
            for i in range(65)]
    assert S.windows(rows, 2) and len(S.windows(rows, 2)) <= 2
    split = [dict(s, broken_targets=64, break_order='7') if s['tick'] >= 40 else s for s in rows]
    assert all(w.end < 40 or w.start >= 40 for w in S.windows(split, 4)), 'lost target progress'
    # Goal time/order belongs to the actual break checkpoint, even if a later
    # checkpoint contains additional progress or a failure.
    first = state(12, broken_targets=64, break_order='7')
    late = state(20, broken_targets=65, break_order='71')
    assert S.first_success([state(10), first, late], 6, (6,)) is first
    assert S.first_success([state(10), first, late], 6, (6, 0)) is None
    assert S.first_success([state(10), state(12, broken_targets=65, break_order='17')], 6, (6,)) is None
    assert S.first_success([state(20)], 6, (6,)) is None
    assert S.first_success([state(20, terminal=True, outcome=5)], None, ()) is None
    complete = state(20, terminal=True, outcome=6)
    assert S.first_success([complete], None, ()) == complete


def long_suffix(session, original):
    """More than 256 input runs must preserve state and the route's completion."""
    neutral, tiny = session.origin.neutral(), session.origin.pad(stick=(1, 0))
    pads = original.pads + (neutral, tiny) * 150
    assert len(S.steps(pads)) > R.PROGRAM_STEPS
    with R.RouteServer(session) as server:
        result = S.Evaluator.long_program(server, pads)
        ordinary = server.branches([pads])[0]
        assert not isinstance(result, R.RouteExecutionError), result
        assert not isinstance(ordinary, R.RouteExecutionError), ordinary
        assert result.state == ordinary, 'chunked suffix diverged from ordinary input replay'
        assert result.pads == pads[:ordinary['tick']], 'chunking changed inputs'
        # The goal is the route's own completion, in the order it broke the targets.
        hit = S.first_success(result.arrivals(), None, S.order_of(ordinary))
        assert hit is not None and hit['tick'] == len(original.pads), 'chunking lost the goal checkpoint'
        # Also cross the chunk boundary before any target event, with two
        # physically neutral but distinct raw inputs from an exact prefix.
        with server.keep(original.pads[:85]) as start:
            alternating = (neutral, tiny) * 150
            chunked = S.Evaluator.long_program(start, alternating)
            plain = start.branches([alternating])[0]
            assert not isinstance(chunked, R.RouteExecutionError), chunked
            assert not isinstance(plain, R.RouteExecutionError), plain
            assert chunked.state == plain and chunked.pads == alternating
    return {'passed': True, 'input_runs': len(S.steps(pads)), 'goal_tick': hit['tick'],
            'final_tick': ordinary['tick'], 'neutral_input_runs': 300}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--report', type=Path)
    parser.add_argument('--route-output', type=Path)
    parser.add_argument('--workers', type=int, default=2)
    parser.add_argument('--repeat', action='store_true', help='compare deterministic results with one worker')
    args = parser.parse_args()
    assert all(p is None or not p.exists() for p in (args.report, args.route_output)), 'preserve existing outputs'
    assert 1 <= args.workers <= 4, 'keep experiments at four workers or fewer'
    contracts()
    origin = R.completing_origin('fox')
    if origin is None:
        print('skip: no completing Fox case')
        return
    with R.RouteSession(args.executable, args.asset_root, origin) as session:
        report = long_suffix(session, origin.recorded)
    report['origin'] = origin.id
    if args.report:
        args.report.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))

if __name__ == '__main__':
    main()
