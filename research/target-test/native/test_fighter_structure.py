"""Shared setup/packages and full-reference floors for qualified Pichu/Mario DTM cases."""
import argparse
import copy
import json
import os
import struct
import subprocess
from pathlib import Path
import tempfile
import unittest

from dtm_intake import ROOT, require
from dtm_native import execute_file
import ratchet

# The fireball hit retained from the bounded Mario acceptance slice.
MARIO_HIT_TICK = 165


def ratchet_self_checks(entry, result, tmp):
    """A lowered prefix, a divergence, an unrecorded stop and a foreign case must all fail."""
    # Exercise the checks against this run's own stop, independent of the recorded floor.
    entry = dict(entry, floor=result['matched_prefix'], stop=ratchet.stop_of(result))
    lowered = dict(entry, floor=result['matched_prefix']+1)
    require(ratchet.evaluate(lowered, result), 'prefix below floor was accepted')
    for status in ('gameplay_divergence', 'initialization_mismatch', 'input_alignment_mismatch',
                   'protocol_failure', 'execution_failure', 'matched_interval'):
        diverged = copy.deepcopy(result)
        diverged['status'] = status
        require(ratchet.evaluate(dict(entry, floor=0), diverged), f'{status} was accepted')
    moved = copy.deepcopy(result)
    moved['first_failure']['detail'] = 'native: unsupported scene service: native_other_symbol\n'
    require(ratchet.evaluate(entry, moved), 'changed stop at the floor was accepted')
    guarded = copy.deepcopy(result)
    guarded['first_failure']['detail'] = 'native: unsupported native_other_guard\n'
    require(ratchet.evaluate(entry, guarded), 'different guard message at the floor was accepted')
    if entry['stop']['action'] is not None:
        other_action = copy.deepcopy(result)
        other_action['first_failure']['detail'] = other_action['first_failure']['detail'].replace(
            f"action boundary action={entry['stop']['action']} ", f"action boundary action={entry['stop']['action']+1} ")
        require(ratchet.evaluate(entry, other_action), 'different rejected action at the floor was accepted')
    require(not ratchet.evaluate(dict(entry, floor=result['matched_prefix']-1), moved),
            'progress beyond the floor was rejected')
    foreign = Path(tmp)/'floors.json'
    foreign.write_text(json.dumps(dict(schema=ratchet.SCHEMA, cases=[dict(entry, case_sha256='0'*64)])))
    try:
        ratchet.identity(ratchet.load(foreign)['cases'][0])
    except ValueError as error:
        require('identity' in str(error), f'unexpected identity rejection: {error}')
    else:
        raise AssertionError('floor applied to a different case identity')


def mario_hits(path):
    hits, tick = [], 1
    with Path(path).open() as stream:
        for line in stream:
            if line.startswith('{"stream":"btt.native-stream.v1","event":"tick"'):
                tick = json.loads(line)['tick']+1
            elif '"collisions":[{' in line:
                hits.extend(dict(hit, tick=tick) for hit in json.loads(line)['collisions'])
    return hits


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--compare-executable', type=Path)
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--floors', type=Path, default=ratchet.FLOORS)
    args = parser.parse_args()
    tests = unittest.defaultTestLoader.loadTestsFromName('test_fighter_definitions')
    require(unittest.TextTestRunner().run(tests).wasSuccessful(), 'definition checks failed')
    floors = ratchet.load(args.floors)
    executables = [args.executable] + ([args.compare_executable] if args.compare_executable else [])
    results, failures = [], []
    with tempfile.TemporaryDirectory(prefix='btt-fighter-structure-') as tmp:
        for index, executable in enumerate(executables):
            for entry in floors['cases']:
                path = ratchet.identity(entry)
                name = entry['id']
                output = args.report.parent/(args.report.stem+'-cases')/f'{index}-{name}'
                report = execute_file(path, executable, args.asset_root, output)
                result = report['result']
                failed = ratchet.evaluate(entry, result)
                failures += failed
                results.append(dict(case=name, executable=str(executable), floor=entry['floor'],
                                    raisable=not failed and result['matched_prefix'] > entry['floor'],
                                    result=result, stop=ratchet.stop_of(result), timings=report['timings'],
                                    comparison=str(output/'comparison.json'),
                                    native=str(output/'native.jsonl')))
                if index == 0 and result['first_failure']:
                    ratchet_self_checks(entry, result, tmp)
                if name == 'mario-mario12-50' and not failed:
                    hits = mario_hits(output/'native.jsonl')
                    early = [hit for hit in hits if hit['tick'] <= MARIO_HIT_TICK]
                    require(len(early) == 1 and early[0]['tick'] == MARIO_HIT_TICK and
                            early[0]['projectile_serial'] == 10 and
                            early[0]['target_slot'] == 200 and early[0]['damage'] == 6 and
                            early[0]['owner_player0'], f'Mario fireball hit attribution changed: {hits}')
                    results[-1]['native_hit_attribution'] = early[0]
                    results[-1]['native_hits'] = len(hits)
                    # A valid external stage ID for another course must fail
                    # before the original stage dispatcher indexes its tables.
                    command = list(report['command'])
                    data = bytearray(Path(command[1]).read_bytes())
                    footer = data.index(b'BTTCOR2\0')
                    relocations, params = struct.unpack_from('<II', data, footer+16)
                    body = footer+36+4*relocations
                    stage = struct.unpack_from('>I', data, body+params+0xB0)[0]
                    struct.pack_into('>I', data, body+stage, 49)
                    malformed = Path(tmp)/f'{index}-bad-mario-course.btt'
                    malformed.write_bytes(data)
                    command[1] = str(malformed)
                    command.remove('--validation-stream')
                    rejected = subprocess.run(command, capture_output=True, timeout=30,
                        env=dict(os.environ, ASAN_OPTIONS='detect_leaks=0'))
                    require(rejected.returncode == 2 and b'StageParam identity/count' in rejected.stderr
                            and b'AddressSanitizer' not in rejected.stderr,
                            f'unsafe Mario course identity rejection: {rejected.stderr}')
                if name == 'pichu-pichu11-95':
                    command = list(report['command'])
                    original = Path(command[1]).read_bytes()
                    malformed = Path(tmp)/f'{index}-bad-setup.btt'
                    command[1] = str(malformed)
                    command.remove('--validation-stream')
                    for offset, value in ((8, 8), (12, 0), (16, 40), (20, 1), (24, 1)):
                        data = bytearray(original)
                        struct.pack_into('<I', data, offset, value)
                        malformed.write_bytes(data)
                        rejected = subprocess.run(command, capture_output=True, timeout=30,
                            env=dict(os.environ, ASAN_OPTIONS='detect_leaks=0'))
                        require(rejected.returncode == 2 and
                                b'unsupported simulation setup' in rejected.stderr and
                                b'AddressSanitizer' not in rejected.stderr,
                                f'unsafe setup rejection at byte {offset}: {rejected.stderr}')
    if args.compare_executable:
        for entry in floors['cases']:
            optimized, other = (r for r in results if r['case'] == entry['id'])
            if (optimized['result']['matched_prefix'], optimized['stop']) != (
                    other['result']['matched_prefix'], other['stop']):
                failures.append(f"{entry['id']}: build variants stop differently: "
                                f"{optimized['stop']} at {optimized['result']['matched_prefix']} vs "
                                f"{other['stop']} at {other['result']['matched_prefix']}")
            elif ratchet.native_stream(optimized['native']) != ratchet.native_stream(other['native']):
                failures.append(f"{entry['id']}: build variants emit different native records")
    passed = not failures
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(dict(passed=passed, failures=failures, checks=tests.countTestCases(),
        cross_build_compared=bool(args.compare_executable), floors=str(args.floors), runs=results,
        limits=['Floors bound the continuous matched prefix of each full reference; '
                'ticks after the stop are unsupported, not qualified.',
                'Core, floor and entity state are compared; detailed contact geometry is not qualified.']),
        indent=2)+'\n')
    print(json.dumps(dict(passed=passed, prefixes={r['case']: [r['result']['matched_prefix'], ratchet.describe(r['stop'])]
                                                   for r in results[:len(floors['cases'])]},
                          raisable=sorted({r['case'] for r in results if r['raisable']}),
                          runs=len(results))))
    require(passed, '; '.join(failures))


if __name__ == '__main__':
    main()
