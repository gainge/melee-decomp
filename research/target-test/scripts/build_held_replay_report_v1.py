#!/usr/bin/env python3
"""Preserve rejected held trial and audit its retained arms beside the fixed run."""
import argparse
import json
import shutil
import tempfile
from pathlib import Path
from audit_gdb_inputs import BASE,digest,require
from audit_held_replay_v3 import audit as audit_held
from audit_held_checkpoint_v3 import audit_checkpoint
from audit_transition_probe import audit as audit_transition,transitions,first_difference
from audit_stable_host_v1 import audit_host
from inspect_modern_state_v1 import inspect


def rejected_capture(path, control):
    r=json.loads((path/'result.json').read_text());events=json.loads((path/'rsp-events.json').read_text())
    require(r['status']=='rejected' and 'being used by another process' in r['error'], 'Expected retained file-sharing rejection')
    require(r['capture_status']=='pichu_paired_input_capture_pass' and len(r['samples'])==130, 'Missing complete prefix')
    prefix_end=next(i for i,e in enumerate(events) if e['direction']=='send' and e['body']=='qSupported')
    prefix_ranges=[[0,r['phase_event_start']],[r['phase_event_end'],prefix_end]]
    prelude=[e for a,b in prefix_ranges for e in events[a:b]]
    require(first_difference(r['samples'],control['samples'][:130]) is None,'Rejected trial prefix difference')
    arms=[]
    require([s['label'] for s in r['suffixes']]==['initial','replay-1'], 'Unexpected rejected arm coverage')
    for arm in r['suffixes']:
        rows=r['samples']+arm['samples'];found=transitions(rows)
        require(len(rows)==140,'Incomplete retained arm')
        a,b=arm['event_start'],arm['event_end']
        projected=dict(r,status=r['capture_status'],samples=rows,tick_budget=140,first_hud_tick=found['first_hud_tick'],first_timer_tick=found['first_timer_tick'])
        with tempfile.TemporaryDirectory(prefix='r21-rejected-held-') as temp:
            view=Path(temp);(view/'result.json').write_text(json.dumps(projected))
            (view/'rsp-events.json').write_text(json.dumps(prelude+events[a:b]))
            shutil.copyfile(path/'input.dtm',view/'input.dtm')
            _,audit=audit_transition(view,action=True)
        require(first_difference(rows,control['samples']) is None,'Rejected retained arm difference')
        arms.append({'label':arm['label'],'prefix_ranges':prefix_ranges,'suffix_range':[a,b],'all_retained_fields_equal_to_control':True,'audit':audit})
    checkpoints=[r['checkpoint_before']]+r['restore_checkpoints']
    require(len(checkpoints)==2 and len(r['checkpoint_event_ranges'])==2,'Unexpected rejected checkpoint coverage')
    for cp,(a,b) in zip(checkpoints,r['checkpoint_event_ranges']):audit_checkpoint(cp,events[a:b])
    require(first_difference(*checkpoints) is None,'Rejected first restore mismatch')
    return r,{'whole_trial_status':'rejected','rejection':r['error'],'retained_arms':arms,
        'retained_checkpoints_equal':True,'host':audit_host(path,r),
        'projection_note':'Only actual captured prefix and two complete suffix ranges audited; diagnostic suffix and missing second replay are not promoted.'}


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();require(not args.output.exists(),'Preserve existing report')
    control_path=BASE/'local/gdb-r21/state-edge-control-01';control=json.loads((control_path/'result.json').read_text())
    report={'schema_version':1,'status':'bounded_held130_restore_and_release_replay_pass','runs':{},'evidence_sha256':{},'accepted_evidence_preservation':{},
        'scope':'Pinned Pichu/CPUCore1 checkpoint130 during JumpF and held X; three suffix131-140 arrays versus uninterrupted control. Not arbitrary snapshot or observer qualification.',
        'ui_protocol':{'version':'jsonl-v1','writer':'one append-only UTF-8 JSON event per line','reader':'shared read/write handle; accepts only complete newline-terminated events','race_history':'V1 helper rewrote the complete log; V2 trial failed on second load because reader held file. V3 uses new helper/module; old trial remains rejected.'},
        'limitations':['One successful held130 boot; checkpoint100 separately repeated with0/100ms delay.', 'Uninstrumented observer, completion/result offset, cross-core/build parity and full snapshot closure remain open.', 'Windows Security titles sampled only; no continuous UI observation. No prompt or firewall actions.', 'Listener remains wildcard IPv4; persistent Public Allow rules do not restrict it to loopback. Host GPU cache metadata may change.']}
    for name,runner in [('held-replay-01','run_gdb_held_replay_v2.ps1'),('held-replay-02','run_gdb_held_replay_v3.ps1')]:
        path=BASE/'local/gdb-r21'/name
        r,a=rejected_capture(path,control) if name.endswith('01') else audit_held(path,control_path)
        report['runs'][name]={'metadata':{k:v for k,v in r.items() if k not in ('samples','suffixes')},'audit':a,
            'command_windows':f'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\\Users\\gaing\\Documents\\GitHub\\melee-decomp\\research\\target-test\\scripts\\{runner}" -Trial {name} -Connected -FixedRTC -CPUCore 1 -MovieName pichu-state-edge-v1.dtm -Count 130 -PauseMs 0 -MaxSeconds 600 -StopWaitSeconds 120',
            'saved_file_inspection':inspect(path/'User/StateSaves/GALE01.s01')}
        files=[*path.glob('*.json'),*path.glob('*.jsonl'),*path.glob('*.dtm'),*path.glob('*.stdout'),*path.glob('*.stderr'),*path.glob('executed-*.ps1'),*path.joinpath('initial-config').glob('*'),*path.joinpath('User/StateSaves').glob('*')]
        for f in files:
            if f.is_file():report['evidence_sha256'][str(f.relative_to(BASE))]=digest(f)
    test=BASE/'local/gdb-r21/ui-log-test-01'
    report['ui_protocol']['concurrency_test']=json.loads((test/'result.json').read_text())
    require(report['ui_protocol']['concurrency_test']['status']=='pass','UI log test failed')
    report['ui_protocol']['test_command_windows']='powershell.exe -NoProfile -ExecutionPolicy Bypass -File research\\target-test\\scripts\\test_r21_ui_log_v1.ps1 -Trial ui-log-test-01'
    scripts=['run_gdb_held_replay_v2.ps1','run_gdb_held_replay_v3.ps1','r21_state_ui_v1.ps1','r21_state_ui_v2.ps1','r21_ui_log_v1.ps1','test_r21_ui_log_v1.ps1','audit_held_checkpoint_v2.py','audit_held_checkpoint_v3.py','audit_held_replay_v2.py','audit_held_replay_v3.py','audit_stable_host_v1.py','build_held_replay_report_v1.py']
    for f in [*(BASE/'scripts'/n for n in scripts),*test.glob('*')]:
        if f.is_file():report['evidence_sha256'][str(f.relative_to(BASE))]=digest(f)
    for name in ['paired-input-validation.json','stable-dolphin-runtime-v1.json','transition-validation-v1.json','state-transport-validation-v1.json','phase-replay-validation-v1.json','replay-delay-validation-v1.json']:
        f=BASE/'experiments'/name;old=json.loads(f.read_text())['evidence_sha256']
        require(all(digest(BASE/p)==h for p,h in old.items()),'Accepted evidence changed: '+name)
        report['accepted_evidence_preservation'][name]={'entries_verified':len(old),'all_equal':True}
        report['evidence_sha256'][str(f.relative_to(BASE))]=digest(f)
    args.output.write_text(json.dumps(report,indent=2)+'\n')
    print('Held130 accepted; rejected V2 trial preserved and complete retained arms separately audited; wrote',args.output)

if __name__=='__main__':main()
