#!/usr/bin/env python3
"""Preserve original vs timing-adjusted geometry and the user's target-order context."""
import argparse,json,struct
from pathlib import Path
from audit_gdb_inputs import BASE,digest,require
from audit_route_geometry_v1 import audit as audit_original
from audit_route_geometry_v2 import audit as audit_adjusted
from audit_transition_probe import first_difference


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);a=p.parse_args();require(not a.output.exists(),'Preserve prior report')
    names=['route-geometry-01','route-aligned-01'];runs=[audit_original(BASE/'local/gdb-r21'/names[0]),audit_adjusted(BASE/'local/gdb-r21'/names[1])]
    restored=any(h['slot']==202 for h in runs[1][1]['hits'])
    out={'schema_version':1,'status':'bounded_route_geometry_timing_comparison','runs':{},'evidence_sha256':{},'target_labels':{'meaning':'User intended route break order; stage slots independently mapped by live target joint pointers','T1':{'slot':199,'position':[40,-62,0]},'T2':{'slot':202,'position':[-45,-55,0],'motion':'static'},'T3':{'slot':208,'x':-80,'motion':'rising-platform target; retain measured y per tick'}},
        'timing_intervention':{'removed_zero_based_movie_poll':3945,'reason':'Measured107→108 one-poll stride; compare actual raw commands, not assumed future ratio','static_target_broken_in_adjusted_trial':restored,'input_contract_first_difference':runs[1][1]['input_prediction_first_difference']},
        'user_observation':'In failed playback, forward air missed static T2 but broke moving T3; later state was misaligned. Target labels are intended route order.',
        'dtm_reference':{'url':'https://tasvideos.org/EmulatorResources/Dolphin/DTM','accessed_date':'2026-09-12','crosscheck':'8-byte GC record; button/connection/origin flags, trigger bytes2–3, main axes4–5, C-stick6–7 match pinned Core_Movie.h. Format description is not a one-record-per-Melee-tick contract.'},
        'limitations':['Original geometry shares every retained sample with failed route through180. Adjusted stimulus requires its own repeat and longer validation before adoption.',
                       'Completed hitbox/hurtbox snapshots and callback objects are raw evidence. No full swept-collision or hitlag model is qualified.',
                       'Static-target restoration, if observed, supports the local timing hypothesis; it is not by itself a successful complete route or proof of all starting-state assumptions.',
                       'Full successful completion/result export and wider R21 observer/state gates remain open. No guest memory/register writes or system firewall changes; prior accepted fixtures unchanged.']}
    for name,(r,s) in zip(names,runs):
        root=BASE/'local/gdb-r21'/name;version=1 if name==names[0] else 2;movie='pichu-route-candidate-v1.dtm' if version==1 else 'pichu-route-aligned-v1.dtm'
        out['runs'][name]={'metadata':{k:v for k,v in r.items() if k not in ('samples','geometry_points','damage_geometry','damage_points','boundary_points')},'audit':s,
            'command_windows':f'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\\Users\\gaing\\Documents\\GitHub\\melee-decomp\\research\\target-test\\scripts\\run_gdb_route_geometry_v{version}.ps1" -Trial {name} -Connected -FixedRTC -CPUCore 1 -MovieName {movie} -Count 180 -PauseMs 0 -MaxSeconds 600 -StopWaitSeconds 120'}
        for f in [*root.glob('*.json'),*root.glob('*.jsonl'),*root.glob('*.dtm'),*root.glob('executed-*.ps1'),*root.joinpath('initial-config').glob('*')]:
            if f.is_file():out['evidence_sha256'][str(f.relative_to(BASE))]=digest(f)
    files=['scripts/'+n for n in ['run_gdb_route_geometry_v1.ps1','run_gdb_route_geometry_v2.ps1','audit_route_geometry_v1.py','audit_route_geometry_v2.py','make_route_alignment_v1.py','test_route_geometry_v1.py','build_route_geometry_report_v1.py']]
    files += ['experiments/route-geometry-contract-v1.json','experiments/route-extent-validation-v1.json','experiments/poll-marker-validation-v1.json','local/gdb-r21/pichu-route-aligned-v1.dtm','local/gdb-r21/pichu-route-aligned-v1.json','local/dolphin-state-sources-v1/Core_Movie.h','local/dolphin-state-sources-v1/Core_Movie.cpp']
    for rel in files:out['evidence_sha256'][rel]=digest(BASE/rel)
    out['source_sha256']=json.loads((BASE/'experiments/route-geometry-contract-v1.json').read_text())['source_sha256']
    out['alignment_command_wsl']='.venv/bin/python -B research/target-test/scripts/make_route_alignment_v1.py --base research/target-test/local/gdb-r21/pichu-route-candidate-v1.dtm --output research/target-test/local/gdb-r21/pichu-route-aligned-v1.dtm'
    a.output.write_text(json.dumps(out,indent=2)+'\n');print('Preserved geometry comparison; static target restored:',restored,'input mismatch:',out['timing_intervention']['input_contract_first_difference'])
if __name__=='__main__':main()
