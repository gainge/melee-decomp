#!/usr/bin/env python3
"""Search a course's orders of targets with the frame beam.

A tour run's orders are those its table has chains for, and they grow out
from the route it was seeded with: after an hour on Bowser's course every
one of its twenty-four orders took the upper targets, then the lower left,
then climbed to the right side, a third of the route in that one climb.
Moving a group of targets to another part of the route is a different
course to the controller, and nothing pays it for the first tries.

The frame beam needs no controller, and searching an order on the guide
alone it completes a course from its origin about as fast as a tour run's
first hour. So an order can simply be tried, and the question is which.

A model says what each order should take: the sum over its consecutive
targets of what the pair takes. A pair some searched route has taken costs
the fewest ticks it took. Any other costs what a fit to the pairs measured
(those of searches given up among them) says:
so many ticks a unit across, a unit up and a unit down between the two
targets (Ganondorf's first sixteen pairs gave 0.86, 0.81 and 0.13: a fall
is nearly free and nothing else is), less half the fit's error, so that
what is untried is seen a little hopefully. The order the model likes best
among those not yet searched is searched next. What the search finds is
learned, pair by pair, and the model is asked again.
The orders are few enough (ten targets, 3.6 million) to rank outright; an
order one swap away from a good one and three moves away from a better one
are the same to it, which no walk from neighbour to neighbour is.

An order shares its first targets with some route already searched and is
searched only from where they part, from the route it shares most with:
that route's inputs to the break are kept and the rest of the order is
searched from its state there (frame_beam --order), going by the ways to
each target of every route searched so far. That
first search is far from what the order is worth wherever a stretch of it
is new (a first search of the starting order itself went from 874 ticks to
734 on being searched once more along its own route), so an order within
reach of the best route is searched again along itself while that gains,
and only then compared: with the best route's own ticks, which is what it
has to beat. Judged on first searches against a first search of the kept
order, every new order lost, the kept order's stretches being the only ones
with refined ways to go by. A first search is given up at the first target
it breaks too late to come within reach even with every later pair going as
well as the model hopes, and what it had measured by then is learned.

The model prices an order as a sum over its pairs, and one thing a fighter
does is in no such sum: a move that breaks two targets. Ganondorf's up air
sweeps from in front of him over his head to behind, and on Bowser's course
it takes the third target on its way up and the second on its way down,
where every route had stopped to jab the second first. Searched in its own
order, a state that passes the second target by is behind from the tick
another breaks it; searched with the two swapped, the further target is
what every state makes for, the nearer falls to the same move, and the
search finds it unprompted. The two orders are level when both targets are
down and seventeen ticks apart at the target after, the fighter being lower
and sooner out of its move. So before the model's orders, each swap of two
targets next to each other is tried on its own stretch (--swaps): searched
from the break before the pair until the target after the pair breaks, and
judged there against the route, where the two courses are in one state
again. A swap ahead there is searched whole from where the orders part and
refined like any order. It is the cheapest question an order can be asked, a few minutes
each, and what it finds the model then knows the price of. --windows 3 asks
the same of every three targets next to each other, each of their other
orders on its own stretch: the frame beam's band asks it in one pass, at a
share of the beam to each way.

What it writes is the route of each order searched, a report, and
`best.json`: a first search of the best order, to be refined like any
route (frame_beam, trim) and compared with the refined route it started
from.
"""
import argparse
import itertools
import json
import math
import os
import pickle
import time
from pathlib import Path

import frame_beam as F
import geometry as G
import intercept as I
import route as R
import sim as S
import tidy
from dtm_intake import ROOT, require

ROUGH = 1.2             # a first search this far behind the best route is not searched again
CLOSE = 1.06            # nor a second this far
GAIN = 0.01             # nor any that gained less than this share of its ticks
FIRST = 0.9             # what a pair's ticks in a search given up are counted at: a first search's are generous
STUCK = 0.75            # a search given up no nearer its target than this share of where it began had not left the one before
AFAR = 40               # ticks from a press to a break past which the break was a projectile's (window_survey.REACH)
JOIN = 1.03             # a join hoped this far behind the best route is not searched
RUN = 4                 # targets at most in a run moved whole (segments)
THROW = 23              # ticks from a throw to acting again, standing (Peach's, by every item)
PASS = 25               # ticks a target taken in passing is counted to cost: a move's, on a way the fighter is going
SURVEY = 200            # ticks at least a pair asked about on its own stretch is given
EARLY = 0.05            # share of its ticks a shorter shared beginning must be expected to save for a search to begin from it
BACK = 60                         # ticks before the tick orders part at that a search may begin, where the fighter last stood
SHORTLIST = 24          # orders least by their pairs' sum among which a pick is the least through where the fighter stands
BESIDE = 12.0           # units apart at most two routes stood to break a target for the one's way on to be the other's
PACE = 1.0              # units a tick the guide is priced at with no route and nothing measured (frame_beam --pace)


class Apart:
    """The orders in `skip`, and those within `apart` of any of `others`: by the share of the pairs of
    targets the two orders take the other way round, or by beginning at the same target.

    Searches begun side by side with nothing learned each take the model's pick, and its picks one after
    another are one route with two targets changed about. A route that goes round the course the other
    way is no neighbour of it, and is never reached by moves from it once its pairs are learned: Mario
    on Marth's course was searched in thirty-odd orders over nine loops, all but one beginning at the
    low left."""

    def __init__(self, skip, others, apart):
        self.skip, self.apart = skip, apart
        self.places = [{slot: place for place, slot in enumerate(other)} for other in others]
        # (Taken out of ranked()'s walk at its first step: left to the whole orders, the walk went
        # through most of the ten factorial before it had its shortlist.)
        self.opens = frozenset(other[0] for other in others)

    def __contains__(self, order):
        if order in self.skip:
            return True
        pairs = len(order) * (len(order) - 1) / 2
        for places in self.places:
            if places[order[0]] == 0:
                # An opening is most of what a route's family is: on Marth's course three picks a third of
                # their pairs apart all began at the target beside the spawn, and none went round the
                # other way, where the soonest routes known go.
                return True
            turned = sum(1 for index, before in enumerate(order) for after in order[index + 1:] if places[before] > places[after])
            if turned < self.apart * pairs:
                return True
        return False


def ranked(slots, costs, count, skip=(), hopeful=False, width=0):
    """The `count` orders of the targets with the least estimates, least first, leaving out those in `skip`:
    a walk of every order that drops a beginning already costlier than the last whole order kept.
    `hopeful`: by what is hoped of each untried pair, with nothing added for what such pairs have cost over it.
    `width`: the beginnings kept at each length instead (beamed), where the walk would cut too few: on
    Luigi's course every pair costs about the same, and the walk took up to ninety minutes with the
    search's workers idle."""
    import heapq
    if width:
        return beamed(slots, costs, count, skip, hopeful, width)
    kept, slots = [], tuple(slots)

    def walk(order, left, total):
        if len(kept) == count and total >= -kept[0][0]:
            return
        if not left:
            if order not in skip:
                heapq.heappush(kept, (-total, order))
                if len(kept) > count:
                    heapq.heappop(kept)
            return
        before = order[-1] if order else None
        closed = getattr(skip, 'opens', frozenset()) if not order else frozenset()
        for cost, slot in sorted((costs.leg(before, slot, costs.start + total, hopeful), slot) for slot in left if slot not in closed):
            walk(order + (slot,), left - {slot}, total + cost)

    walk((), frozenset(slots), 0.0)
    return [order for _, order in sorted(kept, reverse=True)]


def beamed(slots, costs, count, skip, hopeful, width):
    """ranked() by the `width` least beginnings of each length: not every order, and bounded. With --joint a
    beginning grows by two targets at once as well, where one leg takes both (Costs.joint)."""
    import heapq
    slots = tuple(slots)
    closed = getattr(skip, 'opens', frozenset())
    levels = {0: [(0.0, ())]}
    for depth in range(len(slots)):
        level = levels.pop(depth, [])
        if depth:
            # One beginning of each order: a pair taken together and the same two a leg each.
            least = {}
            for total, order in level:
                least[order] = min(total, least.get(order, total))
            level = heapq.nsmallest(width, ((total, order) for order, total in least.items()))
        for total, order in level:
            before, since = order[-1] if order else None, costs.start + total
            for slot in slots:
                if slot in order or (not order and slot in closed):
                    continue
                levels.setdefault(depth + 1, []).append((total + costs.leg(before, slot, since, hopeful), order + (slot,)))
                if costs.joined and depth + 2 <= len(slots):
                    for other in slots:
                        if other == slot or other in order:
                            continue
                        both = costs.joint(before, slot, other, since, hopeful)
                        if both is not None:
                            levels.setdefault(depth + 2, []).append((total + both, order + (slot, other)))
    final = {}
    for total, order in levels.get(len(slots), []):
        final[order] = min(total, final.get(order, total))
    return [order for _, order in sorted((total, order) for order, total in final.items()) if order not in skip][:count]


def nearby(order):
    """Every order that takes one target of `order` out and puts it back at another place.

    The window a band searches is judged by a share of the beam and by what its targets alone say,
    and on Donkey Kong's course it judged level a change (the high middle target left for the way
    down from the top) that was worth ninety ticks in an order built round it. An order one move
    away is cheap to ask about outright when it parts late from a route already searched, has the
    whole beam, and is refined before it is judged."""
    order, out = tuple(order), set()
    for index, slot in enumerate(order):
        rest = order[:index] + order[index + 1:]
        out.update(rest[:place] + (slot,) + rest[place:] for place in range(len(order)))
    out.discard(order)
    return out


def segments(order):
    """Every order that turns a run of `order`'s targets about, or takes a run of a few out whole and
    puts it back at another place.

    Which way a part of a course is gone round is no one target's place in the order. On Samus's
    course the record goes up the left side and down it and Pichu's own best order down it and up,
    and each target of the record's order moved alone cost forty ticks: the two orders are no chain of
    single moves each better than the last."""
    order, out = tuple(order), set()
    for start in range(len(order)):
        for end in range(start + 2, len(order) + 1):
            out.add(order[:start] + order[start:end][::-1] + order[end:])
            if end - start <= RUN:
                rest = order[:start] + order[end:]
                out.update(rest[:place] + order[start:end] + rest[place:] for place in range(len(rest) + 1))
    out.discard(order)
    return out


def grafts(starts, routes, leg, joined):
    """The orders that go on from what a search given up had reached as a whole route does with the targets left, soonest
    hoped first: (the ticks hoped, the order, how many of the search's targets are kept, that search). `starts` are what each
    had reached (begun), `routes` as joins(), `leg` what a pair of targets is expected to take, `joined` as joins().

    A search given up is a beginning measured and an end that was not found, and its end says nothing against the beginning.
    joins() needs a route with the same targets broken from the same place, and a beginning no route has is the one
    worth going on from: a throw from the start had two targets down on Samus's course that the best route takes 450 ticks
    apart. Hoped at the search's ticks to there and what each leg after is expected to take."""
    found = {}
    for head in starts:
        for count in range(1, len(head[0]) + 1):
            begun, tick = tuple(head[0][:count]), head[1][count - 1]
            for tail in routes:
                rest = tuple(slot for slot in tail[0] if slot not in begun)
                candidate = begun + rest
                if candidate == tuple(tail[0]):
                    continue
                hoped = tick + sum(leg(before, after) for before, after in zip((begun[-1],) + rest, rest)) + 1
                if hoped < joined.get(candidate, math.inf) * (1 - GAIN):
                    found[candidate] = min(found.get(candidate, (math.inf,)), (hoped, candidate, count, head), key=lambda graft: graft[0])
    return sorted(found.values(), key=lambda graft: graft[:2])


def joins(routes, stands, joined):
    """The orders that join one searched route's way to some of its targets with another's way on from
    them, soonest hoped first: (the ticks hoped, the order, how many targets of the first route's are
    kept, that route, the other). `routes` are (order, breaks, path) of each route searched whole,
    `stands` where each one's fighter stood to each target by path, and `joined` what was hoped of each
    order the last time it was joined: it is joined again only for more.

    Two routes that have broken the same targets, the same one last and from the same place, are in
    one state of the course there, and what the later of them made of the rest is open to the sooner:
    hoped at the sooner's ticks to there and the later's from there on, both measured. An order is
    searched once and its ticks are those of the route it was begun from. On Zelda's course the order
    that ends on the right side's three targets from inside the beam was searched in the sixth round
    and came to 768; ten rounds on, another order's route stood where it had stood with seven
    targets down fifty ticks sooner, the model priced the order by the best each of its pairs had
    gone from anywhere, and it was not asked about again."""
    known, found = {}, {}
    for order, breaks, _ in routes:
        known[order] = min(known.get(order, math.inf), breaks[-1] + 1)
    for head in routes:
        for tail in routes:
            if str(head[2]) == str(tail[2]) or len(head[0]) != len(tail[0]):
                continue
            for count in range(1, len(head[0])):
                last = head[0][count - 1]
                if tail[0][count - 1] != last or set(tail[0][:count]) != set(head[0][:count]):
                    continue
                gain, took = tail[1][count - 1] - head[1][count - 1], tail[1][-1] + 1
                candidate = head[0][:count] + tail[0][count:]
                if (gain < GAIN * took or took - gain >= min(known.get(candidate, math.inf), joined.get(candidate, math.inf)) * (1 - GAIN)
                        or math.dist(stands[str(head[2])][last], stands[str(tail[2])][last]) > BESIDE):
                    continue
                # (Of two joins hoped the same, the one that keeps more of the first route: less to search.)
                found[candidate] = min(found.get(candidate, (math.inf,)), (took - gain, -count, candidate, head, tail), key=lambda join: join[:2])
    return [(hoped, candidate, -count, head, tail) for hoped, count, candidate, head, tail in sorted(found.values(), key=lambda join: join[:3])]


def known_sooner(found, asked, ticks, routes):
    """Whether a first search asked for one order came back as a route of another that a known route
    (its order, its break ticks, its path) already has as soon."""
    return tuple(found) != tuple(asked) and any(tuple(known[0]) == tuple(found) and known[1][-1] + 1 <= ticks for known in routes)


def begin(candidate, routes, starts, legs, start, route, took=None):
    """Where an order is searched from: a tick at which a searched route has broken some of the order's
    first targets, in its order, and that route. Of every such tick of every route in `routes` (each an
    order, its breaks and its path), the one from which the order is expected to finish soonest, `legs`
    being what the model makes of each of its pairs and `start` the tick the fighter first moves; the
    origin, by `route`, if that is soonest. (The route that shares most of the order's beginning is not
    it when that beginning is slow: a first search of long ago shares seven targets with an order whose
    refined routes share five, and has them a hundred and fifty ticks later.)

    Where no route searched whole begins as the order does for as long as a search given up did
    (`starts`: what each had reached, less its last target), the order is begun from what that search
    had reached. Its ticks there are a first search's, which the order's own from the origin would be
    too, and the model's hope of those pairs is no reason to spend that search again: every pick after
    an order given up at its fifth target would else break the same four first, a third of its search. But what whole
    routes have done is no hope: with `took` (what one of them took each of its pairs in, None for a pair none has), it is
    begun before a stretch of that search that they are quicker over. On Samus's course one of Peach's had four targets
    down by tick 218 as no route had, and then spent 285 on three that the best route takes in 60."""
    def together(known):
        return next((k for k, (a, b) in enumerate(zip(known[0], candidate)) if a != b), min(len(known[0]), len(candidate)))

    count, known = max(((together(known), known) for known in starts), key=lambda shared: shared[0], default=(0, None))
    if count > max(map(together, routes), default=0):
        chosen, reached = count, lambda shared: known[1][shared - 1] + sum(took[shared:count])
        for shared in range(count - 1, 0, -1) if took else ():
            if took[shared] is None:
                break
            if reached(shared) < reached(chosen) * (1 - EARLY):
                chosen = shared
        return known[1][chosen - 1], Path(known[2])
    # The soonest any route has the order's first `count` targets down, in turn, for each count.
    soonest = {0: (0, str(route) if route else '')}
    for known in routes:
        for count in range(1, together(known) + 1):
            soonest[count] = min(soonest.get(count, (math.inf, '')), (known[1][count - 1], str(known[2])))
    # From the longest beginning shared, unless a shorter one is expected to have the same targets down
    # sooner by a margin. The expectation is the model's pairs, each the best it has ever gone from
    # wherever, and without the margin it sends every search back to the first target: on Yoshi's
    # course a route had the first target thirteen ticks sooner than the refined best, which had spent
    # them on where it stood for the climb, and every move and pick of a round began there, searched
    # the climb again at a first search's beam, and came in five to fifteen percent behind.
    chosen = max(soonest)
    for count in sorted(soonest, reverse=True)[1:]:
        if max(soonest[count][0], start) + sum(legs[count:chosen]) < max(soonest[chosen][0], start) * (1 - EARLY):
            chosen = count
    tick, path = soonest[chosen]
    return tick, Path(path) if path else None


def stranded(rows, order, moved):
    """(target, ticks spent) where a search was given up at a target it could not leave, from its log's rows; None
    where it was given up on the way to the next.

    Either it came no nearer the next target than it began, as at the foot of the shaft on Samus's course, or no
    state of its ever stood after the break: every one fell from there. Nearness alone does not say that. A last
    jump off no ground is headway by the guide for as long as it rises, as under the ledge on Ness's course."""
    late = next((row for row in reversed(rows) if row['event'] == 'late'), None)
    since = late and next((row['tick'] for row in rows if row['event'] == 'stage' and row['stage'] == late['stage'] - 1), None)
    if since is None or late['stage'] < 2 or late.get('why') not in ('patience', 'dead'):
        return None
    first, least = late.get('headway') or (0.0, 0.0)
    fell = not any(row['event'] == 'sound' and row['stage'] >= late['stage'] - 1 for row in rows)
    return (order[late['stage'] - 2], FIRST * (late['tick'] - max(since, moved))) if fell or least > STUCK * first > 0.0 else None


class Costs:
    """What each pair of consecutive targets is expected to take, in ticks (`None` stands for the place the
    fighter first moves from). A pair a route searched whole has taken costs the fewest ticks it took. Any
    other costs what a fit to every pair measured gives it: so much a unit across, so much a unit up and so much a
    unit down between the two, less MARGIN of the fit's error, so that what is untried is seen a little
    hopefully. A fighter's climb and its fall are far from the same price, and until there are pairs
    enough to fit, guide distance at the starting route's pace stands in, which knows walls and prices
    both alike.

    A pair measured only in a search that was given up (`rough`) is no better known than that: what it
    took there is what it took from wherever that order had left the fighter, on a first search, and the
    fit's figure stands if it is the smaller.

    A target that moves is where it is when the fighter comes to it. Given the course's track of its
    targets, a pair with such a target is priced by where the target will be at the tick the order
    reaches it, and what the pair took in a route counts only for an order that finds the target about
    where that route found it: the best route on Donkey Kong's course ends on a target that rises and
    falls ninety units every 300 ticks, takes it with the target beside it in twelve ticks, and an order
    that came to the pair a hundred ticks sooner would find it sixty units lower.

    Where it is is not all: a target that moves may be out of reach for much of its cycle. On
    Ganondorf's course nine targets move and six are inside the walls only for a window (the first
    until tick 174); priced by how far away it would be, a target behind a wall was a long walk and not a
    wait, and the first round put a target that leaves at 241 after one open all the while. Given the
    window survey (`phased`), a pair to such a target is priced by the phases it breaks in: the way to
    a phase's places, the ticks from the press there to the break, and the wait until that phase comes
    if the break would fall before it; a phase with no places is no way at all."""
    ENOUGH, MARGIN, LEAST, ALIKE, APART = 8, 0.5, 5.0, 10.0, 4.0
    ELSEWHERE = 24.0    # units between two places a target was broken from past which the way on from one says nothing of the other's
    GRID = 16.0             # the grain firing places are kept at
    KNOWN, UNDER = 3, 0.5   # pairs from a target that make a floor for the rest, and how far under it a hope must be to be raised

    def __init__(self, distance, pace, spots, track=None):
        # With no route to have made a pace (`None`), the pace is what the pairs measured make over their
        # guide distance, and a unit a tick until one is: it scales every hope alike, and the first order
        # picks by the guide's distances alone.
        self.distance, self.pace, self.spots, self.taken, self.fitted = distance, pace or PACE, spots, {}, None
        self.paced = pace is None
        self.rough = {}
        self.least = {}     # for a pair a search gave up on: the ticks it had spent on it by then
        self.stuck = {}     # and where its fighter had stood to the first of the two as it broke it, from the target: {pair: [(across, up)]} (spent)
        self.left = {}      # for a target a search gave up at without having come any nearer the next: the same, for every pair from it
        self.floors = {}    # for a target with KNOWN pairs from it measured: the least any of them has taken (fit)
        self.arrivals = {}  # the same of the pairs into a target (fit)
        self.track, self.start = track, 0
        self.short = 0.0    # what a pair no searched route has taken has cost over its hoped figure, so far (calibrate)
        self.moving = set() if track is None else {
            slot for slot in track[0] if any(math.dist(track[tick][slot], track[0][slot]) > 1.0 for tick in range(0, len(track), 10))}
        self.times = {}     # for a pair with a target that moves: each (ticks, the tick its leg began, the tick it ended) measured
        self.pinned = {}    # and where its fighter had stood to that target as it broke it, from the target: {slot: [(across, up)]} (trapped)
        self.offsets = {}   # where a fighter has stood to each target as it broke, from the target: {slot: [(across, up)]}
        self.where = {}     # a pair's measurements with where the fighter stood at each end: {(before, after, rough): [(ticks, place, place)]}
        self.legs = {}      # the same between stands: {(before, after, rough): [(ticks, offset, offset, began, ended)]} (chain)
        self.fired, self.cleared, self.commit = {}, {}, 0.0   # places a projectile breaks each target from, and the ticks firing one takes (fire)
        self.windows, self.cached = {}, {}  # {target: (period, step, {phase: [(x, y, ticks)]})} (phased), and its legs as priced
        self.around = None  # (x, y) -> the guide's distance to a place from where the fighter first moves (phased)
        self.landed = {}    # {(target, tick): the place windowed() took it from, for a break at that tick}
        self.intercept = None   # when a fighter can first meet each target that moves (intercept.py), in place of the fit for those
        self.met_pace = None    # the pace it is asked at: by the legs of the routes learned (timed), else the fighter's speed
        self.speed = None
        self.timed = []         # (target, x, y, the tick its leg began, its ticks) of each leg learned
        self.joined = False     # two targets that pass each other priced as one leg where they do (joint)

    def place(self, slot, tick):
        """Where a target is at a tick, if it moves and the tick is known; else where it was when it broke."""
        if slot in self.moving and tick is not None:
            return self.track[min(int(tick), len(self.track) - 1)][slot]
        return self.spots[slot]

    def stands(self, slot, tick=None):
        """Where a fighter may stand to a target as it breaks: each place one has, as far from where the
        target is now; the target's own place if none has broken it. (`None`: where the fighter starts.)

        A pair is a way between two places a fighter stands, and those are not the targets. On Donkey
        Kong's course a target hangs fifteen units under a platform the climb goes along and is broken
        from the platform; between the targets it stood a hundred and seventy units below the next,
        and an order that took it in passing was priced as a climb of that."""
        x, y = self.place(slot, tick)
        return [(x + across, y + up) for across, up in self.offsets.get(slot, ())] or [(x, y)]

    def fire(self, shots, commit, behind=None):
        """The places a projectile is known to break each target from ({(x, y, target): ticks}, a survey's
        or a search's own) and the ticks the fighter is held by firing one; `behind` those good once
        another target is broken ({(x, y, target): (ticks, mask)}).

        A pair is priced by how far apart its targets are, and a target taken by a shot is taken from
        wherever the shot is fired: beside the target before it, or on the way to the one after. Its
        pair in is then the way to the firing place and the firing, and its pair out begins there. An
        order that takes a far target early by a shot is otherwise never the model's pick, whatever
        the shots known."""
        self.commit, places = commit, {}
        for (x, y, slot), ticks in shots.items():
            # One place to a square of GRID: a pair's hope is the least over every pair of places.
            key = (slot, round(x / self.GRID), round(y / self.GRID))
            if key not in places or ticks < places[key][2]:
                places[key] = (x, y, ticks)
        self.fired = {}
        for (slot, _, _), (x, y, ticks) in places.items():
            self.fired.setdefault(slot, []).append((x, y))
        # A projectile ends on the first target in its way. A pair knows only the target before: a shot
        # from behind that one target is the pair's, and one from behind any other is no pair's.
        self.cleared = {}
        for (x, y, slot), (ticks, mask) in (behind or {}).items():
            if mask & mask - 1 == 0:
                self.cleared.setdefault((mask.bit_length() - 1, slot, round(x / self.GRID), round(y / self.GRID)), (x, y))

    def shots(self, before, after):
        """The places a projectile breaks `after` from once `before` is broken."""
        return self.fired.get(after, []) + [place for (blocker, slot, _, _), place in self.cleared.items() if blocker == before and slot == after]

    @staticmethod
    def span(start, end):
        (ax, ay), (bx, by) = start, end
        return [abs(bx - ax), max(0.0, by - ay), max(0.0, ay - by), 1.0]

    def features(self, before, after, since=None, tick=None):
        return self.span(self.place(before, since), self.place(after, tick))

    def learn(self, order, breaks, first, stood=None):
        """A route searched whole: what each of its pairs took and, given where its fighter stood as each
        target broke (`stood`, with `None` for where it first moved from), where it stood to each."""
        self.start = first
        for slot, tick in zip(order, breaks) if stood else ():
            x, y = self.place(slot, tick)
            offset = (stood[slot][0] - x, stood[slot][1] - y)
            if all(math.dist(offset, other) > self.APART for other in self.offsets.get(slot, ())):
                self.offsets.setdefault(slot, []).append(offset)
        for before, after, since, tick in zip((None,) + tuple(order), order, (first,) + tuple(breaks), breaks):
            self.took(before, after, tick - since, at=(since, tick), where=stood and (stood[before], stood[after]))
            if stood and tick > since:
                self.timed.append((after, *stood[before], since, tick - since))
        self.fit()

    def took(self, before, after, ticks, rough=False, at=None, where=None):
        known = self.rough if rough else self.taken
        known[before, after] = min(known.get((before, after), ticks), ticks)
        if at is not None and (before in self.moving or after in self.moving):
            self.times.setdefault((before, after, rough), []).append((ticks, *at))
        if where:
            self.where.setdefault((before, after, rough), []).append((ticks, *where))
            if at is not None:
                began, ended = at
                (ax, ay), (bx, by) = self.place(before, began), self.place(after, ended)
                self.legs.setdefault((before, after, rough), []).append(
                    (ticks, (where[0][0] - ax, where[0][1] - ay), (where[1][0] - bx, where[1][1] - by), began, ended))

    def alike(self, before, after, since, rough=False):
        """The fewest ticks a pair with a target that moves took in a measurement that found it about
        where a leg that begins at `since` would, or None: a pair is measured once for each place a
        route came on its target, and the least of them all belongs to one of those places."""
        found = [ticks for ticks, began, ended in self.times.get((before, after, rough), ())
                 if math.dist(self.place(before, since), self.place(before, began)) <= self.ALIKE
                 and math.dist(self.place(after, since + ticks), self.place(after, ended)) <= self.ALIKE]
        return min(found, default=None)

    def fit(self):
        self.cached, self.landed = {}, {}   # (legs priced by the fit and pace there were)
        if self.intercept is not None:
            self.met_pace = self.intercept.calibrate(self.timed) or self.speed
        # Pairs measured only in a first search are fitted to as well: each is more than its pair is
        # worth, and together they are most of what is known of a unit across, up and down. Fitted to
        # the pairs of whole searches alone, ten of them on Donkey Kong's course, a unit up came out at
        # under half a unit across, and every order the model liked ended in a climb.
        known = {**{pair: (ticks, True) for pair, ticks in self.rough.items()},
                 **{pair: (ticks, False) for pair, ticks in self.taken.items()}}
        # The least any pair from each target has been seen to take (or to have spent before it was given
        # up), once enough are known to say it of the target and not of where they went (bound).
        seen, into = {}, {}
        for (before, after), ticks in [*((pair, ticks) for pair, ticks in self.least.items() if self.spent(*pair) == ticks), *((pair, least) for pair, (least, _) in known.items())]:
            row, column = seen.setdefault(before, {}), into.setdefault(after, {})
            row[after] = ticks if (before, after) in known else max(row.get(after, 0.0), ticks)
            column[before] = ticks if (before, after) in known else max(column.get(before, 0.0), ticks)
        self.floors = {before: min(row.values()) for before, row in seen.items() if len(row) >= self.KNOWN}
        self.arrivals = {after: min(column.values()) for after, column in into.items() if len(column) >= self.KNOWN}
        if self.paced and known:
            covered = sum(self.distance[pair] for pair in known if pair in self.distance)
            self.pace = max(F.PACE, covered / max(1.0, sum(ticks for pair, (ticks, _) in known.items() if pair in self.distance)))
        if len(self.taken) < self.ENOUGH:
            return
        import numpy
        rows, ticks = [], []
        for pair, (least, rough) in known.items():
            stood = self.where.get((*pair, rough))
            if stood:
                # Between where the fighter stood, for each route that measured the pair.
                for taken, start, end in stood:
                    rows.append(self.span(start, end))
                    ticks.append(taken)
            else:
                # A pair with a target that moves: a row for each place it was measured at.
                for taken, began, ended in self.times.get((*pair, rough), [(least, None, None)]):
                    rows.append(self.features(*pair, began, ended))
                    ticks.append(taken)
        rows, ticks = numpy.array(rows), numpy.array(ticks, float)
        weights = numpy.linalg.lstsq(rows, ticks, rcond=None)[0]
        error = float(numpy.sqrt(numpy.mean((rows @ weights - ticks) ** 2)))
        self.fitted = ([float(weight) for weight in weights], error)

    def tried(self, before, after, since=None):
        """What a pair took in a route searched whole, if one took it and (for a target that moves) found
        it about where a leg that begins at `since` would."""
        if since is not None and (before in self.moving or after in self.moving):
            return self.alike(before, after, since)
        return self.taken.get((before, after))

    def phased(self, windows):
        """The window survey's places for each target that moves ({target: {'period', 'step', 'phases'}}),
        kept at GRID, the least ticks at each."""
        for slot, entry in windows.items():
            phases = {}
            for phase, places in entry['phases'].items():
                kept = {}
                for x, y, ticks in places:
                    key = (x - x % self.GRID + self.GRID / 2, y - y % self.GRID + self.GRID / 2)
                    if self.around is not None and math.isinf(self.around(*key)):
                        continue
                    kept[key] = min(ticks, kept.get(key, ticks))
                phases[phase] = [(x, y, ticks) for (x, y), ticks in kept.items()]
            self.windows[slot] = (entry['period'], entry['step'], phases)
        self.cached = {}

    def travel(self, start, end):
        """Ticks to go from one place to another: by the fit, or at the pace until there is one; and never
        less, at the pace, than how much further one is than the other from where the fighter first moves,
        round the walls (`around`). The survey places a fighter wherever there is open air: on
        Ganondorf's course a target behind a wall breaks from places beyond it, a straight line from the
        floor and no way at all for a fighter that starts inside."""
        if self.fitted is None:
            ticks = math.dist(start, end) / self.pace
        else:
            weights, error = self.fitted
            ticks = max(0.0, sum(weight * value for weight, value in zip(weights, self.span(start, end))) - self.MARGIN * error)
        if self.around is not None:
            ticks = max(ticks, abs(self.around(*end) - self.around(*start)) / self.pace)
        return ticks

    def windowed(self, start, after, since):
        """Ticks from `start` at tick `since` to the break of `after`, a target that moves, by the phases of its
        cycle it breaks in (phased): soonest phase first, and none past the best so far."""
        key = (round(start[0]), round(start[1]), after, round(since))
        if key in self.cached:
            best, place = self.cached[key]
            self.landed[after, round(since + best)] = place
            return best
        period, step, phases = self.windows[after]

        def until(phase):
            wait = (phase * step - since) % period
            return 0.0 if wait > period - step else wait

        best, place = math.inf, None
        for phase in sorted(phases, key=until):
            if until(phase) >= best:
                break
            for x, y, ticks in phases[phase]:
                total = self.travel(start, (x, y)) + ticks
                if total >= best:
                    continue
                late = (phase * step - (since + total)) % period
                total += 0.0 if late > period - step else late
                if total < best:
                    best, place = total, (x, y)
        self.cached[key] = (best, place)
        self.landed[after, round(since + best)] = place
        return best

    def left_from(self, before, since):
        """Where a fighter may stand as a target that moves breaks at `since` (phased): the place the leg to it
        was priced to, else the places of the phase it is in, at a coarser grain; None for one not surveyed.
        Its own place then is no stand: on Ganondorf's course a target is often behind a wall a tick before it
        comes in reach. Nor is every place of the phase: some are behind the wall too, where the survey put
        the fighter and none can go, and a leg that began there went on behind it."""
        if before not in self.windows or since is None:
            return None
        if (before, round(since)) in self.landed:
            return [self.landed[before, round(since)]]
        period, step, phases = self.windows[before]
        places = phases.get(int(since) % period // step)
        if not places:
            return None
        kept = {}
        for x, y, _ in places:
            kept.setdefault((x - x % (2 * self.GRID), y - y % (2 * self.GRID)), (x, y))
        return list(kept.values())

    def hoped(self, before, after, since=None):
        """What the fit says of a pair, whatever it has taken: the least over where a fighter has stood to
        each of its targets, less MARGIN of the fit's error; guide distance at the pace until there is a fit."""
        left = self.left_from(before, since)
        met = self.met(after, left or self.stands(before, since), since)
        if met is not None:
            return met
        if after in self.windows and since is not None:
            return min(self.windowed(start, after, since) for start in (left or self.stands(before, since)))
        if left is not None:
            return min(self.travel(start, end) for start in left for end in self.stands(after))
        if self.fitted is None:
            plain = self.distance[before, after] / self.pace
            if not self.shots(before, after) and not self.fired.get(before):
                return plain
            # By a shot, as the crow flies at the pace: the guide's distances are between the targets.
            starts = self.stands(before, since) + self.fired.get(before, [])
            return min([plain] + [math.dist(start, end) / self.pace + self.commit for start in starts for end in self.shots(before, after)]
                       + ([min(math.dist(start, end) for start in self.fired[before] for end in self.stands(after)) / self.pace]
                          if self.fired.get(before) else []))
        weights, error = self.fitted
        timed = since is not None and (before in self.moving or after in self.moving)

        def fitted(tick):
            starts = self.stands(before, since) + self.fired.get(before, [])
            ends = [(end, 0.0) for end in self.stands(after, tick)] + [(end, self.commit) for end in self.shots(before, after)]
            return min(sum(weight * value for weight, value in zip(weights, self.span(start, end))) + held
                       for start in starts for end, held in ends) - self.MARGIN * error

        # A target that moves: where it will be when the leg ends, which is the leg's own length on.
        return fitted(since + max(self.LEAST, fitted(since))) if timed else fitted(None)

    def met(self, after, starts, since):
        """The least ticks from any of `starts` at `since` until `after` can first be broken where it will be
        (intercept); None where it is not sought so."""
        if self.intercept is None or since is None or not self.intercept.covers(after, int(since)):
            return None
        found = [ticks for ticks in (self.intercept.ticks(after, x, y, int(since), self.met_pace) for x, y in starts) if ticks is not None]
        return min(found) if found else None

    def joint(self, before, one, other, since, hopeful=False, starts=None):
        """What a leg from `before`'s break at `since` that breaks `one` and `other` by one move is expected
        to take (--joint): from where a fighter stands to `before` (or `starts`), until both are where one move takes them
        and it can be there (intercept.joint); and what untried pairs have cost over hope, unless `hopeful`.
        None where they are not sought so, or never pass each other.

        On Luigi's course the routes kept take four pairs of targets by one move each, a shot or a strike
        between two that pass each other; priced a target at a time, the pair is the way to the first and
        on to the second from where it is then, and an order is never asked for the moment they pass."""
        if not self.joined or self.intercept is None or since is None or \
                not self.intercept.covers(one, int(since)) or not self.intercept.covers(other, int(since)):
            return None
        starts = starts or self.left_from(before, since) or self.stands(before, since)
        found = [ticks for ticks in (self.intercept.joint(one, other, x, y, int(since), self.met_pace) for x, y in starts) if ticks is not None]
        return min(found) + (0.0 if hopeful else self.short) if found else None

    def spent(self, before, after):
        """What a search spent on a pair before giving it up, where every place the first target is known to break from is about
        where that search had broken it from; else nothing is known against it. On Kirby's course a search that broke
        target 1 from the right of its wall gave up on the way to 8, a few steps from the ledge on its left, and an order
        that takes 1 from that ledge was held to the ticks of the way round: given up before its first target."""
        stuck = self.stuck.get((before, after))
        if stuck and any(all(math.dist(offset, other) > self.ELSEWHERE for other in stuck) for offset in self.offsets.get(before, ())):
            return self.LEAST
        return self.least.get((before, after), self.LEAST)

    def trapped(self, slot):
        """What a search spent at a target it could not leave, on the same terms as spent(): from where it had broken it. On Samus's
        course one that broke target 5 from under the course fell from there, and every way on from 5 was held to its 360
        ticks for a fighter that breaks it by a throw from 98 units to the left and is off again in nine."""
        pinned = self.pinned.get(slot)
        if pinned and any(all(math.dist(offset, other) > self.ELSEWHERE for other in pinned) for offset in self.offsets.get(slot, ())):
            return 0.0
        return self.left.get(slot, 0.0)

    def bound(self, before, after, hoped):
        """The least a pair no route has taken is taken to cost, given what is hoped of it: what a search
        spent on it before giving it up, or at its first target without getting nearer; and the least
        any pair from that target has taken, where the hope is under half of that.

        The fit prices a pair by how far apart its targets are, and from the foot of the shaft on
        Samus's course nothing is near: four pairs from it had taken 240 ticks and more, and the next
        was hoped at 120 because its target hangs a hundred units overhead. A search that does get
        out teaches the model one pair, at a search a pair.

        So too of the target the pair goes to, and the least any pair into it has taken. On Zelda's
        course every way to the high target is one tight climb from the side, and the pairs into it
        had taken 190 ticks and more from wherever they began; untried ones were hoped at a hundred,
        and the model's picks were every order with a new way into it, 60 to 200 ticks over."""
        least = max(self.spent(before, after), self.trapped(before))
        floor = max(self.floors.get(before, 0.0), self.arrivals.get(after, 0.0))
        return max(least, floor) if hoped < self.UNDER * floor else least

    def leg(self, before, after, since=None, hopeful=False):
        """What a pair is expected to take; `since` is the tick its leg begins at, which matters to a
        pair with a target that moves. A pair no searched route has taken costs its hoped figure and,
        unless `hopeful`, what such pairs have cost over theirs so far (calibrate)."""
        timed = since is not None and (before in self.moving or after in self.moving)
        taken = self.tried(before, after, since)
        if taken is not None:
            return taken
        hoped = self.hoped(before, after, since)
        least = self.bound(before, after, hoped)
        rough = self.alike(before, after, since, True) if timed else self.rough.get((before, after))
        if rough is not None:
            # What a search spent on a pair before giving it up bounds only a pair nothing has taken:
            # where another search did take it, from wherever it stood, the pair is known to go in that.
            least = min(least, rough)
        # (What untried pairs have cost over hope is not owed by one that has been measured, in a search
        # given up or on a stretch of its own.)
        return max(least, min(hoped, hoped if rough is None else rough)) + (0.0 if hopeful or rough is not None else self.short)

    def estimate(self, order, hopeful=False):
        """The pairs' ticks along an order, from the tick the fighter first moves; with --joint, two targets
        in a row by one leg where that is sooner."""
        order = tuple(order)
        totals, befores = [0.0] + [math.inf] * len(order), (None,) + order
        for index, after in enumerate(order):
            total = totals[index]
            since = self.start + total
            totals[index + 1] = min(totals[index + 1], total + self.leg(befores[index], after, since, hopeful))
            if index + 1 < len(order):
                both = self.joint(befores[index], after, order[index + 1], since, hopeful)
                if both is not None:
                    totals[index + 2] = min(totals[index + 2], total + both)
        return totals[-1]

    def ticks(self, order, hopeful=False):
        """The ticks a route in an order is expected to take, as a route's are counted: from the origin,
        through the tick its last target breaks. (An estimate is the pairs alone, from the tick the
        fighter first moves.)"""
        return self.start + self.estimate(order, hopeful) + 1

    def chain(self, order, hopeful=False):
        """The ticks a route in an order is expected to take, reckoned through where the fighter stands
        to each target: the least over every choice of a stand at each (one of those a fighter has
        broken it from), a pair costing what a route took between those two stands, or what the fit
        says of the way between them.

        What a pair takes depends on where the fighter is at each end of it, and a pair measured once
        is measured between one such two. On Donkey Kong's course the target under the left platform
        was broken from below by the routes that came to it from the floor, which then spend forty-seven
        ticks on a special to reach the platform for the next target: ninety ticks for the pair. A
        route that comes to it along the platform breaks it from above and is already where the next
        target is taken from, and priced at ninety the order that does so was never worth a search."""
        stands = {slot: self.offsets.get(slot) or [(0.0, 0.0)] for slot in order}
        stands[None] = [(0.0, 0.0)]
        reached = {0: 0.0}          # {the stand at the target before: the least ticks to have broken it from there}
        earlier = None              # the same, a target further back (--joint: two targets by one leg from there)
        befores = (None, None) + tuple(order)
        for index, (before, after) in enumerate(zip((None,) + tuple(order), order)):
            moving = before in self.moving or after in self.moving
            onward = {}
            for i, total in reached.items():
                since = self.start + total
                (ax, ay), (ox, oy) = self.place(before, since), stands[before][i]
                for j, (px, py) in enumerate(stands[after]):
                    def match(rough):
                        found = [ticks for ticks, left, arrived, began, ended in self.legs.get((before, after, rough), ())
                                 if math.dist(left, (ox, oy)) <= self.APART and math.dist(arrived, (px, py)) <= self.APART
                                 and (not moving or (math.dist(self.place(before, since), self.place(before, began)) <= self.ALIKE
                                                     and math.dist(self.place(after, since + ticks), self.place(after, ended)) <= self.ALIKE))]
                        return min(found, default=None)
                    cost = match(False)
                    if cost is None:
                        met = self.met(after, [(ax + ox, ay + oy)], since)
                        if met is not None:
                            cost = met
                        elif after in self.windows or before in self.windows:
                            # (Its places are where the fighter stands to it, in each phase.)
                            cost = self.hoped(before, after, since)
                        elif self.fitted is None:
                            cost = self.distance[before, after] / self.pace
                        else:
                            weights, error = self.fitted
                            def fitted(tick):
                                bx, by = self.place(after, tick)
                                span = self.span((ax + ox, ay + oy), (bx + px, by + py))
                                return sum(weight * value for weight, value in zip(weights, span)) - self.MARGIN * error
                            cost = fitted(since + max(self.LEAST, fitted(since))) if moving else fitted(None)
                        rough = match(True)
                        least = self.bound(before, after, cost)
                        cost = max(least if rough is None else min(least, rough), min(cost, cost if rough is None else rough))
                        cost += 0.0 if hopeful or rough is not None else self.short
                    if total + cost < onward.get(j, math.inf):
                        onward[j] = total + cost
            if earlier is not None and self.joined:
                # Two targets by one leg: `before` and `after` together, from where the fighter stood to the one before both.
                first = befores[index]
                for i, total in earlier.items():
                    since = self.start + total
                    (ax, ay), (ox, oy) = self.place(first, since), stands[first][i]
                    both = self.joint(first, before, after, since, hopeful, starts=[(ax + ox, ay + oy)])
                    if both is None:
                        continue
                    for j in range(len(stands[after])):
                        if total + both < onward.get(j, math.inf):
                            onward[j] = total + both
            earlier, reached = reached, onward
        return self.start + min(reached.values()) + 1

    def untried(self, order):
        """The pairs of an order that no searched route has taken."""
        pairs, tick = [], float(self.start)
        for before, after in zip((None,) + tuple(order), order):
            if self.tried(before, after, tick) is None:
                pairs.append((before, after))
            tick += self.leg(before, after, tick)
        return pairs

    def calibrate(self, records):
        """Learn from the orders searched what a pair no route had taken costs over its hoped figure:
        `records` are (an order, the ticks it came to, its pairs that were untried when it was picked).

        Hope is how the model finds an order nobody has tried, and unchecked it is all the model
        finds. On Donkey Kong's course its six picks were hoped at 615 to 645 ticks and came to 685
        to 784 or were given up, the one kept among them; meanwhile orders put together from pairs
        that refined routes had taken, priced at what those took, stood two hundred places down the
        ranking at estimates under the best route's. An untried pair is charged the mean of what
        untried pairs have fallen short by: each order's ticks over what it would be hoped at now,
        with the pairs that were untried then priced by the fit as it stands."""
        short = []
        for order, came, pairs in records:
            total, pairs = 0.0, set(map(tuple, pairs))
            for before, after in zip((None,) + tuple(order), order):
                since = self.start + total
                total += max(self.LEAST, self.hoped(before, after, since)) if (before, after) in pairs else self.leg(before, after, since, True)
            if pairs:
                short.append((came - (self.start + total + 1)) / len(pairs))
        self.short = max(0.0, sum(short) / len(short)) if short else 0.0

    def deadlines(self, order, bound):
        """The tick by which each of an order's targets must be broken for it to finish by `bound` at all,
        every pair after it going as well as it ever has (or as is hoped)."""
        legs, tick = [], float(self.start)
        for before, after in zip((None,) + tuple(order), order):
            legs.append(self.leg(before, after, tick, True))
            tick += legs[-1]
        out, left = [], 0.0
        for cost in reversed(legs):
            out.append(math.floor(bound - left))
            left += cost
        return out[::-1]


def throwing(guide, surveyed, slots, pace, tick):
    """passing()'s `throw`: (target, x, y, tick) to the ticks a fighter there gives up to break a target that stands still by
    an item it has yet to come by (`surveyed`: a course's of Vocabulary.throws): the way to a floor and from it to where the
    item is thrown, as far again back to its own way, and the pull and the throw. Not the flight, which waits for nobody."""
    dear = {item: way[0] for item, way in surveyed['ways'].items()}
    field = guide.field_at(tick)
    tables = F.thrown_ways(field, surveyed['items'], dear, slots, {slot: pace for slot in slots}, flight=False)

    def throw(slot, x, y, tick):
        table, cell = tables.get((0, slot)), field.open_cell(x, y)
        return math.inf if table is None or cell is None else 2.0 * table[cell] - min(dear.values()) + THROW

    return throw


def passing(order, breaks, places, reach, hoped, away=None, throw=None, moved=0):
    """The moves of one target that a route's own path speaks for, most to gain first: [(ticks hoped
    saved, the order with the target moved, the target, the target it is taken on the way to, the tick
    the path first has it in reach)].

    A sum of pairs prices a target by the way to it from the one before, and a target that can be had
    for one move on a way the fighter is going anyhow costs it a way of its own: on Samus's course
    Pichu's sixth target is beside the crossing from the left of the course to the right, and every
    order searched in three loops began with it. A route already searched says where its fighter went,
    and the vocabulary where each target breaks from (`reach`: {(x, y, target): (ticks, the targets
    that must be gone first)}); where the two meet on another target's leg, the target is asked for
    there. What is hoped saved is the target's own leg and the next, less the way between the two
    about it (`hoped`) and the move, so the targets a route is longest in coming to are asked about
    first.

    A path seldom crosses such a place by itself, and one a few steps off it says as much: with
    `away` (the ticks from a place at a tick to where a target breaks from, by the walls, and the break),
    a target is also had for the way there and back. On Kirby's course Bowser turns down a shaft two
    steps short of the ledge he hits target 1 from through its wall, and went 230 ticks round for it.

    With `throw` (the ticks from a place at a tick to come by an item, throw it at a target and be back), a target far
    out of the way is had for as much: the item flies while the fighter goes on. No sum of pairs says so, where a target
    is a place to go to and to go on from.

    `moved`: the tick the fighter first moves. What the course holds it for before that is spent whichever target is first."""
    found = {}
    for index, slot in enumerate(order):
        start = breaks[index - 1] if index else moved
        after = order[index + 1] if index + 1 < len(order) else None
        spent = (breaks[index + 1] if after is not None else breaks[index]) - start
        direct = hoped(order[index - 1] if index else None, after) if after is not None else 0.0
        for leg, goal in enumerate(order):
            if leg in (index, index + 1):
                continue
            gone = sum(1 << other for other in order[:leg] if other != slot)
            cost, at = math.inf, None
            for tick in range(breaks[leg - 1] if leg else moved, breaks[leg]):
                x, y = places[min(tick, len(places) - 1)]
                move = reach.get((round(x / F.SHOT) * F.SHOT, round(y / F.SHOT) * F.SHOT, slot))
                if move is not None and not move[1] & ~gone:
                    cost, at = PASS, tick
                    break
                aside = max(PASS, 2.0 * away(slot, x, y, tick)) if away is not None else math.inf
                aside = min(aside, throw(slot, x, y, tick)) if throw is not None else aside
                if aside < cost:
                    cost, at = aside, tick
            if at is not None:
                rest = [other for other in order if other != slot]
                candidate = tuple(rest[:rest.index(goal)] + [slot] + rest[rest.index(goal):])
                saved = spent - direct - cost
                if saved > found.get(candidate, (0.0,))[0]:
                    found[candidate] = (saved, candidate, slot, goal, at)
    return sorted(found.values(), key=lambda row: -row[0])


def measure(session, world, pads, lift=None):
    """A route's order and break ticks, the tick it first moves, the guide distances between every two
    targets (and from where it first moves to each) with the pace it makes over them, where each
    target is when it breaks (`None`: where the fighter first moves from), where every target is
    on each tick of the neutral run, and where the fighter is as each target breaks. With `lift`
    (frame_beam.climbing), the distances are a standing fighter's that can climb only so high.

    With no route (`pads` None), the course's own: every target in turn of its slot, no breaks,
    the fighter's place where it first takes input and no pace (`None`): there is nothing to have
    made one over."""
    with world.root.keep() as walker:
        guide = S.Guide.along(walker, pads or (), world.track, world.guide)
    guide.lift = lift
    if pads is None:
        with world.root.keep() as walker:
            state, moved = walker.state, 0
            while state['input_disabled'] and moved < len(world.track):
                state, moved = walker.step((world.origin.neutral(),)), moved + 1
            place = tuple(state['position'])
        order, breaks, places = sorted(world.track[0]), [], {moved: place}
    else:
        with world.root.keep() as walker:
            order, breaks, places, *_ = F.breaks_of(walker, pads)
        with world.root.keep() as walker:
            # The course holds the fighter still at first; its first leg is timed from when it takes input.
            moved = next((tick for tick, pad in enumerate(pads) if not walker.step((pad,))['input_disabled']), 0)

    def reach(slot, x, y, tick):
        distance = guide.distance(slot, x, y, tick, lift and sum(lift))
        if distance is None:
            tx, ty = world.track[min(tick, len(world.track) - 1)][slot]
            distance = math.hypot(tx - x, (ty - y) * (G.UPWARD if ty > y else 1.0)) + F.OFF_GRID
        return distance

    distance = {(None, slot): reach(slot, *places[moved], moved) for slot in order}
    for before, tick in zip(order, breaks):
        at = world.track[min(tick, len(world.track) - 1)][before]
        distance.update({(before, slot): reach(slot, *at, tick) for slot in order if slot != before})
    if pads is None:
        distance.update({(before, slot): reach(slot, *world.track[0][before], 0) for before in order for slot in order if slot != before})
        spots = {None: places[moved], **{slot: world.track[0][slot] for slot in order}}
        return order, breaks, moved, distance, None, spots, list(world.track), {None: places[moved]}
    covered = sum(distance[pair] for pair in zip((None,) + tuple(order), order))
    spots = {None: places[moved], **{slot: world.track[min(tick, len(world.track) - 1)][slot] for slot, tick in zip(order, breaks)}}
    stood = {None: tuple(places[moved]), **{slot: tuple(places[tick]) for slot, tick in zip(order, breaks)}}
    return order, breaks, moved, distance, covered / (breaks[-1] - moved), spots, list(world.track), stood


def read_report(path, origin_id):
    report = json.loads(path.read_text())
    if 'origin' in report:
        origins = {report['origin']}
    else:
        # Legacy reports identify the measured state through the routes they retain.
        paths = [report.get('route')]
        for row in report.get('searched', []) + report.get('surveyed', []):
            paths.extend((row.get('route'), row.get('reached')))
        paths.extend(path for _, _, path in report.get('starts', []))
        origins = {json.loads(Path(p).read_text()).get('origin') for p in set(paths) if p and Path(p).is_file()}
    if origins != {origin_id}:
        raise ValueError(f'order report {path} belongs to another or unknown origin')
    return report


def argument_parser():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--case', type=R.start_argument, required=True, help="where runs start: a fixed start such as mario@link, or a captured origin's case.json")
    parser.add_argument('--route', type=Path,
                        help='a completing route: its order is where the search starts. Without one the search starts '
                             'from the origin with nothing to beat, as from a seed (--seed) with no time')
    parser.add_argument('--seed', action='store_true',
                        help="the route is some coarser search's and not the frame beam's: a time to beat and a way to go "
                             "by, with nothing learned from what its pairs took and no order begun from its breaks")
    parser.add_argument('--output', type=Path, required=True, help='a folder for the routes searched and the report')
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--tries', type=int, default=12, help="orders searched of the model's choosing, after the moves")
    parser.add_argument('--ask', type=lambda text: [int(slot) for slot in text.split(',')], nargs='*', default=[],
                        help='orders searched before any other, as given')
    parser.add_argument('--segments', action='store_true',
                        help='the moves are also those of a run of targets: turned about, or moved whole (segments)')
    parser.add_argument('--passes', type=int, default=0,
                        help="orders searched first that take one target on the way to another, where the path of a route "
                             "already searched has it in reach of a place it is known to break from (passing)")
    parser.add_argument('--moves', type=int, default=0,
                        help='orders searched first that are one move (a target put at another place) from a route '
                             'already searched: of the moves from the best few routes of different orders, each time '
                             'the one the model hopes most of')
    parser.add_argument('--survey', type=int, default=0,
                        help="pairs of targets asked about first, each on its own stretch: of the pairs no route has "
                             "taken and no search has measured, each time the one hoped nearest, searched from a "
                             "route's break of its first target until its second breaks")
    parser.add_argument('--joins', type=int, default=0,
                        help="orders searched before the moves that join one searched route's way to some of its targets "
                             "with another's way on from the same place, whatever has been searched of them: each time "
                             "the one hoped soonest by what the two took")
    parser.add_argument('--bases', type=int, default=3, help='how many of the best routes of different orders the moves start from')
    parser.add_argument('--dry', action='store_true', help='search nothing: list the orders that would be searched, in turn')
    parser.add_argument('--again', type=int, default=3, help='times at most an order is searched again along its own route')
    parser.add_argument('--close', type=float, default=CLOSE,
                        help='how far behind, as a share, a search along itself may end and still be searched again: a '
                             'second pass has gained a few ticks where the first gained a hundred')
    parser.add_argument('--rough', type=float, default=ROUGH,
                        help="how far behind the best route, as a share of its ticks, a first search may end and still be "
                             "searched again: on a course of long climbs a first search is further from what its order is "
                             "worth (812 ticks for an order that refined to 685 on Donkey Kong's)")
    parser.add_argument('--rejoin', type=int, default=0,
                        help="ticks behind a known route an order may come to the targets that route had broken, by "
                             "another way, before its search is given up (0: no such bound)")
    parser.add_argument('--swaps', action='store_true',
                        help='first try each swap of two targets next to each other in the order, judged on its own stretch')
    parser.add_argument('--windows', type=int, default=0,
                        help="first try every other order of each run of this many targets next to each other in the "
                             "route's order, each judged on its own stretch (2: the swaps)")
    parser.add_argument('--resume', type=Path, nargs='+', default=[],
                        help="earlier searches' report.json files, oldest first: their pairs' ticks, their orders (not "
                             "searched again), their routes, and what their estimates came to")
    parser.add_argument('--known', type=Path, nargs='+', default=[],
                        help="routes refined since they were searched (by the trimmer, or a pass of the frame beam): "
                             "their pairs' ticks, their orders (not searched again) and their ways, as the route's own")
    parser.add_argument('--beyond', action='store_true',
                        help="the model's picks leave out the orders one move from the best routes: those are for a "
                             "search with --moves, which may be running beside this one")
    parser.add_argument('--hopeful', action='store_true',
                        help="the model's picks go by what is hoped of each order, with nothing added for what untried "
                             "pairs have cost over hope: the order furthest from what is known that the model thinks "
                             "best, for one of several searches side by side")
    parser.add_argument('--stop', type=Path,
                        help='a file whose being there ends this search before its next order: whoever runs several side '
                             'by side makes it when one of them has a route worth going on from')
    parser.add_argument('--raw', type=float, default=1.0,
                        help="what the best order's own first search came to, over the best route's ticks: a first search "
                             "is given up against that, for the part of the route it makes anew (--rough at the least)")
    parser.add_argument('--apart', type=float, default=0.0,
                        help="the model's picks leave out an order within this of one another search has claimed: the share of "
                             "the pairs of targets the two take the other way round")
    parser.add_argument('--claims', type=Path,
                        help='a folder shared by searches running beside each other: an order named there by one is '
                             'passed over by the others, so several can make moves and picks at once')
    parser.add_argument('--beam', type=int, default=500, help='states kept per stage and tick in each search')
    parser.add_argument('--band', type=int, default=1,
                        help="as frame_beam --band, for an order's searches along its own route: each then also tries "
                             "the order's targets next to each other the other way round")
    parser.add_argument('--vocabulary', type=Path, help='as frame_beam --vocabulary')
    parser.add_argument('--arena', type=int, default=0, help='as frame_beam --arena, for every search')
    parser.add_argument('--tables', type=Path, help='as frame_beam --tables, for every search')
    parser.add_argument('--track-ticks', type=int, default=1500)
    parser.add_argument('--lift', action=argparse.BooleanOptionalAction, default=False,
                        help='as frame_beam --lift, for every search and for the guide distances the model starts from')
    parser.add_argument('--steer', action=argparse.BooleanOptionalAction, default=False, help='as frame_beam --steer, for every search')
    parser.add_argument('--drift', action='store_true', help='as frame_beam --drift, for every search')
    parser.add_argument('--pin', action='store_true', help='as frame_beam --pin, for every search')
    parser.add_argument('--phased', action='store_true',
                        help="price a pair to a target that moves by the phases it breaks in (the vocabulary's window survey)")
    parser.add_argument('--outcomes', action='store_true', help='as frame_beam --outcomes, for every search')
    parser.add_argument('--chained', action='store_true', help='as frame_beam --chained, for every search')
    parser.add_argument('--through-depth', type=int, default=0, help="as frame_beam --through-depth, for every search (0: its own)")
    parser.add_argument('--each', type=int, default=0, help='as frame_beam --each, for every search')
    parser.add_argument('--room', type=float, default=0, help="as frame_beam --room, for every search (0: its own)")
    parser.add_argument('--worker-gb', type=float, default=0, help='as frame_beam --worker-gb, for every search')
    parser.add_argument('--intercept', action='store_true',
                        help='as frame_beam --intercept, for every search, and each pair to a target that moves priced by when '
                             'the fighter can first meet it where it will be (intercept.py) in place of the fit')
    parser.add_argument('--intercept-step', type=int, default=3, help='as frame_beam --intercept-step')
    parser.add_argument('--intercept-span', type=int, default=900, help='as frame_beam --intercept-span')
    parser.add_argument('--whole', type=float, default=0.0, help='as frame_beam --whole, for every search (needs --intercept or a throw survey)')
    parser.add_argument('--hold', type=float, default=0.0, help='as frame_beam --hold, for every search')
    parser.add_argument('--joint', action='store_true',
                        help='with --intercept: two targets that pass each other priced as one leg where they do, in the '
                             'estimate, the chain and the bounded ranking (--rank-width; the walk of every order prices '
                             'a target at a time)')
    parser.add_argument('--rank-width', type=int, default=0,
                        help='orders are ranked by this many least beginnings of each length (0: every order, cut by the best kept)')
    return parser


def main(argv=None):
    args = argument_parser().parse_args(argv)
    tidy.mortal()
    require(args.route is not None or not (args.swaps or args.windows), 'swaps and windows are of a route')
    require(not args.output.exists() or not any(args.output.iterdir()), 'preserve existing output')
    args.output.mkdir(parents=True, exist_ok=True)
    origin = R.open_start(args.case)
    previous_reports = [read_report(path, origin.id) for path in args.resume]
    shared = ['--case', str(args.case), '--build-dir', str(args.build_dir), '--asset-root', str(args.asset_root),
              '--beam', str(args.beam), '--track-ticks', str(args.track_ticks)]
    if args.vocabulary is not None:
        shared += ['--vocabulary', str(args.vocabulary)]
    if args.arena:
        shared += ['--arena', str(args.arena)]
    if args.tables is not None:
        shared += ['--tables', str(args.tables)]
        G.keep(args.tables)
    if args.lift:
        shared += ['--lift']
    if args.steer:
        shared += ['--steer']
    shared += [flag for flag, on in (('--drift', args.drift), ('--outcomes', args.outcomes), ('--chained', args.chained), ('--pin', args.pin)) if on]
    shared += ['--through-depth', str(args.through_depth)] if args.through_depth else []
    if args.each:
        shared += ['--each', str(args.each)]
    if args.room:
        shared += ['--room', str(args.room)]
    if args.worker_gb:
        shared += ['--worker-gb', str(args.worker_gb)]
    if args.intercept:
        shared += ['--intercept', '--intercept-step', str(args.intercept_step), '--intercept-span', str(args.intercept_span)]
    if args.whole:
        shared += ['--whole', str(args.whole)]
    if args.hold:
        shared += ['--hold', str(args.hold)]
    if args.joint:
        shared += ['--joint']
    report = {'origin': origin.id, 'ibg': origin.ibg, 'rng_codes': origin.rng_codes, 'searched': [], 'surveyed': []}

    def measured(path):
        with R.RouteSession((args.build_dir / 'scene-start-probe').resolve(), args.asset_root.resolve(), origin) as session, \
                S.World(session, ticks=args.track_ticks, calibrate=False) as world:
            return measure(session, world, None if path is None else R.load_route(path, origin).pads,
                           F.climbing(world)[0] if args.lift else None)

    def slack(tick):
        """What a first search from `tick` may come to, over the best route: --rough, or what the best
        order's own first search came to over the route since made of it (--raw), for the part of the
        route the search makes anew.

        The best route has been searched along itself, trimmed and passed whole, and a first search has
        not. On Mario's course on Marth's the best order's first search was 851 ticks and the route made
        of it 599: held to a tenth over 599, no order's first search from the origin could finish, that
        order's own least of all."""
        if not math.isfinite(best):
            return args.rough
        return max(args.rough, 1.0 + (args.raw - 1.0) * (1.0 - min(tick, best) / best))

    def search(order, kept, tick, name, bound):
        """A first search of an order from a tick of the kept route: (its ticks, its route's path), or
        (None, None) where it gave up, as it does once it cannot finish by `bound`."""
        path = args.output / f'{name}.json'
        # From the origin where no route is begun from; with nothing to beat, given up on patience alone.
        start = ['--route', str(kept), '--from-tick', str(tick)] if kept is not None else []
        deadlines = costs.deadlines(order, bound) if math.isfinite(bound) else None
        if args.rejoin:
            # Where the order has broken the same targets as a route searched whole, by another way, it
            # stands in that route's state of the course, and is given up if it comes there later than
            # the route did by more than --rejoin (twice that where its last target is another, and the
            # fighter somewhere else): the route's way to there with this order's way on would be the
            # sooner of the two. What the model hopes of the pairs to come has no part in it.
            deadlines = deadlines or [1 << 30] * len(order)
            for count in range(1, len(order)):
                gone = frozenset(order[:count])
                for known, breaks, _ in routes:
                    if len(breaks) >= count and frozenset(known[:count]) == gone and tuple(known[:count]) != tuple(order[:count]):
                        allowed = args.rejoin * (1 if known[count - 1] == order[count - 1] else 2)
                        deadlines[count - 1] = min(deadlines[count - 1], breaks[count - 1] + allowed)
        bounds = ['--deadlines', ','.join(map(str, deadlines))] if deadlines else []
        ticks = F.main(shared + [*start, '--output', str(path), '--order', ','.join(map(str, order)), *bounds,
                                 '--ways', *map(str, ways)])
        return (ticks, path) if ticks is not None else (None, None)

    def stretch(order, kept, tick, name, until, by):
        """A search of an order from a tick of a route, stopped once `until` of its targets are broken or
        once `by` has passed without that: (the tick they were broken by, or None; the inputs to there).

        The inputs are those of the first state there, which is seldom one to go on from (it may have
        taken its last target falling past the floor the route lands on): a stretch says whether an
        order is worth searching, and the search starts again from where the orders part."""
        path = args.output / f'{name}.json'
        ticks = F.main(shared + ['--route', str(kept), '--from-tick', str(tick), '--output', str(path),
                                 '--order', ','.join(map(str, order)), '--until', str(until),
                                 '--deadlines', ','.join([str(by)] * until), '--ways', *map(str, ways)])
        if until == len(order):
            # Its last target: the stretch is the rest of the course, and what it writes is a whole route.
            return (ticks - 1, path) if ticks is not None and path.exists() else (None, None)
        rows = [json.loads(line) for line in path.with_suffix('.log.jsonl').read_text().splitlines()]
        # (At that stage or past it: a break that takes later targets of the order with it is logged as the stage it comes to.)
        at = next((row['tick'] for row in rows if row['event'] == 'stage' and row['stage'] >= until), None)
        prefix = path.with_suffix('.until.json')
        return (at, prefix) if at is not None and prefix.exists() else (None, None)

    walked = {}     # what the inputs of a search given up broke: {path: (targets in turn, their ticks, the fighter's place by tick)}

    def walk(path):
        if path not in walked:
            with R.RouteSession((args.build_dir / 'scene-start-probe').resolve(), args.asset_root.resolve(), origin) as session, \
                    S.World(session, ticks=args.track_ticks, calibrate=False) as world, world.root.keep() as walker:
                walked[path] = F.breaks_of(walker, R.load_route(path, origin).pads)[:3]
        return walked[path]

    def begun(path, learned=True):
        """The inputs a search given up had made when it reached its last stage: the targets broken before
        the last of them, in order, each break's tick, and the path. An order that starts the same way may
        be begun from any of those breaks (the last is the first state through its stage, which is seldom
        one to go on from; each before it did go on). What its pairs took is learned on the way."""
        found, breaks, places = walk(path)
        if not learned:
            # (A descent's: at a narrow beam, held to another order's stages. That it got there is all it says.)
            return tuple(found[:-1]), breaks[:-1], path
        # Where its fighter stood to each target it broke, and what each pair took between those places:
        # what a route searched whole teaches, as a first search's. A target broken from where the
        # fighter already stood (the one beside the spawn on Samus's course, by a jab) is otherwise
        # priced as a walk to the target itself by every order no whole route has begun with.
        stood = {None: tuple(places[costs.start]), **{slot: tuple(places[tick]) for slot, tick in zip(found, breaks)}}
        for slot, tick in zip(found, breaks):
            x, y = costs.place(slot, tick)
            offset = (stood[slot][0] - x, stood[slot][1] - y)
            if all(math.dist(offset, other) > costs.APART for other in costs.offsets.get(slot, ())):
                costs.offsets.setdefault(slot, []).append(offset)
        for before, after, since, tick in zip((None,) + tuple(found), found, (costs.start,) + tuple(breaks), breaks):
            if (before, after) not in costs.taken and (FIRST * (tick - since), stood[before], stood[after]) not in costs.where.get((before, after, True), ()):
                costs.took(before, after, FIRST * (tick - since), rough=True, at=(since, tick), where=(stood[before], stood[after]))
        costs.fit()
        return tuple(found[:-1]), breaks[:-1], path

    def as_broken(order, path, rows):
        """An order given up, as its search broke it: the band lets a target be taken before its turn, and what the search
        came to a stop at is the last it broke and not the last it was asked for."""
        found = tuple(walk(path)[0]) if path.exists() else ()
        count = next((row['stage'] - 1 for row in reversed(rows) if row['event'] == 'late'), None)
        return (*found, *order[count:]) if len(found) == count and set(found) == set(order[:count]) else tuple(order)

    def held(rows, order, path):
        """Where a search given up on a pair had broken the first of the two from (Costs.spent, Costs.trapped)."""
        stage = next((row['stage'] for row in reversed(rows) if row['event'] == 'late' and row.get('why') in ('patience', 'dead')), 0)
        if stage < 2 or not path.exists():
            return
        found, breaks, places = walk(path)
        if len(found) == stage - 1 and found[-1] == order[stage - 2]:
            (x, y), (px, py) = costs.place(found[-1], breaks[-1]), places[breaks[-1]][:2]
            costs.stuck.setdefault((order[stage - 2], order[stage - 1]), []).append((px - x, py - y))
            if stranded(rows, order, moved) is not None:
                costs.pinned.setdefault(order[stage - 2], []).append((px - x, py - y))

    def confine(rows, order):
        """A target a search could not leave (stranded): the model, charged for the one pair, picked such a
        target again with each of the others after it in turn. Every pair from there is taken to cost as
        much, until some search takes one."""
        found = stranded(rows, order, moved)
        if found is not None:
            costs.left[found[0]] = max(costs.left.get(found[0], 0.0), found[1])

    def reached(name, order):
        """What a search that was given up still measured: the ticks between the stages it reached in turn."""
        ticks = {}
        late = None
        rows = [json.loads(line) for line in (args.output / f'{name}.log.jsonl').read_text().splitlines()]
        for row in rows:
            if row['event'] == 'stage':
                ticks[row['stage']] = row['tick']
            elif row['event'] == 'late':
                late = row
        for stage in sorted(ticks):
            if stage and stage - 1 in ticks:
                costs.took(order[stage - 2] if stage > 1 else None, order[stage - 1],
                           FIRST * (ticks[stage] - max(ticks[stage - 1], moved)), rough=True,
                           at=(max(ticks[stage - 1], moved), ticks[stage]))
        if late is not None and late['stage'] - 1 in ticks:
            # The pair it was given up on took at least the ticks spent on it: without that the model goes
            # on hoping of the pair, and picks the next order that ends the same way.
            order = as_broken(order, args.output / f'{name}.reached.json', rows)
            pair = (order[late['stage'] - 2] if late['stage'] > 1 else None, order[late['stage'] - 1])
            spent = FIRST * (late['tick'] - max(ticks[late['stage'] - 1], moved))
            costs.least[pair] = max(costs.least.get(pair, 0.0), spent)
            held(rows, order, args.output / f'{name}.reached.json')
            confine(rows, order)
        costs.fit()
        return late and late.get('why', 'late')

    def came(entry):
        """What an order searched came to, for what its untried pairs are taken to have cost over hope
        (calibrate): its ticks; for a search given up at a deadline, the ticks it could not finish by;
        nothing for one that outlasted its patience or lost every state. That one stopped at a single
        pair, which is charged for it by name (reached). Counted as an order that came to its bound,
        the first search from a seed (a bound of the seed's ticks and more) put two hundred ticks on
        every pair no route had taken, and the model's picks kept to the pairs it knew."""
        if entry.get('ticks'):
            return entry['ticks']
        gave = entry.get('gave')
        if gave is None and entry.get('reached'):
            # A report from before a search said how it ended: its log, beside what it had reached.
            log = Path(entry['reached'].replace('.reached.json', '.log.jsonl'))
            rows = [json.loads(line) for line in log.read_text().splitlines() if '"late"' in line] if log.exists() else []
            gave = rows[-1].get('why', 'late') if rows else None
        return None if gave in ('patience', 'dead') or entry.get('best') is None else entry['best'] * args.rough

    def again(path, tick, number):
        """A route searched once more, along itself: (its ticks, the path of the better of the two)."""
        better = path.with_suffix(f'.again-{number}.json')
        ticks = F.main(shared + ['--route', str(path), '--from-tick', str(tick), '--output', str(better),
                                 '--band', str(args.band), '--ways', *map(str, ways)])
        return ticks, better if better.exists() else path

    def interception(learned):
        """intercept.Intercept for the course's moving targets, with the vocabulary's shots as places relative to
        each target (shot_survey), at the starting route's pace."""
        surveyed = (learned or {}).get('throws', {}).get(origin.id)
        thrown, timed = I.throws_of(surveyed, 0) if surveyed else ((), {})
        relative = I.merged(*(learned or {}).get('relative', {}).get(origin.id, {}).values(), thrown)
        with R.RouteSession((args.build_dir / 'scene-start-probe').resolve(), args.asset_root.resolve(), origin) as session, \
                S.World(session, ticks=args.track_ticks, calibrate=False) as world:
            slots = I.moving(world.track, 0, args.intercept_span)
            if not slots:
                return None
            costs.speed = I.speed(world)
            return I.Intercept(world.guide, world.track, slots, 0, args.intercept_span, args.intercept_step, costs.speed,
                               (), relative, timed=timed)

    within = {}     # where each target is known to break from, by place: (ticks, the targets that must be gone first) (passing)
    kept = args.route
    order, breaks, moved, distance, pace, spots, track, stood = measured(kept)
    costs = Costs(distance, pace, spots, track)
    if args.vocabulary is not None and args.vocabulary.exists():
        learned = pickle.loads(args.vocabulary.read_bytes())
        shots = dict(learned.get('shots', {}).get(origin.id, {}))
        if args.intercept:
            # A target sought where it will be has no place a shot breaks it from (frame_beam.let_go).
            F.let_go(shots, {}, set(I.moving(track, 0, args.intercept_span)))
        # A target that moves is shot at in some phase of its cycle (shot_survey): to a pair, which has no
        # tick, a place good in any. A move's own places are within its reach of the target and are the
        # guide's already.
        for slot, entry in learned.get('windows', {}).get(origin.id, {}).items():
            for places in entry['phases'].values():
                for x, y, ticks in places:
                    if ticks > AFAR:
                        shots[x, y, slot] = min(ticks, shots.get((x, y, slot), ticks))
        costs.fire(shots, learned.get('commit', {}).get(origin.id, {}).get('held', 0.0), learned.get('behind', {}).get(origin.id, {}))
        if args.phased:
            with R.RouteSession((args.build_dir / 'scene-start-probe').resolve(), args.asset_root.resolve(), origin) as session, \
                    S.World(session, ticks=args.track_ticks, calibrate=False) as world:
                field = world.guide.field_at(moved)
                flood = field.via([(*spots[None], 0.0, 0.0)])[0]

            def around(x, y):
                cell = field.open_cell(x, y)
                return math.inf if cell is None else flood[cell]

            costs.around = around
            costs.phased(learned.get('windows', {}).get(origin.id, {}))
        if args.intercept:
            costs.intercept = interception(learned)
            costs.joined = args.joint
            costs.fit()
        within = {key: (ticks, 0) for key, ticks in {**learned.get('strikes', {}).get(origin.id, {}), **learned.get('shots', {}).get(origin.id, {})}.items()}
        within.update({key: tuple(found) for key, found in learned.get('behind', {}).get(origin.id, {}).items() if key not in within})
    searched, ways, started = {tuple(order)}, [kept] if kept else [], time.perf_counter()
    best = breaks[-1] + 1 if kept else math.inf
    finite = lambda ticks: ticks if math.isfinite(ticks) else None
    routes = [(tuple(order), breaks, kept)] if kept else []      # every route searched whole: its order as it broke them, its breaks, its path
    stands = {str(kept): stood} if kept else {}                  # where each such route's fighter stood to each target, by path
    joined = {}     # what was hoped of each order the last time it was joined (joins)
    grafted = []    # and of those a descent gave up, which are begun from by a graft alone (grafts)
    surveyed = set()    # the pairs asked about on their own stretch (--survey)
    starts = []     # the same of what each search given up had reached: first targets to begin other orders from
    if args.seed or kept is None:
        # A seed's pairs are several times what the frame beam makes of them (a first target beside the
        # spawn at sixty-three ticks on Samus's course), and each stays the least its pair has taken until
        # some order happens to take it: the model would be fitted to them, and every order that shares the
        # seed's first targets searched from the seed's own slow breaks. Its order is unsearched, and may be picked.
        costs.start, searched, routes = moved, set(), []
    else:
        costs.learn(order, breaks, moved, stood)
    report.update(route=kept and str(kept), order=list(order), pace=round(costs.pace, 3), estimate=round(costs.ticks(order)))
    records = []        # what the model's estimates have come to: (order, ticks, its pairs then untried) per order searched
    for earlier in previous_reports:
        for before, after, ticks in earlier.get('taken', []):
            costs.took(before, after, ticks)
        costs.least.update({(before, after): ticks for before, after, ticks in earlier.get('least', [])})
        costs.left.update({slot: max(ticks, costs.left.get(slot, 0.0)) for slot, ticks in earlier.get('left', [])})
        costs.rough.update({(before, after): ticks for before, after, ticks in earlier.get('rough', [])})
        for before, after, rough, ticks, began, ended in earlier.get('times', []):
            if (ticks, began, ended) not in costs.times.get((before, after, bool(rough)), ()):
                costs.times.setdefault((before, after, bool(rough)), []).append((ticks, began, ended))
        costs.fit()
        for row in earlier.get('surveyed', []):
            surveyed.add(tuple(row['pair']))
            if row.get('reached') and Path(row['reached']).exists():
                starts.append(begun(Path(row['reached'])))
                ways.append(Path(row['reached']))
        known = {}      # the pairs each route had taken, for what was untried when an order was picked
        for entry in earlier['searched']:
            # (An order from before a search along a route kept to that route's order, which came back as
            # an order already searched, was never searched as itself: it may be picked again.)
            if entry.get('join'):
                joined[tuple(entry['order'])] = min(entry['hoped'], joined.get(tuple(entry['order']), math.inf))
            if not entry.get('descent') and (entry.get('own') or tuple(entry.get('found') or entry['order']) == tuple(entry['order'])
                                             or tuple(entry['found']) not in searched):
                searched.add(tuple(entry['order']))
            if 'estimate' in entry and came(entry) is not None:
                if isinstance(entry.get('untried'), list):
                    records.append((tuple(entry['order']), came(entry), [tuple(pair) for pair in entry['untried']]))
                elif entry.get('of') and Path(entry['of']).exists():
                    # A report from before estimates were calibrated: the pairs its donor and the routes
                    # searched before it had taken were the ones tried.
                    if entry['of'] not in known:
                        donor = measured(Path(entry['of']))
                        known[entry['of']] = set(zip((None,) + tuple(donor[0]), donor[0]))
                    tried = set().union(*known.values())
                    pairs = list(zip([None] + entry['order'], entry['order']))
                    records.append((tuple(entry['order']), came(entry), [pair for pair in pairs if pair not in tried]))
            if entry.get('descent'):
                if Path(entry['reached']).exists():
                    grafted.append(begun(Path(entry['reached']), learned=False))
                continue
            if entry.get('reached') and Path(entry['reached']).exists():
                starts.append(begun(Path(entry['reached'])))
                ways.append(Path(entry['reached']))
                log = Path(entry['reached'].replace('.reached.json', '.log.jsonl'))
                if log.exists():
                    rows = [json.loads(line) for line in log.read_text().splitlines()]
                    turned = as_broken(entry['order'], Path(entry['reached']), rows)
                    held(rows, turned, Path(entry['reached']))
                    confine(rows, turned)
            if entry.get('route') and Path(entry['route']).exists():
                found = measured(Path(entry['route']))
                routes.append((tuple(found[0]), found[1], Path(entry['route'])))
                stands[entry['route']] = found[7]
                ways.append(Path(entry['route']))
                searched.add(tuple(found[0]))
                known[entry['route']] = set(zip((None,) + tuple(found[0]), found[0]))
                # Where the route's fighter stood to each target, and for each pair when and between where
                # it was measured: a report keeps what a pair took, and not where or when.
                stood = found[7]
                for slot, tick in zip(found[0], found[1]):
                    x, y = costs.place(slot, tick)
                    offset = (stood[slot][0] - x, stood[slot][1] - y)
                    if all(math.dist(offset, other) > costs.APART for other in costs.offsets.get(slot, ())):
                        costs.offsets.setdefault(slot, []).append(offset)
                for before, after, began, ended in zip((None,) + tuple(found[0]), found[0], (found[2],) + tuple(found[1]), found[1]):
                    rough = (before, after) not in costs.taken
                    if (before, after) not in costs.taken and (before, after) not in costs.rough:
                        continue
                    measured_ = (ended - began, stood[before], stood[after])
                    if measured_ not in costs.where.get((before, after, rough), ()):
                        costs.where.setdefault((before, after, rough), []).append(measured_)
                        (ax, ay), (bx, by) = costs.place(before, began), costs.place(after, ended)
                        costs.legs.setdefault((before, after, rough), []).append(
                            (ended - began, (stood[before][0] - ax, stood[before][1] - ay), (stood[after][0] - bx, stood[after][1] - by), began, ended))
                    if before in costs.moving or after in costs.moving:
                        timed = costs.times.setdefault((before, after, rough), [])
                        if (ended - began, began, ended) not in timed:
                            timed.append((ended - began, began, ended))
    for path in args.known:
        found = measured(path)
        costs.learn(found[0], found[1], found[2], found[7])
        ways.append(path)
        routes.append((tuple(found[0]), found[1], path))
        stands[str(path)] = found[7]
        searched.add(tuple(found[0]))
    costs.fit()
    costs.calibrate(records)

    stood = {}

    def parting(candidate):
        """Where an order is searched from (begin), the model's legs for it reckoned from where the fighter first moves."""
        legs, tick = [], float(costs.start)
        for before, after in zip((None,) + tuple(candidate), candidate):
            legs.append(costs.leg(before, after, tick, True))
            tick += legs[-1]
        took = [costs.taken.get(pair) for pair in zip((None,) + tuple(candidate), candidate)]
        tick, path = begin(candidate, routes, starts, legs, costs.start, args.route, took)
        return (standing(path, tick), path) if path is not None and tick else (tick, path)

    def standing(path, tick):
        """The last tick of a route, at most BACK before `tick`, at which the fighter stands able to act;
        `tick` if there is none.

        Orders part at a break, and the route's state there is what its own next target asked for. On
        Pikachu's course a route took its first two targets with its aerial jump, and an order parting
        from it after them began in the air with the jump spent: searched from the tick it left the
        ground instead, 36 ticks sooner, it had its sixth target 29 ticks sooner (543 for 572)."""
        key = (str(path), tick)
        if key not in stood:
            last = tick
            with R.RouteSession((args.build_dir / 'scene-start-probe').resolve(), args.asset_root.resolve(), origin) as session, \
                    S.World(session, ticks=args.track_ticks, calibrate=False) as world, world.root.keep() as walker:
                for index, pad in enumerate(R.load_route(path, origin).pads[:tick], 1):
                    state = walker.step((pad,))
                    if index >= tick - BACK and not state['ground_or_air'] and F.free(state):
                        last = index
            stood[key] = last
        return stood[key]

    def mine(candidate):
        """Whether an order is this search's to make: always, unless searches running beside it share a
        folder of claims, in which the first to name an order has it and the others pass it over."""
        if args.claims is None or args.dry:
            return True
        args.claims.mkdir(parents=True, exist_ok=True)
        try:
            os.close(os.open(args.claims / ('-'.join(map(str, candidate)) + '.txt'), os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        except FileExistsError:
            searched.add(tuple(candidate))
            return False
        return True

    def judge(entry, candidate, first, path, tick, bar=None):
        """What became of an order's first search: searched again along itself while that gains and it is
        within reach of `bar` (the best route's ticks, or those of the route a move started from), learned
        from, and kept if it ends ahead of the best route."""
        nonlocal kept, order, best, breaks
        bar = max(best, bar or 0)
        report['searched'].append(entry)
        searched.add(tuple(candidate))
        if path is None:
            return
        # A first search is far from what its order is worth wherever a stretch of it is new: it is
        # searched again along itself while that gains and it is still within reach of the best.
        ticks = first
        gained = 0
        # A search takes targets out of their turn where that is sooner, and what it writes is then a route
        # of another order. Where that order is one a known route already has sooner, or one a search beside
        # this has, searching it again is that route's own pass made from further behind: on Yoshi's course
        # three moves from a 695-tick route came back as its own order at 728 and one other order at 810
        # and 816, and each was searched again for half an hour.
        now = tuple(measured(path)[0]) if args.again else tuple(candidate)
        other = known_sooner(now, candidate, first, routes) or (now != tuple(candidate) and not mine(now))
        for round_ in range(0 if other else args.again):
            # Again while one more pass gaining as much as the last would come within reach of the bar.
            # A second pass on Samus's course gained a few ticks where the first gained a hundred, and
            # the bar alone was the test; on Zelda's a first pass gained eighty and left the order 10%
            # behind, where by the bar alone it was never searched again.
            if (ticks if not round_ else ticks - gained) > bar * (slack(tick) if not round_ else args.close):
                break
            better, path = again(path, tick, round_)
            entry['again'].append(better)
            gained, ticks = ticks - better, better
            if gained < GAIN * ticks:
                break
            # A search along a route boards any known route it finds itself a tick ahead of, whatever
            # that route's order. An order far behind comes back from it as the order of the best
            # route, a tick sooner, and searching that again is searching the best route again.
            now = tuple(measured(path)[0])
            if any(known[0] == now and known[1][-1] + 1 <= ticks * (1 + GAIN) for known in routes):
                break
        found = measured(path)
        costs.learn(found[0], found[1], found[2], found[7])
        ways.append(path)
        routes.append((tuple(found[0]), found[1], path))
        stands[str(path)] = found[7]
        searched.add(tuple(found[0]))
        entry.update(found=list(found[0]), route=str(path), ticks=ticks)
        if ticks < best:
            kept, order, best, breaks = path, found[0], ticks, found[1]
            (args.output / 'best.json').write_text(Path(kept).read_text())

    def write(entry=None):
        if entry is not None:
            entry['seconds'] = round(time.perf_counter() - started)
        # What the model would search next, for the reader: its estimate, what that would be on hope
        # alone, how many of its pairs are untried and the tick it would be searched from.
        report['next'] = [{'order': list(candidate), 'estimate': round(costs.ticks(candidate)),
                           'hoped': round(costs.ticks(candidate, True)), 'untried': len(costs.untried(candidate)),
                           'from': parting(candidate)[0]} for candidate in ranked(order, costs, 5, searched, width=args.rank_width)]
        report['taken'] = [[before, after, ticks] for (before, after), ticks in costs.taken.items()]
        report['least'] = [[before, after, ticks] for (before, after), ticks in costs.least.items()]
        report['left'] = [[slot, ticks] for slot, ticks in costs.left.items()]
        report['rough'] = [[before, after, ticks] for (before, after), ticks in costs.rough.items()]
        report['times'] = [[before, after, rough, *measured] for (before, after, rough), found in costs.times.items() for measured in found]
        report['starts'] = [[list(found), list(broke), str(path)] for found, broke, path in starts]
        report['short'] = round(costs.short, 1)
        report['fitted'] = costs.fitted
        tidy.publish(args.output / 'report.json', json.dumps(report, indent=1))

    # A window of the order taken every other way round, each on its own stretch with the whole beam
    # (a band asks the same of one pass, at a share of the beam to each way, and has missed what a
    # search of its own found). Two targets wide, the windows are the swaps.
    width = max(args.windows, 2 if args.swaps else 0)
    for index in range(len(order) - width + 1) if width else ():
        for turned in itertools.permutations(range(width)):
            candidate = list(order)
            candidate[index:index + width] = [order[index + place] for place in turned]
            if tuple(candidate) in searched:
                continue
            # From the break before the window until the target after it breaks: the two orders'
            # courses are in one state again there, and what the change did to the fighter's is in the tick.
            tick, until = breaks[index - 1] if index else 0, min(index + width + 1, len(order))
            mark = breaks[until - 1]
            name = f'swap-{index:02d}' if width == 2 else f'window-{index:02d}-' + ''.join(map(str, turned))
            at, prefix = stretch(candidate, kept, tick, name, until, mark)
            entry = {'order': candidate, 'best': best, 'from': tick, 'of': str(kept),
                     'until': until, 'by': mark, 'at': at, 'first': None, 'again': [], 'route': None,
                     **({'swap': index} if width == 2 else {'window': [index, list(turned)]})}
            first = path = None
            if at is not None and at < mark:
                if until == len(order):
                    first, path = at + 1, prefix
                else:
                    first, path = search(candidate, kept, tick, f'{name}-on', best * slack(tick))
            entry['first'] = first
            judge(entry, candidate, first, path, tick)
            write(entry)

    def pick(candidate, name, bar=None, **noted):
        """Search an order the model or a move proposes, from where it parts from the route it shares
        most with; refine it, learn from it, and set what it came to against what was estimated."""
        estimate, hoped, untried = costs.ticks(candidate), costs.ticks(candidate, True), costs.untried(candidate)
        tick, donor = parting(candidate)
        if args.dry:
            # What would be searched, in turn, were each search to teach nothing.
            report['searched'].append({'order': list(candidate), 'estimate': round(estimate), 'hoped': round(hoped),
                                       'chain': round(costs.chain(candidate, True)),
                                       'untried': [list(pair) for pair in untried], 'from': tick, 'of': donor and str(donor), 'bar': bar, **noted})
            searched.add(tuple(candidate))
            print(json.dumps(report['searched'][-1]))
            return
        first, path = search(candidate, donor, tick, name, best * slack(tick))
        entry = {'order': list(candidate), 'estimate': round(estimate), 'hoped': round(hoped), 'chain': round(costs.chain(candidate, True)),
                 'untried': [list(pair) for pair in untried], 'best': finite(best), 'own': True,
                 'from': tick, 'of': donor and str(donor), 'first': first, 'again': [], 'route': path and str(path), **noted}
        if path is None:
            entry['gave'] = reached(name, candidate)
            partial = (args.output / f'{name}.reached.json')
            if partial.exists():
                # Somewhere to begin from, and a way: it is the only one there is to the targets it broke
                # that no whole route has. On Samus's course one search crossed under the course to the
                # target in the shaft and was given up past it; the next came to the same crossing with
                # that target last, knew no way over, and lost every state it had.
                entry['reached'] = str(partial)
                starts.append(begun(partial))
                ways.append(partial)
        judge(entry, candidate, first, path, tick, bar)
        if came(entry) is not None:
            records.append((tuple(candidate), came(entry), untried))
        costs.calibrate(records)
        write(entry)

    def based():
        """The best route of each order searched, best first: the few that moves are made from."""
        bases = {}
        for known in sorted(routes, key=lambda known: known[1][-1]):
            bases.setdefault(known[0], known)
        return list(bases.values())[:args.bases]

    stopped = lambda: args.stop is not None and args.stop.exists()
    write()
    def unasked():
        """The pairs no route has taken and no search has measured, nearest first: (the ticks hoped, the
        target before, the target after, the soonest searched route that breaks the first with the second
        standing)."""
        pairs = []
        for before in (None, *order):
            for after in order:
                if after == before or (before, after) in costs.taken or (before, after) in costs.rough or (before, after) in surveyed:
                    continue
                donors = [known for known in routes if before is None or known[0].index(before) < known[0].index(after)]
                if donors:
                    pairs.append((costs.hoped(before, after), before, after, min(donors, key=lambda known: known[1][-1])))
        return sorted(pairs, key=lambda pair: pair[0])

    # A pair no route has taken is priced by a fit to those taken, and by what any search given up on it
    # had spent, which stands for good: nothing takes the pair again to say otherwise. On Zelda's course
    # a search of the first round, from the origin with nothing learned, spent 361 ticks on the pair from
    # the low right target to the one below the box and was given up; every order that goes that way was
    # priced 300 ticks over what it takes (31, asked directly) for nineteen rounds. A pair asked on its
    # own stretch, from a route's break of its first target until its second breaks, is a minute or two.
    for number in range(args.survey):
        if stopped() or not routes:
            break
        pair = next((pair for pair in unasked() if mine(('pair', pair[1], pair[2]))), None)
        if pair is None:
            break
        hoped, before, after, donor = pair
        count = donor[0].index(before) + 1 if before is not None else 0
        tick = donor[1][count - 1] if count else 0
        candidate = list(donor[0][:count]) + [after] + [slot for slot in donor[0][count:] if slot != after]
        by = tick + int(max(SURVEY, 4 * hoped))
        surveyed.add((before, after))
        row = {'pair': [before, after], 'from': tick, 'of': str(donor[2]), 'hoped': round(hoped), 'at': None, 'reached': None}
        if not args.dry:
            at, prefix = stretch(candidate, donor[2], tick, f'pair-{number:02d}', count + 1, by)
            row.update(at=at, reached=prefix and str(prefix))
            if prefix is not None:
                starts.append(begun(prefix))
                ways.append(prefix)
            else:
                costs.least[before, after] = max(costs.least.get((before, after), 0.0), FIRST * (by - tick))
        report['surveyed'].append(row)
        if args.dry:
            print(json.dumps(row))
        else:
            write()
    for number in range(args.joins):
        if stopped():
            break
        join = next((join for join in joins(routes, stands, joined) if join[0] <= best * JOIN and mine(join[1])), None)
        if join is None:
            join = next(((hoped, candidate, count, head, None) for hoped, candidate, count, head in
                         grafts(starts + grafted, [known[:2] for known in based()], costs.leg, joined)
                         if hoped < best and candidate not in searched and mine(candidate)), None)
        if join is None:
            break
        hoped, candidate, count, head, tail = join
        # From the break before the last target kept: the way on begins with how that one is come to
        # (from which side, at what speed), and that is searched with it.
        tick, name = head[1][count - 2] if count > 1 else 0, f'join-{number:02d}'
        joined[candidate] = hoped
        entry = {'order': list(candidate), 'hoped': hoped, 'best': finite(best), 'own': True, 'from': tick, 'of': str(head[2]),
                 'join': {'count': count, 'tail': tail and str(tail[2])}, 'first': None, 'again': [], 'route': None}
        if args.dry:
            report['searched'].append(entry)
            searched.add(candidate)
            print(json.dumps(entry))
            continue
        first, path = search(candidate, head[2], tick, name, best * slack(tick))
        entry.update(first=first, route=path and str(path))
        if path is None:
            entry['gave'] = reached(name, candidate)
            partial = args.output / f'{name}.reached.json'
            if partial.exists():
                entry['reached'] = str(partial)
                starts.append(begun(partial))
                ways.append(partial)
        judge(entry, candidate, first, path, tick)
        write(entry)
    # The orders a screen of many kept (frame_course --screen): each this search's to make, first.
    for number, candidate in enumerate(args.ask):
        if stopped():
            break
        if tuple(candidate) not in searched and mine(tuple(candidate)):
            pick(tuple(candidate), f'ask-{number:02d}', None, asked=True)
    moved_past = set()
    surveyed_throws = (pickle.loads(args.vocabulary.read_bytes()).get('throws', {}).get(origin.id) if args.passes and args.vocabulary is not None
                       and args.vocabulary.exists() else None)
    for number in range(args.passes):
        if stopped() or not within:
            break
        asked = []
        for base in based():
            with R.RouteSession((args.build_dir / 'scene-start-probe').resolve(), args.asset_root.resolve(), origin) as session, \
                    S.World(session, ticks=args.track_ticks, calibrate=False) as world, world.root.keep() as walker:
                found, ticks, places, *_ = F.breaks_of(walker, R.load_route(base[2], origin).pads)
                known = {}
                for (x, y, slot), (took, gone) in within.items():
                    if not gone:
                        known.setdefault(slot, []).append((x, y, float(took)))
                for field in {id(field): field for _, field in world.guide.samples}.values():
                    field.shoot(known)

                def away(slot, x, y, tick):
                    distance = world.guide.distance(slot, x, y, tick) if slot in known else None
                    return math.inf if distance is None else distance / costs.pace

                throw = throwing(world.guide, surveyed_throws, [slot for slot in found if slot not in costs.moving], costs.pace,
                                 costs.start) if surveyed_throws else None
                asked += [(saved, candidate, slot, goal, tick, base) for saved, candidate, slot, goal, tick in
                          passing(found, ticks, places, within, costs.hoped, away, throw, costs.start) if candidate not in searched]
        # One target's moves are all hoped alike (what is saved is its own leg), and a target once asked
        # about waits its turn behind those that have not been: the most to gain of each target first.
        # (By what the order is hoped to come to, its base's ticks less what is saved: a slow route's legs
        # are long, and the most is saved of the routes least worth it.)
        asked.sort(key=lambda row: (row[2] in moved_past, row[5][1][-1] - row[0]))
        passed = next((row for row in asked if mine(row[1])), None)
        if passed is None:
            break
        saved, candidate, slot, goal, tick, base = passed
        moved_past.add(slot)
        pick(candidate, f'pass-{number:02d}', base[1][-1] + 1, move=list(base[0]), passed={'target': slot, 'before': goal, 'tick': tick, 'saved': round(saved)})
    for number in range(args.moves):
        if stopped():
            break
        # Of the orders one move from the best few routes of different orders, the one the model hopes
        # most of, if it hopes better of it than of the route it is a move from. Reckoned through where
        # the fighter stands: an order one move from a refined route is cheap to ask about, and hope
        # is what finds one.
        # What a move is hoped to come to is its base's ticks and the difference the model makes between
        # the two orders. The model's figure for a route already searched is itself short of what the
        # route took (the best each pair has ever gone, which no one route has all of: 619 for a route
        # of 671 on Donkey Kong's course), so hope set against a base's ticks found three hundred
        # orders better than the best route, and set against the model's own figure for it, eight.
        near = []
        for base in based():
            own, took = costs.chain(base[0], True), base[1][-1] + 1
            near += [(took + costs.chain(candidate, True) - own, candidate, took, base[0])
                     for candidate in (nearby(base[0]) | segments(base[0]) if args.segments else nearby(base[0])) if candidate not in searched]
        move = next((move for move in sorted(move for move in near if move[0] < move[2]) if mine(move[1])), None)
        if move is None:
            break
        _, candidate, bar, base = move
        pick(candidate, f'move-{number:02d}', bar, move=list(base))
    for number in range(args.tries):
        if stopped():
            break
        while True:
            left = searched.union(*(nearby(base[0]) for base in based())) if args.beyond else searched
            # The few orders least by their pairs' sum, and of those the least reckoned through where the
            # fighter stands (chain): the sum takes each pair at the best it has ever gone, from wherever,
            # and the order it likes best is one no route could have all of. On Zelda's course, with twenty
            # more pairs measured, the picks by the sum alone got worse.
            if args.apart and args.claims is not None and args.claims.is_dir():
                named = [name.stem.split('-') for name in args.claims.glob('*.txt')]
                left = Apart(left, [tuple(map(int, name)) for name in named if len(name) == len(order) and all(part.isdigit() for part in name)], args.apart)
            candidate = min(ranked(order, costs, SHORTLIST, left, args.hopeful, args.rank_width), key=lambda listed: costs.chain(listed, args.hopeful))
            if mine(candidate):
                break
        pick(candidate, f'order-{number:02d}')
    return report


if __name__ == '__main__':
    main()
