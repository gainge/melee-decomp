#!/usr/bin/env python3
"""Mario cape retirement with pending effects: exact search reproducers.

The original item destructor cancels, rather than dispatches, queued effects.
These routes reach that branch during bottom death, before the accessory flush.
Check removal and failure timing, program replay, and complete cross-build
observations (including shared RNG). Optional frozen-build comparisons prove
the old guard is reached and successful routes keep identical observations.
This is native regression evidence, not a Dolphin qualification.
"""
import argparse
import json
from pathlib import Path

import route as R


FIXTURE = Path(__file__).with_name('item-effects-regression.json')
OLD_STOP = b'native: unsupported nonempty retiring item effects queue'
CAPE = 83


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


def check(session, fixture, baseline=None):
    streams, report = {}, {}
    for case in fixture['cases']:
        name, retirement = case['name'], case['retirement_tick']
        prefix = tuple(R.Pad.from_hex(pad) for count, pad in case['prefix']
                       for _ in range(count))
        spec = case['program']
        program = R.Program(tuple(R.Step(**dict(step, pad=R.Pad.from_hex(step['pad'])))
                                  for step in spec['steps']),
                            spec['limit'], spec['abort_on_timeout'])
        with R.RouteServer(session) as server:
            server.step(prefix)
            result = server.programs([program])[0]
            if isinstance(result, R.RouteExecutionError):
                raise result
            # Both the program and ordinary input replay must run the cleanup,
            # and branching must not mutate the parent's pending effect queue.
            again = server.programs([program])[0]
            assert result == again, (name, 'nondeterministic program')
            replay = server.branches([result.pads])[0]
            assert replay == result.state, (name, 'program/replay disagreement')
            assert result.stop == 'terminal', (name, result.stop)
            assert result.state['tick'] == retirement + 1, (name, result.state)
        route = R.Route(session.origin.id, prefix + result.pads)
        run = session.run(route)
        ticks = observations(run.stdout)
        before, after = ticks[retirement - 1], ticks[retirement]
        assert any(item['kind'] == CAPE for item in before['items']), name
        assert not any(item['kind'] == CAPE for item in after['items']), name
        assert before['state']['match_outcome'] == 0, name
        assert ticks[retirement + 1]['state']['match_outcome'] == 4, name
        # A flush can still remove the cape and end the stock while creating
        # particles that consume shared RNG. Pin cancellation's RNG sequence,
        # including the following tick, independently of cross-build equality.
        assert [ticks[t]['state']['rng_seed']
                for t in (retirement - 1, retirement, retirement + 1)] == \
            case['rng_before_retirement_terminal'], (name, 'retirement RNG changed')
        if baseline is not None:
            try:
                baseline.run(route)
            except R.RouteExecutionError as error:
                assert error.stderr.splitlines()[0] == OLD_STOP, (name, error.stderr)
                assert max(observations(error.stdout)) == retirement - 1, name
                assert run.stdout.startswith(error.stdout), (name, 'pre-fix prefix changed')
            else:
                raise AssertionError((name, 'frozen build did not reach the old guard'))
        streams[name] = run.stdout
        report[name] = {'retirement_tick': retirement, 'terminal_tick': max(ticks),
                        'outcome': ticks[max(ticks)]['state']['match_outcome']}
    return streams, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--compare-executable', type=Path)
    parser.add_argument('--baseline-executable', type=Path)
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--case', type=Path)
    parser.add_argument('--successful-route', type=Path)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    fixture = json.loads(FIXTURE.read_text())
    origin = R.Origin(args.case or R.ROOT / fixture['case'])
    assert origin.id == fixture['origin'], 'fixture requires its calibrated Mario/Fox origin'
    baseline = (R.RouteSession(args.baseline_executable, args.asset_root, origin)
                if args.baseline_executable else None)
    try:
        expected, report = None, {}
        for executable in [args.executable] + ([args.compare_executable] if args.compare_executable else []):
            with R.RouteSession(executable, args.asset_root, origin) as session:
                streams, cases = check(session, fixture, baseline)
                if args.successful_route:
                    route = R.load_route(args.successful_route, origin)
                    run = session.run(route)
                    assert len(observations(run.stdout)) == len(route.pads)
                    if baseline is not None:
                        assert baseline.run(route).stdout == run.stdout, 'successful route changed'
                    streams['successful_route'] = run.stdout
                    cases['successful_route'] = {'ticks': len(route.pads)}
                if expected is not None:
                    assert streams == expected, 'optimized/sanitized observations differ'
                expected = streams
                report[str(executable)] = cases
    finally:
        if baseline is not None:
            baseline.close()
    result = {'passed': True, 'runs': report,
              'baseline_compared': baseline is not None,
              'cross_build_compared': args.compare_executable is not None}
    if args.report:
        args.report.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
