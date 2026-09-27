#!/usr/bin/env python3
"""Bound ground movement inputs/read packets and recover an independent Control."""
import argparse
import difflib
import json
from itertools import groupby
from audit_gdb_inputs import BASE,digest,require
from audit_stable_host_v1 import audit_host
from audit_null_audio_v1 import validate_audio_log
from audit_terminal_v1 import pairs
from audit_item_lifetimes_v1 import strip_ranges,shifted
from audit_movement_route_v1 import point
from audit_phase_items_v1 import exact
from pause_paired_v1 import paired_rows
from conditioning_model_v1 import model as hsd_model,signature
from audit_transition_probe import transitions
from make_ground_movement_movie_v1 import build,COUNT
from ground_movement_model_v1 import input_actions

SHARED=('samples','boundary_points','transport_points','conversion_points')


def runner_delta():
    parent=BASE/'scripts/run_gdb_fighter_input_v1.ps1';runner=BASE/'scripts/run_gdb_ground_movement_v1.ps1'
    r=json.loads((BASE/'experiments/fighter-input-validation-v1.json').read_text())
    require(digest(parent)==r['evidence_sha256'][str(parent.relative_to(BASE))],'Ground parent changed')
    a=parent.read_text().splitlines();b=runner.read_text().splitlines()
    changes=[x for x in difflib.SequenceMatcher(None,a,b,autojunk=False).get_opcodes() if x[0]!='equal']
    require([(t,i,j) for t,i,j,k,l in changes]==[('replace',0,1),('replace',95,96),('replace',101,102),('insert',199,199),('replace',222,226),('replace',231,232),('replace',323,348),('insert',366,366)],'Ground runner source delta differs')
    expected=a[0].replace("'fighter-input-01'","'ground-movement-01'").replace('[ValidateSet(180)][int]$Count = 180','[ValidateSet(160)][int]$Count = 160').replace("'pichu-fighter-input-v1.dtm'","'pichu-ground-movement-v1.dtm'")
    require(b[0]==expected,'Ground runner parameters differ')
    movement=BASE/'scripts/run_gdb_movement_route_v1.ps1';accepted=json.loads((BASE/'experiments/movement-route-validation-v1.json').read_text())
    require(digest(movement)==accepted['evidence_sha256'][str(movement.relative_to(BASE))],'Ground movement reader parent changed')
    source=movement.read_text();func=source[source.index('function Capture-Movement'):source.index('function Capture-JointBindings')]
    require(func in runner.read_text(),'Ground movement reader differs from executed route reader')
    return dict(parent_sha256=digest(parent),runner_sha256=digest(runner),movement_parent_sha256=digest(movement),changes=changes,
        scope='Parent gameplay/queue/startup/cleanup functions unchanged; new fixture parameters/identity, copied movement reader, Control binding and replacement of the conversion observer only.')


def coverage(rows,recipe):
    require(len(rows)==COUNT and [r['scene_after'] for r in rows]==list(range(1,COUNT+1)),'Ground tick coverage')
    runs=[]
    for value,group in groupby(enumerate(rows[84:],85),lambda x:x[1]['raw'][:22]):
        members=list(group);runs.append(dict(raw=value,start=members[0][0],end=members[-1][0]))
    expected=[signature(c) for c in recipe['cases']]
    require([r['raw'] for r in runs]==expected,'Ground consumed case order/coverage differs')
    for run,case in zip(runs,recipe['cases']):run['label']=case['label']
    return dict(cases=runs,scope='Ordered observed runs identify these alternating cases; durations come from captured consumption, not a universal movie-poll stride.')


def normalize(raw,events):
    stream=pairs(events);points=raw['movement_points'];trace=raw['observation']=='Trace'
    require(len(points)==(COUNT if trace else 0),'Ground movement point count')
    require(len(raw['samples'])==len(raw['boundary_points'])==COUNT,'Ground paired boundary count')
    added=[];boundaries=[]
    for tick,b in enumerate(raw['boundary_points'],1):
        require(set(b)=={'tick','stock_stats','stage_flags','event_range'},'Ground boundary inventory')
        lo,hi=b['event_range']
        require(lo%2==hi%2==0 and hi-lo==4 and b['tick']==tick and stream[lo//2:hi//2]==[('m80453108,8',b['stock_stats']),('m8049e74c,4',b['stage_flags'])],'Ground boundary packet association')
        require(bytes.fromhex(b['stock_stats'])[6]>0 and int(b['stage_flags'],16)&32==0,'Ground stock/completion boundary')
        boundaries.append(b['event_range'])
        if trace:
            p=points[tick-1];point(p,raw['samples'][tick-1],b,stream);added.append(p['event_range'])
    ranges=sorted(added+boundaries)
    require(all(a[1]<=b[0] for a,b in zip(ranges,ranges[1:])),'Ground observer ranges overlap')
    paired_rows(raw,pairs(strip_ranges(events,ranges)))
    return strip_ranges(events,added),shifted({k:raw[k] for k in SHARED},added),dict(
        ticks=COUNT,added_pairs=sum((hi-lo)//2 for lo,hi in added),
        ecb_joint_reads=sum(len(p['ecb_joints']) for p in points),
        stage_joint_reads=sum(len(p['stage_joints']) for p in points))


def audit(path,control_path=None):
    raw=json.loads((path/'result.json').read_text());events=json.loads((path/'rsp-events.json').read_text())
    require(raw['status']=='pichu_paired_input_capture_pass' and raw['runner_version']=='ground-movement-v1' and raw['tick_budget']==COUNT,'Incomplete ground fixture')
    require(raw['observation'] in ('Control','Trace') and not raw['transport_points'] and not raw['conversion_points'],'Ground observer inventory')
    require(raw['fixed_rtc'] and raw['connected_requested'] and raw['cpu_core']==1 and raw['cpu_thread'] is False and raw['advance_mode']=='Continue','Ground settings')
    require(digest(path/'executed-runner.ps1')==raw['script_sha256']==digest(BASE/'scripts/run_gdb_ground_movement_v1.ps1'),'Ground executed runner differs')
    old=json.loads((BASE/'local/gdb-r21/fighter-input-01/result.json').read_text())
    require(set(raw)==set(old)-{'fighter_input_recipe_sha256'}|{'ground_movement_recipe_sha256','movement_points'},'Ground root field inventory')
    host=audit_host(path,raw);validate_audio_log((path/'User/Logs/dolphin.log').read_text())
    data,recipe=build((BASE/'local/gdb-r21/pichu-calibration-v3.dtm').read_bytes())
    require((path/'input.dtm').read_bytes()==data and digest(path/'input.dtm')==raw['movie_sha256'],'Ground movie differs')
    require(json.loads((path/'ground-movement-recipe.json').read_text())==recipe and digest(path/'ground-movement-recipe.json')==raw['ground_movement_recipe_sha256'],'Ground recipe differs')
    neutral_path=BASE/'local/gdb-r21/null-audio-01';neutral=json.loads((neutral_path/'result.json').read_text());report=json.loads((BASE/'experiments/null-audio-validation-v1.json').read_text())
    require(digest(neutral_path/'result.json')==raw['neutral_control_sha256']==report['evidence_sha256']['local/gdb-r21/null-audio-01/result.json'],'Ground neutral control changed')
    exact(raw['samples'][:84],neutral['samples'][:84],'Ground neutral prefix differs')
    for name in ('Dolphin.ini','GCPadNew.ini','Logger.ini'):
        exact((path/'initial-config'/name).read_text().replace(path.name,'TRIAL'),(neutral_path/'initial-config'/name).read_text().replace(neutral_path.name,'TRIAL'),'Ground initial settings differ')
    shared,fields,observer=normalize(raw,events)
    found=transitions(raw['samples'])
    require(found['first_hud_tick']==raw['first_hud_tick'] and found['first_timer_tick']==raw['first_timer_tick'],'Ground clocks differ')
    for row in raw['samples']:
        require(row['gameplay']['targets']=='000a000a','Unexpected ground fixture target break')
    summary=dict(status='ground_fixture_packet_input_control_audit_pass',host=host,runner_delta=runner_delta(),
                 coverage=coverage(raw['samples'],recipe),hsd=hsd_model(raw['samples']),transitions=found,observer=observer)
    summary['actions']=input_actions(raw,summary['coverage']['cases'])
    if raw['observation']=='Trace':
        require(control_path is not None,'Ground Trace requires Control')
        control=json.loads((control_path/'result.json').read_text())
        require(control['observation']=='Control' and control['runner_version']==raw['runner_version'] and control['status']==raw['status'] and raw['repeat_control_sha256']==digest(control_path/'result.json'),'Ground independent Control identity')
        exact(pairs(shared),pairs(json.loads((control_path/'rsp-events.json').read_text())),'Ground complete Control stream differs')
        exact(fields,{k:control[k] for k in SHARED},'Ground complete Control fields differ')
    else:require(raw['repeat_control_sha256'] is None,'Ground Control unexpectedly references another run')
    return raw,summary


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('trial');p.add_argument('--control');a=p.parse_args()
    _,s=audit(BASE/'local/gdb-r21'/a.trial,BASE/'local/gdb-r21'/a.control if a.control else None);print(json.dumps(s,indent=2))
