#!/usr/bin/env python3
"""Freeze a separate pause control and two exact invocation-observer repeats."""
import argparse
from collections import Counter
import json
from pathlib import Path
from audit_gdb_inputs import BASE,digest,require
from audit_pause_v1 import audit
from audit_terminal_v1 import pairs
from audit_transition_probe import first_difference
from build_reference_projection_report_v1 import canonical_bytes
from build_route_aligned_report_v1 import without_ranges
from project_pause_v1 import GAPS,project
from pause_controls_v1 import controls


def verify_prior():
    path=BASE/'experiments/reference-traces-v8.json';index=json.loads(path.read_text())
    evidence={str(path.relative_to(BASE)):digest(path)};count=0
    for rec in index['reports']:
        path=BASE/rec['path'];require(digest(path)==rec['sha256'],'Prior report changed: '+rec['path']);evidence[rec['path']]=rec['sha256']
        for rel,sha in json.loads(path.read_text()).get('evidence_sha256',{}).items():
            require(digest(BASE/rel)==sha,'Prior evidence changed: '+rel);count+=1
    require(count==index['evidence_map_entries_verified'],'Prior evidence count differs')
    return evidence,{'reports':len(index['reports']),'overlapping_evidence_entries':count}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--control',required=True);p.add_argument('--trials',nargs=2,required=True)
    p.add_argument('--output',type=Path,required=True);p.add_argument('--artifact-dir',type=Path,required=True);a=p.parse_args()
    a.artifact_dir=a.artifact_dir.resolve();require(not a.output.exists() and not a.artifact_dir.exists(),'Preserve report/artifact versions')
    require(a.artifact_dir.is_relative_to(BASE/'local'),'Large artifacts must remain local')
    evidence,prior=verify_prior();root=BASE/'local/gdb-r21';names=[a.control,*a.trials]
    runs=[audit(root/a.control),*(audit(root/name,root/a.control) for name in a.trials)]
    require(runs[0][0]['observation']=='Control' and all(r[0]['observation']=='Trace' for r in runs[1:]),'Wrong arms')
    require({r[0]['pause_ms'] for r in runs[1:]}=={0,100},'Expected zero/delayed traces')
    require(len({r[0]['user_directory'] for r in runs})==3,'Not fresh isolated arms')
    left,right=(r for r,_ in runs[1:]);streams=[pairs(json.loads((root/n/'rsp-events.json').read_text())) for n in a.trials]
    require(first_difference(*streams) is None,'Full trace RSP repeat differs')
    keys=['invocation_events','invocation_control_ranges','invocation_windows','invocation_window']
    require(first_difference(*[without_ranges({k:r[k] for k in keys}) for r in (left,right)]) is None,'Invocation fields repeat differs')
    projected=[project(r) for r,_ in runs];canonical,view=projected[1]
    require(first_difference(canonical,projected[2][0]) is None,'Pause sidecar repeat differs')
    checked=controls(left,canonical,view);summary=canonical['invocation_summary'];passes=summary['passes']
    require([p['completed_tick'] for p in passes]==[155,156,157,168,169,170],'Pass coverage differs')
    require(all(p['decisions'].get('mask',0)>0 for p in passes[:3]) and all(set(p['decisions'])=={'invoke'} for p in passes[3:]),'Missing actual pause skips/resumed invocations')
    masked={v['pointer'] for v in summary['visits'] if v['decision']=='mask'}
    resumed={v['pointer'] for v in summary['visits'] if v['completed_tick']==168 and v['decision']=='invoke'}
    require(len(masked)==140 and masked<=resumed,'Masked processes do not all resume')
    fighter=left['samples'][153]['gameplay']['gobj_pointer']
    fighter_visits=[v for v in view.invocation_ledger['visits'] if v['owner']==fighter]
    require(Counter(v['decision'] for v in fighter_visits)=={'mask':45,'invoke':45},'Primary fighter pause/resume coverage differs')
    require([s['match_frame'] for s in runs[0][1]['states']]==list(range(30,49)),'Captured match counter coverage differs')
    contract=json.loads((BASE/'experiments/pause-contract-v1.json').read_text())
    report={'schema_version':1,'status':'bounded_pause_mask_skip_resume_and_observer_repeat_pass',
        'source_commit':contract['source_commit'],'pinned_source_sha256':contract['pinned_source_sha256'],'prior_corpus_verified':prior,
        'runs':{},'coverage':{'paired_ticks':[1,172],'original_prefix_ticks_equal':154,'pause_start_tick':155,'resume_tick':168,
            'latched_pause_mask':'000000000082fffa','invocation_passes':passes,'event_counts':summary['event_counts'],
            'runtime_mask_skips':sum(p['decisions'].get('mask',0) for p in passes),'distinct_masked_processes_resumed':len(masked),
            'primary_fighter_mask_skips':45,'primary_fighter_resumed_calls':45,
            'paused_callbacks':[{'priority':v['priority'],'callback':v['callback']} for v in summary['visits'] if v['completed_tick']==155 and v['decision']=='invoke'],
            'creation_or_reuse_observed':False,'terminal_or_export_observed':False},
        'full_trace_rsp_repeat_difference':None,'raw_invocation_repeat_difference':None,'sidecar_repeat_difference':None,
        'sidecar_schema':canonical['schema'],'sidecar_identity_count':len(view.identities),'field_patterns':len(view.inventory),
        'field_inventory':view.inventory,'exclusion_reasons':GAPS,'exclusions_per_trace':dict(Counter(e['reason'] for e in view.exclusions)),
        'controls':checked,'findings':[
            'The separate movie changes only four movie poll records, adding Start at candidate ticks155 and168. Captured consumed input verifies both transitions; ticks1-154 and the original pre-intervention packet prefix remain exact.',
            'Normal pause sets source bit1 and mask0x82fffa. Every observed process is visited in scheduler order, with mask-gated processes advancing without callback call/return; the resumed passes return to invocation for all visited processes.',
            'Scene counters and the captured match frame/timer keep advancing during this bounded pause. The fixture qualifies selective callback suppression, not a stopped scene loop or match timer.',
            'Stripping only invocation observer episodes restores the entire independent pause Control stream and all shared fields. Fresh0ms and100ms Trace streams and scheduler sidecars repeat exactly without raw masking.',
            'The original-DOL scene loads/stores establish cached/applied masks at+0x20/+0x28. Pinned types.h offset comments are stale. Captured bytes beyond the0x40-byte scene symbol remain raw-only.',
            'The sidecar uses fixture-local structural seed154 owner/process identities and source symbols for callbacks. It is separate from the accepted full-route V5 projection.'
        ],'limits':[
            'Only six complete scheduler passes are invocation-traced; the gap between completed157 and167 has topology/lifetime/state observations but no callback-order claim.',
            'Epoch and flags_1/flags_2 skip branches, other delayed actions and allocation/reuse generations remain unqualified at runtime.',
            'This changed-input fixture stops at172 and has no completion outcome or export. The accepted446-tick route and V5 remain frozen.',
            'The sidecar covers scheduler and pause fields only. Raw-only scene padding, +0x34, object/userdata bindings, owner unions, assets/interpolation and general full-state/observer closure remain open.',
            'No native gameplay, cross-core/build, throughput or subsystem-removal claim follows.'
        ],'next_bounded_step':'Qualify an allocation/reuse fixture and explicit generations before widening identities; keep full raw equality and preserve the successful route and separate pause corpus.',
        'evidence_sha256':evidence}
    for name,(raw,out) in zip(names,runs):
        report['runs'][name]={k:v for k,v in out.items() if k!='invocation'}|{'observation':raw['observation'],'pause_ms':raw['pause_ms']}
        report['runs'][name]['command_windows']=f'& .\\research\\target-test\\scripts\\run_gdb_pause_v1.ps1 -Trial {name} -Observation {raw["observation"]} '+(f'-RepeatControl {a.control} ' if raw['observation']=='Trace' else '')+f'-Connected -FixedRTC -CPUCore 1 -MovieName pichu-pause-v1.dtm -Count 172 -PauseMs {raw["pause_ms"]} -MaxSeconds 600 -StopWaitSeconds 120'
        trial=root/name
        for path in [*trial.glob('*.json'),*trial.glob('*.jsonl'),*trial.glob('*.dtm'),*trial.glob('executed-*.ps1'),*trial.joinpath('initial-config').glob('*'),trial/'User/Config/Dolphin.ini',trial/'User/Config/Logger.ini',trial/'User/Logs/dolphin.log']:
            if path.is_file():evidence[str(path.relative_to(BASE))]=digest(path)
    for rel in ['experiments/pause-contract-v1.json',*[f'scripts/{n}' for n in ('run_gdb_pause_v1.ps1','make_pause_movie_v1.py','audit_pause_v1.py','pause_lifetimes_v1.py','pause_paired_v1.py','pause_state_v1.py','project_pause_v1.py','pause_controls_v1.py','test_pause_v1.py','build_pause_report_v1.py')]]:
        evidence[rel]=digest(BASE/rel)
    verify_prior();a.artifact_dir.mkdir(parents=True)
    for name,(data,_) in zip(names,projected):
        path=a.artifact_dir/(name+'.json')
        with path.open('xb') as f:f.write(canonical_bytes(data))
        evidence[str(path.relative_to(BASE))]=digest(path)
    with a.output.open('x') as f:json.dump(report,f,indent=2);f.write('\n')
    print(json.dumps({k:report[k] for k in ('status','coverage','sidecar_identity_count','field_patterns','prior_corpus_verified')},indent=2))


if __name__=='__main__':main()
