#!/usr/bin/env python3
"""Build bounded menu-calibration DTM from an explicit poll-index action schedule."""
import argparse
import hashlib
import json
import struct
from pathlib import Path
from make_input_movie import make_movie

BITS = {'-': 0, 'Start': 1, 'A': 2, 'B': 4, 'Down': 128, 'Up': 64}


def build(actions):
    records = [struct.pack('<H6B', 0x4000, 0, 0, 128, 128, 128, 128) for _ in range(10000)]
    occupied = set()
    for action in actions:
        if len(action) not in (3, 7):
            raise ValueError('Action must be [poll, count, button] or include x,y,cx,cy')
        start, count, button = action[:3]
        axes = action[3:] if len(action) == 7 else [128] * 4
        if type(start) is not int or type(count) is not int or not 0 <= start < start + count <= 10000:
            raise ValueError('Invalid poll interval')
        if button not in BITS or any(type(v) is not int or not 0 <= v <= 255 for v in axes):
            raise ValueError('Invalid button or stick byte')
        indices = set(range(start, start + count))
        if occupied & indices:
            raise ValueError('Overlapping action intervals')
        occupied |= indices
        records[start:start + count] = [struct.pack('<H6B', 0x4000 | BITS[button], 0, 0, *axes)] * count
    return make_movie()[:256] + b''.join(records)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--schedule', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists() or args.output.with_suffix('.json').exists():
        parser.error('Preserve existing evidence; choose a new output')
    schedule = json.loads(args.schedule.read_text())
    data = build(schedule['actions'])
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(data)
    report = {'status': 'candidate_requires_runtime_validation', 'actions': schedule['actions'],
              'sha256': hashlib.sha256(data).hexdigest(), 'records': 10000,
              'scope': 'Synthetic poll schedule; header bounds are not measured timing'}
    args.output.with_suffix('.json').write_text(json.dumps(report, indent=2) + '\n')
    print(report['sha256'])


if __name__ == '__main__':
    main()
