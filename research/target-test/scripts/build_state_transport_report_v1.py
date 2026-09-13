#!/usr/bin/env python3
"""Build an immutable report for the bounded modern save/load transport probe."""
import argparse
import json
from pathlib import Path
from audit_gdb_inputs import BASE, digest, require
from audit_state_transport_v1 import audit
from inspect_modern_state_v1 import inspect


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args()
    require(not args.output.exists(),'Preserve existing report')
    report={'schema_version':1,'status':'direct_ui_save_misses_requested_completed_boundary',
        'scope':'Pinned modern Dolphin save/load transport at neutral tick100; not snapshot or branching qualification',
        'runs':{},'evidence_sha256':{},'accepted_evidence_preservation':{},
        'limitations':[
            'Only the completed100 prelude is audited as gameplay capture. Transport is audited separately against all successful-run suffix packets.',
            'Save/load menu completion alone is insufficient. The successful diagnostic also checks post-load PC and unchanged counters, not complete restored state.',
            'The direct save request was queued at 801a4ff0; its release step entered HSD_PerfSetCPUTime at 8037e23c. This is a precise boundary failure, not proof that all transports or phase-aligned approaches are impossible.',
            'No repeated gameplay suffix was attempted after this boundary failure. Movie cursor, pending raw queue, conditioned/fighter history restoration and host bookkeeping replay remain unqualified.',
            'Saved file Movie prefixes are decoded from the pinned layout. Full decompressed state bytes differ across fresh runs and are not compared as a gameplay oracle.',
            'UI invocation is restricted to owned Dolphin menu items; no global keystrokes, firewall prompt actions or firewall mutations.',
            'The stable installation retains a wildcard IPv4 GDB listener and shared external GPU caches. This work does not broaden simulator/observer qualification.']}
    results={}
    for index in (1,2,3):
        name=f'state-transport-{index:02d}'
        path=BASE/'local/gdb-r21'/name
        result,summary=audit(path)
        if index<3:
            require(result['status']=='rejected','Earlier diagnostic unexpectedly accepted')
        else:
            require(result['status']=='state_transport_observed','Final transport diagnostic incomplete')
        state=inspect(path/'User/StateSaves/GALE01.s01')
        results[name]=result
        report['runs'][name]={'metadata':{k:v for k,v in result.items() if k!='samples'},
            'audit':summary,'saved_file_inspection':state,
            'runner_command_windows':f'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\\Users\\gaing\\Documents\\GitHub\\melee-decomp\\research\\target-test\\scripts\\run_gdb_state_transport_v{index}.ps1" -Trial {name} -Connected -FixedRTC -CPUCore 1 -Count 100 -MaxSeconds 600 -StopWaitSeconds 120',
            'sample_count':len(result['samples']),'samples_path':str((path/'result.json').relative_to(BASE))}
        files=[*path.glob('*.json'),*path.glob('*.jsonl'),*path.glob('executed-*.ps1'),*path.glob('*.stdout'),*path.glob('*.stderr'),path/'input.dtm',
               *path.joinpath('initial-config').glob('*'),*path.joinpath('User/StateSaves').glob('*')]
        for file in files:
            if file.is_file(): report['evidence_sha256'][str(file.relative_to(BASE))]=digest(file)
    require(all(len(r['samples'])==100 for r in results.values()), 'Expected neutral100 preludes')
    first=results['state-transport-01']['samples']
    require(all(r['samples']==first for r in results.values()),'Prelude repeat divergence')
    require(len({r['user_directory'] for r in results.values()})==3 and len({r['stable_executable'] for r in results.values()})==1,'Fresh user/stable path mismatch')
    report['prelude_comparison']={'ticks_each':100,'all_retained_fields_equal':True,'excluded_fields':[],'fresh_boots':3,'accepted_neutral_prefix_equal':True}
    report['boundary_decision']=report['runs']['state-transport-03']['audit']['transport']
    final_path=BASE/'local/gdb-r21/state-transport-03'
    events=json.loads((final_path/'rsp-events.json').read_text())
    start=next(i for i,e in enumerate(events) if e['direction']=='send' and e['body']=='qSupported')
    pc_indices=[i for i in range(start,len(events),2) if events[i]['body']=='p40']
    report['minimal_boundary_evidence']={'source':'local/gdb-r21/state-transport-03/rsp-events.json',
        'event_index_base':0,'requested_boundary':{'event_index':pc_indices[0],'packets':events[pc_indices[0]:pc_indices[0]+2]},
        'after_load':{'event_index':pc_indices[-1],'packets':events[pc_indices[-1]:pc_indices[-1]+2]}}
    report['saved_movie_prefixes_equal']=len({json.dumps(r['saved_file_inspection']['movie'],sort_keys=True) for r in report['runs'].values()})==1
    for name in ('paired-input-validation.json','stable-dolphin-runtime-v1.json','transition-validation-v1.json'):
        old=BASE/'experiments'/name
        manifest=json.loads(old.read_text())['evidence_sha256']
        require(all(digest(BASE/p)==h for p,h in manifest.items()),'Accepted evidence changed: '+name)
        report['accepted_evidence_preservation'][name]={'entries_verified':len(manifest),'all_equal':True}
        report['evidence_sha256'][str(old.relative_to(BASE))]=digest(old)
    scripts=['run_gdb_state_transport_v1.ps1','run_gdb_state_transport_v2.ps1','run_gdb_state_transport_v3.ps1',
             'r21_state_ui_v1.ps1','audit_state_transport_v1.py','inspect_modern_state_v1.py','build_state_transport_report_v1.py',
             'test_state_transport_v1.py','run_gdb_stable_probe_v4.ps1','r21_stable_support_v1.ps1',
             'audit_transition_probe.py','audit_gdb_inputs.py','audit_paired_probe.py']
    files=[*(BASE/'scripts'/n for n in scripts),*BASE.joinpath('local/dolphin-state-sources-v1').glob('*'),
           BASE/'local/dolphin-stable-sources/Core_PowerPC_GDBStub.cpp',BASE/'local/dolphin-stable-sources/Common_Version.cpp',
           BASE/'local/gdb-r21/stable-neutral-01/result.json']
    for file in files: report['evidence_sha256'][str(file.relative_to(BASE))]=digest(file)
    report['next_bounded_step']='Verify a phase-aligned save request at the last predecessor instruction, with CPU-job release landing exactly at 801a4ff0; load must acknowledge the same boundary. Then compare two bounded suffixes and uninterrupted control, including a post-save input edge that can detect a stale DTM cursor. Use new versions and fresh trials.'
    args.output.write_text(json.dumps(report,indent=2)+'\n')
    print('Audited three matching neutral100 preludes, retained two rejected runners, and completed save/load transport diagnostics; wrote',args.output)

if __name__=='__main__':
    main()
