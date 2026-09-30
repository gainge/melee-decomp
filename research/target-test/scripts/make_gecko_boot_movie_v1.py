#!/usr/bin/env python3
"""Derive a boot-to-BTT candidate from the retained successful Pichu DTM."""
import argparse
import hashlib
import json
from pathlib import Path

BASE_SHA256 = 'd4bf9f0099daabd6253ac24a4188e2d84ceeb7401d9645dae500e21df1d17836'
NEUTRAL = bytes.fromhex('0040000080808080')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--shift', type=int, default=1000)
    parser.add_argument('--gameplay-delay', type=int, default=14)
    parser.add_argument('--boot-neutral', action='store_true')
    args = parser.parse_args()
    if args.output.exists() or args.output.with_suffix('.json').exists():
        parser.error('Preserve existing movies and recipes')
    base = args.base.read_bytes()
    if hashlib.sha256(base).hexdigest() != BASE_SHA256:
        parser.error('Retained aligned Pichu route required')
    if base[:10] != b'DTM\x1aGALE01' or base[12] or base[137]:
        parser.error('Cold boot with external runtime settings required')
    if not 0 <= args.shift <= 2000:
        parser.error('Shift must leave the CSS suffix intact')
    if not 0 <= args.gameplay_delay <= 2000:
        parser.error('Gameplay delay must be between zero and2000 polls')
    # Menu inputs end before poll 2000. Preserve CSS selection, Start, and
    # every gameplay byte; append idle padding to keep the synthetic header.
    records = 10000
    if args.boot_neutral:
        payload = NEUTRAL * records
    else:
        payload = (NEUTRAL * (2000 - args.shift) + base[256 + 2000 * 8:]
                   + NEUTRAL * args.shift)
        if args.gameplay_delay:
            begin = (3900 - args.shift) * 8
            payload = payload[:begin] + NEUTRAL * args.gameplay_delay + payload[begin:]
            removed = payload[records * 8:]
            if removed != NEUTRAL * args.gameplay_delay:
                parser.error('Delay would discard non-neutral input')
            payload = payload[:records * 8]
    movie = base[:256] + payload
    recipe = {
        'schema_version': 1,
        'status': 'candidate_requires_runtime_validation',
        'base_sha256': BASE_SHA256,
        'movie_sha256': hashlib.sha256(movie).hexdigest(),
        'gecko_code': '041BFA20 3860000F',
        'boot_neutral': args.boot_neutral,
        'poll_shift': None if args.boot_neutral else args.shift,
        'gameplay_delay_polls': 0 if args.boot_neutral else args.gameplay_delay,
        'first_css_motion_poll': None if args.boot_neutral else 2200 - args.shift,
        'css_start_poll': None if args.boot_neutral else 3600 - args.shift,
        'first_gameplay_command_poll': None if args.boot_neutral else 3900 - args.shift + args.gameplay_delay,
        'input_records': records,
        'header_policy': 'Retained synthetic bounds and RTC; bSaveConfig=false. Not measured movie frame counts.',
        'scope': 'Discard menu inputs before2000; retain CSS/gameplay inputs verbatim, insert the declared gameplay delay, and adjust idle padding. Gecko settings are external to DTM.',
    }
    args.output.write_bytes(movie)
    args.output.with_suffix('.json').write_text(json.dumps(recipe, indent=2) + '\n')
    print(json.dumps(recipe))


if __name__ == '__main__':
    main()
