#!/usr/bin/env python3
"""Write a clock-selected character's recording start time into any GameCube DTM."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import struct

ROOT = Path(__file__).resolve().parents[3]
PROFILES = ROOT / 'research/target-test/experiments/random-css-boot-profiles-qualified-v1.json'
# Start of the 64-bit recording start time in the DTM header.
CLOCK_OFFSET = 129
# One fixed name, overwritten each run, so switching characters never accumulates files.
OUTPUT_NAME = 'css_boot_char.dtm'


MOD = 1 << 32
# Search bound: past one full seed cycle (2^32 / clock_step ~ 106 s) every seed repeats.
MAX_SEARCH_SECONDS = 400
TEMPLATE_TICK_OFFSET = 0
# Observed identically across nine marth_boot.dtm trials (seed readback minus table seed).
DEFAULT_TICK_OFFSET = 261


def load():
    return json.loads(PROFILES.read_text(encoding='utf-8-sig'))


def profiles():
    return load()['profiles']


def advance(seed):
    return (seed * 214013 + 2531011) % MOD


def icon_for_seed(seed):
    """Icon picked by the first HSD_Randi(25) after the CSS sees `seed`."""
    return 25 * (advance(seed) >> 16) // 65536


def solve_clock(table, profile, tick_offset):
    """Clock whose boot seed yields profile's icon given the DTM's startup tick offset.

    The boot seed is OSGetTick() at startup: linear in the clock, plus a constant
    number of ticks that depends on the movie's boot path. Whole-second clock steps
    are far coarser than that offset, so it can only be compensated by re-solving
    which clock lands on the wanted icon.
    """
    cal = table['calibration']
    for delta in range(MAX_SEARCH_SECONDS):
        seed = (cal['rng_initial'] + delta * cal['clock_step'] + tick_offset) % MOD
        if icon_for_seed(seed) == profile['icon_index']:
            return cal['recording_start_time'] + delta
    raise ValueError(f"No clock found for {profile['name']} with tick offset {tick_offset}")


def selection(table, clock, offsets):
    """Characters `clock` selects across the given startup tick offsets."""
    cal = table['calibration']
    names = {p['icon_index']: name for name, p in table['profiles'].items()}
    delta = clock - cal['recording_start_time']
    return {names.get(icon_for_seed((cal['rng_initial'] + delta * cal['clock_step'] + offset) % MOD))
            for offset in offsets}


# The startup offset depends on the enabled Gecko codes, whose handler runs in
# emulated time: with four codes beyond Boot to Break the Targets, playback of
# marth_boot.dtm read back 261 (nine trials); with that code alone, as the
# capture runners use it, the seed is the table's (offset 0), and dr-mario20_20
# (clock 1790713926) selects Roy. A usable clock selects one character for
# every offset in that range.
ROBUST_OFFSETS = range(TEMPLATE_TICK_OFFSET, DEFAULT_TICK_OFFSET + 1)


def robust_clock(table, profile):
    """First clock that selects profile for every offset in ROBUST_OFFSETS."""
    start = table['calibration']['recording_start_time']
    for delta in range(MAX_SEARCH_SECONDS):
        if selection(table, start + delta, ROBUST_OFFSETS) == {profile['name']}:
            return start + delta
    raise ValueError(f"No offset-insensitive clock found for {profile['name']}")


def inject(data, clock):
    if len(data) < 256 or data[:4] != b'DTM\x1a':
        raise ValueError('Not a DTM file')
    out = bytearray(data)
    struct.pack_into('<Q', out, CLOCK_OFFSET, clock)
    return bytes(out)


def main():
    table = load()
    known = table['profiles']
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dtm', type=Path, help='Input DTM (never modified)')
    parser.add_argument('--character', required=True, choices=sorted(known))
    parser.add_argument('--output', type=Path,
                        help=f'Output path (default: {OUTPUT_NAME} beside the input, overwritten each run)')
    parser.add_argument('--tick-offset', type=int,
                        help='Solve for one startup tick offset instead of every offset in '
                             f'{ROBUST_OFFSETS.start}..{ROBUST_OFFSETS.stop - 1}; '
                             f'{TEMPLATE_TICK_OFFSET} for mario_random_css.dtm, {DEFAULT_TICK_OFFSET} '
                             'measured on marth_boot.dtm by seed readback')
    args = parser.parse_args()
    output = args.output or args.dtm.with_name(OUTPUT_NAME)
    try:
        if output.resolve() == args.dtm.resolve():
            raise ValueError('Output must differ from the input')
        data = args.dtm.read_bytes()
        profile = known[args.character]
        if args.tick_offset is None:
            clock = robust_clock(table, profile)
        elif args.tick_offset == TEMPLATE_TICK_OFFSET:
            clock = profile['recording_start_time']
        else:
            clock = solve_clock(table, profile, args.tick_offset)
        old = struct.unpack_from('<Q', data, CLOCK_OFFSET)[0] if len(data) >= 137 else None
        output.write_bytes(inject(data, clock))
    except (OSError, ValueError) as error:
        parser.exit(1, f'{error}\n')
    print(json.dumps({'output': str(output), 'character': args.character,
                      'old_clock': old, 'new_clock': clock}, indent=2))


if __name__ == '__main__':
    main()
