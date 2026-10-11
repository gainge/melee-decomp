#!/usr/bin/env python3
"""Convert one real Wait1 motion into typed host descriptors, preserving streams."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import struct
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'scripts'))
from inspect_fighter_data import Archive  # Existing bounded, big-endian reader.

from definitions import LOADED_FIGHTERS as DEFINITIONS
FIGHTERS = {name: (d.code, d.symbol) for name, d in DEFINITIONS.items()}
# Historical animation-only component; not a registered gameplay setup.
FIGHTERS['falcon'] = ('Ca', 'Captain')
MAGIC = b'BTTANM1\0'


def convert(root, fighter, submotion_id=2):
    code, symbol_kind = FIGHTERS[fighter]
    paths = [root / f'Pl{code}.dat', root / f'Pl{code}AJ.dat']
    core, motion = [p.read_bytes() for p in paths]
    archive = Archive(core)
    fighter_root = archive.public('ftData' + symbol_kind)
    table = archive.pointer(fighter_root + 12)
    # Idle motions are the consecutive ids from Wait1 (2) the Wait choice
    # table names (prepare_wait.py); Peach has four.
    if not 2 <= submotion_id <= 16:
        raise ValueError('unsupported Wait submotion')
    record = table + submotion_id * 24  # Fighter_WaitAnimData.
    symbol = archive.string(archive.pointer(record))
    offset, length = archive.read(record + 4, 'II')
    if not 0 < length <= 0x8000 or offset + length > len(motion):
        raise ValueError('motion segment outside loader bounds')
    segment = motion[offset:offset + length]
    animation = Archive(segment)
    tree = animation.public(symbol)
    kind, flags, duration = animation.read(tree, 'IIf')
    if not math.isfinite(duration) or not 0 < duration <= 10000:
        raise ValueError('invalid motion duration')
    nodes = animation.pointer(tree + 12)
    tracks = animation.pointer(tree + 16)
    counts = []
    for index in range(141):
        count, = animation.read(nodes + index, 'b')
        if count == -1:
            break
        if count < 0 or index == 140:
            raise ValueError('invalid node table')
        counts.append(count)
    if not counts or not 0 < sum(counts) <= 4096:
        raise ValueError('empty or excessive track table')
    output = bytearray(MAGIC + struct.pack('<IIf', len(counts), sum(counts), duration))
    index = 0
    for node, count in enumerate(counts):
        for _ in range(count):
            entry = tracks + 12 * index
            size, start, channel, value_format, slope_format = animation.read(entry, 'HHBBB')
            stream = animation.span(animation.pointer(entry + 8), size)
            if not size or start > 32767:
                raise ValueError('unsupported empty track or signed start frame')
            formats = channel | (value_format << 8) | (slope_format << 16)
            output.extend(struct.pack('<IIII', node, formats, size, start))
            output.extend(stream)
            index += 1
    metadata = {
        'fighter': fighter, 'submotion_id': submotion_id, 'symbol': symbol,
        'tree_type': kind, 'tree_flags': flags, 'duration': duration,
        'nodes': len(counts), 'tracks': index,
        'assets': {p.name: hashlib.sha256(data).hexdigest()
                   for p, data in zip(paths, (core, motion))},
        'segment_sha256': hashlib.sha256(segment).hexdigest(),
        'package_sha256': hashlib.sha256(output).hexdigest(),
        'scope': 'FObj scalar tracks; no skeleton, fighter, course or gameplay initialization',
    }
    return bytes(output), metadata


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--fighter', choices=FIGHTERS, default='pichu')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        payload, metadata = convert(args.root, args.fighter)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(payload)
        args.output.with_suffix('.json').write_text(json.dumps(metadata, indent=2) + '\n')
    except (OSError, ValueError, struct.error) as exc:
        parser.exit(2, f'asset conversion failed: {exc}\n')
    print(json.dumps(metadata, sort_keys=True))


if __name__ == '__main__':
    main()
