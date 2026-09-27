#!/usr/bin/env python3
"""Audit the two turn-duration-corrected ground fixtures without accepting V1."""
import argparse
import difflib
import json
from audit_gdb_inputs import BASE,digest,require
from audit_stable_host_v1 import audit_host
from audit_null_audio_v1 import validate_audio_log
from audit_terminal_v1 import pairs
from audit_phase_items_v1 import exact
from audit_ground_movement_v1 import normalize,coverage,SHARED,runner_delta as old_delta
from conditioning_model_v1 import model as hsd_model
from audit_transition_probe import transitions
from make_ground_movement_movie_v2 import build,COUNT
from ground_movement_model_v1 import input_actions


def runner_delta():
    parent=BASE/'scripts/run_gdb_ground_movement_v1.ps1';runner=BASE/'scripts/run_gdb_ground_movement_v2.ps1'
    diagnostic=json.loads((BASE/'experiments/ground-movement-initial-diagnostic-v1.json').read_text())
    for rel,sha in diagnostic['evidence_sha256'].items():require(digest(BASE/rel)==sha,'Initial ground rejection evidence changed: '+rel)
    a=parent.read_text().splitlines();b=runner.read_text().splitlines()
    changes=[x for x in difflib.SequenceMatcher(None,a,b,autojunk=False).get_opcodes() if x[0]!='equal']
    require([(t,i,j) for t,i,j,k,l in changes]==[('replace',0,1),('replace',95,96),('replace',284,286),('replace',293,294)],'Ground V2 runner delta differs')
    require("[ValidateSet('pichu-ground-movement-slow-v2.dtm','pichu-ground-movement-fast-v2.dtm')]" in b[0] and '[ValidateSet(160)][int]$Count = 160' in b[0],'Ground V2 fixture/horizon parameters')
    return dict(parent=old_delta(),parent_sha256=digest(parent),runner_sha256=digest(runner),changes=changes,
                scope='Only default trial/movie variants, version/variant identity and fixed movie/recipe/control version checks change. Captured work and gameplay logic remain identical.')


def audit(path,control_path=None):
    raw=json.loads((path/'result.json').read_text());events=json.loads((path/'rsp-events.json').read_text())
    require(raw['status']=='pichu_paired_input_capture_pass' and raw['runner_version']=='ground-movement-v2' and raw['tick_budget']==COUNT,'Incomplete ground fixture')
    require(raw['observation'] in ('Control','Trace') and not raw['transport_points'] and not raw['conversion_points'],'Ground observer inventory')
    require(raw['fixed_rtc'] and raw['connected_requested'] and raw['cpu_core']==1 and raw['cpu_thread'] is False and raw['advance_mode']=='Continue','Ground settings')
    require(digest(path/'executed-runner.ps1')==raw['script_sha256']==digest(BASE/'scripts/run_gdb_ground_movement_v2.ps1'),'Ground executed runner differs')
    old=json.loads((BASE/'local/gdb-r21/ground-movement-01/result.json').read_text())
    require(set(raw)==set(old)|{'movement_variant'},'Ground root field inventory')
    host=audit_host(path,raw);validate_audio_log((path/'User/Logs/dolphin.log').read_text())
    require(raw['movement_variant'] in ('slow','fast'),'Unknown ground movement variant')
    data,recipe=build((BASE/'local/gdb-r21/pichu-calibration-v3.dtm').read_bytes(),raw['movement_variant'])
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
