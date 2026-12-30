#!/usr/bin/env python3
"""Where touching the course throws the fighter, and where it can act again.

Some courses throw a fighter that touches them: a flipper bounces it, a line that hurts knocks it away
(Mewtwo's course gives the lines of two of its joints hit attributes, grTMewtwo_802224B4). A throw is a
long way in a few ticks, and the guide, a grid walked a cell at a time, knows nothing of it: Ganondorf's
412 on Mewtwo's course and Mario's 598 on Marth's both ride one, and every lead a search made on either
met the route again where the route was thrown.

The fighter is placed at rest and moving each way (shot_survey.MOVES) at every open place of a grid
across the course, held still for HOLD ticks and then until it can act, and where that hurts it again with the stick held each way. A placing whose fighter has
taken damage by then was thrown: the place, where it could act again and the ticks between are kept
(Vocabulary.launches), the fewest ticks for each pair of places. Placing is guidance and never evidence,
as in shot_survey.py; a search's guide goes by the throws as ways of their own (geometry.Field.leap).
"""
import argparse
import json
import math
from pathlib import Path
import time

import arena as A
import frame_beam as F
import route as R
import shot_survey as SS
import sim as S

LOCAL = Path(__file__).resolve().parents[1] / 'local'
HOLD = 12           # ticks a placed fighter is held still for before it is followed until it can act
FOLLOW = 120        # ticks it is followed for at the most
UNTIL = 'actionable'  # out of hitstun: tumble can act (a jump, an aerial, an air dodge), which 'free' does not count
BATCH = 512


def survey(session, world, arena, ticks, grain, log=print):
    """[(x, y, x, y, ticks)]: each place a fighter placed there was thrown from, where it could first act
    again and the ticks from its placing, the fewest for each pair of places."""
    origin, neutral = session.origin, session.origin.neutral()
    best = {}
    for at in ticks:
        ((_, base),), = arena.run([(b'K', A.ORIGIN, [(neutral,) * at])])
        try:
            field = world.guide.field_at(at)
            places = []
            for cell in range(field.width * field.height):
                x, y = field.centre(cell)
                if not field.blocked[cell] and x % grain < S.CELL and y % grain < S.CELL:
                    places += [(x - x % grain, y - y % grain, facing, drift, rising) for facing in (1, -1) for drift, rising in SS.MOVES]
            programs = [R.Program((R.Step(SS.Place(origin, x, y, facing, neutral, drift, rising), 1, 1), R.Step(neutral, HOLD, HOLD),
                                   R.Step(neutral, 0, FOLLOW, UNTIL)), 1 + HOLD + FOLLOW, False, True)
                        for x, y, facing, drift, rising in places]
            requests = [(b'N', base.slot, programs[start:start + BATCH]) for start in range(0, len(programs), BATCH)]
            thrown, replies = 0, [reply for some in arena.run(requests) for reply in some]
            # Those that were, again with the stick held each way from the touch on: where a throw goes is the fighter's to turn (DI), and how it lands.
            held = [(place, stick) for place, reply in zip(places, replies) if not reply[0] and reply[1] and reply[1]['percent'] > 0 for stick in F.STICKS[1:] if max(map(abs, stick)) > 40]
            programs = [R.Program((R.Step(SS.Place(origin, x, y, facing, origin.pad((), stick), drift, rising), 1, 1), R.Step(origin.pad((), stick), HOLD, HOLD),
                                   R.Step(origin.pad((), stick), 0, FOLLOW, UNTIL)), 1 + HOLD + FOLLOW, False, True)
                        for (x, y, facing, drift, rising), stick in held]
            replies += [reply for some in arena.run([(b'N', base.slot, programs[start:start + BATCH]) for start in range(0, len(programs), BATCH)]) for reply in some]
            for (x, y, *_), reply in zip(places + [place for place, _ in held], replies):
                status, state = reply[0], reply[1]
                if status or state is None or state['terminal'] or state['percent'] <= 0:
                    continue
                x1, y1 = state['position']
                spent = max(1, state['tick'] - at)
                key = (x, y, math.floor(x1 / grain), math.floor(y1 / grain))
                if spent < best.get(key, (math.inf,))[0]:
                    best[key] = (spent, x1, y1)
                thrown += 1
            log(f'tick {at}: {len(places)} placings, {thrown} thrown')
        finally:
            base.close()
    return [(x, y, round(x1, 1), round(y1, 1), spent) for (x, y, _, _), (spent, x1, y1) in sorted(best.items())]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--case', type=R.start_argument, required=True)
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=LOCAL / 'extracted/files')
    parser.add_argument('--vocabulary', type=Path, required=True, help="the fighter's vocabulary the launches are added to (made if absent)")
    parser.add_argument('--arena', type=int, default=24)
    parser.add_argument('--ticks', default='130', help='the ticks the course is surveyed at, for throws that move')
    parser.add_argument('--grain', type=float, default=8.0)
    args = parser.parse_args(argv)
    origin, started = R.open_start(args.case), time.time()
    ticks = [int(tick) for tick in args.ticks.split(',')]
    with R.RouteSession((args.build_dir / 'scene-start-probe').resolve(), args.asset_root.resolve(), origin) as session:
        with S.World(session, ticks=max(ticks) + 1, calibrate=False) as world, A.Arena(session, args.arena, slots=16) as arena:
            launches = survey(session, world, arena, ticks, args.grain)
    vocabulary = F.vocabulary_of(origin, args.vocabulary)
    vocabulary.launches[origin.id] = launches
    vocabulary.save(args.vocabulary)
    print(json.dumps({'origin': origin.id, 'launches': len(launches), 'seconds': round(time.time() - started, 1)}))


if __name__ == '__main__':
    main()
