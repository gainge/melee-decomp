#!/usr/bin/env python3
"""Decode every fighter archive's motion-row scripts with the native decoder.

No Dolphin capture is involved: each Pl??.dat character archive under the
asset root is located through its ftData public root, every motion row's
script is decoded by the simulator's own decoder (command-decode-test), and
each goto/subroutine target word is checked against the archive relocation
table. Decoding a script establishes its layout, not its gameplay support.
Exits 0 with a skipped report when the extracted assets are absent.
"""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / 'research/target-test/scripts'))
from inspect_fighter_data import Archive  # noqa: E402


def kinds():
    """Map ftData public names to fighter kinds and their motion-row counts."""
    ftdata = (ROOT / 'src/melee/ft/ftdata.c').read_text()
    onload = ftdata[ftdata.index('HSD_GObjEvent ftData_OnLoad['):]
    prefixes = re.findall(r'(ft\w\w)_Init_OnLoad', onload[:onload.index('};')])
    table = ftdata[ftdata.index('ftData_UnkCountStruct ftData_Table_Unk0['):]
    counts = [int(c) for c in re.findall(r'\{\s*0,\s*(\d+)\s*\}', table[:table.index('};')])]
    if len(prefixes) != len(counts):
        raise ValueError('fighter kind tables disagree')
    names = {}
    for path in (ROOT / 'src/melee/ft/kinds').rglob('*.c'):
        for prefix, name in re.findall(r'char (ft\w\w)_Init_DataName\[\] = "(\w+)";', path.read_text()):
            names[name] = prefix
    return {name: (prefixes.index(prefix), counts[prefixes.index(prefix)])
            for name, prefix in names.items() if prefix in prefixes}


def survey(executable, asset_root):
    known = kinds()
    results = {}
    for path in sorted(Path(asset_root).glob('Pl??.dat')):
        archive = Archive(path.read_bytes())
        roots = [s for s in archive.info['public_symbols'] if s['name'] in known]
        if len(roots) != 1:
            continue
        name = roots[0]['name']
        kind, count = known[name]
        table = archive.pointer(roots[0]['data_offset'] + 0xC)
        offsets, invalid, empty = [], [], []
        for row in range(count):
            slot = table + row * 24 + 12
            value, = archive.read(slot, 'I')
            # A null row script means the state runs no commands.
            if value == 0 and slot not in archive.relocations:
                empty.append(row)
            elif slot not in archive.relocations or value >= archive.size:
                invalid.append(row)
            offsets.append(value)
        run = subprocess.run([str(executable), str(path), '32', str(archive.size)],
                             input=' '.join(map(str, offsets)), capture_output=True,
                             text=True, timeout=120)
        if run.returncode:
            raise RuntimeError(f'{path.name}: decoder driver failed: {run.stderr.strip()}')
        report = json.loads(run.stdout)
        failures = [r for r in report['rows'] if r['error']]
        # Nonzero targets must be relocated pointers; zero targets must not be,
        # which is what lets the decoder read an unrelocated zero as NULL.
        targets = {w: archive.read(w, 'I')[0] for w in report['pointer_words']}
        unrelocated = [w for w, v in targets.items() if (v != 0) != (w in archive.relocations)]
        null_targets = [w for w, v in targets.items() if v == 0]
        results[path.name] = {
            'symbol': name, 'kind': kind, 'rows': count,
            'invalid_row_pointers': invalid, 'empty_rows': empty,
            'null_command_targets': null_targets,
            'row_failures': failures, 'combined_error': report['combined_error'],
            'pointer_words': len(report['pointer_words']),
            'unrelocated_pointer_words': unrelocated,
            'opcodes': {int(k): v for k, v in report['opcodes'].items()},
        }
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, help='command-decode-test binary')
    parser.add_argument('--build-dir', type=Path, help='build directory containing command-decode-test')
    parser.add_argument('--asset-root', type=Path,
                        default=ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    executable = args.executable or (args.build_dir / 'command-decode-test' if args.build_dir else None)
    if not executable or not executable.is_file():
        parser.error('a built command-decode-test is required (--executable or --build-dir)')
    args.report.parent.mkdir(parents=True, exist_ok=True)
    if not args.asset_root.is_dir() or not any(args.asset_root.glob('Pl??.dat')):
        report = {'schema': 'btt.command-decode.v1', 'skipped': True,
                  'reason': f'no extracted fighter archives under {args.asset_root}'}
        args.report.write_text(json.dumps(report, indent=1) + '\n')
        print(json.dumps(report))
        return
    results = survey(executable, args.asset_root)
    opcodes = {}
    for result in results.values():
        for op, n in result['opcodes'].items():
            opcodes[op] = opcodes.get(op, 0) + n
    failing = {name: r for name, r in results.items()
               if r['row_failures'] or r['combined_error'] or r['invalid_row_pointers']
               or r['unrelocated_pointer_words']}
    summary = {
        'schema': 'btt.command-decode.v1', 'skipped': False,
        'archives': len(results), 'rows': sum(r['rows'] for r in results.values()),
        'failing_archives': sorted(failing),
        'failure_messages': sorted({f['error'] for r in results.values() for f in r['row_failures']}
                                   | {r['combined_error'] for r in results.values() if r['combined_error']}),
        'opcode_command_counts': dict(sorted(opcodes.items())),
        'opcodes_never_present': [op for op in range(59) if op not in opcodes],
        'archives_detail': results,
    }
    args.report.write_text(json.dumps(summary, indent=1) + '\n')
    print(json.dumps({k: summary[k] for k in ('archives', 'rows', 'failing_archives',
                                               'failure_messages', 'opcodes_never_present')}))
    if failing:
        raise SystemExit('fighter command decoding failed: ' + ', '.join(sorted(failing)))


if __name__ == '__main__':
    main()
