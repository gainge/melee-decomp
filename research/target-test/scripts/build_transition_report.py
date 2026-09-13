#!/usr/bin/env python3
"""Assemble versioned R21 transition evidence after full neutral/action audits."""
import argparse
import json
from audit_gdb_inputs import BASE, digest, require
from audit_transition_probe import audit, first_difference, prefix_comparison
from audit_stable_probe import audit as audit_stable
from compare_transition_action import compare
from build_stable_runtime_report import command
from pathlib import Path


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    require(not args.output.exists(),'Preserve existing report')
    report={'schema_version':1,'status':'repeatable_timer_and_bounded_x_response',
            'source_revision':'800752fd81d8d6765fc2dc48584e3ded7f353289',
            'runs':{},'evidence_sha256':{},'sample_fields_excluded_from_repeat_comparison':[],
            'limitations':['Original-DOL modern JIT, Pichu/course56 and captured fields only; not full R21 qualification.',
              'First input-effective tick is for this observed normal-entry human/X path, supported by source gates and an earlier negative pulse; not an exhaustive all-input/character boundary proof.',
              'Movie poll alignment is validated by actual consumed raw input; the local interval does not establish a universal polls-per-tick rule.',
              'The 240-tick shifted-X trial is rejected at phase/outcome tick177. It is preserved, not reclassified as an accepted full run or completion-offset qualification.',
              'Selected fields and exact repeatability do not establish observer nonperturbation, cross-core/build parity, snapshot closure, full physics/collision or throughput.',
              'Stable installation has a wildcard IPv4 listener and shared external GPU caches; see separate stable-runtime qualification.']}
    baseline=json.loads((BASE/'local/gdb-r21/paired-01/result.json').read_text())['samples']
    results={}
    names=['transition-01','transition-02','transition-03','transition-x-01','stable-neutral-01','stable-x-01','stable-x-02']
    for name in names:
        path=BASE/'local/gdb-r21'/name
        active='-x-' in name
        result,summary=(audit_stable if name.startswith('stable') else audit)(path,active)
        require(prefix_comparison(result['samples'],baseline) is None,'Accepted prefix mismatch')
        results[name]=result
        if name.startswith('stable'):
            cmd=command(result,name)
        else:
            movie='pichu-transition-x-v2.dtm' if active else 'pichu-calibration-v3.dtm'
            cmd=f'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\\Users\\gaing\\Documents\\GitHub\\melee-decomp\\research\\target-test\\scripts\\run_gdb_transition_probe_v2.ps1" -Trial {name} -Connected -FixedRTC -CPUCore 1 -MovieName {movie} -MaxSeconds 600 -StopWaitSeconds 120 -Count 240 -PauseMs {result["pause_ms"]}'
        report['runs'][name]={'metadata':{k:v for k,v in result.items() if k!='samples'},'audit':summary,
                             'runner_command_windows':cmd,'sample_count':len(result['samples']),
                             'samples_path':str((path/'result.json').relative_to(BASE))}
        for file in [*path.glob('*.json'),*path.glob('*.jsonl'),path/'input.dtm',*path.glob('executed-*.ps1'),*path.joinpath('initial-config').glob('*')]:
            report['evidence_sha256'][str(file.relative_to(BASE))]=digest(file)
    neutral_names=['transition-01','transition-02','transition-03','stable-neutral-01']
    neutral_diffs=[first_difference(results[neutral_names[0]]['samples'],results[n]['samples']) for n in neutral_names[1:]]
    require(neutral_diffs==[None]*3,'Neutral repeat/setup divergence')
    report['neutral_comparison']={'runs':neutral_names,'ticks_each':240,'all_sample_fields_equal':True,'first_differences':neutral_diffs,'pause_ms':[results[n]['pause_ms'] for n in neutral_names]}
    action_diff=first_difference(results['stable-x-01']['samples'],results['stable-x-02']['samples'])
    require(action_diff is None,'Action repeat divergence')
    require([results[n]['pause_ms'] for n in ('stable-x-01','stable-x-02')]==[0,100],'Wrong action pause arms')
    report['action_comparison']={'runs':['stable-x-01','stable-x-02'],'ticks_each':160,'all_sample_fields_equal':True,'first_difference':action_diff}
    response=compare(results['stable-neutral-01'],results['stable-x-01'])
    require(response['first_consumed_x_tick']==response['first_fighter_held_tick']==response['first_fighter_press_tick']==response['first_changed_fighter_fields']['action']==85,'Unexpected first X response')
    require(results['stable-x-01']['samples'][84]['gameplay']['fighter']['action']=='00000018' and results['stable-x-01']['samples'][87]['gameplay']['fighter']['action']=='00000019','Expected KneeBend/JumpF not observed')
    require(report['runs']['stable-x-01']['audit']['edges']=={'press_ticks':[85],'hold_ticks':list(range(86,95)),'release_ticks':[95]},'Unexpected X edges')
    report['control_action_response']=response
    report['earlier_negative_pulse']=compare(results['transition-01'],results['transition-x-01'])
    report['measured_boundaries']={'input_reset_gate_clear_tick':85,'fresh_x_input_effective_tick':85,'knee_bend_tick':85,'jump_f_tick':88,'x_release_tick':95,'hud_enabled_tick':124,'first_match_timer_increment_tick':125}
    path=BASE/'local/gdb-r21/transition-x-02'
    rejected=json.loads((path/'result.json').read_text())
    require(rejected['status']=='rejected' and rejected['error']=='Match phase/outcome changed' and rejected['runtime_closed'],'Rejected trial reconciliation mismatch')
    report['rejected_action_trial']={'trial':path.name,'status':rejected['status'],'error':rejected['error'],'captured_rows':len(rejected['samples']),
        'runtime_closed':True,'runner_command_windows':'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\\Users\\gaing\\Documents\\GitHub\\melee-decomp\\research\\target-test\\scripts\\run_gdb_transition_probe_v2.ps1" -Trial transition-x-02 -Connected -FixedRTC -CPUCore 1 -MovieName pichu-transition-x-v3.dtm -MaxSeconds 600 -StopWaitSeconds 120 -Count 240 -PauseMs 0','row_prefix_comparison_to_successful_160_tick_run':first_difference(rejected['samples'][:160],results['stable-x-01']['samples']),
        'interpretation':'Retained row comparison only; rejected full-run packet stream has diagnostic suffix and is not passed through the successful-capture auditor.'}
    for file in [path/'result.json',path/'rsp-events.json',path/'input.dtm',*path.joinpath('initial-config').glob('*')]:
        report['evidence_sha256'][str(file.relative_to(BASE))]=digest(file)
    dependencies=['scripts/run_gdb_transition_probe_v2.ps1','local/gdb-r21/transition-probe-v2.ps1',
        'scripts/run_gdb_stable_probe_v4.ps1','scripts/r21_stable_support_v1.ps1','scripts/audit_transition_probe.py','scripts/audit_stable_probe.py',
        'scripts/compare_transition_action.py','scripts/build_transition_report.py','scripts/make_transition_movie.py','scripts/test_transition_probe.py',
        'experiments/stable-dolphin-runtime-v1.json','experiments/paired-input-validation.json']
    for movie in ('pichu-calibration-v3','pichu-transition-x-v2','pichu-transition-x-v3'):
        dependencies += ['local/gdb-r21/'+movie+ext for ext in ('.dtm','.json')]
    for name in dependencies:
        report['evidence_sha256'][name]=digest(BASE/name)
    report['verification']={'all_owned_runtimes_closed':all(r['runtime_closed'] for r in results.values()) and rejected['runtime_closed'],
                            'original_save_sha256_after':results['stable-x-02']['original_save_sha256_after']}
    args.output.write_text(json.dumps(report,indent=2)+'\n')
    print('Audited neutral240, negative pulse, repeated action160 and retained rejected attempt; wrote',args.output)


if __name__=='__main__':
    main()
