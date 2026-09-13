#!/usr/bin/env python3
"""Add a single X interval to the accepted neutral gameplay suffix (poll units)."""
import argparse
import hashlib
import json
import struct
from pathlib import Path

BASE_SHA256 = 'e971428038fd018cdbb9a23388311b963e966430a80ce48200c15095ef449035'
NEUTRAL = struct.pack('<H6B', 0x4000, 0, 0, 128, 128, 128, 128)
X = struct.pack('<H6B', 0x4008, 0, 0, 128, 128, 128, 128)


def build(base, poll, count):
    if hashlib.sha256(base).hexdigest() != BASE_SHA256:
        raise ValueError('Accepted navigation movie hash required')
    if not (type(poll) is int and type(count) is int and 3612 <= poll < poll + count <= 10000):
        raise ValueError('Bounded post-Start poll interval required')
    begin, end = 256 + 8 * poll, 256 + 8 * (poll + count)
    if base[begin:end] != NEUTRAL * count:
        raise ValueError('Non-neutral base interval')
    return base[:begin] + X * count + base[end:]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', type=Path, required=True)
    parser.add_argument('--poll', type=int, required=True)
    parser.add_argument('--count', type=int, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists() or args.output.with_suffix('.json').exists():
        parser.error('Preserve existing evidence')
    data = build(args.base.read_bytes(), args.poll, args.count)
    args.output.write_bytes(data)
    args.output.with_suffix('.json').write_text(json.dumps({
        'schema_version': 1, 'status': 'candidate_requires_consumed_input_alignment',
        'base_sha256': BASE_SHA256, 'sha256': hashlib.sha256(data).hexdigest(),
        'action': {'button': 'X', 'dtm_bits': '0x0008', 'poll': args.poll, 'count': args.count},
        'prefix_preserved_through_poll_exclusive': args.poll,
        'scope': 'Poll schedule only; infer gameplay timing exclusively from captured consumed raw input'
    }, indent=2) + '\n')


if __name__ == '__main__':
    main()
