#!/usr/bin/env python3
"""Route trimming: on the end of Fox's recorded route, trimming completes sooner,
its cold run agrees with the branch that chose it, and one worker and several
choose the same edits."""
import argparse
import json
from pathlib import Path

import route as R
from trim import trim

WINDOW = 100


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    # The slowest full clear, so the trim has slack to remove.
    found = R.completing_cases('fox')
    if not found:
        print('skip: no completing Fox case')
        return
    origin = R.Origin(max(found, key=lambda p: json.loads(p.read_text())['expected_centiseconds']))
    route = origin.recorded
    start = len(route.pads) - WINDOW
    with R.RouteSession(args.executable, args.asset_root, origin) as session:
        runs = [trim(session, route, workers, start=start, passes=1) for workers in (1, 3)]
    (one, single), (_, multi) = runs
    assert single['final']['match_frames'] < single['initial']['match_frames'], single['final']
    assert one == runs[1][0] and single['edits'] == multi['edits'], 'worker count changed the trim'
    assert one.pads[:start] == route.pads[:start], 'trim edited before its start tick'
    report = {'passed': True, 'origin': origin.id, 'start': start, 'initial': single['initial'],
              'final': single['final'], 'edits': len(single['edits']), 'branches': single['branches']}
    if args.report:
        args.report.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({'passed': True, 'frames': [single['initial']['match_frames'], single['final']['match_frames']]}))


if __name__ == '__main__':
    main()
