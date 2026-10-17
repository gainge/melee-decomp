#!/usr/bin/env python3
"""Original death cleanup while holding an item: exact search reproducer.

Peach's turnip lifecycle is in scope, and the original cleanup releases a held
item before the stock ends. Replay the failing program twice, resolve it to
ordinary pads, check the item leaves the course on the death tick with the
original RNG sequence, and compare complete observations across builds. The
frozen pre-fix build may additionally prove it rejected this exact state.
This is native regression evidence, not a captured reference.
"""
import argparse
import json
from pathlib import Path

import route as R


FIXTURE = Path(__file__).with_name('item-death-regression.json')
OLD_STOP = b'native: unsupported original failure cleanup state'


def observations(stdout):
    ticks, current = {}, None
    for line in stdout.splitlines():
        row = json.loads(line)
        if 'integrated_tick' in row:
            current = row['integrated_tick']
            ticks[current] = {'state': row}
        elif current is not None and 'course_tick' in row:
            ticks[current]['items'] = row['items']
    return ticks


def check(session, case, baseline=None):
    prefix = tuple(R.Pad.from_hex(pad) for count, pad in case['prefix']
                   for _ in range(count))
    spec = case['program']
    program = R.Program(tuple(R.Step(**dict(s, pad=R.Pad.from_hex(s['pad'])))
                              for s in spec['steps']),
                        spec['limit'], spec['abort_on_timeout'])
    with R.RouteServer(session) as server:
        server.step(prefix)
        result = server.programs([program])[0]
        if isinstance(result, R.RouteExecutionError):
            raise result
        assert result == server.programs([program])[0], 'branch repeat differs'
        assert result.state == server.branches([result.pads])[0], 'pad replay differs'
        assert result.stop == 'terminal' and result.state['outcome'] == 4, result.stop
        assert result.state['stock'] == 0 and result.state['own_items'] == 0, result.state
    route = R.Route(session.origin.id, prefix + result.pads)
    run = session.run(route)
    ticks = observations(run.stdout)
    death, kind = case['death_tick'], case['held_item_kind']
    assert max(ticks) == result.state['tick'] == death + 1
    before, after = ticks[death - 1], ticks[death]
    # The held item exists until the death tick and is released on it, with
    # the stock ending on the following tick.
    assert any(item['kind'] == kind for item in before['items']), before['items']
    assert not any(item['kind'] == kind for item in after['items']), after['items']
    assert before['state']['motion_id'] != 0 and after['state']['motion_id'] == 0
    assert before['state']['match_outcome'] == 0 and ticks[death + 1]['state']['match_outcome'] == 4
    assert [ticks[t]['state']['rng_seed'] for t in (death - 1, death, death + 1)] == \
        case['rng_before_death_terminal'], 'death RNG changed'
    if baseline is not None:
        try:
            baseline.run(route)
        except R.RouteExecutionError as error:
            assert error.stderr.splitlines()[0] == OLD_STOP, error.stderr
            assert max(observations(error.stdout)) == death - 1
            assert run.stdout.startswith(error.stdout), 'pre-fix observations changed'
        else:
            raise AssertionError('frozen build did not reach its cleanup guard')
    return run.stdout, dict(death_tick=death, terminal_tick=death + 1, held_item_kind=kind, outcome=4)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--compare-executable', type=Path)
    parser.add_argument('--baseline-executable', type=Path)
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    fixture = json.loads(FIXTURE.read_text())
    expected, runs = None, {}
    for executable in [args.executable] + ([args.compare_executable] if args.compare_executable else []):
        streams, report = {}, {}
        for case in fixture['cases']:
            origin = R.Origin(R.ROOT / case['case'])
            assert origin.id == case['origin']
            baseline = (R.RouteSession(args.baseline_executable, args.asset_root, origin)
                        if args.baseline_executable else None)
            try:
                with R.RouteSession(executable, args.asset_root, origin) as session:
                    streams[case['name']], report[case['name']] = check(session, case, baseline)
            finally:
                if baseline is not None:
                    baseline.close()
        if expected is not None:
            assert streams == expected, 'optimized/sanitized observations differ'
        expected = streams
        runs[str(executable)] = report
    result = dict(passed=True, runs=runs,
                  baseline_compared=args.baseline_executable is not None,
                  cross_build_compared=args.compare_executable is not None)
    if args.report:
        args.report.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
