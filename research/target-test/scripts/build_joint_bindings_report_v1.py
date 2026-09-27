#!/usr/bin/env python3
"""Preserve joint capture repeats, stream equality, V2 projection and open gaps."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from audit_gdb_inputs import BASE, digest, require
from audit_joint_bindings_v1 import audit
from audit_transition_probe import first_difference
from build_reference_projection_report_v1 import canonical_bytes
from build_route_aligned_report_v1 import without_ranges
from project_reference_v1 import project as project_v1, word
from project_reference_v2 import EXTRA, V2_GAPS, project
from reference_joint_controls_v1 import controls


def verify_prior():
    index_path = BASE / 'experiments/reference-traces-v4.json'
    index = json.loads(index_path.read_text())
    evidence = {str(index_path.relative_to(BASE)): digest(index_path)}
    entries = 0
    for record in index['reports']:
        path = BASE / record['path']
        require(digest(path) == record['sha256'], 'Prior report changed: ' + record['path'])
        evidence[record['path']] = record['sha256']
        for rel, sha in json.loads(path.read_text()).get('evidence_sha256', {}).items():
            require(digest(BASE / rel) == sha, 'Prior evidence changed: ' + rel)
            entries += 1
    require(entries == index['evidence_map_entries_verified'], 'Prior evidence count mismatch')
    return evidence, {'reports': len(index['reports']), 'overlapping_evidence_entries': entries}


def victim_diagnostics(raw):
    slots = bytes.fromhex(raw['geometry_points'][0]['stage_target_slots'])
    stage_slots = {slots[i:i + 4].hex(): 199 + i // 4 for i in range(0, 84, 4) if word(slots, i)}
    result = []
    seen = {}
    for point in raw['geometry_points']:
        live = {item['item_pointer'] for item in point['items']}
        for item in point['items']:
            if 'target_joint' in item:
                seen[item['item_pointer']] = stage_slots[item['target_joint']]
        data = bytes.fromhex(point['fighter_hit_capsules'])
        for index in range(4):
            capsule = data[index * 312:(index + 1) * 312]
            if not word(capsule, 0):
                continue
            for group, start in [(1, 116), (2, 212)]:
                # Source scans all twelve slots; x44/x45 are replacement cursors.
                for entry in range(12):
                    pointer = capsule[start + 8 * entry:start + 8 * entry + 4].hex()
                    if pointer != '00000000':
                        result.append({'tick': point['tick'], 'hitbox': index, 'victim_array': group,
                                       'entry': entry, 'raw_pointer': pointer,
                                       'previously_seen_target_slot': seen.get(pointer),
                                       'present_in_current_item_list': pointer in live})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--trials', nargs=2, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--artifact-dir', type=Path, required=True)
    args = parser.parse_args()
    args.artifact_dir = args.artifact_dir.resolve()
    require(not args.output.exists() and not args.artifact_dir.exists(), 'Preserve report/artifact versions')
    require(args.artifact_dir.is_relative_to(BASE / 'local'), 'Large artifacts must remain local')
    evidence, prior = verify_prior()
    runs = [audit(BASE / 'local/gdb-r21' / name) for name in args.trials]
    require({raw['pause_ms'] for raw, _ in runs} == {0, 100}, 'Expected zero/delayed repeats')
    require(len({raw['user_directory'] for raw, _ in runs}) == 2, 'Not fresh isolated repeats')
    left, right = (raw for raw, _ in runs)
    require(first_difference(without_ranges(left['joint_points']), without_ranges(right['joint_points'])) is None,
            'Raw joint repeat differs')
    projected = [project(raw) for raw, _ in runs]
    require(first_difference(projected[0][0], projected[1][0]) is None, 'V2 projection repeat differs')
    canonical, view = projected[0]
    control = json.loads((BASE / 'local/gdb-r21/route-aligned-03/result.json').read_text())
    require(first_difference(project_v1(control)[0], project_v1({k: v for k, v in left.items() if k not in EXTRA})[0]) is None,
            'V1 comparison view changed')
    control_results = controls(left, canonical, view)
    joint_bindings = runs[0][1]['active_bindings']
    gaps = Counter(x['reason'] for x in view.exclusions)
    report = {'schema_version': 1, 'status': 'bounded_primary_joint_projection_and_route_repeat_pass',
              'prior_corpus_verified': prior, 'runs': {name: dict(summary, pause_ms=raw['pause_ms'],
                  command_windows=f'& .\\research\\target-test\\scripts\\run_gdb_joint_bindings_v1.ps1 -Trial {name} -Connected -FixedRTC -CPUCore 1 -MovieName pichu-route-aligned-v1.dtm -Count 500 -PauseMs {raw["pause_ms"]} -MaxSeconds 600 -StopWaitSeconds 120')
                  for name, (raw, summary) in zip(args.trials, runs)},
              'raw_joint_repeat_difference': None, 'v2_projection_repeat_difference': None,
              'v1_backward_comparison_difference': None,
              'primary_hitbox_bindings_resolved': len(joint_bindings),
              'active_part_indices': sorted({x['part_index'] for x in joint_bindings}),
              'identity_count': len(view.identities), 'field_patterns': len(view.inventory),
              'field_inventory': view.inventory, 'exclusion_reasons': V2_GAPS,
              'exclusions_per_arm': dict(gaps), 'controls': control_results,
              'victim_reference_diagnostics': victim_diagnostics(left),
              'collision_source_findings': [
                  'The primary part table and joint preorder agree at every retained boundary; identities use part index, never raw address sort order.',
                  'ftAction_8007121C sets primary hitbox jobj from the fighter part table; active pointers now resolve by that observed table.',
                  'lbColl_80008688/80008820 scan twelve victim entries and use x44/x45 only as replacement cursors when full.',
                  'Nonnull active victim entries can refer to targets absent from the current item list. They remain excluded until lifecycle/generation evidence is sufficient.'
              ],
              'coverage': {'paired_ticks': [1, 446], 'completed_outcome_tick': 447,
                           'joint_geometry_ticks': [1, *range(85, 181)], 'target_damage_entries': 10,
                           'outcome': 6, 'exported_match_frame': 322,
                           'null_output_scope': 'Two full successful route repeats with Null output, audio logging and added joint reads; combined intervention, all old retained packets/results match.'},
              'limits': ['Primary joint links/flags captured, not complete joint transforms, animation or immutable asset identity.',
                         'Disabled hitbox joint words, interpolation pointers, part-map asset pointers, victim/owner unions and scheduler gaps remain explicit exclusions.',
                         'Joint coverage does not extend beyond180; damage geometry continues at all ten target entries.',
                         'Synthetic relocation tests the format, not a relocated runtime or allocator-generation replay.',
                         'Both controls are debugger-observed original-DOL runs; broader observer/full-state/native-physics parity and throughput remain open.'],
              'next_bounded_step': 'Capture item creation/destruction and generation/type evidence around remembered target victims, starting with ticks157-169; do not dereference absent items or treat replacement cursors as counts.',
              'evidence_sha256': evidence}
    for name in args.trials:
        root = BASE / 'local/gdb-r21' / name
        for path in [*root.glob('*.json'), *root.glob('*.jsonl'), *root.glob('*.dtm'), *root.glob('executed-*.ps1'),
                     *root.joinpath('initial-config').glob('*'), root / 'User/Config/Dolphin.ini',
                     root / 'User/Config/Logger.ini', root / 'User/Logs/dolphin.log']:
            if path.is_file():
                evidence[str(path.relative_to(BASE))] = digest(path)
    for rel in ['experiments/joint-bindings-contract-v1.json', 'scripts/run_gdb_joint_bindings_v1.ps1',
                'scripts/audit_joint_bindings_v1.py', 'scripts/test_joint_bindings_v1.py',
                'scripts/project_reference_v2.py', 'scripts/reference_joint_controls_v1.py',
                'scripts/test_reference_projection_v2.py', 'scripts/build_joint_bindings_report_v1.py']:
        evidence[rel] = digest(BASE / rel)
    contract = json.loads((BASE / 'experiments/joint-bindings-contract-v1.json').read_text())
    report['source_commit'] = contract['source_commit']
    report['pinned_source_sha256'] = contract['pinned_source_sha256']
    verify_prior()
    args.artifact_dir.mkdir(parents=True)
    for name, (data, _) in zip(args.trials, projected):
        path = args.artifact_dir / (name + '.json')
        with path.open('xb') as stream:
            stream.write(canonical_bytes(data))
        evidence[str(path.relative_to(BASE))] = digest(path)
    with args.output.open('x') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    print(json.dumps({'status': report['status'], 'resolved_active_bindings': len(joint_bindings),
                      'part_indices': report['active_part_indices'], 'identities': report['identity_count'],
                      'controls': control_results, 'prior_corpus_verified': prior}, indent=2))


if __name__ == '__main__':
    main()
