#!/usr/bin/env python3
"""Native grounded-window regression on the qualified Mario alcove route.

The route is a test fixture, not search policy. Windows and replacement inputs
are discovered without specifying its coordinates or edit boundaries.
"""
import argparse
import hashlib
import json
from pathlib import Path

import route as R
import shortcuts as S
from dtm_intake import ROOT

FIXTURE = ROOT / 'research/target-test/local/routes/mario-fox-wall-guide-entry-01/route.json'
CASE = ROOT / 'research/target-test/local/phase5/mario-on-fox-nav-cal-01-case/case.json'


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


def native(session, original, workers):
    before = original.sha256()
    result, report = S.optimize(session, original, goal=6, workers=workers,
                                max_windows=8, candidates=128, seed=0,
                                progress=lambda e: print(json.dumps(e), flush=True))
    assert report['edits'], 'no native-verified Mario shortcut found'
    assert report['final']['tick'] < report['initial']['tick']
    assert report['final']['broken_targets'] == 64 and report['order'] == [6]
    assert report['native_calls'] <= 2 * report['max_windows'] * report['candidates']
    assert original.sha256() == before and original.pads[:report['edits'][0]['start']] == result.pads[:report['edits'][0]['start']]
    assert all(e['cold_verified'] for e in report['edits'])
    assert any(w['airborne'] for w in report['windows']), 'did not examine an airborne excursion'
    # Replay a real rejected candidate with the ORIGINAL preserved suffix.
    # A better endpoint heuristic score does not imply this suffix still works.
    a = report['edits'][0]['start']
    rejection = next(w['rejection_example'] for w in report['windows'] if w['start'] == a)
    assert rejection and rejection['endpoint_cost'] <= report['edits'][0]['endpoint_cost']
    rejected_route = R.Route.from_json(rejection['route'])
    stops = []
    with S.Evaluator(session, original.pads[:a], 1, stops) as evaluator:
        misleading = evaluator.evaluate([rejected_route.pads[a:]], 'suffix')[0]
        assert not isinstance(misleading, R.RouteExecutionError), misleading
        assert S.first_success(misleading.arrivals(), 6, (6,)) is None, 'endpoint similarity accepted a failed suffix'
        assert S.public_state(misleading.state) == rejection['state'], 'rejected suffix did not replay'
        # Keep a deliberately constructed native error's exact input reproducer.
        failed = (session.origin.neutral(),) * 3
        evaluator.record(R.RouteExecutionError(7, b'out', b'test diagnostic'), failed, 'test')
        saved = R.Route.from_json(stops[-1]['route'])
        assert saved.pads == original.pads[:a] + failed and saved.sha256() == stops[-1]['route_sha256']
        assert stops[-1]['returncode'] == 7 and stops[-1]['stderr'] == 'test diagnostic'
        evaluator.record(R.RouteExecutionError(7, b'out', b'test diagnostic'), failed, 'test')
        assert len(stops) == 1 and stops[0]['occurrences'] == 2
        for i in range(S.MAX_STOP_REPRODUCERS - 1):
            evaluator.record(R.RouteExecutionError(7, b'', str(i).encode()), failed, 'test')
        try:
            evaluator.record(R.RouteExecutionError(7, b'', b'overflow'), failed, 'test')
        except R.RouteExecutionError as error:
            assert R.Route.from_json(error.reproducer).pads == saved.pads
        else:
            raise AssertionError('distinct native stop discarded at reproducer cap')
    return result, report


def long_suffix(session, original):
    """More than 256 input runs must preserve state AND the first goal event."""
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
        hit = S.first_success(result.arrivals(), 6, (6,))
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
    fixture_hash = hashlib.sha256(FIXTURE.read_bytes()).hexdigest()
    origin = R.Origin(CASE)
    original = R.load_route(FIXTURE, origin)
    with R.RouteSession(args.executable, args.asset_root, origin) as session:
        chunk_report = long_suffix(session, original)
        result, report = native(session, original, args.workers)
        if args.repeat:
            again, second = native(session, original, 1)
            assert result == again and report['edits'] == second['edits'], 'worker count changed shortcut'
            assert report['work'] == second['work'], 'worker count changed simulated work'
    assert fixture_hash == hashlib.sha256(FIXTURE.read_bytes()).hexdigest(), 'original fixture changed'
    report.update(passed=True, repeated=args.repeat, endpoint_rejection=True,
                  error_reproducer=True, long_suffix=chunk_report)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        with args.report.open('x') as handle:
            handle.write(json.dumps(report, indent=2) + '\n')
    if args.route_output:
        args.route_output.parent.mkdir(parents=True, exist_ok=True)
        with args.route_output.open('x') as handle:
            handle.write(json.dumps(result.to_json()) + '\n')
    print(json.dumps({'passed': True, 'initial_tick': report['initial']['tick'],
                      'final_tick': report['final']['tick'], 'edits': report['edits'],
                      'work': report['work'], 'native_stops': len(report['native_stops'])}))


if __name__ == '__main__':
    main()
