#!/usr/bin/env python3
"""Preserve bounded collision-item lifetimes, repeats, controls and remaining gaps."""
import argparse
from collections import Counter
import json
from pathlib import Path

from audit_gdb_inputs import BASE, digest, require
from audit_item_lifetimes_v1 import EXTRA, audit
from audit_terminal_v1 import pairs
from audit_transition_probe import first_difference
from build_reference_projection_report_v1 import canonical_bytes
from build_route_aligned_report_v1 import without_ranges
from project_reference_v2 import project as project_v2
from project_reference_v3 import V3_GAPS, project
from reference_lifetime_controls_v1 import controls


def verify_prior():
    index_path=BASE/'experiments/reference-traces-v5.json';index=json.loads(index_path.read_text())
    evidence={str(index_path.relative_to(BASE)):digest(index_path)};count=0
    for rec in index['reports']:
        path=BASE/rec['path'];require(digest(path)==rec['sha256'],'Prior report changed: '+rec['path'])
        evidence[rec['path']]=rec['sha256']
        for rel,sha in json.loads(path.read_text()).get('evidence_sha256',{}).items():
            require(digest(BASE/rel)==sha,'Prior evidence changed: '+rel);count+=1
    require(count==index['evidence_map_entries_verified'],'Prior evidence count mismatch')
    return evidence,{'reports':len(index['reports']),'overlapping_evidence_entries':count}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--trials',nargs=2,required=True)
    p.add_argument('--output',type=Path,required=True);p.add_argument('--artifact-dir',type=Path,required=True);a=p.parse_args()
    a.artifact_dir=a.artifact_dir.resolve()
    require(not a.output.exists() and not a.artifact_dir.exists(),'Preserve report/artifact versions')
    require(a.artifact_dir.is_relative_to(BASE/'local'),'Large artifacts must remain local')
    evidence,prior=verify_prior()
    runs=[audit(BASE/'local/gdb-r21'/name) for name in a.trials]
    require({r['pause_ms'] for r,_ in runs}=={0,100},'Expected zero/delayed repeats')
    require(len({r['user_directory'] for r,_ in runs})==2,'Not fresh isolated repeats')
    left,right=(r for r,_ in runs)
    require(first_difference(without_ranges({k:left[k] for k in EXTRA}),without_ranges({k:right[k] for k in EXTRA})) is None,
            'Raw lifecycle repeat differs')
    streams=[pairs(json.loads((BASE/'local/gdb-r21'/name/'rsp-events.json').read_text())) for name in a.trials]
    require(first_difference(*streams) is None,'Full lifecycle RSP repeat differs')
    projected=[project(r) for r,_ in runs];canonical,view=projected[0]
    require(first_difference(canonical,projected[1][0]) is None,'V3 repeat differs')
    control=json.loads((BASE/'local/gdb-r21/joint-bindings-01/result.json').read_text())
    require(first_difference(project_v2(control)[0],project_v2({k:v for k,v in left.items() if k not in EXTRA})[0]) is None,
            'V2 backward comparison differs')
    require(view.ledger['created']==0 and view.ledger['freed']==2 and
            len(view.ledger['active_victim_references'])==14 and len(view.ledger['proven_victim_references'])==38,
            'Observed lifetime coverage differs from this bounded report contract')
    require([(r['identity'],r['serial'],r['userdata_freed'],r['gobj_freed']) for r in view.ledger['identities'] if r['userdata_freed'] is not None]==
            [('stage/56/slot/202/target',3,113,114),('stage/56/slot/208/target',9,474,475)],
            'Observed retired identities/event indices differ')
    checked=controls(left,canonical,view)
    contract=json.loads((BASE/'experiments/item-lifetimes-contract-v1.json').read_text())
    report={'schema_version':1,'status':'bounded_item_lifetimes_and_v3_route_repeat_pass',
        'prior_corpus_verified':prior,'source_commit':contract['source_commit'],'pinned_source_sha256':contract['pinned_source_sha256'],
        'runs':{name:dict(summary,pause_ms=raw['pause_ms'],command_windows=f'& .\\research\\target-test\\scripts\\run_gdb_item_lifetimes_v1.ps1 -Trial {name} -Connected -FixedRTC -CPUCore 1 -MovieName pichu-route-aligned-v1.dtm -Count 500 -PauseMs {raw["pause_ms"]} -MaxSeconds 600 -StopWaitSeconds 120')
                for name,(raw,summary) in zip(a.trials,runs)},
        'raw_lifecycle_repeat_difference':None,'full_rsp_repeat_difference':None,'v3_repeat_difference':None,'v2_backward_comparison_difference':None,
        'identity_count':len(view.identities),'field_patterns':len(view.inventory),'field_inventory':view.inventory,
        'exclusion_reasons':V3_GAPS,'exclusions_per_arm':dict(Counter(e['reason'] for e in view.exclusions)),
        'controls':checked,'coverage':{'paired_ticks':[1,446],'completed_outcome_tick':447,'outcome':6,'exported_match_frame':322,
            'lifecycle_seed_completed_tick':154,'lifecycle_final_completed_tick':180,
            'active_victim_references_resolved':len(view.ledger['active_victim_references']),
            'all_proven_victim_references_resolved':len(view.ledger['proven_victim_references']),
            'creation_or_reuse_observed':False},
        'findings':[
            'Target202 creation serial3 is inserted into fighter hitboxes0/1 at predecessor156, then its item userdata and GObj are freed before completed157.',
            'Target208 creation serial9 follows the same order at predecessor167 before completed168.',
            'Fourteen active and twenty-four disabled retained references are proven remembered retired identities; no absent or freed userdata is dereferenced.',
            'Victim argument0 is observed at the ftColl_80076808 caller; item type comes from live classifier/header evidence, not that argument.',
            'Three clear/copy pairs and four primary insertions exactly match pinned leaf semantics. Unrelated mutation calls are packet-audited but not promoted to primary fighter state.',
            'No item initialization, serial change or address reuse occurs in this window; synthetic reuse is explicitly rejected.',
            'The entire original joint-control RSP stream and retained fields match after removal of exactly audited extra control/read/continue episodes. Both new full streams also repeat exactly.'
        ],
        'limits':[
            'Lifetime evidence covers completed154-180 only. Initial seed allocations were already live; creation and reuse are not dynamically qualified.',
            'The V3 format rejects address reuse; it is not a general allocator-generation or dangling-pointer alias model.',
            'Scheduler process nodes, GObj+0x34, owner/flag union, interpolation/asset references and uninitialized/uncaptured ranges remain excluded.',
            'Joint matrices/animation and full mutable state are outside this capture. No native physics, throughput or full uninstrumented parity is claimed.',
            'Both trials retain Null host output and audio logging from their control; the new intervention is the added lifecycle stops/reads.'
        ],
        'next_bounded_step':'Resolve scheduler process topology and GObj+0x34 initialization in a versioned capture, with ordered identity/generation evidence and original-packet comparisons; separately plan an allocation/reuse control before widening lifetime coverage.',
        'evidence_sha256':evidence}
    for name in a.trials:
        root=BASE/'local/gdb-r21'/name
        for path in [*root.glob('*.json'),*root.glob('*.jsonl'),*root.glob('*.dtm'),*root.glob('executed-*.ps1'),
                     *root.joinpath('initial-config').glob('*'),root/'User/Config/Dolphin.ini',root/'User/Config/Logger.ini',root/'User/Logs/dolphin.log']:
            if path.is_file():evidence[str(path.relative_to(BASE))]=digest(path)
    for rel in ['experiments/item-lifetimes-contract-v1.json','scripts/run_gdb_item_lifetimes_v1.ps1',
                'scripts/audit_item_lifetimes_v1.py','scripts/test_item_lifetimes_v1.py','scripts/project_reference_v3.py',
                'scripts/reference_lifetime_controls_v1.py','scripts/test_reference_projection_v3.py','scripts/build_item_lifetimes_report_v1.py']:
        evidence[rel]=digest(BASE/rel)
    verify_prior();a.artifact_dir.mkdir(parents=True)
    for name,(data,_) in zip(a.trials,projected):
        path=a.artifact_dir/(name+'.json')
        with path.open('xb') as f:f.write(canonical_bytes(data))
        evidence[str(path.relative_to(BASE))]=digest(path)
    with a.output.open('x') as f:json.dump(report,f,indent=2);f.write('\n')
    print(json.dumps({k:report[k] for k in ('status','coverage','identity_count','field_patterns','controls','prior_corpus_verified')},indent=2))


if __name__=='__main__':main()
