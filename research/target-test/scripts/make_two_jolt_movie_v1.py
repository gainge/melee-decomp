#!/usr/bin/env python3
"""Candidate post-T3 standing specials; consumed timing must be runtime-verified."""
import argparse
import hashlib
import json
import struct
from pathlib import Path

BASE_HASH = 'd4bf9f0099daabd6253ac24a4188e2d84ceeb7401d9645dae500e21df1d17836'
FIRST_TICK = 177
FIRST_POLL = 4083
COUNT = 300
SPECIAL_TICKS = (178, 238)


def build(data):
    if hashlib.sha256(data).hexdigest() != BASE_HASH:
        raise ValueError('Pinned aligned route required')
    out = bytearray(data)
    changes = []
    for tick in range(FIRST_TICK, COUNT + 1):
        record = struct.pack('<H6B', 0x4000 | (4 if tick in SPECIAL_TICKS else 0),
                             0, 0, 128, 128, 128, 128)
        for poll in range(FIRST_POLL + 2 * (tick - FIRST_TICK),
                          FIRST_POLL + 2 * (tick - FIRST_TICK) + 2):
            off = 256 + 8 * poll
            before = data[off:off + 8]
            if len(before) != 8:
                raise ValueError('Candidate outside existing movie')
            out[off:off + 8] = record
            if before != record:
                changes.append({'poll': poll, 'before': before.hex(), 'after': record.hex()})
    return bytes(out), {
        'schema_version': 1, 'status': 'two_jolt_candidate_requires_runtime_validation',
        'base_sha256': BASE_HASH, 'movie_sha256': hashlib.sha256(out).hexdigest(),
        'changes': changes, 'first_replaced_poll': FIRST_POLL,
        'candidate_special_ticks': list(SPECIAL_TICKS), 'count': COUNT,
        'prefix_expected_through_completed': FIRST_TICK - 1,
        'scope': 'Remove the post-T3 dash input from candidate tick177; neutral axes throughout '
                 'the suffix, B178/238. Original Pichu SpecialN figatree declares 58 frames; '
                 '60 ticks between presses is a candidate, not a proven action duration. '
                 'Validate consumed inputs, action recovery, both item births and survival. '
                 'Two polls/tick is fixture-specific and must be checked against consumption.'}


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
