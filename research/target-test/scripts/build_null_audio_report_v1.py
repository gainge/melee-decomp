#!/usr/bin/env python3
"""Preserve the bounded Null host-output comparison and exact configuration."""
import argparse
import json
from pathlib import Path

from audit_gdb_inputs import BASE, digest, require
from audit_null_audio_v1 import audit
from build_reference_projection_report_v1 import verify_corpus


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trial')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    require(not args.output.exists(), 'Preserve accepted reports')
    evidence, corpus = verify_corpus()
    root = BASE / 'local/gdb-r21' / args.trial
    result, summary = audit(root)
    sources = {
        'AudioCommon.cpp': 'AudioCommon/AudioCommon.cpp',
        'NullSoundStream.cpp': 'AudioCommon/NullSoundStream.cpp',
        'NullSoundStream.h': 'AudioCommon/NullSoundStream.h',
        'SoundStream.h': 'AudioCommon/SoundStream.h',
        'MainSettings.h': 'Core/Config/MainSettings.h',
        'MainSettings.cpp': 'Core/Config/MainSettings.cpp',
        'LogManager.cpp': 'Common/Logging/LogManager.cpp',
    }
    source_root = BASE / 'local/null-audio-sources-v1'
    require('#define BACKEND_NULLSOUND _trans("No Audio Output")' in
            (source_root / 'MainSettings.h').read_text(), 'Wrong pinned backend constant')
    require('return std::make_unique<NullSound>();' in (source_root / 'AudioCommon.cpp').read_text(),
            'Missing pinned Null factory')
    for file in [*root.glob('*.json'), *root.glob('*.jsonl'), *root.glob('*.dtm'),
                 *root.glob('executed-*.ps1'), *root.joinpath('initial-config').glob('*'),
                 root / 'User/Config/Dolphin.ini', root / 'User/Config/Logger.ini',
                 root / 'User/Logs/dolphin.log', *source_root.glob('*')]:
        if file.is_file():
            evidence[str(file.relative_to(BASE))] = digest(file)
    for name in ('run_gdb_null_audio_v1.ps1', 'audit_null_audio_v1.py', 'test_null_audio_v1.py',
                 'build_null_audio_report_v1.py', 'build_reference_projection_report_v1.py',
                 'audit_transition_probe.py', 'audit_stable_host_v1.py'):
        evidence['scripts/' + name] = digest(BASE / 'scripts' / name)
    log = (root / 'User/Logs/dolphin.log').read_text()
    report = {
        'schema_version': 1, 'status': summary['status'], 'trial': args.trial,
        'command_windows': f'& .\\research\\target-test\\scripts\\run_gdb_null_audio_v1.ps1 -Trial {args.trial} -Connected -FixedRTC -CPUCore 1 -MovieName pichu-calibration-v3.dtm -Count 240 -PauseMs 0 -MaxSeconds 600 -StopWaitSeconds 120',
        'prior_corpus_verified': corpus, 'audit': summary,
        'backend_setting': {'section': 'DSP', 'key': 'Backend', 'value': 'No Audio Output'},
        'rejected_configuration_spelling': {'value': 'Null',
            'reason': 'Pinned factory recognizes No Audio Output; unknown backend falls back to the Windows default Cubeb.',
            'evidence_type': 'source interpretation; no deliberate bad-setting runtime trial'},
        'audio_log_lines': log.splitlines(),
        'dolphin_source_revision': 'a9544510468740b77cf06ef28daaa65fe247fd32',
        'source_urls': {name: 'https://raw.githubusercontent.com/dolphin-emu/dolphin/a9544510468740b77cf06ef28daaa65fe247fd32/Source/Core/' + rel
                        for name, rel in sources.items()},
        'result_scope': 'Neutral240 has no terminal result. All 240 full sample records match stable-neutral-01, including every captured input/history, numeric bit, pointer and padding byte.',
        'adoption': 'Use the new Null runner for this validated neutral capture. Port the exact spelling to new runner versions and validate equivalent input/result fixtures before extending the acceptance scope.',
        'limits': ['Single fresh neutral trial versus accepted baseline; active input, route completion and pause-repeat parity under Null remain untested.',
                   'Audio logging is also enabled; equality qualifies this combined setting change in the retained neutral scope.',
                   'Backend selection is inferred from the pinned factory, persisted settings and functioning log with no fallback; host C++ object identity and acoustic output were not measured.',
                   'Silent host output does not remove emulated DSP, prove full observer parity, or establish throughput.',
                   'No system firewall mutation or prompt action; wildcard debugger listener and external host cache limitations remain.'],
        'runtime_closed': result['runtime_closed'], 'evidence_sha256': evidence,
    }
    with args.output.open('x') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    print('Preserved Null audio neutral240 comparison; complete retained sample equality and owned runtime closed.')


if __name__ == '__main__':
    main()
