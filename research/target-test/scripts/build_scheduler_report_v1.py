#!/usr/bin/env python3
"""Preserve scheduler repeats, a rejected startup observer and the partial V4 view."""
import argparse
from collections import Counter
import json
from pathlib import Path

from audit_gdb_inputs import BASE,digest,require
from audit_scheduler_v1 import EXTRA,audit,audit_rejected,callback,graph
from audit_terminal_v1 import pairs
from audit_transition_probe import first_difference
from build_reference_projection_report_v1 import canonical_bytes
from build_route_aligned_report_v1 import without_ranges
from project_reference_v3 import project as project_v3
from project_reference_v4 import V4_GAPS,project
from reference_scheduler_controls_v1 import controls


def verify_prior():
    path=BASE/'experiments/reference-traces-v6.json';index=json.loads(path.read_text())
    evidence={str(path.relative_to(BASE)):digest(path)};count=0
    for rec in index['reports']:
        path=BASE/rec['path'];require(digest(path)==rec['sha256'],'Prior report changed: '+rec['path'])
        evidence[rec['path']]=rec['sha256']
        for rel,sha in json.loads(path.read_text()).get('evidence_sha256',{}).items():
            require(digest(BASE/rel)==sha,'Prior evidence changed: '+rel);count+=1
    require(count==index['evidence_map_entries_verified'],'Prior evidence count mismatch')
    return evidence,{'reports':len(index['reports']),'overlapping_evidence_entries':count}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--trials',nargs=2,required=True)
    p.add_argument('--rejected-trial',required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--artifact-dir',type=Path,required=True);a=p.parse_args();a.artifact_dir=a.artifact_dir.resolve()
    require(not a.output.exists() and not a.artifact_dir.exists(),'Preserve report/artifact versions')
    require(a.artifact_dir.is_relative_to(BASE/'local'),'Large artifacts must remain local')
    evidence,prior=verify_prior();runs=[audit(BASE/'local/gdb-r21'/name) for name in a.trials]
    rejected=audit_rejected(BASE/'local/gdb-r21'/a.rejected_trial)
    require({r['pause_ms'] for r,_ in runs}=={0,100},'Expected zero/delayed repeats')
    require(len({r['user_directory'] for r,_ in runs})==2,'Not fresh isolated repeats')
    left,right=(r for r,_ in runs)
    require(first_difference(without_ranges({k:left[k] for k in EXTRA}),without_ranges({k:right[k] for k in EXTRA})) is None,'Raw scheduler repeat differs')
    streams=[pairs(json.loads((BASE/'local/gdb-r21'/n/'rsp-events.json').read_text())) for n in a.trials]
    require(first_difference(*streams) is None,'Full scheduler RSP repeat differs')
    projected=[project(r) for r,_ in runs];canonical,view=projected[0]
    require(first_difference(canonical,projected[1][0]) is None,'V4 repeat differs')
    old=json.loads((BASE/'local/gdb-r21/item-lifetimes-01/result.json').read_text())
    require(first_difference(project_v3(old)[0],project_v3({k:v for k,v in left.items() if k not in EXTRA})[0]) is None,'V3 backward comparison differs')
    checked=controls(left,canonical,view)
    require([r['scheduler']['snapshot_counts'] for _,r in runs]==[[{'tick':t,'objects':o,'processes':n} for t,o,n in [(154,77,146),(157,76,136),(168,75,126),(180,75,126)]]]*2,'Bounded graph counts differ')
    require(len(view.identities)==322 and len(view.inventory)==216,'V4 coverage differs')
    seed=left['scheduler_points'][0];g=graph(seed);fighter=left['samples'][153]['gameplay']['gobj_pointer']
    fighter_procs=[{'identity':view.addresses[int(addr,16)],'priority':g['procs'][addr]['slink'],
                    'callback':callback(int(g['procs'][addr]['data'][40:48],16))} for addr in g['children'][fighter]]
    contract=json.loads((BASE/'experiments/scheduler-contract-v1.json').read_text())
    report={'schema_version':1,'status':'bounded_scheduler_and_v4_route_repeat_pass_with_startup_rejection',
        'source_commit':contract['source_commit'],'pinned_source_sha256':contract['pinned_source_sha256'],
        'prior_corpus_verified':prior,
        'runs':{name:dict(summary,pause_ms=raw['pause_ms'],command_windows=f'& .\\research\\target-test\\scripts\\run_gdb_scheduler_v2.ps1 -Trial {name} -Connected -FixedRTC -CPUCore 1 -MovieName pichu-route-aligned-v1.dtm -Count 500 -PauseMs {raw["pause_ms"]} -MaxSeconds 600 -StopWaitSeconds 120') for name,(raw,summary) in zip(a.trials,runs)},
        'rejected_startup_trial':dict(rejected,trial=a.rejected_trial,
            command_windows=f'& .\\research\\target-test\\scripts\\run_gdb_scheduler_v1.ps1 -Trial {a.rejected_trial} -Connected -FixedRTC -CPUCore 1 -MovieName pichu-route-aligned-v1.dtm -Count 500 -PauseMs 0 -MaxSeconds 600 -StopWaitSeconds 120'),
        'raw_scheduler_repeat_difference':None,'full_rsp_repeat_difference':None,'v4_repeat_difference':None,'v3_backward_comparison_difference':None,
        'identity_count':len(view.identities),'field_patterns':len(view.inventory),'field_inventory':view.inventory,
        'exclusion_reasons':V4_GAPS,'exclusions_per_arm':dict(Counter(e['reason'] for e in view.exclusions)),
        'controls':checked,'fighter_seed_processes_in_child_order':fighter_procs,
        'retired_process_identities':canonical['scheduler_summary']['retired_processes'],
        'coverage':{'paired_ticks':[1,446],'completed_outcome_tick':447,'outcome':6,'exported_match_frame':322,
                    'scheduler_completed_ticks':[154,157,168,180],'process_lifetime_window':[154,180],
                    'initial_objects':77,'initial_processes':146,'processes_freed':20,'owners_freed':2,'primary_fighter_processes':len(fighter_procs),
                    'creation_or_reuse_observed':False},
        'findings':[
            'All four complete p-link object lists, owner process child chains, global priority queues and priority/plink tail indexes agree with pinned source ordering.',
            'Each of target202/serial3 and target208/serial9 owns ten processes removed in owner-child order at predecessors156 and167; every process is freed before its owner GObj.',
            'The 15 primary fighter processes retain owner, priority and callback symbols. Graph queue order is captured; actual callback invocation/skip order is not traced.',
            'V4 anchors known fighter/target owners through existing identities. Other owners have bounded seed154 p-link/ordinal/classifier identities; processes use owner identity and seed child ordinal.',
            'The complete previous lifetime RSP stream and retained fields match after removing exactly 1,373 audited added exchanges per successful arm. Both new complete streams repeat exactly.',
            'The earlier startup intervention is rejected at paired tick1: only disconnected PADStatus trailing bytes23,35,47 differ. The raw equality oracle is unchanged.',
            'That rejected trial retains 99 packet-backed constructor before/after observations; all match the source/DOL write set, and 66 have nonzero +0x34 unchanged. This does not establish +0x34 semantics or startup observer parity.'
        ],
        'limits':[
            'Scheduler graph snapshots cover only completed154,157,168,180; continuous process create/free observation covers completed154-180. No allocation/reuse occurs; new/reused identities reject.',
            'Anonymous seed owners have structural identities only; cross-fixture semantic binding and full object userdata/asset graphs remain open.',
            'Older V3 process exclusions remain outside the new scheduler sidecar. GObj+0x34, owner/flag unions, interpolation/asset bindings and uncaptured state remain excluded.',
            'Startup raw padding differs under the rejected combined observer intervention. The specific causal stop/timing is not isolated; no padding is masked or repaired.',
            'Queue ordering is not actual callback execution order. Broader observer, full-state, cross-core/build and native physics closure remain open; no throughput or subsystem-removal claim.'
        ],
        'next_bounded_step':'Capture actual callback invocation/skip order and its scheduler flag/mask decisions in a new bounded run, preserving the full raw oracle and added-packet stripping. Separately qualify creation/reuse before extending lifetime identities; keep the rejected startup constructor trial and +0x34 exclusion.',
        'evidence_sha256':evidence}
    for name in [*a.trials,a.rejected_trial]:
        root=BASE/'local/gdb-r21'/name
        for path in [*root.glob('*.json'),*root.glob('*.jsonl'),*root.glob('*.dtm'),*root.glob('executed-*.ps1'),
                     *root.joinpath('initial-config').glob('*'),root/'User/Config/Dolphin.ini',root/'User/Config/Logger.ini',root/'User/Logs/dolphin.log']:
            if path.is_file():evidence[str(path.relative_to(BASE))]=digest(path)
    for rel in ['experiments/scheduler-contract-v1.json','scripts/run_gdb_scheduler_v1.ps1','scripts/run_gdb_scheduler_v2.ps1',
                'scripts/audit_scheduler_v1.py','scripts/test_scheduler_v1.py','scripts/project_reference_v4.py',
                'scripts/reference_scheduler_controls_v1.py','scripts/test_reference_projection_v4.py','scripts/build_scheduler_report_v1.py']:
        evidence[rel]=digest(BASE/rel)
    verify_prior();a.artifact_dir.mkdir(parents=True)
    for name,(data,_) in zip(a.trials,projected):
        path=a.artifact_dir/(name+'.json')
        with path.open('xb') as f:f.write(canonical_bytes(data))
        evidence[str(path.relative_to(BASE))]=digest(path)
    with a.output.open('x') as f:json.dump(report,f,indent=2);f.write('\n')
    print(json.dumps({k:report[k] for k in ('status','coverage','identity_count','field_patterns','controls','prior_corpus_verified')},indent=2))


if __name__=='__main__':main()
