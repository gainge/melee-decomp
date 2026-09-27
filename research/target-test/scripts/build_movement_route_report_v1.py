#!/usr/bin/env python3
"""Accept the route movement companion only after complete observer and repeat checks."""
import argparse
import json
from pathlib import Path
from audit_gdb_inputs import BASE, digest, require
from audit_movement_route_v1 import audit,FIELDS
from audit_phase_items_v1 import exact
from audit_terminal_v1 import pairs
from movement_route_view_v1 import view
from movement_route_controls_v1 import controls


def prior():
    path=BASE/'experiments/reference-traces-v20.json';index=json.loads(path.read_text())
    evidence={str(path.relative_to(BASE)):digest(path)};count=0
    for entry in index['reports']:
        p=BASE/entry['path'];require(digest(p)==entry['sha256'],'Prior movement report changed: '+entry['path']);evidence[entry['path']]=entry['sha256']
        for rel,sha in json.loads(p.read_text()).get('evidence_sha256',{}).items():
            require(digest(BASE/rel)==sha,'Prior movement evidence changed: '+rel);count+=1
    require(count==index['evidence_map_entries_verified'],'Prior movement evidence count differs')
    return evidence,dict(reports=len(index['reports']),overlapping_evidence_entries=count)


def archive(name,raw,evidence):
    launch=BASE/'local/dolphin-launcher'/name;trial=BASE/'local/gdb-r21'/name
    request=json.loads((launch/'request.json').read_text(encoding='utf-8-sig'))
    completion=json.loads((launch/'completion.json').read_text(encoding='utf-8-sig'))
    expected=dict(Trial=name,Count=500,Connected=True,FixedRTC=True,CPUCore=1,
        AdvanceMode='Continue',PauseMs=raw['pause_ms'],MovieName='pichu-route-aligned-v1.dtm',
        MaxSeconds=raw['max_navigation_seconds'],StopWaitSeconds=120)
    require(request['probe']=='movement-route-v1' and request['runner_sha256']==raw['script_sha256'] and request['parameters']==expected,'Movement launcher parameters/identity')
    require(completion['exit_code']==0 and completion['error'] is None and raw['runtime_closed'],'Movement launcher/runtime did not close successfully')
    for file,key in [('r21-launch.ps1','launcher_sha256'),('r21_launcher_support.ps1','support_sha256'),('r21-launch-probes.json','registry_sha256'),('selected-runner.ps1','runner_sha256')]:
        require(digest(launch/file)==request[key],'Movement launcher archive changed: '+file)
    for p in [*launch.iterdir(),*trial.glob('*.json'),*trial.glob('*.jsonl'),*trial.glob('*.dtm'),
              *trial.glob('executed-*.ps1'),*trial.joinpath('initial-config').glob('*'),
              trial/'User/Config/Dolphin.ini',trial/'User/Config/Logger.ini',trial/'User/Logs/dolphin.log']:
        if p.is_file():evidence[str(p.relative_to(BASE))]=digest(p)
    return dict(request=request,completion=completion)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--trials',nargs=2,required=True);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();require(not args.output.exists(),'Preserve movement reports')
    evidence,old=prior();root=BASE/'local/gdb-r21'
    runs=[audit(root/name) for name in args.trials]
    require([r['pause_ms'] for r,s in runs]==[0,100] and len({r['user_directory'] for r,s in runs})==2,'Movement fresh repeat arms differ')
    events=[json.loads((root/name/'rsp-events.json').read_text()) for name in args.trials]
    exact(pairs(events[0]),pairs(events[1]),'Complete movement repeat packets differ')
    for key in (*FIELDS,'movement_points'):exact(runs[0][0][key],runs[1][0][key],'Movement retained repeat fields differ: '+key)
    values=[view(raw) for raw,s in runs];exact(values[0],values[1],'Movement value repeat differs')
    checked=controls(runs[0][0],events[0])
    launches={name:archive(name,raw,evidence) for name,(raw,s) in zip(args.trials,runs)}
    for name in ('movement-fixture-inventory-v1.json','movement-platform-preparation-v1.json'):
        preparation=BASE/'experiments'/name;inv=json.loads(preparation.read_text())
        for rel,sha in inv['evidence_sha256'].items():require(digest(BASE/rel)==sha,'Movement preparation changed: '+rel)
        evidence[str(preparation.relative_to(BASE))]=digest(preparation)
    for name in ('run_gdb_movement_route_v1.ps1','audit_movement_route_v1.py',
                 'movement_route_view_v1.py','movement_route_controls_v1.py',
                 'movement_jump_binary_v1.py','test_movement_route_v1.py',
                 'build_movement_route_report_v1.py','build_movement_inventory_v1.py',
                 'build_movement_platform_inventory_v1.py'):
        p=BASE/'scripts'/name;evidence[str(p.relative_to(BASE))]=digest(p)
    result=dict(schema_version=1,status='bounded_route_movement_ecb_and_jump_classes_observer_and_delayed_repeat_pass',
        prior_corpus_verified=old,runs={name:summary for name,(raw,summary) in zip(args.trials,runs)},
        launches=launches,projection=values[0],controls=checked,first_full_rsp_difference=None,
        first_retained_field_difference=None,first_value_difference=None,
        remaining=values[0]['limits'],next_bounded_step='Add changed-input movement fixtures for walking, acceleration into Run, grounded stop and platform Pass. Verify exact consumed input and per-tick movement/ECB/surface progression with independent observer control and fresh delayed repeats. Retain remaining input, RNG, observer and reset gates.',
        evidence_sha256=evidence)
    prior()
    with args.output.open('x') as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(dict(status=result['status'],runs=result['runs'],jumps=values[0]['jumps'],controls=checked),indent=2))


if __name__=='__main__':main()
