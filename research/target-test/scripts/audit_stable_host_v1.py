#!/usr/bin/env python3
"""Audit stable host diagnostics independently of gameplay capture schema."""
import argparse
import configparser
import json
import re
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


def audit_host(path, result):
    summary={}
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
        if True:
            require(ini.get('AutoUpdate','UpdateTrack') == '', 'Auto-update enabled')
    listeners = result['listener_before_connect']
    require(listeners and all(x['OwningProcess'] == result['process_id'] and x['LocalPort'] == 55121 for x in listeners), 'Wrong listener owner/port')
    require(result['debugger_connection']['remote'] == '127.0.0.1:55121', 'Not Windows-local debugger connection')
    progress = [json.loads(line) for line in (path/'progress.jsonl').read_text().splitlines()]
    times = [x['utc'] for x in progress]
    require(all(re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{7}Z', t) for t in times), 'Invalid UTC progress timestamp')
    require(times == sorted(times), 'Progress timestamps out of order')
    stages = [x['stage'] for x in progress]
    expected = ['launch_requested','process_started','listener_observed','debugger_connected','navigation_wait','target_test_entry','course_setup','runtime_closed','result_saved']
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
    require(result['runtime_closed'], 'Owned runtime still open')
    return summary
