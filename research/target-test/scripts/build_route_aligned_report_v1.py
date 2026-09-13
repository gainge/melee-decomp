#!/usr/bin/env python3
"""Preserve corrected-route validation, exact repeats, and any input counterexample."""
import argparse,json
from pathlib import Path
from audit_gdb_inputs import BASE,digest,require
from audit_route_aligned_v1 import audit
from audit_transition_probe import first_difference


def without_ranges(value):
    if isinstance(value,dict):return {k:without_ranges(v) for k,v in value.items() if k not in ('event_range','row_event_range')}
    if isinstance(value,list):return [without_ranges(v) for v in value]
    return value

def retained(r):
    return {k:without_ranges(r[k]) for k in ('samples','geometry_points','damage_points','damage_geometry','boundary_points','terminal_points','terminal_samples','export_points')}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--trials',nargs='+',required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();require(not a.output.exists(),'Preserve reports')
    runs=[audit(BASE/'local/gdb-r21'/n) for n in a.trials];diffs=[first_difference(retained(runs[0][0]),retained(r)) for r,s in runs[1:]]
    require(all(d is None for d in diffs),'Corrected route repeat differs: '+str(diffs))
    require(len({r['user_directory'] for r,s in runs})==len(runs),'Not fresh isolated repeats')
    out={'schema_version':1,'status':'bounded_corrected_route_validation','runs':{},'evidence_sha256':{},'repeat_differences':diffs,'full_repeat_arms':len(runs),
        'comparison_scope':'Every retained sample, geometry, target event and terminal/export field; only packet event/row range offsets excluded. Host/UTC metadata is separate.',
        'limits':['The adjusted input contract must be measured throughout each retained extent. A new mismatch remains a stopping counterexample.',
                  'A single full route is an observation; two fresh equivalent runs and reduced-observation controls are separate gates.',
                  'Target identity and complete export do not qualify pointer-neutral full simulator state, all collision behavior, cross-build/core parity or throughput.',
                  'No guest memory/register writes, system firewall changes or prompt interaction; previous accepted evidence remains unchanged.']}
    for name,(r,s) in zip(a.trials,runs):
        root=BASE/'local/gdb-r21'/name
        out['runs'][name]={'metadata':{k:v for k,v in r.items() if k not in ('samples','geometry_points','damage_points','damage_geometry','boundary_points','terminal_points','terminal_samples','export_points')},'audit':s,
            'command_windows':f'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\\Users\\gaing\\Documents\\GitHub\\melee-decomp\\research\\target-test\\scripts\\run_gdb_route_aligned_v1.ps1" -Trial {name} -Connected -FixedRTC -CPUCore 1 -MovieName pichu-route-aligned-v1.dtm -Count 500 -PauseMs {r["pause_ms"]} -MaxSeconds 600 -StopWaitSeconds 120'}
        for f in [*root.glob('*.json'),*root.glob('*.jsonl'),*root.glob('*.dtm'),*root.glob('executed-*.ps1'),*root.joinpath('initial-config').glob('*')]:
            if f.is_file():out['evidence_sha256'][str(f.relative_to(BASE))]=digest(f)
    for rel in ['scripts/run_gdb_route_aligned_v1.ps1','scripts/audit_route_aligned_v1.py','scripts/build_route_aligned_report_v1.py','experiments/route-geometry-validation-v1.json','experiments/route-extent-validation-v1.json','experiments/poll-marker-validation-v1.json']:
        out['evidence_sha256'][rel]=digest(BASE/rel)
    out['source_sha256']={}
    for name in ['route-extent-contract-v1.json','route-geometry-contract-v1.json']:
        p=BASE/'experiments'/name;out['evidence_sha256'][str(p.relative_to(BASE))]=digest(p);out['source_sha256'].update(json.loads(p.read_text())['source_sha256'])
    for k,v in out['source_sha256'].items():require(digest(BASE.parents[1]/k)==v,'Source changed')
    a.output.write_text(json.dumps(out,indent=2)+'\n');print('Preserved corrected route validation:',[(n,s['qualification']) for n,(r,s) in zip(a.trials,runs)])
if __name__=='__main__':main()
