#!/usr/bin/env python3
"""Freeze the one post-T3 jolt control and exact repeated allocation-generation evidence."""
import argparse,json
from collections import Counter
from pathlib import Path
from audit_gdb_inputs import BASE,digest,require
from audit_allocation_v1 import audit
from audit_terminal_v1 import pairs
from audit_transition_probe import first_difference
from build_reference_projection_report_v1 import canonical_bytes
from build_route_aligned_report_v1 import without_ranges
from allocation_ledger_v1 import ledger
from allocation_controls_v1 import controls


def verify_prior():
    path=BASE/'experiments/reference-traces-v9.json';index=json.loads(path.read_text());count=0
    evidence={str(path.relative_to(BASE)):digest(path)}
    for rec in index['reports']:
        p=BASE/rec['path'];require(digest(p)==rec['sha256'],'Prior report changed: '+rec['path']);evidence[rec['path']]=rec['sha256']
        for rel,sha in json.loads(p.read_text()).get('evidence_sha256',{}).items():
            require(digest(BASE/rel)==sha,'Prior evidence changed: '+rel);count+=1
    require(count==index['evidence_map_entries_verified'],'Prior evidence count differs')
    return evidence,{'reports':len(index['reports']),'overlapping_evidence_entries':count}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--control',required=True);p.add_argument('--trials',nargs=2,required=True)
    p.add_argument('--output',type=Path,required=True);p.add_argument('--artifact-dir',type=Path,required=True);a=p.parse_args();a.artifact_dir=a.artifact_dir.resolve()
    require(not a.output.exists() and not a.artifact_dir.exists(),'Preserve report/artifact versions');require(a.artifact_dir.is_relative_to(BASE/'local'),'Keep large artifacts local')
    evidence,prior=verify_prior();root=BASE/'local/gdb-r21';names=[a.control,*a.trials]
    runs=[audit(root/a.control),*(audit(root/n,root/a.control) for n in a.trials)]
    require(runs[0][0]['observation']=='Control' and all(r[0]['observation']=='Trace' for r in runs[1:]),'Wrong arms')
    require({r[0]['pause_ms'] for r in runs[1:]}=={0,100} and len({r[0]['user_directory'] for r in runs})==3,'Fresh zero/delayed repeats required')
    streams=[pairs(json.loads((root/n/'rsp-events.json').read_text())) for n in a.trials]
    require(first_difference(*streams) is None,'Complete allocation Trace streams differ')
    left,right=(r for r,_ in runs[1:]);keys=('scheduler_events','scheduler_control_ranges','lifecycle_points','lifecycle_boundaries','scheduler_points')
    require(first_difference(*[without_ranges({k:r[k] for k in keys}) for r in (left,right)]) is None,'Allocation fields repeat differs')
    views=[ledger(r) for r,_ in runs[1:]];canonical,life=views[0];require(first_difference(canonical,views[1][0]) is None,'Allocation generation repeat differs')
    checked=controls(left,canonical,life)
    require(canonical['created_counts'].get('item')==1 and all(canonical['reused_counts'].get(k,0)>0 for k in ('gobj','proc','item')),'Actual allocation/reuse coverage missing')
    created=[e for e in canonical['events'] if e['kind']=='item_identity_initialized'];require(len(created)==1 and created[0]['item_kind']==91 and created[0]['serial']==11 and created[0]['tick']==238,'One-jolt item coverage differs')
    contract=json.loads((BASE/'experiments/allocation-contract-v1.json').read_text())
    report={'schema_version':1,'status':'bounded_one_jolt_allocation_reuse_generations_and_observer_repeat_pass',
        'source_commit':contract['source_commit'],'pinned_source_sha256':contract['pinned_source_sha256'],'prior_corpus_verified':prior,'runs':{},
        'coverage':{'paired_ticks':[1,240],'original_prefix_ticks_equal':180,'new_item':created[0],
            'snapshot_counts':[{'tick':p['tick'],'owners':len(p['owners']),'processes':len(p['processes'])} for p in canonical['snapshots']],
            'created_counts':canonical['created_counts'],'reused_counts':canonical['reused_counts'],'final_live_counts':canonical['final_live_counts'],
            'generation_count':len(canonical['generations']),'event_counts':dict(Counter(e['kind'] for e in canonical['events'])),
            'terminal_or_export_observed':False,'callback_order_observed':False},
        'input_attempts':[{'tick':t,'raw_prefix':left['samples'][t-1]['raw'][:12],
            'action_before':left['samples'][t-2]['gameplay']['fighter']['action'],'action_after':left['samples'][t-1]['gameplay']['fighter']['action']} for t in (181,221)],
        'full_trace_rsp_repeat_difference':None,'raw_allocation_repeat_difference':None,'generation_repeat_difference':None,
        'created_generations':[g for g in canonical['generations'] if g['origin']!='seed'],'controls':checked,
        'findings':[
            'The first180 retained ticks and the original pre-intervention packet prefix remain exact. The changed movie attempts B181/B221 with neutral axes; only the second press yields an item, observed at238 as kind91/serial11.',
            'Pichu remains in action20 at the first press, and action14 changes to341 at the second. The user identified dash state as the likely first-press obstacle; this report does not promote both input attempts to successful neutral specials.',
            'Every new owner/process/item receives an event-ordered identity. Reused addresses point to distinct generations linked by reused_from; seed birth times remain unknown. Item serial progression and live snapshots agree with the lifecycle history.',
            'Source CreateGObj where0 insertion and QueueProc insertion predict owner lists, global priority queues and per-owner child chains at seven complete snapshots. Frees retire processes before owners. Constructor write-set checks retain the existing unknown+0x34 restriction.',
            'Stripping only the added post180 scheduler episodes restores the entire independent Control stream and all shared fields. Fresh0ms/100ms Trace streams and generation ledgers repeat exactly with no raw masking.',
            'Declared-reference relocation preserves both equality and physical-address reuse; missing births/frees, invalid serial progression and corrupted links/write sets reject.'
        ],'limits':[
            'The post-T3 intervention produces one Thunder Jolt, not two; it stops at240 without an outcome/export. Later projectile retirement/recreation and repeated projectile-generation reuse remain open.',
            'The shared Control already includes item identity/free/victim hooks and completed scheduler snapshots. Parity qualifies the added post180 constructor/process observer, not every shared observer or full uninstrumented equivalence.',
            'Generation numbers are relative to the bounded seed at154, not absolute allocator generations; they cover only captured GObj/process/item allocation classes. Arbitrary allocator freelists, pool growth, cold resets, serial wrap and cross-build lifetimes remain open.',
            'The generation ledger is a partial comparison artifact, not full pointer-neutral gameplay. It does not remap stale collision-victim references across reuse; owner/flag unions, unknown+0x34, asset/interpolation and other mutable state remain outside this result.',
            'No actual callback dispatch order is traced in this allocation fixture. Epoch/flag skip gates and other delayed scheduler actions remain separate gaps.',
            'No native physics, cross-core/build, rendering removal or throughput claim follows.'
        ],'user_sequence_guidance':'For a two-jolt follow-up, release left immediately after T3 instead of entering dash, allow each neutral-special animation to complete, and finish before the moving platform descends into the death boundary. Validate actual actionable states and consumed inputs; do not transplant movie-poll estimates.',
        'next_bounded_step':'Extend lifetime-aware comparison to retained item/victim references across the observed address reuse, distinguishing stale-generation references from the new occupant. Separately design an earlier no-dash two-jolt fixture only if projectile retirement/recreation coverage is needed.',
        'evidence_sha256':evidence}
    for name,(raw,out) in zip(names,runs):
        report['runs'][name]=out|{'observation':raw['observation'],'pause_ms':raw['pause_ms']}
        report['runs'][name]['command_windows']=f'& .\\research\\target-test\\scripts\\run_gdb_allocation_v1.ps1 -Trial {name} -Observation {raw["observation"]} '+(f'-RepeatControl {a.control} ' if raw['observation']=='Trace' else '')+f'-Connected -FixedRTC -CPUCore 1 -MovieName pichu-allocation-v1.dtm -Count 240 -PauseMs {raw["pause_ms"]} -MaxSeconds 600 -StopWaitSeconds 120'
        trial=root/name
        for path in [*trial.glob('*.json'),*trial.glob('*.jsonl'),*trial.glob('*.dtm'),*trial.glob('executed-*.ps1'),*trial.joinpath('initial-config').glob('*'),trial/'User/Config/Dolphin.ini',trial/'User/Config/Logger.ini',trial/'User/Logs/dolphin.log']:
            if path.is_file():evidence[str(path.relative_to(BASE))]=digest(path)
    for rel in ['experiments/allocation-contract-v1.json',*[f'scripts/{n}' for n in ('run_gdb_allocation_v1.ps1','make_allocation_movie_v1.py','audit_allocation_v1.py','allocation_ledger_v1.py','allocation_controls_v1.py','test_allocation_v1.py','build_allocation_report_v1.py')]]:evidence[rel]=digest(BASE/rel)
    verify_prior();a.artifact_dir.mkdir(parents=True)
    for name,(data,_) in zip(a.trials,views):
        path=a.artifact_dir/(name+'.json')
        with path.open('xb') as f:f.write(canonical_bytes(data))
        evidence[str(path.relative_to(BASE))]=digest(path)
    with a.output.open('x') as f:json.dump(report,f,indent=2);f.write('\n')
    print(json.dumps({k:report[k] for k in ('status','coverage','controls','prior_corpus_verified')},indent=2))


if __name__=='__main__':main()
