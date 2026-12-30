#!/usr/bin/env python3
"""Where on a course what a fighter throws breaks each target from, and when.

The shot survey (shot_survey.py) presses a special and follows what flies. A fighter that comes by an item
flies nothing with the press: the item is in its hand, and what it breaks is a matter of the throw after.
Here the fighter is given each item its specials can put in its hand and placed about the course as there,
and each throw it has is made from each place.

Nothing is told of the fighter or its items. A way to an item is any special, with any outcome its
steered roll can be asked for, that leaves something in hand on a floor. A throw is any press that
empties the hand, one kept of those that come out as one motion: strong and soft, each way, and let fall, as
the game has them. With a Beam Sword in hand A swings and is no throw; Z is.

A course's targets may all move, and an item that bounces goes where the floors send it, so an entry is
kept as it was: the tick and place of the press, and the ticks to each target it broke. What of it holds
elsewhere is read from the entries (split): a break found again at the same offset from the target's place,
as many ticks on, from places apart is the item's own flight, good wherever the target is. The rest is good
from there, then. A target that stands still breaks from a place at any time, walls and bounces and all, so its
places are kept as found (still); where no target moves, one tick says what every tick would.

Placing is guidance and never evidence, as in shot_survey.py.
"""
import argparse
import collections
import json
import math
from pathlib import Path
import re
import time

import arena as A
import frame_beam as F
import intercept as I
import rng_steer as RS
import route as R
import shot_survey as SS
import sim as S

LOCAL = Path(__file__).resolve().parents[1] / 'local'
LAND = 80           # ticks a fighter placed over a floor is given to come to stand on it
LAG = 10            # ticks after touching down before a press is taken: F.free() counts a landing's first ones
STAND = 16          # ticks from placing just over a floor to a press made standing
HELD = 10           # ticks a direction is held before a press for the throws a fresh one does not give
RELEASE = 30        # ticks from a press within which the hand is empty, or it was no throw
FLIGHT = 240        # ticks a throw is followed for: a sword from the start of Luigi's course broke its third target at 214
APART = 2 * F.SHOT  # how far apart two places are for a break seen from both to be the flight's own
MOVES = tuple((drift, 0.0) for drift in (0.0, 1.0, -1.0))
BUTTONS = ('A', 'Z')


def standing(state):
    """On a floor and free to act: which F.free() has of a landing from the touch, LAG ticks too soon for a press."""
    return state is not None and not state['terminal'] and not state['ground_or_air'] and F.free(state)


def floor(arena, base, origin, field, tries=64):
    """((x, y), ticks): a place in the open that a fighter put there falls from to a floor and stands, the
    soonest found, and the ticks that takes."""
    neutral = origin.neutral()
    cells = [cell for cell in range(field.width * field.height) if not field.blocked[cell]]
    places = [field.centre(cell) for cell in cells[::max(1, len(cells) // tries)]]
    replies = arena.run([(b'N', base.slot, [R.Program((R.Step(R.Place(origin, x, y, 1, neutral), 1, 1), R.Step(neutral, 1, LAND, 'grounded'),
                                                       R.Step(neutral, LAG, LAG)), LAND + LAG + 2, False, False) for x, y in places])])[0]
    stood = [(state['tick'] - base.state['tick'], place) for (_, state, _, _), place in zip(replies, places) if standing(state)]
    R.require(stood, 'no floor to stand a fighter on')
    ticks, place = min(stood)
    return place, ticks


def ways_to_hold(arena, base, origin, spot, land):
    """{item: (ticks from the press to acting with it, special, outcome asked)}, the soonest way to each."""
    site, neutral, found = RS.site_of(origin), origin.neutral(), {}
    for special in SS.SPECIALS:
        for outcome in range((site.options if site is not None else 0) + 1):
            press = SS.pressed(origin, special)
            press = RS.steered(origin, press, site.id, outcome) if outcome else press
            (_, state, _, _), = arena.run([(b'N', base.slot, [R.Program((
                R.Step(R.Place(origin, *spot, 1, neutral), 1, 1), R.Step(neutral, land, land), R.Step(press, 1, 1), R.Step(neutral, 1, F.HORIZON, 'free')),
                land + F.HORIZON + 3, False, False)])])[0]
            if standing(state) and state['hand']:
                entry = (state['tick'] - base.state['tick'] - land - 1, special, outcome)
                found[state['hand']] = min(entry, found.get(state['hand'], entry))
    return found


def holding(arena, origin, spot, land, way, tick):
    """A state at `tick` with the item of `way` in hand: a Park."""
    ticks, special, outcome = way
    site, neutral, press = RS.site_of(origin), origin.neutral(), SS.pressed(origin, special)
    press = RS.steered(origin, press, site.id, outcome) if outcome else press
    before = tick - (1 + land + ticks)
    R.require(before > 0, f'an item is not in hand by tick {tick}')
    return arena.keep((neutral,) * before + (R.Place(origin, *spot, 1, neutral),) + (neutral,) * land + (press,) + (neutral,) * (ticks - 1))


def lead_in(origin, x, y, facing, drift, grounded, before, press, land=STAND):
    """The pads from a placing to a throw's press, and the ticks before the press: `land` of them to come to stand."""
    neutral, wait = origin.neutral(), land if grounded else 1
    pads = (R.Place(origin, x, y, facing, neutral, drift, 0.0),) + (neutral,) * (wait - 1) + (before,) * (HELD if before is not None else 0)
    return pads + (press,), len(pads)


def throws(arena, base, origin, spot, open_place, land):
    """{(grounded, facing): [(name, before, press, release, held)]}: each throw there is from standing and from the
    air: a press that empties the hand, the fewest ticks of holding first, one to each motion it comes out as.
    `land`: the ticks from being put at `spot` to standing, which is as high over its floor as the course has it. Pressed
    sooner, the throws a fresh stick gives on the ground are made in the air, and only the held ones are found."""
    neutral, found = origin.neutral(), {}
    for grounded in (True, False):
        x, y = spot if grounded else open_place
        for facing in (1, -1):
            asked = [(before, button, stick) for before in (None, True) for button in BUTTONS for stick in F.STICKS if before is None or stick != (0, 0)]
            built = []
            for before, button, stick in asked:
                pads, wait = lead_in(origin, x, y, facing, 0.0, grounded, origin.pad((), stick) if before else None, origin.pad((button,), stick), land)
                built.append((pads, wait))
            out = arena.run([(b'B', base.slot, [pads + (neutral,) * after for after in range(RELEASE)]) for pads, _ in built])
            kept = {}
            for (before, button, stick), (pads, wait), replies in zip(asked, built, out):
                states = [state for _, state in replies]
                if states[0] is None or bool(states[0]['ground_or_air']) == grounded:
                    continue
                release = next((after for after, state in enumerate(states) if state is not None and not state['hand']), None)
                if release is None:
                    continue
                name = (states[0]['motion_id'], states[release]['motion_id'])
                kept.setdefault(name, (f"{'held ' if before else ''}{button}{stick}", origin.pad((), stick) if before else None,
                                       origin.pad((button,), stick), release))
            found[grounded, facing] = list(kept.values())
    return found


def thrown(arena, base, origin, field, known, spot, grain, track):
    """[(x, y, grounded, facing, drift, name, (x, y) it was put at, {target: ticks from the press})] of every throw from every place
    of the grid that broke something. (x, y) is where the fighter was as it pressed. Once the item has left,
    the fighter is set down where it can stand: what the item breaks is no doing of the fighter's."""
    neutral, tick, before = origin.neutral(), base.state['tick'], base.state['broken_targets']
    down, asked = R.Place(origin, *spot, 1, neutral), []
    for cell in range(field.width * field.height):
        x, y = field.centre(cell)
        if field.blocked[cell] or not (x % grain < S.CELL and y % grain < S.CELL):
            continue
        for (grounded, facing), options in known.items():
            for drift, _ in MOVES[:1] if grounded else MOVES:
                asked += [(x, y, grounded, facing, drift, *option) for option in options]
    out = []
    for start in range(0, len(asked), SS.BATCH * 64):
        part = asked[start:start + SS.BATCH * 64]
        built = [lead_in(origin, x, y, facing, drift, grounded, hold, press) for x, y, grounded, facing, drift, _, hold, press, _ in part]
        programs = [R.Program(tuple(R.Step(pad, 1, 1) for pad in pads) + (R.Step(neutral, one[8] + 1, one[8] + 1), R.Step(down, 1, 1), R.Step(neutral, FLIGHT, FLIGHT)),
                              len(pads) + one[8] + FLIGHT + 2, False, True) for (pads, _), one in zip(built, part)]
        spans = range(0, len(part), SS.BATCH)
        pressed = [state for replies in arena.run([(b'B', base.slot, [pads[:-1] for pads, _ in built[at:at + SS.BATCH]]) for at in spans]) for _, state in replies]
        # (Down LAG ticks before the press as well, for a throw made standing: a landing's first ticks take none.)
        down_by = [state for replies in arena.run([(b'B', base.slot, [pads[:max(1, STAND - LAG)] for pads, _ in built[at:at + SS.BATCH]]) for at in spans]) for _, state in replies]
        flown = [marks for replies in arena.run([(b'N', base.slot, programs[at:at + SS.BATCH]) for at in spans]) for _, _, _, marks in replies]
        for one, (_, wait), state, early, marks in zip(part, built, pressed, down_by, flown):
            x, y, grounded, facing, drift, name = one[:6]
            # (Not from where a press would not have been this throw: a floor too far below to be standing yet, or one landed on.)
            if not marks or not (standing(state) and standing(early) if grounded else state is not None and state['ground_or_air'] and F.free(state)) or not state['hand']:
                continue
            breaks = {}
            for at, mask in marks:
                for slot in track[tick]:
                    if mask >> slot & 1 and not (before | state['broken_targets']) >> slot & 1:
                        breaks.setdefault(slot, at - (tick + wait))
            if breaks:
                out.append((*(round(value, 1) for value in state['position']), grounded, facing, drift, name, (x, y), breaks))
    return out


def still(entries, moved):
    """{target: [(x, y, ticks)]} of the same entries, for each target not in `moved`: the soonest break from each place."""
    soonest = {}
    for _, x, y, *_, breaks in entries:
        for slot, ticks in breaks.items():
            key = (slot, round(x / S.CELL), round(y / S.CELL))
            if slot not in moved and ticks < soonest.get(key, (0, 0, math.inf))[2]:
                soonest[key] = (x, y, ticks)
    kept = collections.defaultdict(list)
    for (slot, _, _), place in sorted(soonest.items()):
        kept[slot].append(place)
    return dict(kept)


def asks_a(name, cstick):
    """Whether a throw of a name is a press of A or Z: not one the C-stick makes as well, where it is let through: a strong one, one of the four ways."""
    made = re.fullmatch(r'(held )?\w\((-?\d+), (-?\d+)\)', name)
    return not (cstick and made) or bool(made[1]) or max(abs(int(made[2])), abs(int(made[3]))) < 57


def pressed(origin, name):
    """(the pad held first or None, the pad of the press) of a throw by its name."""
    held, button, x, y = re.fullmatch(r'(held )?(\w)\((-?\d+), (-?\d+)\)', name).groups()
    stick = (int(x), int(y))
    return origin.pad((), stick) if held else None, origin.pad((button,), stick)


def flights(root, origin, spot, land, way, tick, throws, last=FLIGHT):
    """For each of `throws` (standing, how: volleys), where the item is each tick from the press until it is gone: [[(ticks, x, y)]].
    The fighter is set aside once it is out of its hand, as thrown() has it."""
    ticks, special, outcome = way
    site, neutral, press = RS.site_of(origin), origin.neutral(), SS.pressed(origin, special)
    press = RS.steered(origin, press, site.id, outcome) if outcome else press
    lead = (neutral,) * (tick - (1 + land + ticks)) + (R.Place(origin, *spot, 1, neutral),) + (neutral,) * land + (press,) + (neutral,) * (ticks - 1)
    down, out = R.Place(origin, *spot, 1, neutral), []
    with root.keep(lead) as base:
        for standing_, (x, y, facing, drift, name) in throws:
            before, thrown_ = pressed(origin, name)
            pads, wait = lead_in(origin, x, y, facing, drift, standing_, before, thrown_)
            path, aside = [], False
            with base.keep(pads[:-1]) as walker:
                x0, y0 = walker.items() and walker.state['position']
                kind = walker.state['hand'] - 1
                held = min((item for item in walker.items() if item[0] == kind), key=lambda item: math.dist(item[2:4], (x0, y0)), default=None)
                state = walker.step((pads[-1],))
                for after in range(1, last + 1):
                    here = next((item for item in walker.items() if held is not None and item[1] == held[1]), None)
                    if here is None:
                        break
                    if not state['hand']:
                        path.append((after - 1, round(here[2], 1), round(here[3], 1)))
                    state = walker.step((down,) if not state['hand'] and not aside and after > 1 else (neutral,))
                    aside = aside or bool(path)
                    if state['terminal']:
                        break
            out.append(path)
    return out


def volleys(entries, moved):
    """[(x, y, standing, {target: ticks}, how)] of the same entries, for the targets not in `moved`: every set of targets one throw
    breaks from each place, by the throw that has the last of them soonest (throw_plan), and how it was made (flights)."""
    soonest = {}
    for _, x, y, grounded, facing, drift, name, put, breaks in entries:
        still = {slot: ticks for slot, ticks in breaks.items() if slot not in moved}
        key = (tuple(sorted(still)), round(x / S.CELL), round(y / S.CELL), grounded)
        if still and (key not in soonest or max(still.values()) < max(soonest[key][3].values())):
            soonest[key] = (x, y, grounded, still, (*put, facing, drift, name))
    return [soonest[key] for key in sorted(soonest)]


def split(entries, track):
    """(relative, timed) of [(tick of the press, x, y, ..., breaks)]: `relative` [(dx, dy, ticks)], the place less the
    target's at the break, where the same offset broke a target as many ticks on from places APART or more
    from each other or of another target; `timed` {target: [(tick of the break, x, y, ticks)]}, every other break."""
    seen = collections.defaultdict(list)
    for press, x, y, *_, breaks in entries:
        for slot, ticks in breaks.items():
            tx, ty = track[min(press + ticks, len(track) - 1)][slot]
            seen[round((x - tx) / S.CELL), round((y - ty) / S.CELL), ticks // 3].append((press, x, y, slot, ticks, x - tx, y - ty))
    relative, timed = {}, collections.defaultdict(list)
    for key, rows in seen.items():
        _, x0, y0, slot0, *_ = rows[0]
        if any(slot != slot0 or math.dist((x, y), (x0, y0)) >= APART for _, x, y, slot, *_ in rows):
            ticks, dx, dy = min((ticks, dx, dy) for *_, ticks, dx, dy in rows)
            if ticks < relative.get(key[:2], (math.inf,))[0]:
                relative[key[:2]] = (ticks, dx, dy)
        else:
            for press, x, y, slot, ticks, _, _ in rows:
                timed[slot].append((press + ticks, x, y, ticks))
    return sorted((round(dx, 1), round(dy, 1), ticks) for ticks, dx, dy in relative.values()), {slot: sorted(rows) for slot, rows in timed.items()}


def argument_parser():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--case', type=R.start_argument, required=True)
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=LOCAL / 'extracted/files')
    parser.add_argument('--vocabulary', type=Path, required=True, help="the fighter's vocabulary the throws are added to (made if absent)")
    parser.add_argument('--arena', type=int, default=24)
    parser.add_argument('--first', type=int, default=240, help='the first tick throws are made at')
    parser.add_argument('--last', type=int, default=400, help='and the last')
    parser.add_argument('--every', type=int, default=24, help='ticks between the ticks surveyed')
    parser.add_argument('--grain', type=float, default=2 * F.SHOT)
    parser.add_argument('--track-ticks', type=int, default=S.TRACK_TICKS)
    return parser


def main(argv=None):
    args = argument_parser().parse_args(argv)
    origin, started = R.open_start(args.case), time.time()
    with R.RouteSession((args.build_dir / 'scene-start-probe').resolve(), args.asset_root.resolve(), origin) as session, \
            S.World(session, ticks=args.track_ticks, calibrate=False) as world, A.Arena(session, args.arena, slots=16) as arena:
        track, entries = world.track, collections.defaultdict(list)
        moved = set(I.moving(track, args.first, args.last + FLIGHT))
        ticks = range(args.first, args.last + 1, args.every) if moved else (args.first,)
        with arena.keep((origin.neutral(),) * args.first) as base:
            field = world.guide.field_at(args.first)
            spot, land = floor(arena, base, origin, field)
            ways = ways_to_hold(arena, base, origin, spot, land)
        print(json.dumps({'stands': spot, 'land': land, 'items': ways}), flush=True)
        for hand, way in ways.items():
            known = None
            for tick in ticks:
                with holding(arena, origin, spot, land, way, tick) as base:
                    if base.state['hand'] != hand or not standing(base.state):
                        # (The course has its own say at some ticks: a flipper strikes the fighter off its pull.)
                        print(json.dumps({'item': hand, 'tick': tick, 'held': base.state['hand']}), flush=True)
                        continue
                    # (What stands still breaks from a place at any tick, so a finer grain is for the first alone: the rest are for the targets that move.)
                    if known is None:
                        known = throws(arena, base, origin, spot, field.open(SS.ROOM), land)
                        print(json.dumps({'item': hand, 'throws': {f"{'ground' if grounded else 'air'} {facing:+d}": [option[0] for option in options]
                                                                   for (grounded, facing), options in known.items()}}), flush=True)
                    found = thrown(arena, base, origin, world.guide.field_at(tick), known, spot,
                                   args.grain if tick == args.first else max(args.grain, 2 * F.SHOT), track)
                # The press is some ticks on from the state: kept as the tick it was made at.
                entries[hand] += [(tick + (STAND if row[2] else 1) + (HELD if row[5].startswith('held') else 0), *row) for row in found]
                print(json.dumps({'item': hand, 'tick': tick, 'places': len(found), 'most': max((len(row[-1]) for row in found), default=0),
                                  'seconds': round(time.time() - started, 1)}), flush=True)
    vocabulary = F.vocabulary_of(origin, args.vocabulary)
    vocabulary.throws[origin.id] = {'ways': ways, 'stands': (spot, land), 'tick': args.first, 'items': {
        hand: {**dict(zip(('relative', 'timed'), split(rows, track))), 'still': still(rows, moved), 'volleys': volleys(rows, moved)} for hand, rows in entries.items()}}
    vocabulary.save(args.vocabulary)
    print(json.dumps({'origin': origin.id, 'seconds': round(time.time() - started, 1), 'items': {
        hand: {'entries': len(entries[hand]), 'relative': len(kept['relative']), 'timed': sum(map(len, kept['timed'].values())),
               'still': {slot: len(places) for slot, places in kept['still'].items()},
               'breaks': dict(sorted(collections.Counter(len(row[-1]) for row in entries[hand]).items()))}
        for hand, kept in vocabulary.throws[origin.id]['items'].items()}}))


if __name__ == '__main__':
    main()
