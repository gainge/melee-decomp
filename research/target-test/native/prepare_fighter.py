#!/usr/bin/env python3
"""Add Pichu's common and character attributes to the Wait1 skeleton package."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import struct

from prepare_assets import Archive
from prepare_skeleton import convert_skeleton
from definitions import FIGHTERS

MAGIC = b'BTTJNT2\0'
FOOTER = b'BTTFTR1\0'
ATTR_SIZE = 0x184  # ftCo_DatAttrs in the original 32-bit asset.


def convert_fighter(root, fighter='pichu', costume_id=0):
    definition = FIGHTERS[fighter]
    payload, metadata = convert_skeleton(root, fighter, costume_id)
    character = Archive((root / f'Pl{definition.code}.dat').read_bytes())
    common = Archive((root / 'PlCo.dat').read_bytes())
    char_root = character.public('ftData' + definition.symbol)
    attrs = character.pointer(char_root)
    common_root = common.public('ftLoadCommonData')
    common_data = common.pointer(common_root)
    # The struct contains 32-bit scalar words followed by a byte mask. Convert
    # the words for the host instead of copying big-endian DAT bytes as floats.
    words = character.read(attrs, f'{(ATTR_SIZE - 4) // 4}I')
    tail = character.span(attrs + ATTR_SIZE - 4, 4)
    model_scale, = character.read(attrs + 0x8C, 'f')
    shield, = common.read(common_data + 0x260, 'f')
    deadzone, = common.read(common_data, 'f')
    flatzone_scale, = common.read(common_data + 0x7E4, 'f')
    if not all(math.isfinite(v) for v in (model_scale, shield, deadzone, flatzone_scale)):
        raise ValueError('nonfinite fighter initialization attribute')
    if model_scale <= 0 or shield <= 0 or not 0 <= deadzone <= 1 or flatzone_scale <= 0:
        raise ValueError('fighter initialization attribute outside supported bounds')
    # Validate that the asset motion slot used by the skeleton is Wait1.
    wait_table = character.pointer(char_root + 12)
    wait_name = character.string(character.pointer(wait_table + 2 * 24))
    if wait_name != metadata['symbol']:
        raise ValueError('Wait1 motion does not match character data')
    payload = MAGIC + payload[8:] + FOOTER + struct.pack('<3f', shield, deadzone,
                                                        flatzone_scale)
    payload += struct.pack(f'<{len(words)}I', *words) + tail
    metadata = {**metadata, 'scope': 'ground-facing Wait1 pose with fighter attributes; no action callbacks',
                'fighter_data': {'character_root': char_root, 'attributes_offset': attrs,
                                 'attributes_size': ATTR_SIZE, 'model_scaling': model_scale,
                                 'common_root': common_root, 'common_data_offset': common_data,
                                 'start_shield_health': shield,
                                 'horizontal_stick_deadzone': deadzone,
                                 'flatzone_scale_z': flatzone_scale,
                                 'idle_motion_state': 14, 'wait1_submotion': 2},
                'package_sha256': hashlib.sha256(payload).hexdigest()}
    return payload, metadata


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--fighter', choices=FIGHTERS, default='pichu')
    parser.add_argument('--costume', type=int, default=0)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        payload, metadata = convert_fighter(args.root, args.fighter, args.costume)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(payload)
        args.output.with_suffix('.json').write_text(json.dumps(metadata, indent=2) + '\n')
    except (OSError, ValueError, struct.error) as error:
        parser.exit(2, f'fighter conversion failed: {error}\n')
    print(f"{args.fighter}: {metadata['joint_count']} joints, Wait1, fighter attributes")


if __name__ == '__main__':
    main()
