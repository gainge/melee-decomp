#!/usr/bin/env python3
"""Course transport/parser guards and fresh-process completion/failure replay."""
from dataclasses import asdict, FrozenInstanceError, replace
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
from statistics import median
import struct
import sys
import tempfile
import warnings

import course_replay as api
from course_replay import (ControllerRecord, CourseProtocolError, CourseSession,
                           ROOT, _parse_output, _transport)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rejection(cases, name, fn, expected, exception=ValueError):
    try:
        fn()
    except exception as error:
        assert expected in str(error), (name, str(error))
        cases[name] = str(error)
    else:
        raise AssertionError(f'{name} was accepted')


def observation(ticks=1, *, terminal=None, negative_zero=False):
    rows = []
    for tick in range(1, ticks+1):
        final = tick == ticks and terminal is not None
        state = {'integrated_tick': tick, 'match_outcome': terminal if final else 0,
                 'scene_phase': int(final), 'hud_enabled': False, 'rng_seed': 10,
                 'scene_frames': tick, 'timer_seconds': tick//60, 'timer_subframes': tick%60,
                 'position': [0, 0, 0]}
        remaining = 0 if final and terminal == 6 else 10
        group = [state, {'intro_control': True}, {'scene_counters': [tick, 0, tick]},
                 {'startup_status': []}, {'course_tick': True, 'target_count': 10,
                  'remaining_target_count': remaining, 'targets': [{}]*remaining},
                 {'proc_order': []}, {'motion_state': True}, {'landing_effect': True}]
        rows.extend(json.dumps(r, separators=(',', ':')).encode() for r in group)
    if terminal is not None:
        marker = {'course_terminal': True, 'completed_ticks': ticks, 'outcome': terminal,
                  'remaining_targets': remaining, 'match_frames': ticks,
                  'timer_seconds': ticks//60, 'timer_subframes': ticks%60,
                  'stop_reason': {6: 'completed', 4: 'failed'}[terminal],
                  'stock': int(terminal == 6), 'rng_seed': 10}
        rows.append(json.dumps(marker, separators=(',', ':')).encode())
    value = b'\n'.join(rows)+b'\n'
    return value.replace(b'"position":[0,', b'"position":[-0,') if negative_zero else value


def unit_checks():
    cases = {}
    live, failed, complete = observation(), observation(2, terminal=4), observation(3, terminal=6)
    assert _parse_output(live, 1).stop_reason == 'horizon'
    assert _parse_output(failed, 447).stop_reason == 'failed'
    assert _parse_output(complete, 447).stop_reason == 'completed'
    assert _parse_output(complete, 3) == _parse_output(complete, 447)
    assert _parse_output(observation(negative_zero=True), 1).frames != _parse_output(live, 1).frames
    rejection(cases, 'empty_native_output', lambda: _parse_output(b'', 1), 'no complete ticks', CourseProtocolError)
    rejection(cases, 'short_live_output', lambda: _parse_output(live, 2), 'without a terminal', CourseProtocolError)
    rejection(cases, 'incomplete_group', lambda: _parse_output(b'\n'.join(live.splitlines()[:-1]), 1), 'incomplete', CourseProtocolError)
    rejection(cases, 'nonsequential_group', lambda: _parse_output(live.replace(b'"integrated_tick":1', b'"integrated_tick":2'), 1), 'nonsequential', CourseProtocolError)
    rejection(cases, 'orphan_row', lambda: _parse_output(live+b'{"motion_state":true}\n', 1), 'orphan', CourseProtocolError)
    rejection(cases, 'missing_terminal_marker', lambda: _parse_output(b'\n'.join(failed.splitlines()[:-1]), 447), 'without a terminal', CourseProtocolError)
    rejection(cases, 'duplicate_terminal', lambda: _parse_output(failed+failed.splitlines()[-1]+b'\n', 447), 'misplaced', CourseProtocolError)
    rejection(cases, 'continued_terminal', lambda: _parse_output(failed+live, 447), 'misplaced', CourseProtocolError)
    rejection(cases, 'marker_rng_disagreement', lambda: _parse_output(failed.rsplit(b'"rng_seed":10', 1)[0]+b'"rng_seed":11}\n', 447), 'rng_seed disagrees', CourseProtocolError)
    rejection(cases, 'marker_requested_horizon', lambda: _parse_output(failed.replace(b'"course_terminal":true', b'"course_terminal":true,"requested_horizon":447'), 447), 'fields', CourseProtocolError)
    rejection(cases, 'target_count_disagreement', lambda: _parse_output(live.replace(b'"remaining_target_count":10', b'"remaining_target_count":9'), 1), 'target counts', CourseProtocolError)
    rejection(cases, 'boolean_marker_tick', lambda: _parse_output(failed.replace(b'"completed_ticks":2', b'"completed_ticks":true'), 447), 'completed_ticks disagrees', CourseProtocolError)
    rejection(cases, 'nonfinite_json', lambda: _parse_output(live.replace(b'"position":[0,', b'"position":[NaN,'), 1), 'invalid native course JSON', CourseProtocolError)
    rejection(cases, 'unsupported_terminal_stock', lambda: _parse_output(failed.replace(b'"stock":0', b'"stock":1'), 447), 'completion/failure', CourseProtocolError)
    rejection(cases, 'floating_declared_target_count', lambda: _parse_output(live.replace(b'"target_count":10', b'"target_count":10.0'), 1), 'target counts', CourseProtocolError)
    rejection(cases, 'legacy_failure_state', lambda: _parse_output(live+b'{"failure_state":true}\n', 1), 'unsupported native course diagnostic', CourseProtocolError)
    rejection(cases, 'unknown_diagnostic', lambda: _parse_output(live+b'{"unexpected":true}\n', 1), 'unsupported native course diagnostic', CourseProtocolError)
    rejection(cases, 'JSON_float_overflow', lambda: _parse_output(live.replace(b'"position":[0,', b'"position":[1e400,'), 1), 'invalid native course JSON', CourseProtocolError)
    for output, horizon in ((live, 1), (failed, 447), (complete, 447), (complete, 3)):
        full = _parse_output(output, horizon)
        assert api._summarize_output(output, horizon) == (len(full.frames), full.terminal_json,
                                                          full.remaining_targets, full.stop_reason)
    for name, output, horizon, text in (
        ('empty_native_output', b'', 1, 'no complete ticks'),
        ('short_live_output', live, 2, 'without a terminal'),
        ('incomplete_group', b'\n'.join(live.splitlines()[:-1]), 1, 'incomplete'),
        ('nonsequential_group', live.replace(b'"integrated_tick":1', b'"integrated_tick":2'), 1, 'nonsequential'),
        ('orphan_row', live + b'{"motion_state":true}\n', 1, 'diagnostic'),
        ('duplicate_terminal', failed + failed.splitlines()[-1] + b'\n', 447, 'misplaced'),
        ('continued_terminal', failed + live, 447, 'misplaced'),
        ('marker_tick_disagreement', failed.replace(b'"completed_ticks":2', b'"completed_ticks":3'), 447, 'fields'),
        ('legacy_failure_state', live + b'{"failure_state":true}\n', 1, 'unsupported native course diagnostic'),
    ):
        rejection(cases, 'summary_' + name, lambda output=output, horizon=horizon: api._summarize_output(output, horizon),
                  text, CourseProtocolError)
    # Real transported f32 multiply/divide, including the retained negative79/80.
    f32 = lambda x: struct.unpack('<f', struct.pack('<f', x))[0]
    for x, y in ((-79/80, 0), (0, -1), (0, 0), (51/80, 61/80)):
        records = (ControllerRecord(1, 0xf20, axes=(f32(x), f32(y), 0., 0., 0., 0.)),)
        payload = _transport(records, 447)
        assert api._records(payload, 447) == records
    for name, records, text in (
        ('negative_zero_main', (ControllerRecord(1, 0, axes=(-0., 0., 0., 0., 0., 0.)),), 'source scale'),
        ('negative_zero_other', (ControllerRecord(1, 0, axes=(0., 0., 0., -0., 0., 0.)),), 'source scale'),
        ('unsupported_diagonal', (ControllerRecord(1, 0, axes=(.5, .5, 0., 0., 0., 0.)),), 'direction'),
        ('unsupported_quantization', (ControllerRecord(1, 0, axes=(.123, 0., 0., 0., 0., 0.)),), 'quantization'),
        ('unsupported_buttons', (ControllerRecord(1, 16),), 'A/B/X/Y/R'),
        ('unsupported_port', (ControllerRecord(1, 0, port=1),), 'port 0'),
        ('boolean_tick', (ControllerRecord(True, 0),), 'increasing'),
        ('duplicate_records', (ControllerRecord(1, 0), ControllerRecord(1, 0)), 'increasing'),
        ('nonfinite_analog', (ControllerRecord(1, 0, axes=(float('nan'),)*6),), 'finite'),
        ('invalid_analog_type', (ControllerRecord(1, 0, axes=('bad',)*6),), 'finite'),
        ('active_secondary_axis', (ControllerRecord(1, 0, axes=(0., 0., 1., 0., 0., 0.)),), 'neutral other'),
    ):
        rejection(cases, name, lambda records=records: _transport(records, 447), text)
    rejection(cases, 'horizon448', lambda: _transport((), 448), '1..447')
    return {'unit_only': True, 'native_execution_performed': False,
            'negative_zero_raw_prefix_distinguished': True, 'early_terminal_not_padded': True,
            'rejections': cases}


def summary(result):
    return {'requested_horizon': result.requested_horizon, 'actual_ticks': result.actual_ticks,
            'outcome': result.outcome, 'stop_reason': result.stop_reason,
            'remaining_targets': result.remaining_targets, 'match_frames': result.match_frames,
            'timer_seconds': result.timer_seconds, 'timer_subframes': result.timer_subframes,
            'child_pid': result.child_pid, 'stdout_sha256': hashlib.sha256(result.stdout).hexdigest(),
            'state_sha256': result.state_sha256, 'costs': asdict(result.costs)}


def private_fixture(session, asset_root, prefix, cases):
    """Copied artifacts only; never mutate real files for drift tests.

    Source-tree drift is advisory: a build report carrying an old source ledger
    that no longer matches the tree warns and still runs.
    """
    with tempfile.TemporaryDirectory(prefix='btt-course-runtime-') as directory:
        root = Path(directory)
        source = root / 'probe_source.c'
        original_source = b'/* private source */\n'
        source.write_bytes(original_source)
        for path in session._pins:
            if path.suffix == '.py' and path.is_relative_to(ROOT):
                target = root / path.relative_to(ROOT)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, target)
        code = root / 'research/target-test/native/course_replay.py'
        native = root / 'build/probe/scene-start-probe'
        native.parent.mkdir(parents=True)
        shutil.copy2(session.executable, native)
        report = native.parent / 'build-report.json'
        build = json.loads(session.build_report.read_bytes())
        ledgerless = json.dumps({k: v for k, v in build.items() if k != 'source_sha256'})
        build['source_sha256'] = {source.name: hashlib.sha256(original_source).hexdigest()}
        report.write_text(json.dumps(build))
        name = 'private_course_replay_fixture'
        spec = importlib.util.spec_from_file_location(name, code)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        try:
            spec.loader.exec_module(module)
            def collect(function):
                with warnings.catch_warnings(record=True) as caught:
                    warnings.simplefilter('always')
                    result = function()
                return result, [str(w.message) for w in caught if issubclass(w.category, RuntimeWarning)]
            opened = lambda: module.CourseSession(native, asset_root, session.seed, source_root=root)
            fixture, messages = collect(opened)
            assert not messages, messages
            with fixture:
                record = module.ControllerRecord(1, 0)
                before = fixture.run(84, (record,))
                assert before.stdout == prefix.stdout
                token = fixture.checkpoint(before)
                source.write_bytes(original_source+b'/* changed */\n')
                assert fixture.restore(token).stdout == before.stdout
                later, messages = collect(opened)
                with later:
                    assert len(messages) == 1 and 'rebuild is advisable' in messages[0], messages
                    assert later.provenance_json == fixture.provenance_json
                    assert later.run(84, (record,)).stdout == before.stdout
                advisory = messages[0]
                source.unlink()
                missing, messages = collect(opened)
                with missing:
                    assert len(messages) == 1, messages
                # Reports written without a ledger neither warn nor fail.
                plain_dir = root / 'ledgerless'
                plain_dir.mkdir()
                shutil.copy2(native, plain_dir / native.name)
                (plain_dir / 'build-report.json').write_text(ledgerless)
                plain, messages = collect(lambda: module.CourseSession(
                    plain_dir / native.name, asset_root, session.seed, source_root=root))
                with plain:
                    assert not messages, messages
                    assert plain.run(84, (record,)).stdout == before.stdout
                for label, path in (('binary_drift', native), ('build_report_drift', report),
                                    ('replay_code_drift', code), ('search_code_drift', code.with_name('course_search.py')),
                                    ('utility_code_drift', code.with_name('prepare_status.py'))):
                    data = path.read_bytes()
                    try:
                        path.write_bytes(data+b'\n')
                        rejection(cases, label, lambda: fixture.restore(token), 'provenance changed')
                    finally:
                        path.write_bytes(data)
                for label, path in fixture._packages.items():
                    data = path.read_bytes()
                    try:
                        path.write_bytes(data+b'\0')
                        rejection(cases, label+'_package_drift', lambda: fixture.restore(token), 'provenance changed')
                    finally:
                        path.write_bytes(data)
                return {'existing_session_raw_replay_unchanged': True,
                        'changed_source_advisory_only': advisory,
                        'missing_source_advisory_only': True,
                        'ledgerless_report_runs_without_warning': True}
        finally:
            sys.modules.pop(name, None)


def verify(executable, asset_root, rounds):
    import course_fixtures as fixture
    data = fixture.references()
    cases, executions, a_runs, b_runs = {}, [], [], []
    with CourseSession(executable, asset_root, fixture.SEED) as session:
        prefix = session.run(fixture.FORK_TICK, data['prefix'])
        token = session.checkpoint(prefix)
        complete = tuple(r for r in data['completion_records'] if r.tick > token.tick)
        failed = tuple(r for r in data['failure_records'] if r.tick > token.tick)
        for iteration in range(rounds):
            a1 = session.restore(token, 447, complete)
            b = session.restore(token, 447, failed)
            a2 = session.restore(token, 447, complete)
            assert a1.stdout == a2.stdout and a1.actual_ticks == 447 and a1.outcome == 6
            assert b.actual_ticks == 177 and b.outcome == 4 and b.requested_horizon == 447
            assert a1.frames[:84] == b.frames[:84] == prefix.frames
            assert a1.frames[84:177] != b.frames[84:]
            a_runs.extend((a1, a2)); b_runs.append(b)
            executions.append({'iteration': iteration+1, 'A1': summary(a1), 'B': summary(b), 'A2': summary(a2)})
        assert len({r.stdout for r in a_runs}) == len({r.stdout for r in b_runs}) == 1
        bounded = session.restore(token, 176, failed)
        assert bounded.actual_ticks == bounded.requested_horizon == 176
        assert bounded.outcome == 0 and bounded.stop_reason == 'horizon' and bounded.terminal_json is None
        bounded_token = session.checkpoint(bounded)
        terminal_from_bounded = session.restore(bounded_token, 177)
        assert terminal_from_bounded.stdout == b_runs[0].stdout
        core = fixture.completion.baseline.compare_core
        comparisons = []
        for label, rows in data['completion_rows'].items():
            comparison = core([a_runs[0].frame(n) for n in range(1, 448)], rows, 447)
            assert comparison['first_divergence'] is None
            comparisons.append({'fixture': label, 'path': 'completion447', **comparison})
        for label, rows in data['failure_rows'].items():
            comparison = core([b_runs[0].frame(n) for n in range(1, 178)], rows, 177)
            assert comparison['first_divergence'] is None
            comparisons.append({'fixture': label, 'path': 'failure177', **comparison})
        # Future records were valid request inputs, but never applied after177.
        future = session.restore(token, 447, failed+(ControllerRecord(400, 1024),))
        assert future.stdout == b_runs[0].stdout
        terminal = session.checkpoint(future)
        assert api._records(terminal.prefix_transport, 177) == data['failure_records']
        terminal_restore = session.restore(terminal)
        assert terminal_restore.stdout == future.stdout and terminal_restore.requested_horizon == 177
        completed_terminal = session.checkpoint(a_runs[0])
        assert session.restore(completed_terminal).stdout == a_runs[0].stdout
        rejection(cases, 'terminal_continuation', lambda: session.restore(terminal, 178), 'cannot continue')
        rejection(cases, 'terminal_suffix', lambda: session.restore(terminal, 177, (ControllerRecord(177, 0),)), 'cannot continue')
        for field, value in (('tick', 83), ('seed', 1), ('provenance_json', b'{}'),
                             ('prefix_transport', token.prefix_transport+b'\0'),
                             ('prefix_state_sha256', '0'*64), ('prefix_sha256', '0'*64),
                             ('terminal_json', b'{}'), ('integrity', '0'*64)):
            rejection(cases, 'token_'+field, lambda field=field, value=value: session.restore(replace(token, **{field: value})), 'integrity mismatch')
        altered = replace(token, prefix_transport=api._transport((ControllerRecord(1, 1024),), 84))
        altered = replace(altered, prefix_sha256=hashlib.sha256(altered.prefix_transport).hexdigest())
        rejection(cases, 'token_recomputed_public_digest', lambda: session.restore(altered), 'integrity mismatch')
        rejection(cases, 'rewrite_prefix', lambda: session.restore(token, 447, (ControllerRecord(84, 0),)), 'cannot rewrite')
        rejection(cases, 'backward_horizon', lambda: session.restore(token, 83), 'precedes')
        rejection(cases, 'beyond447', lambda: session.restore(token, 448), '1..447')
        rejection(cases, 'altered_result', lambda: session.checkpoint(replace(prefix, actual_ticks=83)), 'observations changed')
        rejection(cases, 'foreign_token_type', lambda: session.restore(object()), 'course token')
        rejection(cases, 'immutable_token', lambda: setattr(token, 'tick', 83), 'cannot assign', FrozenInstanceError)
        for field, value in (('seed', 1), ('executable', Path('/unused')), ('mode', '--other'), ('max_ticks', 448)):
            rejection(cases, 'immutable_'+field, lambda field=field, value=value: setattr(session, field, value), field, AttributeError)
        private = private_fixture(session, asset_root, prefix, cases)
        with CourseSession(executable, asset_root, fixture.SEED) as other:
            rejection(cases, 'foreign_session_token', lambda: other.restore(token), 'integrity mismatch')
        costs = lambda values: {key: median(getattr(r.costs, key) for r in values) for key in asdict(values[0].costs)}
        report = {'passed': True, 'workload': {'fork_tick': 84, 'requested_horizon': 447,
                  'rounds': rounds, 'A': 'retained40-record completion447', 'B': 'retained X85..94/release95 failure177'},
                  'provenance': json.loads(session.provenance_json), 'preparation_seconds': session.preparation_seconds,
                  'private_runtime_fixture': private,
                  'prefix': summary(prefix), 'executions': executions, 'oracle_core_comparisons': comparisons,
                  'live_bounded176': summary(bounded), 'restore_stock_loss_prefix_to177': summary(terminal_from_bounded),
                  'unapplied_future_record': summary(future), 'terminal_restore': summary(terminal_restore),
                  'applied_terminal_transport_hex': terminal.prefix_transport.hex(), 'rejections': cases,
                  'decoder_sha256': fixture.decoder_provenance(), 'reference_manifest': data['manifest'],
                  'costs': {'median_completion447': costs(a_runs), 'median_failure177': costs(b_runs),
                            'units': 'wall seconds including full runtime hashes, token validation, cold startup/replay/output and parsing'},
                  'limits': ['Fresh processes; no engine-memory snapshot or worker scaling.',
                             'Only these retained completion/failure input fixtures inherit their original core oracle qualification.',
                             'Movement, callback and initialized early geometry qualification belongs to the independent backend verifier.',
                             'No later guest projectile/contact/inventory oracle or engine-only throughput claim.',
                             'ASan leak detection disabled under the established one-process convention.']}
    rejection(cases, 'closed_session', lambda: session.restore(token), 'session is closed')
    return report, a_runs[0].stdout, b_runs[0].stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--unit-only', action='store_true')
    parser.add_argument('--executable', type=Path)
    parser.add_argument('--compare-executable', type=Path)
    parser.add_argument('--asset-root', type=Path)
    parser.add_argument('--rounds', type=int, default=3)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    units = unit_checks()
    if args.unit_only:
        print(json.dumps(units)); return
    if not args.executable or not args.asset_root or not args.report or not 1 <= args.rounds <= 10:
        parser.error('acceptance requires executable, asset-root, fresh report and rounds1..10')
    if args.report.exists():
        parser.error('refusing to overwrite existing report')
    primary, a, b = verify(args.executable, args.asset_root, args.rounds)
    report = {'passed': True, 'unit_checks': units, 'primary': primary,
              'test_sha256': {str(p.relative_to(ROOT)): digest(p) for p in
                              (Path(__file__).resolve(), Path(__file__).with_name('course_fixtures.py'))}}
    raw = args.report.with_suffix('').with_name(args.report.stem+'-stdout')
    raw.mkdir(parents=True, exist_ok=False)
    artifacts = {}
    for name, content in (('primary-completion', a), ('primary-failure', b)):
        path = raw / (name+'.jsonl'); path.write_bytes(content)
        artifacts[name] = {'path': str(path), 'sha256': digest(path)}
    if args.compare_executable:
        comparison, aa, bb = verify(args.compare_executable, args.asset_root, args.rounds)
        assert a == aa and b == bb
        report['comparison'], report['optimized_sanitized_stdout_equal'] = comparison, True
        for name, content in (('comparison-completion', aa), ('comparison-failure', bb)):
            path = raw / (name+'.jsonl'); path.write_bytes(content)
            artifacts[name] = {'path': str(path), 'sha256': digest(path)}
    report['raw_artifacts'] = artifacts
    args.report.parent.mkdir(parents=True, exist_ok=True)
    with args.report.open('x') as handle:
        json.dump(report, handle, indent=2); handle.write('\n')
    print(json.dumps({'passed': True, 'report': str(args.report), 'raw_artifacts': artifacts}))


if __name__ == '__main__':
    main()
