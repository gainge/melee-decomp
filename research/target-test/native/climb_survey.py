#!/usr/bin/env python3
"""What a fighter can climb with, beyond its jumps: every move that carries it higher than where it began.

A guide that knows only a fighter's jumps and one special has no way up where the way is another move's:
a special that rises when its button is pressed again and again, an air dodge thrown upward, a jump off
a wall and the one after it. Which moves those are is the fighter's own, and some fighters' up special
climbs nothing. So the moves are asked of the engine and none is named here: the fighter is put in the
open air (controller_raw.c's placing row, guidance and never evidence) and each press is tried with the
stick each way; the ticks after it are searched for what is pressed during the move, since for some
moves that is where the height is. A move is kept if the fighter is at any time higher than where it
was placed, and is known by how much, by whether it leaves the fighter helpless, and by what a second
use in the same air adds.

Jumps off a wall are followed one after another at the nearest wall there is room to place the fighter
beside: each is lower than the last, and the series is kept until one adds less than a cell.
"""
import argparse
import json
from pathlib import Path

import arena as A
import frame_beam as F
import route as R
import sim as S
import techniques as T

LOCAL = Path(__file__).resolve().parents[1] / 'local'
ROOM = 70.0         # units clear over the place the fighter is put: room to rise into
FOLLOW = 150        # ticks a press is followed for
LEAST = 2 * S.CELL  # a rise of less is no climb worth the guide's knowing: a cell is what a move's first frames shift a fighter by
USES = 3            # uses of a move in one air that are asked about
JUMPS = 6           # jumps off a wall in a row that are asked about
STICKS = {'neutral': (0, 0), 'up': (0, 127), 'down': (0, -127), 'left': (-127, 0), 'right': (127, 0)}
DIAGONALS = ((90, 90), (-90, 90), (90, -90), (-90, -90))
STEERS = tuple(STICKS[name] for name in ('up', 'down', 'left', 'right')) + DIAGONALS
CHANGES = (6, 12, 18, 24, 30)   # ticks into a move the stick is turned at
REACH = 45          # units from a wall a move is begun at, at the most, in looking for a jump off it
WIDTH = 24          # states kept a tick of a move's search
WORKERS, SLOTS = 8, 2048


def presses(origin):
    """({(button, stick): the pad that begins a move}, the pads tried on each tick after it): the special
    and the shield with the stick each way to begin; then the stick each way and each diagonal, with the
    special's button and without. (A jump is counted on its own, and is not among them.)"""
    begins, after = {}, []
    for name, stick in STICKS.items():
        begins['B', name] = origin.pad(('B',), stick)
        begins['L', name] = origin.pad(('L',), stick, triggers=(S.TRIGGER, 0))
        after += [origin.pad((), stick), origin.pad(('B',), stick)]
    # A move steered again inside itself may take only a direction other than its first (a second dash).
    for stick in DIAGONALS:
        after += [origin.pad((), stick), origin.pad(('B',), stick)]
    return begins, after


def open_place(field):
    return field.open(ROOM)


def risen(arena, root, after, gravity):
    """(the most the fighter rises over where `root` has it, whether that leaves it helpless, the motions
    on the way, the state it can next act in or None): the best of every way of pressing `after` on
    each tick until the move `root` began is over.

    What a move climbs is often what is pressed during it: a special that rises only while its button
    is pressed again and again, one that is steered. So the ticks after the press are searched, a beam
    of WIDTH kept by how high each state is and is still going, and nothing is said here of how any
    move is worked."""
    y0 = root.state['position'][1]
    frontier, best, ended = [(root, 0.0, frozenset(), False)], (0.0, False, frozenset(), None), None
    for tick in range(FOLLOW):
        replies = arena.run([(b'K', park.slot, [(pad,) for pad in after]) for park, *_ in frontier])
        cells = {}
        for (park, top, motions, helpless), found in zip(frontier, replies):
            for index, (_, child) in enumerate(found):
                if child is None:
                    continue
                state = child.state
                plain = found[index - 1][1] if index % 2 else None
                if plain is not None and plain.state['motion_id'] != state['motion_id']:
                    # The button began another move (the stick alone went on as it was): that move's
                    # climb is its own, and this one's is over where it stood.
                    if top > best[0]:
                        best = (top, helpless, motions, best[3] if best[3] is ended else None)
                    child.close()
                    continue
                motion, (_, y), (_, vy) = state['motion_id'], state['position'], state['velocity']
                top, helpless = max(top, y - y0), helpless or motion in F.HELPLESS
                over = state['terminal'] or not state['ground_or_air'] or F.free(state) or (helpless and vy < 0.0)
                if over:
                    acts = child if F.free(state) and state['ground_or_air'] and not state['terminal'] else None
                    if top > best[0] or (top == best[0] and acts is not None and best[3] is None):
                        if ended is not None:
                            ended.close()
                        best, ended = (top, helpless, motions, acts), acts
                        if acts is not None:
                            continue
                    child.close()
                    continue
                if motion not in F.FREE:
                    motions = motions | {motion}
                # How high it is and is still going: what it has, and what its speed upward still carries it.
                score = max(top, y - y0 + (vy * vy / (2.0 * gravity) if vy > 0.0 else 0.0))
                key = (motion, int(state['anim_frame']), round(y), round(vy * 4))
                if key not in cells or score > cells[key][0]:
                    if key in cells:
                        cells[key][1].close()
                    cells[key] = (score, child, top, motions, helpless)
                else:
                    child.close()
        for park, *_ in frontier:
            if park is not root:
                park.close()
        kept = sorted(cells.values(), key=lambda cell: -cell[0])
        for _, child, *_ in kept[WIDTH:]:
            child.close()
        frontier = [(child, top, motions, helpless) for _, child, top, motions, helpless in kept[:WIDTH]]
        if not frontier:
            break
    for park, *_ in frontier:
        if park is not root:
            park.close()
    return best


def moves(world):
    """[{'press': [button, stick], 'rise': the most it rose over where it was placed, 'helpless': whether it
    could not act when the move was over, 'again': what each further use in the same air rose, 'motions':
    the motions it put the fighter in, 'way': how it was pressed for that ('tap', 'hold', 'mash', 'steer'
    with the sticks and the tick of the change in 'steer', or 'search' where no plain way did as well), 'carry': how far over where it began the fighter can next
    act, None where it cannot before it lands, 'ticks': how long the move holds it (until it can act, or
    until its top for one it cannot act out of), 'lag': for a move that leaves it helpless, the ticks it
    is held after it lands}] for the presses that rise at all.

    A move's rise is where it can land the fighter, and its carry what it adds to a climb that goes on:
    Mario's down special, its button pressed again and again, rises 53 units and lets him act 18 over
    where he began, having fallen for half a second inside it."""
    origin, field = world.origin, world.guide.field_at(130)
    x0, y0 = open_place(field)
    begins, after = presses(origin)
    neutral, found = origin.neutral(), []
    with A.Arena(world.session, WORKERS, slots=SLOTS) as arena:
        ((_, base),), = arena.run([(b'K', A.ORIGIN, [(neutral,) * 130])])
        # What a fall adds to its speed each tick, for what a rise still carries a fighter.
        fall = arena.run([(b'B', base.slot, [(R.Place(origin, x0, y0, 1, neutral),) + (neutral,) * wait for wait in (3, 4)])])[0]
        gravity = max(0.01, fall[0][1]['velocity'][1] - fall[1][1]['velocity'][1])
        for (button, stick), press in begins.items():
            ((_, root),), = arena.run([(b'K', base.slot, [(R.Place(origin, x0, y0, 1, press),)])])
            if root is None:
                continue        # the native has no such move (Zelda's and Sheik's transformation is a trap)
            rises, motions, helpless, carry, ticks = [], frozenset(), False, None, FOLLOW
            for use in range(USES):
                top, helpless, seen, acts = risen(arena, root, after, gravity)
                if not use and acts is not None and not helpless:
                    carry = acts.state['position'][1] - y0
                root.close()
                if top < LEAST:
                    if acts is not None:
                        acts.close()
                    break
                rises.append(round(top, 2))
                motions |= seen
                if acts is None or helpless:
                    if acts is not None:
                        acts.close()
                    break
                ((_, root),), = arena.run([(b'K', acts.slot, [(press,)])])
                acts.close()
                if root is None:
                    break
            # And pressed as a hand would without thinking: once, held, and again on alternate ticks. A beam
            # keeps a state by where it is and is going, and a rise that comes of thirty presses in a row
            # shows in none of the first few.
            plain = [patterned(world, x0, y0, press, follow) for follow in (
                (neutral, neutral), (press, press), (origin.pad((), STICKS[stick]), press))]
            top, was_helpless, seen, carried, took = max(plain, key=lambda found: found[0])
            way, ticks = 'search', took
            if top >= LEAST and (not rises or top >= rises[0]):
                rises, helpless, motions, carry, ticks = [round(top, 2)] + rises[1:], was_helpless, motions | seen, carried, took
                way = ('tap', 'hold', 'mash')[max(range(3), key=lambda index: (plain[index][0], -index))]
            ((_, root),), = arena.run([(b'K', base.slot, [(R.Place(origin, x0, y0, 1, press),)])])
            *turned, steer = steered(arena, root, origin, y0)
            root.close()
            if turned[0] >= LEAST and (not rises or turned[0] > rises[0] + LEAST):
                rises, way = [round(turned[0], 2)] + rises[1:], 'steer'
                helpless, motions, carry, ticks = turned[1], motions | turned[2], turned[3], turned[4]
            else:
                steer = None
            if rises:
                lag = landing(world, press) if helpless else None
                found.append({'press': [button, stick], 'rise': rises[0], 'helpless': helpless, 'again': rises[1:], 'lag': lag,
                              'motions': sorted(motions), 'way': way, 'carry': None if carry is None else round(carry, 2), 'ticks': ticks, 'steer': steer})
        base.close()
    return sorted(found, key=lambda entry: -entry['rise'])


def landing(world, press):
    """The ticks a move that leaves the fighter helpless holds it after it lands, until it can act: None
    where it does not come down on the floor it began over. Begun a little over the floor the course
    starts the fighter on."""
    origin = world.origin
    with world.root.keep() as walker:
        for _ in range(130):
            state = walker.step((origin.neutral(),))
        x, y = state['position']
        state = walker.step((R.Place(origin, x, y + 2.0, 1, press),))
        landed = None
        for tick in range(2 * FOLLOW):
            if state['terminal']:
                return None
            if landed is None and not state['ground_or_air'] and tick > 2:
                landed = tick
            if landed is not None and F.free(state):
                return tick - landed
            state = walker.step((origin.neutral(),))
    return None


def patterned(world, x0, y0, press, follow):
    """(the most the fighter rises, whether it is left helpless, the motions on the way, how far over where
    it began it can next act, or None) with `press` and then `follow`'s two pads on alternate ticks, until
    it can act, lands or falls helpless."""
    origin, top, helpless, motions, peaked = world.origin, 0.0, False, set(), 0
    with world.root.keep() as walker:
        for _ in range(130):
            walker.step((origin.neutral(),))
        state = walker.step((R.Place(origin, x0, y0, 1, press),))
        began = state['motion_id']
        for tick in range(FOLLOW):
            if state['position'][1] - y0 > top:
                top, peaked = state['position'][1] - y0, tick
            helpless = helpless or state['motion_id'] in F.HELPLESS
            if state['motion_id'] not in F.FREE:
                motions.add(state['motion_id'])
            if state['terminal'] or not state['ground_or_air'] or (tick > 2 and F.free(state)) or (helpless and state['velocity'][1] < 0.0):
                break
            state = walker.step((follow[tick % 2],))
        carry = state['position'][1] - y0 if F.free(state) and state['ground_or_air'] and not state['terminal'] and not helpless else None
    # (How long it holds the fighter: until it can act, or for a move it cannot act out of, until its top.)
    return top, helpless, frozenset(motions), carry, tick if carry is not None else peaked


def steered(arena, root, origin, y0):
    """(the most the fighter rises, whether it is left helpless, the motions on the way, how far over where
    it began it can next act or None, the ticks it is held, [first stick, second stick, the tick of the
    change]) of the best way of holding the stick one way and then another through the move `root` began.

    A move steered twice (a dash, and a second in another direction) reads the stick into the fighter
    and acts on it ticks later: nothing a state shows tells a tick's stick from another's, so a search
    that keeps one state of a kind (risen) keeps the first and never sees the second dash."""
    ways = [(first, second, change) for first in STEERS for second in STEERS if first != second for change in CHANGES]
    lanes = [[root, 0.0, False, frozenset(), 0, None] for _ in ways]
    done = [None] * len(ways)
    for tick in range(FOLLOW):
        live = [index for index in range(len(ways)) if done[index] is None]
        if not live:
            break
        replies = arena.run([(b'K', lanes[index][0].slot, [(origin.pad((), ways[index][0] if tick < ways[index][2] else ways[index][1]),)])
                             for index in live])
        for index, ((_, child),) in zip(live, replies):
            park, top, helpless, motions, peaked, _ = lanes[index]
            if park is not root:
                park.close()
            if child is None:
                done[index] = (top, helpless, motions, None, peaked)
                continue
            state = child.state
            if state['position'][1] - y0 > top:
                top, peaked = state['position'][1] - y0, tick + 1
            helpless = helpless or state['motion_id'] in F.HELPLESS
            if state['motion_id'] not in F.FREE:
                motions = motions | {state['motion_id']}
            acts = F.free(state) and state['ground_or_air'] and not state['terminal']
            if state['terminal'] or not state['ground_or_air'] or acts or (helpless and state['velocity'][1] < 0.0):
                carry = state['position'][1] - y0 if acts and not helpless else None
                done[index] = (top, helpless, motions, carry, tick + 1 if carry is not None else peaked)
                child.close()
                continue
            lanes[index] = [child, top, helpless, motions, peaked, None]
    for index, lane in enumerate(lanes):
        if done[index] is None:
            if lane[0] is not root:
                lane[0].close()
            done[index] = tuple(lane[1:5][:3]) + (None, lane[4])
    best = max(range(len(ways)), key=lambda index: (done[index][0], -index))
    return done[best] + ([list(ways[best][0]), list(ways[best][1]), ways[best][2]],)


def jumps_off_walls(world):
    """Whether the fighter can jump off a wall at all: the engine's word, and not whether a wall stands
    near where the course begins."""
    with world.root.keep() as walker:
        return bool(walker.step((world.origin.neutral(),))['can_wall_jump'])


def walls(world, attributes):
    """The rise of each jump off a wall in a row, most first: [] where the fighter has none or no wall
    has room beside it. After each the fighter is placed back beside the wall as it was, falling into
    it, with the jumps it has made off walls still counted against it."""
    origin, field = world.origin, world.guide.field_at(130)
    if not jumps_off_walls(world):
        return []
    # An open cell with a wall some cells tall to its right, and open air about it.
    width, height, blocked = field.width, field.height, field.blocked
    spots = []
    for cell in range(width * height):
        i, j = cell % width, cell // width
        if 4 <= i < width - 1 and 6 <= j < height - 12 and not blocked[cell] and all(
                blocked[(j + dj) * width + i + 1] for dj in range(-2, 3)) and not any(
                blocked[(j + dj) * width + i - di] for dj in range(-5, 12) for di in range(0, 4)):
            spots.append(field.centre(cell))
    if not spots:
        return []
    x, y = max(spots, key=lambda place: place[1])
    toward, away, rises = origin.pad((), T.STICKS['right']), origin.pad((), T.STICKS['left']), []
    with world.root.keep() as walker:
        for _ in range(130):
            walker.step((origin.neutral(),))
        for _ in range(JUMPS):
            state = walker.step((R.Place(origin, x - 1.0, y, 1, toward, drift=1.0),))
            for _ in range(20):
                if state['wall']:
                    break
                state = walker.step((toward,))
            if not state['wall']:
                break
            base, top, jumped = state['position'][1], 0.0, False
            state = walker.step((away,))
            for _ in range(60):
                jumped = jumped or state['motion_id'] == 203
                top = max(top, state['position'][1] - base)
                if state['terminal'] or not state['ground_or_air'] or (jumped and state['velocity'][1] < 0):
                    break
                state = walker.step((origin.neutral(),))
            if not jumped or top < LEAST:
                break
            rises.append(round(top, 2))
    return rises


def tall_wall(field, cells=10):
    """((x, y), side) of an open cell with a wall `cells` tall to that side of it and open air about it:
    the lowest such, or None. `side` is 1 for a wall to the right."""
    width, height, blocked = field.width, field.height, field.blocked
    for cell in range(width * height):
        i, j = cell % width, cell // width
        for side in (1, -1):
            if 12 <= i < width - 12 and 3 <= j < height - cells - 1 and not blocked[cell] and all(
                    blocked[(j + dj) * width + i + side] for dj in range(-1, cells)) and not any(
                    blocked[(j + dj) * width + i - side * di] for dj in range(-2, cells) for di in range(0, 12)):
                return field.centre(cell), side
    return None


def launches(world, moves, attributes):
    """[{'press': [button, stick], 'during': the stick held after it ('toward', 'up' or 'neutral'),
    'distance': [the least and the most the fighter can be from the wall as it presses], 'contact': how far
    over the press it comes to the wall, 'rise': the most it then rises over the press, 'ticks': from the
    press to that}]: the ways a move that climbs ends in a jump off a wall it began away from, or against.

    Some jumps off a wall are made only out of a move begun at one distance from the wall: Mario's
    special, steered flat, lets him jump off a wall he comes to as it begins to fall, which he does from
    a quarter-unit of places and no other. Nothing leads a search to stand there, so the places are
    looked for here, with each move that climbs, each way of steering it, and the stick thrown from the
    wall on each tick after the fighter comes to it. A distance of nothing is the move begun against the
    wall."""
    origin, field = world.origin, world.guide.field_at(130)
    # (The tallest face of wall the course has room beside: a move is followed against it past its top.)
    found = next((spot for spot in (tall_wall(field, cells) for cells in (14, 12, 10, 8, 7)) if spot is not None), None)
    if found is None or not jumps_off_walls(world):
        return []
    (wx, wy), side = found
    neutral = origin.neutral()
    toward, away = origin.pad((), (127 * side, 0)), origin.pad((), (-127 * side, 0))
    during = {'toward': toward, 'up': origin.pad((), (0, 127)), 'neutral': neutral}
    out = []

    def run(press, held, distance, flick):
        """(the tick it first touches the wall, whether it jumped off it, its rise, the tick of its top,
        how far over the press it touched, the tick it began to fall)."""
        with world.root.keep() as walker:
            for _ in range(130):
                walker.step((neutral,))
            if distance:
                state = walker.step((R.Place(origin, wx - side * distance, wy, side, press),))
            else:
                state = walker.step((R.Place(origin, wx - side * 1.0, wy, side, toward, drift=float(side)),))
                for _ in range(12):
                    if state['wall'] or state['terminal']:
                        break
                    state = walker.step((toward,))
                if not state['terminal']:
                    state = walker.step((press,))
            if state['terminal']:
                # (Placed where the run ends: over a target that was the last, or past the course's edge.)
                return None, False, 0.0, 0, 0.0, None
            y0, touched, contact, jumped, top, at, falls = state['position'][1], None, 0.0, False, 0.0, 0, None
            rose = False
            for tick in range(1, FOLLOW):
                pad = held if flick is None or tick < flick else away if tick < flick + 2 else neutral
                state = walker.step((pad,))
                if state['wall'] and touched is None:
                    touched, contact = tick, state['position'][1] - y0
                rose = rose or state['velocity'][1] > 0.0
                if falls is None and rose and state['velocity'][1] < 0.0:
                    falls = tick
                jumped = jumped or state['motion_id'] == 203
                if state['position'][1] - y0 > top:
                    top, at = state['position'][1] - y0, tick
                if state['terminal'] or not state['ground_or_air'] or (jumped and state['velocity'][1] < 0.0) or (
                        flick is None and falls is not None and tick > falls + 2):
                    break
        return touched, jumped, top, at, contact, falls

    for move in moves:
        button, stick = move['press'][:2]
        press = origin.pad((button,), STICKS[stick], triggers=(S.TRIGGER, 0) if button == 'L' else (0, 0))
        for name, held in during.items():
            good = []
            for quarter in range(0, 4 * REACH + 1):
                distance = quarter / 4.0
                touched, *_, falls = run(press, held, distance, None)
                if touched is None or falls is None:
                    continue
                # From as the fighter begins to fall, against the wall: such a jump is made out of a move's
                # ending, however long before it the fighter came to the wall.
                for flick in range(max(touched, falls - 3), max(touched, falls) + 12):
                    _, jumped, top, at, contact, _ = run(press, held, distance, flick)
                    if jumped:
                        good.append((distance, top, at, contact))
                        break
            # The distances that work, in runs with no gap: each run is one way of making the jump.
            runs = []
            for entry in good:
                if runs and entry[0] - runs[-1][-1][0] <= 0.25:
                    runs[-1].append(entry)
                else:
                    runs.append([entry])
            for entries in runs:
                best = max(entries, key=lambda entry: entry[1])
                if best[1] > move['rise'] + LEAST:
                    out.append({'press': [button, stick], 'during': name, 'distance': [entries[0][0], entries[-1][0]],
                                'contact': round(best[3], 2), 'rise': round(best[1], 2), 'ticks': best[2]})
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--case', type=R.start_argument, required=True)
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=LOCAL / 'extracted/files')
    args = parser.parse_args(argv)
    origin = R.open_start(args.case)
    with R.RouteSession((args.build_dir / 'scene-start-probe').resolve(), args.asset_root.resolve(), origin) as session:
        with S.World(session, calibrate=False) as world:
            attributes = S.Attributes.load_or_calibrate(world)
            found = moves(world)
            print(json.dumps({'moves': found, 'walls': walls(world, attributes), 'launches': launches(world, found, attributes)}, indent=1))


if __name__ == '__main__':
    main()
