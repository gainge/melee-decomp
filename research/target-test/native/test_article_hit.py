#!/usr/bin/env python3
"""A fighter striking its own article (Link detonating a bomb by hand): exact
search reproducer.

The original item damage path lets fighter hitboxes damage articles. Replay the
failing program twice, resolve it to ordinary pads, check the hit is observed
as a fighter-to-item collision with the original damage and no target slot, and
compare complete observations across builds. The frozen pre-fix build may
additionally prove it rejected the observation at this exact hit.
This is native regression evidence, not a captured reference.
"""
import argparse
import json
from pathlib import Path

import route as R


FIXTURE = Path(__file__).with_name('article-hit-regression.json')


def observations(stdout):
    ticks, current = {}, None
    for line in stdout.splitlines():
        row = json.loads(line)
        if 'integrated_tick' in row:
            current = row['integrated_tick']
            ticks[current] = {'state': row}
        elif current is not None and 'course_tick' in row:
            ticks[current]['items'] = row['items']
            ticks[current]['fighter_collisions'] = row.get('fighter_collisions') or []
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
        assert not result.state['terminal'], result.state
    route = R.Route(session.origin.id, prefix + result.pads)
    run = session.run(route)
    ticks = observations(run.stdout)
    hit, kind = case['hit_tick'], case['bomb_item_kind']
    assert max(ticks) == result.state['tick'] > hit
    hits = ticks[hit]['fighter_collisions']
    assert len(hits) == 1 and hits[0]['target_slot'] == -1 and hits[0]['damage'] == case['damage'], hits
    assert hits[0]['source_motion_id'] == case['source_motion_id'] and hits[0]['owner_player0'], hits
    bomb_before = [i for i in ticks[hit - 1]['items'] if i['kind'] == kind]
    bomb_after = [i for i in ticks[hit]['items'] if i['kind'] == kind]
    assert bomb_before and bomb_after and bomb_before[0]['damage_total'] == 0, bomb_before
    assert bomb_after[0]['damage_total'] == case['damage'], bomb_after
    assert all(not t['fighter_collisions'] for n, t in ticks.items() if n != hit and n > prefix.__len__()), 'unexpected other hits'
    if baseline is not None:
        try:
            baseline.run(route)
        except R.RouteExecutionError as error:
            assert error.stderr.splitlines()[0] == case['old_stop'].encode(), error.stderr
            assert max(observations(error.stdout)) in (hit - 1, hit), max(observations(error.stdout))
            assert run.stdout.startswith(error.stdout), 'pre-fix observations changed'
        else:
            raise AssertionError('frozen build did not reject the article hit')
    return run.stdout, dict(hit_tick=hit, damage=case['damage'], end_tick=result.state['tick'])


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
