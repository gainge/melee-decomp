#!/usr/bin/env python3
"""Preserve the unchanged route candidate's observed failure without calling it a clear."""
import argparse,json
from pathlib import Path
from audit_gdb_inputs import BASE,digest,require
from audit_route_extent_v1 import audit

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);a=p.parse_args();require(not a.output.exists(),'Preserve prior reports')
    root=BASE/'local/gdb-r21/route-extent-01';r,s=audit(root)
    out={'schema_version':1,'status':'bounded_candidate_natural_failure_export_observed','trial':root.name,'metadata':{k:v for k,v in r.items() if k not in ('samples','damage_points','boundary_points','terminal_points','terminal_samples','export_points')},'audit':s,'evidence_sha256':{},
        'command_windows':'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\\Users\\gaing\\Documents\\GitHub\\melee-decomp\\research\\target-test\\scripts\\run_gdb_route_extent_v1.ps1" -Trial route-extent-01 -Connected -FixedRTC -CPUCore 1 -MovieName pichu-route-candidate-v1.dtm -Count 500 -PauseMs 0 -MaxSeconds 600 -StopWaitSeconds 120',
        'user_observation':{'source':'User visual observation during this trial','report':'The route should break static lower-left T2 and rising-platform T3 with forward air. T2 appeared missed and T3 broke; later state was misaligned. T numbers mean intended route break order, not stage slots.','status':'Target identities and point of misalignment require added geometry evidence.'},
        'limits':['This is one extended trial, not a fresh-repeat qualification of the full276-tick extent. First150 matches the accepted repeated corpus.',
                  'Two count decrements do not identify intended T1/T2/T3. Target geometry was not retained in this version.',
                  'The candidate remains unchanged and failed with8 targets; outcome4 and score152 are natural-failure evidence, not success.',
                  'The measured poll-mapping gap explains the earlier input prediction failure but has not yet been shown to cause the missed target.',
                  'No guest state writes, system firewall changes or prompt interactions. Stable host checks have documented external cache and listener limitations.']}
    for f in [*root.glob('*.json'),*root.glob('*.jsonl'),*root.glob('*.dtm'),*root.glob('executed-*.ps1'),*root.joinpath('initial-config').glob('*')]:
        if f.is_file():out['evidence_sha256'][str(f.relative_to(BASE))]=digest(f)
    for rel in ['scripts/run_gdb_route_extent_v1.ps1','scripts/audit_route_extent_v1.py','scripts/build_route_extent_report_v1.py','experiments/route-extent-contract-v1.json','experiments/poll-marker-validation-v1.json','experiments/first-target-validation-v1.json']:
        out['evidence_sha256'][rel]=digest(BASE/rel)
    out['source_sha256']=json.loads((BASE/'experiments/route-extent-contract-v1.json').read_text())['source_sha256']
    a.output.write_text(json.dumps(out,indent=2)+'\n');print('Preserved natural failure276/outcome277/export152; no full-clear claim:',a.output)
if __name__=='__main__':main()
