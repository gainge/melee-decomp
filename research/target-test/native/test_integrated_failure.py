#!/usr/bin/env python3
"""Observe one controller-driven bottom death and the original failure boundary.

Paired retained Dolphin rows qualify supported gameplay and shared RNG through
failure entry177. The next stable phase1 tick has native/source checks only.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile

from prepare_effect import convert_effect
from prepare_status import convert_status
from prepare_wait import convert_wait
from test_integrated_target import (ROOT, SEED, bits, compare_core, digest, load,
                                    parse_stdout, reference_core, source_provenance)


HORIZON = 240
RECORDS = [(1, 0, 0, 0., 0., 0., 0., 0., 0.),
           (85, 0, 1024, 0., 0., 0., 0., 0., 0.),
           (95, 0, 0, 0., 0., 0., 0., 0., 0.)]
PINS = {'terminal-trace-01': '090c4a4428de65424d9266dcd9fd67d2bcd69639120af8cc1a43cddfa3743b19',
        'terminal-trace-02': 'afc3defadab968f891132e891ed7121d76d1508185e22a34c095e916ce3ba406'}


def references():
    refs, manifest = {}, []
    audit_path = ROOT / 'research/target-test/experiments/terminal-validation-v1.json'
    audit_pin = '0d3bb9932e6e2dcb549bdefb440780da0c177a99a1ed150666af32e0d049929b'
    if digest(audit_path) != audit_pin:
        raise ValueError('retained terminal audit changed')
    audit = load(audit_path)
    if audit['status'] != 'bounded_natural_failure_export_and_observer_control_pass':
        raise ValueError('retained terminal audit did not pass')
    for name, pin in audit['evidence_sha256'].items():
        if digest(ROOT / 'research/target-test' / name) != pin:
            raise ValueError(f'retained terminal evidence changed: {name}')
    for name, pin in PINS.items():
        path = ROOT / 'research/target-test/local/gdb-r21' / name / 'result.json'
        if digest(path) != pin:
            raise ValueError(f'reference hash changed: {path}')
        data = load(path)
        if not data['runtime_closed'] or data['status'] != 'natural_game_over_export_observed':
            raise ValueError(f'incomplete terminal reference: {path}')
        prefix, terminal = data['samples'], data['terminal_samples']
        if len(prefix) != 160 or [r['tick'] for r in terminal] != list(range(160, 178)):
            raise ValueError('terminal reference boundaries changed')
        if reference_core(prefix[-1]) != reference_core(terminal[0]['row']):
            raise ValueError('terminal160 overlap differs')
        samples = prefix + [r['row'] for r in terminal[1:]]
        if [s['scene_after'] for s in samples] != list(range(1, 178)):
            raise ValueError('terminal reference alignment changed')
        # The fixture transport derives from the recorded normalized human pad.
        previous, records = None, []
        for sample in samples:
            game = bytes.fromhex(sample['game'])
            value = (int.from_bytes(game[:4], 'big') & 0xf00,
                     struct.unpack_from('>6f', game, 32))
            if value != previous:
                records.append((sample['scene_after'], 0, value[0], *value[1]))
            previous = value
        if records != RECORDS:
            raise ValueError('retained controller fixture changed')
        refs[name] = {'samples': samples, 'terminal_samples': terminal}
        manifest.append({'path': str(path.relative_to(ROOT)), 'sha256': pin})
    if refs['terminal-trace-01'] != refs['terminal-trace-02']:
        raise ValueError('paired terminal rows differ')
    return refs, manifest, {'report': str(audit_path.relative_to(ROOT)), 'sha256': audit_pin,
                            'evidence_files_validated': len(audit['evidence_sha256']),
                            'source_contract': 'historical capture audit; current native sources attested separately'}


def check_episode(groups, diagnostics):
    errors = []

    def check(condition, label, tick=None):
        if not condition:
            errors.append({'check': label, 'tick': tick})

    rows = [r for r in diagnostics if r.get('failure_state') is True]
    check(len(rows) == len(groups), 'one failure observer per completed group')
    lost = [r['tick'] for r in rows if r.get('stock') == 0]
    failed = [g[0]['integrated_tick'] for g in groups
              if g[0].get('match_outcome') == 4 and g[0].get('scene_phase') == 1]
    death = lost[0] if lost else None
    detect = failed[0] if failed else None
    check(death is not None, 'real stock loss observed')
    check(detect == death + 1 if death else False,
          'next scene OnFrame detects failure')
    check(len(groups) == death + 2 if death else False,
          'stop at first subsequent stable phase1 boundary')
    for group, row in zip(groups, rows):
        if len(group) != 8:
            continue
        state, control, counters, status, course, procs, motion, effect = group
        tick = state['integrated_tick']
        after = death is not None and tick >= death
        phase1 = detect is not None and tick >= detect
        check(row['tick'] == tick == row['completed_ticks'], 'observer tick alignment', tick)
        check(row['stock'] == (0 if after else 1), 'one-stock episode', tick)
        check(row['falls'] == row['self_destructs'] == int(after), 'unassisted fall counters', tick)
        check(row['first_stock_loss_tick'] == (death if after else 0), 'stock loss boundary', tick)
        check(row['first_failure_detected_tick'] == (detect if phase1 else 0), 'failure boundary', tick)
        check(state['match_outcome'] == (4 if phase1 else 0) and
              state['scene_phase'] == int(phase1), 'original outcome and phase', tick)
        check(row['action'] == state['motion_id'] and row['anim_id'] == motion['anim_id'] and
              row['ground_or_air'] == state['ground_or_air'], 'fighter observer binding', tick)
        check(bits(row['bottom_world']) == row['bottom_world_bits'] == bits(-123.11874389648438),
              'original world bottom bound', tick)
        check(row['dead_flag'] == row['invisible'] == after, 'original death flags', tick)
        check(course['target_count'] == course['remaining_target_count'] == 10 and
              len(course['targets']) == 10, 'all ten targets remain', tick)
        check(counters['scene_counters'][0] == counters['scene_counters'][2] == tick and
              counters['on_frame_due'], 'unpaused scene scheduling', tick)
        check(counters['proc_mask'] == (0x800ffa if phase1 else 0),
              'original match-end procedure mask', tick)
        check(state['input_disabled'] == (tick < 85), 'original input-enable boundary', tick)
        check(state['hud_enabled'] == (124 <= tick < (detect or HORIZON + 1)),
              'original failure status callback hides HUD', tick)
        expected_frame = max(0, min(tick, death or tick) - 124)
        check(state['scene_frames'] == expected_frame and
              state['timer_seconds'] * 60 + state['timer_subframes'] == expected_frame,
              'timer advances until failure detection then freezes', tick)
        stable = death is not None and tick == death + 2
        check(row['stable_phase1_boundary'] == stable and
              row['stop_reason'] == ('failure_phase1_stable' if stable else 'running'),
              'finite episode stop', tick)
        if after:
            check(row['action'] == 0 and row['anim_id'] == -1 and motion['duration'] is None,
                  'original no-asset DeadDown action', tick)
            check(row['death_timer'] == 60, 'death timer is frozen by match-end mask', tick)
        else:
            check(row['death_timer'] is None, 'no death timer before DeadDown', tick)
            check(state['position'][1] >= row['bottom_world'], 'no premature bottom death', tick)
    if death and death <= len(groups):
        state = groups[death-1][0]
        bottom = rows[death-1]['bottom_world']
        check(state['position'][1] < bottom, 'real fighter position crosses bottom', death)
        check(groups[death-2][0]['self_velocity'][1] < 0 if death > 1 else False,
              'falling before bottom crossing', death)
        check(state['self_velocity'] == [0, 0, 0], 'original death velocity reset', death)
    return {'first_stock_loss_tick': death, 'first_failure_detected_tick': detect,
            'stable_phase1_tick': len(groups) if rows and rows[-1].get('stable_phase1_boundary') else None,
            'errors': errors, 'observer_rows': len(rows),
            'boundary_states': {str(n): {'group': groups[n-1], 'failure_state': rows[n-1]}
                                for n in (death-1, death, death+1, death+2)
                                if death and 0 < n <= min(len(groups), len(rows))}
            if death else {}}


def reject_guards(command, paths, payloads):
    cases = {}

    def run(name, altered, message):
        result = subprocess.run(altered, capture_output=True, text=True, timeout=60)
        cases[name] = {'exit_code': result.returncode, 'diagnostic': result.stderr.strip(),
                       'rejected': result.returncode == 2 and message in result.stderr}

    altered = command.copy()
    altered[2] = '241'
    run('finite_horizon', altered, 'at most 240 completed ticks')
    altered[2] = '135'
    run('incomplete_episode', altered, 'failure episode exhausted bounded horizon')
    # Death and stock-loss bytecode preserve shared RNG despite omitted drawing.
    for name, offset, message in (
        ('death_generator_script', 12 + 27496 + 60, 'unsupported bottom-death particle descriptor/script'),
        ('stock_loss_generator_script', 12 + 31856 + 60, 'unsupported stock-loss particle descriptor/script'),
        ('death_texture_metadata', 12 + 744672, 'unsupported bottom-death texture metadata')):
        damaged = bytearray(payloads[2])
        damaged[offset] ^= 1
        paths[2].write_bytes(damaged)
        run(name, command, message)
        paths[2].write_bytes(payloads[2])
    damaged = bytearray(payloads[1])
    struct.pack_into('<I', damaged, 8, 2)
    paths[1].write_bytes(damaged)
    run('missing_failure_status', command, 'invalid status model count')
    paths[1].write_bytes(payloads[1])
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, default=Path('build/native-failure/scene-start-probe'))
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--stdout', type=Path)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    refs, manifest, reference_audit = references()
    provenance = source_provenance(args.executable.resolve())
    provenance['verifier_sha256'] = digest(Path(__file__))
    timeline = b'BTTINP1\0' + struct.pack('<I', len(RECORDS))
    timeline += b''.join(struct.pack('<3I6f', *r) for r in RECORDS)
    payloads = (convert_wait(args.asset_root)[0], convert_status(args.asset_root, failure=True)[0],
                convert_effect(args.asset_root, target=True)[0])
    with tempfile.TemporaryDirectory(prefix='btt-failure-') as directory:
        directory = Path(directory)
        paths = [directory / name for name in ('startup.btt', 'status.btt', 'effect.btt')]
        for path, payload in zip(paths, payloads):
            path.write_bytes(payload)
        pad = directory / 'controller.btt'
        pad.write_bytes(timeline)
        command = [str(args.executable.resolve()), str(paths[0]), str(HORIZON),
                   '--integrated-failure-probe', f'--controller-timeline={pad}',
                   f'--status-package={paths[1]}', f'--effect-package={paths[2]}', f'--seed={SEED}']
        result = subprocess.run(command, capture_output=True, text=True, timeout=60)
        rejections = reject_guards(command, paths, payloads) if result.returncode == 0 and not result.stderr else {}
    if args.stdout:
        args.stdout.parent.mkdir(parents=True, exist_ok=True)
        args.stdout.write_text(result.stdout)
    startup, groups, diagnostics, errors = parse_stdout(result.stdout)
    episode = check_episode(groups, diagnostics)
    comparisons = [dict(reference=name, **compare_core(groups, data['samples'], 177))
                   for name, data in refs.items()]
    retained_stocks = [{'reference': name, 'ticks': [r['tick'] for r in data['terminal_samples']],
                        'stocks': [int(r['stock_stats'][12:14], 16) for r in data['terminal_samples']]}
                       for name, data in refs.items()]
    observers = {r['tick']: r for r in diagnostics if r.get('failure_state') is True}
    stock_mismatches = [{'reference': row['reference'], 'tick': tick, 'expected': stock,
                         'native': observers.get(tick, {}).get('stock')}
                        for row in retained_stocks for tick, stock in zip(row['ticks'], row['stocks'])
                        if observers.get(tick, {}).get('stock') != stock]
    passed = (result.returncode == 0 and not result.stderr and not errors and
              not episode['errors'] and not provenance['stale_sources'] and
              provenance['link_exit_code'] == 0 and len(rejections) == 6 and
              all(row['rejected'] for row in rejections.values()) and
              all(row['first_divergence'] is None for row in comparisons) and not stock_mismatches)
    report = {
        'checkpoint': 'real controller-driven one-stock bottom death and original Target Test failure timing',
        'status': 'passed' if passed else 'incomplete_or_diverged',
        'calibrated_initial_seed': SEED, 'maximum_ticks': HORIZON,
        'controller_records': RECORDS, 'controller_sha256': hashlib.sha256(timeline).hexdigest(),
        'runtime': {'executable': str(args.executable), 'exit_code': result.returncode,
                    'stderr': result.stderr, 'stdout_sha256': hashlib.sha256(result.stdout.encode()).hexdigest(),
                    'completed_tick_groups': sum(len(g) == 8 for g in groups), 'parse_errors': errors},
        'episode': episode, 'reference_comparisons': comparisons, 'references': manifest,
        'retained_reference_audit': reference_audit,
        'retained_stock_comparison': {'rows': retained_stocks, 'mismatches': stock_mismatches},
        'build': provenance,
        'assets': {name: digest(args.asset_root / name) for name in
                   ('GrTPc.dat', 'ItCo.usd', 'TyDatai.usd', 'PdPm.dat', 'PlCo.dat',
                    'PlPc.dat', 'PlPcNr.dat', 'PlPcAJ.dat', 'IfAll.usd', 'EfCoData.dat', 'EfPkData.dat')},
        'packages': {name: hashlib.sha256(payload).hexdigest() for name, payload in
                     zip(('startup.btt', 'status.btt', 'effect.btt'), payloads)},
        'guard_rejections': rejections,
        'transitions': [row for row in diagnostics if 'motion_transition' in row],
        'last_available_state': groups[-1][0] if groups else None,
        'command': f'{args.executable} STARTUP 240 --integrated-failure-probe --controller-timeline=CONTROLLER --status-package=STATUS --effect-package=EFFECT --seed={SEED}',
        'limits': ['Paired retained Dolphin rows qualify supported gameplay and shared RNG through177. The subsequent stable phase1 tick178 has native state/source checks only.',
                   'The episode stops one tick after failure entry. Respawn, results persistence and scene exit are outside this checkpoint.',
                   'Ten targets remain; successful course completion and bounded target input search remain pending.',
                   'The calibrated seed does not establish menu/profile parity or arbitrary move support.'],
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({'status': report['status'], 'completed_ticks': report['runtime']['completed_tick_groups'],
                      'first_stock_loss_tick': episode['first_stock_loss_tick'],
                      'first_failure_detected_tick': episode['first_failure_detected_tick'],
                      'episode_errors': episode['errors'], 'exit_code': result.returncode,
                      'report': str(args.report)}))
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
