#!/usr/bin/env python3
"""Refine a kept route by trying every input on every tick.

A tour run and its digs choose inputs by sampling: a controller's decisions,
some at random, each held for a few ticks. What they keep is what a sample
happened to try, so a route they have stopped improving can still stand ticks
behind what the fighter can do in every stretch: a move that reaches a target
from where the fighter already stands, a jump left a tick sooner, a landing
taken another way. Nothing in them looks at each tick and asks what every
input would do.

This search does. It walks a route's ticks from its first, holding a frontier
of states that are each a parked snapshot (a process of the route server,
half a megabyte apiece). On each tick every state tries each pad of a small
vocabulary for one tick; the children are told apart by a fine cell of the
fighter's state, a cell keeps the two of its children that lean furthest
either way, and the frontier is cut to a beam. All of a tick's requests go out before any reply is read
(route.exchange), so the snapshots run on every core at once and one process
directs them.

The cut needs an order of merit among states of one tick. The route's own
order of targets gives the stages (how many of its leading targets are
broken), and within a stage there are two. One is a state's guide distance
to the stage's target a few ticks on at its velocity (geometry.Guide, built
along the route so it sees what the route's breaks open): it knows the
course and nothing of the fighter, finds ways the route never took, and
where the short way round is one the fighter cannot take it draws every
state down it. The other is how far along the route's own way through the
stage a state is: the one way known to work, on which a state ahead of the
route is simply ahead. Each ranks a share of the beam. A beam cut on merit
alone fills with one idea's variants (the same jump drifted a little more or
less), so states are first grouped by what the fighter is doing (motion,
phase, facing, jumps left, the sign of its velocity, the targets broken) and
each group keeps only its few best. A stage is carried past the first break
of its target. The first state through a target is seldom the one best
placed for the target after it, and is often no state at all to go on from,
having taken the target on its way down a pit: retired on the first break
alone, a whole route's search led its route at nine targets, lost every one
of those leads to such states, and finished on the route's own states a tick
sooner. So nothing of a stage is retired until a state past it has stood on
ground, and then only the states that could not be ahead of the next
stage's best even once through: those whose ticks to their own target, and
the next stage's from there, come to more than its best has left. A fixed
count of ticks after the first landing retired an order's search just short
of the break that would have kept it.

A third, smaller share goes by a state's ticks until it has broken its
target and the one after (through), and a stage's states are retired by the
same reckoning: where a state comes out of a target is part of what it is
worth, and the cut is the only place that can be credited. The two targets
need not fall in their order, or apart: a state may pass its target by for
the one after, and one move that breaks both is found no other way.

An order other than the route's can be searched (--order), from the origin
or from a tick of a route. The ways then gone by are those of whatever
routes are given (--ways), each target's from every route that reaches it,
in whatever order that route took it: how a target is come at in the end
is much the same wherever the fighter came from. For a target no way is
known to, the second merit is how seldom the search has kept a state where
a state is, with a smaller share of the beam: where the guide's short way is
not the fighter's the states it draws pile up, and the ones somewhere new
are the way out. That finds a way; it took twice the ticks of a known one
where they were compared.

Both merits are judged not from where a state is but from where it will
first be able to act (settle): a committed state's place flatters it. An air
dodge is a burst of speed and then a helpless fall, a roll covers ground and
then stands through its ending, and a state that never acts again before it
dies is no state to go on from. It is followed twice, with the stick let go
and with it held toward its target, and judged by the better: what a climbing
special is worth is where it can be steered to.

The route's own states stay in the frontier whatever the cut says, so the
search completes no later than the route. Targets broken out of the route's
order are kept (they are part of the cell) and count when their turn comes.

Trying every pad from every state is mostly waste: mid-animation nothing but
the stick matters, and often nothing at all. Which pads can differ is
learned as the search goes (Vocabulary): states are sorted into kinds by
what decides it (motion, frame, airborne, falling, jumps, buttons held), a
kind's first expansions try everything, and pads whose children have always
shared a cell become one choice.

Some inputs change nothing a cell holds on the tick they are given and
something on a later one, and a search that tells states apart by their
cells cannot make them: the two children are one state to it, and the first
is kept. Three were found, each by a route that a player would not have
played. The stick on the last tick of the squat before a jump is the jump's
speed sideways, read a tick late: the search jumped straight up from every
floor of a course for a day, and crossed gaps on second jumps and air dodges.
So a kind's first expansions also follow each pad with a few ticks of
nothing, pads whose children share a cell and then part are choices of their
own, and such a pad's child is a state of its own (its latent rank is part
of what keys it). That is learned, and covers whatever else is read late.
Two more need an input sustained or timed, which no few ticks of nothing
show. The jump button let go at any time in the squat makes the hop a short
one: a squat's states look the same either way, so both are tried on each of
its ticks; without that a full hop was nowhere in what the search could try.
And a shield press in the ticks before an aerial lands halves the landing:
the search presses it on alternate ticks of every aerial, as a player would.

The route written is a native prediction like any other.
"""
import argparse
import json
import math
import pickle
import random
import struct
import time
from pathlib import Path

import geometry as G
import route as R
import sim as S
import techniques as T
from dtm_intake import ROOT, require

BUTTONS = ((), ('X',), ('A',), ('B',), ('L',))
# Half tilts give what a full tilt cannot on a state's first tick: a walk, a tilt attack, a finer drift.
HALF = ((-40, 0), (40, 0), (0, 40), (0, -40))
STICKS = ((0, 0),) + tuple(xy for name, xy in sorted(T.STICKS.items()) if name != 'neutral') + HALF
SHIELD = BUTTONS.index(('L',)) * len(STICKS)
JUMP = BUTTONS.index(('X',)) * len(STICKS)
SQUAT = 24      # ftCo_MS_KneeBend
# ftCo_MS_* whose animation frame changes nothing the fighter can do: standing, walking, running, jumping,
# falling and crouching. Told apart by frame, a fighter waiting in place would be a new state every tick.
FREE = frozenset((14, 15, 16, 17, 21, *range(25, 38), 40))
AERIALS = range(65, 70)
COMPLETED = 6
POSITION, VELOCITY = 1.0, 0.25    # the fine cell's grain, in stage units and units per tick
AHEAD = 4.0                       # ticks of its velocity a state is judged ahead of itself
HORIZON = 90                      # ticks a state that cannot act is followed for
NEAR = 4.0                        # units to the side of its target within which a followed state is not steered
PACE = 0.5                        # least units a tick the guide's distance is priced at
PLACE = 8.0                       # units to a side of the places whose visits a routeless search counts
LINGER = 6                        # times --delta a stage is carried at most after one past it is sound
SPENT = 20.0                      # ticks a jump the route still had where a state has used it counts in its trail
HIT = 6.0                         # guide distance at a place a known break was made from, the target over a wall or not
STRAY = 1.0                       # ticks a unit of distance from the route's way counts in a state's trail
SURE = 0.1                        # share of the beam kept first for states sure of their stage's target and the one after
FALL = 0.4                        # of that, for a unit a state stands above the way: a fall is the cheapest way a fighter moves
OFF_GRID = 20.0                   # added to a straight line where the guide has no path
ROOTS = 32                        # replays of frontier states run at once when the frontier is re-rooted
SAVE = 100                        # ticks between writes of the vocabulary
# A fine cell with the pad's button, the ticks stalled and the pad's latent rank, packed for the hash that keys a
# seen state: a tuple's own hash takes -1 and -2 for one value, and velocities a grain apart are two states.
FINE = struct.Struct('<15i')
RIDERS = 16                       # states riding one route at once, each a different count of ticks ahead of it
KEEPS = 128                       # parents asked for their children at once; the pool's socket queues only so many


def physical(state):
    """The fine cell: states it holds apart differ in what the fighter can do from here."""
    x, y = state['position']
    vx, vy = state['velocity']
    motion = state['motion_id']
    return (motion, -1 if motion in FREE else int(state['anim_frame']), round(x / POSITION), round(y / POSITION),
            round(vx / VELOCITY), round(vy / VELOCITY), state['facing'] > 0, state['jumps_used'],
            state['ground_or_air'], state['broken_targets'], state['allow_interrupt'], state['wall'])


def kind(state, held):
    """What decides which pads can differ from a state."""
    motion = state['motion_id']
    return (motion, -1 if motion in FREE else int(state['anim_frame']), state['ground_or_air'],
            state['velocity'][1] < 0, state['jumps_used'], held, state['allow_interrupt'], state['on_platform'],
            state['wall'])


def niche(state):
    """What the fighter is doing: the group a state competes in for the beam."""
    motion = state['motion_id']
    vx, vy = state['velocity']
    return (state['broken_targets'], motion, -1 if motion in FREE else int(state['anim_frame']) // 3,
            state['ground_or_air'], min(state['jumps_used'], 2), state['facing'] > 0,
            (vx > 0.3) - (vx < -0.3), (vy > 0.5) - (vy < -0.5))


class Vocabulary:
    """The pads worth trying from each kind of state. A kind's first LEARN
    expansions try every pad, alone and followed by LATER ticks of nothing;
    pads whose children shared a cell every time, then and after, are one
    choice from then on, the first of them. A kind is tried whole again now
    and then, which can only split choices further.

    Pads whose children share a cell and part afterwards are latent: what
    they did is in no cell yet. Each has a rank among the choices that share
    its cell (0 for the first), which keys its child apart from theirs."""
    LEARN, AGAIN, LATER = 3, 0.02, 3

    def __init__(self, pads, seed=0):
        # known: {kind: [expansions learned from, each pad's class by its child's cell, the choices,
        #                each pad's class by its child's cell and the cell LATER ticks on, each pad's latent rank]}
        self.pads, self.known, self.random = pads, {}, random.Random(seed)

    def choose(self, key):
        """The pads to try, or None for all of them (the expansion is then learned from)."""
        entry = self.known.get(key)
        if entry is None or entry[0] < self.LEARN or self.random.random() < self.AGAIN:
            return None
        return entry[2]

    def learn(self, key, cells, later):
        """`cells`: the child cell of every pad from one state of the kind, None for a pad that ends the run.
        `later`: the same LATER ticks of nothing on."""
        entry = self.known.setdefault(key, [0, [0] * self.pads, None, [0] * self.pads, [0] * self.pads])
        near, whole = {}, {}
        entry[1] = [near.setdefault(pair, len(near)) for pair in zip(entry[1], cells)]
        entry[3] = [whole.setdefault(triple, len(whole)) for triple in zip(entry[3], cells, later)]
        entry[0] += 1
        first = {}
        for pad, label in enumerate(entry[3]):
            first.setdefault(label, pad)
        entry[2] = sorted(first.values())
        beside, ranks = {}, {}
        for pad in entry[2]:
            ranks[entry[3][pad]] = beside[entry[1][pad]] = beside.get(entry[1][pad], -1) + 1
        entry[4] = [ranks[label] for label in entry[3]]

    def rank(self, key, pad):
        """A pad's latent rank from a kind of state: 0 unless it shares its child's cell with an earlier choice."""
        entry = self.known.get(key)
        return entry[4][pad] if entry is not None else 0

    def save(self, path):
        path.write_bytes(pickle.dumps({'pads': self.pads, 'grain': (POSITION, VELOCITY), 'later': self.LATER, 'known': self.known}))

    def load(self, path):
        """What an earlier search of the same fighter learned: kinds are the fighter's, not the course's.
        Pads are one choice at a grain of cell, so what was learned at another is not taken. What was
        learned without looking past a pad's own tick is kept and learned from again."""
        kept = pickle.loads(path.read_bytes())
        if kept['pads'] == self.pads and tuple(kept.get('grain', (1.0, 0.25))) == (POSITION, VELOCITY):
            self.known = kept['known']
            if kept.get('later') != self.LATER:
                self.known = {key: [0, entry[1], entry[2], list(entry[1]), [0] * self.pads] for key, entry in self.known.items()}


def lodge(fresh, fine, child):
    """Put a child in its fine cell, which holds the two that lean furthest either way: {fine: the one moving
    least to the right, ~fine: the one moving most, where they differ}.

    A cell's states are one state to the search, and one tick of the stick held in the air changes a
    fighter's speed by less than a cell is wide. Kept by the first to arrive, a cell went to the child with
    the stick let go, tick after tick: a drift held was a drift given up wherever it did not cross a cell's
    edge, a fall ran at four fifths of the fighter's air speed, and an attack that had to be carried to its
    target was dropped a tick after its rollout had found the break. What is sustained is what leans."""
    low = fresh.get(fine)
    if low is None:
        fresh[fine] = child
        return
    speed, high = child[2]['velocity'][0], fresh.get(~fine, low)
    if speed < low[2]['velocity'][0]:
        fresh[fine] = child
        fresh.setdefault(~fine, low)
    elif speed > high[2]['velocity'][0]:
        fresh[~fine] = child


class Node:
    """A frontier state: its snapshot, and the pad that made it from its parent."""
    __slots__ = ('parent', 'pad', 'snapshot', 'state', 'held', 'stall', 'rides')

    def __init__(self, parent, pad, snapshot, state, held=0, stall=0, rides=None):
        self.parent, self.pad, self.snapshot, self.state = parent, pad, snapshot, state
        # `held`: the button of its pad, since a press is read on its edge. `stall`: ticks its cell has not
        # changed (a hit's freeze), without which the frozen state would lose its cell to itself.
        # `rides`: for a state taking a known route's inputs, the route (a Rail) and its tick the state stands at.
        self.held, self.stall, self.rides = held, stall, rides

    def pads(self):
        out, node = [], self
        while node.parent is not None:
            out.append(node.pad)
            node = node.parent
        return out[::-1]


def free(state):
    """Whether the fighter takes input: route_server's own test (ROUTE_ACTIONABLE)."""
    motion = state['motion_id']
    return not state['input_disabled'] and (14 <= motion <= 34 or 39 <= motion <= 42 or bool(state['allow_interrupt']))


def joint(state):
    """What two states share when one's inputs can be expected to do for the other."""
    x, y = state['position']
    vx, vy = state['velocity']
    motion = state['motion_id']
    return (state['broken_targets'], motion, -1 if motion in FREE else int(state['anim_frame']), math.floor(x / 2), math.floor(y / 2),
            round(vx), round(vy), state['facing'] > 0, state['jumps_used'], state['ground_or_air'])


class Rail:
    """A route whose inputs a state can take from where it stands as the route once stood: its pads, the
    joint of its state after each tick, and for each joint the last tick it stands so."""

    def __init__(self, pads, joints):
        self.pads, self.joints, self.leads = pads, joints, set()
        self.last = {key: tick for tick, key in enumerate(joints)}


def breaks_of(snapshot, pads):
    """A route's order of targets, the tick each breaks at, and where the fighter is, how many jumps it has
    used, whether it can act and its joint after each tick (the first of each is the snapshot's own),
    walked on `snapshot`, which is spent."""
    order, ticks, mask = [], [], snapshot.state['broken_targets']
    places, jumps, joints = [tuple(snapshot.state['position'])], [snapshot.state['jumps_used']], [joint(snapshot.state)]
    acts = [free(snapshot.state)]
    for tick, pad in enumerate(pads, 1):
        state = snapshot.step((pad,))
        places.append(tuple(state['position']))
        jumps.append(state['jumps_used'])
        acts.append(free(state))
        joints.append(joint(state))
        new = state['broken_targets'] & ~mask
        for slot in range(new.bit_length()):
            if new >> slot & 1:
                order.append(slot)
                ticks.append(tick)
        mask = state['broken_targets']
        if state['terminal']:
            break
    return order, ticks, places, jumps, acts, joints


class Beam:
    def __init__(self, session, world, pads, args, vocabulary, log, order=None, ways=()):
        """`pads`: the route followed. With `order`, that order is searched instead, from the origin or from
        the tick of `pads` that run() is given, and nothing of the route past it is used. `ways` are the
        pads of other routes whose ways to each target are gone by as well, whatever their orders."""
        self.session, self.world, self.route, self.args, self.vocabulary, self.log = session, world, pads, args, vocabulary, log
        origin = session.origin
        base = S.Actions(origin, 'full')
        self.pads = [base.pad(buttons, stick) for buttons in BUTTONS for stick in STICKS]
        self.expansions, self.rollouts, self.trails, self.visits, self.ways, self.hits = 0, 0, {}, {}, {}, set()
        self.rails = []
        if order is not None:
            self.order, self.breaks, self.places = list(order), None, None
            with world.root.keep() as walker:
                # What the kept inputs' breaks open or close; past them the neutral run's geometry stands.
                self.guide = S.Guide.along(walker, pads[:args.from_tick], world.track, world.guide)
            self.pace = [args.pace] * len(self.order)
        else:
            with world.root.keep() as walker:
                # Along the route: what its breaks open or close is in no neutral run.
                self.guide = S.Guide.along(walker, pads, world.track, world.guide)
            with world.root.keep() as walker:
                self.order, self.breaks, self.places, jumps, acts, joints = breaks_of(walker, pads)
            self.rails.append(Rail(pads, joints))
            # The pace the route itself makes over each stage, from when it first moves: what a unit of guide
            # distance is worth in ticks there, so that distance and ticks waited can be weighed together.
            self.pace = []
            for stage, slot in enumerate(self.order):
                first, last = self.breaks[stage - 1] if stage else 0, self.breaks[stage]
                moved = next((tick for tick in range(first, last) if math.dist(self.places[tick], self.places[first]) > 1.0), first)
                self.pace.append(max(PACE, self.reach(slot, *self.places[first], 0.0, 0.0, first) / max(1, last - moved)))
            self.learn(self.order, self.breaks, self.places, jumps, acts)
        for other in ways:
            with world.root.keep() as walker:
                *way, joints = breaks_of(walker, other)
            self.learn(*way)
            self.rails.append(Rail(other, joints))
        # As far apart as two targets can be and one move still be hoped to break both (back).
        self.span = 2.0 * max((math.hypot(across, up) for across, up in self.hits), default=0.0)
        if args.hits and self.hits:
            # The guide counts a target reached from within a short way of it round the walls. A hit takes
            # no notice of walls: a target over a floor breaks to an attack from under the floor, and the
            # guide prices that place by the way round to the top. Wherever a known route's fighter stood
            # to a target it broke, a target is counted in reach from as well, either way round.
            seeds = tuple((across, up, HIT) for across, up in sorted(self.hits))
            for field in {id(field): field for _, field in self.guide.samples}.values():
                field.reseed(seeds)
        # What a state that cannot act is followed with (settle): the stick held to a side, or let go, and
        # out of an aerial the shield pressed on alternate ticks as expand() presses it, for the landing it halves.
        sides = {0: 0, -1: STICKS.index((-T.FULL, 0)), 1: STICKS.index((T.FULL, 0))}
        self.rest = {side: (R.Step(self.pads[stick], 0, HORIZON, 'actionable'),) for side, stick in sides.items()}
        self.landing = {side: tuple(R.Step(pad, 0, 1, 'actionable') for _ in range(HORIZON // 2)
                                    for pad in (self.pads[SHIELD + stick], self.pads[stick])) for side, stick in sides.items()}

    def learn(self, order, breaks, places, jumps, acts):
        """A route's way to each of its targets: the places it passes after the target before, each with the
        ticks it then had left to the break and the jumps it had used. And where its fighter was to each
        target as it broke: how far across and how far below.

        A way ends where the route last chose: the last place it could act from before the break. Past
        that the route is inside the move that breaks the target, and a state at one of those places
        without the move begun is not that many ticks from the break. Counted as if it were, states that
        fell to where a back air had landed, the back air not begun, led their stage with nothing left
        to go by the way, and the states that had begun it, ten ticks from the break and twenty-five from
        acting again, were cut behind them: a twelve-tick lead on a fall ended standing on the floor."""
        for slot, first, last in zip(order, [0] + breaks, breaks):
            press = next((tick for tick in range(last, first - 1, -1) if acts[tick]), last)
            self.ways.setdefault(slot, []).extend(
                (x, y, last - tick, used) for tick, ((x, y), used) in enumerate(zip(places[first:press + 1], jumps[first:press + 1]), first))
            (tx, ty), (x, y) = self.world.track[min(last, len(self.world.track) - 1)][slot], places[last]
            self.hits.add((round(abs(tx - x)), round(ty - y)))

    def stage(self, mask):
        for index, slot in enumerate(self.order):
            if not mask >> slot & 1:
                return index
        return len(self.order)

    def reach(self, slot, x, y, vx, vy, tick):
        """Guide distance to a target from where a fighter will be shortly, at its velocity; from where it
        is if that is inside a wall; a straight line and a charge where the guide has no path."""
        distance = self.guide.distance(slot, x + AHEAD * vx, y + AHEAD * vy, tick)
        if distance is None:
            distance = self.guide.distance(slot, x, y, tick)
        if distance is None:
            tx, ty = self.world.track[min(tick, len(self.world.track) - 1)][slot]
            distance = math.hypot(tx - x, (ty - y) * (G.UPWARD if ty > y else 1.0)) + OFF_GRID
        return distance

    def broke(self, state, end, stage):
        """Ticks from a state to when, on its way to `end`, it has broken more than `stage` of the order's
        leading targets: a rollout reports its state at every break (settle)."""
        for tick, mask in end.get('marks', ()):
            if self.stage(mask) > stage:
                return tick - state['tick']
        return end['tick'] - state['tick']

    def merits(self, state, end, stage):
        """A state's two merits, each an estimate of the ticks to its stage's break (less is better), judged
        from `end`: the state itself if it can act, else where it will first be able to.

        By the guide: the distance to the stage's target at the pace the route made there. By a known way:
        trail(), or the guide's again where none is known."""
        if stage == len(self.order):
            return 0.0, 0.0      # every target is broken; the course ends on a later tick
        wait = end['tick'] - state['tick']
        if end['terminal'] or self.stage(end['broken_targets']) > stage:
            # Its way to acting again breaks the target: the ticks to the break are all it has left, and
            # no more is made of it than that. Put ahead of every state not yet sure of its target, such
            # states are every drift and timing of whichever attack lands first, and they filled the beam:
            # the state that waits two ticks for the attack that sets up the target after was never kept.
            # To the break and not to where it can act again, which is what a way's ticks are counted to:
            # the move's ending is paid by what comes after (through).
            wait = self.broke(state, end, stage)
            return wait, wait
        distance = self.reach(self.order[stage], *end['position'], *end['velocity'], end['tick'])
        if self.args.onward:
            # Of two states as near their target, the one on the side of the next is ahead, and only the
            # cut can keep it: its lead shows a stage later.
            mask = end['broken_targets']
            after = next((slot for slot in self.order[stage + 1:] if not mask >> slot & 1), None)
            if after is not None:
                distance += self.args.onward * self.reach(after, *end['position'], *end['velocity'], end['tick'])
        by_guide = wait + distance / self.pace[stage]
        return by_guide, wait + self.trail(end, self.order[stage]) if self.order[stage] in self.ways else by_guide

    def after(self, end, index):
        """About the ticks from where a state is to the break of the order's target `index`, by a known way
        to it, or by the guide where none is known.

        By the way where there is one, and not by the lesser of the two: the guide's figure is the hopeful
        one wherever its short way round is not the fighter's, and the lesser of the two is then always it."""
        slot = self.order[index]
        if slot in self.ways:
            return self.trail(end, slot)
        return self.reach(slot, *end['position'], *end['velocity'], end['tick']) / self.pace[index]

    def back(self, stage, tick):
        """What a state that passes its stage's target by for the one after is taken to owe for the one
        passed. Nothing, where one move might take both: the two no further apart than twice the furthest
        a known break was made from, which is as far as the fighter is known to reach either way. Else
        the way back from the one to the other by the guide."""
        track = self.world.track[min(tick, len(self.world.track) - 1)]
        (ax, ay), (bx, by) = track[self.order[stage]], track[self.order[stage + 1]]
        if math.hypot(bx - ax, by - ay) <= self.span:
            return 0.0
        return self.reach(self.order[stage], bx, by, 0.0, 0.0, tick) / self.pace[stage]

    def through(self, state, merit, end, stage):
        """About the ticks until a state has broken its stage's target and the one after it, `merit` being
        merits() of it from `end`. Of two states as soon through their target, the one that comes out
        nearer the next is ahead, and the fall that takes a target on its way to the next is ahead of the
        one that stops for it: the cut is the only place that can be credited, and the states of a stage
        are retired by the same reckoning, against what the stage after has left to the same two.

        The two need not fall in their order, or apart. A state may pass its target by for the one after
        and take the first with it or after it, and is then reckoned by its ticks to the second and what
        it owes for the first (back). One move that breaks two targets is found by nothing else: the
        states that break the first alone are a stage ahead from that tick, and reckoned to its own
        target first, a state that has gone past it is behind them for good. So was every such state
        on Bowser's course, where a jab took the second target twenty ticks before an up air that
        would have had it with the third."""
        if stage + 1 >= len(self.order):
            return merit[1]
        mask, wait = end['broken_targets'], end['tick'] - state['tick']
        if mask >> self.order[stage + 1] & 1:
            # The target after is broken already: its own is all it has left, or its way to `end` breaks both.
            return self.broke(state, end, stage + 1) if mask >> self.order[stage] & 1 else merit[1]
        onward = self.after(end, stage + 1)
        if mask >> self.order[stage] & 1:
            return wait + onward            # from where it can act again, its own target broken on the way
        if not self.args.passing:
            return merit[1] + onward
        return min(merit[1], wait + self.back(stage, end['tick'])) + onward

    @staticmethod
    def place(state, stage):
        x, y = state['position']
        return stage, math.floor(x / PLACE), math.floor(y / PLACE)

    def trail(self, state, slot):
        """The ticks left to a target's break by a way known to reach it: for the place a known route
        passes on its way to the target that is best to make for, the ticks it had left there, a unit of
        the way round the walls to the place counting STRAY ticks and a jump the route still had there,
        and the state has used, SPENT. (Not the other way about: a jump the state has kept and the route
        had used, counted in its favour, put every state standing under a target it had fallen past
        ahead of the ones that had broken it.) The guide knows the course's walls and nothing of the fighter:
        where the short way round is one it cannot take, distance alone draws the whole beam down it, and
        a route's way is one known to work.

        Round the walls, since a state under the platform a way runs along is not near the way: measured
        straight, an order's search sat beneath its next target's platform for sixty ticks, close to the
        way by every reckoning but the fighter's."""
        (x, y), (vx, vy), used = state['position'], state['velocity'], min(state['jumps_used'], 2)
        field = self.guide.field_at(state['tick'])
        key = (id(field), slot, used)
        costs = self.trails.get(key)
        if costs is None:
            costs = self.trails[key] = field.spread([(px, py, ticks + SPENT * (used > had)) for px, py, ticks, had in self.ways[slot]], STRAY, FALL)
        cell = field.open_cell(x + AHEAD * vx, y + AHEAD * vy)
        if cell is None or math.isinf(costs[cell]):
            cell = field.open_cell(x, y)
        if cell is None or math.isinf(costs[cell]):
            # Inside a wall by the grid's reckoning: the straight line, and a charge.
            return OFF_GRID + min(ticks + STRAY * math.hypot(px - x, py - y) + SPENT * (used > had) for px, py, ticks, had in self.ways[slot])
        return costs[cell]

    def expand(self, frontier, tick):
        """Every frontier state's children by the pads worth trying: {fine cell: (parent, pad, state, held, stall)},
        a cell keeping the two that lean furthest either way (lodge), and the first child that completes the
        course, if any."""
        origin, count = self.session.origin, len(STICKS)
        asked, requests = [], []
        for node in frontier:
            key = kind(node.state, node.held)
            chosen = self.vocabulary.choose(key)
            whole = chosen is None
            if whole:
                chosen = range(len(self.pads))
            elif node.state['ground_or_air'] and node.state['motion_id'] in AERIALS and tick % 2:
                # The shield press that halves an aerial's landing shows in no cell, so it is in no choice.
                chosen = [pad + SHIELD if pad < count and pad + SHIELD not in chosen else pad for pad in chosen]
            elif node.state['motion_id'] == SQUAT and node.held == JUMP // count:
                # Nor does the jump button let go during the squat, which makes the hop a short one when
                # the squat ends: every frame of it looks the same held or not. Both are tried, and the
                # button held is part of the fine cell, so both are kept.
                chosen = list(chosen) + [pad + JUMP for pad in chosen if pad < count and pad + JUMP not in chosen]
            branches = [(self.pads[pad],) for pad in chosen]
            if whole:
                # What each pad leaves behind it that its own tick does not show: the pad, and then nothing.
                branches += [(self.pads[pad],) + (self.pads[0],) * self.vocabulary.LATER for pad in chosen]
            requests.append((node.snapshot, R.branch_request(origin, branches), len(branches)))
            asked.append((node, key, chosen, whole))
        fresh, done = {}, None
        for (node, key, chosen, whole), replies in zip(asked, R.exchange(requests, 'branch')):
            self.expansions += len(replies)
            states = [None if reply['child_status'] else before['state'] for reply, before in replies[:len(chosen)]]
            cells = [None if state is None else physical(state) for state in states]
            if whole:
                later = [None if reply['child_status'] else (physical(before['state']), before['state']['terminal'])
                         for reply, before in replies[len(chosen):]]
                self.vocabulary.learn(key, cells, later)
            before = physical(node.state)
            for pad, state, cell in zip(chosen, states, cells):
                if state is None:
                    continue
                if state['terminal']:
                    if state['outcome'] == COMPLETED and done is None:
                        done = (node, pad)
                    continue
                held = pad // count
                stall = node.stall + 1 if cell == before else 0
                fine = hash(FINE.pack(*cell, held, stall, self.vocabulary.rank(key, pad)))
                if fine not in self.seen and ~fine not in self.seen:
                    lodge(fresh, fine, (node, pad, state, held, stall))
        return fresh, done

    def settle(self, fresh):
        """{fine cell: the states each child is judged from}: itself if it can act, else where it first can
        (or HORIZON ticks on) with the stick let go and with it held toward its stage's target, the shield
        pressed out of an aerial. Children that die first either way are dropped from `fresh`.

        A state's place says little while it is committed: an air dodge is a burst of speed and then a
        helpless fall, a roll covers ground and then stands through its ending, and judged where they are
        both lead the beam for the ticks that matter and are behind for good after. Where a state comes
        out of what it has begun is what it is worth, and one that never comes out is worth nothing: left
        in, a fall into a pit past the target is the first state through every stage. The stick matters
        to where: a special that climbs and then falls helpless comes down where it went up unless it is
        steered, and followed with the stick let go no climb by one is ever worth its ticks."""
        origin, ends, families = self.session.origin, {}, {}
        for fine, (node, pad, state, _, _) in fresh.items():
            motion = state['motion_id']
            if free(state):
                ends[fine] = [state]
                continue
            sides, stage = [0], self.stage(state['broken_targets'])
            if stage < len(self.order):
                tick = state['tick']
                across = self.world.track[min(tick, len(self.world.track) - 1)][self.order[stage]][0] - state['position'][0]
                if abs(across) > NEAR:
                    sides.append(1 if across > 0 else -1)
            rests = self.landing if state['ground_or_air'] and motion in AERIALS else self.rest
            asked = families.setdefault(id(node), (node, [], []))
            for side in sides:
                asked[1].append(fine)
                # With checkpoints: the state at every break on the way, for the tick of each (broke).
                asked[2].append(R.Program((R.Step(self.pads[pad], 1, 1),) + rests[side], HORIZON + 1, False, True))
        requests = [(node.snapshot, R.program_request(origin, node.state['tick'], programs), len(programs))
                    for node, _, programs in families.values()]
        for (_, fines, _), replies in zip(families.values(), R.exchange(requests, 'program')):
            self.rollouts += len(fines)
            for fine, (reply, before) in zip(fines, replies):
                end = None if reply['child_status'] else before['state']
                if end is not None and not (end['terminal'] and end['outcome'] != COMPLETED):
                    end['marks'] = [(seen['tick'], seen['broken_targets']) for seen in before['states']]
                    ends.setdefault(fine, []).append(end)
        for fine in [fine for fine in fresh if fine not in ends]:
            del fresh[fine]
        return ends

    def cut(self, fresh, ends, depth):
        """The children kept: per stage, each niche's best few by each merit, then the best of those."""
        staged = {}
        for fine, (_, _, state, _, _) in fresh.items():
            stage = self.stage(state['broken_targets'])
            if stage not in self.first:
                self.first[stage] = depth
                self.log({'event': 'stage', 'stage': stage, 'depth': depth, 'tick': state['tick'],
                          'route': self.breaks and (self.breaks[stage - 1] if stage else 0)})
            if not state['ground_or_air'] and stage not in self.sound:
                for earlier in range(stage + 1):
                    self.sound.setdefault(earlier, depth)
                self.log({'event': 'sound', 'stage': stage, 'depth': depth, 'tick': state['tick']})
            later = self.sound.get(stage + 1)
            if later is not None and depth > later + self.args.delta * LINGER:
                continue
            merits = [self.merits(state, end, stage) for end in ends[fine]]
            # Through the target and the one after: each end's ticks until both are broken.
            through = min(self.through(state, merit, end, stage) for merit, end in zip(merits, ends[fine])) \
                if stage < len(self.order) else 0.0
            # Sure of both: its way to acting again breaks its target and the one after. Its ticks are to
            # where it can act and a stage's are to a break, so it is not held to the stage's bound.
            both = stage + 1 < len(self.order) and any(self.stage(end['broken_targets']) > stage + 1 for end in ends[fine])
            staged.setdefault(stage, {}).setdefault(niche(state), []).append(
                (min(merit[0] for merit in merits), min(merit[1] for merit in merits), fine, through, both))
        # A stage with a sound one after it keeps the states that can still be ahead of that one's best
        # once both stages' targets are broken: their ticks to that, against its best's.
        for stage in sorted(staged):
            if stage + 1 in staged and stage + 1 in self.sound and stage + 1 < len(self.order):
                bound = min(member[1] for members in staged[stage + 1].values() for member in members) + self.args.delta
                for key, members in list(staged[stage].items()):
                    members[:] = [member for member in members if member[3] <= bound or member[4]]
                    if not members:
                        del staged[stage][key]
                if not staged[stage]:
                    del staged[stage]
        along = lambda member: (member[1], member[0])
        onward = lambda member: (member[3], member[0])
        seldom = lambda member: (self.visits.get(self.place(fresh[member[2]][2], stage), 0), member[0])
        chosen = []
        for stage, niches in staged.items():
            known = stage == len(self.order) or self.order[stage] in self.ways
            shares = [(along, int(self.args.beam * self.args.follow) if known else 0),
                      (onward, int(self.args.beam * self.args.through)),
                      (seldom, int(self.args.beam * (self.args.wander if known else self.args.roam)))]
            picked = set()
            for members in niches.values():
                picked.update(sorted(members)[:self.args.per])
                picked.update(sorted((member for member in members if member[4]), key=onward)[:self.args.per])
                for by, share in shares:
                    if share:
                        picked.update(sorted(members, key=by)[:self.args.per])
            # Sure of two targets by one move, first: reckoned to where it can act again, such a state is
            # behind every state that only hopes to be through both sooner, and there are never many.
            taken = [member for member in sorted(picked, key=onward) if member[4]][:int(self.args.beam * SURE)]
            picked.difference_update(taken)
            for by, share in shares:
                best = sorted(picked, key=by)[:share]
                picked.difference_update(best)
                taken += best
            chosen += taken + sorted(picked)[:self.args.beam - len(taken)]
        return [member[2] for member in chosen], {stage: self.describe(niches, fresh) for stage, niches in staged.items()}

    @staticmethod
    def describe(niches, fresh):
        """A stage's children for the log: how many, and the best by each merit (the merits, then where and how it is)."""
        members = [member for group in niches.values() for member in group]
        out = {'count': len(members)}
        for name, best in (('guide', min(members)), ('trail', min(members, key=lambda member: (member[1], member[0])))):
            state = fresh[best[2]][2]
            out[name] = [round(best[0], 1), round(best[1], 1), *(round(value, 1) for value in state['position'] + state['velocity']),
                         state['motion_id'], state['ground_or_air'], state['jumps_used']]
        return out

    def keep(self, frontier, fresh, chosen):
        """The next frontier: a snapshot per chosen child, forked from its parent, and the next state of
        every state that rides a route.

        A state rides a route when it takes the route's inputs from where it stands as the route once
        stood. The route followed rides itself from the start. A child that stands as a known route
        stands at a later tick than the child's own is put on that route too, one to each count of ticks
        ahead: the rest of the route is then a way to the end from there, that many ticks sooner, and
        one the cut would have to find again input by input, against every state that looks nearer. (It
        did not: a state seventeen ticks ahead of its route at the top of Bowser's staircase finished
        level with it, pass after pass, where the route's own inputs from there finish seventeen ahead.)
        A rider stays one for as long as it has broken the targets the route had by the same tick of its own."""
        origin, pool = self.session.origin, self.session.snapshot_pool()
        families, boarded = {}, {}
        for rail in self.rails:
            rail.leads = {node.rides[1] - node.state['tick'] for node in frontier if node.rides is not None and node.rides[0] is rail}
        for fine, (node, pad, state, held, stall) in fresh.items():
            key = joint(state)
            for rail in self.rails:
                tick = rail.last.get(key)
                if tick is None or tick >= len(rail.pads):
                    continue
                # One rider to each lead a route has not got one at, and no more than RIDERS to a route but
                # for one further ahead than any: a rider that is going to miss a target rides until it does.
                lead = tick - state['tick']
                if lead > 0 and lead not in rail.leads and (len(rail.leads) < RIDERS or lead > max(rail.leads)):
                    rail.leads.add(lead)
                    boarded[fine] = (rail, tick)
        for fine in dict.fromkeys(list(chosen) + list(boarded)):
            node, pad, state, held, stall = fresh[fine]
            self.seen.add(fine)
            place = self.place(state, self.stage(state['broken_targets']))
            self.visits[place] = self.visits.get(place, 0) + 1
            families.setdefault(id(node), (node, []))[1].append((self.pads[pad], state, held, stall, boarded.get(fine)))
        for node in frontier:
            if node.rides is not None and node.rides[1] < len(node.rides[0].pads):
                rail, tick = node.rides
                families.setdefault(id(node), (node, []))[1].append((rail.pads[tick], None, 0, 0, (rail, tick + 1)))
        out, families = [], list(families.values())
        for start in range(0, len(families), KEEPS):
            part = families[start:start + KEEPS]
            requests = [(node.snapshot, b''.join(R.keep_request(origin, (pad,)) for pad, *_ in children), len(children))
                        for node, children in part]
            for (node, children), replies in zip(part, R.exchange(requests, 'kept')):
                for (pad, state, held, stall, rides), (reply, _) in zip(children, replies):
                    if not reply['pid']:
                        continue
                    snapshot = pool.accept(reply['pid'], self.session)
                    if state is None:
                        # The next state of a rider: no cell of the search's, so its own is marked seen.
                        state = snapshot.state
                        self.seen.add(hash(FINE.pack(*physical(state), 0, 0, 0)))
                        rail, tick = rides
                        # It rides for as long as it has broken what the route had by then. Asked to go on
                        # standing just as the route did, a rider a third of a unit off was let go within
                        # ticks, and it is such riders that finish: the route's inputs forgive that much.
                        if tick >= len(rail.joints) or state['broken_targets'] != rail.joints[tick][0]:
                            rides = None
                    child = Node(node, pad, snapshot, state, held, stall, rides)
                    if state['terminal']:
                        if state['outcome'] == COMPLETED and self.finished is None:
                            self.finished = child
                        snapshot.close()
                        continue
                    out.append(child)
                    if rides is None:
                        self.leaders.setdefault(self.stage(state['broken_targets']), child)
                    elif node.rides is None:
                        self.log({'event': 'rides', 'tick': state['tick'], 'of': rides[1], 'route': self.rails.index(rides[0])})
        return out

    def reroot(self, frontier, start):
        """Every frontier state again, replayed from the origin.

        A snapshot is a fork of its parent's, and forking costs more with every generation of ancestry
        behind it: a whole route's search, left to itself, ran at a seventh of its pace by its 500th tick
        with nine tenths of the machine's time in the kernel. A replayed state has none of that ancestry,
        and replaying a frontier takes a second or two on every core."""
        origin, pool, before = self.session.origin, self.session.snapshot_pool(), tuple(self.route[:start])
        roots = [self.world.root.keep() for _ in range(min(ROOTS, len(frontier)))]
        try:
            # One replay per root at a time: a root answers its requests in turn, and a second request
            # behind a long one can fill its socket and stall the sends to every other root.
            for first in range(0, len(frontier), len(roots)):
                part = frontier[first:first + len(roots)]
                requests = [(root, R.keep_request(origin, before + tuple(node.pads())), 1) for root, node in zip(roots, part)]
                for node, ((reply, _),) in zip(part, R.exchange(requests, 'kept')):
                    require(reply['pid'], 'a frontier state does not replay')
                    replayed = pool.accept(reply['pid'], self.session)
                    require(replayed.state['hash'] == node.state['hash'], 'a replayed state is not the state it replaced')
                    node.snapshot.close()
                    node.snapshot = replayed
        finally:
            for root in roots:
                root.close()

    def run(self, start=0):
        """The pads of a route found to complete sooner than the route's own, or None. Searching an order:
        the pads of a route that completes in it, or None if a stage outlasts the search's patience."""
        args, pads = self.args, self.route
        root = self.world.root.keep(pads[:start])
        followed = self.breaks is not None
        frontier = [Node(None, None, root, root.state, rides=(self.rails[0], start) if followed else None)]
        self.finished = None
        self.seen, self.first, self.sound, done = set(), {self.stage(root.state['broken_targets']): 0}, {}, None
        self.leaders = {}       # the first state kept at each stage
        started = time.perf_counter()
        try:
            spent = [0.0, 0.0, 0.0, 0.0]      # expanding, cutting, keeping, re-rooting
            for depth in range(1, len(pads) - start if followed else args.limit):
                before = time.perf_counter()
                fresh, done = self.expand(frontier, start + depth)
                if done is not None or before - started > args.minutes * 60 or args.until in self.first:
                    break
                if not followed and (not fresh or depth - max(self.first.values()) > args.patience):
                    break
                expanded = time.perf_counter()
                chosen, counts = self.cut(fresh, self.settle(fresh), depth)
                if len(self.first) and max(self.first) < len(args.deadlines) and start + depth > args.deadlines[max(self.first)]:
                    self.log({'event': 'late', 'stage': max(self.first) + 1, 'tick': start + depth})
                    break
                cut = time.perf_counter()
                kept = self.keep(frontier, fresh, chosen)
                for node in frontier:
                    node.snapshot.close()
                    node.snapshot = None
                frontier = kept
                if self.finished is not None:
                    break
                kept_at = time.perf_counter()
                if depth % args.reroot == 0:
                    self.reroot(frontier, start)
                spent = [spent[0] + expanded - before, spent[1] + cut - expanded, spent[2] + kept_at - cut,
                         spent[3] + time.perf_counter() - kept_at]
                if args.vocabulary is not None and depth % SAVE == 0:
                    self.vocabulary.save(args.vocabulary)      # most of a first search's work is learning it
                if depth % args.report == 0:
                    self.log({'event': 'tick', 'depth': depth, 'frontier': len(frontier), 'children': counts,
                              'expansions': self.expansions, 'rollouts': self.rollouts, 'kinds': len(self.vocabulary.known),
                              'seconds': round(time.perf_counter() - started, 1),
                              'spent': [round(seconds, 1) for seconds in spent]})
        finally:
            for node in frontier:
                if node.snapshot is not None:
                    node.snapshot.close()
        if args.until in self.leaders:
            # A stretch measured: the inputs of the first state through it, to look at, as a route that ends there.
            lead = tuple(pads[:start]) + tuple(self.leaders[args.until].pads())
            args.output.with_suffix('.until.json').write_text(json.dumps(R.Route(self.session.origin.id, lead).to_json()))
        if done is not None:
            node, pad = done
            return tuple(pads[:start]) + tuple(node.pads()) + (self.pads[pad],)
        if self.finished is not None:
            return tuple(pads[:start]) + tuple(self.finished.pads())
        return None


def main(argv=None):
    global POSITION, VELOCITY
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--case', type=Path, required=True, help="the origin's case.json")
    parser.add_argument('--route', type=Path, help='a completing route: its order is followed')
    parser.add_argument('--order', type=lambda text: [int(slot) for slot in text.split(',')],
                        help="every target in an order to search on the guide alone, from the origin or, with a "
                             "route, from its --from-tick: the route's order up to there and any other after")
    parser.add_argument('--output', type=Path, required=True,
                        help="the route found: written when sooner than the route's, or when an order completes")
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--beam', type=int, default=1500, help='states kept per stage and tick')
    parser.add_argument('--per', type=int, default=6, help='states kept per niche')
    parser.add_argument('--delta', type=int, default=14,
                        help="ticks behind the next stage's best a state of a stage may be reckoned and still be kept")
    parser.add_argument('--follow', type=float, default=0.5,
                        help="share of the beam ranked by progress along the route's own way rather than guide distance")
    parser.add_argument('--onward', type=float, default=0.0,
                        help="weight of the distance to the target after the stage's in a state's merit")
    parser.add_argument('--ways', type=Path, nargs='*', default=[],
                        help="routes whose ways to each target are gone by, whatever their orders: all an --order "
                             "search has, and other ways than its own for a search along a route")
    parser.add_argument('--roam', type=float, default=0.2,
                        help='share of the beam given to the states where the search has kept fewest, for a '
                             'target no way is known to')
    parser.add_argument('--hits', type=int, default=0,
                        help="whether the guide counts a target in reach from wherever a known route's fighter stood to one it broke")
    parser.add_argument('--wander', type=float, default=0.0, help='the same share for a target a way is known to')
    parser.add_argument('--through', type=float, default=0.2,
                        help="share of the beam ranked by a state's ticks to its target and on to the one after")
    parser.add_argument('--passing', type=int, default=1,
                        help="whether a state may pass its stage's target by for the one after, to take both with one move or the first after")
    parser.add_argument('--pace', type=float, default=1.0, help='with --order: units a tick the guide distance is priced at')
    parser.add_argument('--patience', type=int, default=400, help='with --order: ticks a stage may take before the order is given up')
    parser.add_argument('--limit', type=int, default=2400, help='with --order: ticks searched at most')
    parser.add_argument('--deadlines', type=lambda text: [int(tick) for tick in text.split(',')], default=[],
                        help='the tick by which each stage, first to last, must have been reached, or the search stops')
    parser.add_argument('--grain', type=lambda text: [float(value) for value in text.split(',')], default=[POSITION, VELOCITY],
                        help="the fine cell's size: units of position, units a tick of velocity")
    parser.add_argument('--reroot', type=int, default=32, help='ticks between replays of the frontier from the origin')
    parser.add_argument('--until', type=int, help="stop once this stage is first reached: a stretch is measured, and the first state's inputs written beside --output as .until.json")
    parser.add_argument('--from-tick', type=int, default=0, help="the route's tick to search from; its inputs before are kept")
    parser.add_argument('--vocabulary', type=Path, help="a file of pad choices learned for this fighter, read and written")
    parser.add_argument('--track-ticks', type=int, default=1500, help='ticks of the neutral run the guide samples')
    parser.add_argument('--minutes', type=float, default=600.0)
    parser.add_argument('--report', type=int, default=20, help='ticks between progress rows')
    parser.add_argument('--seed', type=int, default=0)
    args = parser.parse_args(argv)
    POSITION, VELOCITY = args.grain
    origin = R.Origin(args.case.resolve())
    rows = args.output.with_suffix('.log.jsonl').open('w')

    def log(row):
        rows.write(json.dumps(row) + '\n')
        rows.flush()

    require(args.route is not None or args.order is not None, 'give --route, --order or both')
    require(args.route is not None or not args.from_tick, '--from-tick is a tick of --route')
    with R.RouteSession((args.build_dir / 'scene-start-probe').resolve(), args.asset_root.resolve(), origin) as session:
        pads, was, frames = (), None, None
        if args.route is not None:
            pads = R.load_route(args.route, origin).pads
            if args.order is None:
                cold = session.run(R.Route(origin.id, pads), full=False)
                require(cold.stop_reason == 'completed' and cold.ticks == len(pads), 'the route does not complete on its last tick')
                was, frames = len(pads), cold.match_frames
            else:
                # Only its inputs up to --from-tick are used: it need not be a whole route.
                require(args.from_tick <= len(pads), '--from-tick is past the end of the route')
        vocabulary = Vocabulary(len(BUTTONS) * len(STICKS), args.seed)
        if args.vocabulary is not None and args.vocabulary.exists():
            vocabulary.load(args.vocabulary)
        with S.World(session, ticks=args.track_ticks, calibrate=False) as world:
            beam = Beam(session, world, pads, args, vocabulary, log, args.order,
                        [R.load_route(path, origin).pads for path in args.ways])
            log({'event': 'start', 'route': args.route and str(args.route), 'ticks': was, 'frames': frames,
                 'order': beam.order, 'breaks': beam.breaks, 'executable_sha256': session.executable_sha256,
                 'args': {key: str(value) for key, value in vars(args).items()}})
            started = time.perf_counter()
            found = beam.run(args.from_tick)
        if args.vocabulary is not None:
            vocabulary.save(args.vocabulary)
        ticks = was
        if found is not None and (was is None or len(found) < was):
            result = session.run(R.Route(origin.id, found), full=False)
            require(result.stop_reason == 'completed' and result.ticks == len(found), 'the route found does not replay')
            args.output.write_text(json.dumps(R.Route(origin.id, found).to_json()))
            ticks, frames = len(found), result.match_frames
        log({'event': 'end', 'ticks': ticks, 'frames': frames, 'was': was, 'stages': beam.first,
             'expansions': beam.expansions, 'seconds': round(time.perf_counter() - started, 1)})
    rows.close()
    return ticks


if __name__ == '__main__':
    main()
