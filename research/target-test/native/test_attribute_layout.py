#!/usr/bin/env python3
"""Check every fighter archive's typed attribute float words are finite.

No Dolphin capture or executable is involved: each Pl??.dat character archive
under the asset root is located through its ftData public root. Its common,
item-pickup and vector attribute blocks and its special attributes are read as
big-endian words, and every word that the block's C struct types as float
(attribute_layout.py) must be finite. This is the native load check applied
to the whole cast. A special-attribute struct whose host layout is not
archive words (pointers, doubles) or that has no definition is reported
untyped; a registered fighter must not be. Exits 0 with a skipped report when
the extracted assets are absent.
"""
import argparse
import json
import math
from pathlib import Path
import struct
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / 'research/target-test/scripts'))
import attribute_layout  # noqa: E402
from definitions import FIGHTERS  # noqa: E402
from inspect_fighter_data import Archive  # noqa: E402
from test_command_decode import kinds  # noqa: E402

# ftData pointer slots of each common block (scene_plco.c targets[]).
COMMON_SLOTS = {'common': 0, 'pickup': 16, 'vec2': 20}


def nonfinite(archive, offset, floats):
    bad = []
    for word in floats:
        value, = struct.unpack('>f', archive.data[offset + word:offset + word + 4])
        if not math.isfinite(value):
            bad.append(word)
    return bad


def survey(asset_root):
    known = kinds()
    common = {block: attribute_layout.float_words(*attribute_layout.COMMON[block])
              for block in COMMON_SLOTS}
    results = {}
    for path in sorted(Path(asset_root).glob('Pl??.dat')):
        archive = Archive(path.read_bytes())
        roots = [s for s in archive.info['public_symbols'] if s['name'] in known]
        if len(roots) != 1:
            continue
        root = roots[0]['data_offset']
        kind = known[roots[0]['name']][0]
        row = {'symbol': roots[0]['name'], 'kind': kind, 'nonfinite': {}}
        for block, slot in COMMON_SLOTS.items():
            floats, size = common[block]
            offset = archive.pointer(root + 4 * slot)
            if offset + size > archive.size:
                raise ValueError(f'{path.name}: {block} attributes outside archive')
            row['nonfinite'][block] = nonfinite(archive, offset, floats)
        try:
            struct_name, floats, size = attribute_layout.special_float_words(kind)
        except (attribute_layout.NotWordTyped, ValueError) as error:
            row['special'] = {'untyped': str(error)}
        else:
            offset = archive.pointer(root + 4)
            if offset + size > archive.size:
                raise ValueError(f'{path.name}: special attributes outside archive')
            row['special'] = {'struct': struct_name, 'float_words': len(floats)}
            row['nonfinite']['special'] = nonfinite(archive, offset, floats)
        results[path.name] = row
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--asset-root', type=Path,
                        default=ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--report', type=Path)
    # Build-independent; accepted so the gate can run it like other tests.
    parser.add_argument('--executable', type=Path)
    args = parser.parse_args()
    if not args.asset_root.is_dir():
        report = {'skipped': f'asset root {args.asset_root} absent'}
    else:
        archives = survey(args.asset_root)
        registered = {fighter.kind for fighter in FIGHTERS.values()}
        failures = [name for name, row in archives.items() if any(row['nonfinite'].values())]
        failures += [name for name, row in archives.items()
                     if row['kind'] in registered and 'untyped' in row['special']]
        if len(archives) < 25 or not registered <= {row['kind'] for row in archives.values()}:
            failures.append('fighter archive set incomplete')
        report = {'archives': archives, 'failures': failures,
                  'untyped_special': sorted(name for name, row in archives.items()
                                            if 'untyped' in row['special'])}
    text = json.dumps(report, indent=1)
    if args.report:
        args.report.write_text(text + '\n')
    print(json.dumps({k: v for k, v in report.items() if k != 'archives'}))
    return 1 if report.get('failures') else 0


if __name__ == '__main__':
    sys.exit(main())
