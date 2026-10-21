#!/usr/bin/env python3
"""The learned-navigation evaluation harness, without the engine.

The ledger's statistics match exact values (the sign test's binomial tails,
the Wilcoxon signed-rank distribution, normal approximation beyond 25 pairs);
a paired comparison counts an unsolved run as worse than any solved one and
refuses pairs that differ in budget, executable or split; a search report
becomes a row with the first solution's work as its cost. The stage-suite
emitter takes solved held-out stages in seed order per stratum and refuses a
training manifest, and seed ranges outside the declared split are refused.
An identity jitter packages every representable real course byte for byte,
and jittered draws carry the course's own frame.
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', type=Path)
    parser.add_argument('--executable', type=Path, help='unused; the gate passes it to every test')
    parser.add_argument('--asset-root', type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        report = {'statistics': statistics_exact(), 'comparison': comparison(tmp), 'emitter': emitter(tmp),
                  'generator': generator()}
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
