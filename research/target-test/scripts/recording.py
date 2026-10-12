#!/usr/bin/env python3
"""Validate and store a user-recorded cold-boot DTM that extends a qualified boot
movie (marth_boot.dtm, or sheik_boot.dtm for the held-A form)."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import re
import struct
import tempfile

import random_css_boot_profiles as css

ROOT = css.ROOT
LOCAL = ROOT / 'research/target-test/local'
PROFILES = ROOT / 'research/target-test/experiments/random-css-boot-profiles-qualified-v1.json'
CSS_DTM = LOCAL / 'css-dtm'
BOOT = CSS_DTM / 'marth_boot.dtm'
# marth_boot.dtm with P1's selection A held through stage load. fn_8016D8AC
# (gmvs.c) swaps a human player's Zelda to Sheik when A is held as the match
# sets up its players; gm_801B6428 chose the stage before that, so the run
# stays on Zelda's course.
HELD_A_BOOT = CSS_DTM / 'sheik_boot.dtm'
BOOTS = (BOOT, HELD_A_BOOT)
HELD_A_FORMS = {'zelda': 'sheik'}
RUNS = LOCAL / 'recordings/runs'

CLOCK_OFFSET = 129
HEADER_BYTES = 256
RECORD = struct.Struct('<H6B')
PORTS = 4
BUTTON_A = 0x02
BUTTON_START = 0x01


def require(ok, message):
    if not ok:
        raise ValueError(message)


def slug(value):
    require(re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', value or ''),
            'Name must use lowercase letters, digits and single hyphens')
    return value


def header(data):
    require(len(data) >= HEADER_BYTES + 8 and (len(data) - HEADER_BYTES) % 8 == 0, 'Incomplete GameCube DTM')
    require(data[:10] == b'DTM\x1aGALE01' and data[10] == 0, 'Expected GALE01 GameCube DTM')
    require(data[11] == 15, 'Expected all four controller ports enabled')
    require(data[12] == 0, 'Expected a cold-boot recording; savestate-start DTMs are not supported')
    count = struct.unpack_from('<Q', data, 21)[0]
    require(count == (len(data) - HEADER_BYTES) // 8, 'DTM input count does not match its payload')
    require(count % PORTS == 0, 'Expected complete four-port poll groups')
    # Reset and disc-change flags would move the game off the recorded boot path.
    require(not any(r[0] & 0x3000 for r in RECORD.iter_unpack(data[HEADER_BYTES:])),
            'Console reset/disc changes are not supported')
    return {'input_polls': count, 'frames': count // PORTS,
            'clock': struct.unpack_from('<Q', data, CLOCK_OFFSET)[0]}


def p1_buttons(movie):
    return [r[0] for r in RECORD.iter_unpack(movie[HEADER_BYTES:])][::PORTS]


def menu_presses(boot):
    """P1's frames holding A and Start; each must be one contiguous press.
    Port 1 is the controller driving the menu."""
    p1 = p1_buttons(boot)
    presses = {}
    for name, flag in (('A', BUTTON_A), ('Start', BUTTON_START)):
        frames = [i for i, buttons in enumerate(p1) if buttons & flag]
        require(frames and frames == list(range(frames[0], frames[-1] + 1)),
                f'Boot reference needs one contiguous {name} press')
        presses[name] = frames
    return presses


def boot_prefix_records(boot):
    """Record count through the last menu-button release.

    Only the cursor movement, the A selection and the Start press decide the
    character and stage load (and, in the held-A boot, the A held through
    player setup decides Zelda's form); the boot's neutral tail ends wherever
    the recorder made their savestate, so recordings diverge from it at varying
    points.
    """
    return PORTS * (max(frames[-1] for frames in menu_presses(boot).values()) + 1)


def holds_a_through_setup(boot):
    presses = menu_presses(boot)
    return presses['A'][-1] > presses['Start'][-1]


def character_for_clock(clock):
    table = json.loads(PROFILES.read_text(encoding='utf-8-sig'))
    profiles = table['profiles']
    # The startup tick offset varies with the boot path (inject_clock.ROBUST_OFFSETS),
    # so a clock is accepted only if every plausible offset selects the same
    # character. This predicts selection only; gameplay replay qualifies it.
    if 'calibration' in table:
        from inject_clock import ROBUST_OFFSETS, selection
        matches = selection(table, clock, ROBUST_OFFSETS)
    else:
        matches = {name for name, p in profiles.items() if p['recording_start_time'] == clock}
    require(len(matches) == 1, 'Recording clock does not select exactly one qualified character for every startup tick offset')
    return next(iter(matches))


def validate(data, boot):
    info = header(data)
    header(boot)
    character = character_for_clock(info['clock'])
    if holds_a_through_setup(boot):
        require(character in HELD_A_FORMS, 'Holding A through stage load selects another form only for Zelda')
        character = HELD_A_FORMS[character]
    prefix = boot_prefix_records(boot)
    require(info['input_polls'] > prefix, 'Recording ends before the last menu-button release')
    start = HEADER_BYTES
    require(data[start:start + prefix * 8] == boot[start:start + prefix * 8],
            'Recording changed the character-selection inputs; expected a qualified boot\'s cursor, A and Start inputs')
    return character, info, prefix


def boot_for(data):
    """The qualified boot movie whose selection inputs the recording extends."""
    for path in BOOTS:
        boot = path.read_bytes()
        prefix = boot_prefix_records(boot)
        if data[HEADER_BYTES:HEADER_BYTES + prefix * 8] == boot[HEADER_BYTES:HEADER_BYTES + prefix * 8]:
            return path
    return BOOT


def store(movie, name=None, boot_path=None):
    source = Path(movie).resolve()
    name = slug(name or source.stem.replace('_', '-').lower())
    data = source.read_bytes()
    boot = Path(boot_path or boot_for(data)).read_bytes()
    character, info, prefix = validate(data, boot)
    folder = RUNS / character / name
    require(not folder.exists(), 'Run name already exists; originals are never overwritten')
    filename = f'{character}-{name}.dtm'
    provenance = {'character': character, 'name': name, 'clock': info['clock'],
                  'frames': info['frames'], 'input_polls': info['input_polls'],
                  'boot_prefix_polls': prefix,
                  'boot_sha256': css.sha(boot), 'recording': {'path': filename, 'sha256': css.sha(data)},
                  'source_path': str(source)}
    folder.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder.parent, prefix='.store-') as directory:
        stage = Path(directory)
        (stage / filename).write_bytes(data)
        (stage / 'provenance.json').write_text(json.dumps(provenance, indent=2) + '\n')
        stage.rename(folder)
    return {'movie': str(folder / filename), 'provenance': str(folder / 'provenance.json'), **provenance}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('movie', type=Path, help='Recorded DTM (never modified)')
    parser.add_argument('--name', help='Run name (default: file stem)')
    args = parser.parse_args()
    try:
        print(json.dumps(store(args.movie, args.name), indent=2))
    except (OSError, ValueError, KeyError, struct.error) as error:
        parser.exit(1, str(error) + '\n')


if __name__ == '__main__':
    main()
