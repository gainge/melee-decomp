#!/usr/bin/env python3
"""Check fixed-prefix89 B90 versus noB, baseline oracle and cold A/B/A."""
from dataclasses import asdict, replace
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
from statistics import median
import struct
import subprocess
import sys
import tempfile

from replay import (ControllerRecord, GROUP_KEYS, ReplayCosts, ReplayExecutionError,
                    ReplaySession, ROOT, SOURCE_ATTESTATION_POLICY, _frames, _transport)
from target_search import (CANDIDATES, SCHEMA, END_TICK, FORK_TICK, SEED, branch_records,
                           candidate_summary, evaluate, prefix_records, search,
                           search_summary, suffix_records)
from test_integrated_target import compare_core, compare_interaction, controller, references
from test_replay import rejection
from prepare_assets import Archive


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def observed_prefix(stdout, tick):
    """Return original complete frame bytes even when a later child traps."""
    lines, completed, active = stdout.splitlines(), 0, False
    for index, line in enumerate(lines):
        row = json.loads(line)
        if 'integrated_tick' in row:
            active = True
            assert row['integrated_tick'] == completed + 1
            group = lines[index:index + len(GROUP_KEYS)]
            assert len(group) == len(GROUP_KEYS)
            assert all(key in json.loads(value) for key, value in zip(GROUP_KEYS, group))
            completed += 1
            if completed == tick:
                return _frames(b'\n'.join(lines[:index + len(GROUP_KEYS)]), tick)
    assert active and completed >= tick, ('missing prefix', completed, tick)


def native_bytes(candidate):
    return candidate.replay.stdout if candidate.replay else candidate.failure.stdout


def same_candidate(first, second):
    assert (first.choice, first.status, first.remaining_targets) == (second.choice, second.status, second.remaining_targets)
    assert native_bytes(first) == native_bytes(second)
    if first.failure:
        assert first.failure.returncode == second.failure.returncode
        assert first.failure.stderr == second.failure.stderr


def pad_frames(records):
    pads, cursor, pad = [], 0, None
    for tick in range(1, END_TICK + 1):
        if cursor < len(records) and records[cursor].tick == tick:
            record = records[cursor]
            pad = (record.buttons, struct.pack('<6f', *record.axes))
            cursor += 1
        pads.append(pad)
    return pads


def baseline_oracle(result, refs, manifest, causal):
    groups = [result.frame(tick) for tick in range(1, END_TICK + 1)]
    core, interaction = [], []
    for name, reference in refs.items():
        compared = compare_core(groups, reference['samples'][:END_TICK], END_TICK)
        assert compared['first_divergence'] is None and compared['equal_complete_ticks'] == END_TICK, (name, compared)
        core.append({'name': name, **compared})
        if 'projectile_boundaries' in reference:
            compared = compare_interaction(groups, reference, causal)
            assert compared['first_divergence'] is None and compared['checked_field_count'] == 606, (name, compared)
            interaction.append({'name': name, **compared})
    assert len(core) == 4 and len(interaction) == 2
    final = groups[-1][4]
    assert final['target_count'] == 10 and final['remaining_target_count'] == 9
    assert len(final['targets']) == 9 and 199 not in [target['slot'] for target in final['targets']]
    assert sorted((item['kind'], item['creation_serial']) for item in final['items']) == [(209, index) for index in range(1, 10)]
    return {'references': manifest, 'core_all_four': core, 'interaction_paired_projectile': interaction}


def private_runtime_guards(session, asset_root, expected, cases):
    """Mutate only private artifact copies; real native/worktree files stay intact."""
    with tempfile.TemporaryDirectory(prefix='btt-target-runtime-guards-') as directory:
        root = Path(directory)
        code = root / 'research/target-test/native/replay.py'
        code.parent.mkdir(parents=True)
        shutil.copy2(Path(__file__).with_name('replay.py'), code)
        native = root / 'build/probe/scene-start-probe'
        native.parent.mkdir(parents=True)
        shutil.copy2(session.executable, native)
        report = native.with_name('build-report.json')
        shutil.copy2(session.build_report, report)
        name = 'private_target_replay_fixture'
        specification = importlib.util.spec_from_file_location(name, code)
        module = importlib.util.module_from_spec(specification)
        sys.modules[name] = module
        try:
            specification.loader.exec_module(module)
            with module.ReplaySession(native, asset_root, SEED, mode='target', source_root=ROOT) as fixture:
                records = tuple(module.ControllerRecord(record.tick, record.buttons, record.port, record.axes)
                                for record in branch_records('B90'))
                baseline = fixture.run(END_TICK, records)
                assert baseline.stdout == expected.stdout
                token = fixture.checkpoint(baseline)
                for label, path in (('private_binary_drift', native),
                                    ('private_build_report_drift', report),
                                    ('private_wrapper_code_drift', code),
                                    ('target_effect_package_drift', fixture._packages['effect'])):
                    original = path.read_bytes()
                    try:
                        path.write_bytes(original + b'\0')
                        rejection(cases, label, lambda: fixture.restore(token), 'provenance changed')
                    finally:
                        path.write_bytes(original)
                assert fixture.restore(token).stdout == expected.stdout
        finally:
            sys.modules.pop(name, None)


def reject_motion_assets(session, asset_root):
    """Exercise the new noB row/graph/script guards in private package copies."""
    character = Archive((asset_root/'PlPc.dat').read_bytes())
    table = character.pointer(character.public('ftDataPichu') + 12)
    aj = (asset_root/'PlPcAJ.dat').read_bytes()
    startup = session._packages['startup'].read_bytes()
    pc = startup.index(b'BTTPCD1\0') + 8 + 12 + 24*4
    maj = startup.index(b'BTTMAJ1\0') + 12
    mutations = [('FallF21_flags', pc+table+21*24+16, struct.pack('>I', 0x40000016),
                  ('unsupported original FallF flags', 'unsupported integrated motion flags/dynamics'))]
    for motion in (18, 70):
        row = character.read(table+motion*24, '6I')
        animation = Archive(aj[row[1]:row[1]+row[2]])
        tree = animation.public(character.string(row[0]))
        base = maj + row[1] + 32
        mutations.extend([
            (f'motion{motion}_duration', base+tree+8, struct.pack('>f', 61.),
             ('Pichu Fall animation duration changed',)),
            (f'motion{motion}_node_count', base+animation.pointer(tree+12), b'\xff',
             ('invalid Pichu Fall node graph count',)),
        ])
        if motion == 18:
            mutations.append(('motion18_command_opcode', pc+row[3], struct.pack('>I', 63 << 26),
                              ('unsupported target motion command opcode',)))
            tracks = animation.pointer(tree+16)
            mutations.append(('motion18_stream', base+animation.pointer(tracks+8), b'\0',
                              ('unsupported animation opcode',)))
    results = {}
    with tempfile.TemporaryDirectory(prefix='btt-search-motion-corruption-') as directory:
        directory = Path(directory)
        package, timeline = directory/'startup.btt', directory/'controller.btt'
        timeline.write_bytes(_transport(branch_records('noB'), END_TICK, 'target'))
        command = [str(session.executable), str(package), str(END_TICK),
                   '--integrated-target-probe', f'--controller-timeline={timeline}',
                   f'--status-package={session._packages["status"]}',
                   f'--effect-package={session._packages["effect"]}', f'--seed={SEED}']
        for label, offset, value, messages in mutations:
            damaged = bytearray(startup)
            assert offset >= 0 and offset+len(value) <= len(damaged)
            damaged[offset:offset+len(value)] = value
            package.write_bytes(damaged)
            session._ready()  # Pinned real artifacts remain fully checked.
            child = subprocess.run(command, cwd=ROOT, env=session._environment,
                                   capture_output=True, timeout=30)
            rejected = child.returncode == 2 and any(message.encode() in child.stderr for message in messages)
            results[label] = {'rejected': rejected, 'exit_code': child.returncode,
                              'stderr': child.stderr.decode(errors='replace'),
                              'stdout_sha256': hashlib.sha256(child.stdout).hexdigest()}
            assert rejected, (label, results[label])
    session._ready()
    return results


def verify(executable, asset_root, rounds):
    refs, manifest, horizon, causal = references()
    assert horizon == END_TICK
    reference_pad, reference_records = controller(refs['projectile-hit-01']['samples'][:END_TICK])
    assert _transport(branch_records('B90'), END_TICK, 'target') == reference_pad
    original_pads = pad_frames(branch_records('B90'))
    for choice in CANDIDATES:
        pads = pad_frames(branch_records(choice))
        assert [(buttons & ~512, axes) for buttons, axes in pads] == [
            (buttons & ~512, axes) for buttons, axes in original_pads]
        assert [tick for tick, (buttons, _) in enumerate(pads, 1) if buttons & 512] == ([90] if choice == 'B90' else [])
        assert pads[:FORK_TICK] == original_pads[:FORK_TICK]
    cases, executions, all_candidates = {}, [], []
    with ReplaySession(executable, asset_root, SEED, mode='target') as session:
        assert session.mode == 'target' and session.max_ticks == END_TICK
        provenance = json.loads(session.provenance_json)
        assert provenance['mode'] == '--integrated-target-probe'
        assert provenance['source_attestation_policy'] == SOURCE_ATTESTATION_POLICY
        assert provenance['runtime_validation_policy'] == 'full-content-hashes-on-every-request'
        prefix = session.run(FORK_TICK, prefix_records())
        assert prefix.frame(FORK_TICK)[4]['remaining_target_count'] == 10
        token = session.checkpoint(prefix)
        saved_token = asdict(token)
        baseline = evaluate(session, token, 'B90')
        assert baseline.status == 'completed' and baseline.remaining_targets == 9
        oracle = baseline_oracle(baseline.replay, refs, manifest, causal)
        for iteration in range(rounds):
            a1 = evaluate(session, token, 'B90')
            branch = evaluate(session, token, 'noB')
            a2 = evaluate(session, token, 'B90')
            same_candidate(baseline, a1)
            same_candidate(a1, a2)
            assert observed_prefix(native_bytes(branch), FORK_TICK) == prefix.frames
            assert a1.replay.frames[:FORK_TICK] == a2.replay.frames[:FORK_TICK] == prefix.frames
            # Input omission must execute real JumpF at90, not cached SpecialAirN.
            branch90 = json.loads(observed_prefix(native_bytes(branch), 90)[-1])
            assert a1.replay.frame(90)[0]['motion_id'] == 342 and branch90[0]['motion_id'] == 25
            assert a1.replay.frame(90)[1]['controller_pressed'] & 512
            assert not branch90[1]['controller_pressed'] & 512
            if branch.replay:
                assert all(not branch.replay.frame(tick)[1]['controller_button'] & 512 for tick in range(1, 151))
                assert branch.remaining_targets == 10
                assert branch.replay.frame(147)[0]['motion_id'] == 27
                assert branch.replay.frame(150)[0]['motion_id'] == 67
                assert branch.replay.frame(150)[0]['anim_frame'] == 3.
            else:
                assert branch.remaining_targets is None and branch.failure is not None
            assert asdict(token) == saved_token
            all_candidates.extend((a1, branch, a2))
            executions.append({'iteration': iteration + 1, 'A1_B90': candidate_summary(a1),
                               'B_noB': candidate_summary(branch), 'A2_B90': candidate_summary(a2)})
        forward = search(session, token, CANDIDATES)
        reverse = search(session, token, tuple(reversed(CANDIDATES)))
        assert forward.best is not None and reverse.best is not None
        assert (forward.best.choice, forward.best.remaining_targets) == (reverse.best.choice, reverse.best.remaining_targets)
        assert forward.best.choice == 'B90' and forward.best.remaining_targets == 9
        per_choice = {candidate.choice: candidate for candidate in forward.candidates}
        for candidate in reverse.candidates + tuple(all_candidates):
            same_candidate(per_choice[candidate.choice], candidate)
        assert all(candidate.remaining_targets is None for candidate in forward.candidates if candidate.failure)

        rejection(cases, 'rewrite_prefix', lambda: session.restore(token, 150, (ControllerRecord(89, 512),)),
                  'cannot rewrite checkpoint prefix')
        rejection(cases, 'beyond150', lambda: session.restore(token, 151), '1..150')
        rejection(cases, 'token_seed', lambda: session.restore(replace(token, seed=1)), 'provenance mismatch')
        rejection(cases, 'prefix_bytes_changed', lambda: session.restore(replace(token, prefix_transport=token.prefix_transport + b'\0')),
                  'prefix transport changed')
        for field in ('mode', 'max_ticks', 'package_sha256'):
            changed = dict(provenance)
            changed[field] = '<changed>'
            rejection(cases, f'token_{field}',
                      lambda changed=changed: session.restore(replace(token, provenance_json=json.dumps(changed).encode())),
                      'provenance mismatch')
        rejection(cases, 'unsupported_choice', lambda: evaluate(session, token, 'B91'), 'B90 or noB only')
        rejection(cases, 'duplicate_search_order', lambda: search(session, token, ('B90', 'B90')), 'exactly once')
        rejection(cases, 'wrong_search_prefix', lambda: evaluate(session, replace(token, tick=88), 'B90'), 'exact retained prefix89')
        rejection(cases, 'target_unsupported_buttons', lambda: session.run(1, (ControllerRecord(1, 1),)), 'A/B/X/Y only')
        rejection(cases, 'target_diagonal', lambda: session.run(1, (ControllerRecord(1, 0, axes=(1., 1., 0., 0., 0., 0.)),)), 'quantization/direction')
        rejection(cases, 'target_off_grid', lambda: session.run(1, (ControllerRecord(1, 0, axes=(.123, 0., 0., 0., 0., 0.)),)), 'quantization/direction')
        rejection(cases, 'target_other_axis', lambda: session.run(1, (ControllerRecord(1, 0, axes=(0., 0., 1., 0., 0., 0.)),)), 'neutral other axes')
        rejection(cases, 'immutable_target_mode', lambda: setattr(session, 'mode', 'input'), 'mode', AttributeError)
        original_mode = session._native_mode
        try:
            session._native_mode = '--integrated-input-probe'
            rejection(cases, 'private_mode_binding_changed', lambda: session.restore(token), 'constructor-bound')
        finally:
            session._native_mode = original_mode
        with ReplaySession(executable, asset_root, SEED) as input_session:
            input_token = input_session.checkpoint(input_session.run(FORK_TICK))
            assert json.loads(input_token.provenance_json)['package_sha256']['effect'] != provenance['package_sha256']['effect']
            rejection(cases, 'input_token_into_target', lambda: session.restore(input_token), 'provenance mismatch')
            rejection(cases, 'target_token_into_input', lambda: input_session.restore(token), 'provenance mismatch')
            rejection(cases, 'input_session_search', lambda: evaluate(input_session, input_token, 'B90'), 'requires target mode')
        private_runtime_guards(session, asset_root, baseline.replay, cases)
        native_motion_rejections = reject_motion_assets(session, asset_root) if per_choice['noB'].replay else {}
        # A controlled native-child failure must never enter numeric ranking.
        # This doubles neither gameplay nor a path guard: it checks the API's
        # separate failure/result representations using a private fake session.
        class FailedChild:
            mode, seed = 'target', SEED
            def restore(self, *_):
                raise ReplayExecutionError(86, b'', b'unsupported path', ReplayCosts(0., 0., 0., 0., 0., 0.))
        failed = search(FailedChild(), token)
        assert failed.best is None and all(candidate.remaining_targets is None for candidate in failed.candidates)
        costs = {'median_candidate150': {field: median(getattr(candidate.replay.costs, field)
                                                     for candidate in all_candidates if candidate.replay)
                                         for field in asdict(baseline.replay.costs)},
                 'median_by_choice': {
                     choice: {field: median(getattr((candidate.replay or candidate.failure).costs, field)
                                               for candidate in all_candidates if candidate.choice == choice)
                                 for field in asdict(baseline.replay.costs)} for choice in CANDIDATES},
                 'search_forward_seconds': forward.wall_seconds,
                 'search_reverse_seconds': reverse.wall_seconds,
                 'units': 'wall-clock seconds',
                 'measurement': 'Validation hashes, transport, spawn, remaining child startup/replay/JSON/exit and parent parsing are measured separately. Includes cold replay89 on each request; no engine-only or whole-course estimate.'}
        both_complete = all(candidate.replay for candidate in forward.candidates)
        report = {'checkpoint': 'bounded one-target B90 versus noB cold input search', 'schema': SCHEMA,
                  'passed': both_complete,
                  'status': 'passed' if both_complete else 'incomplete_noB_path',
                  'restore_method': 'fresh-process replay of immutable seed and original prefix inputs',
                  'workload': {'seed': SEED, 'fork_tick': FORK_TICK, 'end_tick': END_TICK,
                               'choices': list(CANDIDATES), 'rounds': rounds,
                               'fixed_non_B_pad_timeline': True},
                  'provenance': provenance,
                  'source_sha256': {str(path.relative_to(ROOT)): digest(path) for path in (
                      Path(__file__).resolve(), Path(__file__).with_name('target_search.py'),
                      Path(__file__).with_name('replay.py'), Path(__file__).with_name('test_replay.py'),
                      Path(__file__).with_name('test_integrated_target.py'))},
                  'causal_decoder_sha256': {str(path.relative_to(ROOT)): digest(path) for path in (
                      ROOT/'research/target-test/scripts'/name for name in (
                          'projectile_hit_model_v1.py', 'audit_gdb_inputs.py',
                          'audit_phase_items_v1.py', 'gameplay_phase_view_v1.py'))},
                  'preparation_seconds': session.preparation_seconds,
                  'source_attestation_seconds': session.source_attestation_seconds,
                  'reference_controller_records': reference_records,
                  'prefix': {'tick': token.tick, 'seed': token.seed,
                             'prefix_transport_hex': token.prefix_transport.hex(),
                             'prefix_sha256': token.prefix_sha256,
                             'prefix_state_sha256': token.prefix_state_sha256,
                             'costs': asdict(prefix.costs)},
                  'baseline_oracle': oracle, 'executions': executions,
                  'forward_search': search_summary(forward), 'reverse_search': search_summary(reverse),
                  'rejections': cases, 'native_motion_asset_rejections': native_motion_rejections,
                  'synthetic_all_invalid_search_has_no_best': True, 'costs': costs,
                  'qualification': {'B90': 'strict core150 against four retained references;606 initialized item/collision fields against both paired projectile references',
                                    'noB': 'native completed path, original movement/assets and determinism/score checks only; no independent oracle qualification',
                                    'completed_candidates': [candidate.choice for candidate in forward.candidates if candidate.replay],
                                    'invalid_candidates': [candidate.choice for candidate in forward.candidates if candidate.failure]},
                  'limits': ['Only retained seed/prefix89 and B90 versus omitB with fixed remaining inputs; no arbitrary actions or state/RNG injection.',
                             '150-tick score measures remaining targets by the boundary, not later hits, course completion/failure or an improved full route.',
                             'noB does not inherit oracle qualification from baselineB90. The earlier delayed B91/B92 family remains archived incomplete; its stick1 selected unsupported side special.',
                             'noB ends BackAir at frame3 before its first frame4 hitbox command; BackAir active-hit behavior is unqualified.',
                             'Original native unsupported-path guards remain; invalid candidates have no score.',
                             'Build sources are attested once per session; executable/report/wrapper/three packages retain full content checks every request.',
                             'Timing includes validation/cold process/replay/output/parsing; no whole-course or engine-only performance claim.',
                             'ASan leak detection is disabled for the existing one-process harness; address/undefined behavior checks remain.']}
        outputs = {choice: native_bytes(candidate) for choice, candidate in per_choice.items()}
    return report, outputs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, default=Path('build/native-skeleton/scene-start-probe'))
    parser.add_argument('--compare-executable', type=Path)
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--rounds', type=int, default=3)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--stdout-directory', type=Path,
                        help='New directory for exact per-build candidate stdout; defaults beside report')
    args = parser.parse_args()
    if not 1 <= args.rounds <= 10:
        parser.error('--rounds must be in1..10')
    if args.report.exists():
        parser.error('refusing to overwrite an existing target search report')
    stdout_directory = args.stdout_directory or args.report.with_name(args.report.stem + '-stdout')
    if stdout_directory.exists():
        parser.error('refusing to overwrite an existing target search stdout directory')
    report, outputs = verify(args.executable, args.asset_root, args.rounds)
    artifacts = [('primary', report, outputs)]
    if args.compare_executable:
        other, other_outputs = verify(args.compare_executable, args.asset_root, args.rounds)
        assert outputs == other_outputs, 'optimized/sanitized target branch output differs'
        assert report['qualification']['completed_candidates'] == other['qualification']['completed_candidates']
        assert report['forward_search']['best_choice'] == other['forward_search']['best_choice']
        artifacts.append(('comparison', other, other_outputs))
        report = {'checkpoint': 'bounded one-target cold input search both builds',
                  'passed': report['passed'] and other['passed'],
                  'optimized_sanitized_candidate_stdout_equal': True, 'builds': [report, other]}
    stdout_directory.mkdir(parents=True)
    for label, build, candidate_outputs in artifacts:
        build['candidate_stdout_artifacts'] = {}
        for choice, stdout in candidate_outputs.items():
            path = stdout_directory / f'{label}-{choice}.jsonl'
            with path.open('xb') as handle:
                handle.write(stdout)
            build['candidate_stdout_artifacts'][choice] = {'path': str(path), 'sha256': digest(path)}
    args.report.parent.mkdir(parents=True, exist_ok=True)
    with args.report.open('x') as handle:
        json.dump(report, handle, indent=2)
        handle.write('\n')
    builds = report.get('builds', [report])
    print(json.dumps({'passed': report['passed'], 'builds': len(builds),
                      'best_choices': [build['forward_search']['best_choice'] for build in builds],
                      'candidate_statuses': [[candidate['status'] for candidate in build['forward_search']['candidates']] for build in builds],
                      'rejections_per_build': [len(build['rejections']) for build in builds],
                      'costs': [build['costs'] for build in builds], 'report': str(args.report)}))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
