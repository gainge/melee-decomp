#!/usr/bin/env python3
"""Verify the immutable corpus, then preserve a bounded projection experiment."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from audit_gdb_inputs import BASE, digest, require
from audit_transition_probe import first_difference
from project_reference_v1 import GAPS, METADATA, REPO, SECTIONS, SOURCE_COMMIT, pinned_source, project
from reference_projection_controls_v1 import counterexamples, relocate

SOURCES = ['config/GALE01/symbols.txt', 'src/melee/ft/types.h', 'src/melee/gm/types.h',
           'src/melee/it/types.h', 'src/melee/it/item.c', 'src/melee/lb/types.h',
           'src/sysdolphin/baselib/gobj.h', 'src/sysdolphin/baselib/controller.h',
           'src/sysdolphin/baselib/rumble.h']
TOOLS = ['project_reference_v1.py', 'reference_projection_controls_v1.py',
         'test_reference_projection_v1.py', 'build_reference_projection_report_v1.py']


def canonical_bytes(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':')) + '\n').encode()


def verify_corpus():
    index_path = BASE / 'experiments/reference-traces-v3.json'
    index = json.loads(index_path.read_text())
    entries = 0
    evidence = {str(index_path.relative_to(BASE)): digest(index_path)}
    for entry in index['reports']:
        path = BASE / entry['path']
        require(digest(path) == entry['sha256'], 'Accepted report changed: ' + entry['path'])
        evidence[entry['path']] = entry['sha256']
        report = json.loads(path.read_text())
        for rel, expected in report.get('evidence_sha256', {}).items():
            require(digest(BASE / rel) == expected, 'Accepted evidence changed: ' + rel)
            entries += 1
        for rel, expected in report.get('source_sha256', {}).items():
            source_rel = rel
            if Path(rel).is_absolute():
                require(rel.lower().startswith(str(REPO).lower() + '/'), 'Unexpected external source path')
                source_rel = rel[len(str(REPO)) + 1:]
            source_bytes = ((REPO / source_rel).read_bytes() if source_rel.startswith('research/target-test/local/')
                            else pinned_source(source_rel))
            require(hashlib.sha256(source_bytes).hexdigest() == expected,
                    'Accepted source differs from pinned commit: ' + rel)
    require(entries == index['evidence_map_entries_verified'], 'Evidence map count changed')
    return evidence, {'reports': len(index['reports']), 'overlapping_evidence_entries': entries}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--artifact-dir', type=Path, required=True)
    args = parser.parse_args()
    require(not args.output.exists() and not args.artifact_dir.exists(), 'Preserve existing report/artifacts')
    # Keep the large machine-readable projections local, with repo-relative hashes.
    args.artifact_dir = args.artifact_dir.resolve()
    require(args.artifact_dir.is_relative_to(BASE / 'local'), 'Artifacts must be under research/target-test/local')
    evidence, verified = verify_corpus()
    outputs, views, raws = {}, {}, {}
    for name in ('route-aligned-02', 'route-aligned-03'):
        path = BASE / 'local/gdb-r21' / name / 'result.json'
        raws[name] = json.loads(path.read_text())
        outputs[name], views[name] = project(raws[name])
        evidence[str(path.relative_to(BASE))] = digest(path)
    left, right = outputs.values()
    require(first_difference(left, right) is None, 'Projected accepted repeats differ')
    baseline = views['route-aligned-02']
    moved, locations = relocate(raws['route-aligned-02'], baseline)
    relocated, relocated_view = project(moved)
    require(first_difference(left, relocated) is None, 'Dynamic relocation changes projection')
    controls = counterexamples(raws['route-aligned-02'], left)
    source_hashes = {rel: hashlib.sha256(pinned_source(rel)).hexdigest() for rel in SOURCES}
    for name in TOOLS:
        evidence['scripts/' + name] = digest(BASE / 'scripts' / name)
    inventory = baseline.inventory
    exclusions = Counter(x['reason'] for x in baseline.exclusions)
    report = {
        'schema_version': 1,
        'status': 'bounded_partial_pointer_neutral_projection_pass',
        'scope': 'Offline comparison view of accepted original-DOL Pichu route repeats; no runtime capture or full-state qualification.',
        'prior_corpus_verified': verified,
        'repeat_difference': None,
        'records_per_arm': {k: len(left['records'][k]) for k in SECTIONS},
        'projection_sha256': hashlib.sha256(canonical_bytes(left)).hexdigest(),
        'dynamic_identities': sorted(baseline.identities),
        'reference_occurrences_per_arm': len(baseline.references),
        'exclusions_per_arm': dict(sorted(exclusions.items())),
        'exclusion_reasons': GAPS,
        'field_inventory': inventory,
        'outside_comparison_top_level_fields': METADATA,
        'outside_comparison_reason': 'Raw provenance, navigation captures, packet offsets or summary duplicates. Fixture identity fields are also retained in the comparable header.',
        'identity_rules': [
            'Player 0/entity slot from retained player/header links; reject unsupported player/kind.',
            'Targets use stage 56 slots 199-219 with ten nonnull anchors, never break order.',
            'Other items use kind and Item.x1C creation serial (item.c initialization increment); reject duplicate/rebound identity, pointer reuse or missing anchors.',
            'GObj, userdata and root-joint roles are separate; item and fighter backlinks are checked.',
            'Observed list order is preserved; this is not full scheduler order.',
            'Queue entries use physical slot and preserve queue indices and selected PADStatus bits.',
            'Code/data references use unique pinned symbol range plus byte offset; unknown/ambiguous references reject.',
            'Numeric/padding bytes remain hexadecimal, with no float conversion, tolerances or address-shaped-value heuristic.'
        ],
        'relocation_control': {'kind': 'synthetic_offline_dynamic_reference_relocation',
                               'rewritten_locations': locations, 'identity_count': len(baseline.identities),
                               'reversed_address_order': True, 'queue_contiguity_preserved': True,
                               'difference': None, 'runtime_relocation_tested': False},
        'counterexamples': controls,
        'next_capture_requirements': [
            'Fighter joint index/traversal bindings for HitCapsule.jobj; do not assign IDs from raw address order.',
            'Hit victim entry validity, object type/lifetime and owner-union interpretation; retain stale/inactive bytes separately.',
            'GObj process nodes, ordered scheduler links and unknown +0x34 lifetime/initialization.',
            'Expanded geometry after tick180 and explicit spawn/destruction generations for reuse beyond this observed slice.'
        ],
        'uncaptured_or_unqualified': [
            'Geometry only at tick1 and ticks85-180 plus ten damage entries; no complete route geometry.',
            'Full queue contents are absent from these route samples; selected entries and all captured histories are retained.',
            'No full fighter/item/stage mutable state, RNG draw order/seed redirection, or asset/joint ownership closure.',
            'Static symbols are pinned source bindings, not asset immutability or cross-build equivalence.',
            'Export bytes are retained in full per the source layout, including uninterpreted scalar/byte arrays; this does not prove all result semantics.',
            'Synthetic relocation cannot establish real allocator-layout variation, native parity, observer nonperturbation or snapshot validity.'
        ],
        'source_commit': SOURCE_COMMIT,
        'pinned_source_sha256': source_hashes,
        'checkout_source_sha256_at_experiment': {rel: digest(REPO / rel) for rel in SOURCES},
        'source_binding_note': 'Checkout has advanced beyond the capture commit. Source hashes and symbol resolution use git blobs at source_commit, without changing the checkout.',
        'evidence_sha256': evidence,
    }
    # Recheck before publishing any new evidence; all prior files remain immutable.
    require(verify_corpus()[1] == verified, 'Corpus changed during experiment')
    require(all(hashlib.sha256(pinned_source(rel)).hexdigest() == sha for rel, sha in source_hashes.items()), 'Pinned source changed during experiment')
    args.artifact_dir.mkdir(parents=True)
    for name, output in outputs.items():
        path = args.artifact_dir / (name + '.json')
        with path.open('xb') as stream:
            stream.write(canonical_bytes(output))
        report['evidence_sha256'][str(path.relative_to(BASE))] = digest(path)
    identity_path = args.artifact_dir / 'identity-and-reference-audit.json'
    with identity_path.open('xb') as stream:
        stream.write(canonical_bytes({'raw_address_to_identity': baseline.addresses,
                                      'reference_occurrences': baseline.references,
                                      'excluded_occurrences': baseline.exclusions}))
    report['evidence_sha256'][str(identity_path.relative_to(BASE))] = digest(identity_path)
    with args.output.open('x') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    print(json.dumps({'status': report['status'], 'prior_corpus_verified': verified,
                      'rewritten_locations': locations, 'counterexamples': len(controls),
                      'records_per_arm': report['records_per_arm']}, indent=2))


if __name__ == '__main__':
    main()
