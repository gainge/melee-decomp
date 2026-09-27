#!/usr/bin/env python3
"""Accept a direct jolt hit only after full control and delayed-repeat audits."""
import argparse
import json
from pathlib import Path
from audit_gdb_inputs import BASE,digest,require
from audit_projectile_hit_v1 import audit,FIELDS,EXTRA
from audit_phase_items_v1 import exact
from audit_terminal_v1 import pairs
from projectile_hit_model_v1 import view
from projectile_hit_controls_v1 import controls


def prior():
    path=BASE/'experiments/reference-traces-v19.json';index=json.loads(path.read_text());evidence={str(path.relative_to(BASE)):digest(path)};count=0
    for entry in index['reports']:
        p=BASE/entry['path'];require(digest(p)==entry['sha256'],'Prior projectile report changed: '+entry['path']);evidence[entry['path']]=entry['sha256']
        for rel,sha in json.loads(p.read_text()).get('evidence_sha256',{}).items():require(digest(BASE/rel)==sha,'Prior projectile evidence changed: '+rel);count+=1
    require(count==index['evidence_map_entries_verified'],'Prior evidence count differs')
    return evidence,dict(reports=len(index['reports']),overlapping_evidence_entries=count)


def archive(name,raw,evidence):
    launch=BASE/'local/dolphin-launcher'/name;trial=BASE/'local/gdb-r21'/name
    request=json.loads((launch/'request.json').read_text(encoding='utf-8-sig'));completion=json.loads((launch/'completion.json').read_text(encoding='utf-8-sig'))
    expected=dict(Trial=name,Count=500,Connected=True,FixedRTC=True,CPUCore=1,AdvanceMode='Continue',PauseMs=raw['pause_ms'],MovieName='pichu-route-aligned-v1.dtm',MaxSeconds=raw['max_navigation_seconds'],StopWaitSeconds=120)
    require(request['probe']=='projectile-hit-v1' and request['runner_sha256']==raw['script_sha256'] and request['parameters']==expected,'Projectile launcher identity/parameters')
    require(completion['exit_code']==0 and completion['error'] is None and raw['runtime_closed'],'Projectile launcher/runtime did not close successfully')
    for file,key in [('r21-launch.ps1','launcher_sha256'),('r21_launcher_support.ps1','support_sha256'),('r21-launch-probes.json','registry_sha256'),('selected-runner.ps1','runner_sha256')]:require(digest(launch/file)==request[key],'Projectile launcher archive changed: '+file)
    for p in [*launch.iterdir(),*trial.glob('*.json'),*trial.glob('*.jsonl'),*trial.glob('*.dtm'),*trial.glob('executed-*.ps1'),*trial.joinpath('initial-config').glob('*'),trial/'User/Config/Dolphin.ini',trial/'User/Config/Logger.ini',trial/'User/Logs/dolphin.log',*trial.glob('initial-*.py')]:
        if p.is_file():evidence[str(p.relative_to(BASE))]=digest(p)
    return dict(request=request,completion=completion)


def counts(raw):
    items=[]
    def visit(value):
        if isinstance(value,dict):
            if {'item_pointer','data','root_data'}<=value.keys():items.append(value)
            for v in value.values():visit(v)
        elif isinstance(value,list):
            for v in value:visit(v)
    for key in EXTRA:visit(raw[key])
    return dict(full_item_observations=len(items),root_joint_observations=len(items),active_hit_joint_reads=sum(len(s['hit_joints']) for s in items))


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--trials',nargs=2,required=True);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args();require(not args.output.exists(),'Preserve accepted projectile reports')
    evidence,old=prior();root=BASE/'local/gdb-r21';runs=[audit(root/name) for name in args.trials]
    require([r['pause_ms'] for r,s in runs]==[0,100] and len({r['user_directory'] for r,s in runs})==2,'Projectile repeat arms differ')
    events=[json.loads((root/name/'rsp-events.json').read_text()) for name in args.trials]
    exact(pairs(events[0]),pairs(events[1]),'Complete projectile repeat packets differ')
    for key in (*FIELDS,*sorted(EXTRA)):exact(runs[0][0][key],runs[1][0][key],'Complete projectile retained fields differ: '+key)
    values=[view(raw) for raw,s in runs];exact(values[0],values[1],'Projectile causal views differ')
    checked=controls(runs[0][0],events[0]);launches={name:archive(name,raw,evidence) for name,(raw,s) in zip(args.trials,runs)}
    initial=BASE/'experiments/projectile-hit-initial-diagnostic-v1.json';diagnostic=json.loads(initial.read_text())
    require(diagnostic['status']=='initial_causal_decoder_rejection_preserved_runtime_capture_complete','Initial projectile decoder diagnostic changed')
    for rel,sha in diagnostic['evidence_sha256'].items():require(digest(BASE/rel)==sha,'Initial projectile diagnostic evidence changed: '+rel)
    for name in ('projectile-hit-initial-diagnostic-v1.json','projectile-hit-preparation-v1.json','projectile-hit-preparation-v2.json'):
        p=BASE/'experiments'/name;evidence[str(p.relative_to(BASE))]=digest(p)
    for p in (BASE/'scripts').glob('*projectile_hit*v1.*'):evidence[str(p.relative_to(BASE))]=digest(p)
    result=dict(schema_version=1,status='bounded_direct_jolt_target_hit_lifetimes_observer_and_delayed_repeat_pass',prior_corpus_verified=old,
                runs={name:dict(audit=summary,counts=counts(raw)) for name,(raw,summary) in zip(args.trials,runs)},launches=launches,projection=values[0],controls=checked,
                first_full_rsp_difference=None,first_retained_field_difference=None,first_causal_view_difference=None,initial_decoder_diagnostic=diagnostic,
                limits=values[0]['limits']+['Successful route/export remains required. Direct damage-log evidence is stronger than position/disappearance inference, but qualifies this single reference collision only.',
                                          'The earlier full target Item and phase-hit companions remain separate accepted packets. This observer recovers the complete partmaps control; it does not add all phase snapshots to the projectile fixture.',
                                          'R21 remains in progress; movement/ECB, broader input/RNG, observer and reset coverage remain open. Native fidelity and throughput are not claimed.'],
                next_bounded_step='Build the missing movement/ECB fixture matrix with exact consumed input and collision-surface state for each fixture tick. Preserve the corrected standing two-jolt and direct first-jolt-hit cases; retain broader input, RNG draw-order, observer and reset gates.',evidence_sha256=evidence)
    prior()
    with args.output.open('x') as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(dict(status=result['status'],counts=counts(runs[0][0]),hit=values[0]['hits'][0],controls=checked),indent=2))


if __name__=='__main__':main()
