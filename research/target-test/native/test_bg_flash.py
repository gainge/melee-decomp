#!/usr/bin/env python3
"""Background flash on a heavy hazard hit: exact search reproducer.

The flash is display-only (a colour overlay on a display GObj, no RNG), so the
native build answers it with nothing. Replay the failing program twice, resolve
it to ordinary pads, check the hit itself proceeds as the original does (damage
state, percent and the original RNG sequence), and compare complete
observations across builds.
The frozen pre-fix build may additionally prove it trapped on this service at
this exact tick. This is native regression evidence, not a captured reference.
"""
import argparse
import json
from pathlib import Path

import route as R


FIXTURE = Path(__file__).with_name('bg-flash-regression.json')
OLD_STOP = b'native: unsupported scene service: lbBgFlash_80021C48'


def states(stdout):
    return {row['integrated_tick']: row for line in stdout.splitlines()
            if 'integrated_tick' in (row := json.loads(line))}


def percents(stdout):
    """Damage percent per tick, from the course record that follows each tick."""
    result, current = {}, None
    for line in stdout.splitlines():
        row = json.loads(line)
        if 'integrated_tick' in row:
            current = row['integrated_tick']
        elif current is not None and 'course_tick' in row:
            result[current] = row['fighter_state']['damage_percent']
    return result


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
        assert result.stop == 'complete', result.stop
        assert not result.state['terminal'], result.state
    route = R.Route(session.origin.id, prefix + result.pads)
    run = session.run(route)
    ticks, percent = states(run.stdout), percents(run.stdout)
    flash = case['flash_tick']
    assert max(ticks) == result.state['tick'] > flash
    # The hit lands on the flash tick: the attack state is observed there, the
    # next tick is a damage-fly state with the percent applied, the match goes
    # on, and the RNG sequence is the original hit's (the flash adds nothing).
    assert ticks[flash]['motion_id'] == case['motion_at_flash'], ticks[flash]
    assert 85 <= ticks[flash + 1]['motion_id'] <= 91 and ticks[flash + 1]['ground_or_air'] == 1, ticks[flash + 1]
    assert [percent[flash], percent[flash + 1]] == case['percent_before_after'], (percent[flash], percent[flash + 1])
    assert ticks[flash]['match_outcome'] == 0 and ticks[max(ticks)]['match_outcome'] == 0
    assert [ticks[t]['rng_seed'] for t in (flash - 1, flash, flash + 1)] == case['rng_before_flash_after'], \
        [ticks[t]['rng_seed'] for t in (flash - 1, flash, flash + 1)]
    if baseline is not None:
        try:
            baseline.run(route)
        except R.RouteExecutionError as error:
            assert error.stderr.splitlines()[0] == OLD_STOP, error.stderr
            # The hit, and with it the flash request, is processed in the tick
            # after the one that observes the attack state.
            assert max(states(error.stdout)) == flash
            assert run.stdout.startswith(error.stdout), 'pre-fix observations changed'
        else:
            raise AssertionError('frozen build did not trap on the flash service')
    return run.stdout, dict(flash_tick=flash, end_tick=result.state['tick'], motion=ticks[flash]['motion_id'])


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
