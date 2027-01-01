#!/usr/bin/env python3
"""The soonest ways through a course for a fighter that throws items, reckoned from what its throws were found to break.

The order model (frame_orders.Costs) adds up pairs of targets, each a place to go to and to go on from. A throw is neither:
it takes the fighter a pull and a moment, it can break several targets, and they fall behind the fighter as it goes on. On
Samus's course over a thousand places throw a Beam Sword that takes the three targets of the right side, and no sum of pairs
says so; Peach's first loop there spent some eighteen hours on orders that took them one at a time.

Here the whole course is reckoned at once. From where the fighter is, a target is gone to, or an item come by on a floor on the
way and thrown from a place the throw survey found (throw_survey's `volleys`), alone or with others; the soonest way to every
set of targets broken is kept, by where it leaves the fighter. A way ends when the fighter and the last item in flight both have.

An item thrown may be taken back and thrown again, without a pull: where it goes is asked of the engine (throw_survey.flights), and it is met
where the fighter can be there as soon as it is. What it would have broken after that it does not.

Distances are the guide's plain ones at one pace, and nothing of the fighter's climb or momentum is in them: a plan is an
order worth searching and where its throws are made from (frame_beam --throw-plan), never evidence and never inputs.
"""
import argparse
import collections
import heapq
import json
import math
from pathlib import Path
import pickle

import geometry as G

LOCAL = Path(__file__).resolve().parents[1] / 'local'
PACE = 1.3          # units a tick: the walking legs of Peach's 673 on Samus's course come out within a tenth of what they took
STANDING = 23       # ticks from a throw made standing to acting again, and
DRIFTING = 10       # of one made in the air, which drifts on through it
STRIKE = 6          # ticks a target gone to takes, once in reach
FALL = 0.6          # of a unit across, a unit down
ABOUT = 24.0        # units about a planned throw's place whose like throws are the plan's as well
REACH = 8.0         # units off an item, to a side or under it, that it is taken from (sixteen catches of the first routes: within 11 aside, 13 under)
CAUGHT = 6          # ticks from taking an item back to throwing it on
BOOST = 3           # ticks at most from an air dodge to the throw that ends it, which moves the fighter a cell any way, up with its jumps spent too
LET_GO = 3          # ticks of dropping one to pull another
USES = 4            # throws of one item: the game destroys it as it lands from the fourth
ELSEWHERE = 16.0    # units an item has gone from where it could be met for the next place to be another
MEETINGS = 6        # places at most a throw's item is met at
BEHIND = 10.0       # ticks a throw may be behind the soonest of another item for the same targets and still be one to plan with
WIDE = 600          # ways gone on from at most to each set of targets broken
SHARE = 0.1         # how far past the soonest plan without a catch one with them may come, as a share of it
KEPT = 3            # ways kept to each set of targets and place: soonest for the fighter, or for what it has in the air
LONGEST = 1200      # ticks past which no way is followed


def climbed(field, seeds, pace, lift, left):
    """flood() forward for a fighter whose climb runs out: no higher than `lift` over the last floor it stood on, `left` over where it
    begins. A cell is gone on from again when it is come to later with more climb left."""
    width, height, blocked, floors = field.width, field.height, field.blocked, field.stands()
    rows = [field.centre(row * width)[1] for row in range(height)]
    ticks, most = [math.inf] * (width * height), [-math.inf] * (width * height)
    queue = [(at, cell, rows[cell // width] + left) for cell, at in seeds if cell is not None]
    heapq.heapify(queue)
    steps = [(di, dj, G.CELL * math.hypot(di, dj * (G.UPWARD if dj > 0 else FALL if dj < 0 else 1.0)) / pace) for di in (-1, 0, 1) for dj in (-1, 0, 1) if di or dj]
    while queue:
        at, cell, top = heapq.heappop(queue)
        i, j = cell % width, cell // width
        if floors[cell]:
            top = max(top, rows[j] + lift)
        if top <= most[cell]:
            continue
        most[cell] = top
        ticks[cell] = min(ticks[cell], at)
        for di, dj, took in steps:
            a, b = i + di, j + dj
            if not (0 <= a < width and 0 <= b < height) or rows[b] > top:
                continue
            other = b * width + a
            if blocked[other] or (di and dj and (blocked[j * width + a] or blocked[b * width + i])) or top <= most[other]:
                continue
            heapq.heappush(queue, (at + took, other, top))
    return ticks


def flood(field, seeds, pace, forward):
    """Ticks for each cell from `seeds` ((cell, ticks)) to it, or with `forward` false from it to the nearest of them: a climb
    is dear the way it is climbed."""
    width, height, blocked = field.width, field.height, field.blocked
    ticks, queue = [math.inf] * (width * height), []
    for cell, at in seeds:
        if cell is not None and at < ticks[cell]:
            ticks[cell] = at
            queue.append((at, cell))
    heapq.heapify(queue)
    while queue:
        at, cell = heapq.heappop(queue)
        if at > ticks[cell]:
            continue
        i, j = cell % width, cell // width
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                a, b = i + di, j + dj
                if not (di or dj) or not (0 <= a < width and 0 <= b < height):
                    continue
                other = b * width + a
                if blocked[other] or (di and dj and (blocked[j * width + a] or blocked[b * width + i])):
                    continue
                rise = dj if forward else -dj
                on = at + G.CELL * math.hypot(di, dj * (G.UPWARD if rise > 0 else FALL if rise < 0 else 1.0)) / pace
                if on < ticks[other]:
                    ticks[other] = on
                    heapq.heappush(queue, (on, other))
    return ticks


def catches(path, going, held, after, field):
    """[(ticks from the throw, cell)] where a fighter that goes on at `held` can take the item back once its last target is down
    (`after`), by where the item is (`path`: [(ticks, x, y)]): the first it can be there for, and each time the item is elsewhere."""
    found = []
    for ticks, x, y in path:
        if ticks < max(after, held):
            continue
        if found and math.dist((x, y), found[-1][2]) < ELSEWHERE:
            continue
        near = [(going[cell], cell) for cell in {field.open_cell(x + across, y - under) for across in (-REACH, 0.0, REACH) for under in (0.0, REACH)} if cell is not None]
        soonest = min(near, default=(math.inf, None))
        if held + soonest[0] <= ticks:
            found.append((ticks, soonest[1], (x, y)))
            if len(found) == MEETINGS:
                break
    return [(ticks, cell) for ticks, cell, _ in found]


def plans(field, targets, volleys, dear, place, moved, count, pace=PACE, paths=None, lift=math.inf, special=0.0):
    """The `count` soonest orders by a way each: [{'ticks', 'order', 'breaks', 'throws': [{'item', 'targets', 'at', 'caught', 'places'}]}],
    `caught` where the item was taken back from its throw before, None for one pulled.
    `targets`: {slot: (x, y)}, which stand still; `volleys`: {item: [(x, y, standing, {slot: ticks}, how)]}; `dear`: the ticks of
    coming by each item; the fighter at `place`, free from the tick `moved`; `paths`: a function from [(item, standing, how)] to where
    each such throw's item goes ([(ticks, x, y)]), without which none is caught; `lift`: how far the fighter's jumps take it over the floor
    it last stood on, and `special` how much further its special does, to a target and no throw, since it is helpless after.

    A fighter's climb runs out. Reckoned only as slow, the soonest way on Samus's course had Peach catch a sword 54 units over the start with her
    jumps spent, as she can, and throw it from 72, where no floor under her would let her come."""
    # (First without: a way that cannot come near that is let go as it is met. Catches make ways to be followed by the thousand.)
    bar = plans(field, targets, volleys, dear, place, moved, 1, pace, lift=lift, special=special)[0]['ticks'] * (1 + SHARE) if paths is not None else LONGEST
    slots = sorted(targets)
    bit, full = {slot: 1 << index for index, slot in enumerate(slots)}, (1 << len(slots)) - 1
    struck = {slot: field.struck([targets[slot]]) for slot in slots}
    floors = [cell for cell, stands in enumerate(field.stands()) if stands]
    pull, spread = min(dear.values()), {}

    def ways(cell, spent=False):
        """From a cell, or a target's own: the ticks to everywhere, the same by a floor and the coming by an item there, and to each
        target. `spent`: with its jumps gone, so no higher but by way of a floor."""
        if (cell, spent) not in spread:
            seeds = [(one, 0.0) for one in (struck[cell[0]] if isinstance(cell, tuple) else [cell])]
            # (Half its jumps where it has struck a target, which it may have been standing for or spent them on.)
            left = G.CELL if spent else lift / 2 if isinstance(cell, tuple) else lift
            if math.isfinite(lift):
                going = climbed(field, seeds, pace, lift, left)
                further = climbed(field, seeds, pace, lift + special, left + special) if special else going
                armed = climbed(field, [(one, going[one] + pull) for one in floors if math.isfinite(going[one])], pace, lift, lift)
            else:
                going = further = flood(field, seeds, pace, True)
                armed = flood(field, [(one, going[one] + pull) for one in floors], pace, True)
            spread[cell, spent] = going, armed, {slot: min(further[one] for one in struck[slot]) for slot in slots}
        return spread[cell, spent]

    def thrown_from(ticks, cell, standing):
        """The ticks to throwing from a cell: in the air from any beside it as well, by an air dodge the throw cuts short. Peach lets go of a
        sword 7.6 units higher so than her jumps take her."""
        if standing:
            return ticks[cell]
        i, j = cell % field.width, cell // field.width
        beside = (ticks[(j + up) * field.width + i + across] for across in (-1, 0, 1) for up in (-1, 0, 1)
                  if (across or up) and 0 <= i + across < field.width and 0 <= j + up < field.height)
        return min(ticks[cell], BOOST + min(beside, default=math.inf))

    # Each set of targets one throw breaks, by the cell it is thrown from: the throw of the shortest longest flight.
    thrown = collections.defaultdict(dict)
    for item, rows in volleys.items():
        for x, y, standing, breaks, how in rows:
            breaks = {slot: ticks for slot, ticks in breaks.items() if slot in bit}
            cell = field.open_cell(x, y)
            if cell is None or not breaks:
                continue
            one = (max(breaks.values()), STANDING if standing else DRIFTING, item, breaks, standing, how)
            known = thrown[tuple(sorted(breaks)), item].get(cell)
            if known is None or one[:2] < known[:2]:
                thrown[tuple(sorted(breaks)), item][cell] = one
    origin, standing_on = field.open_cell(*place), set(floors)
    begun = {None: ways(origin), **{slot: ways((slot,)) for slot in slots}}
    toward = {slot: flood(field, [(cell, 0.0) for cell in struck[slot]], pace, False) for slot in slots}
    # Of the places a set is thrown from, those best between some target (or the start) and some other, by an item pulled on the way
    # and by one already in hand.
    chosen = {}
    soonest = {}
    for (key, item), places in thrown.items():
        for before in begun:
            for after in (None, *(slot for slot in slots if slot not in key)):
                for armed in (0, 1):
                    def reckoned(cell):
                        return thrown_from(begun[before][armed], cell, places[cell][4]) + places[cell][1] + (places[cell][0] if after is None else toward[after][cell])
                    cell = min(places, key=reckoned)
                    if math.isfinite(reckoned(cell)):
                        # (An item that is no sooner than another for what it breaks is no throw of a plan but as one to catch.)
                        soonest[key, before, after, armed] = min(reckoned(cell), soonest.get((key, before, after, armed), math.inf))
                        chosen.setdefault((key, item, cell), []).append((reckoned(cell), (key, before, after, armed)))
    throws = {row: thrown[row[:2]][row[2]] for row, asked in chosen.items() if any(ticks <= soonest[what] + BEHIND for ticks, what in asked)}
    meetings, cut = {}, {}
    if paths is not None:
        listed = list(throws)
        flown = paths([(throws[row][2], throws[row][4], throws[row][5]) for row in listed])
        for row, path in zip(listed, flown):
            key, item, cell = row
            last, held, _, breaks, standing, _ = throws[row]
            going = ways(cell, not standing)[0]
            meetings[row] = catches(path, going, held, last, field)
            # Taken back before it has broken all it would: a throw at the first of them.
            for count_ in range(1, len(breaks)):
                first = sorted(breaks.items(), key=lambda one: one[1])[:count_]
                until = sorted(breaks.values())[count_]
                early = [(ticks, at) for ticks, at in catches(path, going, held, first[-1][1], field) if ticks < until]
                if early:
                    cut[(tuple(sorted(dict(first))), item, cell, count_)] = (first[-1][1], held, item, dict(first), *throws[row][4:])
                    meetings[(tuple(sorted(dict(first))), item, cell, count_)] = early
    every = {**throws, **cut}

    def steps(node, mask):
        """[(the node gone to, its targets, the fighter's ticks, the last break's past those, the throw)] from a node: (cell, item in hand or None, throws of it)."""
        cell, item, uses, *spent = node
        going, armed, near = ways(cell, bool(spent and spent[0]))
        for slot in slots:
            if not mask & bit[slot]:
                yield ((slot,), item, uses), bit[slot], near[slot] + STRIKE, 0.0, None
        for row, (last, held, thing, *_) in every.items():
            gained = sum(bit[slot] for slot in row[0])
            if not gained & ~mask:
                continue
            must = len(row) == 4
            if item is None or thing == item and uses < USES:
                yield (row[2], thing, uses + 1, row) if item is not None else (row[2], thing, 1, row), gained, thrown_from(armed if item is None else going, row[2], every[row][4]) + held, last - held, row
            if item is not None and not must:
                yield (row[2], thing, 1, row), gained, thrown_from(armed, row[2], every[row][4]) + LET_GO + held, last - held, row

    best = [{} for _ in range(full + 1)]
    best[0][origin, None, 0] = [(float(moved), 0.0, ())]

    def keep(mask, node, label):
        known = best[mask].setdefault(node, [])
        at, last = label[0], max(label[:2])
        if any(other[0] <= at and other[1] <= last for other in known):
            return
        known[:] = sorted([other for other in known if not (at <= other[0] and last <= other[1])] + [label], key=lambda label: label[:2])[:KEPT]

    stepped = {}
    for mask in sorted(range(full), key=lambda mask: bin(mask).count('1')):
        # A throw leaves the fighter with nothing in hand, or to meet what it threw.
        for node in [node for node in best[mask] if len(node) == 4 and isinstance(node[3], tuple)]:
            cell, item, uses, row = node
            for ticks, landing, path in best[mask].pop(node):
                if len(row) == 3:
                    keep(mask, (cell, None, 0, not every[row][4]), (ticks, landing, path))
                for since, at in meetings.get(row, ()) if uses < USES else ():
                    met = ticks - every[row][1] + since + CAUGHT
                    keep(mask, (at, item, uses, at not in standing_on), (met, landing, path + (('meet', at, met),)))
        gone_on = []
        for (ticks, landing, path), node in sorted(((label, node) for node, kept in best[mask].items() for label in kept), key=lambda one: one[0][:2]):
            cell, item, uses, *spent = node
            spent = bool(spent and spent[0])
            # Nothing to follow where one gone on from could be there as soon, with as much in hand.
            at = min(struck[cell[0]], key=lambda one: abs(field.centre(one)[1] - targets[cell[0]][1])) if isinstance(cell, tuple) else cell
            if any(other[1] <= max(landing, ticks) and (item is None or other[3] == item and other[4] <= uses) and other[0] + ways(other[2], other[5])[0][at] <= ticks and other[5] <= spent
                   or item is not None and other[1] <= max(landing, ticks) and other[0] + ways(other[2], other[5])[1][at] <= ticks for other in gone_on):
                continue
            if node not in stepped:
                stepped[node] = [step for step in steps(node, 0) if math.isfinite(step[2])]
                nearest = stepped['least', node] = dict.fromkeys(slots, math.inf)
                for _, gained, took, _, _ in stepped[node]:
                    for slot in slots:
                        if gained & bit[slot] and took < nearest[slot]:
                            nearest[slot] = took
            if ticks + max(took for slot, took in stepped['least', node].items() if not mask & bit[slot]) > bar:
                continue
            gone_on.append((ticks, max(landing, ticks), cell, item, uses, spent))
            if len(gone_on) > WIDE:
                break
            for goal, gained, took, late, throw in stepped[node]:
                if gained & ~mask and not (throw is None and gained & mask) and max(ticks + took, landing, ticks + took + late) <= bar:
                    keep(mask | gained, goal, (ticks + took, max(landing, ticks + took + late), path + ((goal[0][0] if throw is None else 'throw', throw, ticks + took),)))
    found = {}
    for ticks, landing, path in sorted((label for node, labels in best[full].items() if len(node) != 4 or not isinstance(node[3], tuple) or len(node[3]) == 3 for label in labels), key=lambda label: (max(label[:2]), label[0])):
        breaks, taken, met = {}, [], None
        for goal, throw, at in path:
            if goal == 'meet':
                met = throw
            elif throw is None:
                breaks.setdefault(goal, at)
            else:
                _, held, item, flown, *_ = every[throw]
                for slot, flight in flown.items():
                    breaks[slot] = min(breaks.get(slot, math.inf), at - held + flight)
                x, y = field.centre(throw[2])
                like = [(px, py, {slot: out[slot] for slot in throw[0]}) for px, py, _, out, _ in volleys[item]
                        if set(out) >= set(throw[0]) and math.dist((px, py), (x, y)) <= ABOUT]
                caught = met is not None and taken and taken[-1]['item'] == item
                taken.append({'item': item, 'targets': list(throw[0]), 'at': [x, y], 'caught': list(field.centre(met)) if caught else None, 'places': like})
                met = None
        order = tuple(sorted(breaks, key=lambda slot: (breaks[slot], slot)))
        if order not in found:
            found[order] = {'ticks': round(max(ticks, landing)), 'order': list(order), 'breaks': [round(breaks[slot]) for slot in order], 'throws': taken}
            if len(found) == count:
                break
    return list(found.values())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--case', type=Path, required=True)
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=LOCAL / 'extracted/files')
    parser.add_argument('--vocabulary', type=Path, required=True, help='with the throws of the course in it (throw_survey.py); read alone')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--count', type=int, default=12)
    parser.add_argument('--pace', type=float, default=PACE)
    parser.add_argument('--catch', action=argparse.BooleanOptionalAction, default=True, help='plans that take a thrown item back and throw it again')
    args = parser.parse_args(argv)
    import frame_beam as F
    import frame_orders as O
    import route as R
    import sim as S
    import throw_survey as T
    origin = R.Origin(args.case)
    surveyed = pickle.loads(args.vocabulary.read_bytes()).get('throws', {}).get(origin.id)
    volleys = {item: kept.get('volleys', []) for item, kept in surveyed['items'].items()} if surveyed else {}
    found = []
    if any(volleys.values()):
        with R.RouteSession((args.build_dir / 'scene-start-probe').resolve(), args.asset_root.resolve(), origin) as session, \
                S.World(session, ticks=1500, calibrate=False) as world:
            _, _, moved, _, _, spots, track, _ = O.measure(session, world, None)
            moving = {slot for slot in track[0] if len({tuple(row[slot]) for row in track}) > 1}
            if not moving:
                field, (spot, land) = world.guide.field_at(moved), surveyed['stands']

                def paths(asked):
                    """Where each throw's item goes, by the engine: thrown as the survey threw it."""
                    out = [None] * len(asked)
                    for item in {item for item, _, _ in asked}:
                        rows = [index for index, one in enumerate(asked) if one[0] == item]
                        for index, path in zip(rows, T.flights(world.root, origin, spot, land, surveyed['ways'][item], surveyed['tick'], [asked[index][1:] for index in rows])):
                            out[index] = path
                    return out

                found = plans(field, track[0], volleys, {item: way[0] for item, way in surveyed['ways'].items()}, spots[None], moved,
                              args.count, args.pace, paths if args.catch else None, *F.climbing(world)[0])
    args.output.write_text(json.dumps({'origin': origin.id, 'plans': found}) + '\n')
    for plan in found:
        print(json.dumps({'ticks': plan['ticks'], 'order': plan['order'], 'throws': [[throw['item'], throw['targets'], throw['at'], throw['caught'], len(throw['places'])] for throw in plan['throws']]}))


if __name__ == '__main__':
    main()
