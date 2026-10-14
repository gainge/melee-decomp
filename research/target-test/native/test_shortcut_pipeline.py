#!/usr/bin/env python3
"""Post-discovery artifact/cost contracts and native Mario prefix refinement."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import random
from types import SimpleNamespace
from unittest.mock import patch

import puzzles as P
import route as R
import shortcuts as S
from test_shortcuts import CASE, FIXTURE, state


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


def native(session, original, folder, workers):
    boundary = 347  # Fixture regression: protect the earlier tempting startup edit too.
    before_rng = random.getstate()
    result, report = S.refine_route(
        session, original, output=folder / 'mario.json', goal=6, start_tick=boundary,
        passes=3, workers=workers, discovery_seconds=1.25,
        discovery_work={'branches': 17, 'program_ticks': 500}, discovery_native_stops=2)
    assert random.getstate() == before_rng, 'refinement changed shared RNG'
    assert report['discovery_ticks'] == 708 - boundary
    assert report['refined_ticks'] < report['discovery_ticks']
    assert result.pads[:boundary] == original.pads[:boundary]
    assert all(e['start'] >= boundary for e in report['edits'])
    assert report['order'] == [6] and report['initial']['break_order'] == report['final']['break_order']
    assert report['discovery_score'] == 708 and report['refined_score'] == len(result.pads)
    assert report['pipeline_cost']['native_stops'] == 2 and report['refinement_native_stops'] == 0
    assert report['pipeline_cost']['seconds'] == 1.25 + report['refinement_seconds']
    assert report['refinement_work']['replay']['observed_ticks'] > len(original.pads)
    assert report['refinement_work']['suffix']['branches'] > 0
    assert R.Route.from_json(json.loads((folder / 'mario.discovery.json').read_text())) == original
    trace = json.loads((folder / 'mario.trace.json').read_text())
    assert trace[0]['tick'] == boundary and S.public_state(trace[-1]) == report['final']
    assert report == json.loads((folder / 'mario.shortcuts.json').read_text())
    # All supplied inputs are protected: no trimming, even at an already reached goal.
    unchanged, protected = S.refine_route(session, original, goal=6, start_tick=len(original.pads),
                                         passes=1, workers=workers)
    assert unchanged == original and not protected['windows'] and not protected['edits']
    longer = R.Route(original.origin_id, original.pads + (session.origin.neutral(),))
    try:
        S.optimize(session, longer, goal=6, start_tick=len(longer.pads))
    except ValueError as error:
        assert 'refusing to trim' in str(error)
    else:
        raise AssertionError('silently trimmed provided prefix')
    try:
        S.refine_route(session, original, output=folder / 'mario.json', goal=6, passes=1)
    except ValueError as error:
        assert 'preserve existing' in str(error)
    else:
        raise AssertionError('overwrote prior artifacts')
    return result, report


def integration(session, original, improved, folder, workers):
    """Control only discovery results; run the real wrapper/optimizer/replays."""
    boundary = 347
    puzzle = dict(name='saved-mario', kind='recorded', origin=session.origin.id, goal=6,
                  prefix=[p.hex() for p in original.pads[:boundary]], reference_ticks=None)
    args = SimpleNamespace(workers=workers, seed=19, cell_size=10, temperature=30, branches=16,
                           snapshot_cap=100, key_velocity=False, learn_guide=False,
                           movement_options=False, movement_limit=120, checkpoints=False,
                           approach_pool=False, approach_cap=256, wall_aware_guide=False,
                           composable_movement=False, launch_pool=False, launch_cap=256,
                           persistent_movement=False, ground_options=False, launch_refinements=0,
                           diverse_refinements=True, minutes=1, max_program_ticks=1000, improve=True)
    instances = []

    class Discovery:
        def __init__(self, *unused, **kwargs):
            self.kwargs, self.closed, self.solved = kwargs, False, None
            self.root = SimpleNamespace(tick=boundary, state=dict(position=[0, 0], velocity=[0, 0],
                                        motion_id=14, jumps_used=0, ground_or_air=0))
            self.stats = dict(branches=0, rounds=0, program_ticks=0)
            instances.append(self)

        def __enter__(self):
            return self

        def __exit__(self, *_):
            self.closed = True

        def round(self):
            route = original if self.stats['rounds'] == 0 else improved
            self.solved = (len(route.pads), route.pads[boundary:], {})
            self.stats['rounds'] += 1
            self.stats['branches'] += 17
            self.stats['program_ticks'] += 500

        def route(self, pads):
            return R.Route(original.origin_id, original.pads[:boundary] + pads)

        def report(self):
            return defaultdict(int, self.stats, solved_tick=self.solved[0],
                               solved_ticks=self.solved[0] - boundary)

        def save_stops(self, *_):
            return []

        def dump(self, path):
            S.write_json(path, {})

    real_refine = S.refine_route

    def after_close(*positional, **kwargs):
        assert instances[-1].closed, 'postprocessing overlaps discovery snapshots'
        return real_refine(*positional, **kwargs)

    rows = []
    with patch.object(P, 'Search', Discovery), patch.object(P, 'render', return_value='test'), \
            patch.object(S, 'refine_route', side_effect=after_close) as wrapper:
        for passes in (0, 1):
            args.shortcut_passes = passes
            destination = folder / f'integration-{passes}'
            destination.mkdir()
            rows.append(P.run_puzzle(session, puzzle, args, destination))
        assert wrapper.call_count == 1, 'disabled integration invoked postprocessing'
        # A first-solution search passes the unrefined 708-tick fixture through
        # the exact same puzzle pipeline and must actually shorten it.
        args.improve = False
        destination = folder / 'integration-first'
        destination.mkdir()
        first_solution = P.run_puzzle(session, puzzle, args, destination)
        assert first_solution['refined_ticks'] < first_solution['discovery_ticks']
        assert first_solution['discovery_ticks'] == len(original.pads) - boundary
    off, on = rows
    assert instances[0].kwargs == instances[1].kwargs and instances[1].kwargs['diverse_refinements']
    assert all(off[k] == on[k] for k in ('branches', 'rounds', 'program_ticks', 'native_stops'))
    assert off['ticks'] == len(improved.pads) - boundary and 'discovery_ticks' not in off
    assert on['discovery_ticks'] == off['ticks'] and on['ticks'] == on['refined_ticks']
    assert R.Route.from_json(json.loads(Path(on['first_route']).read_text())) == original
    artifacts = on['shortcut_refinement']['artifacts']
    assert R.Route.from_json(json.loads(Path(artifacts['discovery_route']).read_text())) == improved
    final = R.Route.from_json(json.loads(Path(artifacts['route']).read_text()))
    assert final.pads[:boundary] == original.pads[:boundary]
    S.write_json(folder / 'integration-results.json', rows + [first_solution])
    return {'disabled_ticks': off['ticks'], 'discovery_ticks': on['discovery_ticks'],
            'refined_ticks': on['refined_ticks'], 'search_closed': True, 'first_route_preserved': True,
            'first_solution_discovery_ticks': first_solution['discovery_ticks'],
            'first_solution_refined_ticks': first_solution['refined_ticks']}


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
    origin = P.find_origin('fox-fox11-18')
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
    fixture_hash = hashlib.sha256(FIXTURE.read_bytes()).hexdigest()
    origin = R.Origin(CASE)
    original = R.load_route(FIXTURE, origin)
    with R.RouteSession(args.executable, args.asset_root, origin) as session:
        result, report = native(session, original, args.output_dir, args.workers)
        integrated = integration(session, original, result, args.output_dir, args.workers)
        native_errors(session, original, args.output_dir)
    completed = completion(args.executable, args.asset_root, args.output_dir, args.workers)
    assert fixture_hash == hashlib.sha256(FIXTURE.read_bytes()).hexdigest()
    summary = dict(passed=True, initial_tick=report['initial']['tick'], final_tick=report['final']['tick'],
                   protected_ticks=report['start_tick'], integration=integrated, completion=completed,
                   native_stops=report['native_stop_count'], injected_native_error_reported=True,
                   fixture_sha256=fixture_hash)
    S.write_json(args.output_dir / 'validation.json', summary)
    print(json.dumps(summary), flush=True)


if __name__ == '__main__':
    main()
