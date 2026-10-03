"""Shared setup/packages, Pichu walking and Mario's first fireball target hit."""
import argparse
import json
import os
import struct
import subprocess
from pathlib import Path
import tempfile
import unittest

from dtm_intake import ROOT, require
from dtm_native import execute_file, load_case_file


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--compare-executable', type=Path)
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    tests = unittest.defaultTestLoader.loadTestsFromName('test_fighter_definitions')
    require(unittest.TextTestRunner().run(tests).wasSuccessful(), 'definition checks failed')
    mario, reference = load_case_file(ROOT/'research/target-test/local/phase5/mario-through165-case/case.json')
    require(mario['origin']['setup']['fighter'] == 0 and len(reference['observations']) == 165,
            'Mario bounded reference unavailable')
    results = []
    with tempfile.TemporaryDirectory(prefix='btt-fighter-structure-') as tmp:
        for index, executable in enumerate([args.executable] +
                                          ([args.compare_executable] if args.compare_executable else [])):
            for name, length in (('pichu11-95', 111), ('pichu21-90', 111), ('mario', 165)):
                path = ROOT/f'research/target-test/local/phase5/{name}-through{length}-case/case.json'
                output = args.report.parent/(args.report.stem+'-cases')/f'{index}-{name}'
                report = execute_file(path, executable, args.asset_root, output)
                result = report['result']
                require(result['status'] == 'matched_interval' and result['matched_prefix'] == length,
                        f'{name} gameplay mismatch: {result}')
                results.append(dict(case=name, executable=str(executable), result=result,
                                    timings=report['timings'], comparison=str(output/'comparison.json')))
                if name == 'mario':
                    hits = []
                    with (output/'native.jsonl').open() as stream:
                        for line in stream:
                            if '"collisions":[{' in line:
                                hits.extend(json.loads(line)['collisions'])
                    require(len(hits) == 1 and hits[0]['projectile_serial'] == 10 and
                            hits[0]['target_slot'] == 200 and hits[0]['damage'] == 6 and
                            hits[0]['owner_player0'], f'Mario fireball hit attribution changed: {hits}')
                    results[-1]['native_hit_attribution'] = hits[0]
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
                if name == 'pichu11-95':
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
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(dict(passed=True, checks=tests.countTestCases(),
        runs=results, limits=['Mario support is bounded through the first fireball target hit at165.',
            'Core, floor and entity state are compared; detailed contact geometry is not qualified.']), indent=2)+'\n')
    print(json.dumps(dict(passed=True, walking_prefix=111, mario_prefix=165, runs=len(results))))


if __name__ == '__main__':
    main()
