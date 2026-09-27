#!/usr/bin/env python3
"""Pinned controller boundary candidates; coverage is determined from consumption."""
import argparse
import hashlib
import json
import struct
from pathlib import Path

BASE_HASH = 'e971428038fd018cdbb9a23388311b963e966430a80ce48200c15095ef449035'
FIRST_POLL = 3900
COUNT = 240
AXES = (0, 1, -1, 29, -29, 30, -30, 31, -31, 79, -79, 80, -80, 81, -81, 127, -128)


def cases():
    out = []
    def add(label, axes=(0, 0, 0, 0), triggers=(0, 0), button=0, ticks=1):
        out.append({'label': label, 'axes': list(axes), 'triggers': list(triggers),
                    'button': button, 'candidate_ticks': ticks})
    for axis, name in enumerate(('main_x', 'main_y', 'c_x', 'c_y')):
        for value in AXES:
            axes = [0] * 4
            axes[axis] = value
            add(f'{name}_{value}', axes)
        add(name + '_release')
    for axis, name in enumerate(('analog_l', 'analog_r')):
        for value in (0, 1, 139, 140, 141, 255):
            triggers = [0, 0]
            triggers[axis] = value
            add(f'{name}_{value}', triggers=triggers)
        add(name + '_release')
    add('b_hold_60', button=512, ticks=60)
    add('b_release', ticks=10)
    return out


def build(data):
    if hashlib.sha256(data).hexdigest() != BASE_HASH:
        raise ValueError('Pinned neutral calibration movie required')
    out = bytearray(data)
    poll = FIRST_POLL
    entries = []
    for entry in cases():
        flags = 0x4000 | (4 if entry['button'] == 512 else 0)
        record = struct.pack('<H6B', flags, *entry['triggers'], *(v + 128 for v in entry['axes']))
        stop = poll + 2 * entry['candidate_ticks']
        out[256 + 8 * poll:256 + 8 * stop] = record * (stop - poll)
        entries.append(entry | {'poll_first': poll, 'poll_stop': stop, 'record': record.hex()})
        poll = stop
    return bytes(out), {'schema_version': 1, 'status': 'conditioning_candidate_requires_runtime_coverage',
        'base_sha256': BASE_HASH, 'movie_sha256': hashlib.sha256(out).hexdigest(),
        'first_changed_poll': FIRST_POLL, 'last_scheduled_poll_exclusive': poll,
        'count': COUNT, 'cases': entries,
        'scope': 'Original navigation and neutral prefix through candidate84. Cardinal main/C-stick '
                 'and analog trigger boundaries followed by B hold/release. Two-poll plateaus '
                 'are candidates; audit actual consumed coverage without assuming universal tick alignment. '
                 'Diagonal and fighter-level threshold qualification remain separate.'}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--base', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    if a.output.exists() or a.output.with_suffix('.json').exists():
        raise ValueError('Preserve movie/recipe versions')
    data, recipe = build(a.base.read_bytes())
    a.output.write_bytes(data)
    a.output.with_suffix('.json').write_text(json.dumps(recipe, indent=2) + '\n')
    print(recipe['movie_sha256'])


if __name__ == '__main__':
    main()
