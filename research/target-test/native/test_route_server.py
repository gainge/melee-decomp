#!/usr/bin/env python3
"""Fork snapshots: a branch resumed from a snapshot prints exactly what the
uninterrupted cold run prints after that tick, including object order and RNG;
repeated branches are identical; batched branches equal single ones; a native
stop inside a branch leaves the snapshot intact."""
import argparse
import json
from pathlib import Path

import route as R

# Articles (Peach), stage-object items (Ice Climbers), a plain moveset (Fox),
# and a delayed Link route that reaches an unsupported path inside a branch.
FIGHTERS = ('fox', 'peach', 'ice-climbers', 'link')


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
    recorded = origin.recorded.pads
    points = sorted({30, 120, len(recorded) // 2})
    rows = []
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
                expected, expected_stop = cold(session, R.Route(origin.id, pads))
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
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    origins = {path: R.Origin(path) for path in R.origin_cases() if path.is_file()}
    chosen = [next((o for o in origins.values() if o.id.startswith(name + '-')), None) for name in FIGHTERS]
    if not all(chosen):
        print('skip: qualified cases missing')
        return
    report = {}
    for origin in chosen:
        with R.RouteSession(args.executable, args.asset_root, origin) as session:
            report[origin.id] = check(session, origin)
    if args.report:
        args.report.write_text(json.dumps({'passed': True, 'origins': report}, indent=2) + '\n')
    print(json.dumps({'passed': True, 'origins': list(report)}))


if __name__ == '__main__':
    main()
