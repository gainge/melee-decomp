#!/usr/bin/env python3
"""Freeze the corrected standing-special sequence and its repeated observer checks."""
import argparse
import hashlib
import json
from pathlib import Path

from audit_gdb_inputs import BASE, digest, require
from audit_two_jolt_v1 import SHARED, audit
from audit_terminal_v1 import pairs
from audit_transition_probe import first_difference
from build_reference_projection_report_v1 import canonical_bytes
from project_reference_v1 import pinned_source
from two_jolt_controls_v1 import controls
from two_jolt_ledger_v1 import ledger
from two_jolt_timeline_v1 import animation_metadata


def verify_prior():
    path = BASE / 'experiments/reference-traces-v13.json'
    index = json.loads(path.read_text())
    evidence = {str(path.relative_to(BASE)): digest(path)}
    count = 0
    for entry in index['reports']:
        report = BASE / entry['path']
        require(digest(report) == entry['sha256'], 'Prior report changed: ' + entry['path'])
        evidence[entry['path']] = entry['sha256']
        for rel, sha in json.loads(report.read_text()).get('evidence_sha256', {}).items():
            require(digest(BASE / rel) == sha, 'Prior evidence changed: ' + rel)
            count += 1
    require(count == index['evidence_map_entries_verified'], 'Prior evidence count differs')
    return evidence, {'reports': len(index['reports']), 'overlapping_evidence_entries': count}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--control', required=True)
    parser.add_argument('--trials', nargs=2, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--artifact-dir', type=Path, required=True)
    args = parser.parse_args()
    args.artifact_dir = args.artifact_dir.resolve()
    require(not args.output.exists() and not args.artifact_dir.exists(), 'Preserve accepted versions')
    require(args.artifact_dir.is_relative_to(BASE / 'local'), 'Keep large artifacts local')
    evidence, prior = verify_prior()
    root = BASE / 'local/gdb-r21'
    names = [args.control, *args.trials]
    runs = [audit(root / args.control), *(audit(root / name, root / args.control) for name in args.trials)]
    require(runs[0][0]['observation'] == 'Control' and
            all(raw['observation'] == 'Trace' for raw, _ in runs[1:]), 'Wrong observer arms')
    require({raw['pause_ms'] for raw, _ in runs[1:]} == {0, 100}, 'Missing delayed repeat')
    require(len({raw['user_directory'] for raw, _ in runs}) == 3, 'User directories not fresh')
    streams = [pairs(json.loads((root / name / 'rsp-events.json').read_text())) for name in args.trials]
    require(first_difference(*streams) is None, 'Complete Trace packet streams differ')
    left, right = [raw for raw, _ in runs[1:]]
    require(first_difference({k: left[k] for k in SHARED}, {k: right[k] for k in SHARED}) is None,
            'Raw retained fields or packet associations differ')
    require(all(summary['sequence'] == runs[0][1]['sequence'] for _, summary in runs[1:]),
            'Special/projectile timeline differs')
    views = [ledger(raw) for raw, _ in runs[1:]]
    require(first_difference(views[0][0], views[1][0]) is None, 'Generation ledgers differ')
    canonical, life = views[0]
    checked = controls(left, canonical, life)
    metadata = animation_metadata()
    sources = ['src/melee/ft/kinds/ftPikachu/ftpikachuspecialn.c',
               'src/melee/ft/kinds/ftPichu/ftpichu.c',
               'src/melee/ft/kinds/ftPikachu/forward.h']
    report = {
        'schema_version': 1, 'status': 'bounded_two_standing_jolts_recovery_survival_and_observer_repeat_pass',
        'source_commit': '800752fd81d8d6765fc2dc48584e3ded7f353289',
        'pinned_source_sha256': {source: hashlib.sha256(pinned_source(source)).hexdigest()
                                 for source in sources},
        'original_dol_sha1': '08e0bf20134dfcb260699671004527b2d6bb1a45',
        'prior_corpus_verified': prior, 'animation_metadata': metadata,
        'sequence': runs[0][1]['sequence'], 'paired_ticks': [1, 300], 'original_prefix_ticks_equal': 176,
        'full_trace_rsp_repeat_difference': None, 'raw_fields_repeat_difference': None,
        'generation_repeat_difference': None, 'controls': checked,
        'allocation': {key: canonical[key] for key in ('created_counts', 'reused_counts', 'final_live_counts')},
        'created_generations': [g for g in canonical['generations'] if g['origin'] != 'seed'],
        'item_events': [e for e in canonical['events'] if e['kind'].startswith('item_')],
        'generation_count': len(canonical['generations']), 'runs': {},
        'limits': [
            'A bounded 300-tick survival result does not establish a latest safe platform deadline or complete the target course.',
            'Distinct projectile births and observed retirements do not establish projectile-hit parity or an active reused-address collision.',
            'Observer parity covers the added post180 constructor/process hooks. Control shares input, item/victim, geometry, joint and scheduler-snapshot observers; full uninstrumented equivalence remains open.',
            'The generation ledger is a partial allocation comparison, with seed-relative generations. It does not qualify all gameplay fields, matrices, remembered victims, arbitrary allocator state or deeper phase snapshots.',
            'R21 remains in progress. The input-conditioning matrix and broader reference/observer requirements remain open.'
        ], 'evidence_sha256': evidence}
    for name, (raw, summary) in zip(names, runs):
        report['runs'][name] = summary | {'observation': raw['observation'], 'pause_ms': raw['pause_ms'],
            'command_windows': f'& .\\research\\target-test\\scripts\\run_gdb_two_jolt_v1.ps1 -Trial {name} '
                f'-Observation {raw["observation"]} ' +
                (f'-RepeatControl {args.control} ' if raw['observation'] == 'Trace' else '') +
                f'-Connected -FixedRTC -Count 300 -PauseMs {raw["pause_ms"]} -MaxSeconds 900'}
        trial = root / name
        for path in [*trial.glob('*.json'), *trial.glob('*.jsonl'), *trial.glob('*.dtm'),
                     *trial.glob('executed-*.ps1'), *trial.joinpath('initial-config').glob('*'),
                     trial / 'User/Config/Dolphin.ini', trial / 'User/Config/Logger.ini',
                     trial / 'User/Logs/dolphin.log']:
            if path.is_file():
                evidence[str(path.relative_to(BASE))] = digest(path)
    for name in ('run_gdb_two_jolt_v1.ps1', 'make_two_jolt_movie_v1.py', 'audit_two_jolt_v1.py',
                 'two_jolt_timeline_v1.py', 'two_jolt_ledger_v1.py', 'two_jolt_controls_v1.py',
                 'test_two_jolt_v1.py', 'build_two_jolt_report_v1.py',
                 'inspect_fighter_data.py', 'inspect_assets.py'):
        evidence['scripts/' + name] = digest(BASE / 'scripts' / name)
    evidence['manifests/assets.json'] = digest(BASE / 'manifests/assets.json')
    for name in metadata['asset_sha256']:
        path = BASE / 'local/extracted/files' / name
        evidence[str(path.relative_to(BASE))] = digest(path)
    verify_prior()
    args.artifact_dir.mkdir(parents=True)
    for name, (view, _) in zip(args.trials, views):
        path = args.artifact_dir / (name + '.json')
        with path.open('xb') as out:
            out.write(canonical_bytes(view))
        evidence[str(path.relative_to(BASE))] = digest(path)
    with args.output.open('x') as out:
        json.dump(report, out, indent=2)
        out.write('\n')
    print(json.dumps({k: report[k] for k in ('status', 'sequence', 'allocation', 'controls')}, indent=2))


if __name__ == '__main__':
    main()
