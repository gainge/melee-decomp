#!/usr/bin/env python3
"""Full-reference regression floors for qualified DTM cases.

Each case runs its complete qualified reference. A floor is the minimum matched
prefix; the run may stop only at an explicit unsupported native path (or match
its terminal endpoint). Divergence, mismatch, protocol and execution failures
fail regardless of prefix. Floors are raised only by the explicit `raise`
command from a passing two-build fighter_structure report, never lowered.

A stop is identified by category, tick, unsupported service symbol, the native
failure message and the requested action of a rejected transition. Symbol,
message and action are null when the native diagnostics do not provide them.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re

from dtm_intake import ROOT, require

FLOORS = Path(__file__).resolve().parent/'coverage/ratchet-floors.json'
SCHEMA = 'btt.ratchet-floors.v2'
STOP_IDENTITY = ('category', 'symbol', 'message', 'action')
PASSING = ('unsupported_native_path', 'matched_terminal')
STOP_CHANGE = 'record it with `ratchet.py raise`'


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(path=FLOORS):
    data = json.loads(Path(path).read_text())
    require(data.get('schema') == SCHEMA and isinstance(data.get('cases'), list), 'invalid ratchet floor file')
    ids = [c['id'] for c in data['cases']]
    require(len(ids) == len(set(ids)), 'duplicate ratchet case id')
    return data


def identity(entry):
    """Floors apply only to the exact case file and Dolphin reference they were measured on."""
    path = ROOT/entry['case_file']
    case = json.loads(path.read_text())
    references = [a['sha256'] for a in case['artifacts'] if a['role'] == 'boundary_observations']
    require(case['id'] == entry['id'] and case['origin']['setup'] == entry['setup'],
            f"{entry['id']}: case id/setup differs from its floor entry")
    require(sha256(path) == entry['case_sha256'] and references == [entry['reference_sha256']],
            f"{entry['id']}: case or reference identity differs from its floor; re-qualify explicitly")
    return path


def stop_of(result):
    failure = result['first_failure'] or {}
    lines = [line[len('native: '):] for line in (failure.get('detail') or '').splitlines()
             if line.startswith('native: ')]
    # Context lines surround the native_fail message; they are not the guard identity.
    messages = [line for line in lines if not line.startswith(('action boundary ', 'active proc '))]
    boundary = next((line for line in lines if line.startswith('action boundary ')), '')
    symbol = re.fullmatch(r'unsupported scene service: (\S+)', messages[-1]) if messages else None
    action = re.match(r'action boundary action=(-?\d+)\b', boundary)
    return dict(category=result['status'], tick=failure.get('tick'), symbol=symbol and symbol[1],
                message=messages[-1] if messages else None, action=action and int(action[1]))


def describe(stop):
    return ' '.join(str(stop[k]) for k in ('category', 'symbol', 'message') if stop.get(k)) + (
        f" (action {stop['action']})" if stop.get('action') is not None else '')


def evaluate(entry, result):
    """Return a list of failure messages; empty means the floor holds."""
    status, prefix, stop = result['status'], result['matched_prefix'], stop_of(result)
    if status not in PASSING:
        return [f"{entry['id']}: {status} at tick {stop['tick']} "
                f"(field {(result['first_failure'] or {}).get('field')}); only an explicit "
                f"unsupported native path or terminal match is acceptable"]
    if prefix < entry['floor']:
        return [f"{entry['id']}: matched prefix {prefix} is below floor {entry['floor']} "
                f"(stopped at {stop['tick']}: {describe(stop)})"]
    if prefix == entry['floor'] and any(stop[k] != entry['stop'].get(k) for k in STOP_IDENTITY):
        return [f"{entry['id']}: at floor {prefix} the stop changed from "
                f"{describe(entry['stop'])} to {describe(stop)}; record it with `ratchet.py raise`"]
    return []


def native_stream(path):
    """Native records without wall-clock fields, for cross-build comparison."""
    def strip(value):
        if isinstance(value, dict):
            return {k: strip(v) for k, v in value.items() if not k.endswith('_seconds')}
        if isinstance(value, list):
            return [strip(v) for v in value]
        return value
    with Path(path).open() as stream:
        # A native failure envelope starts on its own line (host.c native_fail).
        return [strip(json.loads(line)) for line in stream if line.strip()]


def build_tree(executable):
    """Source-tree identity of the build that measured a floor (dirty builds included)."""
    report = json.loads((Path(executable).parent/'build-report.json').read_text())
    return dict(sanitized=report.get('sanitized'), tree=report.get('tree') or {'revision': report.get('revision')})


def raise_floors(report_path, floors_path=FLOORS):
    report = json.loads(Path(report_path).read_text())
    # A changed stop at an unchanged floor fails the gate until it is recorded
    # here; every other check in the report must have passed.
    failures = report.get('failures') or []
    recordable = report.get('passed') is True or (
        failures and all(STOP_CHANGE in failure for failure in failures))
    require(recordable and report.get('cross_build_compared') is True,
            'raise requires a passing fighter_structure report with optimized and sanitized runs')
    data = load(floors_path)
    changes = []
    for entry in data['cases']:
        identity(entry)
        runs = [r for r in report['runs'] if r['case'] == entry['id']]
        require(len(runs) == 2, f"{entry['id']}: report lacks both build variants")
        results = [r['result'] for r in runs]
        require(all(not [m for m in evaluate(entry, r) if STOP_CHANGE not in m] for r in results),
                f"{entry['id']}: report run fails its floor")
        require(results[0]['matched_prefix'] == results[1]['matched_prefix'] and
                stop_of(results[0]) == stop_of(results[1]), f"{entry['id']}: build variants disagree")
        prefix, stop = results[0]['matched_prefix'], stop_of(results[0])
        if prefix != entry['floor'] or stop != entry['stop']:
            changes.append(dict(id=entry['id'], floor=[entry['floor'], prefix],
                                stop=[entry['stop'], stop]))
            entry.update(floor=prefix, stop=stop, measured_build=[build_tree(r['executable']) for r in runs])
    Path(floors_path).write_text(json.dumps(data, indent=2)+'\n')
    return changes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    show = commands.add_parser('show', help='print floors and verify case/reference identities')
    show.add_argument('--floors', type=Path, default=FLOORS)
    up = commands.add_parser('raise', help='record floors from a passing fighter_structure report')
    up.add_argument('--report', type=Path, required=True)
    up.add_argument('--floors', type=Path, default=FLOORS)
    args = parser.parse_args()
    if args.command == 'show':
        for entry in load(args.floors)['cases']:
            identity(entry)
            print(json.dumps(dict(id=entry['id'], floor=entry['floor'], stop=entry['stop'])))
    else:
        print(json.dumps(dict(changes=raise_floors(args.report, args.floors)), indent=2))


if __name__ == '__main__':
    main()
