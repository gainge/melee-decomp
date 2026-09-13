#!/usr/bin/env python3
"""Audit bounded modern state transport separately from accepted capture prefixes."""
import argparse
import configparser
import json
import re
import tempfile
import shutil
from pathlib import Path, PureWindowsPath
from audit_gdb_inputs import BASE, digest, require
from audit_transition_probe import audit as audit_transition, prefix_comparison, first_difference


def load(path):
    return json.loads(path.read_text())


def external_changes(before, after):
    result = {'default_roaming_config_equal': before['default_roaming_config'] == after['default_roaming_config'],
              'dolphin_registry_equal': before['dolphin_registry'] == after['dolphin_registry'], 'cache_metadata_changes': {}}
    for key in sorted(before['paths'].keys() | after['paths'].keys()):
        a, b = before['paths'].get(key), after['paths'].get(key)
        if a != b:
            result['cache_metadata_changes'][key] = first_difference(a,b)
    return result


def audit(path, action=True):
    """Audit an explicit pre-transport packet prefix; never relabel the raw trial."""
    result = load(path/'result.json')
    events = load(path/'rsp-events.json')
    starts = [i for i,e in enumerate(events) if e['direction']=='send' and e['body']=='qSupported']
    require(len(starts)==1 and starts[0]%2==0, 'Missing unique transport prefix boundary')
    prefix_end = starts[0]
    phase_start,phase_end=result['phase_event_start'],result['phase_event_end']
    require(0<phase_start<phase_end<prefix_end and phase_start%2==phase_end%2==0,'Invalid phase event range')
    require(result['capture_status']=='pichu_paired_input_capture_pass', 'Prelude not completed')
    with tempfile.TemporaryDirectory(prefix='r21-state-audit-') as temp:
        view=Path(temp)
        projected=dict(result, status=result['capture_status'])
        (view/'result.json').write_text(json.dumps(projected))
        (view/'rsp-events.json').write_text(json.dumps(events[:phase_start]+events[phase_end:prefix_end]))
        shutil.copyfile(path/'input.dtm', view/'input.dtm')
        _, summary = audit_transition(view, action)
    summary['capture_audit_projection']={'raw_event_ranges_half_open':[[0,phase_start],[phase_end,prefix_end]],
        'status_taken_from':'capture_status', 'transport_suffix_excluded':True,
        'reason':'Frozen successful-capture auditor has no schema for transport commands; raw files unchanged.'}
    require(result['runner_version'] in ('phase-held-v3',), 'Unexpected stable runner version')
    require(digest(path/'executed-runner.ps1') == result['script_sha256'], 'Runner archive mismatch')
    require(digest(path/'executed-support.ps1') == result['support_sha256'], 'Support archive mismatch')
    trial = PureWindowsPath(result['user_directory']).parent
    require(trial.name == path.name and PureWindowsPath(result['user_directory']).name == 'User', 'Wrong trial user directory')
    require(PureWindowsPath(result['working_directory']) == trial/'work' and PureWindowsPath(result['temp_directory']) == trial/'temp', 'Working/temp isolation mismatch')
    require('dolphin-stable' in PureWindowsPath(result['stable_executable']).parts and ' -u "'+result['user_directory']+'" ' in result['launch_arguments'], 'Missing stable executable/explicit user path')
    before, after = load(path/'installation-before.json'), load(path/'installation-after.json')
    require(before == after and result['stable_installation_unchanged'], 'Stable installation modified')
    require(before['Dolphin.exe'] == result['dolphin_sha256'] == '7a9841c862e076403edce5ca13d8ff985a70a80293baa38c825d22c685b157d2', 'Pinned executable changed')
    require(result['original_save_sha256_after'] == result['initial_save_sha256'] == '0a7e84b44f322e8975ab0127d586dc7b377345501353548df0948428cf3a914e', 'Source save changed')
    for cfg in (path/'initial-config/Dolphin.ini', path/'User/Config/Dolphin.ini'):
        ini = configparser.ConfigParser(strict=False)
        ini.read_string(cfg.read_text())
        require(ini.getboolean('Interface','PauseOnFocusLost') is False and ini.getboolean('Input','BackgroundInput') is True, 'Background settings mismatch')
        require(ini.get('AutoUpdate','UpdateTrack') == '', 'Auto-update enabled')
    listeners = result['listener_before_connect']
    require(listeners and all(x['OwningProcess'] == result['process_id'] and x['LocalPort'] == 55121 for x in listeners), 'Wrong listener owner/port')
    require(result['debugger_connection']['remote'] == '127.0.0.1:55121', 'Not Windows-local debugger connection')
    progress = [json.loads(line) for line in (path/'progress.jsonl').read_text().splitlines()]
    times = [x['utc'] for x in progress]
    require(all(re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{7}Z', t) for t in times), 'Invalid UTC progress timestamp')
    require(times == sorted(times), 'Progress timestamps out of order')
    stages = [x['stage'] for x in progress]
    expected = ['launch_requested','process_started','listener_observed','debugger_connected','navigation_wait','target_test_entry','course_setup','capture_complete','runtime_closed','result_saved']
    require(all(x in stages for x in expected) and [stages.index(x) for x in expected] == sorted(stages.index(x) for x in expected), 'Progress phase order')
    require([x['detail'] for x in progress if x['stage']=='capture_tick'] == list(range(1,len(result['samples'])+1)), 'Missing capture progress')
    outside = external_changes(load(path/'external-before.json'),load(path/'external-after.json'))
    require(outside['default_roaming_config_equal'] and outside['dolphin_registry_equal'], 'Default Dolphin config/registry modified')
    fw_before, fw_after = load(path/'firewall-before.json'), load(path/'firewall-after.json')
    require(not fw_before.get('error') and not fw_after.get('error'), 'Firewall inspection incomplete')
    require(fw_before['mutations_performed'] is False and fw_after['mutations_performed'] is False, 'Unexpected firewall mutation')
    app = result['stable_executable'].lower()
    summary.update({'listener_addresses': [x['LocalAddress'] for x in listeners],
                    'windows_security_visible_stages': [x['stage'] for x in progress if any('Windows Security' in title for title in x.get('relevant_windows',[]))],
                    'dolphin_unfocused_stages': [x['stage'] for x in progress if x.get('owned_process_foreground') is False],
                    'update_window_observed': any(any('Update available' in title for title in x.get('relevant_windows',[])) for x in progress),
                    'stable_installation_file_count': len(before), 'external_state': outside,
                    'stable_path_firewall_rules_before': [r for r in fw_before['rules'] if r['program'].lower()==app],
                    'stable_path_firewall_rules_after': [r for r in fw_after['rules'] if r['program'].lower()==app]})
    require(digest(path/'executed-state-ui.ps1')==result['state_ui_sha256'], 'State UI archive mismatch')
    baseline=load(BASE/'local/gdb-r21/state-edge-control-01/result.json')['samples']
    require(first_difference(result['samples'],baseline[:len(result['samples'])]) is None, 'Prelude differs from accepted action control')
    summary['accepted_control_prefix_all_fields_equal']=True
    require(result['status'] in ('phase_held_observed',), 'Phase trial not completed')
    checkpoints=[result['checkpoint_before']]+result.get('restore_checkpoints',[result['checkpoint_after']])
    require(len(result['checkpoint_event_ranges'])==len(checkpoints),'Expected all before/after checkpoints')
    for checkpoint,bounds in zip(checkpoints,result['checkpoint_event_ranges']):
        audit_checkpoint(checkpoint,events[bounds[0]:bounds[1]])
    summary['restore_checkpoint_differences']=[first_difference(result['checkpoint_before'],cp) for cp in checkpoints[1:]]
    summary['checkpoint_first_difference']=next((d for d in summary['restore_checkpoint_differences'] if d is not None),None)
    summary['exact_boundary_restored']=all(cp['pc'].lower()=='801a4ff0' for cp in checkpoints[1:])
    summary['checkpoint_all_retained_fields_equal']=summary['checkpoint_first_difference'] is None
    require(result['checkpoint_before']['pc'].lower()=='801a4ff0','Save not at requested boundary')
    require(result['checkpoint_tick']==130 and len(result['samples'])==130,'Expected checkpoint130')
    row=result['samples'][-1]
    cp=result['checkpoint_before']
    require(cp['gameplay']['fighter']['action']=='00000019' and cp['gameplay']['control']['input'][120:]=='0000040000000400000000000000000000000000','Not held X/JumpF checkpoint')
    require(cp['counters']==row['finish'] and all(cp[k]==row[k] for k in ('master','copy','game','route','rng','gameplay')), 'Checkpoint disagrees with final captured row')
    require(result['ui_event_format']=='jsonl-v1' and digest(path/'executed-ui-log.ps1')==result['ui_log_sha256'],'UI log protocol identity mismatch')
    ui_logs=sorted(path.glob('ui-*.jsonl'))
    require(len(ui_logs)==len(checkpoints),'Missing save/load UI logs')
    ui_actions=[]
    for file in ui_logs:
        raw=file.read_text(encoding='utf-8-sig')
        require(raw.endswith('\n'),'Incomplete final UI event')
        entries=[json.loads(line) for line in raw.splitlines()]
        start=entries[0]['detail'];action=start['action']
        require(start['pid']==result['process_id'] and start['executable']==result['stable_executable'],'Wrong UI target')
        require(entries[-1]['stage']=='completed' and not any(e['stage']=='failed' for e in entries),'UI action incomplete')
        names=['Emulation','Save State','Save State to Selected Slot'] if action=='Save' else ['Emulation','Load State','Load State from Selected Slot']
        require([e['detail'] for e in entries if e['stage']=='invoke_requested']==names,'Unexpected UI path')
        ui_actions.append(action)
    require(ui_actions.count('Save')==1 and ui_actions.count('Load')==len(checkpoints)-1,'Wrong UI action counts')
    state=path/'User/StateSaves/GALE01.s01'
    require(digest(state)==result['state_transport']['state_sha256'] and digest(Path(str(state)+'.dtm'))==result['state_transport']['state_movie_sha256'],'Saved state/movie changed')
    # Every packet, including phase control, must retain direction/order and avoid guest writes.
    require(len(events)%2==0,'Incomplete full RSP stream')
    for request,reply in zip(events[::2],events[1::2]):
        require(request['direction']=='send' and reply['direction']=='receive','RSP order')
        require(not request['body'].startswith(('M','P','G')),'Guest write in phase experiment')

    return result, summary


def audit_checkpoint(cp,events):
    require(len(events)%2==0,'Incomplete checkpoint packets')
    pairs=[(a['body'].lower(),b['body'].lower()) for a,b in zip(events[::2],events[1::2])]
    actual=dict(pairs)
    require(len(actual)==len(pairs),'Duplicate checkpoint reads')
    expected={'p40':cp['pc'],'g':cp['registers'],'m80479d58,c':cp['counters'],
              'm80479d30,6':cp['route'],'m804c1f78,34':cp['pad_lib'],
              'm804c1fac,110':cp['master'],'m804c20bc,110':cp['copy'],'m804c21cc,110':cp['game']}
    pointer=actual.get('m804d5f94,4','')
    require(len(pointer)==8 and 0x80000000<=int(pointer,16)<0x81800000,'Invalid RNG pointer')
    expected.update({'m804d5f94,4':pointer,'m'+pointer+',4':cp['rng']})
    lib=bytes.fromhex(cp['pad_lib']);slots=lib[0];queue=int.from_bytes(lib[8:12],'big')
    require(0<slots<=32 and 0x80000000<=queue<queue+48*slots<=0x81800000,'Invalid full queue bounds')
    require(len(bytes.fromhex(cp['queue']))==48*slots,'Incomplete raw queue')
    expected['m'+format(queue,'x')+','+format(slots*48,'x')]=cp['queue']
    g=cp['gameplay'];fighter=int(g['fighter_pointer'],16)
    for addr,length,key in [('80453080',16,'player'),('8049e750',4,'stage'),('8049ed9a',4,'targets'),('8046b6a0',48,'match'),(g['entity_address'],4,'gobj_pointer'),(g['gobj_pointer'],56,'gobj'),(g['fighter_pointer'],16,'fighter_header')]:
        expected['m'+addr+','+format(length,'x')]=g[key]
    for off,length,key in [(16,4,'action'),(176,12,'position'),(128,12,'velocity'),(2196,4,'animation'),(1562,1,'controller')]:
        expected['m'+format(fighter+off,'x')+','+format(length,'x')]=g['fighter'][key]
    for off,length,key in [(0x2218,16,'flags'),(0x620,80,'input'),(0x219c,4,'input_callback')]:
        expected['m'+format(fighter+off,'x')+','+format(length,'x')]=g['control'][key]
    require(actual=={k.lower():v.lower() for k,v in expected.items()},'Checkpoint packet/metadata mismatch')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trial')
    args=parser.parse_args()
    result,summary=audit(BASE/'local/gdb-r21'/args.trial)
    print(json.dumps({'status':result['status'],'audit':summary},indent=2))

if __name__=='__main__':
    main()
