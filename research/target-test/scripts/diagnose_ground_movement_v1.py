#!/usr/bin/env python3
"""Preserve a surviving fixture whose turn durations prevented requested walks."""
import argparse
import json
from pathlib import Path
from itertools import groupby
from audit_gdb_inputs import BASE,digest,require
from audit_ground_movement_v1 import audit,coverage
from ground_movement_model_v1 import input_actions
from make_ground_movement_movie_v1 import build


def diagnose():
    trial=BASE/'local/gdb-r21/ground-movement-01';raw=json.loads((trial/'result.json').read_text())
    try:audit(trial)
    except ValueError as e:require(str(e)=='Missing walking action: turn_walk_left','Unexpected first ground rejection: '+str(e))
    else:raise ValueError('Initial ground fixture unexpectedly accepted')
    _,recipe=build((BASE/'local/gdb-r21/pichu-calibration-v3.dtm').read_bytes())
    cases=coverage(raw['samples'],recipe)['cases'];failures=[]
    for case in cases:
        try:input_actions(raw,[case])
        except ValueError as e:failures.append(dict(case=case,reason=str(e)))
    require([f['case']['label'] for f in failures]==['turn_walk_left','turn_walk_right_faster','turn_walk_left_faster'],'Initial missing-walk inventory changed')
    runs=[]
    for action,group in groupby(raw['samples'][84:],lambda r:int(r['gameplay']['fighter']['action'],16)):
        rows=list(group);runs.append(dict(action=action,start=rows[0]['scene_after'],end=rows[-1]['scene_after']))
    archive=BASE/'local/dolphin-launcher/ground-movement-01'
    completion=json.loads((archive/'completion.json').read_text(encoding='utf-8-sig'))
    require(completion['exit_code']==0 and raw['runtime_closed'],'Initial ground runtime did not close')
    evidence={}
    for p in [*trial.glob('*.json'),*trial.glob('*.jsonl'),*trial.glob('*.dtm'),*trial.glob('executed-*.ps1'),*archive.iterdir(),
              *trial.joinpath('initial-config').glob('*'),trial/'User/Config/Dolphin.ini',trial/'User/Logs/dolphin.log']:
        if p.is_file():evidence[str(p.relative_to(BASE))]=digest(p)
    for name in ('run_gdb_ground_movement_v1.ps1','audit_ground_movement_v1.py','ground_movement_model_v1.py','make_ground_movement_movie_v1.py','test_ground_movement_v1.py','diagnose_ground_movement_v1.py'):
        p=BASE/'scripts'/name;evidence[str(p.relative_to(BASE))]=digest(p)
    return dict(schema_version=1,status='initial_ground_fixture_action_coverage_rejection_preserved',
        runtime_status=raw['status'],ticks=len(raw['samples']),first_rejection=failures[0],failures=failures,action_runs=runs,
        result='Runtime, consumed order, packets, HSD and neutral prefix checks passed before the action-coverage rejection; surviving to160 is not a movement pass.',
        next_step='Preserve all four requested direction/speed walks and their stops in two fixtures. Allow 11 turn ticks plus walking time, keeping each horizon160.',evidence_sha256=evidence)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    require(not a.output.exists(),'Preserve ground diagnostics');r=diagnose()
    with a.output.open('x') as f:json.dump(r,f,indent=2);f.write('\n')
    print(json.dumps(dict(status=r['status'],missing_walk_cases=[f['case']['label'] for f in r['failures']]),indent=2))
