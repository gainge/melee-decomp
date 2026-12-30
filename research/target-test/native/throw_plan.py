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
import array
import collections
import gc
import heapq
import json
import math
import multiprocessing
import os
from pathlib import Path
import pickle

import geometry as G
import throw_survey

LOCAL = Path(__file__).resolve().parents[1] / 'local'
PACE = 1.3          # units a tick: the walking legs of Peach's 673 on Samus's course come out within a tenth of what they took
STANDING = 23       # ticks from a throw made standing to acting again, and
DRIFTING = 10       # of one made in the air, which drifts on through it
STRIKE = 6          # ticks a target gone to takes, once in reach
FALL = 0.6          # of a unit across, a unit down
ABOUT = 24.0        # units about a planned throw's place whose like throws are the plan's as well
REACH = 8.0         # units off an item, to a side or under it, that it is taken from (sixteen catches of the first routes: within 11 aside, 13 under)
AGAIN = 41          # ticks from a press of A or Z to the next that can take an item out of the air (frame_beam.CATCH)
CAUGHT = 6          # ticks from taking an item back to throwing it on
BOOST = 3           # ticks at most from an air dodge to the throw that ends it, which moves the fighter a cell any way, up with its jumps spent too
LET_GO = 3          # ticks of dropping one to pull another
USES = 4            # throws of one item: the game destroys it as it lands from the fourth
RAISED = 7.6        # units such a dodge takes it up, or across
BOOSTED = tuple((across, up) for across in (-1, 0, 1) for up in (-2, -1, 0, 1) if (across or up) and (up > -2 or not across))       # the cells it may come from
SAMPLED = 3         # ticks between the places an item's flight is looked at for it, in which one falls less than that
ELSEWHERE = 16.0    # units an item has gone from where it could be met for the next place to be another
MEETINGS = 6        # places at most a throw's item is met at
BEHIND = 10.0       # ticks a throw may be behind the soonest of another item for the same targets and still be one to plan with
WIDE = 250          # ways gone on from at most to each set of targets broken
NARROW = 80         # the same for a first plan, which the rest are held to
SHARE = 0.1         # how far past the soonest plan without a catch one with them may come, as a share of it
MEANWHILE = 60      # ways gone on from at most to each set of targets with an item in the air to take back, and
LANES = 14          # processes a plan is worked out on, each holding some of it over again
TOGETHER = 12       # of a thing to work out, how many are worth every core
SOONEST = 4         # the soonest throws of each set of targets, standing and in the air, that are made in the meantime
FLOOR = -1.0        # a climb left as from a floor, where climbs are kept as numbers
LEFT = 2.0          # units a climb still to be had is told apart by: each way on from a place is worked out once to every one of them
LANDED = 30         # ticks a fighter is held by landing out of its special
EVERY = 8           # ticks between the places a moving target is reckoned to be met at, and
ROUND = 40          # how many of them on from a tick are tried
AMONG = 4           # for each way gone on from, the ways looked through for it
KEPT = 3            # ways kept to each set of targets and place: soonest for the fighter, or for what it has in the air
LONGEST = 1200      # ticks past which no way is followed


def climbed(field, seeds, pace, lift, left):
    """flood() forward for a fighter whose climb runs out (climbs())."""
    return climbs(field, seeds, pace, lift, left)[0]


def climbs(field, seeds, pace, lift, left, top=None, landed=(), leaps=None):
    """(the ticks to each cell, the height the climb it is soonest come to by runs out at): no higher than `lift` over the last floor stood on,
    `left` over where it begins, or, given `top`, that height from wherever of the seeds under it. A cell is gone on from again when it is come to
    later with more climb left. `landed`: floors come to some other way, as seeds are; `leaps`: {cell: [(cell, ticks, height)]} where touching the course
    throws the fighter, when it can act again and the height its climb then runs out at."""
    width, height, blocked, floors = field.width, field.height, field.blocked, field.stands()
    rows = [field.centre(row * width)[1] for row in range(height)]
    ticks, most, tops = [math.inf] * (width * height), [-math.inf] * (width * height), [-math.inf] * (width * height)
    queue = [(at, cell, rows[cell // width] + left if top is None else top) for cell, at in seeds if cell is not None and (top is None or rows[cell // width] <= top)]
    queue += [(at, cell, rows[cell // width]) for cell, at in landed]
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
        if at < ticks[cell]:
            ticks[cell], tops[cell] = at, top
        for other, took, over in leaps.get(cell, ()) if leaps else ():
            if over > most[other]:
                heapq.heappush(queue, (at + took, other, over))
        for di, dj, took in steps:
            a, b = i + di, j + dj
            if not (0 <= a < width and 0 <= b < height) or rows[b] > top:
                continue
            other = b * width + a
            if blocked[other] or (di and dj and (blocked[j * width + a] or blocked[b * width + i])) or top <= most[other]:
                continue
            heapq.heappush(queue, (at + took, other, top))
    return ticks, tops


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


COURSE = None       # (field, its floors, every target's cells by slot, pace, lift, special, pull, whether any target moves, [(cell, standing) of each throw]), for reached()
FOLLOW = None       # a layer's way on from one set of targets broken, for followed(): both set before the processes that read them are made


def reached(seeds, left, struck_one):
    """Of COURSE, from seeds with `left` still to climb (None: as from a floor, or from a target struck): the ticks to everywhere, the same by a floor and the
    coming by an item there, to each target, to everywhere for going to a target (where one moves), the height the climb of the first runs out at, and for
    each throw the ticks to making it with what is in hand and with an item pulled on the way, and the climb left after each (remains); last, the
    heights of the second."""
    field, floors, whole, pace, lift, special, pull, moving, made, leaps = COURSE
    seeds, tops, above = [(one, 0.0) for one in seeds], None, None
    if math.isfinite(lift):
        # (Half its jumps where it has struck a target, which it may have been standing for or spent them on.)
        # (From a target it is told by the height it runs out at: it is struck from many cells, and what is left at the lowest is more than at the highest.)
        more, top = left if left is not None else lift / 2 if struck_one else lift, left if struck_one else None
        going, tops = climbs(field, seeds, pace, lift, more, top, (), leaps)
        further = going
        if special:
            further = climbs(field, seeds, pace, lift + special, more + special, None if top is None else top + special, (), leaps)[0]
            # And by the special onto a floor, where the fighter is itself again once it has landed.
            landed = [(one, further[one] + LANDED) for one in floors if further[one] + LANDED < going[one]]
            if landed:
                going, tops = climbs(field, seeds, pace, lift, more, top, landed, leaps)
        armed, above = climbs(field, [(one, going[one] + pull) for one in floors if math.isfinite(going[one])], pace, lift, lift, None, (), leaps)
    else:
        going = further = flood(field, seeds, pace, True)
        armed = flood(field, [(one, going[one] + pull) for one in floors], pace, True)
    small = lambda ticks: None if ticks is None else array.array('f', ticks)        # (a few thousand of these are held at once)
    thrown = [[thrown_from(field, ticks, cell, standing, heights) for cell, standing in made] for ticks, heights in ((going, tops), (armed, above))]
    throws = [(small([ticks for ticks, _ in rows]), small([FLOOR if climb is None else climb for _, climb in rows])) for rows in thrown]
    return small(going), small(armed), {slot: nearest(field, cells, going, further, tops, lift) for slot, cells in whole.items()}, small(further) if moving else None, small(tops), *throws, small(above)


def thrown_by(field, launches, jump):
    """climbs()' leaps of where touching the course throws the fighter (launch_survey): a jump in the air is left it there."""
    leaps = {}
    for x0, y0, x1, y1, ticks in launches:
        touched, thrown = field.open_cell(x0, y0), field.open_cell(x1, y1)
        if None not in (touched, thrown) and touched != thrown:
            leaps.setdefault(touched, []).append((thrown, ticks, field.centre(thrown)[1] + jump))
    return leaps


def nearest(field, cells, going, further, tops, lift):
    """(the ticks to the soonest of a target's cells, the height the climb on from there runs out at): what is left of the jumps, half of them at most, as
    the strike may want one; none after the special, which leaves the fighter helpless. On Fox's course a target 61 units over the floor is all Peach's jumps,
    and with half of them taken to be left the soonest plans went on from it to a ledge 40 over it that she never came to."""
    cell = min(cells, key=lambda one: (further[one], one))
    if not math.isfinite(further[cell]) or tops is None:
        return further[cell], None
    here = field.centre(cell)[1]
    return further[cell], min(here + lift / 2, here + remains(field, tops, cell, False)) if math.isfinite(going[cell]) else here


def remains(field, tops, cell, standing, by=None, raised=0.0):
    """The climb left to a fighter at a cell, by the heights its climb runs out at (climbs) there, or at the cell it came `by`: as from a floor (None), or units."""
    if standing or tops is None:
        return None
    top = tops[cell if by is None else by]
    return max(0.0, LEFT * round((top + raised - field.centre(cell)[1]) / LEFT)) if math.isfinite(top) else 0.0


def thrown_from(field, ticks, cell, standing, tops=None):
    """(the ticks to throwing from a cell, the climb left after): in the air from any beside it as well, by an air dodge the throw cuts short. Peach lets
    go of a sword 7.6 units higher so than her jumps take her. What is left is by the way it was come to soonest: a cell just over her jumps may be come to
    from a height too, ages later and with all of them to spare. And it is more by what the dodge gives: the throw hands back the speed it was made at,
    so that a fighter still rising goes on up from there. On Fox's course Peach comes so onto a block she has not the climb for by 6 units."""
    if standing:
        return ticks[cell], None
    i, j = cell % field.width, cell // field.width
    # (Two cells up are a little more than it gives: only where the climb, which runs out between cells, had as much over the lower one.)
    here = field.centre(cell)[1]
    beside = [(BOOST + ticks[other], other) for across, up in BOOSTED if 0 <= i + across < field.width and 0 <= j + up < field.height
              for other in ((j + up) * field.width + i + across,) if up > -2 or tops is None or here <= tops[other] + RAISED]
    soonest, by = min([(ticks[cell], cell), *beside])
    return soonest, remains(field, tops, cell, False, by, RAISED) if math.isfinite(soonest) else None


def followed(mask):
    return FOLLOW(mask)


def one_of(asked):
    """reached() of one place, with the place."""
    return asked[0], reached(*asked[1])


def pooled(work, asked):
    """A function of each of several, in turn, on LANES cores where there are enough of them. Forked each time: what it reads is what stands then."""
    if len(asked) < TOGETHER:
        yield from map(work, asked)
        return
    # (What is counted in a forked process is copied there, page by page: left out of the collector's rounds, most of it is not.)
    gc.collect()
    gc.freeze()
    with multiprocessing.get_context('fork').Pool(min(len(asked), LANES, os.cpu_count() or 1)) as pool:
        yield from pool.imap(work, asked)
    gc.unfreeze()


def plans(field, targets, volleys, dear, place, moved, count, pace=PACE, paths=None, lift=math.inf, special=0.0, tracks=None, cstick=False, leaps=None, jump=math.inf):
    """The `count` soonest orders by a way each: [{'ticks', 'order', 'breaks', 'claims', 'throws': [{'item', 'targets', 'at', 'tick', 'caught', 'places'}]}],
    `caught` where the item was taken back from its throw before, None for one pulled.
    `targets`: {slot: (x, y)}; `tracks`: {slot: [(x, y) each EVERY ticks from the start]} of those that move, which are gone to and not thrown at;
    `volleys`: {item: [(x, y, standing, {slot: ticks}, how)]}, of those that stand still; `dear`: the ticks of
    coming by each item; the fighter at `place`, free from the tick `moved`; `paths`: a function from [(item, standing, how)] to where
    each such throw's item goes ([(ticks, x, y)]), without which none is caught; `lift`: how far the fighter's jumps take it over the floor
    it last stood on, and `special` how much further its special does, to a target or a floor and no throw, since it is helpless after; `leaps`: as climbs() has them; `jump`: how far one jump in the air takes it.

    A fighter's climb runs out. Reckoned only as slow, the soonest way on Samus's course had Peach catch a sword 54 units over the start with her
    jumps spent, as she can, and throw it from 72, where no floor under her would let her come. What is left of it after a throw in the air is
    what the throw's height leaves: a throw made as she leaves the ground costs her next to none.

    A fighter that takes an item in the air has left the ground some time before, and has a jump of the air's to go up by at the most: the height its jumps would
    have come to from the floor is not kept for it while it waits. On Fox's course the soonest plans caught a sword beside the floor and threw it from 75 over it.

    No item is taken out of the air within AGAIN ticks of a press of A or Z: the game's rule. With the C-stick (`cstick`) a strong throw is no such press
    (`how` ends in the throw's name: throw_survey.asks_a), nor an attack.

    An item in the air is followed while the fighter does one thing else. Peach has a sword thrown up come down for the better part of a hundred
    ticks, in which she pulls another item and throws it on her way up to the first: taken to stand waiting for it, or to let it go, she has no such way."""
    global COURSE, FOLLOW
    tracks, slots = tracks or {}, sorted(targets)
    bit, full = {slot: 1 << index for index, slot in enumerate(slots)}, (1 << len(slots)) - 1
    # A target is a place by (slot,), one that moves by (slot, where of its track).
    places_ = {(slot,): targets[slot] for slot in slots if slot not in tracks}
    spots = {slot: {spot: (slot, index) for index, spot in reversed(list(enumerate(track)))} for slot, track in tracks.items()}
    places_.update({key: spot for slot in tracks for spot, key in spots[slot].items()})
    struck = {key: field.struck([spot]) for key, spot in places_.items()}
    whole = {slot: [cell for key, cells in struck.items() if key[0] == slot for cell in cells] for slot in slots}
    floors, pull = [cell for cell, stands in enumerate(field.stands()) if stands], min(dear.values())
    asked_ = lambda cell, left: (struck[cell] if isinstance(cell, tuple) else [cell], left, isinstance(cell, tuple))

    # Each set of targets one throw breaks, by the cell it is thrown from: the throw of the shortest longest flight.
    thrown = collections.defaultdict(dict)
    for item, rows in volleys.items():
        for x, y, standing, breaks, how in rows:
            breaks = {slot: ticks for slot, ticks in breaks.items() if slot in bit and slot not in tracks}
            cell = field.open_cell(x, y)
            if cell is None or not breaks:
                continue
            one = (max(breaks.values()), STANDING if standing else DRIFTING, item, breaks, standing, how)
            known = thrown[tuple(sorted(breaks)), item].get(cell)
            if known is None or one[:2] < known[:2]:
                thrown[tuple(sorted(breaks)), item][cell] = one
    origin, standing_on = field.open_cell(*place), set(floors)
    COURSE = field, floors, whole, pace, lift, special, pull, bool(tracks), (), leaps
    starts = [None, *(key for key in struck if len(key) == 1 or key[1] in (0, len(tracks[key[0]]) // 2))]
    begun = dict(pooled(one_of, [(key, asked_(origin if key is None else key, None)) for key in starts]))
    begun = {key: begun[key] for key in starts}
    toward = {slot: flood(field, [(cell, 0.0) for cell in whole[slot]], pace, False) for slot in slots}
    # Of the places a set is thrown from, those best between some target (or the start) and some other, by an item pulled on the way
    # and by one already in hand.
    chosen, soonest = {}, {}
    for (key, item), places in thrown.items():
        for before in begun:
            for armed in (0, 1):
                ready = {cell: thrown_from(field, begun[before][armed], cell, one[4], begun[before][(4, 7)[armed]])[0] + one[1] for cell, one in places.items()}
                for after in (None, *(slot for slot in slots if slot not in key)):
                    reckoned = {cell: ready[cell] + (one[0] if after is None else toward[after][cell]) for cell, one in places.items()}
                    cell = min(reckoned, key=reckoned.get)
                    if math.isfinite(reckoned[cell]):
                        # (An item that is no sooner than another for what it breaks is no throw of a plan but as one to catch.)
                        soonest[key, before, after, armed] = min(reckoned[cell], soonest.get((key, before, after, armed), math.inf))
                        chosen.setdefault((key, item, cell), []).append((reckoned[cell], (key, before, after, armed)))
    # And the lowest it is thrown from, which a fighter that has taken an item back in the air with little of its climb left may still come to.
    for (key, item), places in thrown.items():
        chosen.setdefault((key, item, min(places, key=lambda cell: (cell // field.width, places[cell][0]))), []).append((0.0, (key, None, None, 0)))
    throws = {row: thrown[row[:2]][row[2]] for row, asked in chosen.items() if any(ticks <= soonest[what] + BEHIND for ticks, what in asked)}
    follows, cut = {}, {}
    if paths is not None:
        listed = list(throws)
        for row, path in zip(listed, paths([(throws[row][2], throws[row][4], throws[row][5]) for row in listed])):
            key, item, cell = row
            last, held, _, breaks, standing, _ = throws[row]
            near = ((ticks, x, y, {field.open_cell(x + across, y - under) for across in (-REACH, 0.0, REACH) for under in (0.0, REACH)} - {None}) for ticks, x, y in path[::SAMPLED])
            path = [one for one in near if one[3]]
            if not path:
                continue
            follows[row] = path, last, math.inf, path[-1][0]
            # Taken back before it has broken all it would: a throw at the first of them.
            for count_ in range(1, len(breaks)):
                first = sorted(breaks.items(), key=lambda one: one[1])[:count_]
                early = (tuple(sorted(dict(first))), item, cell, count_)
                cut[early] = (first[-1][1], held, item, dict(first), *throws[row][4:])
                follows[early] = path, first[-1][1], sorted(breaks.values())[count_], path[-1][0]
    every = {**throws, **cut}
    rows_, gains = list(every), [sum(bit[slot] for slot in row[0]) for row in every]
    # (Of each set of targets, what is quickest to throw with something in the air.)
    COURSE = (*COURSE[:-2], [(row[2], every[row][4]) for row in rows_], leaps)
    spread, met_at = {}, {}

    def ahead(asked):
        """reached() of several places, on every core: they are most of a plan's time."""
        asked = [one for one in dict.fromkeys(asked) if one not in spread]
        spread.update(pooled(one_of, [(one, asked_(*one)) for one in asked]))

    def ways(cell, left=None):
        """reached() from a cell, or a target's own. `left`: the climb still to be had without a floor."""
        if (cell, left) not in spread:
            spread[cell, left] = reached(*asked_(cell, left))
        return spread[cell, left]

    def meetings(row, cell, left, since, bar_=0):
        """[(ticks from the throw, cell, climb left there)] where the item of a throw can be taken back by a fighter at a cell, `since` ticks after it, and
        not within `bar_` of it: the first it can be there for, and each time the item is elsewhere."""
        if row not in follows or since > follows[row][3]:
            return []
        if (row, cell, left) not in met_at:
            (path, after, until, _), (going, _, _, _, tops, *_) = follows[row], ways(cell, left)
            met_at[row, cell, left] = [(ticks, took, at, x, y, None if at in standing_on or tops is None else min(jump, remains(field, tops, at, False)))
                                       for ticks, x, y, near in path if after <= ticks < until for took, at in (min((going[one], one) for one in near),) if took <= ticks]
        found, last = [], None
        for ticks, took, at, x, y, climb in met_at[row, cell, left]:
            if since + took <= ticks and bar_ <= ticks and (last is None or math.dist((x, y), last) >= ELSEWHERE):
                found.append((ticks, at, climb))
                last = x, y
                if len(found) == MEETINGS:
                    break
        return found

    # (A throw's ticks from its press to where an item can be taken out of the air again.)
    barred = {row: AGAIN if throw_survey.asks_a(one[5][-1], cstick) else 0 for row, one in every.items()} if paths is not None else {}
    def runs_out(cell, left):
        """The height the climb of a node runs out at."""
        return math.inf if left is None else left if isinstance(cell, tuple) else field.centre(cell)[1] + left


    def keep(kept, node, label):
        known = kept.setdefault(node, [])
        at, last = label[0], max(label[:2])
        if any(other[0] <= at and other[1] <= last for other in known):
            return
        known[:] = sorted([other for other in known if not (at <= other[0] and last <= other[1])] + [label], key=lambda label: label[:2])[:KEPT]

    def run(wide, bar, catching):
        """{node: [(ticks, when all in the air has struck, path)]} with every target broken: of each set of targets on the way there, the `wide` soonest ways gone on from."""
        global FOLLOW
        # A node: (cell, or a target's key; item in hand or None; throws of it; climb left; (throw whose item is in the air to take back, its throws) or None),
        # and until its set of targets is come to, ('thrown', cell, item, throws of it, climb left, throw).
        best = [{} for _ in range(full + 1)]
        best[0][origin, None, 0, None, None] = [(float(moved), 0.0, ())]

        def landed(mask):
            """A throw leaves the fighter with nothing in hand, and to meet what it threw at once or once it has done something else."""
            kept = best[mask]
            for node in [node for node in kept if node[0] == 'thrown']:
                _, cell, item, uses, left, row = node
                for ticks, landing, path in kept.pop(node):
                    if len(row) == 3:
                        keep(kept, (cell, None, 0, left, None), (ticks, landing, path))
                        if catching and row in follows and uses < USES:
                            keep(kept, (cell, None, 0, left, (row, uses)), (ticks, landing, path))
                    for since, at, climb in meetings(row, cell, left, every[row][1], barred[row]) if catching and uses < USES else ():
                        met = ticks - every[row][1] + since + CAUGHT
                        if max(met, landing) <= bar:
                            keep(kept, (at, item, uses, climb, None), (met, landing, path + (('meet', at, met),)))
            soonest_ = lambda up, most: sorted(((label, node) for node, labels in kept.items() if (node[4] is not None) == up for label in labels), key=lambda one: one[0][:2])[:AMONG * most]
            return sorted(soonest_(False, wide) + soonest_(True, MEANWHILE), key=lambda one: one[0][:2])

        def gone(mask):
            """{set of targets: {node: labels}} that a set's ways lead to."""
            out, gone_on, aside = collections.defaultdict(dict), [], 0
            for (ticks, landing, path), node in listed[mask]:
                cell, item, uses, left, aloft = node
                # Nothing to follow where one gone on from could be there as soon, with as much in hand.
                at = min(struck[cell], key=lambda one: abs(field.centre(one)[1] - places_[cell][1])) if isinstance(cell, tuple) else cell
                if aloft is None and any(
                        other[1] <= max(landing, ticks) and (item is None or other[3] == item and other[4] <= uses) and other[0] + ways(other[2], other[5])[0][at] <= ticks and runs_out(other[2], other[5]) >= runs_out(cell, left)
                        or item is not None and other[1] <= max(landing, ticks) and other[0] + ways(other[2], other[5])[1][at] <= ticks for other in gone_on):
                    continue
                going, _, near, further, tops, (by_hand, hand_left), (by_pull, pull_left), _ = ways(cell, left)
                least = {slot: near[slot][0] for slot in slots if not mask & bit[slot]}
                steps = []
                for index, row in enumerate(rows_):
                    gained = gains[index]
                    if not gained & ~mask:
                        continue
                    last, held, thing, *_ = every[row]
                    for took, climb, again in ((by_pull[index] + (LET_GO if item is not None else 0), pull_left[index], 1) if item is None or len(row) == 3 else (math.inf, None, 0),
                                               (by_hand[index], hand_left[index], uses + 1) if thing == item and uses < USES else (math.inf, None, 0)):
                        if took + ticks <= bar:
                            steps.append((('thrown', row[2], thing, again, None if climb == FLOOR else climb, row), gained, took + held, last - held, row))
                            for slot in row[0]:
                                if took < least.get(slot, 0.0):
                                    least[slot] = took
                # (One not to be come to from here may be from where a throw leaves the fighter.)
                if ticks + max((took for took in least.values() if math.isfinite(took)), default=0.0) > bar:
                    continue
                to_target = [(((slot,), item, uses, near[slot][1], None), bit[slot], near[slot][0] + STRIKE, 0.0, None) for slot in slots if slot not in tracks and not mask & bit[slot] and math.isfinite(near[slot][0])]
                if aloft is not None:
                    # One thing done while the item is up, and the item taken back from where that leaves the fighter.
                    aside += 1
                    if aside > MEANWHILE:
                        continue
                    row, thrown_uses = aloft
                    thrown_at, until, sets = ticks - every[row][1], follows[row][3], collections.defaultdict(list)
                    for step in steps:
                        sets[step[1], every[step[4]][4]].append(step)
                    for goal, gained, took, late, throw in to_target + [step for some in sets.values() for step in sorted(some, key=lambda step: step[2])[:SOONEST]]:
                        since, last = math.ceil(ticks + took - thrown_at), max(landing, ticks + took + late)
                        # (On her way while the press before is yet too late to take it.)
                        over = since + (0 if cstick else AGAIN) if throw is None else since - every[throw][1] + barred[throw]
                        if mask & gained or since >= until or last > bar:
                            continue
                        for met, there, climb in meetings(row, *((goal[1], goal[4]) if throw is not None else (goal[0], goal[3])), since, over):
                            met += thrown_at + CAUGHT
                            if met <= bar:
                                keep(out[mask | gained], (there, row[1], thrown_uses, climb, None),
                                     (met, last, path + ((goal[0][0] if throw is None else 'throw', throw, ticks + took), ('meet', there, met))))
                    continue
                gone_on.append((ticks, max(landing, ticks), cell, item, uses, left))
                if len(gone_on) > wide:
                    break
                for goal, gained, took, late, throw in to_target + steps:
                    if max(ticks + took, landing, ticks + took + late) <= bar:
                        keep(out[mask | gained], goal, (ticks + took, max(landing, ticks + took + late), path + ((goal[0][0] if throw is None else 'throw', throw, ticks + took),)))
                for slot, track in tracks.items():
                    if mask & bit[slot]:
                        continue
                    # Where it is when the fighter can be there.
                    for index in range(int(ticks // EVERY), int(ticks // EVERY) + ROUND):
                        key = spots[slot][track[index % len(track)]]
                        if ticks + min((further[one] for one in struck[key]), default=math.inf) <= (index + 1) * EVERY:
                            took = max((index + 0.5) * EVERY, ticks + min(further[one] for one in struck[key])) + STRIKE
                            if max(took, landing) <= bar:
                                keep(out[mask | bit[slot]], (key, item, uses, nearest(field, struck[key], going, further, tops, lift)[1], None), (took, landing, path + ((slot, None, took),)))
                            break
            # (No more of each than could be gone on from: the rest would only be sent back.)
            return {other: dict(sorted(kept.items(), key=lambda one: one[1][0][:2])[:AMONG * wide]) for other, kept in out.items()}

        for size in range(len(slots)):
            layer = [mask for mask in range(full) if bin(mask).count('1') == size and best[mask]]
            ahead([(node[1], node[4]) for mask in layer for node in best[mask] if node[0] == 'thrown'] if catching else [])
            listed = {mask: landed(mask) for mask in layer}
            ahead([(node[0], node[3]) for mask in layer for _, node in listed[mask]])
            FOLLOW = gone
            for out in pooled(followed, layer):
                for other, kept in out.items():
                    for node, labels in kept.items():
                        for label in labels:
                            keep(best[other], node, label)
            for mask in layer:
                best[mask] = {}
            listed.clear()
        return best[full]

    # Narrowly first, and without catches before with them: a way that cannot come near the soonest so found is let go as it is met. There are a thousand
    # throws to follow each way with, and with nothing to hold them to most of a plan's time goes on ways twice as long as the best.
    soonest_of = lambda ended: min((max(label[:2]) for labels in ended.values() for label in labels), default=LONGEST / (1 + SHARE))
    bar = LONGEST
    if paths is not None:
        bar = soonest_of(run(NARROW, bar, False)) * (1 + SHARE)
        bar = min(bar, soonest_of(run(NARROW, bar, True)) * (1 + SHARE))
    ended, found = run(WIDE, bar, paths is not None), {}
    for ticks, landing, path in sorted((label for node, labels in ended.items() if node[0] != 'thrown' or len(node[5]) == 3 for label in labels), key=lambda label: (max(label[:2]), label[0])):
        breaks, claims, taken, met = {}, {}, [], None
        for goal, throw, at in path:
            if goal == 'meet':
                met = throw
            elif throw is None:
                breaks.setdefault(goal, at)
                claims.setdefault(goal, at)
            else:
                _, held, item, flown, *_ = every[throw]
                for slot, flight in flown.items():
                    breaks[slot] = min(breaks.get(slot, math.inf), at - held + flight)
                    claims.setdefault(slot, at - held)
                x, y = field.centre(throw[2])
                like = {other: [(px, py, {slot: out[slot] for slot in throw[0]}) for px, py, _, out, _ in rows if set(out) >= set(throw[0]) and math.dist((px, py), (x, y)) <= ABOUT]
                        for other, rows in volleys.items()}
                for before in taken[-2:] if met is not None else ():
                    before['back'] = before.get('back') or before['item'] == item
                taken.append({'item': item, 'targets': list(throw[0]), 'at': [x, y], 'tick': round(at - held), 'caught': list(field.centre(met)) if met is not None else None, 'places': like.pop(item), 'others': like})
                met = None
        for throw in taken:
            # For one target and not taken back, or to be, any item will do that breaks it from there: which is the search's to choose.
            if throw.pop('back', False) or throw['caught'] or len(throw['targets']) > 1:
                throw['others'] = {}
        order = tuple(sorted(breaks, key=lambda slot: (breaks[slot], slot)))
        if order not in found:
            found[order] = {'ticks': round(max(ticks, landing)), 'order': list(order), 'breaks': [round(breaks[slot]) for slot in order],
                            # By when each is made sure of: a target thrown at from afar falls behind others gone to since, and the throw comes before them.
                            'claims': sorted(breaks, key=lambda slot: (min(claims[slot], breaks[slot]), breaks[slot], slot)), 'throws': taken}
            if len(found) == count:
                break
    return list(found.values())


def main(argv=None):
    import route as R
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--case', type=R.start_argument, required=True)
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
    import sim as S
    import throw_survey as T
    origin = R.open_start(args.case)
    kept = pickle.loads(args.vocabulary.read_bytes())
    surveyed = kept.get('throws', {}).get(origin.id)
    volleys = {item: kept.get('volleys', []) for item, kept in surveyed['items'].items()} if surveyed else {}
    found = []
    if any(volleys.values()):
        with R.RouteSession((args.build_dir / 'scene-start-probe').resolve(), args.asset_root.resolve(), origin) as session, \
                S.World(session, ticks=1500, calibrate=False) as world:
            _, _, moved, _, _, spots, track, _ = O.measure(session, world, None)
            moving = {slot for slot in track[0] if len({tuple(row[slot]) for row in track}) > 1}
            field, (spot, land) = world.guide.field_at(moved), surveyed['stands']

            def paths(asked):
                """Where each throw's item goes, by the engine: thrown as the survey threw it."""
                out = [None] * len(asked)
                for item in {item for item, _, _ in asked}:
                    rows = [index for index, one in enumerate(asked) if one[0] == item]
                    for index, path in zip(rows, T.flights(world.root, origin, spot, land, surveyed['ways'][item], surveyed['tick'], [asked[index][1:] for index in rows])):
                        out[index] = path
                return out

            # A special by where it takes the feet, and not the bottom of the fighter's box, which the guide has it land by (frame_beam.landing) and which comes
            # to the top of a block no fighter gets onto: on Fox's course the side of one is 100 units, Peach's climb 101 by her box and 93 by her feet, and
            # of 4,320 ways of making it none did.
            (lift, special), attributes = F.climbing(world)[0], S.Attributes.load_or_calibrate(world)
            found = plans(field, track[0], volleys, {item: way[0] for item, way in surveyed['ways'].items()}, spots[None], moved,
                          args.count, args.pace, paths if args.catch else None, lift, min(special, attributes.special_rise or special),
                          tracks={slot: [tuple(row[slot]) for row in track[::EVERY]] for slot in moving}, cstick=origin.cstick,
                          leaps=thrown_by(field, kept.get('launches', {}).get(origin.id, ()), attributes.double_jump or 0.0), jump=attributes.double_jump or math.inf)
    args.output.write_text(json.dumps({'origin': origin.id, 'plans': found}) + '\n')
    for plan in found:
        print(json.dumps({'ticks': plan['ticks'], 'order': plan['order'], 'throws': [[throw['item'], throw['targets'], throw['at'], throw['caught'], len(throw['places'])] for throw in plan['throws']]}))


if __name__ == '__main__':
    main()
