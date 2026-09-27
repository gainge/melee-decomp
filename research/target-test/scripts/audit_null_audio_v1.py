#!/usr/bin/env python3
"""Audit the fresh Null-output trial against accepted complete retained samples."""
import argparse
import configparser
import json
from pathlib import Path

from audit_gdb_inputs import BASE, digest, require
from audit_stable_host_v1 import audit_host
from audit_transition_probe import audit as audit_transition, first_difference

BACKEND = 'No Audio Output'


def config(path):
    ini = configparser.ConfigParser(strict=True)
    ini.read_string(path.read_text())
    return ini


def validate_config(initial, control, trial_name, control_name):
    require(initial.get('DSP', 'Backend') == BACKEND, 'Wrong Null backend name')
    require(initial.getboolean('Core', 'DSPHLE'), 'Emulated DSPHLE changed')
    expected = {s: dict(control[s]) for s in control.sections()}
    actual = {s: dict(initial[s]) for s in initial.sections()}
    require(actual.pop('DSP') == {'backend': BACKEND}, 'Additional DSP changes')
    actual['Core']['memcardapath'] = actual['Core']['memcardapath'].replace(trial_name, control_name)
    require(first_difference(expected, actual) is None, 'Config differs beyond backend and trial card path')


def validate_audio_log(log):
    require('Shutting down sound stream' in log and 'Done shutting down sound stream' in log,
            'Missing live audio-category shutdown log')
    require(not any(x in log for x in ('Unknown backend', 'Could not initialize backend',
                                      'Error starting stream.', 'Error stopping stream.')),
            'Audio backend fallback/error')


def audit(path):
    result, capture = audit_transition(path)
    require(result['runner_version'] == 'null-audio-v1' and result['audio_backend_requested'] == BACKEND,
            'Unexpected Null trial')
    require(result['audio_backend_source_revision'] == 'a9544510468740b77cf06ef28daaa65fe247fd32',
            'Wrong Dolphin source revision')
    host = audit_host(path, result)
    control_path = BASE / 'local/gdb-r21/stable-neutral-01'
    report = json.loads((BASE / 'experiments/transition-validation-v1.json').read_text())
    require(digest(control_path / 'result.json') == report['evidence_sha256'][str((control_path / 'result.json').relative_to(BASE))],
            'Accepted neutral control changed')
    control = json.loads((control_path / 'result.json').read_text())
    require(len(result['samples']) == len(control['samples']) == 240, 'Expected full neutral240 comparison')
    require(result['movie_sha256'] == control['movie_sha256'], 'Movie differs')
    diff = first_difference(control['samples'], result['samples'])
    require(diff is None, 'Null-output retained samples differ: ' + str(diff))
    initial = config(path / 'initial-config/Dolphin.ini')
    validate_config(initial, config(control_path / 'initial-config/Dolphin.ini'), path.name, control_path.name)
    final = config(path / 'User/Config/Dolphin.ini')
    require(final.get('DSP', 'Backend') == BACKEND and final.getboolean('Core', 'DSPHLE'),
            'Persisted backend/DSP differs')
    for name in ('DSPThread', 'EnableJIT'):
        require(final.get('DSP', name, fallback=None) ==
                config(control_path / 'User/Config/Dolphin.ini').get('DSP', name, fallback=None),
                'Emulated DSP setting differs: ' + name)
    logger = config(path / 'initial-config/Logger.ini')
    require(logger.getboolean('Options', 'WriteToFile') and logger.getint('Options', 'Verbosity') == 4 and
            logger.getboolean('Logs', 'Audio'), 'Audio logging not enabled')
    log_path = path / 'User/Logs/dolphin.log'
    validate_audio_log(log_path.read_text())
    return result, {'status': 'bounded_null_audio_neutral240_pass', 'capture': capture, 'host': host,
                    'complete_sample_difference': diff, 'rows': 240, 'backend': BACKEND,
                    'selection_evidence': 'Pinned source mapping, initial/persisted setting and active audio log with no fallback/error; host runtime C++ object type was not inspected.',
                    'emulated_dsp_settings_unchanged': True,
                    'additional_logging': 'Audio category to file at Info level; combined backend/logging intervention compared to accepted control.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trial')
    args = parser.parse_args()
    _, summary = audit(BASE / 'local/gdb-r21' / args.trial)
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
