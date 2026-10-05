#!/usr/bin/env python3
"""Check that a newer DTM capture reproduces an older one bit for bit.

A runner version that only adds observed fields must leave every field the
older version observed unchanged: per-tick rows, the startup/setup records, raw
input productions and the endpoint. Fields the newer runner adds (`ADDED`) and
run-specific bookkeeping (times, process/observer addresses, file identities of
the runner itself) are excluded. Exits nonzero on any difference.
"""
import argparse
import json
from pathlib import Path

# Fields a newer runner version adds to each row's gameplay record.
ADDED = {'dtm-gameplay-v5': {'state'}}
# Run- or runner-specific top-level fields that legitimately differ.
RUN_FIELDS = {'trial', 'started_utc', 'finished_utc', 'runner_version', 'script_sha256',
              'capture_request_sha256', 'movie_observer_address', 'listener_before_connect',
              'launch_arguments', 'stable_executable', 'process_id', 'timeout_interrupt',
              'user_directory', 'working_directory', 'temp_directory', 'debugger_connection'}


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def strip(value, added):
    if isinstance(value, dict):
        return {k: strip(v, added) for k, v in value.items() if k not in added}
    if isinstance(value, list):
        return [strip(v, added) for v in value]
    return value


def differences(old, new, added, path=''):
    if type(old) is not type(new):
        return [path]
    if isinstance(old, dict):
        out = []
        for key in sorted(set(old) | set(new)):
            if key not in old or key not in new:
                out.append(f'{path}/{key}')
            else:
                out += differences(old[key], new[key], added, f'{path}/{key}')
        return out
    if isinstance(old, list):
        if len(old) != len(new):
            return [f'{path}[len {len(old)}!={len(new)}]']
        return [d for i, (a, b) in enumerate(zip(old, new)) for d in differences(a, b, added, f'{path}[{i}]')]
    return [] if old == new else [path]


def compare(old_path, new_path):
    old, new = load(old_path), load(new_path)
    added = ADDED.get(new['runner_version'], set())
    rows_old = old['samples']
    rows_new = [dict(row, gameplay={k: v for k, v in row['gameplay'].items() if k not in added})
                for row in new['samples']]
    missing = [i for i, row in enumerate(new['samples'], 1) if not added <= set(row['gameplay'])]
    top_old = {k: v for k, v in old.items() if k not in RUN_FIELDS | {'samples'}}
    top_new = {k: v for k, v in new.items() if k not in RUN_FIELDS | {'samples'}}
    diffs = differences(rows_old, rows_new, added, '/samples') + differences(top_old, top_new, added)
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
