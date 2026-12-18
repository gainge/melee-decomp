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
LONGEST = 8000      # ticks of track at most, looking for a cycle


def presses(origin):
    out = {f'A-{name}': origin.pad(('A',), stick=T.STICKS[name]) for name in ('neutral', 'up', 'down', 'left', 'right')}
    out.update({f'B-{name}': origin.pad(('B',), stick=T.STICKS[name]) for name in ('up', 'down', 'left', 'right')})
    return out


def survey(session, world, arena, first, grain, follow=False, every=0, steps=STEPS, log=print):
    """{target: {'period', 'step', 'phases': {phase: [(x, y, ticks)]}}}: for each moving target and each phase
    of its cycle (the tick of the break over `step`, within the period), the places a press broke it from
    and the ticks from the press to the break. With `follow`, each press is followed until the fighter can
    act again, each way (strike_survey's outcomes), and the entry keeps where each break left it."""
    origin, track = session.origin, world.track
    neutral, pressed = origin.neutral(), presses(origin)
    # Followed only for the searches that price a break's way out (--outcomes): five ways, each to 120 ticks,
    # where the break itself is known within REACH.
    followers, length = (SS.following(origin), SS.OUT + 1) if follow else (((R.Step(neutral, REACH, REACH),),), REACH + 1)
    periods, out = SS.periods(track, first), {}
    # Targets on one cycle are surveyed together: a press's marks say every target it broke, and on
    # Ganondorf's course nine targets share one cycle of 900 ticks.
    for period in sorted(set(periods.values())):
        slots = sorted(slot for slot, other in periods.items() if other == period)
        step = max(1, period // steps)
        travels = {slot: [track[tick][slot] for tick in range(first, first + period)] for slot in slots}
        near = {}
        phases = {slot: collections.defaultdict(dict) for slot in slots}
        outcomes = {slot: collections.defaultdict(dict) for slot in slots}
        # Pressed every `every` ticks, or once a phase: a phase's places are where the target breaks from at
        # any tick of it, and pressed once a phase they are where it is at that one tick. Target 9 on
        # Ganondorf's course rises a hundred and twenty units and falls back within one phase of ninety.
        for at in range(first, first + period, min(step, every) if every else step):
            ((_, base),), = arena.run([(b'K', A.ORIGIN, [(neutral,) * at])])
            try:
                field = world.guide.field_at(at)
                places = []
                for cell in range(field.width * field.height):
                    x, y = field.centre(cell)
                    if field.blocked[cell] or x % grain >= S.CELL or y % grain >= S.CELL:
                        continue
                    key = (x - x % grain, y - y % grain)
                    if key not in near:
                        near[key] = [slot for slot in slots if min(math.dist((x, y), place) for place in travels[slot]) < ABOUT]
                    if near[key]:
                        places += [(*key, facing, drift, rising, name) for facing in (1, -1) for drift, rising in SS.MOVES for name in pressed]
                programs = [R.Program((R.Step(SS.Place(origin, x, y, facing, pressed[name], drift, rising), 1, 1), *ways), length, False, True)
                            for x, y, facing, drift, rising, name in places for ways in followers]
                requests = [(b'N', base.slot, programs[start:start + BATCH]) for start in range(0, len(programs), BATCH)]
                for (x, y, *_), (_, state, _, marks) in zip((place for place in places for _ in followers),
                                                            (reply for replies in arena.run(requests) for reply in replies)):
                    for slot in near[x, y]:
                        broke = next((tick for tick, mask in marks or () if mask & 1 << slot), None)
                        if broke is None or broke - at - 1 > REACH:
                            continue
                        phase, ticks = broke % period // step, broke - at - 1
                        if ticks < phases[slot][phase].get((x, y), REACH + 1):
                            phases[slot][phase][x, y] = ticks
                        if follow:
                            SS.keep(outcomes[slot][phase].setdefault((x, y), {}), state, ticks, at)
            finally:
                base.close()
        for slot in slots:
            out[slot] = {'period': period, 'step': step, 'phases': {phase: [(x, y, ticks) for (x, y), ticks in sorted(places.items())]
                                                                    for phase, places in sorted(phases[slot].items())}}
            if follow:
                # {phase: {(x, y): [outcome]}}: where each break left the fighter (strike_survey.keep).
                out[slot]['outcomes'] = {phase: {place: sorted(kinds.values()) for place, kinds in sorted(places.items())}
                                         for phase, places in sorted(outcomes[slot].items())}
            log(f'target {slot}: a cycle of {period} ticks; places by phase '
                + ', '.join(f'{phase}: {len(places)}' for phase, places in sorted(phases[slot].items())))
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
    parser.add_argument('--every', type=int, default=0, help='ticks between the ticks pressed at within a phase (0: once a phase)')
    parser.add_argument('--phases', type=int, default=STEPS, help='phases a cycle is cut into (searched with frame_beam --pin when fine)')
    parser.add_argument('--track-ticks', type=int, default=S.TRACK_TICKS)
    parser.add_argument('--follow', action='store_true', help='follow each press to where the fighter can act again (for --outcomes)')
    args = parser.parse_args(argv)
    origin, started = R.Origin(args.case), time.time()
    with R.RouteSession((args.build_dir / 'scene-start-probe').resolve(), args.asset_root.resolve(), origin) as session:
        ticks = args.track_ticks
        while True:
            # A cycle is found only where the track holds two of it: Mewtwo's course moves five targets on
            # one of 799 ticks, and a track of a thousand saw none of them.
            track = S.target_track(session, ticks)
            if set(SS.periods(track, args.tick)) >= set(SS.moving(track, args.tick)) or ticks >= LONGEST:
                break
            ticks *= 2
        with S.World(session, ticks=ticks, calibrate=False) as world, A.Arena(session, args.arena, slots=16) as arena:
            windows = survey(session, world, arena, args.tick, args.grain, args.follow, args.every, args.phases, log=lambda line: print(line, flush=True))
    vocabulary = F.Vocabulary(len(F.BUTTONS) * len(F.STICKS))
    if args.vocabulary.exists():
        vocabulary.load(args.vocabulary)
    vocabulary.windows[origin.id] = windows
    vocabulary.save(args.vocabulary)
    print(json.dumps({'origin': origin.id, 'targets': {slot: {'period': entry['period'], 'places': sum(map(len, entry['phases'].values()))}
                                                       for slot, entry in windows.items()}, 'seconds': round(time.time() - started, 1)}))


if __name__ == '__main__':
    main()
