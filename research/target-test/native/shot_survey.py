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
import functools
import json
import math
from pathlib import Path
import pickle
import time

import arena as A
import frame_beam as F
import rng_steer as RS
import route as R
import sim as S
import techniques as T

LOCAL = Path(__file__).resolve().parents[1] / 'local'
PRESS = 40          # ticks from the press within which a projectile appears, or the fighter has none
FLIGHT = 150        # ticks a placed shot is followed for
BATCH = 256         # programs to a request
STEPS = 10          # phases a moving target's cycle is surveyed at
LATE = 8            # ticks past the usual a projectile may appear, where the fighter lands first
ROOM = 60.0         # units clear over the place the press is measured from: room to rise into
BLOCK = 16.0        # units a side of the blocks a course is swept by (swept)
OUT = 120           # ticks from a press the fighter is followed to where it can act again (following)
# How a placed fighter moves as it presses: (across, of its fastest drift in the air; up, of the speed its jump leaves the ground with)
MOVES = tuple((drift, rising) for rising in (0.0, 0.5) for drift in (0.0, 1.0, -1.0))
# The specials surveyed, by the stick held with the press for a fighter facing right and facing left.
SPECIALS = {'neutral': ('neutral', 'neutral'), 'down': ('down', 'down'), 'side': ('right', 'left'), 'up': ('up', 'up')}


Place = R.Place


def moving(track, first):
    """The targets that move, from the course's track of them."""
    return [slot for slot in track[first]
            if not all(math.dist(track[tick][slot], track[first][slot]) < 0.5 for tick in range(first, len(track), 7))]


def periods(track, first):
    """{target: its period in ticks} for the targets that move, from the course's track of them. A target
    whose period is over half the track past `first` is left out: the caller needs a longer track."""
    out = {}
    for slot in moving(track, first):
        span = len(track) - first
        out[slot] = next((period for period in range(2, span // 2)
                          if all(math.dist(track[tick][slot], track[tick + period][slot]) < 0.05 for tick in range(first, len(track) - period))), None)
    return {slot: period for slot, period in out.items() if period}


def following(origin):
    """What a press is followed with until the fighter can act again, each way a search follows a state
    that cannot act (frame_beam's settle): the stick let go, or held to a side, with the shield pressed on
    alternate ticks for the landing it halves (a down air through a floor that lands is held thirty-two
    ticks, or sixteen)."""
    shielded = [[origin.pad(('L',) if (step + first) % 2 else (), stick=stick) for step in range(OUT)]
                for first, stick in ((0, T.STICKS['neutral']), (1, T.STICKS['neutral']), (0, T.STICKS['left']), (0, T.STICKS['right']))]
    return [(R.Step(origin.neutral(), 1, OUT, 'free'),)] + [
        (R.Step(pads[0], 1, 1, 'free'), *(R.Step(pad, 0, 1, 'free') for pad in pads[1:])) for pads in shielded]


def keep(kinds, state, ticks, pressed):
    """Add to `kinds` the way a press at tick `pressed`, its break `ticks` on, left the fighter (`state`, where
    it can act again): (ticks to the break, to acting, x, y, vx, vy, in the air, jumps used, motion). One of
    each way out (to the grid's cell, in the air or not, its jumps): the soonest to the break."""
    if state is None:
        return
    (ox, oy), (vx, vy) = state['position'], state['velocity']
    outcome = (ticks, state['tick'] - pressed - 1, round(ox, 1), round(oy, 1), round(vx, 2), round(vy, 2),
               int(state['ground_or_air']), state['jumps_used'], state['motion_id'])
    kind = (int(ox // S.CELL), int(oy // S.CELL), outcome[6], outcome[7])
    if kind not in kinds or outcome[:2] < kinds[kind][:2]:
        kinds[kind] = outcome


def pressed(origin, special, facing=1):
    return origin.pad(('B',), stick=T.STICKS[SPECIALS[special][facing < 0]])


def measure(arena, base, origin, field, tick, special='neutral'):
    """([(drift, rising, across, up)], lead, held): how far each of MOVES carries the fighter from the press
    to the projectile's appearing, the ticks between, and the ticks the press holds the fighter; from a
    place in the open with ROOM over it to rise into (geometry.Field.open). None for
    a fighter whose special puts nothing in flight."""
    neutral, special = origin.neutral(), pressed(origin, special)
    x0, y0 = field.open(ROOM)
    moves, lead = [], None
    for drift, rising in MOVES:
        states = arena.run([(b'B', base.slot, [(Place(origin, x0, y0, 1, special, drift, rising),) + (neutral,) * wait for wait in range(PRESS)])])[0]
        # A projectile that appears on a target breaks it and is never seen in flight.
        lead = next((wait for wait, (_, state) in enumerate(states)
                     if state and (state['flying'] or state['broken_targets'] & ~base.state['broken_targets'])), None)
        if lead is None:
            return None
        moves.append((drift, rising, states[lead][1]['position'][0] - x0, states[lead][1]['position'][1] - y0))
    (_, freed, _, _), = arena.run([(b'N', base.slot, [R.Program((R.Step(Place(origin, x0, y0, 1, special), 1, 1),
                                                                  R.Step(neutral, 0, F.HORIZON, 'free')), F.HORIZON + 1, False, False)])])[0]
    return moves, lead, freed['tick'] - base.state['tick'] - 1


def blocks(field, grain):
    """{(i, j): [(x, y)]}: the open places of the grid by the block they are in, the nearest its middle first."""
    out = {}
    for cell in range(field.width * field.height):
        x, y = field.centre(cell)
        if not field.blocked[cell] and x % grain < S.CELL and y % grain < S.CELL:
            out.setdefault((int(x // BLOCK), int(y // BLOCK)), []).append((x - x % grain, y - y % grain))
    for (i, j), places in out.items():
        places.sort(key=lambda place: (math.dist(place, ((i + .5) * BLOCK, (j + .5) * BLOCK)), place))
    return out


def placings(places, moves):
    """fired()'s placings: (x, y, facing, drift, rising) of each, set back so the projectile appears at the place."""
    return [(x - across, y - up, facing, drift, rising)
            for x, y in places for facing in (1, -1) for drift, rising, across, up in moves]


def swept(arena, base, origin, field, moves, lead, grain, hide=0, special='neutral'):
    """{placing: what fired() makes of it}, for every placing fired: one place of each block, then the whole of each
    block that broke something and of those about it, until no block is added. A projectile breaks a target from
    places that lie together near it, and most of a tall course is near none: fired from every place of Ice Climbers'
    course, a flame's survey is half a million placings for each target, phase and outcome."""
    open_places = blocks(field, grain)
    out, asked, whole = {}, [(block, places[:1]) for block, places in open_places.items()], set()
    while asked:
        fresh = [(block, placing) for block, places in asked for placing in placings(places, moves) if placing not in out]
        shots = fired(arena, base, origin, [placing for _, placing in fresh], lead, grain, hide, special)
        out.update((placing, shot) for (_, placing), shot in zip(fresh, shots))
        broke = {block for (block, _), shot in zip(fresh, shots) if shot is not None}
        about = {(i + di, j + dj) for i, j in broke for di in (-1, 0, 1) for dj in (-1, 0, 1)}
        asked = [(block, open_places[block]) for block in sorted((about & open_places.keys()) - whole)]
        whole.update(block for block, _ in asked)
    return out


def followed(arena, base, origin, standing, special='neutral'):
    """{(x, y, target): [outcome]}: for each placing of swept() whose shot broke a target that stands still,
    each way firing left the fighter where it can act again (keep), the ticks to the break from the press.
    A shot is fired on the way somewhere: the hold is drifted through, and the next target is reached from
    where the drift ends, not from the firing place."""
    tick, followers = base.state['tick'], following(origin)
    chosen = [(place, shot) for place, shot in standing.items() if shot is not None]
    programs = [R.Program((R.Step(Place(origin, x, y, facing, pressed(origin, special, facing), drift, rising), 1, 1), *follow),
                          OUT + 1, False, True) for (x, y, facing, drift, rising), _ in chosen for follow in followers]
    replies = [reply for replies in arena.run([(b'N', base.slot, programs[start:start + BATCH]) for start in range(0, len(programs), BATCH)])
               for reply in replies]
    out = {}
    for index, (_, (x, y, wait, breaks, *_)) in enumerate(chosen):
        for _, state, _, _ in replies[index * len(followers):(index + 1) * len(followers)]:
            for slot, ticks in breaks.items():
                keep(out.setdefault((x, y, slot), {}), state, wait + ticks, tick)
    return {key: sorted(kinds.values()) for key, kinds in out.items()}


def fired(arena, base, origin, places, lead, grain, hide=0, special='neutral'):
    """For each placing of `places` (placings): None, or (x, y, the ticks from the press to the
    projectile, {target: ticks from its appearing to the break}, facing, drift, rising), with the targets of `hide` struck by
    nothing. A shot is known by where the projectile did appear, whatever was asked for: a fighter that
    struck something on the way was somewhere else."""
    neutral, tick = origin.neutral(), base.state['tick']
    firsts = [Place(origin, x, y, facing, pressed(origin, special, facing), drift, rising, hide) for x, y, facing, drift, rising in places]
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
    out = []
    for (wait, at_once), (_, state, _, marks), (_, _, facing, drift, rising) in zip(stood, flown, places):
        if at_once is None or not marks or not (at_once['flying'] or at_once['broken_targets'] & ~before):
            out.append(None)
            continue
        x, y = (round(value / grain) * grain for value in at_once['position'])
        breaks = {}
        for at, mask in marks:
            for slot in range(32):
                # From no distance too: a projectile breaks a target without the hit's freeze on the fighter.
                if mask >> slot & 1 and not before >> slot & 1 and at - (tick + 1 + wait) >= 0:
                    breaks.setdefault(slot, at - (tick + 1 + wait))
        out.append((x, y, wait, breaks, facing, drift, rising) if breaks else None)
    return out


def rolls(arena, origin, field, tick, special):
    """Whether a special makes a steerable draw, pressed in the open as measure() presses it: where the course
    starts the fighter, a flipper may have struck him before the draw."""
    neutral, (x, y) = origin.neutral(), field.open(ROOM)
    ((_, base),), = arena.run([(b'K', A.ORIGIN, [(neutral,) * tick])])
    try:
        pads = (Place(origin, x, y, 1, pressed(origin, special)),) + (neutral,) * PRESS
        ((_, state),), = arena.run([(b'B', base.slot, [pads])])
        return state is not None and state['steer_draws'] > base.state['steer_draws']
    finally:
        base.close()


def survey(session, world, arena, tick, grain, log=functools.partial(print, flush=True), special='neutral', asked=0, whole=True):
    """(shots, behind, phased, held, lead, volleys, aims), or None for a fighter whose `special` puts nothing in flight.

    shots   {(x, y, target): ticks}: where a projectile appearing breaks a target that stands still, every
            target standing, and the ticks from its appearing to the break.
    behind  {(x, y, target): (ticks, mask)}: the same of a target standing alone, where with every target
            standing the projectile broke those of the mask and not it. A projectile ends on the first
            target in its way, so the place is good once those are broken.
    phased  {target: {'period', 'step', 'phases': {phase: [(x, y, ticks)]}}}: a target that moves, standing
            alone, by the phase of its cycle it broke in (the tick of the break over `step`, within the
            period); the ticks are from the press, as window_survey's are of a move's.
    held, lead: the ticks the press holds the fighter, and those from it to the projectile.
    volleys {(x, y): {targets}}: the sets of standing targets one shot from a place broke together.
    `asked` is the outcome of a steered roll every tick asks for (rng_steer.asking). Not `whole`, the shots are
    fired once with every target standing and nothing more: no targets alone, no phases, no ways on.
    aims    {(x, y, target): (ticks, facing, drift, rising, wait, mask, ways)}: how the fighter was placed for the
            soonest break of a standing target from a place by this special, the ticks from the press to
            the projectile, the targets that have to be gone first, and every (facing, drift, rising) that
            broke it from there: what a search that would fire from there has to arrive as."""
    origin, track = RS.asking(session.origin, asked) if asked else session.origin, world.track
    neutral = origin.neutral()
    every = sum(1 << slot for slot in track[tick])
    # Phased by period where the track is long enough to show one; kept out of the places of standing
    # targets whether or not: Luigi's course's targets have a cycle longer than the track, and as targets
    # that stand they were surveyed where they were at this tick alone.
    cycles = periods(track, tick)
    moved = {slot: cycles.get(slot) for slot in moving(track, tick)}

    def at(when):
        ((_, base),), = arena.run([(b'K', A.ORIGIN, [(neutral,) * when])])
        return base

    base = at(tick)
    try:
        field = world.guide.field_at(tick)
        measured = measure(arena, base, origin, field, tick, special)
        if measured is None:
            return None
        moves, lead, held = measured
        log(f'the projectile appears {lead} ticks after the press, the fighter held {held} ticks; '
            + ', '.join(f'drift {drift:+.0f} rise {rising:.1f}: moved {across:+.1f}, {up:+.1f}' for drift, rising, across, up in moves))
        standing = swept(arena, base, origin, field, moves, lead, grain, special=special)
        outcomes = {key: ways for key, ways in (followed(arena, base, origin, standing, special) if whole else {}).items()
                    if key[2] not in moved}
        shots, behind, volleys, aims, ways = {}, {}, {}, {}, {}
        # Every break, of a target that stands or moves, as the place less the target's at the break and the
        # ticks from the press (intercept.py): the same shot wherever the target is when it arrives.
        relative = {}
        for shot in filter(None, standing.values()):
            x, y, wait, breaks, facing, drift, rising = shot
            for slot, ticks in breaks.items():
                tx, ty = track[min(tick + 1 + wait + ticks, len(track) - 1)][slot]
                key = (round(x - tx, 1), round(y - ty, 1))
                relative[key] = min(wait + ticks, relative.get(key, wait + ticks))
            for slot, ticks in breaks.items():
                if slot not in moved:
                    shots[x, y, slot] = min(ticks, shots.get((x, y, slot), ticks))
                    aims[x, y, slot] = min(aims.get((x, y, slot), (ticks + 1,)), (ticks, facing, drift, rising, wait, 0))
                    ways.setdefault((x, y, slot), set()).add((facing, drift, rising))
            together = frozenset(slot for slot in breaks if slot not in moved)
            if len(together) > 1:
                volleys.setdefault((x, y), set()).add(together)
        for slot in sorted(track[tick]):
            if slot in moved or not whole:
                continue
            alone = {placing: shot for placing, shot in swept(arena, base, origin, field, moves, lead, grain, every & ~(1 << slot), special).items()
                     if shot is not None and slot in shot[3]}
            unasked = [placing for placing in alone if placing not in standing]
            standing.update(zip(unasked, fired(arena, base, origin, unasked, lead, grain, special=special)))
            for placing, shot in alone.items():
                stood = standing[placing]
                if stood is not None and slot in stood[3]:
                    continue
                x, y, wait, breaks, facing, drift, rising = shot
                mask = sum(1 << other for other in (stood[3] if stood else ()))
                if mask and (x, y, slot) not in shots and breaks[slot] < behind.get((x, y, slot), (FLIGHT, 0))[0]:
                    behind[x, y, slot] = (breaks[slot], mask)
                    aims[x, y, slot] = (breaks[slot], facing, drift, rising, wait, mask)
            log(f'target {slot}: {sum(1 for key in shots if key[2] == slot)} places, {sum(1 for key in behind if key[2] == slot)} more behind others')
        # And every way of arriving that broke it from there: a place one placing of twelve fires from
        # is a place a search's states seldom fire from.
        aims = {key: entry + (frozenset(ways.get(key, {entry[1:4]})),) for key, entry in aims.items()}
    finally:
        base.close()
    phased = {}
    for slot, period in moved.items():
        if period is None or not whole:
            continue
        step = max(1, period // STEPS)
        phases = collections.defaultdict(dict)
        for when in range(tick, tick + period, step):
            base = at(when)
            try:
                for shot in filter(None, swept(arena, base, origin, world.guide.field_at(when), moves, lead, grain, every & ~(1 << slot), special).values()):
                    x, y, wait, breaks = shot[:4]
                    if slot in breaks:
                        phase, ticks = (when + 1 + wait + breaks[slot]) % period // step, wait + breaks[slot]
                        if ticks < phases[phase].get((x, y), FLIGHT + PRESS):
                            phases[phase][x, y] = ticks
            finally:
                base.close()
        phased[slot] = {'period': period, 'step': step, 'phases': {phase: [(x, y, ticks) for (x, y), ticks in sorted(places.items())]
                                                                   for phase, places in sorted(phases.items())}}
        log(f'target {slot}: a cycle of {period} ticks; places by phase ' + ', '.join(f'{phase}: {len(places)}' for phase, places in sorted(phases.items())))
    return shots, behind, phased, held, lead, volleys, aims, outcomes, sorted((dx, dy, ticks) for (dx, dy), ticks in relative.items())


def argument_parser():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--case', type=Path, required=True)
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=LOCAL / 'extracted/files')
    parser.add_argument('--vocabulary', type=Path, required=True, help="the fighter's vocabulary the shots are added to (made if absent)")
    parser.add_argument('--arena', type=int, default=24)
    parser.add_argument('--tick', type=int, default=130, help='the tick the course is surveyed at')
    parser.add_argument('--grain', type=float, default=F.SHOT)
    parser.add_argument('--track-ticks', type=int, default=S.TRACK_TICKS)
    parser.add_argument('--specials', default=','.join(SPECIALS),
                        help='the specials surveyed (one that puts nothing in flight is passed over in seconds)')
    return parser


def main(argv=None):
    args = argument_parser().parse_args(argv)
    origin, started = R.Origin(args.case), time.time()
    found = {}
    with R.RouteSession((args.build_dir / 'scene-start-probe').resolve(), args.asset_root.resolve(), origin) as session:
        with S.World(session, ticks=args.track_ticks, calibrate=False) as world, A.Arena(session, args.arena, slots=16) as arena:
            site = RS.site_of(origin)
            for special in args.specials.split(','):
                print(f'special {special}', flush=True)
                found[special, 0] = survey(session, world, arena, args.tick, args.grain, special=special)
                # A steered roll: what the shot breaks when it comes out each way, for a search may ask for any.
                if site is not None and site.lasts == 'flight' and found[special, 0] is not None and rolls(arena, origin, world.guide.field_at(args.tick), args.tick, special):
                    ahead = site.ahead()
                    for outcome in ahead:
                        # Whole for the ends of the range, which reach what the game's own roll does not.
                        print(f'special {special}, outcome {outcome}', flush=True)
                        found[special, outcome] = survey(session, world, arena, args.tick, args.grain, special=special, asked=outcome,
                                                         whole=outcome in (ahead[0], ahead[-1]))
            moved = set(moving(world.track, args.tick))
    found = {which: result for which, result in found.items() if result is not None}
    if not found:
        print(json.dumps({'origin': origin.id, 'places': 0}))
        return
    vocabulary = F.Vocabulary(F.pads_of(origin))
    if args.vocabulary.exists():
        vocabulary.load(args.vocabulary)
    # A survey is the whole of what is known of a course's shots from placing: what a search's own
    # states fired is kept beside it, and a moving target's from one tick is not.
    known = vocabulary.shots.setdefault(origin.id, {})
    for key in [key for key in known if key[2] in moved]:
        del known[key]
    behind, aims = vocabulary.behind.setdefault(origin.id, {}), vocabulary.aims.setdefault(origin.id, {})
    windows = vocabulary.windows.setdefault(origin.id, {})
    followed = vocabulary.shot_outcomes.setdefault(origin.id, {})
    relative = vocabulary.relative[origin.id] = {}
    for (special, _), result in found.items():
        merged = {(dx, dy): ticks for dx, dy, ticks in relative.get(special, ())}
        for dx, dy, ticks in result[8]:
            merged[dx, dy] = min(ticks, merged.get((dx, dy), ticks))
        relative[special] = sorted((dx, dy, ticks) for (dx, dy), ticks in merged.items())
    for (special, _), (shots, hidden, phased, held, lead, volleys, aimed, ways, _) in found.items():
        for key, entries in ways.items():
            followed[key] = sorted(set(followed.get(key, [])) | set(entries))
        for key, ticks in shots.items():
            known[key] = min(ticks, known.get(key, ticks))
        for key, entry in hidden.items():
            behind[key] = min(entry, behind.get(key, entry))
        for key, entry in aimed.items():
            kept = aims.setdefault(key, {}).get(special)
            aims[key][special] = entry if kept is None else min(kept, entry, key=lambda one: one[:6])
        for place, sets in volleys.items():
            vocabulary.volleys.setdefault(origin.id, {}).setdefault(place, set()).update(sets)
        for slot, entry in phased.items():
            if slot not in windows or (windows[slot]['period'], windows[slot]['step']) != (entry['period'], entry['step']):
                windows[slot] = {'period': entry['period'], 'step': entry['step'], 'phases': {}}
            for phase, places in entry['phases'].items():
                merged = {(x, y): ticks for x, y, ticks in windows[slot]['phases'].get(phase, ())}
                for x, y, ticks in places:
                    merged[x, y] = min(ticks, merged.get((x, y), ticks))
                windows[slot]['phases'][phase] = [(x, y, ticks) for (x, y), ticks in sorted(merged.items())]
    # What a press costs the fighter is known by the first special surveyed that fires; each one's is kept beside it.
    first = next(iter(found))
    vocabulary.commit[origin.id] = {'held': found[first][3], 'lead': found[first][4],
                                    'specials': {special: {'held': result[3], 'lead': result[4]} for (special, _), result in reversed(found.items())}}
    vocabulary.save(args.vocabulary)
    print(json.dumps({'origin': origin.id, 'tick': args.tick, 'seconds': round(time.time() - started, 1),
                      'specials': {special + (f'={asked}' if asked else ''): {'places': len(shots), 'targets': dict(sorted(collections.Counter(slot for _, _, slot in shots).items())),
                                             'behind': dict(sorted(collections.Counter(slot for _, _, slot in hidden).items())),
                                             'phased': {slot: sum(map(len, entry['phases'].values())) for slot, entry in phased.items()},
                                             'volleys': len(volleys), 'held': held, 'lead': lead, 'outcomes': sum(map(len, ways.values()))}
                                   for (special, asked), (shots, hidden, phased, held, lead, volleys, _, ways, _) in found.items()}}))


if __name__ == '__main__':
    main()
