#!/usr/bin/env python3
"""Convert Pichu's default costume hierarchy and Wait1 for the native component."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import struct

from prepare_assets import Archive, convert
from build_setup import costume_strings
from definitions import LOADED_FIGHTERS as FIGHTERS

MAGIC = b'BTTJNT1\0'
NONE = 0xffffffff
# Only the observed ordinary-joint features; reject IK, instances, splines, etc.
# TEXGEN/SPECULAR and the render-pass bits (OPA/XLU/TEXEDGE per joint, bits
# 18-20, and per root, bits 28-30) affect display only; ftParts_80074194 copies
# the per-joint ones for the metal-box display swap. Preserve their bits.
ALLOWED_FLAGS = 0x701d018f


def reserved_parts(common, kind, part_count):
    """Part indices PlCo reserves for the kind's accessory joints (Fighter_804D6540:
    Kirby's copy hats, Link's and Young Link's held equipment). The costume tree
    has no joint for them: ftParts_80074110 leaves them unbound and ftAnim skips
    them until an accessory is attached."""
    table = common.pointer(common.public('ftLoadCommonData') + 20)
    slot = table + kind * 4
    value, = common.read(slot, 'I')
    if not value:
        return []
    if slot not in common.relocations:
        raise ValueError('fighter reserved part table is not relocated')
    descriptor = common.pointer(slot)
    count, = common.read(descriptor + 4, 'i')
    entries = common.pointer(descriptor)
    parts = [common.read(entries + 4 * i, 'B')[0] for i in range(count)]
    # ftParts_8007506C returns 1 << i, so a part's slot must fit the mask.
    if not 0 < count <= 32 or len(set(parts)) != count or max(parts) >= part_count:
        raise ValueError('fighter reserved part table outside its parts')
    return parts


def convert_skeleton(root, fighter='pichu', costume_id=0):
    definition = FIGHTERS[fighter]
    if type(costume_id) is not int or not 0 <= costume_id < len(definition.costumes):
        raise ValueError('unsupported costume')
    motion, metadata = convert(root, fighter)
    costume_path = root / f'Pl{definition.code}{definition.costumes[costume_id]}.dat'
    common_path = root / 'PlCo.dat'
    costume_bytes, common_bytes = costume_path.read_bytes(), common_path.read_bytes()
    costume, common = Archive(costume_bytes), Archive(common_bytes)
    data = common.public('ftLoadCommonData')
    table = common.pointer(data + 16)
    part_desc = common.pointer(table + definition.kind * 4)
    part_count, = common.read(part_desc + 8, 'I')
    reserved = reserved_parts(common, definition.kind, part_count)
    rows, seen = [], set()

    def optional_pointer(slot):
        value, = costume.read(slot, 'I')
        return costume.pointer(slot) if value else 0

    def visit(offset):
        if not offset:
            return NONE
        if offset in seen or len(rows) >= 140:
            raise ValueError('cyclic/shared/excessive joint hierarchy')
        seen.add(offset)
        index = len(rows)
        rows.append(None)
        class_name, flags = costume.read(offset, 'II')
        if class_name or flags & ~ALLOWED_FLAGS or optional_pointer(offset + 60):
            raise ValueError('unsupported joint class, flags, or constraint')
        child = optional_pointer(offset + 8)
        sibling = optional_pointer(offset + 12)
        # Read the display reference for accounting; do not load display assets.
        display = optional_pointer(offset + 16)
        srt = costume.read(offset + 20, '9f')
        bind_offset = optional_pointer(offset + 56)
        bind = costume.read(bind_offset, '12f') if bind_offset else (0.,) * 12
        if not all(math.isfinite(f) for f in (*srt, *bind)) or any(s == 0 for s in srt[3:6]):
            raise ValueError('nonfinite transform or zero bind scale')
        rows[index] = {'offset': offset, 'flags': flags, 'child': visit(child),
                       'next': visit(sibling), 'srt': srt, 'bind': bind,
                       'has_bind': bool(bind_offset), 'display_omitted': bool(display)}
        return index

    visit(costume.public(costume_strings(definition)[1]))
    # The costume tree has a joint for every part but the reserved ones, and a
    # motion animates exactly those while no accessory is attached.
    if (len(rows) + len(reserved) != part_count or len(rows) != metadata['nodes'] or
            rows[0]['next'] != NONE):
        raise ValueError('skeleton/part/motion counts or root structure disagree')
    payload = bytearray(MAGIC + struct.pack('<IIII', len(rows), metadata['tree_type'],
                                          metadata['tree_flags'], len(motion)))
    for row in rows:
        payload += struct.pack('<4I21f', row['flags'], row['child'], row['next'],
                               row['has_bind'], *row['srt'], *row['bind'])
    payload += motion
    metadata = {**metadata, 'scope': 'costume-space skeleton component; no gameplay initialization',
                'joint_count': len(rows), 'part_count': part_count,
                'reserved_parts': bool(reserved), 'reserved_part_indices': reserved,
                'display_references_omitted': sum(r['display_omitted'] for r in rows),
                'inverse_bind_matrices': sum(r['has_bind'] for r in rows),
                'joint_offsets': [r['offset'] for r in rows],
                'assets': {**metadata['assets'], costume_path.name: hashlib.sha256(costume_bytes).hexdigest(),
                           common_path.name: hashlib.sha256(common_bytes).hexdigest()},
                'package_sha256': hashlib.sha256(payload).hexdigest()}
    return bytes(payload), metadata


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--fighter', choices=FIGHTERS, default='pichu')
    parser.add_argument('--costume', type=int, default=0)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        payload, metadata = convert_skeleton(args.root, args.fighter, args.costume)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(payload)
        args.output.with_suffix('.json').write_text(json.dumps(metadata, indent=2) + '\n')
    except (OSError, ValueError, struct.error) as error:
        parser.exit(2, f'skeleton conversion failed: {error}\n')
    print(f"{args.fighter}: {metadata['joint_count']} joints, {metadata['tracks']} tracks")


if __name__ == '__main__':
    main()
