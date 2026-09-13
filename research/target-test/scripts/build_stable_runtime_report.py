#!/usr/bin/env python3
"""Build immutable eight-tick stable-runtime qualification evidence after auditing."""
import argparse
import json
from pathlib import Path, PureWindowsPath
from audit_gdb_inputs import BASE, digest, require
from audit_stable_probe import audit
from audit_transition_probe import first_difference, prefix_comparison


def command(result, trial):
    scripts=PureWindowsPath(result['user_directory']).parents[3]/'scripts'
    runner=scripts/f"run_gdb_stable_probe_v{result['runner_version']}.ps1"
    movie='pichu-calibration-v3.dtm' if result['movie_sha256']=='e971428038fd018cdbb9a23388311b963e966430a80ce48200c15095ef449035' else 'pichu-transition-x-v3.dtm'
    return f'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "{runner}" -Trial {trial} -Connected -FixedRTC -CPUCore 1 -MovieName {movie} -MaxSeconds 600 -StopWaitSeconds 120 -Count {result["tick_budget"]} -PauseMs {result["pause_ms"]}'


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    require(not args.output.exists(), 'Preserve existing report')
    baseline=json.loads((BASE/'local/gdb-r21/paired-01/result.json').read_text())['samples']
    report={'schema_version':1,'status':'bounded_stable_runtime_qualified','source_revision':'800752fd81d8d6765fc2dc48584e3ded7f353289',
            'dolphin_source_revision':'a9544510468740b77cf06ef28daaa65fe247fd32','runs':{},'evidence_sha256':{},
            'sample_fields_excluded_from_repeat_comparison':[],
            'cross_schema_comparison':'All eight rows and every field retained by accepted paired-01; only the new control payload has no v1 counterpart.',
            'operator_observations':['User agreed to leave firewall prompts untouched.',
              'User confirmed firewall popup appeared, obstructed a tool approval prompt, and remained present after changing window configuration to restore access.'],
            'firewall_decision':'No system firewall changes applied by agent. Local debugger/capture progressed with the prompt untouched and later with persisted Public TCP/UDP block rules. No allowance needed for tested runs.',
            'limitations':['Eight captured gameplay ticks per boot, not full R21 or observer qualification.',
              'Actual listener is 0.0.0.0, not loopback-only. No LAN reachability test or authentication qualification.',
              'Initial trial gained two Windows firewall block rules while prompt reported untouched; exact creation trigger unmeasured. Later trial snapshots preserve those rules.',
              'Window snapshots do not prove every interaction or distinguish all possible prompt instances. The original Windows Security window remained visible.',
              'GPU/OS caches remain shared. NVIDIA DXCache metadata changed during trials; not a process-level attribution or complete write audit.',
              'Fresh user directories and matching selected guest state do not prove cold-host throughput, full reset/snapshot closure or standalone parity.']}
    runs=[]
    for name in ('stable-01','stable-02','stable-03'):
        path=BASE/'local/gdb-r21'/name
        result,summary=audit(path)
        require(len(result['samples'])==8 and prefix_comparison(result['samples'],baseline) is None, 'Accepted eight-tick mismatch')
        runs.append(result)
        report['runs'][name]={'metadata':{k:v for k,v in result.items() if k!='samples'},'audit':summary,
                             'runner_command_windows':command(result,name),'sample_count':8,
                             'samples_path':str((path/'result.json').relative_to(BASE)),
                             'progress_path':str((path/'progress.jsonl').relative_to(BASE))}
        for file in [*path.glob('*.json'),path/'progress.jsonl',path/'input.dtm',*path.glob('executed-*.ps1'),*path.joinpath('initial-config').glob('*'),path/'User/Config/Dolphin.ini']:
            report['evidence_sha256'][str(file.relative_to(BASE))]=digest(file)
    diffs=[first_difference(runs[0]['samples'],r['samples']) for r in runs[1:]]
    require(diffs==[None,None], 'Stable repeat divergence')
    require(len({r['stable_executable'] for r in runs})==1 and len({r['user_directory'] for r in runs})==3, 'Stable executable/fresh user mismatch')
    require(runs[1]['script_sha256']==runs[2]['script_sha256'] and [r['pause_ms'] for r in runs[1:]]==[0,100], 'Final runner repeat arms mismatch')
    report['comparison']={'all_accepted_prefix_fields_equal':True,'all_stable_sample_fields_equal':True,'first_differences':diffs,
                          'final_runner':'scripts/run_gdb_stable_probe_v4.ps1','final_runner_arms':['stable-02','stable-03']}
    dependencies=['scripts/run_gdb_stable_probe_v3.ps1','scripts/run_gdb_stable_probe_v4.ps1','scripts/r21_stable_support_v1.ps1',
                  'scripts/audit_stable_probe.py','scripts/audit_transition_probe.py','scripts/audit_gdb_inputs.py','scripts/audit_paired_probe.py',
                  'scripts/build_stable_runtime_report.py','scripts/test_stable_probe.py','scripts/test_transition_probe.py',
                  'local/gdb-r21/paired-01/result.json','local/gdb-r21/paired-01/rsp-events.json']
    for name in dependencies:
        report['evidence_sha256'][name]=digest(BASE/name)
    for file in (BASE/'local/dolphin-stable-sources').glob('*.cpp'):
        report['evidence_sha256'][str(file.relative_to(BASE))]=digest(file)
    args.output.write_text(json.dumps(report,indent=2)+'\n')
    print('Qualified three equal eight-tick stable captures, including two final-runner boots; wrote',args.output)


if __name__=='__main__':
    main()
