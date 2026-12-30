#!/usr/bin/env python3
"""Fork snapshots: a branch resumed from a snapshot prints exactly what the
uninterrupted cold run prints after that tick, including object order and RNG;
repeated branches are identical; batched branches equal single ones; a native
stop inside a branch leaves the snapshot intact. Kept snapshots (random access)
branch exactly as the server does from the same tick, keep further snapshots, hash
equal states equally whatever path reached them, and survive a native stop in a
keep. The binary step reply decodes to the JSON one. A program's held inputs, replayed as a branch, reach its state, and a step
waiting for a condition stops on the first tick it holds."""
import argparse
from dataclasses import replace
import json
from pathlib import Path

import route as R

# Articles (Peach), stage-object items (Ice Climbers), a plain moveset (Fox),
# and Link's bombs.
FIGHTERS = ('fox', 'peach', 'ice-climbers', 'link')
# Each check replays its route cold from the start, so it covers a tour's
# opening, which holds Peach's turnip pull and Link's bombs. The Ice Climbers'
# forty ice blocks exist from the start and make every observed tick large.
WINDOW = 1400
WINDOWS = {'ice-climbers': 600}
# Where no capture is held, registered runs with the like in them: turnips, ice blocks and flippers,
# sausages, and a plain moveset.
REGISTERED = ('peach@luigi:ibg', 'ice-climbers@luigi:plain:seed=0x9e3779b1', 'game-and-watch@ganondorf:ibg', 'bowser@ice-climbers')


def window(origin):
    name = next((n for n in FIGHTERS if origin.id.startswith(n + '-')), None)
    return origin.recorded.pads[:WINDOWS.get(name, WINDOW)]


def after_tick(stdout, tick):
    """Everything a cold run prints after tick's eight-row group; lines a tick
    prints while it runs (motion transitions) precede its integrated_tick row."""
    lines = stdout.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(b'{"integrated_tick":%d,' % tick))
    return lines[start + 8:]


def cold(session, route):
    try:
        return session.run(route).stdout, None
    except R.RouteExecutionError as error:
        return error.stdout, error.stderr.splitlines()[0]


def check(session, origin):
    recorded = window(origin)
    points = sorted({30, 120, len(recorded) // 2})
    rows, colds = [], {}
    with R.RouteServer(session, observe=True) as server:
        for tick in points:
            server.step(recorded[server.tick:tick])
            delayed = recorded[:tick] + (origin.neutral(),) * 30 + recorded[tick:]
            for name, pads in (('recorded', recorded), ('delayed', delayed), ('recorded', recorded)):
                server.observed.clear()
                server.push()
                try:
                    server.step(pads[tick:])
                    stop = None
                except R.RouteExecutionError as error:
                    stop = error.stderr.splitlines()[0]
                    assert server.depth == 0 and server.tick == tick, 'snapshot lost after a native stop'
                else:
                    server.pop()
                if pads not in colds:
                    colds[pads] = cold(session, R.Route(origin.id, pads))
                expected, expected_stop = colds[pads]
                assert stop == expected_stop, (origin.id, tick, name, stop, expected_stop)
                assert server.observed == after_tick(expected, tick), (origin.id, tick, name)
                rows.append({'tick': tick, 'branch': name, 'lines': len(server.observed),
                             'native_stop': stop.decode() if stop else None})
            # One batched request gives each branch the state or stop its own push/step/pop gave.
            singles = []
            for pads in (recorded, delayed):
                try:
                    singles.append(server.branch(pads[tick:]))
                except R.RouteExecutionError as error:
                    singles.append(error.stderr.splitlines()[0])
            batched = [value if isinstance(value, dict) else value.stderr.splitlines()[0]
                       for value in server.branches([recorded[tick:], delayed[tick:]])]
            assert batched == singles and server.tick == tick, (origin.id, tick, 'batched branches')
    rows.append(check_kept(session, origin, points))
    rows.append(check_programs(session, origin))
    return rows


def check_programs(session, origin):
    recorded, neutral = origin.recorded.pads, origin.neutral()
    jump, dodge = origin.pad(('X',)), origin.pad(('L',), stick=(57, -57), triggers=(140, 0))
    programs = {'apex': [R.Step(jump, 1, 1), R.Step(neutral, 1, 90, 'falling')],
                'waveland': [R.Step(jump, 4, 4), R.Step(neutral, 0, 90, 'near-floor', 4.0), R.Step(dodge, 1, 1)],
                'wall': [R.Step(origin.pad(stick=(80, 0)), 0, 40, 'wall'), R.Step(origin.pad(stick=(-80, 0)), 1, 1)],
                'actionable': [R.Step(neutral, 0, 60, 'actionable'), R.Step(jump, 1, 1)]}
    with R.RouteServer(session) as server:
        server.step(recorded[:120])
        results = server.programs(list(programs.values()))
        for (name, _), (state, pads) in zip(programs.items(), results):
            again = server.branches([pads])[0]
            assert again['hash'] == state['hash'], (origin.id, name, 'program inputs replay differently')
        state, pads = results[0]
        before = server.branches([pads[:-1]])[0]
        if state['ground_or_air'] == 1 and len(pads) > 2:
            assert state['velocity'][1] < 0 <= before['velocity'][1], (origin.id, 'falling step stopped late')
        # An immediately true wait must leave its unspent budget for the action.
        here = 'airborne' if server.state['ground_or_air'] else 'grounded'
        opposite = 'grounded' if here == 'airborne' else 'airborne'
        cases = [
            R.Program((R.Step(neutral, 0, 90, here), R.Step(jump, 1, 1)), 48),
            R.Program((R.Step(neutral, 0, 0, opposite), R.Step(jump, 1, 1)), 48),
            R.Program((R.Step(neutral, 0, 0, opposite), R.Step(jump, 1, 1)), 48, False),
            R.Program((R.Step(neutral, 3, 3), R.Step(jump, 1, 1)), 3),
            R.Program((R.Step(neutral, 9, 9),), 3),
            R.Program((R.Step(neutral, 1, 1, 'target-broke'), R.Step(jump, 1, 1)), 48),
        ]
        checked = server.programs(cases)
        assert checked[0].durations == (0, 1) and checked[0].stop == 'complete'
        assert checked[1].durations == (0, 0) and checked[1].stop == 'timeout'
        assert checked[2].durations == (0, 1) and checked[2].stop == 'complete'
        assert checked[3].durations == (3, 0) and checked[3].stop == 'budget'
        assert checked[4].durations == (3,) and checked[4].stop == 'budget'
        # The target may already have an attack approaching it at this prefix;
        # use the observed mask to judge timeout at the last allowed wait tick.
        expected = 'complete' if checked[5].state['broken_targets'] != server.state['broken_targets'] else 'timeout'
        assert checked[5].stop == expected, (origin.id, checked[5])
        with server.keep() as kept:
            repeated = kept.programs(cases)
        for got, again in zip(checked, repeated):
            assert got == again, (origin.id, 'bounded kept program')
            replay = server.branches([got.pads])[0] if got.pads else server.state
            assert replay['hash'] == got.state['hash'], (origin.id, 'bounded program replay')
        # Observation must change neither execution nor batch isolation. Include
        # zero-tick timeouts, exact budget stops and conditional continuations.
        observed = server.programs([replace(p, checkpoints=True) for p in cases] + cases)
        for index, result in enumerate(observed):
            assert replace(result, checkpoints=()) == checked[index % len(cases)]
            ticks = [s['tick'] for s in result.checkpoints]
            assert ticks == sorted(set(ticks))
            for arrival in result.checkpoints:
                replay = server.branches([result.pads[:arrival['tick'] - server.tick]])[0]
                assert replay == arrival, (origin.id, 'checkpoint replay')
        # Retain every actual target break, even between throttled movement
        # observations. Compare with an independent frame-by-frame traversal.
        from search import steps_of
        segment = recorded[120:320]
        program = R.Program(steps_of(segment), len(segment), checkpoints=True)
        result = server.programs([program])[0]
        actual, mask = [], server.state['broken_targets']
        with server.keep() as walker:
            for pad in result.pads:
                arrival = walker.step((pad,))
                if arrival['broken_targets'] != mask:
                    actual.append((arrival['tick'], arrival['broken_targets']))
                mask = arrival['broken_targets']
        seen, mask = [], server.state['broken_targets']
        for arrival in result.arrivals():
            if arrival['broken_targets'] != mask:
                seen.append((arrival['tick'], arrival['broken_targets']))
            mask = arrival['broken_targets']
            replay = server.branches([result.pads[:arrival['tick'] - server.tick]])[0]
            assert replay == arrival, (origin.id, 'recorded checkpoint replay')
        assert seen == actual, (origin.id, 'missed target-break checkpoint')
        # A terminal outcome interrupts the rest of the program and is replayable;
        # a bounded case (a moveset tour) has no outcome to interrupt with.
        if not origin.captured or json.loads(origin.case_path.read_text())['endpoint']['kind'] == 'terminal':
            with server.keep(recorded[120:-10]) as finish:
                final = finish.programs([R.Program(steps_of(recorded[-10:]) + [R.Step(neutral, 60, 60)],
                                                  R.MAX_TICKS - finish.tick, checkpoints=True)])[0]
                assert final.state['terminal'] and final.stop == 'terminal', origin.id
                assert finish.branches([final.pads])[0]['hash'] == final.state['hash']
                assert all(s['tick'] < final.state['tick'] for s in final.checkpoints)
                # Both step replies refuse a step after the end the same way.
                with finish.keep() as by_json, finish.keep() as by_record:
                    assert by_record.step(final.pads, binary=True) == by_json.step(final.pads)
                    for snapshot, binary in ((by_json, False), (by_record, True)):
                        try:
                            snapshot.step(recorded[:1], binary=binary)
                        except ValueError as error:
                            assert str(error) == 'run already ended', (origin.id, binary)
                        else:
                            raise AssertionError((origin.id, binary, 'a step after the end did not fail'))
    return {'programs': {name: len(pads) for name, (_, pads) in zip(programs, results)}}


def check_kept(session, origin, points):
    recorded = window(origin)
    delayed = lambda tick: recorded[:tick] + (origin.neutral(),) * 30 + recorded[tick:]
    stops = 0
    with R.RouteServer(session) as server:
        root = server.keep()
        assert root.tick == 0 and root.state['hash'] == server.state['hash'], 'root snapshot differs'
        previous = root
        for tick in points:
            kept = previous.keep(recorded[previous.tick:tick])
            server.step(recorded[server.tick:tick])
            assert kept.state == dict(server.state, route_server='state'), (origin.id, tick, 'kept state')
            direct = root.keep(recorded[:tick])
            assert direct.state['hash'] == kept.state['hash'], (origin.id, tick, 'path-dependent hash')
            # The item list agrees with the state's counts, on the server and a snapshot.
            for items, state in ((server.items(), server.state), (direct.items(), direct.state)):
                assert len(items) == state['items'], (origin.id, tick, 'item count')
                assert sum(item[7] for item in items) == state['own_items'], (origin.id, tick, 'own items')
            # The binary step ('T') decodes to the JSON step's dict, floats included.
            with root.keep() as by_record:
                assert by_record.step(recorded[:tick], binary=True) == direct.state, (origin.id, tick, 'binary state')
            direct.close()
            families = [recorded[tick:tick + 60], delayed(tick)[tick:]]
            mine = [v if isinstance(v, dict) else v.stderr.splitlines()[0] for v in kept.branches(families)]
            theirs = [v if isinstance(v, dict) else v.stderr.splitlines()[0] for v in server.branches(families)]
            assert mine == theirs, (origin.id, tick, 'kept branches')
            stops += sum(not isinstance(v, dict) for v in mine)
            try:
                kept.keep(delayed(tick)[tick:]).close()
            except R.RouteExecutionError:
                assert kept.branches([recorded[tick:tick + 1]])[0]['tick'] == tick + 1, 'keeper lost after a stop'
            if previous is not root:
                previous.close()
            previous = kept
        previous.close()
        root.close()
    return {'kept_points': list(points), 'kept_native_stops': stops}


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
    print(json.dumps({'passed': True, 'origins': list(report)}))


if __name__ == '__main__':
    main()
