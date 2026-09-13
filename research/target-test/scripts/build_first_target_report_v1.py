#!/usr/bin/env python3
"""Preserve first-hit repeats and the rejected linear route-timing prediction."""
import argparse
import json
from pathlib import Path
from audit_gdb_inputs import BASE,digest,require
from audit_first_target_v1 import audit
from audit_transition_probe import first_difference


def retained(r):return {'samples':r['samples'],'damage_points':[{k:v for k,v in x.items() if k!='event_range'} for x in r['damage_points']]}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);a=p.parse_args();require(not a.output.exists(),'Preserve accepted report')
    names=['first-target-01','first-target-02'];runs=[audit(BASE/'local/gdb-r21'/n) for n in names]
    diff=first_difference(retained(runs[0][0]),retained(runs[1][0]));require(diff is None,'First-hit repeat divergence: '+str(diff))
    require([r['pause_ms'] for r,s in runs]==[0,100] and runs[0][0]['user_directory']!=runs[1][0]['user_directory'],'Fresh0/100ms arms required')
    report={'schema_version':1,'status':'bounded_first_target_repeat_pass_with_rejected_linear_entry_timing','runs':{},'evidence_sha256':{},'accepted_evidence_preservation':{},
        'repeat_first_difference':diff,'retained_sample_and_damage_fields_excluded':[],
        'candidate_timing':{'status':'rejected_prediction','first_difference':runs[0][1]['candidate_entry_prediction_first_difference'],
            'predicted_first_different_tick':126,'expected_command_entry_one_based':42,'expected_raw_axes':[0,-80,0,0],'actual_raw_axes':[0,0,0,0],
            'observed_down_tick':127,'scope':'A new DTM stimulus with measured consumed input, not faithful transplantation of the supplied Lua replay. Stop expansion at this discrepancy; do not shift or rewrite the accepted source/movie to hide it.'},
        'limitations':['Only the first target is observed; remaining9 and outcome0 are not completion.',
            'The supplied route has no starting state or expected result. Its candidate2-polls/entry timing model fails at126.',
            'The observed DTM-derived stimulus repeats through first target150 under0/100ms delays; full-clear, broader observer and snapshot qualification remain open.',
            'Pad conditioning audit is bounded to radius<=80, zero dead-zone subtraction, non-diagonal-tie ADC sectors and zero consumed analog triggers/A/B. General clamp, fighter-axis numerical and hitlag behavior are not qualified.',
            'SDK default analog mode0x300 discards analog A/B; the mode global was not sampled. Captured PAD zeros are audited directly; Dolphin pre-SI A/B values are a different layer.',
            'Stable installation/default configuration/save checks pass; wildcard listener, broad existing Allow rules and external GPU cache metadata remain limitations. No firewall/prompt actions.']}
    for name,(r,s) in zip(names,runs):
        root=BASE/'local/gdb-r21'/name;events=json.loads((root/'rsp-events.json').read_text())
        row=r['samples'][125];starts=[i for i,e in enumerate(events) if e['direction']=='send' and e['body']=='m801a4de8,4'];lo,hi=starts[125],starts[126]
        q='m'+row['selected_address']+',30';index=next(i for i in range(lo,hi) if events[i]['direction']=='send' and events[i]['body']==q)
        report['runs'][name]={'metadata':{k:v for k,v in r.items() if k not in ('samples','damage_points')},'audit':s,
            'minimal_timing_counterexample':{'tick':126,'raw':row['raw'],'raw_request_response_range':[index,index+2],'raw_events':events[index:index+2],'before':row['before'],'finish':row['finish']},
            'command_windows':f'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\\Users\\gaing\\Documents\\GitHub\\melee-decomp\\research\\target-test\\scripts\\run_gdb_first_target_v1.ps1" -Trial {name} -Connected -FixedRTC -CPUCore 1 -MovieName pichu-route-candidate-v1.dtm -Count 180 -PauseMs {r["pause_ms"]} -MaxSeconds 600 -StopWaitSeconds 120'}
        require(s['candidate_entry_prediction_first_difference']==report['candidate_timing']['first_difference'],'Timing discrepancy did not reproduce')
        for f in [*root.glob('*.json'),*root.glob('*.jsonl'),*root.glob('*.dtm'),*root.glob('executed-*.ps1'),*root.joinpath('initial-config').glob('*')]:
            if f.is_file():report['evidence_sha256'][str(f.relative_to(BASE))]=digest(f)
    files=[*(BASE/'scripts'/n for n in ['run_gdb_first_target_v1.ps1','make_pichu_route_v1.py','audit_first_target_v1.py','test_first_target_v1.py','build_first_target_report_v1.py']),
        *(BASE/'local/gdb-r21'/n for n in ['pichu-route-candidate-v1.dtm','pichu-route-candidate-v1.json','pichu-route-source-v1.lua']),BASE/'experiments/first-target-contract-v1.json']
    for f in files:report['evidence_sha256'][str(f.relative_to(BASE))]=digest(f)
    report['source_sha256']={str(f):digest(f) for f in [BASE.parents[1]/'extern/dolphin/src/dolphin/pad/pad.c',BASE.parents[1]/'src/sysdolphin/baselib/controller.c',BASE.parents[1]/'src/sysdolphin/baselib/controller.h']}
    report['movie_command_wsl']='.venv/bin/python -B research/target-test/scripts/make_pichu_route_v1.py --base research/target-test/local/gdb-r21/pichu-calibration-v3.dtm --source "/mnt/c/Users/gaing/Desktop/Gaming/Smash/ssbm-lua-core-and-replay-system/Sys/Scripts/inputfiles/pichubttinputs.lua" --output research/target-test/local/gdb-r21/pichu-route-candidate-v1.dtm'
    index=json.loads((BASE/'experiments/reference-traces.json').read_text())
    for rel in [x['path'] for x in index['reports']]+['experiments/terminal-validation-v1.json']:
        f=BASE/rel;manifest=json.loads(f.read_text())['evidence_sha256'];require(all(digest(BASE/q)==h for q,h in manifest.items()),'Prior evidence changed: '+rel)
        report['accepted_evidence_preservation'][f.name]={'entries_verified':len(manifest),'all_equal':True};report['evidence_sha256'][rel]=digest(f)
    a.output.write_text(json.dumps(report,indent=2)+'\n');print('First hit150 repeats in every retained field; linear route timing discrepancy126 preserved; wrote',a.output)

if __name__=='__main__':main()
