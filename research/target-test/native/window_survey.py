#!/usr/bin/env python3
"""When, as well as where, a target that moves breaks to each of a fighter's moves.

A target on a cycle is in reach of a place for part of the cycle only: from
under its floor at the bottom of its travel, from over it at the top. A guide
that holds a strike place good at any tick sends a fighter there by the safest
way and has it stand until the target comes round, and prices a climb twelve
ticks sooner at twelve ticks where it is worth a whole cycle, or nothing.

For each target that moves, its period is read from the course's track of it,
and the cycle is surveyed at STEPS ticks across the period: the fighter is
placed about the target's travel, moving each way (shot_survey.MOVES), and each
attack is pressed. A break is remembered by the place of the press and by the
phase of the cycle the target broke in. Placing is guidance and never evidence,
as in shot_survey.py; a search prices a state by when it can be at a place in
the phase the place is good in (frame_beam.Beam.windowed).
"""
import argparse
import collections
import json
import math
from pathlib import Path
import time

import arena as A
import frame_beam as F
import route as R
import shot_survey as SS
import sim as S
import techniques as T

LOCAL = Path(__file__).resolve().parents[1] / 'local'
STEPS = 10          # phases a cycle is surveyed at
ABOUT = 70.0        # how far from a target's travel the fighter is placed
REACH = 40          # ticks from a press a break is the press's
BATCH = 512


def periods(track, first):
    """{target: its period in ticks} for the targets that move, from the course's track of them."""
    out = {}
    for slot in track[first]:
        if all(math.dist(track[tick][slot], track[first][slot]) < 0.5 for tick in range(first, len(track), 7)):
            continue
        span = len(track) - first
        out[slot] = next((period for period in range(2, span // 2)
                          if all(math.dist(track[tick][slot], track[tick + period][slot]) < 0.05 for tick in range(first, len(track) - period))), None)
    return {slot: period for slot, period in out.items() if period}


def presses(origin):
    out = {f'A-{name}': origin.pad(('A',), stick=T.STICKS[name]) for name in ('neutral', 'up', 'down', 'left', 'right')}
    out.update({f'B-{name}': origin.pad(('B',), stick=T.STICKS[name]) for name in ('up', 'down', 'left', 'right')})
    return out


def survey(session, world, arena, first, grain, log=print):
    """{target: {'period', 'step', 'phases': {phase: [(x, y, ticks)]}}}: for each moving target and each phase
    of its cycle (the tick of the break over `step`, within the period), the places a press broke it from
    and the ticks from the press to the break."""
    origin, track = session.origin, world.track
    neutral, pressed = origin.neutral(), presses(origin)
    out = {}
    for slot, period in periods(track, first).items():
        step = max(1, period // STEPS)
        travel = [track[tick][slot] for tick in range(first, first + period)]
        phases = collections.defaultdict(dict)
        for at in range(first, first + period, step):
            ((_, base),), = arena.run([(b'K', A.ORIGIN, [(neutral,) * at])])
            try:
                field, bit = world.guide.field_at(at), 1 << slot
                places = []
                for cell in range(field.width * field.height):
                    x, y = field.centre(cell)
                    if (not field.blocked[cell] and x % grain < S.CELL and y % grain < S.CELL
                            and min(math.dist((x, y), place) for place in travel) < ABOUT):
                        places += [(x - x % grain, y - y % grain, facing, drift, rising, name)
                                   for facing in (1, -1) for drift, rising in SS.MOVES for name in pressed]
                programs = [R.Program((R.Step(SS.Place(origin, x, y, facing, pressed[name], drift, rising), 1, 1), R.Step(neutral, REACH, REACH)),
                                      REACH + 1, False, True) for x, y, facing, drift, rising, name in places]
                requests = [(b'N', base.slot, programs[start:start + BATCH]) for start in range(0, len(programs), BATCH)]
                for (x, y, *_), (_, _, _, marks) in zip(places, (reply for replies in arena.run(requests) for reply in replies)):
                    broke = next((tick for tick, mask in marks or () if mask & bit), None)
                    if broke is not None:
                        phase, ticks = broke % period // step, broke - at - 1
                        if ticks < phases[phase].get((x, y), REACH + 1):
                            phases[phase][x, y] = ticks
            finally:
                base.close()
        out[slot] = {'period': period, 'step': step, 'phases': {phase: [(x, y, ticks) for (x, y), ticks in sorted(places.items())]
                                                                for phase, places in sorted(phases.items())}}
        log(f'target {slot}: a cycle of {period} ticks; places by phase ' + ', '.join(f'{phase}: {len(places)}' for phase, places in sorted(phases.items())))
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--case', type=Path, required=True)
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=LOCAL / 'extracted/files')
    parser.add_argument('--vocabulary', type=Path, required=True, help="the fighter's vocabulary the windows are added to (made if absent)")
    parser.add_argument('--arena', type=int, default=24)
    parser.add_argument('--tick', type=int, default=130, help='the tick the cycles are surveyed from')
    parser.add_argument('--grain', type=float, default=8.0)
    parser.add_argument('--track-ticks', type=int, default=S.TRACK_TICKS)
    args = parser.parse_args(argv)
    origin, started = R.Origin(args.case), time.time()
    with R.RouteSession((args.build_dir / 'scene-start-probe').resolve(), args.asset_root.resolve(), origin) as session:
        with S.World(session, ticks=args.track_ticks, calibrate=False) as world, A.Arena(session, args.arena, slots=16) as arena:
            windows = survey(session, world, arena, args.tick, args.grain)
    vocabulary = F.Vocabulary(len(F.BUTTONS) * len(F.STICKS))
    if args.vocabulary.exists():
        vocabulary.load(args.vocabulary)
    vocabulary.windows[origin.id] = windows
    vocabulary.save(args.vocabulary)
    print(json.dumps({'origin': origin.id, 'targets': {slot: {'period': entry['period'], 'places': sum(map(len, entry['phases'].values()))}
                                                       for slot, entry in windows.items()}, 'seconds': round(time.time() - started, 1)}))


if __name__ == '__main__':
    main()
