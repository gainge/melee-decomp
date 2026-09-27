#!/usr/bin/env python3
"""Accept both corrected ground movement variants only with independent and delayed controls."""
import argparse
import json
from pathlib import Path
from audit_gdb_inputs import BASE,digest,require
from audit_ground_movement_v2 import audit,SHARED
from audit_phase_items_v1 import exact
from audit_terminal_v1 import pairs
from ground_movement_model_v1 import view,number
from ground_movement_controls_v1 import controls
from make_ground_movement_movie_v2 import build
from project_reference_v1 import pinned_source
import hashlib


def prior():
    path=BASE/'experiments/reference-traces-v21.json';index=json.loads(path.read_text());count=0
    evidence={str(path.relative_to(BASE)):digest(path)}
    for e in index['reports']:
        p=BASE/e['path'];require(digest(p)==e['sha256'],'Prior ground report changed: '+e['path']);evidence[e['path']]=e['sha256']
        for rel,sha in json.loads(p.read_text()).get('evidence_sha256',{}).items():
            require(digest(BASE/rel)==sha,'Prior ground evidence changed: '+rel);count+=1
    require(count==index['evidence_map_entries_verified'],'Prior ground evidence count')
    return evidence,dict(reports=len(index['reports']),overlapping_evidence_entries=count)


def archive(name,raw,control,evidence):
    folder=BASE/'local/dolphin-launcher'/name;trial=BASE/'local/gdb-r21'/name
    request=json.loads((folder/'request.json').read_text(encoding='utf-8-sig'));completion=json.loads((folder/'completion.json').read_text(encoding='utf-8-sig'))
    expected=dict(Trial=name,Count=160,Connected=True,FixedRTC=True,CPUCore=1,AdvanceMode='Continue',StopWaitSeconds=120,
        PauseMs=raw['pause_ms'],MovieName='pichu-ground-movement-'+raw['movement_variant']+'-v2.dtm',
        Observation=raw['observation'],RepeatControl=control,MaxSeconds=raw['max_navigation_seconds'])
    require(request['probe']=='ground-movement-v2' and request['parameters']==expected and request['runner_sha256']==raw['script_sha256'],'Ground launcher parameters/identity')
    require(completion['exit_code']==0 and completion['error'] is None and raw['runtime_closed'],'Ground launcher/runtime did not close')
    for file,key in [('r21-launch.ps1','launcher_sha256'),('r21_launcher_support.ps1','support_sha256'),('r21-launch-probes.json','registry_sha256'),('selected-runner.ps1','runner_sha256')]:require(digest(folder/file)==request[key],'Ground launcher archive changed')
    for p in [*folder.iterdir(),*trial.glob('*.json'),*trial.glob('*.jsonl'),*trial.glob('*.dtm'),*trial.glob('executed-*.ps1'),*trial.joinpath('initial-config').glob('*'),trial/'User/Config/Dolphin.ini',trial/'User/Config/Logger.ini',trial/'User/Logs/dolphin.log']:
        if p.is_file():evidence[str(p.relative_to(BASE))]=digest(p)
    return dict(request=request,completion=completion)


def speed_evidence(variants):
    walks={}
    for variant,data in variants.items():
        values=data['projection']['states'];walks[variant]={}
        for case in data['projection']['cases']:
            if case['kind']!='walk':continue
            selected=[values[t-1]['fighter'] for t in case['walking_ticks']]
            require(all(f['action']==15 for f in selected),'Ground WalkSlow action scope changed')
            walks[variant][case['direction']]=selected
        require(set(walks[variant])=={-1,1},'Ground speed comparison direction coverage')
    comparisons=[]
    for direction in (-1,1):
        slow=walks['slow'][direction];fast=walks['fast'][direction];n=min(len(slow),len(fast))
        for a,b in zip(slow,fast):
            require(a['attributes']==b['attributes'],'Ground compared walking attributes differ')
            require(abs(number(b['ground_velocity']))>abs(number(a['ground_velocity'])),'Larger walking input did not produce larger matched-step speed')
        comparisons.append(dict(direction=direction,matched_walking_steps=n,
            slow_velocity_bits=[f['ground_velocity'] for f in slow[:n]],
            fast_velocity_bits=[f['ground_velocity'] for f in fast[:n]]))
    return dict(action=15,name='WalkSlow',comparisons=comparisons,
        scope='Compare ground-speed magnitude at matching walking-step ordinals after the completed turns, with identical captured attributes. Both stick magnitudes remain WalkSlow; WalkMiddle16 and WalkFast17 are not exercised.')


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--slow',nargs=3,required=True);p.add_argument('--fast',nargs=3,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    require(not a.output.exists(),'Preserve ground reports');require(len(set(a.slow+a.fast))==6,'Ground variants require six distinct runs')
    evidence,old=prior();variants={}
    for variant,names in [('slow',a.slow),('fast',a.fast)]:
        root=BASE/'local/gdb-r21';control_name,trace0,trace100=names
        results=[audit(root/control_name),audit(root/trace0,root/control_name),audit(root/trace100,root/control_name)]
        require([(r['observation'],r['pause_ms']) for r,s in results]==[('Control',0),('Trace',0),('Trace',100)],'Ground comparison arms differ')
        require(all(r['movement_variant']==variant for r,s in results) and len({r['user_directory'] for r,s in results})==3,'Ground variant or isolation differs')
        events=[json.loads((root/name/'rsp-events.json').read_text()) for name in names]
        exact(pairs(events[1]),pairs(events[2]),'Ground complete delayed packets differ: '+variant)
        for key in (*SHARED,'movement_points'):exact(results[1][0][key],results[2][0][key],'Ground complete delayed retained fields differ: '+variant+' '+key)
        values=[view(raw,summary['coverage']['cases']) for raw,summary in results[1:]]
        exact(values[0],values[1],'Ground delayed movement values differ: '+variant)
        _,recipe=build((BASE/'local/gdb-r21/pichu-calibration-v3.dtm').read_bytes(),variant)
        checked=controls(results[1][0],events[1],recipe)
        launches={name:archive(name,raw,'' if raw['observation']=='Control' else control_name,evidence) for name,(raw,s) in zip(names,results)}
        variants[variant]=dict(runs={name:s for name,(raw,s) in zip(names,results)},launches=launches,projection=values[0],controls=checked,
            first_shared_control_difference=None,first_delayed_packet_difference=None,first_delayed_field_difference=None,first_delayed_value_difference=None)
    diag=BASE/'experiments/ground-movement-initial-diagnostic-v1.json';diagnostic=json.loads(diag.read_text())
    require(diagnostic['status']=='initial_ground_fixture_action_coverage_rejection_preserved','Ground initial diagnostic changed')
    for rel,sha in diagnostic['evidence_sha256'].items():require(digest(BASE/rel)==sha,'Ground initial rejection evidence changed: '+rel)
    evidence[str(diag.relative_to(BASE))]=digest(diag)
    for pattern in ('*ground_movement*.py','run_gdb_ground_movement_v*.ps1'):
        for path in (BASE/'scripts').glob(pattern):evidence[str(path.relative_to(BASE))]=digest(path)
    sources=['src/melee/ft/ftwalkcommon.c','src/melee/ft/types.h','src/melee/ft/kinds/ftCommon/types.h',
        'src/melee/ft/kinds/ftCommon/ftCo_Turn.c','src/melee/ft/kinds/ftCommon/ftCo_Wait.c','src/melee/ft/kinds/ftCommon/ftCo_Walk.c','src/melee/ft/ftmotionstates.c']
    result=dict(schema_version=1,status='bounded_ground_walk_turn_stop_input_ecb_observer_and_delayed_repeats_pass',prior_corpus_verified=old,
        variants=variants,walking_speed_comparison=speed_evidence(variants),initial_fixture_rejection=diagnostic,pinned_source_sha256={s:hashlib.sha256(pinned_source(s)).hexdigest() for s in sources},
        limits=variants['slow']['projection']['limits']+['Both tested stick magnitudes select WalkSlow15. WalkMiddle16 and WalkFast17 remain unqualified.'],
        next_bounded_step='Qualify remaining movement cases: WalkMiddle/WalkFast, Run/RunBrake and an eligible live platform Pass setup, then broader input/history, RNG draw ordering and observer/reset coverage. Preserve the movement and two-jolt fixtures and the rejected short-turn setup; R21 remains in progress.',evidence_sha256=evidence)
    prior()
    with a.output.open('x') as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(dict(status=result['status'],variants={v:dict(cases=[{k:c[k] for k in ('label','start','end','kind')} for c in r['projection']['cases']],controls=r['controls']) for v,r in variants.items()}),indent=2))


if __name__=='__main__':main()
