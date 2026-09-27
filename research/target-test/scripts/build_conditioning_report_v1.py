#!/usr/bin/env python3
"""Freeze cardinal HSD input qualification, repeats and preserved failed candidates."""
import argparse
import hashlib
import json
from pathlib import Path

from audit_conditioning_v3 import audit
from audit_gdb_inputs import BASE, digest, require
from audit_terminal_v1 import pairs
from audit_transition_probe import first_difference
from conditioning_controls_v1 import controls
from conditioning_failure_v1 import audit_failure, audit_short_horizon
from make_conditioning_movie_v1 import cases as original_cases
from make_conditioning_movie_v2 import cases
from project_reference_v1 import pinned_source


def verify_prior():
    path = BASE / 'experiments/reference-traces-v14.json'
    index = json.loads(path.read_text())
    evidence = {str(path.relative_to(BASE)): digest(path)}
    count = 0
    for entry in index['reports']:
        p = BASE / entry['path']
        require(digest(p) == entry['sha256'], 'Prior report changed: ' + entry['path'])
        evidence[entry['path']] = entry['sha256']
        for rel, sha in json.loads(p.read_text()).get('evidence_sha256', {}).items():
            require(digest(BASE / rel) == sha, 'Prior evidence changed: ' + rel)
            count += 1
    require(count == index['evidence_map_entries_verified'], 'Prior evidence count differs')
    return evidence, {'reports': len(index['reports']), 'overlapping_evidence_entries': count}


def verify_launcher(evidence):
    """Bind the delayed repeat to its immutable launch archive, not the live registry."""
    archive = BASE / 'local/dolphin-launcher/conditioning-05'
    request = json.loads((archive / 'request.json').read_text(encoding='utf-8-sig'))
    completion = json.loads((archive / 'completion.json').read_text(encoding='utf-8-sig'))
    require(request['probe'] == 'conditioning-v3', 'Wrong launcher probe')
    require(request['parameters'] == {
        'Trial': 'conditioning-05', 'Connected': True, 'FixedRTC': True,
        'CPUCore': 1, 'AdvanceMode': 'Continue', 'Count': 244, 'PauseMs': 100,
        'Observation': 'Trace', 'RepeatControl': 'conditioning-03',
        'MovieName': 'pichu-conditioning-v2.dtm', 'MaxSeconds': 600,
        'StopWaitSeconds': 120}, 'Launcher effective parameters differ')
    require(completion['exit_code'] == 0 and completion['error'] is None,
            'Launcher did not complete successfully')
    for name, key in [('r21-launch.ps1', 'launcher_sha256'),
                      ('r21_launcher_support.ps1', 'support_sha256'),
                      ('r21-launch-probes.json', 'registry_sha256'),
                      ('selected-runner.ps1', 'runner_sha256')]:
        require(digest(archive / name) == request[key], 'Launch archive hash differs: ' + name)
    require(digest(BASE / 'scripts/run_gdb_conditioning_v3.ps1') == request['runner_sha256'],
            'Launched runner differs from qualified runner')
    for path in archive.iterdir():
        if path.is_file():
            evidence[str(path.relative_to(BASE))] = digest(path)
    return {'request': request, 'completion': completion,
            'scope': 'Control03 and Trace04 used the legacy entry point; delayed Trace05 used the stable launcher with the identical runner. Combined launch-method/pause comparison passes only the retained observations.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    require(not args.output.exists(), 'Preserve accepted report versions')
    evidence, prior = verify_prior()
    require(sorted(cases(), key=lambda e: e['label']) == sorted(original_cases(), key=lambda e: e['label']),
            'Reordering must preserve every input case')
    rejected = {'conditioning-01': audit_failure(), 'conditioning-02': audit_short_horizon()}
    root = BASE / 'local/gdb-r21'
    names = ('conditioning-03', 'conditioning-04', 'conditioning-05')
    runs = [audit(root / names[0]), *(audit(root / n, root / names[0]) for n in names[1:])]
    require([r['observation'] for r, _ in runs] == ['Control', 'Trace', 'Trace'] and
            [r['pause_ms'] for r, _ in runs] == [0, 0, 100], 'Wrong observer/repeat arms')
    require(len({r['user_directory'] for r, _ in runs}) == 3, 'Fresh user directories required')
    streams = [pairs(json.loads((root / n / 'rsp-events.json').read_text())) for n in names[1:]]
    require(first_difference(*streams) is None, 'Complete Trace RSP streams differ')
    left, right = [r for r, _ in runs[1:]]
    keys = ('samples', 'boundary_points', 'transport_points')
    require(first_difference({k: left[k] for k in keys}, {k: right[k] for k in keys}) is None,
            'Complete retained fields/packet associations differ')
    for _, out in runs[1:]:
        require(out['model'] == runs[0][1]['model'] and out['coverage'] == runs[0][1]['coverage'],
                'Conditioning model or consumed coverage differs')
    checked = controls(left['samples'])
    launcher = verify_launcher(evidence)
    sources = ['src/sysdolphin/baselib/controller.c', 'src/sysdolphin/baselib/controller.h',
               'src/melee/ft/fighter.c', 'src/melee/ft/types.h', 'src/melee/gm/gmvs.c']
    dol = BASE.parents[1] / 'orig/GALE01/sys/main.dol'
    require(hashlib.sha1(dol.read_bytes()).hexdigest() == '08e0bf20134dfcb260699671004527b2d6bb1a45',
            'Original DOL changed')
    report = {'schema_version': 1, 'status': 'bounded_cardinal_hsd_conditioning_history_and_observer_repeat_pass',
        'source_commit': '800752fd81d8d6765fc2dc48584e3ded7f353289',
        'pinned_source_sha256': {s: hashlib.sha256(pinned_source(s)).hexdigest() for s in sources},
        'original_dol_sha1': hashlib.sha1(dol.read_bytes()).hexdigest(),
        'prior_corpus_verified': prior, 'rejected_or_incomplete_candidates': rejected,
        'runs': {name: summary | {'observation': raw['observation'], 'pause_ms': raw['pause_ms']}
                 for name, (raw, summary) in zip(names, runs)},
        'paired_ticks': [1, 244], 'model': runs[0][1]['model'], 'coverage': runs[0][1]['coverage'],
        'full_trace_rsp_difference': None, 'all_retained_trace_fields_difference': None,
        'controls': checked, 'delayed_repeat_launcher': launcher,
        'next_bounded_step': 'Bind live fighter common input parameters and qualify conversion/history at raw stick22/23 and trigger42/43, including the Target Test C-stick gate. Then complete selected-gameplay scene/pre-GObj/occupied-priority phase snapshots; retain separate diagonal/error/shared-observer gaps.',
        'limits': [
            'The semantic model covers connected port0 cardinal inputs under the captured HSD settings: fields0..63 and err65 in master/copy/game. It excludes cross_dir64, padding66..67 and other ports; full raw comparisons retain them.',
            'Diagonal radial clamp/atan2 math, other clamp settings, disconnected/error/queue-empty paths and analog A/B boundary inputs are unqualified.',
            'Fighter input fields repeat, but the model does not prove fighter dead-zone boundaries, C-stick mode gates, CPU input, hitlag accumulation, input timers or all action-specific conversions.',
            'Ordered consumed value runs establish case coverage, not unique movie poll IDs for repeated neutral signatures. The scheduled hold duration is distinct from measured consumed ticks.',
            'Observer parity covers the two added serial/origin reads per tick. Shared input/gameplay/boundary observers and complete uninstrumented equivalence remain open.',
            'This is a reference input fixture, not native gameplay, full state/snapshot closure, projectile-hit parity, course completion or throughput. R21 remains in progress.'
        ], 'evidence_sha256': evidence}
    for name in (*rejected, *names):
        trial = root / name
        for p in [*trial.glob('*.json'), *trial.glob('*.jsonl'), *trial.glob('*.dtm'),
                  *trial.glob('executed-*.ps1'), *trial.joinpath('initial-config').glob('*'),
                  trial / 'User/Config/Dolphin.ini', trial / 'User/Config/Logger.ini',
                  trial / 'User/Logs/dolphin.log']:
            if p.is_file():
                evidence[str(p.relative_to(BASE))] = digest(p)
    for p in sorted((BASE / 'scripts').glob('*conditioning*v[123].*')):
        evidence[str(p.relative_to(BASE))] = digest(p)
    verify_prior()
    with args.output.open('x') as out:
        json.dump(report, out, indent=2)
        out.write('\n')
    print(json.dumps({'status': report['status'], 'cases': len(report['coverage']['cases']),
                     'distinct_cases': report['coverage']['distinct_raw_cases'],
                     'b_hold': report['coverage']['b_hold_ticks'],
                     'repeats': report['model']['repeat_events'], 'controls': checked}, indent=2))


if __name__ == '__main__':
    main()
