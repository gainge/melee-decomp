#!/usr/bin/env python3
"""User-recorded Target Test DTMs: what a recording holds and the route it implies.

A user's movie comes from their own Dolphin build, boot path and controllers, so
nothing in it is replayed directly. It supplies one player's controller records.
Re-centred on that controller's calibration, they become a btt.route.v1 from the
pairing's canonical origin, which the Lua export replays and verifies against
the claimed time (lua_convert.py, lua-exports.md#conversions).

Detection is tolerant and every detected value can be overridden: foreign
revisions, controller masks, the player port, the poll rate and the gameplay
start differ between builds and boots. The checks that remain are the ones a
replay depends on: the game, a cold boot, a well-formed payload and no console
events.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys

from dtm_intake import centiseconds, require
from dtm_reference import displayed_centiseconds, sdk_sample

HEADER = 256
RECORD = struct.Struct('<H6B')
MAX_BYTES = 2 * 1024 * 1024
GAME_MD5 = '0e63d4223b01d9aba596259dc155a174'    # Melee NTSC 1.02
PROJECT_REVISION = 'a9544510468740b77cf06ef28daaa65fe247fd32'   # scripts/boot_movie.py

START, DPAD, L, R = 0x1, 0x3C0, 0x400, 0x800
CONSOLE = 0x3000                                  # disc change, reset
CONNECTED, GET_ORIGIN = 0x4000, 0x8000
BUTTON_NAMES = {0x2: 'A', 0x4: 'B', 0x8: 'X', 0x10: 'Y', 0x20: 'Z', L: 'L', R: 'R'}

# The fighter reads a trigger as a shield press once its level, clamped to 140
# and scaled by 140 (gmmain.c HSD_PadLibData), exceeds PlCo's
# analog_shoulder_deadzone of 0.3 (fighter.c Fighter_procInput).
SHIELD_LEVEL = int(0.3 * 140) + 1
# PlCo's 0.28 stick deadzone in SDK units: deflections within it read as zero.
STICK_DEADZONE = int(0.28 * 80)
# Gameplay follows the last Start that leaves the character select by a delay
# that varies with what the boot loads (47 for Mario on Marth's course, 62 and
# 65 for Ganondorf), so the window is generous on both sides.
START_DELAY = (30, 110)
# Starts within this many ticks of the first-input start are always searched,
# even outside the Start-press window.
NEAR_FIRST_INPUT = 10
# Input onsets after the first that may mark the first live tick when the
# first input was buffered before input was enabled.
ONSETS = 3


def parse(data):
    """Header facts and the records of each enabled port, by poll group."""
    require(isinstance(data, (bytes, bytearray)) and len(data) <= MAX_BYTES, 'DTM exceeds 2 MiB')
    require(len(data) >= HEADER and data[:4] == b'DTM\x1a', 'not a Dolphin movie')
    require(data[4:10] == b'GALE01', 'not a Melee NTSC movie')
    require(data[10] == 0, 'not a GameCube movie')
    require(data[12] == 0, 'savestate movies are not supported; record from a cold boot')
    mask = data[11] & 0xF
    ports = [p for p in range(4) if mask >> p & 1]
    require(ports, 'no GameCube controllers enabled')
    require(not data[153] and not data[161], 'bongos and GBA controllers are not supported')
    md5 = data[113:129].hex()
    require(md5 == GAME_MD5, f'movie was recorded from game image {md5}, not Melee NTSC 1.02')
    count = struct.unpack_from('<Q', data, 21)[0]
    payload = len(data) - HEADER
    require(payload % RECORD.size == 0 and count == payload // RECORD.size,
            'input count does not match the payload')
    require(count and count % len(ports) == 0, 'incomplete poll groups')
    records = list(RECORD.iter_unpack(data[HEADER:]))
    require(not any(r[0] & CONSOLE for r in records), 'console reset or disc change in the movie')
    warnings = []
    if data[137] != 1:
        warnings.append('movie does not embed its emulation settings')
    elif data[139]:
        warnings.append('recorded with dual core; replay uses the canonical single-core boot')
    author = data[49:71].split(b'\0', 1)[0].decode('utf-8', 'replace')
    return {'sha256': hashlib.sha256(data).hexdigest(), 'revision': data[209:229].hex(),
            'author': author, 'ports': [p + 1 for p in ports], 'records': records,
            'groups': count // len(ports), 'vi_frames': struct.unpack_from('<Q', data, 13)[0],
            'lag_frames': struct.unpack_from('<Q', data, 29)[0], 'warnings': warnings}


def doubled_lead(records, width):
    """Whether the movie opens with each port's origin read twice (AABB...):
    those 2*width records hold each port's calibration, not ordinary samples."""
    lead = records[:2 * width]
    return len(lead) == 2 * width and all(lead[2 * i] == lead[2 * i + 1] for i in range(width))


def columns(parsed):
    """Each port's records by poll group, and the record its controller was
    calibrated from (the game's origin for that port)."""
    records, ports = parsed['records'], parsed['ports']
    width = len(ports)
    doubled = doubled_lead(records, width)
    out = {}
    for i, port in enumerate(ports):
        column = [records[g * width + i] for g in range(parsed['groups'])]
        origin = records[2 * i] if doubled else column[0]
        if doubled:
            column[0] = column[1] = origin
        out[port] = {'records': column, 'origin': origin}
    return out, doubled


def _sdk(record, origin):
    """SDK values the game reads from a record: signed sticks and triggers
    relative to the controller's calibration."""
    packed = RECORD.pack(record[0] & 0xFFF | CONNECTED, *record[1:])
    raw = sdk_sample(packed, calibration(origin))
    sticks = [b - 256 if b > 127 else b for b in raw[2:6]]
    return sticks, list(raw[6:8])


def calibration(origin):
    """The 12-byte per-port origin sdk_sample expects, from a calibration record."""
    _, left, right, x, y, cx, cy = origin
    return bytes([0, 0, *((v - 128) & 0xFF for v in (x, y, cx, cy)), left, right, 0, 0, 0, 0])


def activity(column, origin):
    """Deliberate input on a port: button presses and deflections past the
    deadzone. An idle controller's noise scores near zero."""
    score, previous = 0, 0
    for record in column:
        buttons = record[0] & 0xFFF
        score += bin(buttons & ~previous).count('1')
        previous = buttons
        sticks, triggers = _sdk(record, origin)
        score += any(abs(v) > STICK_DEADZONE for v in sticks) + any(t >= SHIELD_LEVEL for t in triggers)
    return score


def start_edges(column):
    return [g for g in range(1, len(column)) if column[g][0] & START and not column[g - 1][0] & START]


def analyze(parsed, port=None, rate=None, strict=True):
    """Detected layout, each value overridable: player port, calibration,
    poll rate, the start anchor and whether the run uses the C-stick. With
    `strict` off, an unclear player port is reported instead of raised."""
    cols, doubled = columns(parsed)
    scores = {p: activity(c['records'], c['origin']) for p, c in cols.items()}
    ranked = sorted(scores, key=scores.get, reverse=True)
    detected = ranked[0]
    clear = scores[detected] >= 10 and (len(ranked) == 1 or scores[ranked[1]] * 4 <= scores[detected])
    unclear = None
    if port is None:
        if not clear:
            unclear = f'cannot tell which port played (activity {scores}); choose the player port'
            require(not strict, unclear)
        port = detected
    require(port in cols, f'port {port} is not enabled in this movie')
    if rate is None:
        rate = 2 if parsed['revision'] == PROJECT_REVISION else 1
    require(rate in (1, 2), 'poll rate must be 1 or 2 polls per frame')
    column, origin = cols[port]['records'], cols[port]['origin']
    edges = start_edges(column)
    anchor = edges[-1] if edges else None
    window = [anchor + d * rate for d in START_DELAY] if anchor is not None else None
    onsets = input_onsets(column, origin, anchor if anchor is not None else 0, ONSETS)
    first = onsets[0] if onsets else None
    return {'sha256': parsed['sha256'], 'revision': parsed['revision'], 'author': parsed['author'],
            'ports': parsed['ports'], 'groups': parsed['groups'], 'doubled_origin_reads': doubled,
            'activity': {str(p): s for p, s in scores.items()}, 'port': port, 'port_detected': detected,
            'port_clear': clear, 'origin': list(origin), 'origin_neutral': list(origin[1:]) == [0, 0, 128, 128, 128, 128],
            'rate': rate, 'start_edges': edges[-4:], 'start_anchor': anchor, 'start_window': window,
            'first_input': first, 'input_onsets': onsets,
            'cstick_groups': cstick_groups(column, origin), 'vi_frames': parsed['vi_frames'],
            'lag_frames': parsed['lag_frames'], 'warnings': parsed['warnings'], 'needs_port': unclear}


def analyze_safely(parsed, port=None, rate=None):
    return analyze(parsed, port, rate, strict=False)


def _deliberate(record, origin):
    """The buttons other than Start, and which sticks and triggers are past
    their deadzones."""
    sticks, triggers = _sdk(record, origin)
    return (record[0] & 0xFFE, tuple(abs(v) > STICK_DEADZONE for v in sticks),
            tuple(t >= SHIELD_LEVEL for t in triggers))


def input_onsets(column, origin, after, count):
    """The first `count` poll groups after the character select where a
    deliberate input begins: a button other than Start pressed, or a stick or
    trigger leaving its deadzone. The first is the first input; later ones
    stand in for it when it was held from before input was enabled."""
    found, previous = [], _deliberate(column[after], origin) if after < len(column) else None
    for g in range(after + 1, len(column)):
        current = _deliberate(column[g], origin)
        buttons, sticks, triggers = current
        if (buttons & ~previous[0] or any(n and not p for n, p in zip(sticks + triggers, previous[1] + previous[2]))):
            found.append(g)
            if len(found) == count:
                break
        previous = current
    return found


def cstick_groups(column, origin):
    return [g for g, record in enumerate(column) if any(abs(v) > STICK_DEADZONE for v in _sdk(record, origin)[0][2:])]


def uses_cstick(analysis, start, ticks, enabled):
    """Whether the C-stick moves while the fighter reads input."""
    first, last = start + (enabled - 1) * analysis['rate'], start + ticks * analysis['rate']
    return any(first <= g < last for g in analysis['cstick_groups'])


def source_groups(start, ticks, rate, groups):
    """The poll group each scene tick consumes: one per frame on single-poll
    builds, every second group otherwise."""
    out = [start + t * rate for t in range(ticks)]
    require(out and out[0] >= 0, 'gameplay start precedes the movie')
    return [g for g in out if g < groups]


def route_pads(parsed, analysis, origin, start, ticks, enabled):
    """Canonical pads for `ticks` scene ticks from poll group `start`, and the
    transforms the route needed. `origin` is the route's route.Origin."""
    cols, _ = columns(parsed)
    column, calib = cols[analysis['port']]['records'], cols[analysis['port']]['origin']
    groups = source_groups(start, ticks, analysis['rate'], len(column))
    require(len(groups) == ticks, f'movie ends {ticks - len(groups)} ticks before the requested horizon')
    pads, log = [], {}

    def note(kind, tick):
        span = log.setdefault(kind, [tick, tick, 0])
        span[1], span[2] = tick, span[2] + 1

    held_start = False
    for tick, group in enumerate(groups, 1):
        record = column[group]
        flags = record[0]
        live = tick >= enabled
        if flags & START:
            continuing = held_start or not live
            require(continuing, f'Start pressed at scene tick {tick} (poll group {group}); pausing is not supported')
            note('start_before_input' if not live else 'start_held_into_gameplay', tick)
        held_start = bool(flags & START)
        if flags & DPAD:
            require(not live, f'd-pad pressed at scene tick {tick} (poll group {group}); taunts are not supported')
            note('dpad_before_input', tick)
        sticks, triggers = _sdk(record, calib)
        names = [name for bit, name in BUTTON_NAMES.items() if flags & bit]
        # Lua playback drops analog trigger levels: a shield held on the
        # analog trigger alone needs its digital press to survive replay.
        for name, level in zip(('L', 'R'), triggers):
            if level >= SHIELD_LEVEL and name not in names:
                names.append(name)
                note(f'analog_{name}_shield_made_digital', tick)
        if not analysis['origin_neutral']:
            note('recentred', tick)
        pads.append(origin.pad(tuple(names), tuple(sticks[:2]), tuple(sticks[2:]), tuple(triggers)))
    transforms = [{'kind': k, 'first_tick': v[0], 'last_tick': v[1], 'ticks': v[2]} for k, v in log.items()]
    return pads, transforms


def claim(text, first_timed_tick, max_ticks):
    """The endpoint a claimed completion time implies. The result screen shows
    99*subframes//59 hundredths, so each displayable time has one frame count
    and the others (.64, ...) cannot be shown by the game."""
    cs = centiseconds(text)
    seconds, hundredths = divmod(cs, 100)
    subframes = [sf for sf in range(60) if displayed_centiseconds(sf) == hundredths]
    require(subframes, f'{text} cannot be shown by the game timer; check the time')
    match_frames = 60 * seconds + subframes[0]
    # The timer reads 1 on first_timed_tick and does not advance on the
    # completion tick, so a completion lands on first_timed_tick + frames.
    scene_ticks = first_timed_tick + match_frames
    require(scene_ticks <= max_ticks, f'{text} is longer than the {max_ticks}-tick replay limit')
    return {'outcome': 6, 'match_frames': match_frames, 'timer_seconds': seconds,
            'timer_subframes': subframes[0], 'remaining_slots': [], 'scene_ticks': scene_ticks,
            'centiseconds': cs}


def candidates(analysis, enabled, overrides=None):
    """Gameplay starts to try, most likely first.

    A frame-perfect recording makes its first input on the first tick the
    fighter reads, so the start that input implies leads, wherever it falls.
    An input buffered before that tick implies too early a start; the next
    onset's start, when later and in the window, comes second. The rest are
    the window's starts by distance from the first, earlier on ties, since an
    input after the first live tick means an earlier start. A window entered
    by hand bounds every candidate."""
    overrides = overrides or {}
    if overrides.get('start') is not None:
        return [int(overrides['start'])]
    given = overrides.get('start_window')
    rate = analysis['rate']
    onsets = analysis.get('input_onsets') or ([analysis['first_input']] if analysis['first_input'] is not None else [])
    implied = [g - (enabled - 1) * rate for g in onsets if g - (enabled - 1) * rate >= 0]
    window = given or analysis['start_window']
    if window is None and implied:
        window = [implied[0] - NEAR_FIRST_INPUT * rate, implied[0] + NEAR_FIRST_INPUT * rate]
    require(window, 'no Start press leaves the character select; enter the gameplay start')
    lo, hi = int(window[0]), int(window[1])
    require(0 <= lo <= hi and hi - lo <= 400, 'invalid start window')
    if not given and implied:
        lo = max(0, min(lo, implied[0] - NEAR_FIRST_INPUT * rate))
        hi = max(hi, implied[0] + NEAR_FIRST_INPUT * rate)
    best = implied[0] if implied else (lo + hi) // 2
    best = min(max(best, lo), hi)
    order = [best] + [s for s in implied[1:2] if best < s <= hi]
    rest = sorted(range(lo, hi + 1), key=lambda s: (abs(s - best) * 2 + (s > best), s))
    return order + [s for s in rest if s not in order]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    analyze_cmd = commands.add_parser('analyze', help='detect a movie\'s layout')
    analyze_cmd.add_argument('movie', type=Path)
    analyze_cmd.add_argument('--port', type=int)
    analyze_cmd.add_argument('--rate', type=int)
    args = parser.parse_args(argv)
    result = analyze(parse(args.movie.read_bytes()), args.port, args.rate)
    result['cstick_groups'] = len(result['cstick_groups'])
    json.dump(result, sys.stdout, indent=2)
    print()


if __name__ == '__main__':
    main()
