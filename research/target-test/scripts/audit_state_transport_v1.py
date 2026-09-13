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


def validate_transport(result, events, path):
    require(result['status']=='state_transport_observed', 'Transport did not finish')
    transport=result['state_transport']
    require(transport['q_supported']=='swbreak+;hwbreak+' and transport['q_rcmd_help']=='', 'Unexpected protocol capabilities')
    start=next(i for i,e in enumerate(events) if e['direction']=='send' and e['body']=='qSupported')
    expected=[('qSupported',transport['q_supported']),('qRcmd,68656c70','')]
    observations=[o for o in transport['observations'] if 'pc' in o]
    labels=['completed_boundary_before_save','save_requested_halted_five_seconds',
            'after_save_release_step','save_file_available','before_load',
            'load_requested_halted_five_seconds','after_load_release_step']
    require([o['label'] for o in observations]==labels, 'Transport observation sequence')
    steps={2:'save_release_step',4:'advance_step',6:'load_release_step'}
    for i,o in enumerate(observations):
        if i in steps:
            reply=transport[steps[i]]
            require(reply.startswith('T05'), 'Release step did not stop')
            expected.append(('s',reply))
        expected.extend([('p40',o['pc']),('m80479d58,c',o['counters'])])
    suffix=events[start:]
    require(len(suffix)==2*len(expected), 'Unexpected transport packet suffix length')
    for i,(request,response) in enumerate(expected):
        a,b=suffix[2*i:2*i+2]
        require((a['direction'],a['body'],b['direction'],b['body'])==('send',request,'receive',response), 'Transport packet/observation mismatch')
    pcs=[o['pc'].lower() for o in observations]
    require(pcs==['801a4ff0','801a4ff0','8037e23c','8037e23c','8037e24c','8037e24c','8037e23c'], 'Unexpected save/load instruction locations')
    require(all(o['counters']==result['samples'][-1]['finish'] for o in observations), 'Transport changed completed counters')
    require(observations[0]['files']==observations[1]['files']==[], 'State existed before CPU release')
    require({'GALE01.s01','GALE01.s01.dtm'} <= {f['Name'] for f in observations[3]['files']}, 'Missing state/movie after release')
    ui={}
    for action in ('save','load'):
        entries=json.loads((path/('ui-'+action+'.json')).read_text(encoding='utf-8-sig'))
        require(entries[0]['detail']['pid']==result['process_id'] and entries[0]['detail']['executable']==result['stable_executable'], 'UI targeted wrong process')
        require(entries[-1]['stage']=='completed' and not any(e['stage']=='failed' for e in entries), 'Incomplete UI action')
        invoked=[e for e in entries if e['stage']=='invoke_requested']
        names=['Emulation','Save State','Save State to Selected Slot'] if action=='save' else ['Emulation','Load State','Load State from Selected Slot']
        require([e['detail'] for e in invoked]==names, 'Unexpected UI action path')
        returned=next(e for e in entries if e['stage']=='invoke_returned' and e['detail']==names[-1])
        held=observations[1 if action=='save' else 5]
        require(invoked[-1]['utc'] < held['utc'] < returned['utc'], 'State UI returned before halted observation')
        ui[action]={'request_utc':invoked[-1]['utc'],'return_utc':returned['utc']}
    state=path/'User/StateSaves/GALE01.s01'
    require(digest(state)==transport['state_sha256'] and digest(Path(str(state)+'.dtm'))==transport['state_movie_sha256'], 'State/movie changed after capture')
    return {'save_ui_waited_for_cpu_release':True,'load_ui_waited_for_cpu_release':True,
            'saved_pc_confirmed_by_load':pcs[-1],'requested_completed_boundary_pc':pcs[0],
            'exact_completed_boundary_restored':False,'counters_unchanged':True,
            'release_workload':'One RSP s per release; observed save release enters call target. A later s advances PC by 16 bytes; no universal single-instruction guarantee',
            'suffix_replay_attempted':False,'ui_completion':ui,
            'first_boundary_difference':{'field':'pc','requested':pcs[0],'restored':pcs[-1]}}


def audit(path, action=False):
    """Audit an explicit pre-transport packet prefix; never relabel the raw trial."""
    result = load(path/'result.json')
    events = load(path/'rsp-events.json')
    starts = [i for i,e in enumerate(events) if e['direction']=='send' and e['body']=='qSupported']
    require(len(starts)==1 and starts[0]%2==0, 'Missing unique transport prefix boundary')
    prefix_end = starts[0]
    require(result['capture_status']=='pichu_paired_input_capture_pass', 'Prelude not completed')
    with tempfile.TemporaryDirectory(prefix='r21-state-audit-') as temp:
        view=Path(temp)
        projected=dict(result, status=result['capture_status'])
        (view/'result.json').write_text(json.dumps(projected))
        (view/'rsp-events.json').write_text(json.dumps(events[:prefix_end]))
        shutil.copyfile(path/'input.dtm', view/'input.dtm')
        _, summary = audit_transition(view, action)
    summary['capture_audit_projection']={'raw_event_range_half_open':[0,prefix_end],
        'status_taken_from':'capture_status', 'transport_suffix_excluded':True,
        'reason':'Frozen successful-capture auditor has no schema for transport commands; raw files unchanged.'}
    require(result['runner_version'] in ('state-transport-v1','state-transport-v2','state-transport-v3'), 'Unexpected stable runner version')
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
    baseline=load(BASE/'local/gdb-r21/stable-neutral-01/result.json')['samples']
    require(first_difference(result['samples'],baseline[:len(result['samples'])]) is None, 'Prelude differs from accepted neutral')
    summary['accepted_neutral_prefix_all_fields_equal']=True
    if result['status']=='state_transport_observed':
        summary['transport']=validate_transport(result,events,path)
    return result, summary


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trial')
    args=parser.parse_args()
    result,summary=audit(BASE/'local/gdb-r21'/args.trial)
    print(json.dumps({'status':result['status'],'capture_audit':summary,'state_transport':result['state_transport']},indent=2))

if __name__=='__main__':
    main()
