#!/usr/bin/env python3
"""Deaths holding a pulled bomb, including after a self-inflicted bomb hit:
exact search reproducers.

Link's and Young Link's bombs are supported articles, and a self-detonation is
a navigation mechanic, so dying while holding one or after hitting oneself
takes the original paths: the held item is released, the self-credited last
hit reaches the original bonus early return and the HUD stock-loss trigger.
Replay each failing program twice, resolve it to ordinary pads, check the
item leaves on the death tick with the original RNG sequence, and compare
complete observations across builds. The frozen pre-fix build may additionally
prove it rejected each exact state with the recorded stop.
This is native regression evidence, not a captured reference.
"""
import argparse
import json
from pathlib import Path

import route as R


FIXTURE = Path(__file__).with_name('self-bomb-death-regression.json')


def observations(stdout):
    ticks, current = {}, None
    for line in stdout.splitlines():
        row = json.loads(line)
        if 'integrated_tick' in row:
            current = row['integrated_tick']
            ticks[current] = {'state': row}
        elif current is not None and 'course_tick' in row:
            ticks[current]['items'] = row['items']
            ticks[current]['percent'] = row['fighter_state']['damage_percent']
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
        assert result.state['stock'] == 0 and result.state['own_items'] == 0, \
            {k: result.state[k] for k in ('stock', 'own_items')}
    route = R.Route(session.origin.id, prefix + result.pads)
    run = session.run(route)
    ticks = observations(run.stdout)
    death, kind = case['death_tick'], case['held_item_kind']
    assert max(ticks) == result.state['tick'] == death + 1
    before, after = ticks[death - 1], ticks[death]
    if kind is not None:
        # Still holding the bomb: it leaves the course on the death tick.
        assert any(item['kind'] == kind for item in before['items']), [i['kind'] for i in before['items']]
        assert not any(item['kind'] == kind for item in after['items']), [i['kind'] for i in after['items']]
    assert before['state']['motion_id'] != 0 and after['state']['motion_id'] == 0
    assert before['state']['match_outcome'] == 0 and ticks[death + 1]['state']['match_outcome'] == 4
    assert [ticks[t]['state']['rng_seed'] for t in (death - 1, death, death + 1)] == \
        case['rng_before_death_terminal'], 'death RNG changed'
    hit = case['self_hit_tick']
    if hit is not None:
        # The self-inflicted hit: percent rises on the hit tick into a damage state.
        assert [ticks[hit - 1]['percent'], ticks[hit]['percent']] == case['percent_before_after']
        assert 75 <= ticks[hit]['state']['motion_id'] <= 91, ticks[hit]['state']
    assert ticks[death - 1]['percent'] == case['percent_before_after'][1]
    if baseline is not None:
        try:
            baseline.run(route)
        except R.RouteExecutionError as error:
            assert error.stderr.splitlines()[0] == case['old_stop'].encode(), error.stderr
            assert max(observations(error.stdout)) in (death - 1, death), max(observations(error.stdout))
            assert run.stdout.startswith(error.stdout), 'pre-fix observations changed'
        else:
            raise AssertionError('frozen build did not reject this death')
    return run.stdout, dict(death_tick=death, terminal_tick=death + 1, held_item_kind=kind,
                            self_hit_tick=hit, outcome=4)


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
