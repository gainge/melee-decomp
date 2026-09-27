#!/usr/bin/env python3
"""Freeze source/asset-bound part maps, interpolation topology and V7 repeats."""
import argparse
from collections import Counter
import json
from pathlib import Path

from audit_gdb_inputs import BASE, digest, require
from audit_partmaps_v1 import audit
from audit_terminal_v1 import pairs
from audit_transition_probe import first_difference
from build_reference_projection_report_v1 import canonical_bytes
from partmaps_asset_v1 import ASSET
from project_reference_v6 import project as project_v6
from project_reference_v7 import V7_GAPS, as_v6, project
from reference_partmaps_controls_v1 import controls


def verify_prior():
    path = BASE/'experiments/reference-traces-v12.json'
    index = json.loads(path.read_text())
    evidence = {str(path.relative_to(BASE)): digest(path)}
    count = 0
    for entry in index['reports']:
        p = BASE/entry['path']
        require(digest(p) == entry['sha256'], 'Prior report changed: '+entry['path'])
        evidence[entry['path']] = entry['sha256']
        for rel, sha in json.loads(p.read_text()).get('evidence_sha256', {}).items():
            require(digest(BASE/rel) == sha, 'Prior evidence changed: '+rel)
            count += 1
    require(count == index['evidence_map_entries_verified'], 'Prior evidence count differs')
    return evidence, {'reports': len(index['reports']), 'overlapping_evidence_entries': count}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--trials', nargs=2, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--artifact-dir', type=Path, required=True)
    a = p.parse_args()
    a.artifact_dir = a.artifact_dir.resolve()
    require(not a.output.exists() and not a.artifact_dir.exists(), 'Preserve accepted output versions')
    require(a.artifact_dir.is_relative_to(BASE/'local'), 'Large artifacts must remain local')
    evidence, prior = verify_prior()
    root = BASE/'local/gdb-r21'
    runs = [audit(root/name) for name in a.trials]
    raws = [raw for raw, _ in runs]
    require({r['pause_ms'] for r in raws} == {0, 100}, 'Expected zero/delayed repeats')
    require(len({r['user_directory'] for r in raws}) == 2, 'Expected fresh user directories')
    streams = [pairs(json.loads((root/name/'rsp-events.json').read_text())) for name in a.trials]
    require(first_difference(*streams) is None, 'Complete part-map Trace streams differ')
    require(first_difference(raws[0]['partmap_points'], raws[1]['partmap_points']) is None,
            'Raw part-map records differ')
    views = [project(raw) for raw in raws]
    canonical, view = views[0]
    require(first_difference(canonical, views[1][0]) is None, 'V7 repeats differ')
    old = json.loads((root/'invocation-01/result.json').read_text())
    old_view = project_v6(old)[0]
    for result, _ in views:
        require(first_difference(as_v6(result), old_view) is None, 'Old full-route V6 comparison differs')
    checked = controls(raws[0], canonical, view)
    contract = json.loads((BASE/'experiments/partmaps-contract-v1.json').read_text())
    report = {
        'schema_version': 1, 'status': 'bounded_part_map_asset_slices_interpolation_topology_and_v7_repeat_pass',
        'source_commit': contract['source_commit'], 'pinned_source_sha256': contract['pinned_source_sha256'],
        'original_dol_sha1': contract['original_dol_sha1'], 'instructions': contract['instructions'],
        'asset_slices': view.asset, 'prior_corpus_verified': prior,
        'runs': {name: summary | {'pause_ms': raw['pause_ms'],
                 'command_windows': f'& .\\research\\target-test\\scripts\\run_gdb_partmaps_v1.ps1 -Trial {name} -Connected -FixedRTC -CPUCore 1 -MovieName pichu-route-aligned-v1.dtm -Count 500 -PauseMs {raw["pause_ms"]} -MaxSeconds 600 -StopWaitSeconds 120'}
                 for name, (raw, summary) in zip(a.trials, runs)},
        'coverage': {'paired_ticks': [1, 446], 'completed_outcome_tick': 447, 'outcome': 6,
                     'exported_match_frame': 322, 'joint_snapshots': 97, 'capture_ticks': contract['capture_ticks'],
                     'primary_joints': 46, 'interpolation_joints': 46, 'interpolation_node_observations': 4462,
                     'joint_to_part_entries': 46, 'part_to_joint_prefix_entries': 54,
                     'full_runtime_asset_hashed': False, 'animation_matrices_captured': False},
        'full_rsp_repeat_difference': None, 'raw_partmap_repeat_difference': None,
        'v7_repeat_difference': None, 'v6_backward_difference': None,
        'identity_count': len(view.identities), 'field_patterns': len(view.inventory),
        'field_inventory': view.inventory, 'exclusion_reasons': V7_GAPS,
        'exclusions_per_arm': dict(Counter(e['reason'] for e in view.exclusions)), 'controls': checked,
        'findings': [
            'Both new captures preserve the successful route, outcome and exports. Removing 4,753 read-only exchanges per arm recovers the entire accepted invocation Control stream, all shared retained fields and their packet associations.',
            'At all 97 joint boundaries, the live Pichu descriptor/map pointers agree on one relocation base and the 46-byte joint map and 54-byte common-part prefix match the original PlCo.dat slices.',
            'Every interpolation table slot resolves to a distinct node in the complete observed root/child/sibling/parent traversal, disjoint from primary joints. The part order agrees with the pinned initialization traversal; all link and flag bits remain exact.',
            'V7 adds 46 interpolation identities and two asset-slice identities. The maps and both graphs repeat exactly; removing only these additions recovers the entire V6 view.',
            'Declared-reference relocation preserves archive-relative offsets and embedded layouts. Wrong asset bytes, broken root/parent/child relationships, missing nodes and map rebinding reject; other changed interpolation flag bits remain detectable.'
        ],
        'limits': [
            'Only the two map slices and descriptor pointer relationships are qualified against the original asset. This is not a hash of all loaded PlCo.dat bytes or a claim about unobserved common-part indices.',
            'Interpolation identity/topology does not capture animation objects, frame state, local transforms, evaluated matrices, IK or all joint fields. Other characters, reserved-slot/instance graphs and joint allocation/reuse need separate evidence.',
            'The additional observer uses memory reads at existing paused boundaries. Exact Control and delayed-repeat equality qualifies this added read set, not every shared observer or full uninstrumented equivalence.',
            'V7 remains a partial full-route comparison. The pause and allocation/victim-reuse companions remain separate. Broader state/scheduler/input/observer gates remain open; R21 stays in progress.'
        ],
        'next_bounded_step': 'Follow r21-acceptance-audit.md: qualify source-derived raw stick/C-stick and analog-trigger conditioning boundaries with actual consumed-input, repeat and observer checks, then add selected gameplay snapshots at the missing source-aligned phases. Preserve the distinction between reference diagnostics and later native snapshot/animation closure.',
        'evidence_sha256': evidence,
    }
    evidence[str(ASSET.relative_to(BASE))] = digest(ASSET)
    for rel in ['experiments/partmaps-contract-v1.json', *['scripts/'+n for n in
                ('run_gdb_partmaps_v1.ps1', 'partmaps_asset_v1.py', 'partmaps_model_v1.py', 'audit_partmaps_v1.py',
                 'project_reference_v7.py', 'reference_partmaps_controls_v1.py', 'test_partmaps_v1.py',
                 'test_reference_projection_v7.py', 'build_partmaps_report_v1.py')]]:
        evidence[rel] = digest(BASE/rel)
    for name in a.trials:
        trial = root/name
        for path in [*trial.glob('*.json'), *trial.glob('*.jsonl'), *trial.glob('*.dtm'),
                     *trial.glob('executed-*.ps1'), *trial.joinpath('initial-config').glob('*'),
                     trial/'User/Config/Dolphin.ini', trial/'User/Config/Logger.ini', trial/'User/Logs/dolphin.log']:
            if path.is_file():
                evidence[str(path.relative_to(BASE))] = digest(path)
    verify_prior()
    a.artifact_dir.mkdir(parents=True)
    for name, (data, _) in zip(a.trials, views):
        path = a.artifact_dir/(name+'.json')
        with path.open('xb') as f:
            f.write(canonical_bytes(data))
        evidence[str(path.relative_to(BASE))] = digest(path)
    with a.output.open('x') as f:
        json.dump(report, f, indent=2);f.write('\n')
    print(json.dumps({k: report[k] for k in ('status', 'coverage', 'identity_count', 'controls', 'prior_corpus_verified')}, indent=2))


if __name__ == '__main__':
    main()
