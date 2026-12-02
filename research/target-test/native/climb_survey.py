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
ROOM = 70.0         # units under the highest open place the fighter is placed: room to rise into
FOLLOW = 150        # ticks a press is followed for
LEAST = 2 * S.CELL  # a rise of less is no climb worth the guide's knowing: a cell is what a move's first frames shift a fighter by
USES = 3            # uses of a move in one air that are asked about
JUMPS = 6           # jumps off a wall in a row that are asked about
STICKS = {'neutral': (0, 0), 'up': (0, 127), 'down': (0, -127), 'left': (-127, 0), 'right': (127, 0)}
WIDTH = 24          # states kept a tick of a move's search
WORKERS, SLOTS = 8, 2048


def presses(origin):
    """({(button, stick): the pad that begins a move}, the pads tried on each tick after it): the special
    and the shield with the stick each way to begin; then the stick each way, with the special's button
    and without. (A jump is counted on its own, and is not among them.)"""
    begins, after = {}, []
    for name, stick in STICKS.items():
        begins['B', name] = origin.pad(('B',), stick)
        begins['L', name] = origin.pad(('L',), stick, triggers=(S.TRIGGER, 0))
        after += [origin.pad((), stick), origin.pad(('B',), stick)]
    return begins, after


def open_place(field):
    cells = [field.centre(cell) for cell in range(field.width * field.height) if not field.blocked[cell]]
    x, y = max(cells, key=lambda place: (place[1], -abs(place[0])))
    return x, y - ROOM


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
    the motions it put the fighter in, 'way': how it was pressed for that ('tap', 'hold', 'mash', or
    'search' where no plain way did as well), 'carry': how far over where it began the fighter can next
    act, None where it cannot before it lands}] for the presses that rise at all.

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
            rises, motions, helpless, carry = [], frozenset(), False, None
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
            top, was_helpless, seen, carried = max(plain, key=lambda found: found[0])
            way = 'search'
            if top >= LEAST and (not rises or top >= rises[0]):
                rises, helpless, motions, carry = [round(top, 2)] + rises[1:], was_helpless, motions | seen, carried
                way = ('tap', 'hold', 'mash')[max(range(3), key=lambda index: (plain[index][0], -index))]
            if rises:
                found.append({'press': [button, stick], 'rise': rises[0], 'helpless': helpless, 'again': rises[1:],
                              'motions': sorted(motions), 'way': way, 'carry': None if carry is None else round(carry, 2)})
        base.close()
    return sorted(found, key=lambda entry: -entry['rise'])


def patterned(world, x0, y0, press, follow):
    """(the most the fighter rises, whether it is left helpless, the motions on the way, how far over where
    it began it can next act, or None) with `press` and then `follow`'s two pads on alternate ticks, until
    it can act, lands or falls helpless."""
    origin, top, helpless, motions = world.origin, 0.0, False, set()
    with world.root.keep() as walker:
        for _ in range(130):
            walker.step((origin.neutral(),))
        state = walker.step((R.Place(origin, x0, y0, 1, press),))
        began = state['motion_id']
        for tick in range(FOLLOW):
            top, helpless = max(top, state['position'][1] - y0), helpless or state['motion_id'] in F.HELPLESS
            if state['motion_id'] not in F.FREE:
                motions.add(state['motion_id'])
            if state['terminal'] or not state['ground_or_air'] or (tick > 2 and F.free(state)) or (helpless and state['velocity'][1] < 0.0):
                break
            state = walker.step((follow[tick % 2],))
        carry = state['position'][1] - y0 if F.free(state) and state['ground_or_air'] and not state['terminal'] and not helpless else None
    return top, helpless, frozenset(motions), carry


def walls(world, attributes):
    """The rise of each jump off a wall in a row, most first: [] where the fighter has none or no wall
    has room beside it. After each the fighter is placed back beside the wall as it was, falling into
    it, with the jumps it has made off walls still counted against it."""
    origin, field = world.origin, world.guide.field_at(130)
    if not attributes.wall_jump_dy:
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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--case', type=Path, required=True)
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=LOCAL / 'extracted/files')
    args = parser.parse_args(argv)
    origin = R.Origin(args.case)
    with R.RouteSession((args.build_dir / 'scene-start-probe').resolve(), args.asset_root.resolve(), origin) as session:
        with S.World(session, calibrate=False) as world:
            attributes = S.Attributes.load_or_calibrate(world)
            print(json.dumps({'moves': moves(world), 'walls': walls(world, attributes)}, indent=1))


if __name__ == '__main__':
    main()
