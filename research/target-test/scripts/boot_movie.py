"""Write four-port cold-boot GameCube DTMs from scripted port-1 input.

Generated movies replace hand-recorded boots on a Linux host: the boot path is
the Boot to Break the Targets and Force Character gecko codes (dolphin_linux)
plus a few menu presses, so a movie is a short list of (poll count, pad)
segments. Ports 2-4 are connected and neutral on every poll: Dolphin plays
records in the order controllers are read, whatever their port, and the SDK
reads disconnected ports only when it probes them, so only four connected ports
keep each poll group's records on ports 1-4.

The header embeds its emulation settings (bSaveConfig), so playback does not
depend on the trial's Dolphin.ini. They are the pinned runtime's defaults except
for single-core CPU, the Null video backend and no memory cards.
"""
from __future__ import annotations

import hashlib
import struct

PORTS = 4
RECORD = struct.Struct('<H6B')
CONNECTED = 1 << 14
BUTTONS = {'start': 1 << 0, 'a': 1 << 1, 'b': 1 << 2, 'x': 1 << 3, 'y': 1 << 4, 'z': 1 << 5,
           'l': 1 << 10, 'r': 1 << 11}
REVISION = 'a9544510468740b77cf06ef28daaa65fe247fd32'
# Playback ends once emulated CPU ticks pass the header's tick count; size it
# for the movie's own length at 60 VI frames per second and two polls per frame,
# with a wide margin so it never ends a run that still has input.
CPU_HZ = 486_000_000
POLLS_PER_SECOND = 120
TICK_MARGIN = 4


def pad(buttons=(), stick=(128, 128), cstick=(128, 128), triggers=(0, 0)):
    """A connected port-1 record from raw controller bytes."""
    flags = CONNECTED
    for name in buttons:
        flags |= BUTTONS[name]
    return RECORD.pack(flags, *triggers, *stick, *cstick)


NEUTRAL = pad()


def header(polls, game_md5, start_time):
    h = bytearray(256)
    h[0:4] = b'DTM\x1a'
    h[4:10] = b'GALE01'
    h[11] = (1 << PORTS) - 1                     # four GC controllers
    # VI frames are an estimate (Dolphin only displays them); the input count is
    # every port's record, as Dolphin writes it.
    struct.pack_into('<QQ', h, 13, polls // 2, polls * PORTS)
    h[49:49 + 22] = b'btt generated boot v1'.ljust(22, b'\0')
    h[81:85] = b'Null'
    h[97:100] = b'HLE'
    h[113:129] = game_md5
    struct.pack_into('<Q', h, 129, start_time)
    config = dict(bSaveConfig=1, bSkipIdle=1, bDualCore=0, bProgressive=1, bDSPHLE=1,
                  bFastDiscSpeed=0, CPUCore=1, bEFBAccessEnable=1, bEFBCopyEnable=1,
                  bSkipEFBCopyToRam=1, bEFBCopyCacheEnable=0, bEFBEmulateFormatChanges=0,
                  bImmediateXFB=0, bSkipXFBCopyToRam=1, memcards=0, bClearSave=1, bongos=0,
                  bSyncGPU=0, bNetPlay=0, bPAL60=1, language=0, reserved3=0,
                  bFollowBranch=1, bUseFMA=1, GBAControllers=0, bWidescreen=1)
    h[137:137 + len(config)] = bytes(config.values())
    h[209:229] = bytes.fromhex(REVISION)
    struct.pack_into('<Q', h, 237, CPU_HZ * TICK_MARGIN * max(polls, 1) // POLLS_PER_SECOND)
    return bytes(h)


def movie(segments, game_md5, start_time):
    """segments: (polls, port-1 record) pairs in order."""
    body = bytearray()
    polls = 0
    for count, record in segments:
        if count < 0 or len(record) != RECORD.size:
            raise ValueError('invalid segment')
        body += (record + NEUTRAL * (PORTS - 1)) * count
        polls += count
    return header(polls, game_md5, start_time) + bytes(body)


def md5_of(path):
    digest = hashlib.md5()
    with open(path, 'rb') as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b''):
            digest.update(chunk)
    return digest.digest()


# The canonical boot: Boot to Break the Targets, no memory card, all characters
# unlocked, and the CSS icon dolphin_linux.FORCED_ICON (Fox's) selected; the
# Force Character code decides which character that icon stands for. Poll
# positions were measured on the 5.0-21460 Linux runtime with this exact
# sequence: the CSS appears at poll 650 and its cursor accepts input from poll
# 706. A scene tick consumes every second poll group, so the cursor moves 1.24
# units per two polls at full deflection, from (-31, -21.5); the coin it holds
# sits at (+2.7, -2.0) from it. The travel below leaves the coin at (-20.9, 10.0),
# over a frame's travel inside the Fox icon (x -24.4..-17.4, y 6..13). Menu
# presses last 16 polls (8 ticks).
MENU_PRESS = 16
CARD_PROMPT = [(14, NEUTRAL), (MENU_PRESS, pad(['a']))] * 20     # dismiss "no memory card"
TO_ICON = [(730 - 600, NEUTRAL),                                 # CSS entry countdown
           (54, pad(stick=(128, 255))),                          # up 27 frames: y -21.5 to 12.0
           (12, pad(stick=(255, 128))),                          # right 6 frames: x -31.0 to -23.6
           (20, NEUTRAL)]


def boot(held_a=False, tail=4000):
    """Segments from power-on to the course loading, then `tail` neutral polls.

    held_a selects Sheik on Zelda's icon: fn_8016D8AC swaps Zelda for Sheik when
    A is held in the frame the CSS accepts Start. The A that selected the icon
    stays held through Start, because a fresh A press on the CSS picks the coin
    back up and cancels the selection.
    """
    a, start = pad(['a']), pad(['start'])
    if held_a:
        select = [(MENU_PRESS + 60, a), (MENU_PRESS, pad(['a', 'start'])), (600, a)]
    else:
        select = [(MENU_PRESS, a), (60, NEUTRAL), (MENU_PRESS, start)]
    return CARD_PROMPT + TO_ICON + select + [(tail, NEUTRAL)]
