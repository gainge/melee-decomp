#!/usr/bin/env python3
"""Where on a course a fighter's projectile breaks each target from.

A search finds a shot only from where its states happen to be, on their way
to something else, and its guide leads a fighter to a target itself: a shot
from across the course at a target far down the order is fired by no state.
What a projectile breaks is the engine's to say and needs no route to the
place it is fired from. The fighter is put falling at each open place of the
course's grid, facing each way, the special is pressed, and the run is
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


class Place:
    """A pad whose row puts the fighter at (x, y) facing `facing` before its tick, and then is `pad`."""

    def __init__(self, origin, x, y, facing, pad):
        placing = b'PLCE' + struct.pack('<ffb', x, y, facing)
        self.record = placing + pad.record
        origin._rows[self.record] = origin._sample(origin._group(pad))[:12] + placing + bytes(36 - len(placing))


def survey(session, world, arena, tick, grain, log=print):
    """({(x, y, target): ticks}, the ticks the press holds the fighter): for each place a projectile appeared at, on the grid of `grain`, and each
    target it then broke, the ticks from its appearing to the break; the course as it stands at `tick`."""
    origin = session.origin
    neutral, special = origin.neutral(), origin.pad(('B',))
    ((_, base),), = arena.run([(b'K', A.ORIGIN, [(neutral,) * tick])])
    field = world.guide.field_at(tick)
    try:
        # How long after the press the projectile appears and how far the fighter has fallen by then,
        # from a place in the open: the highest open cell of the course's middle column.
        column = [field.centre(cell) for cell in range(field.width * field.height) if not field.blocked[cell]]
        x0, y0 = max(column, key=lambda place: (place[1], -abs(place[0])))
        states = arena.run([(b'B', base.slot, [(Place(origin, x0, y0, 1, special),) + (neutral,) * wait for wait in range(PRESS)])])[0]
        lead = next((wait for wait, (_, state) in enumerate(states) if state and state['flying']), None)
        if lead is None:
            return {}, 0
        # The ticks the press holds the fighter for: until it can first act again.
        (_, freed, _, _), = arena.run([(b'N', base.slot, [R.Program((R.Step(Place(origin, x0, y0, 1, special), 1, 1),
                                                                      R.Step(neutral, 0, F.HORIZON, 'free')), F.HORIZON + 1, False, False)])])[0]
        commit = freed['tick'] - tick - 1
        drop = y0 - states[lead][1]['position'][1]
        log(f'the projectile appears {lead} ticks after the press, the fighter {drop:.1f} lower and held {commit} ticks')
        places = []
        for cell in range(field.width * field.height):
            x, y = field.centre(cell)
            if not field.blocked[cell] and x % grain < S.CELL and y % grain < S.CELL:
                places += [(x - x % grain, y - y % grain, facing) for facing in (1, -1)]
        programs = [R.Program((R.Step(Place(origin, x, y + drop, facing, special), 1, 1), R.Step(neutral, FLIGHT, FLIGHT)),
                              FLIGHT + 1, False, True) for x, y, facing in places]
        requests = [(b'N', base.slot, programs[start:start + BATCH]) for start in range(0, len(programs), BATCH)]
        shots, before = {}, base.state['broken_targets']
        for (x, y, _), (_, state, _, marks) in zip(places, (reply for replies in arena.run(requests) for reply in replies)):
            for at, mask in marks:
                for slot in range(32):
                    if mask >> slot & 1 and not before >> slot & 1:
                        key, ticks = (x, y, slot), at - (tick + 1 + lead)
                        if ticks > 0 and ticks < shots.get(key, FLIGHT):
                            shots[key] = ticks
        return shots, commit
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
            shots, commit = survey(session, world, arena, args.tick, args.grain)
    vocabulary = F.Vocabulary(len(F.BUTTONS) * len(F.STICKS))
    if args.vocabulary.exists():
        vocabulary.load(args.vocabulary)
    known = vocabulary.shots.setdefault(origin.id, {})
    for key, ticks in shots.items():
        known[key] = min(ticks, known.get(key, ticks))
    vocabulary.commit[origin.id] = commit
    vocabulary.save(args.vocabulary)
    by = collections.Counter(slot for _, _, slot in shots)
    print(json.dumps({'origin': origin.id, 'tick': args.tick, 'places': len(shots), 'targets': dict(sorted(by.items())),
                      'seconds': round(time.time() - started, 1)}))


if __name__ == '__main__':
    main()
