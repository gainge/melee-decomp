#!/usr/bin/env python3
"""Preserve successful-route observation control and its full-trace comparison."""
import argparse,json
from pathlib import Path
from audit_gdb_inputs import BASE,digest,require
from audit_route_endpoint_v1 import audit


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--trial',required=True);p.add_argument('--output',required=True,type=Path);a=p.parse_args();require(not a.output.exists(),'Preserve reports')
    root=BASE/'local/gdb-r21'/a.trial;r,s=audit(root)
    prior=BASE/'experiments/route-aligned-validation-v1.json';full=json.loads(prior.read_text());require(full['full_repeat_arms']==2 and full['repeat_differences']==[None],'Full repeat not accepted')
    for rel,h in full['evidence_sha256'].items():require(digest(BASE/rel)==h,'Full-route evidence changed')
    out={'schema_version':1,'status':'bounded_successful_route_export_observer_control_pass','trial':a.trial,'metadata':{k:v for k,v in r.items() if k not in ('samples','terminal_samples','terminal_points','export_points')},'audit':s,'evidence_sha256':{},
         'command_windows':'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\\Users\\gaing\\Documents\\GitHub\\melee-decomp\\research\\target-test\\scripts\\run_gdb_route_endpoint_v1.ps1" -Trial '+a.trial+' -Observation Endpoint -Connected -FixedRTC -CPUCore 1 -MovieName pichu-route-aligned-v1.dtm -Count 0 -PauseMs 0 -MaxSeconds 600 -StopWaitSeconds 120',
         'comparison_scope':'Every retained VS-exit and export field, including two complete 8840-byte result objects, controller layers, RNG, pointers and padding; only raw packet offsets excluded.',
         'limits':['No debugger stops or reads between course setup and VS exit; common navigation/endpoint observation remains. This is not full uninstrumented equivalence.',
                   'One pinned Pichu/CPUCore1/movie route. No cross-core/build parity, pointer-neutral full simulator state, arbitrary collision fidelity or throughput qualification.',
                   'Stable install/save/default configuration checks pass; wildcard listener, existing Public Allow rules and GPU cache metadata remain limitations. Prompts untouched and no firewall changes.']}
    for f in [*root.glob('*.json'),*root.glob('*.jsonl'),*root.glob('*.dtm'),*root.glob('executed-*.ps1'),*root.joinpath('initial-config').glob('*')]:
        if f.is_file():out['evidence_sha256'][str(f.relative_to(BASE))]=digest(f)
    for rel in ['scripts/run_gdb_route_endpoint_v1.ps1','scripts/audit_route_endpoint_v1.py','scripts/build_route_endpoint_report_v1.py','experiments/route-aligned-validation-v1.json','experiments/terminal-contract-v1.json']:
        out['evidence_sha256'][rel]=digest(BASE/rel)
    a.output.write_text(json.dumps(out,indent=2)+'\n');print('Preserved successful route endpoint control:',a.output)
if __name__=='__main__':main()
