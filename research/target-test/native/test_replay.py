#!/usr/bin/env python3
"""Qualify cold replay A/B/A at125: neutral A and X126..135/release136 B to140."""
from dataclasses import asdict, FrozenInstanceError, replace
import argparse
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import shutil
from statistics import median
import tempfile
import sys

from replay import ControllerRecord, ReplaySession, ROOT, SOURCE_ATTESTATION_POLICY, _frames
from test_integrated_target import compare_core

SEED = 749031168
PINS = {
    'state-edge-control-01': '8ef30c06fd3a852fcc8d64fe2b9d9baeab3b8a5fc02bd8d0c05d5aeeb302d6bf',
    'held-replay-02': 'c041262bbd4cd8550531279856d40b1e7b8cd4154b3668b6be056833861b7aa1',
}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def summary(result):
    return {'tick': result.tick, 'seed': result.seed, 'child_pid': result.child_pid,
            'stdout_sha256': hashlib.sha256(result.stdout).hexdigest(),
            'state_sha256': result.state_sha256,
            'controller_sha256': hashlib.sha256(result.controller_transport).hexdigest(),
            'last_frame': result.frame(result.tick), 'costs': asdict(result.costs)}


def rejection(cases, label, function, expected, exception=ValueError):
    try:
        function()
    except exception as error:
        assert expected in str(error), (label, str(error))
        cases[label] = str(error)
    else:
        raise AssertionError(f'{label} was accepted')


def oracle_check(result):
    comparisons = []
    groups = [result.frame(n) for n in range(1, result.tick + 1)]
    for name, pin in PINS.items():
        path = ROOT / 'research/target-test/local/gdb-r21' / name / 'result.json'
        assert digest(path) == pin, path
        reference = json.loads(path.read_text(encoding='utf-8-sig'))
        arms = [('control', reference['samples'])] if len(reference['samples']) == 140 else [
            (arm['label'], reference['samples'] + arm['samples']) for arm in reference['suffixes']]
        for label, samples in arms:
            assert len(samples) == 140
            compared = compare_core(groups, samples, 140)
            assert compared['first_divergence'] is None, (name, label, compared)
            assert compared['equal_complete_ticks'] == 140
            comparisons.append({'path': str(path.relative_to(ROOT)), 'sha256': pin,
                                'arm': label, **compared})
    return comparisons


def cost_summary(results):
    return {field: median(getattr(result.costs, field) for result in results)
            for field in asdict(results[0].costs)}


def private_attestation_fixture(session, asset_root, expected, rejections):
    """Change only copied source/artifact files, then use real native children."""
    with tempfile.TemporaryDirectory(prefix='btt-replay-attestation-') as directory:
        root = Path(directory)
        build = json.loads(session.build_report.read_bytes())
        for name in build['source_sha256']:
            destination = root / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / name, destination)
        code = root / 'research/target-test/native/replay.py'
        code.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / 'research/target-test/native/replay.py', code)
        native = root / 'build/probe/scene-start-probe'
        native.parent.mkdir(parents=True)
        shutil.copy2(session.executable, native)
        build_report = native.parent / 'build-report.json'
        shutil.copy2(session.build_report, build_report)
        module_name = 'private_replay_attestation_fixture'
        specification = importlib.util.spec_from_file_location(module_name, code)
        module = importlib.util.module_from_spec(specification)
        sys.modules[module_name] = module
        try:
            specification.loader.exec_module(module)
            with module.ReplaySession(native, asset_root, SEED, source_root=root) as fixture:
                records = (module.ControllerRecord(126, 1024), module.ControllerRecord(136, 0))
                before = fixture.run(140, records)
                assert before.stdout == expected.stdout
                token = fixture.checkpoint(before)
                assert json.loads(token.provenance_json)['source_attestation_policy'] == SOURCE_ATTESTATION_POLICY
                source_name = next(iter(build['source_sha256']))
                source = root / source_name
                original_source = source.read_bytes()
                source.write_bytes(original_source + b'\n/* private source attestation test */\n')
                after = fixture.restore(token)
                assert after.stdout == before.stdout and after.frames == before.frames
                assert after.provenance_json == before.provenance_json
                rejection(rejections, 'source_changed_before_new_session',
                          lambda: module.ReplaySession(native, asset_root, SEED, source_root=root),
                          'stale native build source')
                source_observation = {
                    'private_copied_source': source_name,
                    'attested_sha256': hashlib.sha256(original_source).hexdigest(),
                    'later_source_sha256': digest(source),
                    'existing_session_replay_stdout_equal': True,
                    'existing_session_provenance_unchanged': True,
                    'new_session_rejected_stale_source': True,
                    'real_working_sources_modified': False,
                }
                # Executable, report and loaded wrapper file always get full
                # hashes on requests, even though build sources are not reread.
                for label, path in (('copied_binary_drift', native),
                                    ('copied_build_report_drift', build_report),
                                    ('copied_wrapper_code_drift', code)):
                    original = path.read_bytes()
                    try:
                        path.write_bytes(original + b'\n')
                        rejection(rejections, label, lambda: fixture.restore(token),
                                  'provenance changed')
                    finally:
                        path.write_bytes(original)
                assert fixture.restore(token).stdout == expected.stdout
        finally:
            sys.modules.pop(module_name, None)
        return source_observation


def verify(executable, asset_root, rounds):
    rejections = {}
    observation = b'\n'.join((
        b'{"integrated_tick":1,"position":[-0,0,0]}', b'{"intro_control":true}',
        b'{"scene_counters":[1,0,1]}', b'{"startup_status":[]}',
        b'{"course_tick":true}', b'{"proc_order":[]}',
        b'{"motion_state":true}', b'{"landing_effect":true}'))
    assert _frames(observation, 1) != _frames(observation.replace(b'[-0,', b'[0,'), 1)
    jump = (ControllerRecord(126, 1024), ControllerRecord(136, 0))
    with ReplaySession(executable, asset_root, SEED) as session:
        assert session.mode == 'input' and session.max_ticks == 140
        assert json.loads(session.provenance_json)['mode'] == '--integrated-input-probe'
        first_tick = session.run(1)
        negative_zero = replace(first_tick, frames=_frames(observation, 1)).frame(1)[0]['position'][0]
        assert math.copysign(1., negative_zero) == -1.
        prefix = session.run(125)
        token = session.checkpoint(prefix)
        assert token.tick == 125 and token.seed == SEED
        assert json.loads(token.provenance_json)['source_attestation_policy'] == SOURCE_ATTESTATION_POLICY
        assert json.loads(token.provenance_json)['runtime_validation_policy'] == 'full-content-hashes-on-every-request'
        assert token.prefix_transport == prefix.controller_transport
        saved_token = asdict(token)
        prefix_cost_runs = [prefix]
        all_a, all_b, executions = [], [], []
        for iteration in range(rounds):
            restored = session.restore(token)
            assert restored.stdout == prefix.stdout and restored.frames == prefix.frames
            prefix_cost_runs.append(restored)
            a1 = session.restore(token, 140)
            b = session.restore(token, 140, jump)
            a2 = session.restore(token, 140)
            assert a1.stdout == a2.stdout and a1.frames == a2.frames
            assert a1.frames[:125] == b.frames[:125] == prefix.frames
            assert a1.frames[125:] != b.frames[125:]
            assert all(frame[0]['motion_id'] == 14 for frame in (a1.frame(n) for n in range(125, 141)))
            assert [b.frame(n)[0]['motion_id'] for n in range(126, 141)] == [24] * 3 + [25] * 12
            assert b.frame(136)[1]['controller_released'] == 1024
            assert b.frame(140)[1]['controller_button'] == 0
            assert all(group[4]['target_count'] == group[4]['remaining_target_count'] == 10
                       for result in (a1, b, a2) for group in (json.loads(f) for f in result.frames))
            assert asdict(token) == saved_token
            all_a.extend((a1, a2))
            all_b.append(b)
            executions.append({'iteration': iteration + 1, 'restore125': summary(restored),
                               'A1': summary(a1), 'B': summary(b), 'A2': summary(a2)})
        assert all(result.stdout == all_a[0].stdout for result in all_a)
        assert all(result.stdout == all_b[0].stdout for result in all_b)
        oracle = oracle_check(all_b[0])

        # A nonempty held prefix must preserve the original pad/history path.
        held_prefix = session.run(130, jump[:1])
        held_token = session.checkpoint(held_prefix)
        held_restore = session.restore(held_token, 140, jump[1:])
        assert held_restore.stdout == all_b[0].stdout
        final_restore = session.restore(session.checkpoint(all_b[0]))
        assert final_restore.stdout == all_b[0].stdout

        rejection(rejections, 'token_seed', lambda: session.restore(replace(token, seed=1)),
                  'provenance mismatch')
        for field in ('executable_sha256', 'build_report_sha256', 'build_source_ledger_sha256',
                      'replay_py_sha256', 'package_sha256', 'source_attestation_policy',
                      'runtime_validation_policy'):
            provenance = json.loads(token.provenance_json)
            provenance[field] = '<changed>'
            altered = replace(token, provenance_json=json.dumps(provenance).encode())
            rejection(rejections, f'token_{field}', lambda altered=altered: session.restore(altered),
                      'provenance mismatch')
        rejection(rejections, 'rewrite_prefix',
                  lambda: session.restore(token, 140, (ControllerRecord(125, 1024),)),
                  'cannot rewrite checkpoint prefix')
        rejection(rejections, 'prefix_transport_hash',
                  lambda: session.restore(replace(token, prefix_transport=token.prefix_transport + b'\0')),
                  'prefix transport changed')
        rejection(rejections, 'prefix_state_mismatch',
                  lambda: session.restore(replace(token, prefix_state_sha256='0' * 64)),
                  'did not reproduce checkpoint prefix state', RuntimeError)
        rejection(rejections, 'rewind_horizon', lambda: session.restore(token, 124),
                  'precedes checkpoint')
        rejection(rejections, 'beyond140', lambda: session.restore(token, 141), '1..140')
        rejection(rejections, 'late_record',
                  lambda: session.restore(token, 140, (ControllerRecord(141, 0),)),
                  'within horizon')
        rejection(rejections, 'unsupported_buttons',
                  lambda: session.run(140, (ControllerRecord(126, 256),)), 'neutral or X')
        rejection(rejections, 'nonneutral_analog',
                  lambda: session.run(140, (ControllerRecord(126, 1024, axes=(.5, 0, 0, 0, 0, 0)),)),
                  'neutral analog')
        rejection(rejections, 'duplicate_records',
                  lambda: session.run(140, (ControllerRecord(126, 1024), ControllerRecord(126, 0))),
                  'increasing ticks')
        rejection(rejections, 'immutable_token', lambda: setattr(token, 'tick', 124),
                  "cannot assign to field", FrozenInstanceError)
        rejection(rejections, 'immutable_session_seed', lambda: setattr(session, 'seed', 1),
                  'seed', AttributeError)
        rejection(rejections, 'immutable_session_executable',
                  lambda: setattr(session, 'executable', Path('/unused/changed-native')),
                  'executable', AttributeError)
        rejection(rejections, 'immutable_session_mode', lambda: setattr(session, 'mode', 'target'),
                  'mode', AttributeError)
        rejection(rejections, 'immutable_session_max_ticks', lambda: setattr(session, 'max_ticks', 150),
                  'max_ticks', AttributeError)
        rejection(rejections, 'unknown_mode',
                  lambda: ReplaySession(executable, asset_root, SEED, mode='failure'),
                  'mode must be input or target')
        package = session._packages['status']
        original = package.read_bytes()
        try:
            package.write_bytes(original + b'\0')
            rejection(rejections, 'materialized_package_changed', lambda: session.restore(token),
                      'provenance changed')
        finally:
            package.write_bytes(original)
        # Check stale-build rejection without changing any existing build/source.
        with tempfile.TemporaryDirectory(prefix='btt-replay-stale-') as directory:
            directory = Path(directory)
            shutil.copy2(session.executable, directory / session.executable.name)
            build = json.loads(session.build_report.read_bytes())
            first_source = next(iter(build['source_sha256']))
            build['source_sha256'][first_source] = '0' * 64
            (directory / 'build-report.json').write_text(json.dumps(build))
            rejection(rejections, 'stale_build_source',
                      lambda: ReplaySession(directory / session.executable.name, asset_root, SEED),
                      'stale native build source')

        attestation_fixture = private_attestation_fixture(session, asset_root, all_b[0], rejections)

        neutral_costs = cost_summary(all_a)
        prefix_costs = cost_summary(prefix_cost_runs)
        report = {
            'checkpoint': 'bounded native input cold replay A/B/A', 'passed': True,
            'negative_zero_frame_hash_distinguished': True,
            'restore_method': 'one clean child process per request, replay immutable seed and input prefix',
            'workload': {'seed': SEED, 'fork_tick': 125, 'end_tick': 140, 'rounds': rounds,
                         'A': 'neutral input', 'B': 'X press126, held126..135, release136',
                         'mode': '--integrated-input-probe'},
            'provenance': json.loads(session.provenance_json),
            'source_attestation': {'policy': SOURCE_ATTESTATION_POLICY,
                                   'seconds_once_at_construction': session.source_attestation_seconds,
                                   'file_count': json.loads(session.provenance_json)['source_attestation_file_count'],
                                   'private_fixture_verification': attestation_fixture},
            'source_sha256': {str(path.relative_to(ROOT)): digest(path) for path in (
                Path(__file__).resolve(), ROOT / 'research/target-test/native/replay.py',
                ROOT / 'research/target-test/native/test_integrated_target.py')},
            'token': {'tick': token.tick, 'seed': token.seed,
                      'provenance_sha256': hashlib.sha256(token.provenance_json).hexdigest(),
                      'prefix_transport_hex': token.prefix_transport.hex(),
                      'prefix_sha256': token.prefix_sha256,
                      'prefix_state_sha256': token.prefix_state_sha256},
            'preparation_seconds': session.preparation_seconds,
            'initial_one_tick': summary(first_tick), 'initial_prefix': summary(prefix),
            'executions': executions, 'held_prefix130': summary(held_prefix),
            'held_prefix_restore140': summary(held_restore), 'final_token_restore140': summary(final_restore),
            'oracle_comparisons_B': oracle, 'rejections': rejections,
            'qualification': {'neutral_prefix_oracle_ticks': 125,
                              'jump_B_oracle_ticks': 140,
                              'neutral_A126_140': 'native-state and replay determinism checks only'},
            'costs': {'median_restore125': prefix_costs, 'median_neutral140': neutral_costs,
                      'median_jump140': cost_summary(all_b),
                      'estimated_15_extra_ticks_child_seconds':
                          neutral_costs['cold_replay_child_seconds'] - prefix_costs['cold_replay_child_seconds'],
                      'units': 'wall-clock seconds',
                      'measurement': 'Popen spawn timed separately; subsequent child completion includes remaining cold native initialization, replay, JSON output and exit; total also includes full runtime artifact hashes, token validation, transport and parsing. Build source bytes are attested once at construction.',
                      'increment_estimate': 'Difference of observed median140 and median125 child intervals; this is a noisy diagnostic estimate, not direct engine stepping timing.'},
            'limits': ['No engine-memory snapshot, same-process reset or worker scaling.',
                       'Retained oracle qualification covers the neutral prefix through125 and JumpF B through140. Neutral A126..140 has native-state and deterministic replay checks only.',
                       'A/B/A determinism applies to these fixtures only; accepted arbitrary X timelines do not inherit oracle qualification.',
                       'Tick140 bound and original native unsupported-path guards remain.',
                       'Source freshness is attested at session construction only; later worktree source edits are explicitly allowed while executable, build report, wrapper and package content remains pinned on every request.',
                       'No target-route RNG or whole-course performance qualification.',
                       'ASan builds disable leak detection for the existing one-process harness; address/undefined behavior checks remain enabled.'],
        }
    rejection(rejections, 'closed_session', lambda: session.restore(token), 'session is closed')
    return report, all_a[0].stdout, all_b[0].stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, default=Path('build/native-skeleton/scene-start-probe'))
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--rounds', type=int, default=3)
    parser.add_argument('--report', type=Path)
    parser.add_argument('--compare-executable', type=Path)
    args = parser.parse_args()
    if not 1 <= args.rounds <= 10:
        parser.error('--rounds must be in 1..10')
    if args.report and args.report.exists():
        parser.error('refusing to overwrite an existing replay report')
    report, a, b = verify(args.executable, args.asset_root, args.rounds)
    if args.compare_executable:
        other, other_a, other_b = verify(args.compare_executable, args.asset_root, args.rounds)
        assert a == other_a and b == other_b, 'optimized/sanitized replay outputs differ'
        report = {'checkpoint': 'bounded native input cold replay A/B/A both builds',
                  'passed': True, 'optimized_sanitized_stdout_equal': True,
                  'builds': [report, other]}
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        with args.report.open('x') as handle:
            json.dump(report, handle, indent=2)
            handle.write('\n')
    builds = report.get('builds', [report])
    print(json.dumps({'passed': True, 'builds': len(builds), 'rounds_per_build': args.rounds,
                      'fork_tick': 125, 'end_tick': 140,
                      'rejections_per_build': [len(build['rejections']) for build in builds],
                      'costs': [build['costs'] for build in builds]}))


if __name__ == '__main__':
    main()
