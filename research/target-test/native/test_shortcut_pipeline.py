#!/usr/bin/env python3
"""Post-discovery artifact/cost contracts and native Mario prefix refinement."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import random
from types import SimpleNamespace
from unittest.mock import patch

import puzzles as P
import route as R
import shortcuts as S
from test_shortcuts import state


def contracts(folder):
    parser = argparse.ArgumentParser()
    S.add_arguments(parser)
    assert S.options(parser.parse_args([])) == dict(passes=0, max_windows=8, candidates=128,
                                                    max_span=240, max_length=96, seed=0)
    untouched = object()
    with patch.object(S, 'optimize', side_effect=AssertionError('disabled native call')):
        assert S.refine_route(None, untouched, passes=0, output=folder / 'disabled.json') == (untouched, None)
    assert not (folder / 'disabled.json').exists()
    rows = [state(i) for i in range(100)]
    choices = S.windows(rows, cap=1, start_tick=51)
    assert choices and choices[0].start >= 51, 'prefix filter applied after window cap'
    assert any(w.start == 51 for w in S.windows(rows, cap=20, start_tick=51)), 'lost non-grid boundary'
    assert not S.windows(rows, start_tick=99)
    first = state(40, broken_targets=64, break_order='7')
    wrong_order = state(30, broken_targets=65, break_order='17')
    assert S.first_success([wrong_order, first], 6, (6,)) is None


def native_errors(session, original, folder):
    error = R.RouteExecutionError(7, b'native stdout', b'injected native diagnostic')
    with patch.object(S.R, 'RouteServer', side_effect=error):
        try:
            S.refine_route(session, original, output=folder / 'native-error.json', goal=6, passes=1)
        except R.RouteExecutionError as caught:
            assert caught is error
        else:
            raise AssertionError('native failure swallowed')
    report = json.loads((folder / 'native-error.shortcuts.json').read_text())
    assert report['status'] == 'native_error' and report['refinement_native_stops'] == 1
    assert report['pipeline_cost']['native_stops'] == 1 and report['work_incomplete']
    stop = report['native_stops'][0]
    assert stop['returncode'] == 7 and stop['stderr'] == 'injected native diagnostic'
    assert R.Route.from_json(stop['route']) == original
    assert (folder / 'native-error.discovery.json').exists() and not (folder / 'native-error.json').exists()


def completion(executable, assets, folder, workers):
    origin = R.completing_origin('fox')
    with R.RouteSession(executable, assets, origin) as session:
        final, report = S.refine_route(session, origin.recorded, output=folder / 'complete.json',
                                       passes=1, workers=workers, max_windows=1, candidates=8)
        assert report['goal'] is None and report['final']['outcome'] == S.COMPLETED
        assert report['discovery_score'] == report['initial']['match_frames']
        assert report['refined_score'] == report['final']['match_frames'] <= report['discovery_score']
        assert S.order_of(report['initial']) == S.order_of(report['final'])
        return {'scene_tick': len(final.pads), 'match_frames': report['refined_score']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--workers', type=int, default=2)
    args = parser.parse_args()
    assert 1 <= args.workers <= 4
    args.output_dir.mkdir(parents=True, exist_ok=False)
    contracts(args.output_dir)
    origin = R.completing_origin('fox')
    if origin is None:
        print('skip: no completing Fox case')
        return
    with R.RouteSession(args.executable, args.asset_root, origin) as session:
        native_errors(session, origin.recorded, args.output_dir)
    completed = completion(args.executable, args.asset_root, args.output_dir, args.workers)
    summary = dict(passed=True, origin=origin.id, completion=completed, injected_native_error_reported=True)
    S.write_json(args.output_dir / 'validation.json', summary)
    print(json.dumps(summary), flush=True)

if __name__ == '__main__':
    main()
