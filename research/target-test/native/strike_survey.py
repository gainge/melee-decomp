#!/usr/bin/env python3
"""Where on a course each of a fighter's attacks breaks each target that stands still.

The guide leads a fighter to a target round the course's walls and floors, and a hit takes no
notice of them: a down air through a thin floor breaks the target under it, an up air through a
platform the one over it. Priced round the floor's end, the place over the floor is far from the
target under it, and a search keeps the state that falls past the floor's edge to take the target
from below with its jumps spent over the one that lands on the floor and strikes through it. On
Marth's course Mario's records land on the floor over target 5 and down air through it; every
search took 5 from under the floor and climbed late to the next.

As window_survey.py does for a target that moves, the fighter is placed about each target, moving
each way (shot_survey.MOVES), and each attack is pressed; a break is remembered by the place of the
press with the ticks from the press to the break (frame_beam's strikes), and with where the move leaves
the fighter when it can act again (frame_beam's outcomes). Placing is guidance and
never evidence: a search prices a place as near its target, and a hit counts when a state of the
search makes it. A projectile's breaks from afar are shot_survey's.

A tether strikes from so far that most places it breaks a target from are flukes: one way of moving of
the six, or a cast the fighter falls helpless to its death from. Known by its best such cast, a place
over a pit was eleven ticks from its target, and a search of Samus's stood there until it gave up. So a
tether's place is kept only where the cast comes off from half the ways of moving and leaves the
fighter able to act, and it costs the ticks the cast holds it, as a projectile's does.
"""
import argparse
import json
import math
from pathlib import Path
import time

import arena as A
import definitions as D
import frame_beam as F
import route as R
import shot_survey as SS
import sim as S
import techniques as T

LOCAL = Path(__file__).resolve().parents[1] / 'local'
ABOUT = 40.0        # how far from a target the fighter is placed
AWAY = {'Z': 96.0}  # and for a press that strikes from farther: a tether, Samus's from 84 units
REACH = 40          # ticks from a press a break is the press's
BATCH = 512


def presses(origin):
    """The attacks: the aerials (on the ground, the tilts and smashes of the same sticks), the specials
    but the neutral one, whose projectile is shot_survey's, and the tether of a fighter that has one."""
    out = {f'A-{name}': origin.pad(('A',), stick=T.STICKS[name]) for name in ('neutral', 'up', 'down', 'left', 'right')}
    out.update({f'B-{name}': origin.pad(('B',), stick=T.STICKS[name]) for name in ('up', 'down', 'left', 'right')})
    if D.resolve_setup(origin.setup)[0].name in F.TETHERS:
        out['Z'] = origin.pad(('Z',))
    return out


def survey(session, world, arena, tick, grain, log=print):
    """({(x, y, target): ticks}, {(x, y, target): [outcome]}): for each target that stands still, the
    places an attack pressed there broke it from, and the fewest ticks from the press to the break; and
    each way such a press left the fighter, (ticks to the break, ticks to where it can act again, x, y,
    vx, vy, in the air, jumps used, motion), the fewest ticks to the break of each.

    The way out of a break is what the next target is reached from: a down air through a floor lands
    on it with the jumps back, a down special from beside it rises past it and is held to the end."""
    origin, track = session.origin, world.track
    neutral, pressed, followers = origin.neutral(), presses(origin), SS.following(origin)
    moving = set(SS.moving(track, tick))
    ((_, base),), = arena.run([(b'K', A.ORIGIN, [(neutral,) * tick])])
    out, outcomes = {}, {}
    try:
        field = world.guide.field_at(tick)
        for slot in sorted(track[tick]):
            if slot in moving:
                continue
            target, bit = track[tick][slot], 1 << slot
            places = []
            for cell in range(field.width * field.height):
                x, y = field.centre(cell)
                if not field.blocked[cell] and x % grain < S.CELL and y % grain < S.CELL and math.dist((x, y), target) < max(AWAY.get(name, ABOUT) for name in pressed):
                    places += [(x - x % grain, y - y % grain, facing, drift, rising, name)
                               for facing in (1, -1) for drift, rising in SS.MOVES for name in pressed
                               if math.dist((x, y), target) < AWAY.get(name, ABOUT)]
            # Followed until it can act again (and no further: a break after that is not the press's), each
            # way a search follows a state that cannot act (frame_beam's settle).
            programs = [R.Program((R.Step(SS.Place(origin, x, y, facing, pressed[name], drift, rising), 1, 1), *follow),
                                  SS.OUT + 1, False, True) for x, y, facing, drift, rising, name in places for follow in followers]
            requests = [(b'N', base.slot, programs[start:start + BATCH]) for start in range(0, len(programs), BATCH)]
            found, casts = 0, {}
            for (x, y, facing, drift, rising, name), (_, state, _, marks) in zip(
                    (place for place in places for _ in followers), (reply for replies in arena.run(requests) for reply in replies)):
                broke = next((at for at, mask in marks or () if mask & bit), None)
                if broke is None or broke - tick - 1 > REACH:
                    continue
                ticks = broke - tick - 1
                if name in AWAY:
                    if state is None or state['terminal'] or not F.free(state):
                        continue
                    casts.setdefault((x, y, facing), {}).setdefault((drift, rising), []).append((state, ticks))
                    continue
                found += (x, y, slot) not in out
                out[x, y, slot] = min(ticks, out.get((x, y, slot), ticks))
                SS.keep(outcomes.setdefault((x, y, slot), {}), state, ticks, tick)
            for (x, y, _), ways in casts.items():
                if 2 * len(ways) >= len(SS.MOVES):
                    ends = [end for each in ways.values() for end in each]
                    held = min(state['tick'] - tick - 1 for state, _ in ends)
                    found += (x, y, slot) not in out
                    out[x, y, slot] = min(held, out.get((x, y, slot), held))
                    for state, ticks in ends:
                        SS.keep(outcomes.setdefault((x, y, slot), {}), state, ticks, tick)
            log(f'target {slot}: {found} places of {len({(x, y) for x, y, *_ in places})}')
    finally:
        base.close()
    return out, {key: sorted(kinds.values()) for key, kinds in outcomes.items()}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--case', type=Path, required=True)
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=LOCAL / 'extracted/files')
    parser.add_argument('--vocabulary', type=Path, required=True, help="the fighter's vocabulary the strikes are added to (made if absent)")
    parser.add_argument('--arena', type=int, default=24)
    parser.add_argument('--tick', type=int, default=130, help='the tick the course is surveyed at')
    parser.add_argument('--grain', type=float, default=F.SHOT)
    parser.add_argument('--track-ticks', type=int, default=S.TRACK_TICKS)
    args = parser.parse_args(argv)
    origin, started = R.Origin(args.case), time.time()
    with R.RouteSession((args.build_dir / 'scene-start-probe').resolve(), args.asset_root.resolve(), origin) as session, \
            S.World(session, ticks=args.track_ticks, calibrate=False) as world, A.Arena(session, args.arena, slots=16) as arena:
        strikes, outcomes = survey(session, world, arena, args.tick, args.grain)
    vocabulary = F.Vocabulary(F.pads_of(origin))
    if args.vocabulary.exists():
        vocabulary.load(args.vocabulary)
    vocabulary.strikes[origin.id] = strikes
    vocabulary.outcomes[origin.id] = outcomes
    vocabulary.save(args.vocabulary)
    print(json.dumps({'origin': origin.id, 'tick': args.tick, 'places': len(strikes), 'outcomes': sum(map(len, outcomes.values())),
                      'targets': {slot: sum(1 for key in strikes if key[2] == slot) for slot in sorted({key[2] for key in strikes})},
                      'seconds': round(time.time() - started, 1)}))


if __name__ == '__main__':
    main()
