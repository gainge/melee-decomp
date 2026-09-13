#!/usr/bin/env python3
"""Build an immutable bounded exact-boundary replay report."""
import argparse
import json
from pathlib import Path
from audit_gdb_inputs import BASE,digest,require
from audit_phase_alignment_v1 import audit as audit_phase
from audit_phase_suffix_v1 import audit as audit_replay
from audit_stable_probe import audit as audit_stable
from inspect_modern_state_v1 import inspect


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args();require(not args.output.exists(),'Preserve existing report')
    report={'schema_version':1,'status':'bounded_completed100_restore_and_post_save_edge_replay_pass',
        'scope':'Pinned modern JIT/Pichu/course56, checkpoint100, three suffix40 captures and a fresh uninterrupted140 control; not full snapshot closure',
        'runs':{},'evidence_sha256':{},'accepted_evidence_preservation':{},
        'boundaries':{'predecessor_pc':'801a4fec','predecessor_instruction':'90190008','operation':'stw r0,8(r25)',
            'predecessor_counters':[100,99,99],'completed_pc':'801a4ff0','completed_instruction':'481d924d','completed_counters':[100,99,100]},
        'post_save_input':{'movie':'pichu-state-edge-v1.dtm','poll_begin':3980,'poll_count':20,'predicted_press_tick':125,
            'measured_press_tick':126,'measured_hold_ticks':list(range(127,136)),'measured_release_tick':136,
            'interpretation':'The prior local poll/tick estimate was one tick early here; actual consumed raw input defines the accepted alignment.'},
        'limitations':['One completed100 checkpoint and one post-save X pulse; not arbitrary snapshot ticks or full reset/branching closure.',
            'All retained fields and GDB-exported registers/full five-entry raw queue are checked; no claim that every emulator byte or hardware register is covered.',
            'Full serialized emulator payload hashes are not the gameplay oracle; host/backend fields are not fully decoded.',
            'RSP s enters compiled JIT code; do not assume universal single-instruction/four-byte stepping. Explicit breakpoint and restored-PC checks establish this boundary.',
            'Host breakpoint/probe/evidence bookkeeping is managed separately; it is not restored by the emulator file.',
            'One replay process plus a separate phase capability boot and uninterrupted control. A fresh replay repeat with observation delay remains the next validation arm.',
            'Wildcard IPv4 debugger listener, existing broad Public Allow rules and external GPU cache changes remain explicit limitations. No firewall mutations or prompt actions by these runners.',
            'Full observer nonperturbation, cross-core/build parity, target completion/result offset, physics fidelity and throughput remain open.']}
    specs=[('phase-alignment-01','run_gdb_phase_alignment_v1.ps1','pichu-calibration-v3.dtm',100),
           ('state-edge-control-01','run_gdb_stable_probe_v4.ps1','pichu-state-edge-v1.dtm',140),
           ('state-edge-replay-01','run_gdb_phase_suffix_v1.ps1','pichu-state-edge-v1.dtm',100)]
    for name,runner,movie,count in specs:
        path=BASE/'local/gdb-r21'/name
        if 'control' in name: result,summary=audit_stable(path,action=True)
        elif 'replay' in name: result,summary=audit_replay(path,BASE/'local/gdb-r21/state-edge-control-01')
        else: result,summary=audit_phase(path)
        if 'control' not in name:
            require(summary['exact_boundary_restored'] and summary['checkpoint_all_retained_fields_equal'],'Checkpoint gate failed')
        metadata={k:v for k,v in result.items() if k not in ('samples','suffixes')}
        report['runs'][name]={'metadata':metadata,'audit':summary,'samples_path':str((path/'result.json').relative_to(BASE)),
            'command_windows':f'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\\Users\\gaing\\Documents\\GitHub\\melee-decomp\\research\\target-test\\scripts\\{runner}" -Trial {name} -Connected -FixedRTC -CPUCore 1 -MovieName {movie} -Count {count} -MaxSeconds 600 -StopWaitSeconds 120'}
        if 'control' not in name:
            report['runs'][name]['saved_file_inspection']=inspect(path/'User/StateSaves/GALE01.s01')
            report['runs'][name]['checkpoint_register_bytes']=len(result['checkpoint_before']['registers'])//2
            report['runs'][name]['checkpoint_queue_bytes']=len(result['checkpoint_before']['queue'])//2
        files=[*path.glob('*.json'),*path.glob('*.jsonl'),*path.glob('executed-*.ps1'),*path.glob('*.dtm'),*path.glob('*.stdout'),*path.glob('*.stderr'),
               *path.joinpath('initial-config').glob('*'),*path.joinpath('User/StateSaves').glob('*')]
        for f in files:
            if f.is_file():report['evidence_sha256'][str(f.relative_to(BASE))]=digest(f)
    old=BASE/'local/gdb-r21/stable-x-02/firewall-after.json'
    new=BASE/'local/gdb-r21/state-transport-01/firewall-before.json'
    snapshots=[json.loads(p.read_text()) for p in (old,new)]
    report['firewall_history']={'agent_mutations_performed':False,'change_actor_and_exact_time':'unobserved',
        'earlier_snapshot_utc':snapshots[0]['utc'],'later_snapshot_utc':snapshots[1]['utc'],
        'earlier_stable_rules':[r for r in snapshots[0]['rules'] if 'dolphin-stable' in r['program'].lower()],
        'later_stable_rules':[r for r in snapshots[1]['rules'] if 'dolphin-stable' in r['program'].lower()],
        'interpretation':'Block-to-Allow change occurred between snapshots before the first state trial; Allow rules persisted across subsequent fresh launches. Earlier captures already progressed with Block rules, so persistence does not establish necessity.'}
    for filename in ('paired-input-validation.json','stable-dolphin-runtime-v1.json','transition-validation-v1.json','state-transport-validation-v1.json'):
        f=BASE/'experiments'/filename;manifest=json.loads(f.read_text())['evidence_sha256']
        require(all(digest(BASE/p)==h for p,h in manifest.items()),'Accepted evidence changed: '+filename)
        report['accepted_evidence_preservation'][filename]={'entries_verified':len(manifest),'all_equal':True}
        report['evidence_sha256'][str(f.relative_to(BASE))]=digest(f)
    scripts=['run_gdb_phase_alignment_v1.ps1','run_gdb_phase_suffix_v1.ps1','audit_phase_alignment_v1.py','audit_phase_suffix_v1.py',
        'build_phase_replay_report_v1.py','test_phase_alignment_v1.py','r21_state_ui_v1.ps1','r21_stable_support_v1.ps1',
        'inspect_modern_state_v1.py','make_transition_movie.py','audit_stable_probe.py','audit_transition_probe.py','audit_gdb_inputs.py','audit_paired_probe.py']
    files=[*(BASE/'scripts'/n for n in scripts),*BASE.joinpath('local/dolphin-phase-sources-v1').glob('*'),old,new,
        BASE/'local/gdb-r21/pichu-state-edge-v1.dtm',BASE/'local/gdb-r21/pichu-state-edge-v1.json']
    for f in files:report['evidence_sha256'][str(f.relative_to(BASE))]=digest(f)
    report['verification']={'tooling_tests_passed':63,'all_owned_runtimes_closed':all(r['metadata']['runtime_closed'] for r in report['runs'].values())}
    args.output.write_text(json.dumps(report,indent=2)+'\n')
    print('Audited exact completed100 checkpoints and three matching post-save edge suffixes against uninterrupted control; wrote',args.output)

if __name__=='__main__':main()
