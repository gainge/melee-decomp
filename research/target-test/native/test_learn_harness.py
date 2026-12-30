#!/usr/bin/env python3
"""The learned-navigation evaluation harness, without the engine.

The ledger's statistics match exact values (the sign test's binomial tails,
the Wilcoxon signed-rank distribution, normal approximation beyond 25 pairs);
a paired comparison counts an unsolved run as worse than any solved one and
refuses pairs that differ in budget, executable or split; a search report
becomes a row with the first solution's work as its cost and its route's
timer beside it, route time pairs as its own measure and objectives never
pair; a suite's objective shapes the benchmark's search command; the
trainer's stage list takes first completions or best known routes. The stage-suite
emitter takes solved held-out stages in seed order per stratum and refuses a
training manifest, and seed ranges outside the declared split are refused.
An identity jitter packages every representable real course byte for byte,
and jittered draws carry the course's own frame. `relabel` runs a navigator's
search once per policy hash on a training suite's unsolved stages, marks a
completion solvable by tag beside the oracle's difficulty, and refuses a
held-out suite; `improve` searches solved stages for time, once per tag
and seed, and keeps the fastest route of every run as `best_known`. Route references build per pairing from the floors by
kind (human, native, human-derived), keep external entries and never
take a glitch time as the standard; the report joins ledger rows to
their runs' timers as ratios.
The generator's training distribution keeps its invariants: every generated
stage carries the Fox camera and blast-zone frame, keeps its targets' headroom
free, groups vertices by collision joint with moving blocks on their own
bound joints, and the easy parameters place their targets on every seed of a
declared range."""
import argparse
import json
import math
from pathlib import Path
import random
import tempfile

import ledger as L
import stage_suite as SS
import virtual_stage as V


def statistics_exact():
    assert L.sign_test(8, 0) == 2 / 256
    assert L.sign_test(0, 0) == 1.0
    assert abs(L.sign_test(7, 1) - 2 * 9 / 256) < 1e-12
    p, w = L.wilcoxon([1, 2, 3, 4, 5, 6, 7, 8])
    assert p == 2 / 256 and w == 36
    p, w = L.wilcoxon([1, -2, 3, 4, -5, 6, 7, 8])      # W+ = 29: P(W+ <= 7) = 19/256
    assert w == 29 and abs(p - 2 * 19 / 256) < 1e-12, p
    p, _ = L.wilcoxon([0, 0])
    assert p == 1.0
    p, _ = L.wilcoxon(list(range(1, 31)))
    assert p < 1e-5
    ratio = L.bootstrap_median_ratio([10, 20, 40], [5, 10, 20])
    assert ratio['median'] == 0.5 and ratio['low'] == ratio['high'] == 0.5
    return {'sign': True, 'wilcoxon': True, 'bootstrap': True}


def row(arm, item, seed, completed, cost, **extra):
    base = {'suite': 'T', 'arm': arm, 'item': item, 'seed': seed, 'completed': completed,
            'cost': cost if completed else None, 'program_ticks': cost or 10, 'branches': 1, 'seconds': 1.0,
            'native_stops': 0, 'max_program_ticks': 100, 'executable_sha256': 'e', 'split_sha256': 's'}
    return dict(base, **extra)


def comparison(folder):
    ledger = folder / 'ledger.jsonl'
    rows = [row('a', 'x', 1, True, 50), row('b', 'x', 1, True, 40),
            row('a', 'x', 2, False, None), row('b', 'x', 2, True, 90),     # b solves what a did not
            row('a', 'y', 1, True, 30), row('b', 'y', 1, False, None),     # a solves what b did not
            row('a', 'y', 2, True, 30), row('b', 'y', 2, True, 30)]        # a tie is no discordant pair
    for r in rows:
        L.append(r, ledger)
    result = L.compare(L.load(ledger), 'T', 'a', 'b')
    assert result['pairs'] == 4 and result['b_better'] == 2 and result['b_worse'] == 1, result
    assert result['both_completed'] == 2 and result['a_completed'] == 3 and result['b_completed'] == 3
    # The latest row per (suite, arm, item, seed) wins.
    L.append(row('b', 'y', 1, True, 10), ledger)
    assert L.compare(L.load(ledger), 'T', 'a', 'b')['b_better'] == 3
    L.append(row('b', 'x', 1, True, 40, executable_sha256='other'), ledger)
    try:
        L.compare(L.load(ledger), 'T', 'a', 'b')
    except ValueError:
        refused = True
    else:
        refused = False
    assert refused, 'pairs on different executables must be refused'
    report = {'seed': 3, 'goal': None, 'best_tick': 900, 'first': {'tick': 950, 'program_ticks': 123, 'branches': 7,
              'seconds': 2.0, 'frames': 940}, 'levels': {'0': 0, '10': 900}, 'program_ticks': 456, 'branches': 9,
              'seconds': 3.0, 'native_stop_count': 0, 'max_program_ticks': 100, 'origin': 'o',
              'settings': {'virtual_stage': 'stage.json', 'minutes': 5}, 'executable_sha256': 'e'}
    made = L.row_from_report(report, suite='T', arm='a', item='z', flags=[], run='r', split='s')
    assert made['completed'] and made['cost'] == 123 and made['targets'] == 10 and made['first_tick'] == 950
    assert made['centiseconds'] is None and made['objective'] == 'first'
    timed = L.row_from_report(dict(report, best_centiseconds=1234), suite='T', arm='a', item='z', flags=[], run='r',
                              split='s', objective='time')
    assert timed['centiseconds'] == 1234 and timed['objective'] == 'time'
    # Route time pairs on centiseconds; a row without the field reads its run's report; objectives never pair.
    times = folder / 'times.jsonl'
    (folder / 'run-old').mkdir()
    (folder / 'run-old' / 'report.json').write_text(json.dumps({'best_centiseconds': 1500}))
    for r in (row('a', 'x', 1, True, 50, centiseconds=1000), row('b', 'x', 1, True, 40, centiseconds=1200),
              row('a', 'x', 2, True, 50, run=str(folder / 'run-old')), row('b', 'x', 2, True, 60, centiseconds=1400),
              row('a', 'y', 1, False, None), row('b', 'y', 1, True, 60, centiseconds=2000)):
        L.append(r, times)
    by_cost = L.compare(L.load(times), 'T', 'a', 'b')
    by_time = L.compare(L.load(times), 'T', 'a', 'b', measure='centiseconds')
    assert (by_cost['b_better'], by_cost['b_worse']) == (2, 1) and by_cost['measure'] == 'cost'
    assert (by_time['b_better'], by_time['b_worse']) == (2, 1) and by_time['measure'] == 'centiseconds', by_time
    assert by_time['per_item']['x'] == {'pairs': 2, 'a_completed': 2, 'b_completed': 2, 'b_better': 1, 'b_worse': 1,
                                        'a_median': 1250, 'b_median': 1300}, by_time['per_item']
    L.append(row('b', 'y', 1, True, 60, centiseconds=2000, objective='time'), times)
    try:
        L.compare(L.load(times), 'T', 'a', 'b')
        raise AssertionError('a first-completion row paired with a time-objective row')
    except ValueError as error:
        assert 'objective' in str(error), error
    report.update(best_tick=None)
    assert not L.row_from_report(report, suite='T', arm='a', item='z', flags=[], run='r', split='s')['completed']
    return {'pairs': result['pairs'], 'refused_mixed_executables': refused}


def emitter(folder):
    def stage(seed, params, solvable, moving):
        return {'seed': seed, 'params': params, 'solvable': solvable, 'difficulty': seed if solvable == 'yes' else None,
                'stage': f'stages/{seed}/stage.json', 'features': {'moving': moving}}
    manifest = folder / 'manifest.json'
    manifest.write_text(json.dumps({'schema': SS.SCHEMA, 'split': 'held_out', 'origin': 'o', 'stages': [
        stage(5, 'default', 'yes', True), stage(3, 'default', 'yes', True), stage(4, 'default', 'unknown', True),
        stage(6, 'default', 'yes', False), stage(1, 'static', 'yes', False)]}))
    out = folder / 'suite.json'
    args = argparse.Namespace(manifest=[manifest], take=['default:moving=2', 'static=1'], name='V', note='',
                              seeds=[11], max_program_ticks=10, minutes=1.0, workers=1, output=out)
    SS.emit(args)
    suite = json.loads(out.read_text())
    assert [i['name'] for i in suite['items']] == ['default-3', 'default-5', 'static-1'], suite['items']
    args.take = ['default:moving=3']
    try:
        SS.emit(args)
    except ValueError:
        short = True
    else:
        short = False
    assert short, 'a stratum with too few solved stages must be refused'
    manifest.write_text(json.dumps({'schema': SS.SCHEMA, 'split': 'training', 'origin': 'o', 'stages': []}))
    args.take = ['static=0']
    try:
        SS.emit(args)
    except ValueError:
        training = True
    else:
        training = False
    assert training, 'a benchmark suite must come from held-out manifests'
    low, high = SS.split_range('held_out')
    t_low, t_high = SS.split_range('training')
    assert high < t_low or t_high < low, 'held-out and training generator seeds overlap'
    return {'items': len(suite['items'])}


def generator():
    checked = moving_blocks = 0
    for seed in range(900000, 900060):
        geometry = V.generate(random.Random(seed))
        assert geometry.semantic == V.FRAME, seed
        joints = geometry.vertex_joints
        assert joints == sorted(joints), f'seed {seed}: vertices not grouped by joint'
        blocks = {l.joint for l in geometry.lines if l.joint and not l.platform}
        for joint in blocks:
            kinds = {l.kind for l in geometry.lines if l.joint == joint}
            assert kinds == {V.FLOOR, V.CEILING, V.LEFT_WALL, V.RIGHT_WALL}, (seed, kinds)
            assert joint in geometry.bindings
        moving_blocks += bool(blocks)
        # Headroom: no solid line passes within the headroom box above a target.
        lines = geometry.expected_lines(0)
        for tx, ty, _ in geometry.targets:
            for x0, y0, x1, y1, kind, platform, _ in lines:
                if platform or kind not in (V.CEILING, V.FLOOR):
                    continue
                if min(x0, x1) < tx + 6 and max(x0, x1) > tx - 6 and ty < y0 < ty + V.Params().target_headroom:
                    raise AssertionError(f'seed {seed}: line at y {y0} over target ({tx}, {ty})')
        checked += 1
    assert moving_blocks >= 5, f'only {moving_blocks} of {checked} stages carry a moving block'
    for seed in range(900000, 900040):
        V.generate(random.Random(seed), V.EASY)
        V.generate(random.Random(seed), V.EASY_MOVING)
    static = V.generate(random.Random(900000), V.STATIC)
    assert not static.bindings and not any(l.hazard >= 0 for l in static.lines)
    return {'stages': checked, 'moving_blocks': moving_blocks}


def jittered(asset_root):
    """An identity jitter packages every representable course byte for byte;
    real draws validate, keep the course's frame scaled with it and move the
    spawn along its floor."""
    from definitions import COURSES
    identity = V.JitterParams(scale=(1, 1), shift=0, target_shift=0, spawn_slide=0)
    host = {slot: (0.0, 0.0, 0.0) for slot in V.EXTRA_SLOTS}
    courses = drawn = 0
    for course in COURSES:
        try:
            source = V.from_course(asset_root, course)
        except ValueError:
            continue
        same = V.jitter(source, random.Random(0), identity, name=source.name)
        assert same.to_json() == source.to_json() and same.trailer(2) == source.trailer(2) and \
            same.geometry_block(host) == source.geometry_block(host), course
        frame = V.course_frame(asset_root, course)
        for seed in range(910000, 910005):
            moved = V.jitter(source, random.Random(seed), frame=frame)
            assert set(moved.semantic) == set(V.EXTRA_SLOTS)
            drawn += 1
        courses += 1
    assert courses >= 8, f'only {courses} courses are representable'
    return {'courses': courses, 'draws': drawn}


def deferred_seeds(folder):
    """--defer-seeds runs one oracle seed per stage and leaves the rest
    pending where it fails; --resume-seeds runs them and settles the labels
    as one build with every seed would."""
    from types import SimpleNamespace
    calls = []

    def oracle(stage_path, origin, folder, seed, args, prefix='oracle'):
        calls.append((stage_path.parent.name, seed))
        completed = seed == 2 and stage_path.parent.name.endswith('0')
        return {'seed': seed, 'completed': completed, 'cost': 1000 * seed if completed else None, 'targets': 9}
    saved = SS.oracle, SS.find_origin
    SS.oracle, SS.find_origin = oracle, lambda _: SimpleNamespace(id='stub-origin')
    try:
        low, _ = SS.split_range('training')
        args = SimpleNamespace(split='training', course=None, params='easy', first=low + 10, count=2,
                               oracle_seeds=[1, 2], defer_seeds=True, resume_seeds=False, no_manifest=True,
                               output=folder / 'deferred', max_program_ticks=1000, minutes=1.0, search_flag=[],
                               origin='stub')
        assert SS.build(args) is None and calls == [(str(low + 10), 1), (str(low + 11), 1)], calls
        pending = [json.loads((folder / 'deferred' / str(low + k) / 'labels.json').read_text()) for k in (10, 11)]
        assert all(p['pending_seeds'] == [2] and p['solvable'] == 'unknown' for p in pending)
        args.defer_seeds, args.resume_seeds, args.no_manifest = False, True, False
        totals = SS.build(args)['totals']
        assert calls[2:] == [(str(low + 10), 2), (str(low + 11), 2)], calls
        settled = [json.loads((folder / 'deferred' / str(low + k) / 'labels.json').read_text()) for k in (10, 11)]
        assert settled[0]['solvable'] == 'yes' and settled[0]['difficulty'] == 2000 and 'pending_seeds' not in settled[0]
        assert settled[1]['solvable'] == 'unknown' and 'pending_seeds' not in settled[1]
        assert [r['seed'] for r in settled[1]['oracle']] == [1, 2] and totals['pending_seeds'] == 0
        SS.build(args)
        assert len(calls) == 4, 'a settled stage runs no oracle again'
    finally:
        SS.oracle, SS.find_origin = saved
    return {'oracle_calls': len(calls)}


def improved(folder):
    """`improve` searches for time on a training suite's solved stages only,
    once per tag and seed, without --first-solution and with shortcut passes,
    and refreshes `best_known` as the fastest completed route of every run on
    the stage, a refined route included."""
    from types import SimpleNamespace
    calls = []

    def oracle(stage_path, origin, folder, seed, args, prefix='oracle', first_solution=True):
        calls.append((stage_path.parent.name, prefix, first_solution, tuple(args.search_flag)))
        run = folder / f'{prefix}-s{seed}'
        run.mkdir(exist_ok=True)
        if prefix == 'oracle':
            (run / 'report.json').write_text(json.dumps({'best_tick': 900, 'best_centiseconds': 1500, 'best_frames': 800}))
            (run / 'best.json').write_text('{}')
            return {'seed': seed, 'completed': True, 'cost': 4000, 'targets': 10, 'best_centiseconds': 1500}
        faster = stage_path.parent.name.endswith('1')
        (run / 'report.json').write_text(json.dumps({'best_tick': 850, 'best_centiseconds': 1200 if faster else 1600,
                                                     'best_frames': 700, 'refined_route': 'best-refined.json'}))
        (run / 'best-refined.json').write_text('{}')
        return {'seed': seed, 'completed': True, 'cost': 4000, 'targets': 10, 'best_centiseconds': 1200 if faster else 1600,
                'route': 'best-refined.json'}
    saved = SS.oracle, SS.find_origin
    SS.oracle, SS.find_origin = oracle, lambda _: SimpleNamespace(id='stub-origin')
    try:
        low, _ = SS.split_range('training')
        suite = folder / 'improve'
        args = SimpleNamespace(split='training', course=None, params='easy', first=low + 30, count=3,
                               oracle_seeds=[1], defer_seeds=False, resume_seeds=False, no_manifest=False,
                               output=suite, max_program_ticks=1000, minutes=1.0, search_flag=['--log-branches'],
                               origin='stub')
        SS.build(args)
        unsolved = suite / str(low + 32) / 'labels.json'
        unsolved.write_text(json.dumps(dict(json.loads(unsolved.read_text()), solvable='unknown', difficulty=None)))
        del calls[:]
        improve = SimpleNamespace(suite=[suite], policy=None, tag=None, build_dir=folder, seed=1, workers=2, jobs=2,
                                  max_program_ticks=None, minutes=None, shortcut_passes=2, search_flag=['--extra'])
        assert SS.improve(improve) == {'stages': 2, 'improved': 1}
        assert sorted(calls) == [(str(low + 30), 'improve-default', False, ('--log-branches', '--extra', '--shortcut-passes', '2')),
                                 (str(low + 31), 'improve-default', False, ('--log-branches', '--extra', '--shortcut-passes', '2'))], calls
        after = {k: json.loads((suite / str(low + 30 + k) / 'labels.json').read_text()) for k in range(3)}
        assert after[0]['best_known'] == {'centiseconds': 1500, 'frames': 800, 'run': 'oracle-s1', 'route': 'best.json'}, after[0]['best_known']
        assert after[1]['best_known'] == {'centiseconds': 1200, 'frames': 700, 'run': 'improve-default-s1', 'route': 'best-refined.json'}
        assert after[1]['improve'][0]['tag'] == 'default' and after[1]['improve'][0]['policy'] is None
        assert 'improve' not in after[2] and after[2]['solvable'] == 'unknown'
        assert SS.improve(improve) == {'stages': 0, 'improved': 0}, 'an improved stage runs again'
        improve.tag, improve.seed = 'again', 2
        assert SS.improve(improve) == {'stages': 2, 'improved': 0}
    finally:
        SS.oracle, SS.find_origin = saved
    return {'oracle_calls': len(calls)}


def benchmarked(folder):
    """A suite's objective shapes the search command: `first` ends discovery
    at the first completion, `time` runs to the budget and refines; an
    unknown objective is refused."""
    from types import SimpleNamespace
    import benchmark as B
    saved = B.find_origin
    B.find_origin = lambda _: SimpleNamespace(case_path=Path('case.json'))
    try:
        base = {'schema': B.SCHEMA, 'name': 'X', 'seeds': [1], 'max_program_ticks': 100, 'minutes': 2,
                'items': [{'name': 'i', 'origin': 'o', 'flags': ['--reach-pricing']}]}
        first = B.command(base, base['items'][0], ['--policy', 'p.json'], 1, Path('b'), Path('out'), 3)
        assert first[-6:] == ['--max-program-ticks', '100', '--first-solution', '--reach-pricing', '--policy', 'p.json'], first
        timed = B.command(dict(base, objective='time', shortcut_passes=2), base['items'][0], [], 1, Path('b'), Path('out'), 3)
        assert '--first-solution' not in timed and timed[-3:] == ['--shortcut-passes', '2', '--reach-pricing'], timed
        path = folder / 'suite.json'
        path.write_text(json.dumps(dict(base, objective='time')))
        assert B.load_suite(path)['objective'] == 'time'
        path.write_text(json.dumps(dict(base, objective='fastest')))
        try:
            B.load_suite(path)
            raise AssertionError('an unknown objective loaded')
        except ValueError as error:
            assert 'objective' in str(error), error
    finally:
        B.find_origin = saved
    return {'objectives': 2}


def routed(folder):
    """The trainer's stage list: a stage's first completion comes from its
    oracle run, or a relabel run where only that completed; with
    `routes='best'` the labels' best known route (an improve run's refined
    route) replaces it where its file exists, and a stage whose recorded best
    route is missing falls back to the first."""
    import rl_train as T
    suite = folder / 'routed'
    def stage(name, runs, best=None):
        d = suite / name
        d.mkdir(parents=True)
        (d / 'stage.json').write_text('{}')
        labels = {'seed': int(name), 'solvable': 'yes'} | ({'best_known': best} if best else {})
        (d / 'labels.json').write_text(json.dumps(labels))
        for run, files in runs.items():
            (d / run).mkdir()
            for f in files:
                (d / run / f).write_text('{}')
    stage('1', {'oracle-s1': ['report.json', 'best.json']})
    stage('2', {'oracle-s1': ['report.json'], 'relabel-nav-s1': ['report.json', 'best.json']})
    stage('3', {'oracle-s1': ['report.json', 'best.json'], 'improve-nav-s1': ['report.json', 'best.json', 'best-refined.json']},
          best={'centiseconds': 672, 'frames': 403, 'run': 'improve-nav-s1', 'route': 'best-refined.json'})
    stage('4', {'oracle-s1': ['report.json', 'best.json']}, best={'centiseconds': 700, 'frames': 420, 'run': 'gone', 'route': 'best.json'})
    stage('5', {'oracle-s1': ['report.json']})
    (suite / '6').mkdir()
    (suite / '6' / 'labels.json').write_text(json.dumps({'seed': 6, 'generator_failure': 'x'}))
    short = lambda rows: [(s.parent.name, r.name, route) for s, r, route in rows]
    assert short(T.stage_folders([suite])) == [('1', 'oracle-s1', 'best.json'), ('2', 'relabel-nav-s1', 'best.json'),
                                               ('3', 'oracle-s1', 'best.json'), ('4', 'oracle-s1', 'best.json')]
    assert short(T.stage_folders([suite], relabel=False)) == [('1', 'oracle-s1', 'best.json'), ('3', 'oracle-s1', 'best.json'),
                                                              ('4', 'oracle-s1', 'best.json')]
    assert short(T.stage_folders([suite], routes='best')) == [('1', 'oracle-s1', 'best.json'), ('2', 'relabel-nav-s1', 'best.json'),
                                                              ('3', 'improve-nav-s1', 'best-refined.json'), ('4', 'oracle-s1', 'best.json')]
    assert len(T.stage_folders([suite], completed_only=False)) == 5
    return {'stages': 5}


def referenced(folder):
    """Route references: the floors' completed cases become per-pairing
    entries by kind (a human recording, a clean-start native route, a route
    whose origin chain reaches a recording), human and native times come from
    their kinds alone, external entries survive a rebuild, a glitch entry and
    an IBG human time count in the standard like any other, and the report
    joins a ledger row to its run's timer and prints the ratio, an IBG run's
    against the same standard as a standard run's."""
    import references as RF
    root = folder / 'refs'
    cases = {'fox-human': ('css-dtm/fox/fox1.dtm', None, 1118, 796), 'fox-clean': ('routes/fox-clean/x.dtm', 'fox-fox-on-fox-cal-01', 1528, 1042),
             'fox-trim': ('routes/fox-trim/x.dtm', 'fox-human', 967, 705), 'fox-search': ('routes/fox-search/x.dtm', 'fox-trim', 745, 572),
             'marth-human': ('css-dtm/marth/m.dtm', None, 1565, 1064), 'untimed': ('css-dtm/fox/fox2.dtm', None, None, 800)}
    cases['fox-ibg'] = ('routes/fox-ibg/x.dtm', 'ibg-calibration', 500, 425)
    rows = []
    for name, (source, origin, cs, tick) in cases.items():
        case_dir = root / 'research/target-test/local/phase5' / name
        case_dir.mkdir(parents=True)
        (case_dir / 'provenance.json').write_text(json.dumps({'source_path': f'/x/research/target-test/local/{source}'}))
        fighter, stage = (18, 52) if name.startswith('marth') else (1, 46)
        (case_dir / 'case.json').write_text(json.dumps({
            'expected_centiseconds': cs,
            'origin': {'setup': {'fighter': fighter, 'stage': stage}, 'initialization': {'ibg': True} if name == 'fox-ibg' else {},
                       'artifacts': [{'role': 'provenance', 'path': f'research/target-test/local/phase5/{name}/provenance.json'}]}}))
        if origin:
            route_dir = root / 'research/target-test/local/routes' / source.split('/')[1]
            route_dir.mkdir(parents=True)
            (route_dir / 'route.json').write_text(json.dumps({'origin': origin, 'pads': []}))
        rows.append({'id': name, 'case_file': f'research/target-test/local/phase5/{name}/case.json',
                     'endpoint': {'kind': 'terminal', 'tick': tick, 'outcome': 6}})
    rows.append({'id': 'partial', 'case_file': 'nowhere', 'endpoint': {'kind': 'break', 'tick': 100}})
    floors = root / 'floors.json'
    floors.write_text(json.dumps({'cases': rows}))
    output = root / 'references.json'
    output.write_text(json.dumps({'schema': RF.SCHEMA, 'pairings': {
        'fox-on-fox': {'external': [{'kind': 'tas', 'centiseconds': 600, 'source': 'x'},
                                    {'kind': 'tas', 'centiseconds': 300, 'glitch': True, 'source': 'y'},
                                    {'kind': 'rta', 'centiseconds': 730, 'source': 'z'}]},
        'luigi-on-luigi': {'external': [{'kind': 'tas', 'centiseconds': 285, 'glitch': True, 'source': 'w'}]}}}))
    value = RF.build(floors, output, root)
    fox = value['pairings']['fox-on-fox']
    assert [(r['case'], r['kind']) for r in fox['registered']] == \
        [('fox-ibg', 'native'), ('fox-search', 'human-derived'), ('fox-trim', 'human-derived'), ('fox-human', 'human'), ('fox-clean', 'native')], fox['registered']
    assert fox['native_ibg'] == 500 and fox['registered'][0]['ibg'] is True
    assert fox['human'] == 1118 and fox['native'] == 1528 and len(fox['external']) == 3
    assert value['pairings']['marth-on-marth'] == {'registered': [{'case': 'marth-human', 'kind': 'human', 'centiseconds': 1565, 'tick': 1064}],
                                                   'external': [], 'human': 1565, 'native': None}
    assert value['pairings']['luigi-on-luigi']['human'] is None and len(value['pairings']['luigi-on-luigi']['external']) == 1
    assert RF.standard_of(fox, 'human') == 1118 and RF.standard_of(fox, 'tas') == 300 and RF.standard_of(fox, 'rta') == 730
    assert RF.standard_of(value['pairings']['luigi-on-luigi'], 'tas') == 285
    assert RF.standard_of({'human': 1118, 'human_ibg': 900}, 'human') == 900
    assert RF.standard_of({'human': None, 'human_ibg': 900}, 'human') == 900
    assert RF.standard_of({'human': None}, 'human') is None
    assert json.loads(output.read_text()) == value, 'the file is the built value'
    runs = root / 'runs'
    for seed, cs in ((11, 2236), (12, 1677)):
        (runs / f's{seed}').mkdir(parents=True)
        (runs / f's{seed}' / 'report.json').write_text(json.dumps({'best_centiseconds': cs}))
    ledger = [{'suite': 'W', 'arm': 'a', 'item': 'fox-on-fox', 'seed': 11, 'completed': True, 'run': str(runs / 's11')},
              {'suite': 'W', 'arm': 'a', 'item': 'fox-on-fox', 'seed': 12, 'completed': True, 'run': str(runs / 's12')},
              {'suite': 'W', 'arm': 'a', 'item': 'fox-on-fox', 'seed': 13, 'completed': False, 'run': str(runs / 's13')},
              {'suite': 'V', 'arm': 'a', 'item': 'fox-on-fox', 'seed': 11, 'completed': True, 'run': str(runs / 's11')},
              {'suite': 'W', 'arm': 'b', 'item': 'marth-on-marth', 'seed': 11, 'completed': True, 'run': str(runs / 'missing')}]
    lines = RF.report(ledger, value, 'W', standard='human', root=root)
    assert lines == [{'arm': 'a', 'item': 'fox-on-fox', 'runs': 3, 'completed': 2, 'timed': 2, 'median_cs': 1956, 'best_cs': 1677,
                      'standard': 'human', 'reference_cs': 1118, 'median_ratio': 1.75, 'best_ratio': 1.5, 'native_cs': 1528},
                     {'arm': 'b', 'item': 'marth-on-marth', 'runs': 1, 'completed': 1, 'timed': 0, 'median_cs': None, 'best_cs': None,
                      'standard': 'human', 'reference_cs': 1565, 'median_ratio': None, 'best_ratio': None, 'native_cs': None}], lines
    tas = RF.report(ledger, value, 'W', arms=['a'], standard='tas', root=root)
    assert tas[0]['reference_cs'] == 300 and tas[0]['best_ratio'] == 5.59, tas
    (runs / 's14').mkdir()
    (runs / 's14' / 'report.json').write_text(json.dumps({'best_centiseconds': 450, 'ibg': True}))
    ibg_ledger = ledger + [{'suite': 'W', 'arm': 'a', 'item': 'fox-on-fox', 'seed': 14, 'completed': True, 'run': str(runs / 's14')}]
    both = RF.report(ibg_ledger, value, 'W', arms=['a'], standard='human', root=root)
    assert [(l.get('ibg', False), l['best_cs'], l['reference_cs'], l['native_cs']) for l in both] == \
        [(False, 1677, 1118, 1528), (True, 450, 1118, 500)], both
    # A snapshot sheet: times, a partial run, a pairing not shown completable, a blank, a non-course column.
    sheet = root / 'times.csv'
    sheet.write_text(',Fox,Marth,Seak\nFox,6.38,6.87,0.25\nC.Falcon,8.43,9 targets,1.25\nMr.G&W,-,,1.41\n')
    result = RF.import_csv(sheet, 'rta', output, root)
    assert result == {'kind': 'rta', 'source': 'times.csv', 'entries': 5, 'skipped_columns': ['sheik']}, result
    value = json.loads(output.read_text())
    fox = value['pairings']['fox-on-fox']
    assert [e for e in fox['external'] if e['source'] == 'times.csv'] == [{'kind': 'rta', 'source': 'times.csv', 'centiseconds': 638}]
    assert len(fox['external']) == 4 and RF.standard_of(fox, 'rta') == 638, fox['external']
    assert value['pairings']['captain-falcon-on-marth']['external'] == [{'kind': 'rta', 'source': 'times.csv', 'status': 'partial', 'targets': 9}]
    assert value['pairings']['game-and-watch-on-fox']['external'] == [{'kind': 'rta', 'source': 'times.csv', 'status': 'not-shown-completable'}]
    assert 'game-and-watch-on-marth' not in value['pairings']
    assert RF.standard_of(value['pairings']['captain-falcon-on-marth'], 'rta') is None
    assert RF.import_csv(sheet, 'rta', output, root)['entries'] == 5 and \
        len(json.loads(output.read_text())['pairings']['fox-on-fox']['external']) == 4, 'a re-import replaces its own entries'
    rebuilt = RF.build(floors, output, root)
    assert rebuilt['pairings']['fox-on-fox']['external'] == fox['external'], 'a rebuild keeps imported entries'
    return {'pairings': len(value['pairings'])}


def relabelled(folder):
    """`relabel` runs the navigator's search only on the unsolved stages of a
    training suite, once per policy hash, under the suite's budget and flags
    plus --policy; a completion marks the stage solvable with the tag while
    the default oracle's difficulty stays; a held-out suite is refused."""
    from types import SimpleNamespace
    calls = []

    def oracle(stage_path, origin, folder, seed, args, prefix='oracle'):
        calls.append((stage_path.parent.name, seed, prefix, tuple(args.search_flag), args.minutes, args.max_program_ticks))
        completed = prefix != 'oracle' and stage_path.parent.name.endswith('1')
        return {'seed': seed, 'completed': completed, 'cost': 5000 if completed else None, 'targets': 10 if completed else 7}
    saved = SS.oracle, SS.find_origin
    SS.oracle, SS.find_origin = oracle, lambda _: SimpleNamespace(id='stub-origin')
    try:
        low, _ = SS.split_range('training')
        suite = folder / 'relabel'
        args = SimpleNamespace(split='training', course=None, params='easy', first=low + 20, count=3,
                               oracle_seeds=[1], defer_seeds=False, resume_seeds=False, no_manifest=False,
                               output=suite, max_program_ticks=1000, minutes=1.0, search_flag=['--log-branches'],
                               origin='stub')
        SS.build(args)              # the stub solves no stage on the oracle seed
        labels = {k: json.loads((suite / str(low + 20 + k) / 'labels.json').read_text()) for k in range(3)}
        assert all(v['solvable'] == 'unknown' for v in labels.values())
        (suite / str(low + 22) / 'labels.json').write_text(json.dumps(dict(labels[2], solvable='yes', difficulty=900)))
        policy = folder / 'navigator-stub.json'
        policy.write_text('{}')
        del calls[:]
        relabel = SimpleNamespace(suite=[suite], policy=policy, tag=None, build_dir=folder, seed=3, workers=2, jobs=2,
                                  max_program_ticks=None, minutes=None)
        assert SS.relabel(relabel) == {'stages': 2, 'solved': 1}
        assert sorted(calls) == [(str(low + 20), 3, 'relabel-navigator-stub', ('--log-branches', '--policy', str(policy.resolve())), 1.0, 1000),
                                 (str(low + 21), 3, 'relabel-navigator-stub', ('--log-branches', '--policy', str(policy.resolve())), 1.0, 1000)], calls
        after = {k: json.loads((suite / str(low + 20 + k) / 'labels.json').read_text()) for k in range(3)}
        assert after[0]['solvable'] == 'unknown' and after[0]['relabel'][0]['completed'] is False and 'solved_by' not in after[0]
        assert after[1]['solvable'] == 'yes' and after[1]['solved_by'] == 'navigator-stub' and after[1]['difficulty'] is None
        assert after[1]['relabel'][0]['policy']['sha256'] == L.file_sha256(policy) and after[1]['relabel'][0]['cost'] == 5000
        assert 'relabel' not in after[2] and after[2]['difficulty'] == 900
        totals = json.loads((suite / 'manifest.json').read_text())['totals']
        assert totals['solvable'] == 2, totals
        assert SS.relabel(relabel) == {'stages': 0, 'solved': 0}, 'a relabelled stage runs again'
        (suite / 'suite.json').write_text(json.dumps(dict(json.loads((suite / 'suite.json').read_text()), split='held_out')))
        try:
            SS.relabel(relabel)
            raise AssertionError('a held-out suite was relabelled')
        except ValueError as error:
            assert 'never judges' in str(error), error
    finally:
        SS.oracle, SS.find_origin = saved
    return {'oracle_calls': len(calls)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', type=Path)
    parser.add_argument('--executable', type=Path, help='unused; the gate passes it to every test')
    parser.add_argument('--asset-root', type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp).resolve()
        report = {'statistics': statistics_exact(), 'comparison': comparison(tmp), 'emitter': emitter(tmp),
                  'generator': generator(), 'deferred_seeds': deferred_seeds(tmp),
                  'relabelled': relabelled(tmp), 'improved': improved(tmp), 'referenced': referenced(tmp),
                  'benchmarked': benchmarked(tmp), 'routed': routed(tmp)}
    if args.asset_root and (args.asset_root / 'GrTFx.dat').is_file():
        report['jitter'] = jittered(args.asset_root)
    else:
        report['jitter'] = 'skipped: course archives missing'
    report['passed'] = True
    if args.report:
        args.report.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
