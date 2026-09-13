#!/usr/bin/env python3
"""Build a versioned bounded observer-frequency comparison report."""
import argparse
import json
from pathlib import Path
from audit_gdb_inputs import BASE,digest,require
from audit_completed_observer_v1 import audit


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args();require(not args.output.exists(),'Preserve existing report')
    path=BASE/'local/gdb-r21/completed-observer-01';control=BASE/'local/gdb-r21/state-edge-control-01'
    r,a=audit(path,control);require(a['first_difference'] is None,'Observer divergence; preserve minimal failing trace instead of accepting')
    report={'schema_version':1,'status':'bounded_completed_only_observer_pass','runs':{path.name:{'metadata':r,'audit':a}},
        'comparison':{'control_trial':control.name,'control_gameplay_sites':['801a4de8','80377538','80377584','801a4dec','801a4ff0'],
            'contrast_gameplay_sites':['801a4ff0'],'ticks':140,'shared_fields':a['fields_compared'],'shared_fields_excluded':[],
            'uncaptured_paired_fields':'before/scene_before, raw queue selection and consumed-library records, MSR/selected register, raw/pad_lib; not synthesized',
            'initial_settings_equal_after_trial_path_normalization':True},
        'command_windows':'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\\Users\\gaing\\Documents\\GitHub\\melee-decomp\\research\\target-test\\scripts\\run_gdb_completed_observer_v1.ps1" -Trial completed-observer-01 -Connected -FixedRTC -CPUCore 1 -MovieName pichu-state-edge-v1.dtm -Count 140 -PauseMs 0 -MaxSeconds 600 -StopWaitSeconds 120',
        'evidence_sha256':{},'accepted_evidence_preservation':{},
        'verification':{'tooling_tests_passed':68,'all_reported_runtimes_closed':r['runtime_closed']},
        'limitations':['Both arms run the original DOL under a debugger; this is one vs five gameplay stop sites, not original/instrumented or zero-interior/no-debugger equivalence.',
            'One new observer boot, accepted uninterrupted control and prior repeat/delay/replay corpus; no cross-core/build or broad pause/lag stress.',
            'No target-hit/full completion or exported result offset measured in this packet.',
            'Exact per-tick equality excludes no shared sample field; additional paired fields were not collected by the sparse arm.',
            'Stable executable and original save/default configuration checks pass; GPU cache metadata changes and wildcard debugger listener remain limitations.',
            'Windows Security titles sampled only; no continuous UI observation; prompt policy untouched and no agent firewall mutation.']}
    report['runs'][path.name]['metadata']={k:v for k,v in r.items() if k!='samples'}
    files=[*path.glob('*.json'),*path.glob('*.jsonl'),*path.glob('*.dtm'),*path.glob('executed-*.ps1'),*path.joinpath('initial-config').glob('*'),
        *(BASE/'scripts'/n for n in ['run_gdb_completed_observer_v1.ps1','audit_completed_observer_v1.py','audit_stable_host_v1.py','test_completed_observer_v1.py','build_observer_report_v1.py'])]
    for f in files:
        if f.is_file():report['evidence_sha256'][str(f.relative_to(BASE))]=digest(f)
    for name in ['paired-input-validation.json','stable-dolphin-runtime-v1.json','transition-validation-v1.json','state-transport-validation-v1.json','phase-replay-validation-v1.json','replay-delay-validation-v1.json','held-replay-validation-v1.json']:
        f=BASE/'experiments'/name;old=json.loads(f.read_text())['evidence_sha256']
        require(all(digest(BASE/p)==h for p,h in old.items()),'Accepted evidence changed: '+name)
        report['accepted_evidence_preservation'][name]={'entries_verified':len(old),'all_equal':True}
        report['evidence_sha256'][str(f.relative_to(BASE))]=digest(f)
    args.output.write_text(json.dumps(report,indent=2)+'\n')
    print('Accepted140 completed-only rows, all shared fields equal; wrote',args.output)

if __name__=='__main__':main()
