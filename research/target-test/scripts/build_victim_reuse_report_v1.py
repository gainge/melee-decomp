#!/usr/bin/env python3
"""Qualify remembered victim aliases using the immutable allocation corpus."""
import argparse
import json
from pathlib import Path

from audit_gdb_inputs import BASE, digest, require
from audit_item_lifetimes_v1 import lifetime_ledger
from audit_terminal_v1 import pairs
from audit_transition_probe import first_difference
from build_reference_projection_report_v1 import canonical_bytes
from project_reference_v1 import pinned_source
from victim_reuse_v1 import project
from victim_reuse_controls_v1 import controls


def verify_prior():
    path = BASE/'experiments/reference-traces-v10.json'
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


def backward_comparison(canonical, raw):
    old = lifetime_ledger(raw)
    expected = [{'tick': r['tick'], 'hitbox': r['hitbox'], 'array': r['array'], 'entry': r['entry'],
                 'id': f'item/kind/{r["kind"]}/serial/{r["creation_serial"]}', 'lifetime': r['lifetime']}
                for r in old['proven_victim_references']]
    actual = [{k: r[k] for k in expected[0]} for r in canonical['references'] if r['tick'] <= 180]
    require(first_difference(expected, actual) is None, 'Earlier proven victim identities differ')
    return {'window': [154, 180], 'references': len(expected), 'difference': None}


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
    contract_path = BASE/'experiments/victim-reuse-contract-v1.json'
    contract = json.loads(contract_path.read_text())
    import hashlib
    for rel, sha in contract['pinned_source_sha256'].items():
        require(hashlib.sha256(pinned_source(rel)).hexdigest() == sha, 'Pinned victim source differs')
    parent_path = BASE/'experiments/allocation-validation-v1.json'
    parent = json.loads(parent_path.read_text())
    require(parent['status'] == 'bounded_one_jolt_allocation_reuse_generations_and_observer_repeat_pass',
            'Allocation prerequisite is not accepted')
    require(all(name in parent['runs'] and parent['runs'][name]['observation'] == 'Trace' for name in a.trials),
            'Use accepted allocation Trace fixtures')
    require({parent['runs'][name]['pause_ms'] for name in a.trials} == {0, 100}, 'Expected delayed repeat')
    root = BASE/'local/gdb-r21'
    raw = [json.loads((root/name/'result.json').read_text()) for name in a.trials]
    streams = [pairs(json.loads((root/name/'rsp-events.json').read_text())) for name in a.trials]
    require(first_difference(*streams) is None, 'Full accepted Trace streams differ')
    views = [project(r) for r in raw]
    canonical, life, locations = views[0]
    require(first_difference(canonical, views[1][0]) is None, 'Victim reuse repeat differs')
    require(canonical['counts'] == {'references': 158, 'active': 14, 'retired': 158,
                                   'aliases_new_generation': 6,
                                   'mutations': {'victims_clear': 3, 'victims_copy': 3, 'victims_insert_1': 4}},
            'Accepted victim coverage differs')
    aliases = [r for r in canonical['references'] if r['aliases_new_generation']]
    require([(r['tick'], r['hitbox']) for r in aliases] == [(t, i) for t in (238, 239, 240) for i in (0, 1)] and
            all(r['id'] == 'item/kind/209/serial/9' and r['current_item'] == 'item/kind/91/serial/11' and not r['active'] for r in aliases),
            'Expected disabled target/jolt alias is absent')
    backwards = backward_comparison(canonical, json.loads((root/'item-lifetimes-01/result.json').read_text()))
    checked = controls(raw[0], canonical, life, locations)
    report = {
        'schema_version': 1, 'status': 'bounded_remembered_victim_provenance_and_reused_address_equality_pass',
        'source_commit': contract['source_commit'], 'pinned_source_sha256': contract['pinned_source_sha256'],
        'prior_corpus_verified': prior,
        'prerequisite': {'path': str(parent_path.relative_to(BASE)), 'sha256': digest(parent_path),
                         'observer_result': 'Inherited exact allocation Control/Trace comparison; no new runtime observer.'},
        'runs': {name: {'raw_sha256': digest(root/name/'result.json'), 'pause_ms': r['pause_ms'],
                        'runtime_closed': r['runtime_closed']} for name, r in zip(a.trials, raw)},
        'coverage': dict(canonical['counts'], boundaries=87, item_address_classes=len(canonical['address_classes']),
                         primary_hitboxes_with_provenance=[0, 1], alias_observations=aliases),
        'full_trace_rsp_repeat_difference': None, 'victim_view_repeat_difference': None,
        'backward_comparison': backwards, 'controls': checked,
        'findings': [
            'All 158 proven boundary references retain insertion provenance to retired targets; 14 are active and 144 are disabled.',
            'At ticks 238, 239 and 240, hitboxes 0 and 1 retain target kind 209/serial 9 from insertions 471/472. Its address now holds live jolt kind 91/serial 11. All six alias observations are disabled.',
            'A canonical item-address class preserves equality independently of generation identity. The remembered origin is never rebound merely because a new item occupies its address.',
            'Three clears, three copies and four insertions reproduce the captured leaf writes. All 87 completed boundaries agree with the mutation history. Unproven disabled seed bytes remain excluded.',
            'The first 38 references match the accepted pre-reuse lifetime result. The 0/100 ms views and entire original Trace streams repeat exactly.',
            'Synthetic relocation preserves all declared allocation/victim fields. Separating the new item address removes all six aliases while preserving the remembered insertion identities.'
        ],
        'limits': [
            'This is a partial comparison sidecar, not a complete pointer-neutral gameplay record or savestate.',
            'No collision lookup or duplicate insertion involving the replacement was executed in these captures. Duplicate suppression and removal across generations are source-model/synthetic results only; do not infer gameplay hit suppression.',
            'The observed insertion argument is 0 with a live Item established by the allocation ledger. Other victim types, active reuse encounters, allocator classes, cross-build/reset epochs and serial wrap need separate evidence.',
            'Only primary fighter victim arrays are interpreted. Unknown seed bytes, unrelated capsules and all excluded payloads remain in the exact hashed raw comparison.',
            'The inherited observer qualification covers the added allocation hooks. Broader nonperturbation, scheduler gates, other state references and complete mutable state remain open. R21 stays in progress.'
        ],
        'next_bounded_step': 'Inventory remaining reference fields against the pinned source and captured layouts, starting with the HitCapsule owner/flag union discriminator. Qualify a typed representation and repeated/relocation controls where current evidence suffices; preserve unknown fields until supported. Active alias collision behavior and broader scheduler/observer closure remain separate runtime gates.',
        'evidence_sha256': evidence,
    }
    for rel in ['experiments/victim-reuse-contract-v1.json',
                *['scripts/'+n for n in ('victim_reuse_v1.py', 'victim_reuse_controls_v1.py',
                                         'test_victim_reuse_v1.py', 'build_victim_reuse_report_v1.py')]]:
        evidence[rel] = digest(BASE/rel)
    # Direct hashes make the immediate projection inputs visible as well as transitively pinned.
    for name in [*a.trials, 'item-lifetimes-01']:
        for leaf in ('result.json', 'rsp-events.json'):
            rel = f'local/gdb-r21/{name}/{leaf}'
            evidence[rel] = digest(BASE/rel)
    verify_prior()
    a.artifact_dir.mkdir(parents=True)
    for name, (view, _, _) in zip(a.trials, views):
        path = a.artifact_dir/(name+'.json')
        with path.open('xb') as f:
            f.write(canonical_bytes(view))
        evidence[str(path.relative_to(BASE))] = digest(path)
    with a.output.open('x') as f:
        json.dump(report, f, indent=2);f.write('\n')
    print(json.dumps({k: report[k] for k in ('status', 'coverage', 'controls', 'backward_comparison', 'prior_corpus_verified')}, indent=2))


if __name__ == '__main__':
    main()
