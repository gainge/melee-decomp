#!/usr/bin/env python3
"""Where on a course a fighter's projectile breaks each target from.

A search finds a shot only from where its states happen to be, on their way
to something else, and its guide leads a fighter to a target itself: a shot
from across the course at a target far down the order is fired by no state.
What a projectile breaks is the engine's to say and needs no route to the
place it is fired from. The fighter is put falling at each open place of the
course's grid, facing each way, falling and rising, still and drifting each
way (a shot under a ceiling is fired on the way up, one under an overhang
drifted into), the special is pressed, and the run is
followed until the projectile is gone: the targets that break are remembered
by where the fighter was when the projectile appeared, as a search remembers
its own shots (frame_beam.Beam.promise), in the same file.

Putting the fighter somewhere is nothing the original does (controller_raw.c's
placing row, native_place_fighter), so a survey is guidance and never
evidence: a search prices the places as near their targets, and a shot counts
when a state of the search fires it. Measured against shots fired from the
states of a searched route, at the same tick and place, a placed shot broke
the same targets at the same ticks.

Every target stands during the survey, so a target behind another in a
projectile's path is not seen from there. The course is surveyed as it stands
at one tick: where targets or lines move, a place is good only near that
tick, and such a course needs a survey for each of the guide's samples.
"""
import argparse
import collections
import json
from pathlib import Path
import pickle
import struct
import time

import arena as A
import frame_beam as F
import route as R
import sim as S

LOCAL = Path(__file__).resolve().parents[1] / 'local'
PRESS = 40          # ticks from the press within which a projectile appears, or the fighter has none
FLIGHT = 150        # ticks a placed shot is followed for
BATCH = 256         # programs to a request
LATE = 8            # ticks past the usual a projectile may appear, where the fighter lands first
ROOM = 60.0         # units under the highest open place the press is measured from: room to rise into
# How a placed fighter moves as it presses: (across, of its fastest drift in the air; up, of the speed its jump leaves the ground with)
MOVES = tuple((drift, rising) for rising in (0.0, 0.5) for drift in (0.0, 1.0, -1.0))


class Place:
    """A pad whose row puts the fighter in the air at (x, y) facing `facing` before its tick, and then is
    `pad`: at rest, or moving across at `drift` of its fastest drift in the air and up at `rising` of the
    speed its jump leaves the ground with."""

    def __init__(self, origin, x, y, facing, pad, drift=0.0, rising=0.0):
        placing = b'PLCE' + struct.pack('<ffbff', x, y, facing, drift, rising)
        self.record = placing + pad.record
        origin._rows[self.record] = origin._sample(origin._group(pad))[:12] + placing + bytes(36 - len(placing))


def survey(session, world, arena, tick, grain, log=print):
    """({(x, y, target): ticks}, the ticks the press holds the fighter, the ticks from it to the projectile): for each place a projectile
    appeared at, on the grid of `grain`, and each target it then broke, the ticks from its appearing to
    the break; the course as it stands at `tick`.

    The fighter is placed falling from rest and rising, still and drifting each way (MOVES), each so
    that the projectile appears at the grid's place. A place under a ceiling is one a fighter fires
    from on its way up, and a falling fighter would have to begin inside the ceiling to fire there; a
    place over a floor is the other way about; a place under an overhang is drifted into from beside
    it. A shot is remembered by where the projectile did appear, whatever was asked for: a fighter
    that struck something on the way was somewhere else."""
    origin = session.origin
    neutral, special = origin.neutral(), origin.pad(('B',))
    ((_, base),), = arena.run([(b'K', A.ORIGIN, [(neutral,) * tick])])
    field = world.guide.field_at(tick)
    try:
        # How long after the press the projectile appears and how far the fighter has moved by then,
        # from a place in the open: the highest open cell, nearest the middle.
        open_cells = [field.centre(cell) for cell in range(field.width * field.height) if not field.blocked[cell]]
        x0, y0 = max(open_cells, key=lambda place: (place[1], -abs(place[0])))
        y0 -= ROOM      # room over it to rise into
        moves, lead = [], None
        for drift, rising in MOVES:
            states = arena.run([(b'B', base.slot, [(Place(origin, x0, y0, 1, special, drift, rising),) + (neutral,) * wait for wait in range(PRESS)])])[0]
            lead = next((wait for wait, (_, state) in enumerate(states) if state and state['flying']), None)
            if lead is None:
                return {}, 0, 0
            moves.append((drift, rising, states[lead][1]['position'][0] - x0, states[lead][1]['position'][1] - y0))
        # The ticks the press holds the fighter for: until it can first act again.
        (_, freed, _, _), = arena.run([(b'N', base.slot, [R.Program((R.Step(Place(origin, x0, y0, 1, special), 1, 1),
                                                                      R.Step(neutral, 0, F.HORIZON, 'free')), F.HORIZON + 1, False, False)])])[0]
        commit = freed['tick'] - tick - 1
        log(f'the projectile appears {lead} ticks after the press, the fighter held {commit} ticks; '
            + ', '.join(f'drift {drift:+.0f} rise {rising:.1f}: moved {across:+.1f}, {up:+.1f}' for drift, rising, across, up in moves))
        places = []
        for cell in range(field.width * field.height):
            x, y = field.centre(cell)
            if not field.blocked[cell] and x % grain < S.CELL and y % grain < S.CELL:
                places += [(x - x % grain - across, y - y % grain - up, facing, drift, rising)
                           for facing in (1, -1) for drift, rising, across, up in moves]
        firsts = [Place(origin, x, y, facing, special, drift, rising) for x, y, facing, drift, rising in places]
        programs = [R.Program((R.Step(first, 1, 1), R.Step(neutral, FLIGHT, FLIGHT)), FLIGHT + 1, False, True) for first in firsts]
        appear = [(first,) + (neutral,) * lead for first in firsts]
        spans = range(0, len(places), BATCH)
        flown = [reply for replies in arena.run([(b'N', base.slot, programs[start:start + BATCH]) for start in spans]) for reply in replies]
        stood = [reply for replies in arena.run([(b'B', base.slot, appear[start:start + BATCH]) for start in spans]) for reply in replies]
        stood = [(lead, state) for _, state in stood]
        # A fighter that lands inside the press fires as one standing does, some ticks later.
        # (Not one whose projectile has appeared and gone by then: it broke a target as it appeared.)
        before = base.state['broken_targets']
        late = [index for index, (_, state) in enumerate(stood)
                if state is not None and not state['flying'] and not state['broken_targets'] & ~before]
        waits = range(lead + 1, lead + LATE + 1)
        again = arena.run([(b'B', base.slot, [(firsts[index],) + (neutral,) * wait for wait in waits]) for index in late])
        for index, replies in zip(late, again):
            stood[index] = next(((wait, state) for wait, (_, state) in zip(waits, replies) if state is not None and state['flying']), (lead, None))
        shots = {}
        for (wait, at_once), (_, state, _, marks) in zip(stood, flown):
            if at_once is None or not marks or not (at_once['flying'] or at_once['broken_targets'] & ~before):
                continue
            x, y = (round(value / grain) * grain for value in at_once['position'])
            for at, mask in marks:
                for slot in range(32):
                    if mask >> slot & 1 and not before >> slot & 1:
                        key, ticks = (x, y, slot), at - (tick + 1 + wait)
                        # From no distance too: a projectile breaks a target without the hit's freeze on the fighter.
                        if 0 <= ticks < shots.get(key, FLIGHT):
                            shots[key] = ticks
        return shots, commit, lead
    finally:
        base.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--case', type=Path, required=True)
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=LOCAL / 'extracted/files')
    parser.add_argument('--vocabulary', type=Path, required=True, help="the fighter's vocabulary the shots are added to (made if absent)")
    parser.add_argument('--arena', type=int, default=24)
    parser.add_argument('--tick', type=int, default=130, help='the tick the course is surveyed at')
    parser.add_argument('--grain', type=float, default=F.SHOT)
    parser.add_argument('--track-ticks', type=int, default=S.TRACK_TICKS)
    args = parser.parse_args(argv)
    origin, started = R.Origin(args.case), time.time()
    with R.RouteSession((args.build_dir / 'scene-start-probe').resolve(), args.asset_root.resolve(), origin) as session:
        with S.World(session, ticks=args.track_ticks, calibrate=False) as world, A.Arena(session, args.arena, slots=16) as arena:
            shots, commit, lead = survey(session, world, arena, args.tick, args.grain)
    vocabulary = F.Vocabulary(len(F.BUTTONS) * len(F.STICKS))
    if args.vocabulary.exists():
        vocabulary.load(args.vocabulary)
    known = vocabulary.shots.setdefault(origin.id, {})
    for key, ticks in shots.items():
        known[key] = min(ticks, known.get(key, ticks))
    vocabulary.commit[origin.id] = {'held': commit, 'lead': lead}
    vocabulary.save(args.vocabulary)
    by = collections.Counter(slot for _, _, slot in shots)
    print(json.dumps({'origin': origin.id, 'tick': args.tick, 'places': len(shots), 'targets': dict(sorted(by.items())),
                      'seconds': round(time.time() - started, 1)}))


if __name__ == '__main__':
    main()
