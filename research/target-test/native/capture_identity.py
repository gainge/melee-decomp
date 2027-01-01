#!/usr/bin/env python3
"""Check that a newer DTM capture reproduces an older one bit for bit.

A runner version that only adds observed fields must leave every field the
older version observed unchanged: per-tick rows, the startup/setup records, raw
input productions and the endpoint. Fields the newer runner adds and
run-specific bookkeeping (times, process/observer addresses, file identities of
the runner itself) are excluded. Exits nonzero on any difference.
"""
import argparse
import json
from pathlib import Path

from dtm_intake import read_json

# Run- or runner-specific top-level fields that legitimately differ.
RUN_FIELDS = {'trial', 'started_utc', 'finished_utc', 'runner_version', 'script_sha256',
              'capture_request_sha256', 'movie_observer_address', 'listener_before_connect',
              'launch_arguments', 'stable_executable', 'process_id', 'timeout_interrupt',
              'user_directory', 'working_directory', 'temp_directory', 'debugger_connection', 'executed'}


def load(path):
    return read_json(path)


def differences(old, new, path=''):
    if type(old) is not type(new):
        return [path]
    if isinstance(old, dict):
        out = []
        for key in sorted(set(old) | set(new)):
            if key not in old or key not in new:
                out.append(f'{path}/{key}')
            else:
                out += differences(old[key], new[key], f'{path}/{key}')
        return out
    if isinstance(old, list):
        if len(old) != len(new):
            return [f'{path}[len {len(old)}!={len(new)}]']
        return [d for i, (a, b) in enumerate(zip(old, new)) for d in differences(a, b, f'{path}[{i}]')]
    return [] if old == new else [path]


def compare(old_path, new_path):
    old, new = load(old_path), load(new_path)
    rows_old, rows_new = old['samples'], new['samples']
    added, missing, diffs = [], [], []
    if old['runner_version'] in ('dtm-gameplay-linux-v1', 'dtm-gameplay-linux-v2') and new['runner_version'] in ('dtm-gameplay-linux-v3', 'dtm-gameplay-linux-v4'):
        added = ['damage_protection', 'ibg_instruction']
        # The older runners could only capture the standard match rule.
        if new['gameplay'].pop('ibg_instruction', None) != 0x38600001:
            diffs.append('/gameplay/ibg_instruction')
        for i, row in enumerate(rows_new, 1):
            if row['gameplay']['state'].pop('damage_protection', None) is None:
                missing.append(i)
    if old['runner_version'] != new['runner_version'] == 'dtm-gameplay-linux-v4':
        added.append('cstick_instruction')
        # Nor could any runner before it let the C-stick through.
        if new['gameplay'].pop('cstick_instruction', None) != 0x48000008:
            diffs.append('/gameplay/cstick_instruction')
    for capture in (old, new):
        # Dolphin takes the verified movie and isolated User directory by trial-local path.
        command = capture.get('command', [])
        for flag in ('-m', '-u'):
            if flag in command:
                index = command.index(flag) + 1
                command[index] = Path(command[index]).name
    diffs += differences(rows_old, rows_new, '/samples')
    diffs += differences({k: v for k, v in old.items() if k not in RUN_FIELDS | {'samples'}},
                         {k: v for k, v in new.items() if k not in RUN_FIELDS | {'samples'}})
    return {'old': str(old_path), 'new': str(new_path), 'old_runner': old['runner_version'],
            'new_runner': new['runner_version'], 'rows': [len(rows_old), len(rows_new)],
            'terminal': [old.get('terminal_tick'), new.get('terminal_tick')],
            'added_fields': sorted(added), 'rows_missing_added_fields': missing[:20],
            'differences': diffs[:200], 'difference_count': len(diffs),
            'identical': not diffs and not missing}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--old', type=Path, required=True)
    parser.add_argument('--new', type=Path, required=True)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    report = compare(args.old, args.new)
    text = json.dumps(report, indent=1)
    if args.report:
        args.report.write_text(text + '\n')
    print(text)
    return 0 if report['identical'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
