#!/usr/bin/env python3
"""Full-reference regression floors for qualified DTM cases.

Each case runs its complete qualified reference. A floor is the minimum matched
prefix; the run may stop only at an explicit unsupported native path (or match
its terminal endpoint). Divergence, mismatch, protocol and execution failures
fail regardless of prefix. Floors are raised only by the explicit `raise`
command from a passing two-build fighter_structure report, never lowered.
`add` registers a newly qualified case at floor 0 with the stop of a
comparison report, which must be a passing stop. `migrate` rebinds a floor to a re-captured reference of the same recording
whose earlier observations are bit-identical (capture_identity.py); the floor
and stop carry over and the next gate must still meet them.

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
def passing(status, endpoint):
    """An explicit unsupported path, or a match of the case's whole interval: its
    terminal tick, or every tick of a bounded case (a calibration's neutral run)."""
    whole = 'matched_interval' if endpoint['kind'] == 'bounded' else 'matched_terminal'
    return status in ('unsupported_native_path', whole)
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
    require(case['id'] == entry['id'] and case['origin']['setup'] == entry['setup'] and
            all(case['origin']['initialization'].get(mode, False) is entry.get(mode, False) for mode in ('ibg', 'cstick', 'rng_codes')),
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
    if not passing(status, entry['endpoint']):
        return [f"{entry['id']}: {status} at tick {stop['tick']} "
                f"(field {(result['first_failure'] or {}).get('field')}); only an explicit "
                f"unsupported native path or a whole-interval match is acceptable"]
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


def native_stream_sha256(path):
    """Digest of native_stream: equal digests mean equal records, so each run can
    hash its own stream and builds compare without reparsing both."""
    canonical = json.dumps(native_stream(path), sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(canonical.encode()).hexdigest()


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


def add(case_file, comparison_path, floors_path=FLOORS):
    """Register a qualified case at floor 0, stopping where the comparison stopped."""
    data = load(floors_path)
    # Absolute without resolving: local/ is a symlink out of the checkout.
    path = Path(case_file).absolute()
    case = json.loads(path.read_text())
    result = json.loads(Path(comparison_path).read_text())['result']
    require(all(e['id'] != case['id'] for e in data['cases']), f"{case['id']}: floor entry exists")
    require(result.get('case_id') == case['id'], 'comparison report is for another case')
    require(passing(result['status'], case['endpoint']),
            f"{case['id']}: {result['status']} is not a passing stop; fix it before registering")
    reference = next(a for a in case['artifacts'] if a['role'] == 'boundary_observations')
    entry = dict(id=case['id'], case_file=str(path.relative_to(ROOT)), setup=case['origin']['setup'],
                 case_sha256=sha256(path), reference_sha256=reference['sha256'],
                 endpoint=case['endpoint'], floor=0, stop=stop_of(result), measured_build=[])
    entry.update({mode: True for mode in ('ibg', 'cstick', 'rng_codes') if case['origin']['initialization'].get(mode)})
    data['cases'].append(entry)
    identity(entry)
    Path(floors_path).write_text(json.dumps(data, indent=2)+'\n')
    return dict(id=entry['id'], floor=0, stop=entry['stop'])


def migrate(case_id, case_file, floors_path=FLOORS):
    """Rebind a floor to a re-qualified case whose reference reproduces the old one."""
    import capture_identity
    data = load(floors_path)
    entry = next((e for e in data['cases'] if e['id'] == case_id), None)
    require(entry is not None, f'{case_id}: no floor entry')
    old_case = json.loads(identity(entry).read_text())
    # Absolute without resolving: local/ is a symlink out of the checkout.
    path = Path(case_file).absolute()
    case = json.loads(path.read_text())
    require(case['id'] == entry['id'] and case['origin']['setup'] == entry['setup'] and
            all(case['origin']['initialization'].get(mode, False) is entry.get(mode, False) for mode in ('ibg', 'cstick', 'rng_codes')) and
            case['endpoint'] == entry['endpoint'], f'{case_id}: migrated case id/setup/endpoint differs')
    reference = lambda c: next(a for a in c['artifacts'] if a['role'] == 'boundary_observations')
    old_fields = {r['field'] for r in old_case['requirements']}
    require(old_fields <= {r['field'] for r in case['requirements']}, f'{case_id}: migrated case drops required fields')
    check = capture_identity.compare(reference(old_case)['path'], reference(case)['path'])
    require(check['identical'], f"{case_id}: re-captured reference differs from the floor's reference")
    previous = dict(case_file=entry['case_file'], case_sha256=entry['case_sha256'],
                    reference_sha256=entry['reference_sha256'])
    entry.update(case_file=str(path.relative_to(ROOT)), case_sha256=sha256(path),
                 reference_sha256=reference(case)['sha256'])
    Path(floors_path).write_text(json.dumps(data, indent=2)+'\n')
    return dict(id=case_id, floor=entry['floor'], previous=previous,
                added_fields=sorted({r['field'] for r in case['requirements']} - old_fields))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    show = commands.add_parser('show', help='print floors and verify case/reference identities')
    show.add_argument('--floors', type=Path, default=FLOORS)
    up = commands.add_parser('raise', help='record floors from a passing fighter_structure report')
    up.add_argument('--report', type=Path, required=True)
    up.add_argument('--floors', type=Path, default=FLOORS)
    new = commands.add_parser('add', help='register a qualified case at floor 0 from a comparison report')
    new.add_argument('--case-file', type=Path, required=True)
    new.add_argument('--comparison', type=Path, required=True)
    new.add_argument('--floors', type=Path, default=FLOORS)
    move = commands.add_parser('migrate', help='rebind a floor to a bit-identical re-captured reference')
    move.add_argument('--id', required=True)
    move.add_argument('--case-file', type=Path, required=True)
    move.add_argument('--floors', type=Path, default=FLOORS)
    args = parser.parse_args()
    if args.command == 'add':
        print(json.dumps(add(args.case_file, args.comparison, args.floors), indent=2))
    elif args.command == 'migrate':
        print(json.dumps(migrate(args.id, args.case_file, args.floors), indent=2))
    elif args.command == 'show':
        for entry in load(args.floors)['cases']:
            identity(entry)
            print(json.dumps(dict(id=entry['id'], floor=entry['floor'], stop=entry['stop'])))
    else:
        print(json.dumps(dict(changes=raise_floors(args.report, args.floors)), indent=2))


if __name__ == '__main__':
    main()
