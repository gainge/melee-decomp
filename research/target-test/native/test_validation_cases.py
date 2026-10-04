#!/usr/bin/env python3
"""Phase 1 contracts plus real retained-case adapters on a supplied fresh build."""
import argparse
import hashlib
import json
from pathlib import Path
import unittest

from retained_cases import CASE_IDS, compare_case, load_case
from validate_case import execute
from inventory_pichu import inventory
import test_validation_contracts


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--executable', type=Path, required=True)
    p.add_argument('--asset-root', type=Path, required=True)
    p.add_argument('--report', type=Path, required=True)
    p.add_argument('--compare-executable', type=Path)
    args = p.parse_args()
    if args.report.exists():
        p.error('preserve existing report')
    suite = unittest.defaultTestLoader.loadTestsFromModule(test_validation_contracts)
    units = unittest.TextTestRunner().run(suite)
    if not units.wasSuccessful():
        return 1
    runs, guards = {}, {}
    for name in CASE_IDS:
        case = load_case(name)
        primary = execute(case, args.executable, args.asset_root)
        stdout = primary.pop('native_stdout')
        primary['stdout_sha256'] = hashlib.sha256(stdout.encode()).hexdigest()
        runs[name] = primary
        if args.compare_executable:
            other = execute(case, args.compare_executable, args.asset_root)
            other_stdout = other.pop('native_stdout')
            assert other_stdout == stdout, 'optimized/sanitized observations differ'
            assert other['result']['status'] == 'matched_terminal'
            primary['other_result'] = other['result']
        broken = compare_case(case, 'not json\n', case['document']['endpoint']['tick'])
        assert broken['result']['status'] == 'protocol_failure'
        guards[name + '-malformed'] = broken['result']['status']
        lines = stdout.splitlines()
        # Keep tick groups complete but remove the mandatory terminal marker.
        broken = compare_case(case, '\n'.join(lines[:-1])+'\n', case['document']['endpoint']['tick'])
        assert broken['result']['status'] == 'protocol_failure'
        guards[name + '-terminal'] = broken['result']['status']
        # Geometry lies outside typed core: prove legacy checks still participate.
        if name == CASE_IDS[0]:
            rows = [json.loads(line) for line in lines]
            current = 0
            for row in rows:
                if 'integrated_tick' in row:
                    current = row['integrated_tick']
                if current == 150 and row.get('course_tick'):
                    row['fighter_state']['damage_percent'] += 1
            broken = compare_case(case, '\n'.join(json.dumps(r) for r in rows), 447)
            assert broken['result']['status'] == 'gameplay_divergence', broken['result']
            assert broken['result']['first_failure']['tick'] == 150, broken['result']
            guards['noncore-movement'] = broken['result']['first_failure']
    catalog = inventory(args.executable.parent, with_cases=True)
    assert len(catalog['motion_states']) == 367
    specials = {r['name']: r for r in catalog['motion_states']}
    # Callback status follows the build: a trap exactly when the symbol is one
    # of the build's unresolved (trapped) services.
    traps = set(catalog['build']['unresolved_symbols'])
    for state in catalog['motion_states']:
        for slot, symbol in state['callbacks'].items():
            status = state['callback_implementation'][slot]
            assert (status == 'explicit_trap') == (symbol in traps), (state['name'], slot, status)
    assert specials['ftPk_MS_SpecialSStart']['callbacks']['physics'] != 'NULL'
    passed = all(r['result']['status'] == 'matched_terminal' and r['runtime_succeeded'] for r in runs.values())
    report = {'schema': 'btt.phase1-check.v1', 'passed': passed, 'unit_tests': units.testsRun,
              'cases': runs, 'rejection_checks': guards,
              'inventory': {'states': len(catalog['motion_states']), 'guard_sites': len(catalog['guards']),
                            'work_items': len(catalog['work_items'])}}
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({'passed': passed, 'unit_tests': units.testsRun, 'cases': list(runs)}))
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
