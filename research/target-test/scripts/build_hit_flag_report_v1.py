#!/usr/bin/env python3
"""Freeze V6 active primary-hitbox flag comparison and binary evidence."""
import argparse
from collections import Counter
import json
from pathlib import Path

from audit_gdb_inputs import BASE, digest, require
from audit_terminal_v1 import pairs
from audit_transition_probe import first_difference
from build_reference_projection_report_v1 import canonical_bytes
from hit_flag_v1 import CONTRACT, verify_binary
from project_reference_v5 import project as project_v5
from project_reference_v6 import V6_GAPS, as_v5, project
from reference_hit_flag_controls_v1 import controls


def verify_prior():
    path = BASE/'experiments/reference-traces-v11.json'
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
    binary = verify_binary()
    contract = json.loads(CONTRACT.read_text())
    parent_path = BASE/'experiments/invocation-validation-v1.json'
    parent = json.loads(parent_path.read_text())
    require(parent['full_rsp_repeat_difference'] is None and parent['v5_repeat_difference'] is None,
            'Invocation prerequisite is not a matching repeat')
    require(set(a.trials) == set(parent['runs']), 'Use the two accepted invocation repeats')
    root = BASE/'local/gdb-r21'
    raws = [json.loads((root/name/'result.json').read_text()) for name in a.trials]
    require({r['pause_ms'] for r in raws} == {0, 100} and all(r['runtime_closed'] for r in raws),
            'Expected closed fresh delayed repeats')
    require(len({r['user_directory'] for r in raws}) == 2, 'Repeated run directory')
    streams = [pairs(json.loads((root/name/'rsp-events.json').read_text())) for name in a.trials]
    require(first_difference(*streams) is None, 'Complete invocation streams differ')
    views = [project(r) for r in raws]
    canonical, view = views[0]
    require(first_difference(canonical, views[1][0]) is None, 'V6 repeated comparison differs')
    for r, (data, _) in zip(raws, views):
        require(first_difference(as_v5(data), project_v5(r)[0]) is None, 'Frozen V5 backward comparison differs')
    require(len(view.flag_fields) == 45 and {f['value'] for f in view.flag_fields} == {0},
            'Active flag coverage differs')
    require(Counter(f['path'][0] for f in view.flag_fields) == {'geometry_points': 22, 'lifecycle_points': 23},
            'Flag field locations differ')
    checked = controls(raws[0], canonical, view)
    report = {
        'schema_version': 1, 'status': 'bounded_original_dol_primary_hit_flag_and_v6_repeat_pass',
        'source_commit': contract['source_commit'], 'pinned_source_sha256': contract['pinned_source_sha256'],
        'original_dol_sha1': contract['original_dol_sha1'], 'binary_access': binary,
        'instructions': contract['instructions'], 'prior_corpus_verified': prior,
        'prerequisite': {'path': str(parent_path.relative_to(BASE)), 'sha256': digest(parent_path),
                         'scope': 'Inherited successful-route observer qualification; no new runtime capture.'},
        'runs': {name: {'pause_ms': r['pause_ms'], 'runtime_closed': r['runtime_closed'],
                        'raw_sha256': digest(root/name/'result.json')} for name, r in zip(a.trials, raws)},
        'coverage': dict(parent['coverage'], active_flag_observations=45, geometry_flags=22,
                         lifecycle_flags=23, observed_values=[0], runtime_flag_set_observed=False),
        'full_rsp_repeat_difference': None, 'v6_repeat_difference': None, 'v5_backward_difference': None,
        'identity_count': len(view.identities), 'field_patterns': len(view.inventory),
        'field_inventory': view.inventory, 'flag_fields': view.flag_fields,
        'exclusion_reasons': V6_GAPS, 'exclusions_per_arm': dict(Counter(e['reason'] for e in view.exclusions)),
        'controls': checked,
        'findings': [
            'Original DOL primary-hitbox writer loads byte +0x134, inserts only mask 0x80 and stores one byte. The collision reader extracts exactly that bit. Primary array selection and the separate thrown-owner word load are retained as instruction evidence.',
            'V6 types word mask 80000000 as hit_grabbed_victim_only for active primary hitboxes. Residual mask 7fffffff and disabled words remain explicit exclusions; they are still retained in exact raw evidence.',
            'All 45 active observations are zero: 22 completed geometry fields and 23 lifecycle capsule fields. Active hitbox 1 retains raw word 514a4a4a, which is not promoted to a pointer.',
            'Fresh 0/100 ms complete Trace streams and V6 views match. Removing only the added flag disposition recovers V5 exactly in both arms.',
            'Synthetic relocation preserves comparison; setting the active flag changes V6. Changing residual or disabled bits leaves the partial view equal but changes the raw comparison.'
        ],
        'limits': [
            'Writer/reader instructions are binary-inspected, not traced at runtime. Both observed repeats have flag zero; set-flag and grabbed-victim collision behavior remain runtime-unqualified.',
            'The containing field selects primary flag versus thrown owner. The separate thrown-hitbox owner and auxiliary/item capsule variants are not projected here.',
            'The residual 31 bits remain unqualified rather than assumed initialized padding. V6 equality cannot override a raw divergence or the preserved startup-padding rejection.',
            'V6 remains a partial full-route comparison. Allocation/victim-reuse and pause companions are separate. Full mutable state, other references and broader scheduler/observer gates remain open. R21 is in progress.'
        ],
        'next_bounded_step': 'Inspect the primary fighter parts descriptor and interpolation references against pinned source and captured tables. Establish immutable asset/part-map identity before widening those fields; use source/binary and repeated-byte evidence with a new projection version. Keep uncaptured animation matrices and broader observer closure open.',
        'evidence_sha256': evidence,
    }
    for rel in ['experiments/hit-flag-contract-v1.json', *['scripts/'+n for n in
                ('hit_flag_v1.py', 'project_reference_v6.py', 'reference_hit_flag_controls_v1.py',
                 'test_reference_projection_v6.py', 'build_hit_flag_report_v1.py')]]:
        evidence[rel] = digest(BASE/rel)
    for name in a.trials:
        for leaf in ('result.json', 'rsp-events.json'):
            rel = f'local/gdb-r21/{name}/{leaf}'
            evidence[rel] = digest(BASE/rel)
    verify_prior()
    a.artifact_dir.mkdir(parents=True)
    for name, (data, _) in zip(a.trials, views):
        path = a.artifact_dir/(name+'.json')
        with path.open('xb') as f:
            f.write(canonical_bytes(data))
        evidence[str(path.relative_to(BASE))] = digest(path)
    with a.output.open('x') as f:
        json.dump(report, f, indent=2);f.write('\n')
    print(json.dumps({k: report[k] for k in ('status', 'binary_access', 'coverage', 'controls', 'prior_corpus_verified')}, indent=2))


if __name__ == '__main__':
    main()
