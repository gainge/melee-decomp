#!/usr/bin/env python3
"""Preserve repeated callback invocation order, delayed destruction and V5 controls."""
import argparse
from collections import Counter
import json
from pathlib import Path

from audit_gdb_inputs import BASE,digest,require
from audit_invocation_v1 import EXTRA,audit
from audit_scheduler_v1 import callback,graph
from audit_terminal_v1 import pairs
from audit_transition_probe import first_difference
from build_reference_projection_report_v1 import canonical_bytes
from build_route_aligned_report_v1 import without_ranges
from project_reference_v4 import project as project_v4
from project_reference_v5 import V5_GAPS,project
from reference_invocation_controls_v1 import controls


def verify_prior():
    path=BASE/'experiments/reference-traces-v7.json';index=json.loads(path.read_text())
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
    p.add_argument('--output',type=Path,required=True);p.add_argument('--artifact-dir',type=Path,required=True);a=p.parse_args();a.artifact_dir=a.artifact_dir.resolve()
    require(not a.output.exists() and not a.artifact_dir.exists(),'Preserve report/artifact versions')
    require(a.artifact_dir.is_relative_to(BASE/'local'),'Large artifacts must remain local')
    evidence,prior=verify_prior();runs=[audit(BASE/'local/gdb-r21'/name) for name in a.trials]
    require({r['pause_ms'] for r,_ in runs}=={0,100},'Expected zero/delayed repeats')
    require(len({r['user_directory'] for r,_ in runs})==2,'Not fresh isolated repeats')
    left,right=(r for r,_ in runs)
    require(first_difference(without_ranges({k:left[k] for k in EXTRA}),without_ranges({k:right[k] for k in EXTRA})) is None,'Raw invocation repeat differs')
    streams=[pairs(json.loads((BASE/'local/gdb-r21'/n/'rsp-events.json').read_text())) for n in a.trials]
    require(first_difference(*streams) is None,'Full invocation RSP repeat differs')
    projected=[project(r) for r,_ in runs];canonical,view=projected[0]
    require(first_difference(canonical,projected[1][0]) is None,'V5 repeat differs')
    old=json.loads((BASE/'local/gdb-r21/scheduler-02/result.json').read_text())
    require(first_difference(project_v4(old)[0],project_v4({k:v for k,v in left.items() if k not in EXTRA})[0]) is None,'V4 backward comparison differs')
    checked=controls(left,canonical,view);summary=canonical['invocation_summary']
    require([p['visits'] for p in summary['passes']]==[146,146,145] and all(set(p['decisions'])=={'invoke'} for p in summary['passes']),'Observed invocation coverage differs')
    require(len(view.identities)==322 and len(view.inventory)==241 and checked['synthetic_relocation_locations']==53215,'V5 projection coverage differs')
    require(len(summary['retirements'])==10 and {r['phase'] for r in summary['retirements']}=={'returned'} and len(summary['delayed_owner_removals'])==1,'Delayed retirement coverage differs')
    g=graph(left['scheduler_points'][0]);unvisited=[r for r in view.invocation_ledger['retirements'] if not r['already_visited']]
    require(len(unvisited)==1,'Pending retired process coverage differs');pending=g['procs'][unvisited[0]['pointer']]
    pending_summary={'identity':view.addresses[int(pending['pointer'],16)],'priority':pending['slink'],'callback':callback(int(pending['data'][40:48],16))}
    require(pending_summary['priority']==16 and pending_summary['callback']=={'symbol':'Item_8026A788','offset':0},'Pending retired callback differs')
    contract=json.loads((BASE/'experiments/invocation-contract-v1.json').read_text())
    report={'schema_version':1,'status':'bounded_invocation_order_delayed_removal_and_v5_repeat_pass',
        'source_commit':contract['source_commit'],'pinned_source_sha256':contract['pinned_source_sha256'],'prior_corpus_verified':prior,
        'runs':{name:dict({k:v for k,v in result.items() if k!='invocation'},invocation={k:v for k,v in result['invocation'].items() if k not in ('visits','retirements','delayed_owner_removals')},
            pause_ms=raw['pause_ms'],command_windows=f'& .\\research\\target-test\\scripts\\run_gdb_invocation_v1.ps1 -Trial {name} -Connected -FixedRTC -CPUCore 1 -MovieName pichu-route-aligned-v1.dtm -Count 500 -PauseMs {raw["pause_ms"]} -MaxSeconds 600 -StopWaitSeconds 120') for name,(raw,result) in zip(a.trials,runs)},
        'raw_invocation_repeat_difference':None,'full_rsp_repeat_difference':None,'v5_repeat_difference':None,'v4_backward_comparison_difference':None,
        'identity_count':len(view.identities),'field_patterns':len(view.inventory),'field_inventory':view.inventory,
        'exclusion_reasons':V5_GAPS,'exclusions_per_arm':dict(Counter(e['reason'] for e in view.exclusions)),'controls':checked,
        'delayed_owner_removals':summary['delayed_owner_removals'],'retirements_after_callback_return':summary['retirements'],
        'retired_before_visit':pending_summary,
        'coverage':{'paired_ticks':[1,446],'completed_outcome_tick':447,'outcome':6,'exported_match_frame':322,
            'invocation_window':[154,157],'completed_passes':[155,156,157],'process_visits':437,'callback_calls':437,'callback_returns':437,
            'primary_fighter_calls':sum(r['owner']=='player/0/entity/0/gobj' for r in summary['visits']),
            'runtime_mask_flag_epoch_skips':0,'synthetic_skip_branches':['epoch','mask','flags_1','flags_2'],
            'delayed_owner_removals':1,'processes_freed_in_observed_passes':10,'pending_processes_retired_before_visit':1,'creation_or_reuse_observed':False},
        'findings':[
            'Each observed process visit predicts invocation from captured epoch, mask and flag bits, with matching pre-call target/LR, return and next-process observations. Epochs cycle2,0,1 and the latched mask is zero.',
            'All437 visited processes are invoked. Runtime epoch/mask/flag skips are not observed and remain qualified only by source interpretation and synthetic tests.',
            'Target202/serial3 returns from Item_8026A294 at priority14 with delayed-remove-GObj flag40000000. The scheduler then frees ten processes and the owner, clears the flag/current globals and advances using the surviving next-process link.',
            'Nine retired processes, including the current one, have already run in that pass. Priority16 Item_8026A788 is removed before its visit; this is membership removal, not a mask/flag skip.',
            'No process or owner memory is read at return or advance. In particular, advance retains the freed current address in r27 but the observer reads only registers and scheduler globals.',
            'Stripping exactly47,364 audited added exchanges per arm restores the entire earlier scheduler RSP stream. Old retained fields and exports, the new complete streams and V5 projection repeat exactly; V4 backward equality passes.'
        ],
        'limits':[
            'Invocation coverage is three passes only, completed155-157. Scheduler topology remains captured at four boundaries in completed154-180; broader callback order is not promoted.',
            'The actual observed gate takes only the invoke branch. Natural/controlled runtime mask, flag and epoch skip fixtures remain open.',
            'Only delayed owner removal is dynamically qualified here; delayed priority changes and standalone current-process removal need separate controls.',
            'No allocation/reuse occurs. V5 retains bounded seed identities; general allocator generations and cross-fixture anonymous owner identities remain open.',
            'The preserved earlier startup raw-padding rejection and +0x34 exclusion remain unchanged. Owner/flag unions, interpolation/assets, unqualified register/argument storage, full-state and broader observer closure remain open.',
            'No native physics, cross-core/build, throughput or subsystem-removal claim follows from these original-DOL debugger comparisons.'
        ],
        'next_bounded_step':'Design a separate deterministic runtime skip control (for example pause/resume after a qualified seed) to exercise scheduler mask/flag decisions, and compare fresh zero/delayed repeats without masking raw fields. Keep its changed input fixture separate from the accepted successful route. Separately qualify allocation/reuse generations before widening item/process identities.',
        'evidence_sha256':evidence}
    for name in a.trials:
        root=BASE/'local/gdb-r21'/name
        for path in [*root.glob('*.json'),*root.glob('*.jsonl'),*root.glob('*.dtm'),*root.glob('executed-*.ps1'),
                     *root.joinpath('initial-config').glob('*'),root/'User/Config/Dolphin.ini',root/'User/Config/Logger.ini',root/'User/Logs/dolphin.log']:
            if path.is_file():evidence[str(path.relative_to(BASE))]=digest(path)
    for rel in ['experiments/invocation-contract-v1.json','scripts/run_gdb_invocation_v1.ps1','scripts/audit_invocation_v1.py','scripts/test_invocation_v1.py',
                'scripts/project_reference_v5.py','scripts/reference_invocation_controls_v1.py','scripts/test_reference_projection_v5.py','scripts/build_invocation_report_v1.py']:
        evidence[rel]=digest(BASE/rel)
    verify_prior();a.artifact_dir.mkdir(parents=True)
    for name,(data,_) in zip(a.trials,projected):
        path=a.artifact_dir/(name+'.json')
        with path.open('xb') as f:f.write(canonical_bytes(data))
        evidence[str(path.relative_to(BASE))]=digest(path)
    with a.output.open('x') as f:json.dump(report,f,indent=2);f.write('\n')
    print(json.dumps({k:report[k] for k in ('status','coverage','identity_count','field_patterns','prior_corpus_verified')},indent=2))


if __name__=='__main__':main()
