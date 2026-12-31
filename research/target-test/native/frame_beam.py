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
directs them. With --arena the states are slots of a route arena instead
(arena.py): the same requests and replies, dealt to workers that undo each
branch in place, without the forks, which were most of a search's time.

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

An order is a guess at each of its places, and the search can be let off it
a little (--band). A state may then make for any of the order's next two
targets, or three, and is a member of a group for each: the order's own
group has the beam, each group that takes a target out of turn a share of it
(--side), ranked by its own way to its own target, and the groups meet again
where the same targets are down. There the orders are judged against each
other by every later state of each, from where it can act. One search along
a route then asks of every two targets next to each other what a search of
the swapped order asks of one pair, and shares everything after them.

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
special is worth is where it can be steered to. What can act is a state in
free movement or in an attack's interrupt window (free): the engine's flag
for that window is the attacks' alone, any other motion leaves it as the last
attack did, and read everywhere it made every air dodge, climbing special,
helpless fall and landing after a jab a state that could act, judged at the
top of its burst. A climb is made of those, and one searched so came out
nineteen ticks in two hundred slower than the same search judging them
where they come out.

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
import collections
import contextlib
import hashlib
import itertools
import json
import math
import multiprocessing
import os
import pickle
import random
import struct
import sys
import time
from pathlib import Path

import arena as A
import definitions as D
import geometry as G
import intercept as I
import rng_steer as RS
import route as R
import sim as S
import techniques as T
import tidy
from dtm_intake import ROOT, require

BUTTONS = ((), ('X',), ('A',), ('B',), ('L',))
# Of a fighter that comes by items it can throw, Z as well: with a Beam Sword in hand A swings it, and in the air Z alone
# lets an item fall. Last, so that every other pad has the number it has without.
THROWERS = frozenset(('peach',))
# And of a fighter with a tether: Z is that in the air, once until it stands again, and a grab as long as it on the ground. It
# strikes as it goes out, holds the fighter to a wall it meets, and a press of A there reels in and throws the fighter up.
# (Of Link and Young Link it is also what throws a bomb.) By the motions of the cast and the hang, ftLk_MS_ and ftSs_MS_AirCatch
# and AirCatchHit.
TETHERS = {'link': (360, 361), 'young-link': (360, 361), 'samus': (357, 358)}
GRABS = (212, 214)      # ftCo_MS_Catch and CatchDash: the same press on the ground, with no one there to hold
# Half tilts give what a full tilt cannot on a state's first tick: a walk, a tilt attack, a finer drift.
HALF = ((-40, 0), (40, 0), (0, 40), (0, -40))
STICKS = ((0, 0),) + tuple(xy for name, xy in sorted(T.STICKS.items()) if name != 'neutral') + HALF
# The C-stick, where the origin lets it through: an attack or a throw each of the four ways.
CSTICKS = tuple(('C', way) for way in ((80, 0), (-80, 0), (0, 80), (0, -80)))
# What the main stick does beside it, one of these: nothing, a drift either way, a fast fall. Any other would only be tried.
BESIDE = ((0, 0), (80, 0), (-80, 0), (0, -80))
# And on the last tick of a hit's freeze, every way: the C-stick is then where the fighter is nudged to (ASDI), the main stick still its launch's angle (DI).
NUDGES = tuple(xy for xy in STICKS if max(map(abs, xy)) > 40)
CATCH = 41      # ticks from a press of A or Z to the next that can take an item out of the air (x1C of PlCo.dat is 40, counted from the tick after)
SHIELD = BUTTONS.index(('L',)) * len(STICKS)
JUMP = BUTTONS.index(('X',)) * len(STICKS)
ATTACK = BUTTONS.index(('A',)) * len(STICKS)
SPECIAL = BUTTONS.index(('B',)) * len(STICKS)
SQUAT = 24      # ftCo_MS_KneeBend
SHIELDING = (178, 179, 182)      # ftCo_MS_GuardOn, Guard, GuardReflect: a shield going up, held, and new to a full press; each drops through a platform
# The notch of the stick that drops a shielding fighter through a platform (techniques.SHIELD_DROP), by the direction it is
# nearest to. It does nothing of its own anywhere else, so it is no stick of every state's: that would be tried with every
# button from every kind, and what fighters' searches have learned is of the pads there are.
NOTCHES = {STICKS.index(T.STICKS[near]): T.SHIELD_DROP[name] for near, name in (
    ('down', 'shield-drop'), ('down-left', 'shield-drop-left'), ('down-right', 'shield-drop-right'))}
# ftCo_MS_* whose animation frame changes nothing the fighter can do: standing, walking, running, jumping,
# falling and crouching. Told apart by frame, a fighter waiting in place would be a new state every tick.
TEETER = (245, 246)               # ftCo_MS_Ottotto, OttottoWait: at a floor's edge, free to act from the first tick of it
FREE = frozenset((14, 15, 16, 17, 21, *range(25, 38), 40, *TEETER))
AERIALS = range(65, 70)
HELPLESS = range(35, 38)          # ftCo_MS_FallSpecial*: after a climbing special, no special and no jump
PASS = 244                        # ftCo_MS_Pass: falling through a platform, free to act from the first tick of it
COMPLETED = 6
POSITION, VELOCITY = 1.0, 0.25    # the fine cell's grain, in stage units and units per tick
AHEAD = 4.0                       # ticks of its velocity a state is judged ahead of itself
HORIZON = 90                      # ticks a state that cannot act is followed for
SHOT = 4.0                        # the grain of the places a shot is remembered from
WINDOW = 1 << 16                  # goals from here on are a moving target's phases: WINDOW + target * PHASES + phase
PHASES = 1024
ARRIVAL = 24.0                    # the grain of the places arrivals through a stage are told apart by (--until-more)
ASIDE = 3                         # cells clear of any line about the place a fighter is set aside at
ASIDE_LATE = 8                    # ticks past the usual a projectile may appear (a fighter that lands first)
PLANNED = 20.0                    # units about a plan's place within which a moving target's surveyed places are the plan's
PROMISE = 120                     # ticks a state with a new article of its own is followed for, to see what the article breaks
CLOCKED = 200_000                 # answers each clock of a fighter's throws remembers: one for each item, in every process of a search
COMING = -1                       # in place of an item in hand: none, and one of the fighter's own in the air (grasped)
DODGE, BOOST = 236, 3              # ftCo_MS_EscapeAir, and the last of its frames after which a throw cuts it short
LET_GO = 3                        # ticks of dropping an item that is no use
# An item is met up to so far aside and over the fighter (throw_plan.REACH), looked for every so many ticks up to so many on; and the ticks a unit
# of fall costs, of a unit across.
ACROSS, UNDER, MEETS, LATEST, DESCENT = 8.0, 10.0, 4, 120, 0.6
NIGH = 8        # steps of ACROSS within which an item's place is told apart (about)
MEET, TAKEN = 8.0, 6              # units about where a plan meets an item it is taken back from, and the ticks from that to throwing it
THROWN = 240                      # and of a fighter that throws items: a sword's third target has come 214 ticks on
FALLING, FALLS = 0.5, 8          # units a tick of falling speed to a niche, and the niches of it at most
NEAR = 4.0                        # units to the side of its target within which a followed state is not steered
PACE = 0.5                        # least units a tick the guide's distance is priced at
PLACE = 8.0                       # units to a side of the places whose visits a routeless search counts
LINGER = 6                        # times --delta a stage is carried at most after one past it is sound
SETTLED = 20                      # ticks from a stage's first state within which its states' way to its target is its way at first
SPENT = 20.0                      # ticks a jump the route still had where a state has used it counts in its trail
HIT = 6.0                         # guide distance at a place a known break was made from, the target over a wall or not
STRAY = 1.0                       # ticks a unit of distance from the route's way counts in a state's trail
SURE = 0.1                        # share of the beam kept first for states sure of their stage's target and the one after
FALL = 0.4                        # of that, for a unit a state stands above the way: a fall is the cheapest way a fighter moves
OFF_GRID = 20.0                   # added to a straight line where the guide has no path
STRANDED = 400.0                  # and more where the climbing guide has none: more than any way round it knows
ROOTS = 32                        # replays of frontier states run at once when the frontier is re-rooted
SAVE = 100                        # ticks between writes of the vocabulary
# A fine cell with the pad's button, the ticks stalled and the pad's latent rank, packed for the hash that keys a
# seen state: a tuple's own hash takes -1 and -2 for one value, and velocities a grain apart are two states.
FINE = struct.Struct('<15i')
RIDERS = 16                       # states riding one route at once, each a different count of ticks ahead of it
LEADS = 60                        # ticks ahead of a state at most that a route's inputs are tried from
LAGS = 20                         # and ticks behind it: a route boarded late is still a known way to the end
ROLL = struct.Struct('<i')         # what a cell's states have rolled, where that sets them apart (Beam.rolled)
ABOUT = struct.Struct('<2b')      # (and where an item to take back is, about())
GRIP = struct.Struct('<hb')        # and the item in hand (grip): another length, so neither is taken for the other
NEARBY = 6.0                      # units to a side of where a route stood within which a state is tried on its inputs
TRIES = 3                         # states tried on a route's inputs at each count of ticks ahead
TRIED = 256                       # states tried so on one tick at most
WAY = 16                          # the slot of the first floor to stand on in an order (--floor); the game's own are below it
WALLED = 3                        # a way of following a state: into the wall to that side and off it (settle)
DROPPED = 4                       # and another: out of a shield, down through the platform it stands on
STEERS = (0, -1, 1, -2, 2)        # the sticks a committed state in the air is followed with (--steer): let go, hard and half either way
KEEPS = 128                       # parents asked for their children at once; the pool's socket queues only so many
# What a search takes of memory, in GB: itself, its scorers and its workers, and each state it holds, the last tick's beside
# the next. Over 44 searches run alone, of three fighters: 3.5 and 1.4 to 1.7 a thousand. Taken a little high.
SEARCH, STATE = 4.0, 0.00175
SLOTS = 1 << 15                   # states an arena holds at once: address space until used, and a band's frontier is many beams


def tether_of(origin):
    """The motions of the fighter's tether, its cast and its hang, or none."""
    return TETHERS.get(D.resolve_setup(origin.setup)[0].name, ())


def buttons_of(origin, tether=False):
    """The buttons a search presses with the origin's fighter, its tether among them or not; and, last, the C-stick each way where
    the origin lets it through. That attacks and throws with no press of A, so the stick is free to hold another way, and an item
    can be taken out of the air at once after: a press of A or Z within 40 ticks of another takes none (CATCH)."""
    return BUTTONS + ((('Z',),) if D.resolve_setup(origin.setup)[0].name in THROWERS or tether and tether_of(origin) else ()) + (
        CSTICKS if getattr(origin, 'cstick', False) else ())


def press(base, buttons, stick):
    """The pad of one of buttons_of() and a stick, by sim.Actions."""
    return base.pad((), stick, buttons[1]) if buttons[:1] == ('C',) else base.pad(buttons, stick)


def pads_of(origin, tether=False):
    """How many pads that is: what a Vocabulary of the fighter's is made for."""
    return len(buttons_of(origin, tether)) * len(STICKS)


def vocabulary_of(origin, path=None, tether=False, seed=0):
    """The fighter's vocabulary: what `path` holds, else a fresh one. Whether its pads have the tether is settled where
    it is made and is the file's from then on, so that every survey and search of a loop presses what its vocabulary
    was made for: read by one made for other pads, a file is as good as empty."""
    require(not tether or tether_of(origin), 'this fighter has no tether')
    held = pickle.loads(path.read_bytes())['pads'] if path is not None and path.exists() else None
    require(not tether or held in (None, pads_of(origin, True)), f'{path} was made without the tether: begin a new one for --tether')
    vocabulary = Vocabulary(pads_of(origin, tether or held == pads_of(origin, True)), seed)
    if held is not None:
        vocabulary.load(path)
    return vocabulary


def drops(state):
    """Whether a shield drop can be made from a state: a fighter shielding on a platform that can be fallen through."""
    return bool(state['on_platform']) and not state['ground_or_air'] and state['motion_id'] in SHIELDING


def physical(state):
    """The fine cell: states it holds apart differ in what the fighter can do from here."""
    x, y = state['position']
    vx, vy = state['velocity']
    motion = state['motion_id']
    return (motion, -1 if motion in FREE else int(state['anim_frame']), round(x / POSITION), round(y / POSITION),
            round(vx / VELOCITY), round(vy / VELOCITY), state['facing'] > 0, state['jumps_used'],
            state['ground_or_air'], state['broken_targets'], state['allow_interrupt'], state['wall'])


def grip(state):
    """What an item in hand adds to what the fighter can do from here: (the item, how a throw would come out), or
    nothing. The same press throws, swings or attacks by the one, and throws harder or softer by the other. With
    no item, a tether already spent in this air takes a press away, and so does a late press of A, of one of its own in
    the air: by eights of ticks yet to go until one could be taken (from bit 3)."""
    return (state['hand'], state['taps']) if state.get('hand') or state.get('taps') else ()


def kind(state, held):
    """What decides which pads can differ from a state."""
    motion = state['motion_id']
    return (motion, -1 if motion in FREE else int(state['anim_frame']), state['ground_or_air'],
            state['velocity'][1] < 0, state['jumps_used'], held, state['allow_interrupt'], state['on_platform'],
            state['wall']) + (grip(state) if state.get('hand') or not state.get('taps', 0) & 56 else (0, 8 | state['taps'] & 71))


def niche(state):
    """What the fighter is doing: the group a state competes in for the beam. How fast it falls is part
    of that. A fast fall is nearer any target below on every tick, and one niche for every fall went
    to the fast ones whole: but height is what a fighter climbs with, and the fall that keeps it is
    another thing done. On Zelda's course the records fall slowly onto the two low targets and double
    jump from high enough to land under the next; a search held that fall's states beside the fast
    ones for nine ticks and then kept none of them, at any beam."""
    motion = state['motion_id']
    vx, vy = state['velocity']
    return (state['broken_targets'], motion, -1 if motion in FREE else int(state['anim_frame']) // 3,
            state['ground_or_air'], min(state['jumps_used'], 2), state['facing'] > 0,
            (vx > 0.3) - (vx < -0.3), 1 if vy > 0.5 else max(-FALLS, math.floor(vy / FALLING)) if vy < -0.5 else 0) + grip(state)[:1]


def about(state):
    """Where the nearest of its own items is from a fighter with nothing in hand, in steps of it: two that are alike but for that are not, one
    being where it can take it back and the other not. Nothing of one out of reach."""
    if state.get('hand') or not state.get('loose'):
        return ()
    _, x, y, *_ = state['loose'][0]
    across, up = round((x - state['position'][0]) / ACROSS), round((y - state['position'][1]) / ACROSS)
    return (across, up) if max(abs(across), abs(up)) <= NIGH else ()


def cell_key(*values, roll=0, grip=(), about=()):
    """A fine cell as one number, the same in every process: ties between states are broken by it, and
    Python's own hash of bytes differs from run to run, which made two runs of one search two searches."""
    packed = FINE.pack(*values) + (ROLL.pack(roll) if roll else b'') + (GRIP.pack(*grip) if grip else b'') + (ABOUT.pack(*about) if about else b'')
    return int.from_bytes(hashlib.blake2b(packed, digest_size=8).digest(), 'little', signed=True)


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
        # shots: {course: {(x, y, target): ticks}}, the places a projectile fired there broke the target, ticks on (Beam.promise)
        self.shots = {}
        self.strikes = {}    # {course: {(x, y, target): ticks}}, the places a move pressed there broke the target, ticks on (a survey's)
        self.outcomes = {}   # {course: {(x, y, target): [(ticks to the break, to acting, x, y, vx, vy, in the air, jumps used, motion)]}}: where such a move left the fighter (strike_survey)
        self.shot_outcomes = {}  # the same of a projectile fired so that it appears at (x, y), the ticks from the press (shot_survey)
        self.windows = {}    # {course: {target: {'period', 'step', 'phases': {phase: [(x, y, ticks)]}}}}: when a moving target breaks from where (window_survey)
        self.behind = {}     # {course: {(x, y, target): (ticks, mask)}}: a shot good once the targets of the mask are broken (shot_survey)
        self.volleys = {}    # {course: {(x, y): {targets}}}: the sets of targets one press there broke together (Beam.shot, shot_survey)
        self.aims = {}       # {course: {(x, y, target): {special: (ticks, facing, drift, rising, wait, mask)}}}: each special's shot from a place, and how its fighter was placed (shot_survey)
        self.launches = {}   # {course: [(x0, y0, x1, y1, ticks)]}: where touching the course throws the fighter, to where it can act again and when (launch_survey)
        self.relative = {}   # {course: {special: [(dx, dy, ticks)]}}: where a shot broke a target from, less the target's place at the break, ticks from the press (shot_survey; intercept.py)
        self.throws = {}     # {course: {'ways': {item: (ticks, special, outcome)}, 'items': {item: {'relative', 'timed'}}}}: how the fighter comes by each item and where its throws break targets from (throw_survey)
        self.commit = {}     # {course: {'held': the ticks firing a projectile holds the fighter, 'lead': those before it appears}} (shot_survey)
        self.frozen = False     # no kind already learned is tried whole again: the search is then its inputs' alone

    def choose(self, key):
        """The pads to try, or None for all of them (the expansion is then learned from)."""
        entry = self.known.get(key)
        if entry is None or entry[0] < self.LEARN or (not self.frozen and self.random.random() < self.AGAIN):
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
        tidy.publish(path, pickle.dumps({'pads': self.pads, 'grain': (POSITION, VELOCITY), 'later': self.LATER, 'known': self.known,
                                       'shots': self.shots, 'commit': self.commit, 'strikes': self.strikes,
                                       'windows': self.windows, 'behind': self.behind, 'volleys': self.volleys, 'aims': self.aims,
                                       'outcomes': self.outcomes, 'shot_outcomes': self.shot_outcomes, 'launches': self.launches,
                                       'relative': self.relative, 'throws': self.throws}))

    def load(self, path):
        """What an earlier search of the same fighter learned: kinds are the fighter's, not the course's.
        Pads are one choice at a grain of cell, so what was learned at another is not taken. What was
        learned without looking past a pad's own tick is kept and learned from again."""
        kept = pickle.loads(path.read_bytes())
        if kept['pads'] == self.pads - len(CSTICKS) * len(STICKS):
            # Made without the C-stick: what the course's surveys found stands, and every kind is to be learned with it.
            kept = {**kept, 'pads': self.pads, 'known': {}}
        if kept['pads'] == self.pads and tuple(kept.get('grain', (1.0, 0.25))) == (POSITION, VELOCITY):
            self.known, self.shots, self.commit = kept['known'], kept.get('shots', {}), kept.get('commit', {})
            self.strikes, self.windows, self.behind = kept.get('strikes', {}), kept.get('windows', {}), kept.get('behind', {})
            self.volleys, self.aims, self.outcomes = kept.get('volleys', {}), kept.get('aims', {}), kept.get('outcomes', {})
            self.shot_outcomes = kept.get('shot_outcomes', {})
            self.launches = kept.get('launches', {})
            self.relative, self.throws = kept.get('relative', {}), kept.get('throws', {})
            if kept.get('later') != self.LATER:
                self.known = {key: [0, entry[1], entry[2], list(entry[1]), [0] * self.pads] for key, entry in self.known.items()}


# For a diagnosis (BTT_TRACE_SETTLE): the rollouts a search follows its states with, by whether the state
# began its move on this tick or went on in it and whether it is in the air: [how many, their ticks].
TALLY, TALLIED = ({}, {}) if os.environ.get('BTT_TRACE_SETTLE') else (None, {})
SCORING = None      # the beam a search's scorers score for: theirs from the fork that made them
POOLED = 1500       # children of a tick below which scoring them here is quicker than sending them
SCORED = ('tick', 'terminal', 'broken_targets', 'position', 'velocity', 'jumps_used', 'marks', 'ground_or_air', 'motion_id',
          'spent', 'wall_jumps_used', 'hand', 'flying', 'taps', 'loose')    # what score() reads of an end


def grasped(end):
    """What a state has to throw: the item in its hand, or COMING where it has none and one of its own is in the air."""
    return end.get('hand', 0) or (COMING if end.get('loose') or end.get('flying') else 0)


def falls(item, ticks):
    """Where one of a state's loose items (route.decode_state) will be that many ticks on, with nothing in its way."""
    _, x, y, vx, vy, gravity, most = item
    if not vx and not vy:
        return x, y
    until = min(ticks, max(0.0, (vy + most) / gravity)) if gravity else ticks       # as long as it still gains speed
    return x + vx * ticks, y + vy * until - gravity * until * until / 2.0 - most * (ticks - until)


def planned_throws(items, throws):
    """A throw survey's items with the targets a plan takes by its throws (throw_plan) broken by those alone, from about where it
    has them. By the soonest throw of any for each target, the way to the first of three that one sword takes led to a place it
    takes one from. An item that would do as well (`others`) keeps its throws from there too."""
    for throw in throws:
        items = {item: {**kept, 'still': {**kept.get('still', {}), **{
            slot: [(x, y, flown[str(slot)]) for x, y, flown in (throw['places'] if item == throw['item'] else throw.get('others', {}).get(str(item), ()))] for slot in throw['targets']}}}
                 for item, kept in items.items()}
    return items


def thrown_ways(field, items, dear, slots, pace, flight=True):
    """{(item in hand, or 0, target): ticks from every cell}: for each target of `slots`, which stand still, the ticks to its
    break by a throw of each item (throw_survey's `still`): the way to a place it breaks from, at the pace the guide
    prices walking at, and the flight. With nothing in hand, the way to a floor first and the ticks of coming by an item
    there (`dear`). Without `flight`, to the throw: what it takes of the fighter, who need not wait for the item.

    The guide's own places (geometry.Field.shoot) will not do for it: they are as near their target for a fighter with nothing to throw."""
    made, floors = {}, [cell for cell, stands in enumerate(field.stands()) if stands]

    def spread(seeds, pace):
        distance, queue = [math.inf] * (field.width * field.height), []
        for cell, ticks in seeds:
            if cell is not None and ticks * pace < distance[cell]:
                distance[cell] = ticks * pace
                queue.append((ticks * pace, cell))
        return [far / pace for far in field._flood(distance, queue, math.inf)] if queue else None

    for slot in slots:
        thrown = {item: spread([(field.open_cell(x, y), ticks if flight else 0.0) for x, y, ticks in kept.get('still', {}).get(slot, ())], pace[slot])
                  for item, kept in items.items()}
        thrown = {item: table for item, table in thrown.items() if table is not None}
        made.update({(item, slot): table for item, table in thrown.items()})
        if thrown:
            made[0, slot] = spread([(cell, min(dear[item] + table[cell] for item, table in thrown.items())) for cell in floors], pace[slot])
    return {key: table for key, table in made.items() if table is not None}


def let_go(shots, volleys, moved):
    """Take out of a course's known shots (Vocabulary.shots, .volleys) those at targets that move."""
    for key in [key for key in shots if key[2] in moved]:
        del shots[key]
    for place, sets in list(volleys.items()):
        kept = {together for together in sets if not together & moved}
        if kept != sets:
            volleys[place] = kept
            if not kept:
                del volleys[place]


def most_states(gigabytes, beam):
    """The states a search may hold for its memory to stay within `gigabytes`, and no fewer than its beam's worth of one group."""
    return max(beam, int((gigabytes - SEARCH) / STATE))


def thinned(chosen, sizes, most):
    """`chosen` (a cut's groups one after another, of `sizes`, each in the order it was filled) in no more than about `most`:
    of every group a like share, its first. What goes is the last the group would have taken."""
    if len(chosen) <= most:
        return chosen
    out, start = [], 0
    for size in sizes:
        out += chosen[start:start + -(-size * most // len(chosen))]
        start += size
    return out


def scored(children):
    """In a scorer: score() of each child sent."""
    return [SCORING.score(*child) for child in children]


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
    __slots__ = ('parent', 'pad', 'snapshot', 'state', 'held', 'stall', 'rides', 'ends', 'before')

    def __init__(self, parent, pad, snapshot, state, held=0, stall=0, rides=None, ends=None):
        self.parent, self.pad, self.snapshot, self.state = parent, pad, snapshot, state
        # `held`: the button of its pad, since a press is read on its edge. `stall`: ticks its cell has not
        # changed (a hit's freeze), without which the frozen state would lose its cell to itself.
        # `rides`: for a state taking a known route's inputs, the route (a Rail), its tick the state stands at
        # and the tick of the break its inputs are known to carry the state to (tried()), 0 if not tried.
        # `ends`: for a state that could not act, how it was followed (settle): {the side the stick was held
        # to: (the pad given first, whether out of an aerial, where it could first act or None if it died)}.
        self.held, self.stall, self.rides, self.ends = held, stall, rides, ends
        # `before`: of a state a search begins from, the inputs to it (a frontier taken up again, --frontier).
        self.before = ()

    def pads(self):
        out, node = [], self
        while node.parent is not None:
            out.append(node.pad)
            node = node.parent
        return list(node.before) + out[::-1]


def climbing(world):
    """What a fighter can climb, for the guide (--lift): (what its jumps climb from standing, what its best
    special climbs after them), its gravity a tick, and the engine's measurements they come from.

    The heights are sim.Attributes' (measured once per origin and cached); the gravity is measured here,
    from a full hop's rise, for what a rising fighter's speed still carries it. A roof over where the course
    starts the fighter cuts every height and hides its aerial jumps (on Luigi's course no fighter had one),
    so each is taken again where no roof is: the hop from the speed it leaves the ground with, the rest in
    the open (aloft)."""
    attributes = S.Attributes.load_or_calibrate(world)
    jump, neutral = S.Actions(world.origin, 'full').pad(('X',), (0, 0)), world.origin.neutral()
    rises = []
    with world.root.keep() as walker:
        state = walker.state
        for _ in range(400):
            if free(state) and not state['ground_or_air']:
                break
            state = walker.step((neutral,))
        for tick in range(40):
            state = walker.step((jump if tick < 12 else neutral,))
            if state['ground_or_air']:
                rises.append(state['velocity'][1])
    drops = sorted(round(before - after, 4) for before, after in zip(rises, rises[1:]) if after > 0.0)
    gravity = drops[len(drops) // 2] if drops else None
    aerial, count, lofted = aloft(world, attributes)
    if rises and gravity:
        hop = sum(max(0.0, rises[0] - gravity * tick) for tick in range(math.ceil(rises[0] / gravity)))
        attributes.full_hop = max(attributes.full_hop or 0.0, round(hop, 3))
    attributes.jumps_max = max(attributes.jumps_max or 1, count)
    attributes.double_jump = max(attributes.double_jump or 0.0, aerial)
    jumps = (attributes.full_hop or 0.0) + attributes.double_jump * (attributes.jumps_max - 1)
    jumps, special = unroofed(world, jumps, max(attributes.special_rise or 0.0, landing(world, attributes), lofted))
    import climb_survey
    # Every other move that carries the fighter up, asked of the engine (climb_survey): those that leave it
    # able to act higher than it began are climb like its jumps; only one move can be the last of a
    # climb, and the best of them at that is its special's place in the count.
    learned = climbs(world, attributes)
    spare, sides, rates, last, lag = [], set(), [], 0.0, 0.0
    for move in learned['moves']:
        button, stick = move['press'][:2]
        side = (button, 'side' if stick in ('left', 'right') else stick)
        carry = max(0.0, move.get('carry') or 0.0)
        if carry >= climb_survey.LEAST and not move['helpless']:
            rates.append(move.get('ticks', 0) / carry)
        elif move['rise'] - carry == max(special, move['rise'] - carry):
            last, lag = move.get('ticks', 0) / max(1.0, move['rise']), float(move.get('lag') or 0.0)
        # As the last of a climb a move is worth its rise, where it can land the fighter; before another,
        # what it carries the fighter to where it can act again. Counted at its rise before another, a
        # special that falls for half a second before it lets go was climb a state did not have.
        special = max(special, move['rise'] - carry)
        if not move['helpless'] and side not in sides and carry >= climb_survey.LEAST:
            sides.add(side)
            spare.append((carry, frozenset(move['motions'])))
    # `free`: (the climb, the motions it is known by) of each move that leaves the fighter able to act.
    # What a unit of each kind of climb costs in ticks, over what a unit of a jump does (a full hop to its
    # top, by the fall's own arithmetic): for the guide, to which a cell climbed is otherwise a cell.
    hop = math.sqrt(2.0 * (attributes.full_hop or 1.0) / gravity) / (attributes.full_hop or 1.0) if gravity else 0.0
    slow = (max(1.0, max(rates, default=0.0) / hop), max(1.0, last / hop), lag) if hop else (1.0, 1.0, 0.0)
    attributes.climbs = {'jumps': jumps, 'free': spare, 'walls': learned['walls'], 'launches': learned['launches'], 'slow': slow,
                         'rising': sorted({motion for move in learned['moves'] for motion in move['motions']}),
                         'worked': [move for move in learned['moves'] if move.get('way') in ('hold', 'mash')]}
    return (jumps + sum(rise for rise, _ in spare), special), gravity, attributes


def climbs(world, attributes):
    """climb_survey's moves and walls for a fighter, as the most seen of each on any course: a course
    with no wall to place the fighter beside says nothing of its jumps off walls."""
    import climb_survey
    path = S.CALIBRATION / f"moves-fighter-{world.origin.setup['fighter']}-{world.session.executable_sha256[:12]}.json"
    seen = json.loads(path.read_text()) if path.is_file() else {}
    if world.origin.id not in seen:
        found = climb_survey.moves(world)
        seen[world.origin.id] = {'moves': found, 'walls': climb_survey.walls(world, attributes),
                                 'launches': climb_survey.launches(world, found, attributes)}
        path.parent.mkdir(parents=True, exist_ok=True)
        scratch = path.with_suffix(f'.{os.getpid()}.tmp')
        scratch.write_text(json.dumps(seen, indent=1) + '\n')
        os.replace(scratch, path)
    moves = {}
    for found in seen.values():
        for move in found['moves']:
            key = tuple(move['press'][:2])
            if key not in moves or move['rise'] > moves[key]['rise']:
                moves[key] = move
    return {'moves': list(moves.values()), 'walls': max((found['walls'] for found in seen.values()), key=len),
            'launches': max((found.get('launches', []) for found in seen.values()), key=len)}


def unroofed(world, jumps, special):
    """A fighter's climbs as the most measured for it on any course, this one's among them.

    The heights are measured from where a course starts the fighter, and a roof there cuts them short:
    on Kirby's course Ganondorf's aerial jump measured 4.3 units and his special 15.6, for 19.9 and 41.9
    in the open, and the guide had no way up for states with twice the climb the way took. A roof only
    ever lowers a measurement, so the most seen on any course is the nearest to the fighter's own. (What is
    seen is kept for each build: on a new one the first course's is all there is, and aloft() is what a
    roof over its start cannot cut.)"""
    path = S.CALIBRATION / f"climb-fighter-{world.origin.setup['fighter']}-{world.session.executable_sha256[:12]}.json"
    seen = json.loads(path.read_text()) if path.is_file() else {}
    if seen.get(world.origin.id) != [jumps, special]:
        seen[world.origin.id] = [jumps, special]
        path.parent.mkdir(parents=True, exist_ok=True)
        scratch = path.with_suffix(f'.{os.getpid()}.tmp')
        scratch.write_text(json.dumps(seen, indent=1) + '\n')
        os.replace(scratch, path)
    return max(row[0] for row in seen.values()), max(row[1] for row in seen.values())


SPECIAL_STICKS = {'neutral': (0, 0), 'up': (0, 127), 'down': (0, -127), 'forward': (127, 0), 'back': (-127, 0)}


def aloft(world, attributes):
    """(what an aerial jump climbs, the jumps a fighter has with the one off the ground, how far above where it is
    pressed the best climbing special can land it (landing)), each from rest in the course's most open place
    (climb_survey), wherever the course starts the fighter; (0, 1, 0) where the course has none."""
    import climb_survey
    try:
        x, y = climb_survey.open_place(world.guide.field_at(130))
    except ValueError:
        return 0.0, 1, 0.0
    neutral, jump = world.origin.neutral(), S.Actions(world.origin, 'full').pad(('X',), (0, 0))
    def placed(press):
        server = R.RouteServer(world.session)
        for _ in range(130):
            server.step((neutral,))
        return server, server.step((R.Place(world.origin, x, y, 1, press),))
    server, state = placed(jump)
    with server:
        # From where it is pressed, its first tick's rise with the rest: sim.Probes.double_jumps counts from the tick after,
        # and two units and a half of Bowser's were lost to every climb that needs them. Pressed once: some fighters'
        # aerial jumps sink before they rise (Yoshi's, Peach's), and a second press at the sinking is the jump lost.
        used, climbed = state['jumps_used'], max(y, state['position'][1])
        for _ in range(200):
            state = server.step((neutral,))
            climbed = max(climbed, state['position'][1])
            if state['terminal'] or not state['ground_or_air']:
                break
    special, lofted = climber(world, attributes), 0.0
    if special is not None and world.session.supports_fighter():
        server, state = placed(special)
        with server:
            lofted = max(0.0, risen(server, y))
    return round(climbed - y, 3), used, lofted


def climber(world, attributes):
    """The press of the fighter's best climbing special, or None."""
    if not attributes.specials:
        return None
    direction = max(attributes.specials, key=lambda name: attributes.specials[name]['rise'])
    return S.Actions(world.origin, 'full').pad(('B',), SPECIAL_STICKS.get(direction, (0, 127)))


def risen(server, pressed):
    """The most the bottom of the collision box comes to over the height a move under way was pressed at."""
    neutral, top = server.session.origin.neutral(), pressed
    for _ in range(200):
        state = server.step((neutral,))
        top = max(top, state['position'][1] + server.fighter()['ecb'][3])
        if state['terminal'] or not state['ground_or_air']:
            break
    return top - pressed


def landing(world, attributes):
    """How far above where it is pressed the fighter's best climbing special can land it: the highest its
    collision box's bottom rises, at the top of a full hop. A fighter lands where its box comes down on a
    floor, and in a climbing special the box's bottom rides well above the feet: Ganondorf's up-B lands
    him on Zelda's middle platform from a top thirteen units under it, and measured at the feet (the
    calibration's rise) every way up there was out of reach. 0 where the build cannot say."""
    special = climber(world, attributes)
    if special is None or not world.session.supports_fighter():
        return 0.0
    jump, neutral = S.Actions(world.origin, 'full').pad(('X',), (0, 0)), world.origin.neutral()
    with R.RouteServer(world.session) as server:
        state = server.step((neutral,))
        for _ in range(400):
            if free(state) and not state['ground_or_air']:
                break
            state = server.step((neutral,))
        for tick in range(80):
            state = server.step((jump if tick < 12 else neutral,))
            if state['ground_or_air'] and state['velocity'][1] <= 0.0:
                break
        pressed = state['position'][1]
        server.step((special,))
        return risen(server, pressed)


def free(state):
    """Whether the fighter takes a new action from input: route_server's own test (ROUTE_FREE). Free
    movement, or an attack's interrupt window: the flag is the attacks' alone, and read in any other
    motion it says what the last attack left. Read so, an air dodge, a climbing special, the helpless
    fall after either and a landing's lag were states that could act for as long as the last attack
    had reached its window, and were judged where they were: at the top of a burst. A drop through a
    platform is free movement: a double jump or an aerial out of it is what it is made for, and judged
    from where its animation ends it is worth only what lies some fifty units down. A fighter at a floor's
    edge does all that a standing one does, and stands there for good if nothing is pressed."""
    motion = state['motion_id']
    return not state['input_disabled'] and (14 <= motion <= 34 or 39 <= motion <= 42 or motion == PASS or motion in TEETER
                                            or (44 <= motion <= 69 and bool(state['allow_interrupt'])))


def ahead(end, state):
    """Whether where a state's parent was followed to (None: to its death) is still to come. One that does not come free
    within HORIZON is judged from where that leaves it; handed on past that tick, it would stand nearer by a tick for
    each it waits, and a search fill with states that do nothing."""
    return end is None or end['tick'] > state['tick']


def joint(state):
    """What two states share when one's inputs can be expected to do for the other."""
    x, y = state['position']
    vx, vy = state['velocity']
    motion = state['motion_id']
    return (state['broken_targets'], motion, -1 if motion in FREE else int(state['anim_frame']), math.floor(x / 2), math.floor(y / 2),
            round(vx), round(vy), state['facing'] > 0, state['jumps_used'], state['ground_or_air'])


class Rail:
    """A route whose inputs a state can take from where it stands about as the route once stood: its
    pads, the joint of its state and its place after each tick, for each joint the last tick it stands
    so, and the ticks its targets break at."""

    def __init__(self, pads, joints, places):
        self.pads, self.joints, self.places, self.leads = pads, joints, places, set()
        self.last = {key: tick for tick, key in enumerate(joints)}
        self.breaks = [tick for tick in range(1, len(joints)) if joints[tick][0] != joints[tick - 1][0]]
        # The targets each break takes, in the order of their slots where one tick takes two.
        self.takes = [[slot for slot in range((joints[tick][0] & ~joints[tick - 1][0]).bit_length())
                       if (joints[tick][0] & ~joints[tick - 1][0]) >> slot & 1] for tick in self.breaks]

    def left(self, tick):
        """The targets the route breaks after `tick`, in its order."""
        return [slot for at, slots in zip(self.breaks, self.takes) if at > tick for slot in slots]

    def upto(self, tick):
        """The tick of the route's next break after `tick`, or its last tick."""
        return next((at for at in self.breaks if at > tick), len(self.pads))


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


def like(state):
    """What a traced route's state is known by among a cut's children: its cell, and the targets broken.
    (A state's hash takes in addresses, and a cell keeps two of the children that fall in it.)"""
    return (physical(state), state['broken_targets'])


class Beam:
    clocks = {}     # {item in hand: intercept.Intercept by its throws}, of a fighter whose throws were surveyed
    dear = {}       # {item: the ticks coming by it takes}, of the same
    planned = ()    # the throws of a plan it is held to (--throw-plan)
    thrown_at = frozenset()     # the targets a plan takes by a throw
    paired = {}     # {target: all a planned throw takes with it, itself among them}, of the throws that take several
    slings = {}     # {(item in hand or 0, target that stands still): the ticks to its break by a throw from each cell}, of the same

    def __init__(self, session, world, pads, args, vocabulary, log, order=None, ways=(), arena=None):
        """`pads`: the route followed. With `order`, that order is searched instead, from the origin or from
        the tick of `pads` that run() is given, and nothing of the route past it is used. `ways` are the
        pads of other routes whose ways to each target are gone by as well, whatever their orders."""
        self.session, self.world, self.route, self.args, self.vocabulary, self.log = session, world, pads, args, vocabulary, log
        self.arena = arena      # where the frontier's states are kept and branched, if not in processes of their own
        origin = session.origin
        base = S.Actions(origin, 'full')
        self.tethered = tether_of(origin) if vocabulary.pads == pads_of(origin, True) else ()
        self.pads = [press(base, buttons, stick) for buttons in buttons_of(origin, bool(self.tethered)) for stick in STICKS]
        # A steered origin (rng_steer.py): after the pads the vocabulary chooses among, the same pads asking for each
        # outcome of the fighter's roll, pad + plain * outcome. Only a tick that draws tries them (expand).
        self.plain, self.site, self.steered = len(self.pads), RS.site_of(origin), 0
        self.stream = self.site.stream if self.site is not None else ()
        self.flight = THROWN if D.resolve_setup(origin.setup)[0].name in THROWERS else PROMISE
        if self.site is not None:
            self.pads += [RS.steered(origin, pad, self.site.id, outcome) for outcome in range(1, self.site.options + 1)
                          for pad in self.pads[:self.plain]]
        # The shield drops: a block of their own past those, each at its nearest direction's number with the shield, so
        # that a drop's button and its place among the vocabulary's choices read as any pad's do.
        block, self.dropping = len(self.pads), []
        self.pads += [None] * self.plain
        for near, stick in sorted(NOTCHES.items()):
            self.dropping.append(block + SHIELD + near)
            self.pads[self.dropping[-1]] = base.pad(('L',), stick)
        # With the C-stick: a hit's last tick, by both sticks; and of its own pads (buttons_of), those worth trying at all.
        self.nudging, self.offered = [], list(range(self.plain))
        if getattr(origin, 'cstick', False):
            count = len(STICKS)
            own, beside = self.plain - len(CSTICKS) * count, {STICKS.index(stick) for stick in BESIDE}
            self.offered = [pad for pad in self.offered if pad < own or pad % count in beside]
            for way in NUDGES:
                block = len(self.pads)
                self.pads += [None] * self.plain
                for stick in (0, *(STICKS.index(other) for other in NUDGES)):
                    self.nudging.append(block + stick)
                    self.pads[block + stick] = base.pad((), STICKS[stick], way)
        self.expansions, self.rollouts, self.trails, self.visits, self.ways, self.hits = 0, 0, {}, {}, {}, set()
        self.rails, self.legs, self.trials, self.scorers = [], {}, 0, None
        self.timed = []     # (target, x, y, tick, ticks) of each leg of a known route (learn)
        self.lags = LAGS if order is not None else -1       # ticks behind a state that a route may be boarded from
        self.lift, self.gravity, self.attributes = climbing(world) if args.lift else (None, None, None)
        # Across for each unit down that a fighter with its jumps spent can drift (--drift): its fall against its drift.
        self.drift = (self.attributes.air_speed / self.attributes.fall_speed
                      if getattr(args, 'drift', False) and self.lift is not None and self.attributes.air_speed and self.attributes.fall_speed else None)
        # Floors to stand on, in the order as slots from WAY: {slot: the line's ends}. A state has one down
        # once it stands on it with everything before it in the order down (mark).
        self.chance = random.Random(getattr(args, 'seed', 0))
        self.floors = {WAY + index: tuple(line) for index, line in enumerate(getattr(args, 'floor', None) or ())}
        self.virtual = sum(1 << slot for slot in self.floors)
        require(order is not None or not self.floors, 'a floor to stand on is part of an --order')
        if order is not None:
            self.order, self.breaks, self.places = list(order), None, None
            if self.floors:
                middles = {slot: ((x0 + x1) / 2.0, (y0 + y1) / 2.0) for slot, (x0, y0, x1, y1) in self.floors.items()}
                world.track = [{**row, **middles} for row in world.track]
            with world.root.keep() as walker:
                # What the kept inputs' breaks open or close; past them the neutral run's geometry stands.
                self.guide = S.Guide.along(walker, pads[:args.from_tick], world.track, world.guide)
            for field in {id(field): field for _, field in self.guide.samples}.values():
                for slot, line in self.floors.items():
                    field.add(slot, G.floor_points(line, 4.0))
            self.guide.lift = self.lift
            self.pace = {slot: args.pace for slot in self.order}
        else:
            with world.root.keep() as walker:
                # Along the route: what its breaks open or close is in no neutral run.
                self.guide = S.Guide.along(walker, pads, world.track, world.guide)
            self.guide.lift = self.lift
            with world.root.keep() as walker:
                self.order, self.breaks, self.places, jumps, acts, joints = breaks_of(walker, pads)
            self.rails.append(Rail(pads, joints, self.places))
            # The pace the route itself makes over each stage, from when it first moves: what a unit of guide
            # distance is worth in ticks there, so that distance and ticks waited can be weighed together.
            self.pace = {}
            for stage, slot in enumerate(self.order):
                first, last = self.breaks[stage - 1] if stage else 0, self.breaks[stage]
                moved = next((tick for tick in range(first, last) if math.dist(self.places[tick], self.places[first]) > 1.0), first)
                self.pace[slot] = max(PACE, self.reach(slot, *self.places[first], 0.0, 0.0, first) / max(1, last - moved))
            self.learn(self.order, self.breaks, self.places, jumps, acts)
            # The tick the route can first act with each count of its targets broken, for the log.
            self.acts = [next((tick for tick in range(last, len(acts)) if acts[tick]), None) for last in [0] + self.breaks]
        for other in ways:
            with world.root.keep() as walker:
                *way, joints = breaks_of(walker, other)
            self.learn(*way)
            self.rails.append(Rail(other, joints, way[2]))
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
        self.spare = [motions for _, motions in self.attributes.climbs['free']] if self.lift is not None else []
        if self.lift is not None and self.attributes.climbs['walls']:
            # A jump off a wall is climb the fighter has beside a wall and nowhere else (geometry._climb).
            for field in {id(field): field for _, field in self.guide.samples}.values():
                field.wall = tuple(self.attributes.climbs['walls'])
                field.launch = tuple((sum(launch['distance']) / 2.0, launch['rise'], launch['contact']) for launch in self.attributes.climbs['launches'])
        if self.lift is not None:
            for field in {id(field): field for _, field in self.guide.samples}.values():
                field.slow = (sum(rise for rise, _ in self.attributes.climbs['free']), *self.attributes.climbs['slow'])
        # {target: (x, y, whether by a shot)}: where a sketch of the order has each target taken from (--plan).
        self.plan = {int(slot): tuple(place) for slot, place in json.loads(args.plan.read_text()).items()} if args.plan else {}
        # The targets sought where they will be (--intercept). No place a shot broke one from is kept, whoever found
        # it: the target is there for a few ticks of its cycle, and the guide would lead there for good.
        self.sought = frozenset()
        if getattr(args, 'intercept', False):
            first = args.from_tick or 0
            self.sought = frozenset(slot for slot in I.moving(self.world.track, first, first + args.intercept_span) if slot in self.order)
        self.shots = self.vocabulary.shots.setdefault(self.session.origin.id, {})
        self.volleys = self.vocabulary.volleys.setdefault(self.session.origin.id, {})
        let_go(self.shots, self.volleys, self.sought)
        strikes = self.vocabulary.strikes.get(self.session.origin.id, {})
        if args.promise and (self.shots or strikes or self.vocabulary.behind.get(self.session.origin.id)):
            # A place a projectile is known to break a target from is as near it as the shot's ticks are
            # worth (from the press to the break), wherever the target is: the guide leads a fighter to the target itself, and a shot
            # from across the course is fired only by a state that is there for another reason.
            commit = self.vocabulary.commit.get(self.session.origin.id, {})
            shots, lead = {}, commit.get('lead', 0)
            aims, specials = self.vocabulary.aims.get(self.session.origin.id, {}), commit.get('specials', {})

            def worth(key, ticks):
                """What a shot from a place costs: the ticks to the break, or the ticks its special holds the
                fighter if those are more, by the special a survey fired it with. A Thunder under a target
                breaks it nine ticks after the bolt and holds a standing fighter ninety: priced by its
                flight, the place beside target 4 of Samus's course was nearer target 2 than the jump to
                it, and a route a second ahead of the record there stood through the cast."""
                if args.unheld or key not in aims or (args.held_standing and not standing(key)):
                    return float(ticks + lead)
                return float(min(max(entry[0] + specials[special]['lead'], specials[special]['held']) for special, entry in aims[key].items()))

            first = self.guide.field_at(args.from_tick or 0)
            floors = first.stands()

            def standing(key):
                """Whether a place is one a fighter stands at. A cast holds a standing fighter where it
                is; one made in the air is steered through, and its ticks are travelled in."""
                cell = first.open_cell(key[0], key[1])
                return cell is not None and bool(floors[cell])

            for (x, y, slot), ticks in self.shots.items():
                shots.setdefault(slot, []).append((x, y, worth((x, y, slot), ticks)))
            # A projectile ends on the first target in its way: a place good once other targets are broken
            # is a place of this order where they come first in it.
            for (x, y, slot), (ticks, mask) in self.vocabulary.behind.get(self.session.origin.id, {}).items():
                if slot in self.order and not any(mask >> other & 1 for other in self.order[self.order.index(slot):]):
                    shots.setdefault(slot, []).append((x, y, worth((x, y, slot), ticks)))
            # And a place a move is known to break it from, through a floor or a wall or not: the guide
            # counts a target reached from near it round the walls, and a hit takes no notice of walls.
            for (x, y, slot), ticks in strikes.items():
                shots.setdefault(slot, []).append((x, y, float(ticks)))
            # A plan (--plan) has each target taken from one place, and the guide then knows no other of that
            # target's: its own shot place alone, at the price of the press, or none for one it has hit.
            for slot, (x, y, shot) in self.plan.items():
                if args.plan_only:
                    shots[slot] = [(x, y, float(lead))] if shot else []
                elif shot:
                    # (Or, kept beside the others: the plan's place at the price of the press, where every other
                    # is as far as its projectile's flight.)
                    shots.setdefault(slot, []).append((x, y, float(lead)))
            for field in {id(field): field for _, field in self.guide.samples}.values():
                field.shoot({slot: places for slot, places in shots.items() if places})
        # Where each way of breaking a target leaves the fighter (--outcomes): the leg on from it is priced
        # from there (onward).
        self.outcomes = self.vocabulary.outcomes.get(self.session.origin.id, {}) if getattr(args, 'outcomes', False) else {}
        # And of a target that moves, by phase of its cycle (window_survey): {target: {phase: {(x, y): [outcome]}}}.
        self.cycled = {slot: entry['outcomes'] for slot, entry in self.vocabulary.windows.get(self.session.origin.id, {}).items()
                       if entry.get('outcomes')} if getattr(args, 'outcomes', False) and args.windows else {}
        self.vias = {}
        # The fighter's projectile shots, for the order's chained cost-to-go (--chained): {target: [(x, y, ticks
        # to the break)]}, and the ticks firing holds it.
        commit = self.vocabulary.commit.get(self.session.origin.id, {})
        self.firing = {}
        for (x, y, slot), ticks in (self.shots.items() if getattr(args, 'outcomes', False) else ()):
            self.firing.setdefault(slot, []).append((x, y, ticks))
        self.holds = commit.get('held', 0)
        # And where firing left it, where shot_survey followed its presses: the hold is drifted through.
        self.fired_ways = self.vocabulary.shot_outcomes.get(self.session.origin.id, {}) if self.firing else {}
        # Each target that moves, sought where it will be (--intercept): the ticks to meet it from anywhere at any
        # tick, by its track, in place of its phases' goals and of the guide's distance to its whole track.
        self.intercept, self.clocks = None, {}
        surveyed = self.vocabulary.throws.get(self.session.origin.id)
        self.dear = {hand: way[0] for hand, way in surveyed['ways'].items()} if surveyed else {}
        if getattr(args, 'intercept', False):
            first, slots = args.from_tick or 0, sorted(self.sought)
            if slots:
                hits = [(across, up, HIT) for across, up in sorted(self.hits)]
                shots, speed = list(self.vocabulary.relative.get(self.session.origin.id, {}).values()), I.speed(self.world)

                self.intercept = I.Intercept(self.guide, self.world.track, slots, first, first + args.intercept_span, args.intercept_step,
                                             speed, hits, I.merged(*shots), self.log)
                # And by the fighter's throws alone, a clock for each item in hand and one for an empty hand (met).
                for hand in (0, *surveyed['items']) if surveyed and surveyed['items'] else ():
                    thrown, timed = I.throws_of(surveyed, hand)
                    self.clocks[hand] = I.Intercept(self.guide, self.world.track, slots, first, first + args.intercept_span, args.intercept_step,
                                                    speed, (), I.merged(thrown), self.log, timed, strikes=False, most=CLOCKED)
                # Its own pace, apart from the guide's: the guide's prices a target's whole track, and a pace made
                # over that is slower than the fighter goes. By what the known routes' legs say, else its speed.
                self.met_pace = self.intercept.calibrate(self.timed) or speed
                self.log({'event': 'intercept pace', 'pace': round(self.met_pace, 3), 'speed': speed, 'legs': len(self.timed)})
        # A target that moves, where its cycle has been surveyed: a goal for each phase of the cycle, the
        # places it breaks from in that phase (windowed).
        self.phases = {}
        every = list({id(field): field for _, field in self.guide.samples}.values())
        if args.pin:
            self.guide.pinned = {}
        for slot, entry in (self.vocabulary.windows.get(self.session.origin.id, {}) if args.windows else {}).items():
            if slot in self.order and slot not in self.floors and not (self.intercept and slot in self.intercept.slots):
                period, step = entry['period'], entry['step']
                self.phases[slot] = (period, step, {phase: WINDOW + slot * PHASES + phase for phase in entry['phases']})
                for phase, places in entry['phases'].items():
                    if slot in self.plan and args.plan_only:
                        # (Of a target that moves, the plan's place in whichever parts of the cycle it is good in.)
                        near = [place for place in places if math.dist(place[:2], self.plan[slot][:2]) <= PLANNED]
                        places = near or places
                    goal, fields = WINDOW + slot * PHASES + phase, every
                    if args.pin:
                        # On the field of the phase's own time alone (the first time it comes from the start):
                        # a phase is a time, and the stage then is the one that matters at its places. Kept on
                        # every field, fine phases on a course whose platforms move were tables by the thousand.
                        start = args.from_tick or 0
                        tick = start - start % period + phase * step + step // 2
                        tick += period if tick < start else 0
                        fields = [self.guide.field_at(tick)]
                        self.guide.pinned[goal] = fields[0]
                    for field in fields:
                        field.window(goal, [(x, y, float(ticks)) for x, y, ticks in places])
        if self.phases:
            self.log({'event': 'windows', 'targets': {slot: [period, step, len(goals)] for slot, (period, step, goals) in self.phases.items()}})
        # Where a fighter is set aside while its projectile flies (promise), and the ticks it is followed
        # for first: an open place the furthest from every target's travel, held there each tick.
        self.aside = None
        lead = self.vocabulary.commit.get(self.session.origin.id, {}).get('lead')
        if args.promise and lead is not None:
            when = args.from_tick or 0
            field, track = self.guide.field_at(when), self.world.track
            travel = {track[tick][slot] for tick in range(min(when, len(track) - 1), len(track), 5) for slot in self.order}
            (left, right), (low, high) = ((min(values), max(values)) for values in zip(*travel))

            def clear(cell):
                i, j = cell % field.width, cell // field.width
                return (ASIDE <= i < field.width - ASIDE and ASIDE <= j < field.height - ASIDE
                        and not any(field.blocked[(j + up) * field.width + i + across] for up in range(-ASIDE, ASIDE + 1) for across in range(-ASIDE, ASIDE + 1)))

            # Among the targets and not out beyond them, where the course's edges are.
            places = [place for cell, place in ((cell, field.centre(cell)) for cell in range(field.width * field.height))
                      if left <= place[0] <= right and low <= place[1] <= high and clear(cell)]
            x, y = max(places, key=lambda place: min(math.dist(place, target) for target in travel), default=(None, None))
            if x is not None:
                self.aside = (R.Place(self.session.origin, x, y, 1, self.session.origin.neutral()), lead + ASIDE_LATE)
        # Made now, before scorers are forked, which would each make them again.
        launches = self.vocabulary.launches.get(self.session.origin.id, []) if args.launches else []
        if launches:
            # Where touching the course throws the fighter (a flipper, a line that hurts): a way from the
            # touch to where it can act again, at its ticks in the guide's units by the route's pace.
            pace = sorted(self.pace.values())[len(self.pace) // 2]
            for field in {id(field): field for _, field in self.guide.samples}.values():
                field.leap([(x0, y0, x1, y1, ticks * pace) for x0, y0, x1, y1, ticks in launches])
            self.log({'event': 'launches', 'count': len(launches), 'pace': round(pace, 2)})
        items = surveyed['items'] if surveyed else {}
        if surveyed and getattr(args, 'throw_plan', None):
            self.planned = json.loads(args.throw_plan.read_text())['throws']
            items = planned_throws(items, self.planned)
            self.thrown_at = frozenset(slot for throw in self.planned for slot in throw['targets'])
            self.paired = {slot: frozenset(throw['targets']) for throw in self.planned if len(throw['targets']) > 1 for slot in throw['targets']}
        self.slings = self.slinging(items) if surveyed else {}
        self.guide.prepare(self.order + [goal for _, _, goals in self.phases.values() for goal in goals.values()])
        # What a state that cannot act is followed with (settle): the stick held to a side, or let go, and
        # out of an aerial the shield pressed on alternate ticks as expand() presses it, for the landing it halves.
        # The shield goes down on the odd ticks, whichever tick a state is followed from: a child that takes
        # the pad its parent was followed with is then followed just as its parent went on (settle).
        self.sticks, self.settled, self.followers = {0: 0, -1: STICKS.index((-T.FULL, 0)), 1: STICKS.index((T.FULL, 0)),
                                                       -2: STICKS.index(HALF[0]), 2: STICKS.index(HALF[1])}, {}, {}
        self.rest = {side: (R.Step(self.pads[stick], 0, HORIZON, 'free'),) for side, stick in self.sticks.items()}
        self.landing = [{side: tuple(R.Step(self.pads[stick + SHIELD * ((step + first) % 2)], 0, 1, 'free') for step in range(HORIZON))
                         for side, stick in self.sticks.items()} for first in (0, 1)]
        # And inside a move the fighter's climb survey found to rise by its button held or pressed again and
        # again: the same, with the special's button.
        self.mashing = [{side: tuple(R.Step(self.pads[stick + SPECIAL * ((step + first) % 2)], 0, 1, 'free') for step in range(HORIZON))
                         for side, stick in self.sticks.items()} for first in (0, 1)]
        self.holding = {side: (R.Step(self.pads[stick + SPECIAL], 0, HORIZON, 'free'),) for side, stick in self.sticks.items()}
        # Hanging by a tether: the same with A, which reels it in. Let go of, a hang is a fall from where it is.
        self.reeling = [{side: tuple(R.Step(self.pads[stick + ATTACK * ((step + first) % 2)], 0, 1, 'free') for step in range(HORIZON))
                         for side, stick in self.sticks.items()} for first in (0, 1)]
        self.dropped = (R.Step(self.pads[self.dropping[0]], 1, 1), *self.rest[0])
        self.worked = {}
        for move in (self.attributes.climbs['worked'] if self.lift is not None else ()):
            for motion in move['motions']:
                self.worked[motion] = move['way']
        # From the cast on: what it will catch is not known until it does, and A does nothing before.
        for motion in self.tethered:
            self.worked[motion] = 'reel'
        # Into a wall and off it (settle): the stick held to the wall until the fighter is against it and
        # falling, thrown the other way for two ticks, and let go. For the motions of the moves that climb,
        # where the fighter has a jump off a wall at all.
        self.walls = {WALLED: self.sticks[1], -WALLED: self.sticks[-1]}
        self.offthewall = {side: (R.Step(self.pads[toward], 0, HORIZON, 'wall'), R.Step(self.pads[toward], 0, HORIZON, 'falling'),
                                  R.Step(self.pads[self.walls[-side]], 2, 2), R.Step(self.pads[0], 0, HORIZON, 'free'))
                           for side, toward in self.walls.items()}
        climbs = self.attributes.climbs if self.lift is not None else {'walls': [], 'rising': []}
        self.offwall = frozenset(climbs['rising']) if climbs['walls'] else frozenset()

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
        for before, slot, first, last in zip([None] + order, order, [0] + breaks, breaks):
            if before is not None:
                self.legs[before, slot] = min(self.legs.get((before, slot), last - first), last - first)
                if last > first:
                    # (Where the fighter was as the target before broke, and the ticks it took to the next: what
                    # --intercept's pace is calibrated by.)
                    self.timed.append((slot, *places[first], first, last - first))
            press = next((tick for tick in range(last, first - 1, -1) if acts[tick]), last)
            self.ways.setdefault(slot, []).extend(
                (x, y, last - tick, used) for tick, ((x, y), used) in enumerate(zip(places[first:press + 1], jumps[first:press + 1]), first))
            (tx, ty), (x, y) = self.world.track[min(last, len(self.world.track) - 1)][slot], places[last]
            self.hits.add((round(abs(tx - x)), round(ty - y)))

    def mark(self, state, before):
        """A state as the search counts it: with the floors its parent had stood on (`before`, the parent's
        targets), and any it now stands on with all before it in the order down, among its targets broken.

        A floor in the order is a place to come to on the way: every merit is a way to a target, and a
        way that goes by a floor (to have its jumps again under the next target) is behind at each break
        on it. On Zelda's course the records land on the floor under the fourth target and jump for it;
        the search fell past, broke the two below sooner and took a special back up, fifty ticks."""
        if state is None or not self.floors:
            return state
        mask = state['broken_targets'] | (before & self.virtual)
        if not state['ground_or_air']:
            x, y = state['position']
            for slot, (x0, y0, x1, y1) in self.floors.items():
                if (not mask >> slot & 1 and min(x0, x1) - 1.0 <= x <= max(x0, x1) + 1.0
                        and abs(y - (y0 + (y1 - y0) * (x - x0) / ((x1 - x0) or 1.0))) <= 1.0
                        and all(mask >> earlier & 1 for earlier in self.order[:self.order.index(slot)])):
                    mask |= 1 << slot
        state['broken_targets'] = mask
        return state

    def niched(self, child):
        """The group a child competes in: what it is doing (niche), the button it holds and what its pad
        has left behind it that no cell shows yet (its latent rank), and, with --spread, about where.

        A pad whose effect comes a tick later makes a child that looks like its siblings and is not:
        the stick on a squat's last read tick decides which way the jump goes. Such children share a
        niche with every other squat on that frame, all level on every merit, and a niche keeps a few:
        which, was chance. The records' first jump on Zelda's course is a hop back from a pivot, and the
        child that carried it was cut on the tick it was made, at a merit of nothing to its target.

        A niche's few best by each merit are all of it that is kept, and every merit is a way to a
        target: of the states falling toward one, the lowest. Height is what a fighter climbs with, and
        a state that keeps it is behind on every merit until the climb it saves. On Zelda's course the
        records fall slowly onto the two low targets, double jump from high enough to land on the floor
        under the next and take one special fewer; a search begun seven ticks before that fall can part
        from a fast one kept only fast falls, whatever the beam."""
        node, pad, state, held, _ = child
        key = niche(state) + (held, self.vocabulary.rank(kind(node.state, node.held), pad % self.plain) if node is not None else 0)
        if not self.args.spread:
            return key
        x, y = state['position']
        return key + (math.floor(x / self.args.spread), math.floor(y / self.args.spread))

    def stage(self, mask):
        for index, slot in enumerate(self.order):
            if not mask >> slot & 1:
                return index
        return len(self.order)

    def downed(self, state):
        """The targets broken and, with --flown, those its articles in flight will break whatever it does (promise).

        A target a throw is sure of asks nothing more of the fighter, so how soon it falls is of no account unless it is the last. Held to its stage until the
        break, a fighter is ranked by that alone: on Samus's course Peach threw left from the floor, for a break 34 ticks sooner, and never on her way up to
        the sword she catches next, which has the rest of the course 24 ticks sooner."""
        mask = state['broken_targets']
        if getattr(self.args, 'flown', False):
            for slot in state.get('promise', ()):
                mask |= 1 << slot
        return mask

    def aims(self, mask):
        """The targets a state may make for: those not yet broken among the next `--band` of the order
        after its leading ones. The first is the order's own.

        An order is a guess at each of its places, and the guess is cheapest to test where it is made.
        Searched one target at a time, a state that leaves its stage's target for the one after is a
        stage behind from the tick another state breaks it, whatever it was about to do: one move that
        takes two targets, a target left for the way back, a fall past one to the next were all found
        only by asking for the other order outright, one whole search to a question. A state here is a
        member of a group for each target it may make for, ranked in each by its way to that target, and
        the groups meet again where the same targets are down: there the orders are judged against each
        other by every later state of each, from where it can act, and not by a break."""
        lead = self.stage(mask)
        return [slot for slot in self.order[lead:lead + self.args.band] if not mask >> slot & 1]

    def reach(self, slot, x, y, vx, vy, tick, left=None):
        """Guide distance to a target from where a fighter will be shortly, at its velocity; from where it
        is if that is inside a wall; a straight line and a charge where the guide has no path. With the
        climb (--lift), by the way a fighter that can still climb `left` can go (a fighter standing, if
        not given); one the climbing guide has no way for is behind every one it has a way for."""
        if self.lift is not None and left is None:
            left = (sum(self.lift), 0)
        distance = self.guide.distance(slot, x + AHEAD * vx, y + AHEAD * vy, tick, left)
        if distance is None:
            distance = self.guide.distance(slot, x, y, tick, left)
        if distance is None:
            tx, ty = self.world.track[min(tick, len(self.world.track) - 1)][slot if slot < WINDOW else (slot - WINDOW) // PHASES]
            distance = math.hypot(tx - x, (ty - y) * (G.UPWARD if ty > y else 1.0)) + OFF_GRID
            if self.lift is not None:
                distance += STRANDED
        return distance

    def windowed(self, aim, end):
        """The ticks from `end` to the break of a target that moves, by the places it breaks from in each
        phase of its cycle: the way to a phase's places at the pace, and then until that phase next comes
        round. None for a target with no cycle surveyed.

        Held good at any tick, a place under a target's floor is a few ticks from its break whenever a
        fighter gets there: it goes by the safest way, stands until the target comes down, and a climb a
        dozen ticks sooner is priced at a dozen ticks. By its phase, the state that will be there in time
        for this cycle is a cycle ahead of the one that will not, while there is still a way to be."""
        if aim not in self.phases:
            return None
        period, step, goals = self.phases[aim]
        best = math.inf

        def until(phase):
            # The least any way to a phase can take: none while it is on, else until it comes.
            wait = (phase * step - end['tick']) % period
            return 0.0 if wait > period - step else wait

        # Soonest phase first, and none past the best so far: with fine phases (window_survey --phases) a
        # cycle is ninety of them.
        for phase, goal in sorted(goals.items(), key=lambda item: until(item[0])):
            if until(phase) >= best:
                break
            ticks = self.toward(goal, end) / self.pace[aim]
            # Until the phase is come: a phase is `step` ticks wide, and one just begun is still it.
            late = (phase * step - (end['tick'] + ticks)) % period
            best = min(best, ticks + (0.0 if late > period - step else late))
        return best

    def left(self, state):
        """How much higher a fighter can still climb wherever it goes (--lift): all of it standing; in the
        air its jumps left, and its special unless it is helpless or in a special. What its rise still
        carries it is not among it: that is spent straight up from here (toward)."""
        if self.lift is None:
            return None
        if not state['ground_or_air']:
            return (sum(self.lift), 0)
        a, motion = self.attributes, state['motion_id']
        # (An aerial jump's climb from the jumps' in all, which is the most measured on any course.)
        aerial = (a.climbs['jumps'] - (a.full_hop or 0.0)) / max(1, (a.jumps_max or 1) - 1)
        # Its other moves that climb, those this air has not used (expand marks them as it sees their
        # motions): counted whether used or not, a fighter was as near its target after a move as before
        # it, and a search waited under a ledge with climb it no longer had.
        spent = state.get('spent', 0)
        spare = 0.0 if motion in HELPLESS else sum(rise for bit, (rise, _) in enumerate(a.climbs['free']) if not spent >> bit & 1)
        return (aerial * max(0, (a.jumps_max or 1) - state['jumps_used']) + spare
                + (self.lift[1] if motion in FREE and motion not in HELPLESS else 0.0),
                min(state.get('wall_jumps_used', 0), len(a.climbs['walls'])))

    def toward(self, slot, end):
        """reach() from a state: with the climb (--lift), from the top of what its rise still carries it,
        as far as the way straight up is clear, with what it can climb from there.

        A rise can be spent nowhere but up from where the fighter is. Counted as climb to spend on any
        way, a double jump begun under one of the triangles on Zelda's course was as good as one kept
        for the gap beside them, and the search spent its double jumps under the ceiling."""
        (x, y), (vx, vy) = end['position'], end['velocity']
        spent = self.drift and end['ground_or_air'] and end['jumps_used'] >= (self.attributes.jumps_max or 1)
        if self.lift is None or not end['ground_or_air'] or vy <= 0.0 or not self.gravity:
            if spent:
                return self.dropped(slot, x, y, end)
            return self.reach(slot, x, y, vx, vy, end['tick'], self.left(end))
        full = vy * vy / (2.0 * self.gravity)
        rise = self.guide.field_at(end['tick']).headroom(x, y, full)
        # The ticks it takes to rise so far, at which its speed across has carried it on.
        ticks = (vy - math.sqrt(max(0.0, vy * vy - 2.0 * self.gravity * rise))) / self.gravity
        if spent:
            return rise + self.dropped(slot, x + vx * ticks, y + rise, end)
        return rise + self.reach(slot, x + vx * ticks, y + rise, 0.0, 0.0, end['tick'], self.left(end))

    def dropped(self, slot, x, y, end):
        """reach() for a fighter in the air with its jumps spent (--drift): by where its fall can take it
        (geometry.Field.fallen), or, with its special unspent, by where the fall from the top of the
        special's rise can; one the fall takes nowhere is stranded."""
        tick = end['tick']
        field = self.guide.field_for(slot, tick)
        table = field.fallen(slot, self.lift, self.drift)
        cell = field.open_cell(x, y)
        best = math.inf if cell is None else table[cell]
        if self.lift[1] and self.left(end)[0] >= self.lift[1]:
            head = field.headroom(x, y, self.lift[1])
            top = field.open_cell(x, y + head)
            if top is not None:
                best = min(best, head * G.UPWARD + table[top])
        left = self.left(end)
        if left[1] < len(self.attributes.climbs['walls']):
            # Jumps off walls still to make: the climbing field knows them (beside a wall, up again), and the
            # fall does not. Priced by the fall alone, Mario with his jumps spent under the cup on Yoshi's
            # course was stranded, and a search given the record's order never reached the target in it.
            best = min(best, self.reach(slot, x, y, 0.0, 0.0, tick, left))
        if math.isinf(best):
            return self.reach(slot, x, y, 0.0, 0.0, tick, left) + STRANDED
        return best

    def fell(self, state, end, slots):
        """Ticks from a state to when, on its way to `end`, every one of `slots` is broken: a rollout
        reports its state at every break (settle)."""
        for tick, mask in end.get('marks', ()):
            if all(mask >> slot & 1 for slot in slots):
                return tick - state['tick']
        return end['tick'] - state['tick']

    def slinging(self, items):
        """slings: thrown_ways() to each target of the order that stands still."""
        self.sling = self.guide.field_at(self.args.from_tick or 0)
        slots = [slot for slot in self.order if slot not in self.floors and slot not in self.sought and slot not in self.phases]
        made = thrown_ways(self.sling, items, self.dear, slots, self.pace)
        for throw in self.planned:
            # Thrown with what the throw before it threw, taken back where the plan has it met: while an item is out, by the way to
            # there. Told only of the pull, a fighter leaves the sword that is coming back to it and pulls another.
            if throw.get('caught'):
                x, y = throw['caught']
                about = {cell for cell in (self.sling.open_cell(x + across, y + up) for across in (-MEET, 0.0, MEET) for up in (-MEET, 0.0, MEET)) if cell is not None}
                for slot in throw['targets']:
                    held, pulled = made.get((throw['item'], slot)), made.get((0, slot))
                    if slot in slots and held is not None:
                        seeds = [(self.pace[slot] * (TAKEN + held[cell]), cell) for cell in about if math.isfinite(held[cell])]
                        distance = [math.inf] * len(held)
                        for far, cell in seeds:
                            distance[cell] = far
                        coming = [far / self.pace[slot] for far in self.sling._flood(distance, seeds, math.inf)] if seeds else held
                        made[COMING, slot] = [min(pair) for pair in zip(coming, pulled)] if pulled is not None else coming
        self.log({'event': 'slings', 'targets': {slot: sorted(item for item, other in made if other == slot) for slot in sorted({slot for _, slot in made})}})
        return made

    def slung(self, slot, x, y, hand, end=None):
        """The ticks from about (x, y) to the break of a target that stands still by a throw, of what is in hand or of
        an item yet to come by; math.inf where none is known to."""
        if hand == COMING and end is not None and 'loose' in end and tuple(end['position']) == (x, y):
            return min(self.slung(slot, x, y, 0), self.meeting(slot, end))
        table = self.slings.get((hand if hand in self.dear else COMING if hand == COMING and (COMING, slot) in self.slings else 0, slot))
        let_go = 0
        if table is None and hand in self.dear:
            # (Nothing known of it for this target: dropped, and as with nothing in hand. By going alone, a fighter with a Bob-omb stood
            # beside two targets a plan takes with a sword, as near them as could be.)
            table, let_go = self.slings.get((0, slot)), LET_GO
        cell = self.sling.open_cell(x, y) if table is not None else None
        return math.inf if cell is None else table[cell] + let_go

    def meeting(self, slot, end):
        """The ticks from a state to the break of a target by a throw of one of the fighter's own items it takes back first, by when and where it can
        be there for it; math.inf where it cannot. Told only where a plan has an item taken back, and not when it passes, a thousand of Peach's states on
        Samus's course stood at the place for eighty ticks after the sword had gone by."""
        best, (x, y), (_, vy) = math.inf, end['position'], end['velocity']
        wait = (end.get('taps', 0) >> 3 & 7) * 8
        # As high as its jumps take it from here, its rise with them.
        left = self.left(end)
        climb = math.inf if left is None else left[0] - (self.lift[1] if left[0] >= self.lift[1] and (not end['ground_or_air'] or end['motion_id'] not in HELPLESS) else 0.0)
        climb += vy * vy / (2.0 * self.gravity) if vy > 0.0 and self.gravity else 0.0
        for item in end['loose']:
            held = self.slings.get((item[0], slot))
            if held is None:
                continue
            floor = None
            for ticks in range(0, LATEST, MEETS):
                px, py = floor or falls(item, ticks)
                cell = self.sling.cell(px, py)
                if floor is None and (cell is None or self.sling.blocked[cell]):
                    if not ticks:
                        break
                    px, py = floor = falls(item, ticks - MEETS)     # (come down on something, and still about there)
                if ticks < wait:
                    continue
                across, up = max(0.0, abs(px - x) - ACROSS), py - y
                over = max(0.0, up - UNDER)
                if over > climb:
                    continue
                if (across + over * G.UPWARD + max(0.0, -up - ACROSS) * DESCENT) / self.pace[slot] <= ticks:
                    cell = self.sling.open_cell(px, min(py, max(y, py - UNDER)))
                    if cell is not None:
                        best = min(best, ticks + TAKEN + held[cell])
                    if floor is not None:
                        break
        return best

    def refused(self, end):
        """What a fighter waiting for its item is put behind its like by for a press of A too late to take it with (grip): under a tick, since
        whether it will have run out by then is not known here."""
        return 0.1 * (end.get('taps', 0) >> 3 & 7) if self.slings and not end.get('hand') else 0.0

    def merits(self, state, end, aim):
        """A state's two merits as one making for the target `aim`, each an estimate of the ticks to its
        break (less is better), judged from `end`: the state itself if it can act, else where it will
        first be able to.

        By the guide: the distance to the target at the pace the route made to it. By a known way:
        trail(), or the guide's again where none is known."""
        wait = end['tick'] - state['tick']
        if end['terminal'] or end['broken_targets'] >> aim & 1:
            # Its way to acting again breaks the target: the ticks to the break are all it has left, and
            # no more is made of it than that. Put ahead of every state not yet sure of its target, such
            # states are every drift and timing of whichever attack lands first, and they filled the beam:
            # the state that waits two ticks for the attack that sets up the target after was never kept.
            # To the break and not to where it can act again, which is what a way's ticks are counted to:
            # the move's ending is paid by what comes after (chain).
            wait = self.fell(state, end, (aim,))
            return wait, wait
        met = self.met(aim, end)
        if met is not None:
            by_guide = wait + met
            return by_guide, wait + self.trail(end, aim) if aim in self.ways else by_guide
        windowed = self.windowed(aim, end)
        if windowed is not None:
            by_guide = wait + windowed
            return by_guide, wait + self.trail(end, aim) if aim in self.ways else by_guide
        distance = self.toward(aim, end)
        if self.args.onward:
            # Of two states as near their target, the one on the side of the next is ahead, and only the
            # cut can keep it: its lead shows a stage later.
            mask = end['broken_targets']
            after = next((slot for slot in self.order if slot != aim and not mask >> slot & 1), None)
            if after is not None:
                distance += self.args.onward * self.toward(after, end)
        by_guide = wait + distance / self.pace[aim]
        if self.slings:
            # (Of targets a planned throw takes together, by the throw alone: parted.)
            thrown = wait + self.slung(aim, *end['position'], grasped(end), end) + self.refused(end)
            by_guide = thrown if (aim in self.paired or aim in self.thrown_at) and math.isfinite(thrown) else min(by_guide, thrown)
        return by_guide, wait + self.trail(end, aim) if aim in self.ways else by_guide

    def thrown(self, slot, x, y, tick, hand):
        """The ticks from `tick` until a throw from about (x, y) can break `slot`, by what is in hand or, with nothing
        in it, by the soonest way to an item; None where none is known to."""
        clock = self.clocks.get(hand)
        return clock.ticks(slot, x, y, tick, self.met_pace) if clock is not None else None

    def met(self, aim, end):
        """The ticks from `end` until it can first break `aim` where it will be (--intercept), held to no less
        than the climbing guide's way to anywhere on its track: the intercept knows the target's time and
        not the fighter's climb, and the guide its climb and not the time. None where not sought so.

        Or by a throw, where that is sooner: held to no way of the fighter's, who need not go there. Held to it, a
        sword that would be at the target in forty ticks was worth no more than walking, and no search of Peach's pulled one."""
        if self.intercept is None or not self.intercept.covers(aim, end['tick']):
            return None
        (x, y), (vx, vy) = end['position'], end['velocity']
        met = self.intercept.ticks(aim, x + AHEAD * vx, y + AHEAD * vy, end['tick'], self.met_pace)
        if met is None:
            met = self.intercept.ticks(aim, x, y, end['tick'], self.met_pace)
        if met is not None:
            met = max(met, self.toward(aim, end) / max(self.pace[aim], self.met_pace))
        thrown = self.thrown(aim, x, y, end['tick'], end.get('hand', 0)) if self.clocks else None
        return thrown if met is None else met if thrown is None else min(met, thrown)

    def together(self, aim, other, end):
        """The ticks from `end` until it can first break `aim` and `other` by one move where the two pass each
        other (--joint, intercept.joint), held to no less than the climbing guide's way to either, as met()
        is; None where they are not sought so or never pass.

        A state that makes for the target and waits there for the next to come by is behind every state
        that breaks the first sooner, by its own figure and by the leg after it priced from the first
        target's place; the order model's picks on Luigi's course were orders built round such pairs, and
        their searches took not one of them."""
        if self.intercept is None or not self.intercept.covers(aim, end['tick']) or not self.intercept.covers(other, end['tick']):
            return None
        (x, y), (vx, vy) = end['position'], end['velocity']
        both = self.intercept.joint(aim, other, x + AHEAD * vx, y + AHEAD * vy, end['tick'], self.met_pace)
        if both is None:
            both = self.intercept.joint(aim, other, x, y, end['tick'], self.met_pace)
        if both is None:
            return None
        return max(both, max(self.toward(aim, end) / max(self.pace[aim], self.met_pace),
                             self.toward(other, end) / max(self.pace[other], self.met_pace)))

    def onto(self, before, slot, tick, start=None):
        """About the ticks from `before`'s break at `tick`, from where it is then (or the fighter's place
        `start`), to the break of `slot` (--intercept); None where `slot` is not sought so."""
        if self.intercept is None or not self.intercept.covers(slot, tick):
            return None
        x, y = self.intercept.place(before, tick)
        if math.dist((x, y), self.intercept.place(slot, tick)) <= self.span:
            # One move might take both.
            return 0.0
        if start is not None:
            x, y = start
        met, thrown = self.intercept.ticks(slot, x, y, tick, self.met_pace), self.thrown(slot, x, y, tick, 0)
        return thrown if met is None else met if thrown is None else min(met, thrown)

    def stand(self, end, aim, tick):
        """Where a fighter will be when it breaks `aim` at `tick`: the target's place then, moved toward where
        the fighter is as far as it is known to strike from (span), as side() reckons it. A shot or a move that
        takes two targets breaks a target from well off it: from the target's own place, a state that took two
        targets three ticks sooner from the far side of them was ahead, and ten behind on the leg after."""
        reach = self.span / 2.0
        tx, ty = self.intercept.place(aim, tick)
        across, up = end['position'][0] - tx, end['position'][1] - ty
        far = math.hypot(across, up)
        scale = min(1.0, reach / far) if far else 0.0
        return tx + across * scale, ty + up * scale

    def after(self, end, slot, hand=0):
        """About the ticks from where a state is to the break of the target `slot`, by a known way to it,
        or by the guide where none is known, or by a throw with `hand` in its hand.

        By the way where there is one, and not by the lesser of the two: the guide's figure is the hopeful
        one wherever its short way round is not the fighter's, and the lesser of the two is then always it."""
        if slot in self.ways:
            return self.trail(end, slot)
        going = self.toward(slot, end) / self.pace[slot]
        return min(going, self.slung(slot, *end['position'], hand, end)) if self.slings else going

    def onward(self, end, aim, slot):
        """(About the ticks from where a state is through its break of `aim` to the break of `slot`, the
        part after the break): through(), for a target that stands still or, by the phase it is soonest
        taken in, for one that moves."""
        if aim not in self.cycled or aim not in self.phases:
            return self.through(end, aim, slot)
        period, step, _ = self.phases[aim]
        best = None
        for phase in self.cycled[aim]:
            whole = self.through(end, aim, slot, phase)
            if whole is None:
                continue
            before = whole[0] - whole[1]
            # Until the phase is come, as windowed() reckons it.
            late = (phase * step - (end['tick'] + before)) % period
            total = whole[0] + (0.0 if late > period - step else late)
            if best is None or total < best[0]:
                best = (total, whole[1])
        return best

    def through(self, end, aim, slot, phase=None):
        """(About the ticks from where a state is through its break of `aim` to the break of `slot` after
        it, the part of those after the break) by the way of breaking `aim` it is best placed for
        (--outcomes): of the places a move breaks it from, the one whose way there, the break and the way
        on from where the move leaves the fighter come to the least. None where no such place is known.

        Priced from where the state is, a fighter about to land on the floor over target 5 of Marth's
        course and strike through it, its jumps back, is no nearer target 6 than one falling past the
        floor's edge to take 5 from below with the up special, which holds it forty ticks more; the two
        are alike until both have broken 5, and the beam had kept only the second by then. Both parts are
        the same way's: the second state's way to 5 by the guide and the first's way out of it came to
        less than either way does."""
        tick = end['tick']
        field = self.guide.field_at(tick)
        key = (aim, slot, id(field), phase)
        made = self.vias.get(key, False)
        if made is False:
            if phase is None:
                seeds = [(x, y, total * self.pace[aim], total - broke)
                         for x, y, broke, total in self.break_ways(aim, field, tick, lambda x, y, state: self.after(state, slot))]
            else:
                seeds = []
                for (x, y), known in self.cycled[aim][phase].items():
                    for broke, acts, ox, oy, vx, vy, air, used, motion in known:
                        out = {'tick': tick, 'position': (ox, oy), 'velocity': (vx, vy), 'ground_or_air': air,
                               'jumps_used': used, 'motion_id': motion}
                        after = acts - broke + self.after(out, slot)
                        seeds.append((x, y, (broke + after) * self.pace[aim], after))
            made = self.vias[key] = field.via(seeds) if seeds else None
        if made is not None:
            cell = field.open_cell(*end['position'])
            if cell is not None and not math.isinf(made[1][cell]):
                return made[0][cell] / self.pace[aim] + self.short(end, aim, field, cell), made[1][cell]
        return None

    def short(self, end, aim, field, cell):
        """The ticks a state's climb leaves it further from `aim` than the guide's plain distance: the fields
        of --outcomes and --chained are plain distance, which knows no fighter's climb, and under the cup on
        Yoshi's course a target 94 units up was a climb away from a fighter that could climb 87 without the
        walls; every state there was priced as nearly there, and a search sat under it until it ran out."""
        plain = field.distances[aim][cell] if aim in field.distances else math.inf
        if math.isinf(plain):
            return 0.0
        return max(0.0, self.toward(aim, end) - plain) / self.pace[aim]

    def break_ways(self, slot, field, tick, onward):
        """[(x, y, ticks to the break, ticks until every target after it is broken)]: each known way of breaking
        a target that stands still, from where the fighter has to be: a move pressed there, until it can act
        and then `onward` from where the move left it (onward(x, y, state): ticks, or None for nothing after),
        and a projectile that appears there, by the later of its flight and the firing's hold with `onward`
        from where the hold ends (shot_survey's outcomes) or, where its presses were not followed, from the
        firing place. A target on Yoshi's course that every route takes by a fireball from across the cup
        it stands in was priced by the strikes alone, from inside the cup."""
        out = []
        for (x, y, target), known in self.outcomes.items():
            if target != slot:
                continue
            for broke, acts, ox, oy, vx, vy, air, used, motion in known:
                after = onward(ox, oy, {'tick': tick, 'position': (ox, oy), 'velocity': (vx, vy), 'ground_or_air': air,
                                        'jumps_used': used, 'motion_id': motion})
                out.append((x, y, float(broke), float(broke) if after is None else acts + after))
        for (x, y, target), known in self.fired_ways.items():
            if target != slot:
                continue
            for broke, acts, ox, oy, vx, vy, air, used, motion in known:
                after = onward(ox, oy, {'tick': tick, 'position': (ox, oy), 'velocity': (vx, vy), 'ground_or_air': air,
                                        'jumps_used': used, 'motion_id': motion})
                out.append((x, y, float(broke), float(broke) if after is None else max(float(broke), acts + after)))
        floors = field.stands()
        for x, y, ticks in self.firing.get(slot, ()) if not self.fired_ways else ():
            cell = field.open_cell(x, y)
            standing = cell is not None and bool(floors[cell])
            after = onward(x, y, {'tick': tick, 'position': (x, y), 'velocity': (0.0, 0.0), 'ground_or_air': 0 if standing else 1,
                                  'jumps_used': 0 if standing else 1, 'motion_id': 14 if standing else 29})
            out.append((x, y, float(ticks), float(ticks) if after is None else max(float(ticks), self.holds + after)))
        return [way for way in out if not math.isinf(way[3])]

    def togo(self, sequence, field, tick):
        """For each cell, about the ticks (at the pace of the sequence's first target, as distance) from there
        until every target of `sequence` is broken in its turn (--chained), or None where a target of it has
        no known place to break it from. Each target's seeds are the places a move breaks it from, priced by
        the ticks until the move lets the fighter act and what is left from where it leaves it (the next
        target's table there, or for the last but one the guide as the fighter then is: its climb, its
        jumps), and the places a projectile breaks it from, by the later of the shot's flight and the
        firing's hold with what is left from the firing place.

        Priced a leg at a time from the targets' own places, a fireball at target 0 of Marth's course left
        Mario owing the way from 0 itself to the next target, across the course from anywhere he goes, until
        he fired; every state that fired at once was ahead, and the full jump the records fire from was
        cut before it could fire."""
        key = ('togo', sequence, id(field))
        made = self.vias.get(key, False)
        if made is not False:
            return made
        slot, rest = sequence[0], sequence[1:]
        later = self.togo(rest, field, tick) if len(rest) > 1 else None
        if len(rest) > 1 and later is None:
            self.vias[key] = None
            return None
        def left(x, y, state):
            """Ticks from a place, as a state, until the rest are broken; None with nothing after."""
            if not rest:
                return None
            if later is None:
                return self.after(state, rest[0])
            cell = field.open_cell(x, y)
            return math.inf if cell is None else later[cell] / self.pace[rest[0]]

        seeds = [(x, y, total * self.pace[slot], 0.0) for x, y, _, total in self.break_ways(slot, field, tick, left)]
        made = self.vias[key] = field.via(seeds)[0] if seeds else None
        return made

    def chained(self, end, sequence):
        """togo() from a state: about the ticks from it until each of `sequence` is broken in turn, or None."""
        field = self.guide.field_at(end['tick'])
        table = self.togo(tuple(sequence), field, end['tick'])
        if table is None:
            return None
        cell = field.open_cell(*end['position'])
        if cell is None or math.isinf(table[cell]):
            return None
        return table[cell] / self.pace[sequence[0]] + self.short(end, sequence[0], field, cell)

    def near(self, one, other, tick):
        """Whether one move might take two targets: the two no further apart than twice the furthest a
        known break was made from, which is as far as the fighter is known to reach either way."""
        track = self.world.track[min(tick, len(self.world.track) - 1)]
        return math.dist(track[one], track[other]) <= self.span

    def back(self, passed, onward, tick):
        """What a state that passes the target it makes for by for the one after is taken to owe for the
        one passed. Nothing, where one move might take both. Else the way back from the one to the
        other by the guide."""
        if self.near(passed, onward, tick):
            return 0.0
        return self.reach(passed, *self.world.track[min(tick, len(self.world.track) - 1)][onward], 0.0, 0.0, tick) / self.pace[passed]

    def leg(self, before, slot, tick):
        """About the ticks from one target's break to another's: the fewest a known route took between
        the two, or the guide's way from the one to the other at the pace made to the second."""
        known = self.legs.get((before, slot))
        if known is not None:
            return known
        place = self.world.track[min(tick, len(self.world.track) - 1)][before]
        going = self.reach(slot, *place, 0.0, 0.0, tick) / self.pace[slot]
        return min(going, self.slung(slot, *place, 0)) if self.slings else going

    def side(self, end, before, slot, tick):
        """What the leg from one target to the next costs a state over the known leg's figure, for the side
        of the first it will break it from: the target's place moved toward where the state is, as far as
        the fighter is known to strike from (span). A state's own place prices only the leg to its next
        target, and on Zelda's course the climbs onto the middle platform that landed on its far edge
        led to both high targets and paid fifteen ticks for it on the way to the target after them."""
        reach = self.span / 2.0
        if not reach:
            return 0.0
        tx, ty = self.world.track[min(tick, len(self.world.track) - 1)][before]
        across, up = end['position'][0] - tx, end['position'][1] - ty
        far = math.hypot(across, up)
        scale = min(1.0, reach / far) if far else 0.0
        stand = (tx + across * scale, ty + up * scale)
        return (self.reach(slot, *stand, 0.0, 0.0, tick) - self.reach(slot, tx, ty, 0.0, 0.0, tick)) / self.pace[slot]

    def chain(self, state, merit, end, aim, upto, hopeful=False, sided=False):
        """About the ticks until a state has broken the order's first `upto` targets, the one it makes
        for first and then whichever of them are left, in their order; `merit` is merits() of it from
        `end`. With `upto` the two targets past the state's leading ones this is what a group's states
        are kept by a share of the beam for and retired by: of two states as soon through their target,
        the one that comes out nearer the next is ahead, and the fall that takes a target on its way to
        the next is ahead of the one that stops for it. The cut is the only place that can be credited.

        The targets need not fall in their order, or apart. A state may pass the target it makes for by
        for the next of them and take the first with it or after it, and is then reckoned by its ticks
        to the second and what it owes for the first (back): where one move might take both, by its way
        to the second alone, so a share of a group goes to the states best placed for the target its
        own is to be taken with.

        `hopeful` is the least this could come to, for retiring a group that takes a target out of
        turn: its ticks to the target it makes for, each one it left owing the way from the one before
        (a known route's ticks or the guide's) and nothing where the same move might take both. Held
        to the other figure, which counts the way to a target left behind from wherever the state is,
        such a group is retired as soon as the order's own has its target down, before the move that
        takes both has been made: so it was on Bowser's course, where a jab had the second target
        forty ticks before the up air that takes the third and the second together.

        `sided` (on --intercept's clock): the leg after its target from where the fighter will be when it is down
        (stand(), or the state's own place where it is already down), not from the target's place."""
        mask, wait, tick = end['broken_targets'], end['tick'] - state['tick'], end['tick']
        through = self.order[:upto]
        need = [slot for slot in through if slot != aim and not mask >> slot & 1]
        if mask >> aim & 1:
            if not need:
                return self.fell(state, end, [*through, aim])
            ticks = wait            # from where it can act again, its own target broken on the way
        elif need and self.args.passing and not hopeful:
            ticks = min(merit[1], wait + self.back(aim, need[0], tick))
        else:
            ticks = merit[1]
        # Its target still to break and not passed (--outcomes): to the break and on from it by the way it is
        # best placed for, given whichever target it goes on to.
        via = {}
        clocked = self.intercept is not None and not hopeful
        if self.outcomes and need and not clocked and not hopeful and not mask >> aim & 1 and ticks == merit[1]:
            for slot in need:
                whole = self.onward(end, aim, slot)
                if whole is not None:
                    via[slot] = wait + whole[0] - ticks
        # Through as many of them as stand still, in their turn, by the cost-to-go of the whole (--chained):
        # in place of the target's own figure and the legs between them; the rest from the last of those.
        chaining = getattr(self.args, 'chained', False) and self.outcomes and need and not hopeful \
            and not mask >> aim & 1 and ticks == merit[1] and aim not in self.phases

        # What is in its hand for the target after: what it holds, unless its own target is to be taken by throwing that.
        hand = grasped(end) if self.slings and not hopeful else 0
        if hand and not mask >> aim & 1 and self.slung(aim, *end['position'], hand) < self.toward(aim, end) / self.pace[aim]:
            hand = 0

        def rest(left):
            if clocked:
                # On a clock: each target is met where it will be when the one before it is down.
                clock, total = state['tick'] + ticks, 0.0
                for before, slot in zip([aim] + left, left):
                    start = None
                    if sided and before == aim:
                        start = end['position'] if mask >> aim & 1 else self.stand(end, aim, int(clock))
                    met = self.onto(before, slot, int(clock), start)
                    if met is None:
                        met = self.leg(before, slot, int(clock))
                    total += met
                    clock += met
                return total
            if chaining:
                standing = 0
                while standing < len(left) and left[standing] not in self.phases:
                    standing += 1
                whole = self.chained(end, [aim, *left[:standing]]) if standing else None
                if whole is not None:
                    total = wait + whole - ticks
                    for before, slot in zip(left[standing - 1:], left[standing:]):
                        total += self.leg(before, slot, tick)
                    return total
            total = 0.0
            for index, (before, slot) in enumerate(zip([aim] + left, left)):
                if before == aim and not hopeful:
                    # From where it is, or comes out; or, by the way it will break its target.
                    total += via[slot] if slot in via else self.after(end, slot, hand)
                elif before != aim or not self.near(before, slot, tick):
                    total += self.leg(before, slot, tick)
                    if index == 1 and self.args.through_depth > 2 and not hopeful:
                        total += self.side(end, before, slot, tick)
            return total

        # The ones left in their order; with a band of three or more, in whichever order of them is
        # quickest: a state that leaves a target for last owes it from the last of the others.
        # (Not through the whole order: every order of nine targets is a third of a million chains a state.)
        permuted = 3 <= self.args.band and 2 <= len(need) <= max(self.args.through_depth, self.args.band)
        figure = ticks + (min(rest(list(left)) for left in itertools.permutations(need)) if permuted else rest(need))
        if clocked and getattr(self.args, 'joint', False) and need and not mask >> aim & 1:
            both = self.together(aim, need[0], end)
            if both is not None:
                # Its target and the next by one move where the two pass each other (--joint), and on from there.
                clock, total = end['tick'] + both, wait + both
                for before, slot in zip(need, need[1:]):
                    met = self.onto(before, slot, int(clock))
                    if met is None:
                        met = self.leg(before, slot, int(clock))
                    total += met
                    clock += met
                figure = min(figure, total)
        return figure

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

    def branches(self, asked):
        """Per (node, pad sequences): the state after each from the node's, None where the game stopped."""
        if self.arena is not None:
            return [[state for _, state in replies]
                    for replies in self.arena.run([(b'B', node.snapshot.slot, pads) for node, pads in asked])]
        origin = self.session.origin
        requests = [(node.snapshot, R.branch_request(origin, pads), len(pads)) for node, pads in asked]
        return [[None if reply['child_status'] else before['state'] for reply, before in replies]
                for replies in R.exchange(requests, 'branch')]

    def idle(self, child, ends):
        """Whether a child has just cast a tether, or grabbed, and nothing comes of it: no way it is followed breaks a
        target, or is held by a wall and can act again in the air. It is then the state it was cast from with some forty
        ticks of helpless fall before it, and one can be cast from every state in the air: kept, they had the beam
        of Young Link's first searches, and what was climbing out of his course's tube was in none after."""
        node, _, state, _, _ = child
        begun = state['motion_id'] in (self.tethered[0], *GRABS) and node.state['motion_id'] != state['motion_id']
        return begun and not any(end['ground_or_air'] and free(end) or end['broken_targets'] & ~node.state['broken_targets'] for end in ends)

    def programs(self, asked):
        """Per (node, programs): for each, the state it ends in (None where the game stopped) and the
        (tick, targets broken) of each state it reported on the way, its last included."""
        if self.arena is not None:
            return [[(state, state and marks + [(state['tick'], state['broken_targets'])]) for _, state, _, marks in replies]
                    for replies in self.arena.run([(b'N', node.snapshot.slot, programs) for node, programs in asked])]
        origin = self.session.origin
        requests = [(node.snapshot, R.program_request(origin, node.state['tick'], programs), len(programs))
                    for node, programs in asked]
        return [[(None, None) if reply['child_status'] else
                 (before['state'], [(seen['tick'], seen['broken_targets']) for seen in before['states']])
                 for reply, before in replies] for replies in R.exchange(requests, 'program')]

    def kept(self, asked):
        """Per (node, pad sequences): a snapshot of the state after each, None where the game stopped."""
        if self.arena is not None:
            return [[park for _, park in replies]
                    for replies in self.arena.run([(b'K', node.snapshot.slot, pads) for node, pads in asked])]
        origin, pool = self.session.origin, self.session.snapshot_pool()
        requests = [(node.snapshot, b''.join(R.keep_request(origin, pads) for pads in family), len(family))
                    for node, family in asked]
        return [[pool.accept(reply['pid'], self.session) if reply['pid'] else None for reply, _ in replies]
                for replies in R.exchange(requests, 'kept')]

    def expand(self, frontier, tick):
        """Every frontier state's children by the pads worth trying: {fine cell: (parent, pad, state, held, stall)},
        a cell keeping the two that lean furthest either way (lodge), and the first child that completes the
        course, if any."""
        count = len(STICKS)
        asked, requests = [], []
        for node in frontier:
            key = kind(node.state, node.held)
            # The countdown: every pad is tried (a press there can be buffered) and none is learned from.
            # Standing there is the same kind as standing after it, and three ticks of pads that change
            # nothing left a fresh vocabulary offering a standing fighter one pad: on Ganondorf's course a
            # search stood still past the start until a random relearn, and missed a target in the box
            # only until tick 174.
            counting = bool(node.state.get('input_disabled'))
            chosen = None if counting else self.vocabulary.choose(key)
            whole = chosen is None
            if whole:
                chosen = self.offered
            elif node.state['ground_or_air'] and node.state['motion_id'] in AERIALS and tick % 2 and not free(node.state):
                # The shield press that halves an aerial's landing shows in no cell, so it is in no choice.
                # (Not once the aerial can be acted out of: the shield is then an air dodge, and with it in
                # place of every pad without a button a state could not go on as it was on an odd tick.
                # It dodged, jumped or attacked, and a fall that has to be let run past an aerial's last
                # frames, as the records' onto the low targets of Zelda's course, was in no search.)
                chosen = [pad + SHIELD if pad < count and pad + SHIELD not in chosen else pad for pad in chosen]
            elif node.state['motion_id'] == SQUAT and node.held == JUMP // count:
                # Nor does the jump button let go during the squat, which makes the hop a short one when
                # the squat ends: every frame of it looks the same held or not. Both are tried, and the
                # button held is part of the fine cell, so both are kept.
                chosen = list(chosen) + [pad + JUMP for pad in chosen if pad < count and pad + JUMP not in chosen]
            branches = [(self.pads[pad],) for pad in chosen]
            if whole and not counting:
                # What each pad leaves behind it that its own tick does not show: the pad, and then nothing.
                branches += [(self.pads[pad],) + (self.pads[0],) * self.vocabulary.LATER for pad in chosen]
            # (Asked beside the vocabulary's choices and not among them: it learns of the pads it was made for.)
            dropping = (self.dropping if drops(node.state) else []) + (self.nudging if node.state.get('taps', 0) & 64 else [])
            branches += [(self.pads[pad],) for pad in dropping]
            requests.append((node, branches))
            asked.append((node, key, chosen, dropping, whole and not counting))
        fresh, done, children = {}, None, []
        for (node, key, chosen, dropping, whole), replies in zip(asked, self.branches(requests)):
            self.expansions += len(replies)
            for state in replies:
                self.mark(state, node.state['broken_targets'])
            states = replies[:len(chosen)]
            cells = [None if state is None else physical(state) for state in states]
            if whole:
                later = [None if state is None else (physical(state), state['terminal']) for state in replies[len(chosen):2 * len(chosen)]]
                if len(chosen) < self.plain:
                    # (One not offered is the stick beside it alone, and so never the first of its like.)
                    at = {pad: index for index, pad in enumerate(chosen)}
                    full = [at.get(pad, at[pad % count]) for pad in range(self.plain)]
                    self.vocabulary.learn(key, [cells[index] for index in full], [later[index] for index in full])
                else:
                    self.vocabulary.learn(key, cells, later)
            family = [(pad, state, cell) for pad, state, cell in zip(chosen, states, cells) if state is not None]
            if dropping:
                family += [(pad, state, physical(state)) for pad, state in zip(dropping, replies[-len(dropping):]) if state is not None]
            children.append((node, key, family))
        if self.site is not None:
            children += self.puffs(children) if self.stream else self.outcomes_of(children)
        for node, key, family in children:
            before = physical(node.state)
            for pad, state, cell in family:
                if self.spare:
                    # The climbing moves this air has used, by their motions: until the fighter stands again.
                    spent = node.state.get('spent', 0) if state['ground_or_air'] else 0
                    for bit, motions in enumerate(self.spare):
                        if state['motion_id'] in motions:
                            spent |= 1 << bit
                    state['spent'] = spent
                if state['terminal']:
                    if state['outcome'] == COMPLETED and done is None:
                        done = (node, pad)
                    continue
                held = pad % self.plain // count
                stall = node.stall + 1 if cell == before else 0
                roll = self.rolled(node.state, state, pad // self.plain) if self.site is not None else 0
                fine = cell_key(*cell, held, stall, self.vocabulary.rank(key, pad % self.plain), roll=roll, grip=grip(state), about=about(state))
                if fine not in self.seen and ~fine not in self.seen:
                    lodge(fresh, fine, (node, pad, state, held, stall))
        return fresh, done

    def outcomes_of(self, children):
        """The children again of every pad whose tick made a steerable draw, asking for each outcome but the one
        the game rolled: [(node, its kind, [(pad, state, cell)])].

        Whether a tick draws is the engine's to say, so nothing of a fighter's moves is known here and a tick
        that does not draw costs nothing. Of pads whose children share a cell one is asked: what they rolled
        is all the outcomes will tell apart."""
        asked, count = [], len(STICKS)
        for node, key, family in children:
            seen, wanted = set(), []
            for pad, state, cell in family:
                if pad >= self.plain:
                    continue    # a shield drop: no choice of the vocabulary's, and it rolls nothing
                which = (cell, pad // count, self.vocabulary.rank(key, pad))
                if state['steer_draws'] == node.state['steer_draws'] or which in seen:
                    continue
                seen.add(which)
                wanted += [pad + self.plain * outcome for outcome in range(1, state['steer_options'] + 1)
                           if outcome != state['steer_drawn'] + 1]
            if wanted:
                asked.append((node, key, wanted))
        replies = self.branches([(node, [(self.pads[pad],) for pad in wanted]) for node, _, wanted in asked])
        self.steered += sum(map(len, replies))
        self.expansions += sum(map(len, replies))
        return [(node, key, [(pad, self.mark(state, node.state['broken_targets']), physical(state))
                             for pad, state in zip(wanted, states) if state is not None])
                for (node, key, wanted), states in zip(asked, replies)]

    def reachable(self, state, *places):
        """Whether an article of a stream (Site.stream) made between two places can strike a target neither broken
        nor already owed."""
        track, (ax, ay), (bx, by) = self.world.track[min(state['tick'], len(self.world.track) - 1)], places[0], places[-1]
        for slot in self.order:
            if slot in self.floors or state['broken_targets'] >> slot & 1 or slot in state.get('owed', ()):
                continue
            (x, y), square = track[slot][:2], (bx - ax) ** 2 + (by - ay) ** 2
            along = max(0.0, min(1.0, ((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / square)) if square else 0.0
            if math.dist((x, y), (ax + along * (bx - ax), ay + along * (by - ay))) <= self.stream[1]:
                return True
        return False

    def puffs(self, children):
        """outcomes_of() for a special that rolls all through its press (Site.stream).

        What an article of it breaks is settled as it leaves the fighter, whatever the fighter does after and
        whatever the next one rolls, so each is asked about alone: followed for as long as it strikes, the
        fighter set aside, and only where a target stands in its reach. Of its outcomes the game's own is
        kept, and of each other set of targets one breaks the soonest there is. A breath whose one puff takes
        a target high and whose next takes another low is two such branches."""
        life, count, asked, drawn = self.stream[0], len(STICKS), {}, []
        for node, key, family in children:
            seen = set()
            for pad, state, cell in family:
                if pad >= self.plain:
                    continue    # a shield drop: no choice of the vocabulary's, and it rolls nothing
                which = (cell, pad // count, self.vocabulary.rank(key, pad))
                if state['steer_draws'] == node.state['steer_draws'] or which in seen:
                    continue
                seen.add(which)
                state['owed'] = node.state.get('owed', {})
                if not self.reachable(state, state['position']):
                    continue
                # (Two states that stand alike at a puff of the same place in the breath make the same one.)
                alike = (*(round(value, 1) for value in state['position']), state['facing'], state['motion_id'], state['steer_draws'],
                         state['broken_targets'], tuple(sorted(state['owed'].items())))
                asked.setdefault(alike, (node, pad, state))
                drawn.append((node, key, pad, state, alike))
        if not drawn:
            return []
        aside, families = self.aside[0] if self.aside is not None else self.pads[0], {}
        for alike, (node, pad, state) in asked.items():
            programs = self.followers.get((pad, 'puff'))
            if programs is None:
                programs = self.followers[pad, 'puff'] = [
                    R.Program((R.Step(self.pads[pad + self.plain * outcome], 1, 1), R.Step(aside, life, life)), life + 1, False, True)
                    for outcome in range(self.site.options + 1)]
            families.setdefault(id(node), (node, [], []))[1].append((alike, state))
            families[id(node)][2].extend(programs)
        kept = {}
        for (_, entries, programs), replies in zip(families.values(), self.programs([(node, programs) for node, _, programs in families.values()])):
            self.rollouts += len(programs)
            for index, (alike, state) in enumerate(entries):
                found = []
                for _, marks in replies[index * (self.site.options + 1):(index + 1) * (self.site.options + 1)]:
                    broke = {}
                    for tick, mask in marks or ():
                        for slot in self.order:
                            if slot not in self.floors and mask >> slot & 1 and not state['broken_targets'] >> slot & 1:
                                broke[slot] = min(tick, broke.get(slot, tick))
                    found.append(broke)
                best = {frozenset(found[0]): (sum(found[0].values()), 0)}
                for outcome, broke in enumerate(found[1:], 1):
                    mine = (sum(broke.values()), outcome)
                    if broke and mine[0] < best.get(frozenset(broke), (math.inf,))[0]:
                        best[frozenset(broke)] = mine
                kept[alike] = found[0], [(outcome, found[outcome]) for _, outcome in sorted(best.values()) if outcome]
        wanted = {}
        for node, key, pad, state, alike in drawn:
            own, others = kept[alike]
            state['owed'] = {**own, **state['owed']}
            for outcome, broke in others:
                wanted.setdefault(id(node), (node, key, []))[2].append((pad + self.plain * outcome, {**broke, **node.state.get('owed', {})}))
        replies = self.branches([(node, [(self.pads[pad],) for pad, _ in pads]) for node, _, pads in wanted.values()])
        self.steered += sum(map(len, replies))
        self.expansions += sum(map(len, replies))
        out = []
        for (node, key, pads), states in zip(wanted.values(), replies):
            family = []
            for (pad, owed), state in zip(pads, states):
                if state is not None:
                    self.mark(state, node.state['broken_targets'])
                    state['owed'] = owed
                    family.append((pad, state, physical(state)))
            out.append((node, key, family))
        return out

    def rolled(self, before, state, asked):
        """What sets a state apart that its cell does not show: the outcomes it has rolled, for as long as they
        last (Site.lasts), 0 once they are spent. A misfire looks like any Green Missile until it fires."""
        roll = before.get('roll', 0)
        if self.stream:
            # Two states of a breath are two for what its articles out will break, and for nothing else they rolled.
            roll, owed = 0, {slot: tick for slot, tick in state.get('owed', before.get('owed', {})).items()
                             if tick >= state['tick'] and not state['broken_targets'] >> slot & 1}
            for slot, tick in sorted(owed.items()):
                roll = (roll * 31 + tick * 32 + slot + 1) % 0x7FFFFFFF
            state['owed'], state['roll'] = owed, roll
            return roll
        if state['steer_draws'] != before['steer_draws']:
            drawn = state['steer_drawn'] + 1
            outcome = asked or (drawn if drawn <= state['steer_options'] else self.site.options + 1)
            roll = (roll * 31 + outcome) % 0x7FFFFFFF
        elif not (state['flying'] or not free(state) or self.site.lasts == 'held' and state.get('hand')):
            roll = 0
        state['roll'] = roll
        return roll

    def alike(self, fresh, ends):
        """Of the outcomes of one draw, one of each that comes to the same: what the articles out will break and
        when, and where the fighter can act again. Nine heights of a needle that all pass a target by are one
        needle, the game's own where it is among them. And an article's outcome is from here on what it will
        break, so that states owed the same are one cell again. What is in hand comes to nothing until it is thrown:
        a turnip and a Bob-omb pulled alike, the fighter in one place after, are two."""
        families = {}
        for fine, (node, pad, state, held, stall) in fresh.items():
            if state['steer_draws'] != node.state['steer_draws']:
                families.setdefault((id(node), physical(state), grip(state), held, stall), []).append((pad // self.plain, pad, fine))
        for family in families.values():
            known = set()
            for _, _, fine in sorted(family):
                state = fresh[fine][2]
                owed = tuple(sorted(state.get('promise', {}).items()))
                comes_to = (owed, tuple(sorted({(end['tick'], end['broken_targets'], end['motion_id'], *(round(value, 1) for value in end['position']))
                                                for end in ends[fine]})))
                if comes_to in known:
                    del fresh[fine], ends[fine]
                    continue
                known.add(comes_to)
                if self.site.lasts == 'flight' and self.args.promise:
                    roll = 0
                    for slot, tick in owed:
                        roll = (roll * 31 + tick * 32 + slot + 1) % 0x7FFFFFFF
                    state['roll'] = roll

    def settle(self, fresh):
        """{fine cell: the states each child is judged from}: itself if it can act, else where it first can
        (or HORIZON ticks on) with the stick let go and with it held toward its stage's target (in the air
        with --steer, held hard and half either way), the shield pressed out of an aerial. Children that die first either way are dropped from `fresh`.

        A state's place says little while it is committed: an air dodge is a burst of speed and then a
        helpless fall, a roll covers ground and then stands through its ending, and judged where they are
        both lead the beam for the ticks that matter and are behind for good after. Where a state comes
        out of what it has begun is what it is worth, and one that never comes out is worth nothing: left
        in, a fall into a pit past the target is the first state through every stage. The stick matters
        to where: a special that climbs and then falls helpless comes down where it went up unless it is
        steered, and followed with the stick let go no climb by one is ever worth its ticks."""
        ends, families = {}, {}
        self.settled = {}
        for fine, (node, pad, state, _, _) in fresh.items():
            motion = state['motion_id']
            if free(state) or self.boosted(state):
                ends[fine] = [state]
                continue
            sides, track = [0], self.world.track[min(state['tick'], len(self.world.track) - 1)]
            if self.args.steer and state['ground_or_air'] and not (self.args.steer_late and free(node.state)):
                # In the air a committed move is steered all the way, and where it comes down is worth
                # more than where it is: a climbing special that lands a unit from a platform's far edge
                # slides off it and acts the next tick, and one that lands in its middle stands through
                # thirty ticks. Followed only let go and held hard toward its target, a state's worth is
                # what one of those two comes to, and the landing between them shows in no state until
                # the tick before it: on Zelda's course the climb to the middle platform was kept only
                # where holding hard toward the target happened to end on an edge.
                sides = STEERS[:self.args.steers]
            else:
                for aim in self.aims(state['broken_targets']):
                    across = track[aim][0] - state['position'][0]
                    if abs(across) > NEAR and (across > 0) * 2 - 1 not in sides:
                        sides.append((across > 0) * 2 - 1)
            aerial = 'shield' if state['ground_or_air'] and motion in AERIALS else None
            # Inside a move that climbs by what is pressed during it (climb_survey), the pressing goes on:
            # followed with the stick alone, a special that rises while its button is pressed again and
            # again is a state about to fall, at every tick of its rise.
            aerial = aerial or self.worked.get(motion)
            press = (state['tick'] + 1) % 2 if aerial in ('shield', 'mash', 'reel') else 0
            rests = (self.landing[press] if aerial == 'shield' else self.mashing[press] if aerial == 'mash'
                     else self.reeling[press] if aerial == 'reel' else self.holding if aerial == 'hold' else self.rest)
            button = ATTACK * press if aerial == 'reel' else SHIELD * press if aerial == 'shield' else SPECIAL * press if aerial == 'mash' else SPECIAL if aerial == 'hold' else 0
            followed, known = self.settled.setdefault(fine, {}), node.ends or {}
            if motion in self.offwall and state['ground_or_air']:
                # Inside a move that climbs, with a wall to jump off somewhere: followed into a wall to each
                # side and off it. Such a jump is made in a few ticks of the move's ending, by a stick held
                # into the wall and thrown the other way as the fighter comes to it, and a state followed
                # with the stick held one way is never the state that makes it: Mario's off a wall he
                # reaches as his special begins to fall is his way up Yoshi's course in the records, from
                # one quarter-unit of floor, and no search made it.
                sides = [*sides, WALLED, -WALLED]
            if drops(state):
                # A shield on a platform is the tick before a drop. Followed with the stick alone it is let go of, and
                # stands through its ending: judged so, none is kept for the tick the drop takes.
                sides = [*sides, DROPPED]
            for side in sides:
                walled = abs(side) == WALLED
                first = self.walls[side] if walled else self.dropping[0] if side == DROPPED else self.sticks[side] + button
                was = known.get(side)
                if self.site is not None and (not side or self.stream and abs(side) == 1):
                    # And what its parent was followed with an outcome held for (looked), where this is that a tick on.
                    drew = state['steer_draws'] != node.state['steer_draws']
                    for look, (begun, how, end) in [(key[1], entry) for key, entry in known.items() if type(key) is tuple and key[0] == side]:
                        if begun == pad % self.plain and how == aerial and pad // self.plain == (look if drew else 0) and ahead(end, state):
                            followed[side, look] = (first, aerial, end)
                            if end is not None:
                                ends.setdefault(fine, []).append(end)
                if not walled and was is not None and was[0] == pad and was[1] == aerial and ahead(was[2], state):
                    # Its pad is the one its parent was followed with to this side: it is where that
                    # went a tick on, and comes out where that did. Most of a climb's states are such
                    # (an air dodge, a special and the fall after take no input but the stick's), and
                    # following each afresh was nine tenths of a search's rollouts.
                    followed[side] = (first, aerial, was[2])
                    if was[2] is not None:
                        ends.setdefault(fine, []).append(was[2])
                    continue
                asked = families.setdefault(id(node), (node, [], []))
                asked[1].append((fine, side, first, 'wall' if walled else aerial))
                if TALLY is not None:
                    TALLY[fine, side] = ('began' if free(node.state) else 'went on', 'air' if state['ground_or_air'] else 'ground', state['tick'])
                # With checkpoints: the state at every break on the way, for the tick of each (fell). One
                # program to each pad and way of following, made once: an arena sends it as first packed.
                which = (pad, press if aerial in ('shield', 'mash', 'reel') else None, side, aerial)
                program = self.followers.get(which)
                if program is None:
                    way = self.offthewall[side] if walled else self.dropped if side == DROPPED else rests[side]
                    program = self.followers[which] = R.Program((R.Step(self.pads[pad], 1, 1),) + way,
                                                                HORIZON + 1, False, True)
                asked[2].append(program)
        requests = [(node, programs) for node, _, programs in families.values()]
        for (_, entries, _), replies in zip(families.values(), self.programs(requests)):
            self.rollouts += len(entries)
            for (fine, side, first, aerial), (end, marks) in zip(entries, replies):
                if TALLY is not None:
                    kind = TALLY.pop((fine, side))
                    row = TALLIED.setdefault(kind[:2], [0, 0])
                    row[0] += 1
                    row[1] += (end['tick'] - kind[2]) if end is not None else HORIZON
                if end is not None and end['terminal'] and end['outcome'] != COMPLETED:
                    end = None
                if end is not None:
                    if self.floors:
                        stood = fresh[fine][2]['broken_targets'] & self.virtual
                        self.mark(end, stood)
                        marks = [(tick, mask | stood) for tick, mask in marks[:-1]] + [(end['tick'], end['broken_targets'])]
                    end['marks'] = marks
                    ends.setdefault(fine, []).append(end)
                self.settled[fine][side] = (first, aerial, end)
        if self.site is not None:
            self.looked(fresh, ends)
        for fine in [fine for fine, child in fresh.items() if fine in ends and self.idle(child, ends[fine])] if self.tethered else ():
            del ends[fine]
        for fine in [fine for fine in fresh if fine not in ends]:
            del fresh[fine]
        if self.stream:
            # (All its articles strike before the fighter can act, and every way it is followed shows them.)
            for _, _, state, _, _ in fresh.values():
                state['promise'] = state.get('owed', {})
        elif self.args.promise:
            before = time.perf_counter()
            self.promise(fresh, ends)
            self.promising += time.perf_counter() - before
            for fine, child in list(fresh.items()) if self.paired else ():
                # (Nor by where it is judged from: one a tick from the hit that parts them is ahead of every other until it is let go.)
                ends[fine] = [end for end in ends[fine] if not self.parted(end)]
                if not ends[fine] or self.parted(child[2]):
                    del fresh[fine], ends[fine]
        if self.site is not None and not self.stream:
            self.alike(fresh, ends)
        for fine, found in ends.items() if self.spare else ():
            # (What a state is judged from has used what the state has.)
            spent = fresh[fine][2].get('spent', 0) if fine in fresh else 0
            for end in found:
                end['spent'] = spent if end['ground_or_air'] else 0
        return ends

    def looked(self, fresh, ends):
        """Follow again, the stick let go (a stream: held each way as well), each state that has a steerable draw ahead of it before it can act:
        with each outcome held for, so that it is judged by the best its roll can be and not by the one the game
        would make. A search told only the game's own roll lets a press go before the draw it is made for."""
        asked = {}
        for fine, followed in self.settled.items():
            if fine not in fresh:
                continue
            node, pad, state, _, _ = fresh[fine]
            # (What a stream breaks is a matter of where the fighter goes while it is made: a press can take more
            # targets drifting than let go, so it is followed held each way too.)
            for side in (0, -1, 1) if self.stream else (0,):
                looks = [look for look in self.site.ahead() if (side, look) not in followed]
                if side not in followed or not looks or (len(looks) < len(self.site.ahead()) and not self.stream):
                    continue
                _, aerial, end = followed[side]
                if end is None or end['steer_draws'] == state['steer_draws']:
                    continue
                if self.stream and not self.reachable(state, state['position'], end['position']):
                    continue
                press = (state['tick'] + 1) % 2 if aerial in ('shield', 'mash', 'reel') else 0
                family = asked.setdefault(id(node), (node, [], []))
                for look in looks:
                    which = (pad, press, 'look', look, aerial, side)
                    program = self.followers.get(which)
                    if program is None:
                        program = self.followers[which] = R.Program((R.Step(self.pads[pad], 1, 1),) + self.holding_for(look, aerial, press, side),
                                                                    HORIZON + 1, False, True)
                    family[1].append((fine, side, look))
                    family[2].append(program)
        requests = [(node, programs) for node, _, programs in asked.values()]
        for (_, entries, _), replies in zip(asked.values(), self.programs(requests)):
            self.rollouts += len(entries)
            for (fine, side, look), (end, marks) in zip(entries, replies):
                first, aerial, _ = self.settled[fine][side]
                if end is not None and end['terminal'] and end['outcome'] != COMPLETED:
                    end = None
                if end is not None:
                    if self.floors:
                        stood = fresh[fine][2]['broken_targets'] & self.virtual
                        self.mark(end, stood)
                        marks = [(tick, mask | stood) for tick, mask in marks[:-1]] + [(end['tick'], end['broken_targets'])]
                    end['marks'] = marks
                    ends.setdefault(fine, []).append(end)
                self.settled[fine][side, look] = (first, aerial, end)
        for fine, followed in self.settled.items() if self.stream else ():
            # One roll of a stream breaks one target and another roll another: a press is worth what all of its
            # outcomes break between them, the fighter going one way.
            for side in (0, -1, 1) if fine in fresh else ():
                ways = [end for key, (_, _, end) in followed.items() if type(key) is tuple and key[0] == side and end is not None]
                if not ways:
                    continue
                before, found = fresh[fine][2]['broken_targets'], {}
                for end in ways:
                    for tick, mask in end['marks']:
                        for slot in self.order:
                            if mask >> slot & 1 and not before >> slot & 1:
                                found[slot] = min(tick, found.get(slot, tick))
                if len(found) > max(bin(end['broken_targets'] & ~before).count('1') for end in ways):
                    end, mask, marks = dict(max(ways, key=lambda way: bin(way['broken_targets']).count('1'))), before, []
                    for slot, tick in sorted(found.items(), key=lambda one: one[1]):
                        mask |= 1 << slot
                        marks.append((tick, mask))
                    end['broken_targets'], end['marks'] = mask, marks + [(end['tick'], mask)]
                    ends[fine].append(end)

    def holding_for(self, look, aerial, press, side=0):
        """settle()'s steps with the stick let go, or held to a side, every tick of them asking for an outcome."""
        ask = lambda pad: self.pads[pad + self.sticks[side] + self.plain * look]
        button = {'shield': SHIELD, 'mash': SPECIAL, 'reel': ATTACK}.get(aerial)
        if button is not None:
            return tuple(R.Step(ask(button * ((step + press) % 2)), 0, 1, 'free') for step in range(HORIZON))
        return (R.Step(ask(SPECIAL if aerial == 'hold' else 0), 0, HORIZON, 'free'),)

    def shot(self, state, found):
        """Remember where a projectile appeared and what it will break: only from there, and only what it
        breaks itself. A state whose parent's promise is unknown asks with one already on its way, and
        stands somewhere else; and a second article, made with a first still out, is asked about with
        the first's breaks among the answers, which are no doing of the place the second is made at (a
        Thunder cast at the spawn with a jolt six ticks from its target made the spawn a place that
        target breaks from in six ticks, and the guide led there)."""
        x, y = state['position']
        for slot, tick in found.items():
            # (A target that moves is shot at in a phase of its cycle, and is a survey's to place.)
            if tick >= state['tick'] and slot not in self.phases and slot not in self.sought:
                key = (round(x / SHOT) * SHOT, round(y / SHOT) * SHOT, slot)
                self.shots[key] = min(tick - state['tick'], self.shots.get(key, tick - state['tick']))
        # And which of them it broke together: each target's places are kept apart, and two targets that
        # break from one place are not thereby one press's (a jolt's and a Thunder's, from one floor).
        together = frozenset(slot for slot, tick in found.items() if tick >= state['tick'] and slot not in self.phases and slot not in self.sought)
        if len(together) > 1:
            self.volleys.setdefault((round(x / SHOT) * SHOT, round(y / SHOT) * SHOT), set()).add(together)

    def promise(self, fresh, ends):
        """Credit each child for the targets its articles in flight will break: every end it is judged
        from is given those targets as broken, at the ticks they will be.

        A rollout stops where the fighter can act again, and a projectile fired at a far target is still
        on its way then: judged there, the state that fired and left for the next target is a state far
        from its own target with nothing to show, and only shots that land inside the firing motion
        were ever kept. What a projectile will do is settled when it is made, whatever the fighter does
        after, so it is asked once and handed down: when a state begins a move that will have put an
        article in flight by the time it can act again (those that strike with a hitbox of their own: a
        cape the fighter swings is the fighter's move), and again when it appears. From the press and
        not from the appearing: for the ticks between, a state that has fired is a state falling away
        from its target with nothing to show, and is cut before its projectile exists. Once it is in
        flight the promise is handed down (state['promise']: {target: tick}) while articles are out. It is asked with the stick let go
        and held each way, since the fall after a shot may be one that has to be steered to survive: a
        way that dies has reported its breaks until then, and the earliest of any way is taken."""
        asked = {}
        for fine, (node, pad, state, _, _) in fresh.items():
            before = node.state
            risen = state['flying'] > before['flying']
            # On its way out: the state cannot act, and where it first can an article is in flight that is
            # not yet.
            coming = not free(state) and any(end['flying'] > state['flying'] for end in ends[fine])
            # An item taken out of the air breaks nothing more, whatever it was owed for: what else is out is asked about again.
            taken = state.get('hand') in self.dear and not before.get('hand')
            if not (risen or coming or state['flying']):
                state['promise'] = {}
            elif risen or coming or taken or 'promise' not in before:
                # Asked afresh on every tick until the projectile is there: where it appears is where the
                # fighter has drifted to by then, and a shot that only just reaches is one drift's of the
                # five followed. Handed down from the press, every child was owed the target whichever
                # way it drifted, and a beam of states waited forty ticks for breaks that never came.
                # Until the projectile is there the fighter is followed as it goes, the stick let go and held
                # each way, since where it appears is where the fighter has drifted to. From then on what it
                # breaks is no doing of the fighter's, which is set aside (self.aside): a fall after a shot
                # may be one no stick survives, and the break is owed all the same.
                # (A throw is no shot of the place it was made from: nothing leaves there without an item in hand.)
                state['fired'] = risen and before.get('hand') not in self.dear
                # What articles already out were to break before this one was pressed for: theirs, and no
                # part of what this one is known to break from here (None: not known, at a search's start).
                state['held'] = before.get('held') if before.get('coming') else frozenset(before['promise']) if 'promise' in before else None
                state['coming'] = coming and not risen
                which = (pad, 'promise', coming and not risen)
                programs = self.followers.get(which)
                if programs is None and self.aside is None:
                    programs = [R.Program((R.Step(self.pads[pad], 1, 1), R.Step(self.pads[stick], self.flight, self.flight)), self.flight + 1, False, True)
                                for stick in self.sticks.values()]
                elif programs is None:
                    aside, drifts = self.aside
                    programs = [R.Program((R.Step(self.pads[pad], 1, 1), R.Step(self.pads[stick], drifts, drifts), R.Step(aside, self.flight, self.flight)),
                                          drifts + self.flight + 1, False, True)
                                for stick in (self.sticks.values() if which[2] else [0])]
                self.followers[which] = programs
                asked.setdefault(id(node), (node, [], []))
                asked[id(node)][1].append((state, len(programs), 0))
                asked[id(node)][2].extend(programs)
                ahead = max((end['steer_draws'] - state['steer_draws'] for end in ends[fine]), default=0) if self.site is not None else 0
                if ahead and self.site.lasts == 'flight':
                    # What is on its way has its roll to come: asked with each outcome held for as well.
                    looks = self.followers.get((pad, 'promise', 'look'))
                    if looks is None:
                        rest = [(R.Step(self.pads[self.plain * look], self.flight, self.flight),) if self.aside is None else
                                (R.Step(self.pads[self.plain * look], self.aside[1], self.aside[1]), R.Step(self.aside[0], self.flight, self.flight))
                                for look in self.site.ahead()]
                        looks = [R.Program((R.Step(self.pads[pad], 1, 1), *steps), (self.aside[1] if self.aside else 0) + self.flight + 1, False, True)
                                 for steps in rest]
                        self.followers[pad, 'promise', 'look'] = looks
                    asked[id(node)][1][-1] = (state, len(programs), len(looks) if ahead > 1 else -len(looks))
                    asked[id(node)][2].extend(looks)
            else:
                state['promise'] = before['promise']
        for (_, states, _), replies in zip(asked.values(), self.programs([(node, programs) for node, _, programs in asked.values()])):
            self.rollouts += len(replies)
            start = 0
            for state, ways, looks in states:
                found = {}

                def gather(found, marks):
                    for tick, mask in marks or ():
                        for slot in self.order:
                            if slot not in self.floors and mask >> slot & 1 and not state['broken_targets'] >> slot & 1:
                                found[slot] = min(tick, found.get(slot, tick))
                    return found

                for _, marks in replies[start:start + ways]:
                    gather(found, marks)
                start += ways
                # One roll to come is one outcome's breaks, the most and then the soonest; several can be one of each.
                for _, marks in replies[start:start + abs(looks)]:
                    found = gather(found, marks) if looks > 0 else max(found, gather({}, marks), key=lambda one: (len(one), -sum(one.values())))
                start += abs(looks)
                state['promise'] = found
                if state.pop('fired') and state['held'] is not None:
                    self.shot(state, {slot: tick for slot, tick in found.items() if slot not in state['held']})
        for fine, (_, _, state, _, _) in fresh.items():
            owed = {slot: tick for slot, tick in state['promise'].items() if not state['broken_targets'] >> slot & 1}
            if not owed:
                continue
            credited = []
            for end in ends[fine]:
                left = sorted((tick, slot) for slot, tick in owed.items() if not end['broken_targets'] >> slot & 1)
                if left and not end['terminal']:
                    end, mask = dict(end), end['broken_targets']
                    marks = list(end.get('marks') or [(end['tick'], mask)])
                    for tick, slot in left:
                        mask |= 1 << slot
                        marks.append((max(tick, end['tick']), mask))
                    end['broken_targets'], end['marks'] = mask, marks
                credited.append(end)
            ends[fine] = credited

    def boosted(self, state):
        """Whether an air dodge with an item in hand can still be cut short by throwing it: as good as free, where it is.

        Judged by where the dodge ends it is a helpless fall with the item still in hand, and a throw that is made from a few units
        higher or further than any jump goes was let go of in the tick before it."""
        return state['motion_id'] == DODGE and state['anim_frame'] <= BOOST and state.get('hand') in self.dear

    def parted(self, state):
        """Whether one of the targets a planned throw takes together is broken with another neither broken nor owed.

        The one that is near falls sooner to the fighter than to the throw, and every state that takes it so is ahead at its stage until
        the other has to be fetched. On Samus's course the soonest plan had Peach catch a sword over the start and take 2 and 5
        by it from there; its search went up to 2 by hand, 35 ticks sooner, and had eight targets down at 691 for the plan's 502."""
        mask, owed = state['broken_targets'], state.get('promise', {})
        return any(mask >> slot & 1 and not all(mask >> other & 1 or other in owed for other in together) for slot, together in self.paired.items())

    def score(self, tick, mask, ends, late):
        """What the cut ranks a child by, for each target it may make for: (the targets of its band broken
        out of turn, the target, its merit by the guide and by a known way, its ticks through that target
        and the one after, whether its way to acting again breaks both, and its ticks to where a stage is
        retired, as its own stage reckons them and at the least). `ends` are the states it is judged from
        (settle); `late` says its stage is long past, and only a state that has left the stage's own
        target for last of three is still scored.

        It reads nothing a search changes once begun but the ways' fields it lays out as they are first
        asked for, so the children of a tick can be scored by several processes at once (scores)."""
        state, stage, total, reach = {'tick': tick}, self.stage(mask), len(self.order), max(2, self.args.band)
        # Sure of both: its way to acting again breaks its target and the one after. Its ticks are to
        # where it can act and a stage's are to a break, so it is not held to the stage's bound.
        both = stage + 1 < total and any(self.stage(end['broken_targets']) > stage + 1 for end in ends)
        window = sum(1 << slot for slot in self.order[stage + 1:stage + self.args.band]) & mask
        out = []
        for aim in self.aims(mask):
            plain = aim == self.order[stage] and not window
            if late and (plain or self.args.band < 3):
                continue
            merits = [self.merits(state, end, aim) for end in ends]
            # Through the order's next target and the one after: each end's ticks until both are broken.
            sided = getattr(self.args, 'whole_sided', False)
            through = min(self.chain(state, merit, end, aim, min(stage + self.args.through_depth, total), sided=sided) for merit, end in zip(merits, ends))
            # What a stage is retired by is reckoned where every order a band allows is through the
            # same targets: as many past the stage's leading ones as the band is wide (two at the
            # least). `own` is a state's ticks to there for the stage before, and `least` its own
            # for this one: for a state that takes a target out of turn, the least they could come to.
            # Reckoned two targets on whatever the band, a state that left a target for last of
            # three was held to breaking it second.
            own = min(self.chain(state, merit, end, aim, min(stage + reach - 1, total)) for merit, end in zip(merits, ends))
            least = through if plain and reach == 2 else min(
                self.chain(state, merit, end, aim, min(stage + reach, total), not plain) for merit, end in zip(merits, ends))
            # Through every target left, on the clock: where the targets come round, a state a few ticks later
            # to its own can finish no later, or sooner, and only the whole order shows it.
            whole = min(self.chain(state, merit, end, aim, total, sided=sided) for merit, end in zip(merits, ends)) \
                if getattr(self.args, 'whole', 0.0) and (self.intercept is not None or self.slings) else math.inf
            out.append((window, aim, min(merit[0] for merit in merits), min(merit[1] for merit in merits), through, both, own, least, whole))
        return out

    def scores(self, asked):
        """score() of each child asked for (its cell, tick, targets broken, ends and whether its stage is
        long past), in turn: by the search's scorers where there are children enough to be worth sending.

        Along a whole route with a band, a tick has some twenty-five thousand children in a handful of
        groups, and scoring them here took more of the tick than following them did: a second and a
        half of two on thirty-two cores, the arena idle the while."""
        if self.scorers is None or len(asked) < POOLED:
            return [self.score(tick, mask, ends, late) for _, tick, mask, ends, late in asked]
        slim = [(tick, mask, [{key: end[key] for key in SCORED if key in end} for end in ends], late)
                for _, tick, mask, ends, late in asked]
        size = -(-len(slim) // self.args.scorers)
        parts = self.scorers.map(scored, [slim[start:start + size] for start in range(0, len(slim), size)])
        return [row for part in parts for row in part]

    def cut(self, fresh, ends, depth):
        """The children kept: per group (the order's leading targets broken, those broken out of turn
        among the ones a state may make for, and the one made for), each niche's best few by each merit,
        then the best of those."""
        staged, levels, total, asked, sound = {}, {}, len(self.order), [], dict(self.sound)
        for fine, (_, _, state, _, _) in fresh.items():
            mask = self.downed(state)
            stage = self.stage(mask)
            if stage not in self.first:
                # A target taken out of turn is counted with the one before it: every stage up to this one is reached.
                for earlier in range(min(self.first), stage):
                    self.first.setdefault(earlier, depth)
                self.first[stage] = depth
                self.log({'event': 'stage', 'stage': stage, 'depth': depth, 'tick': state['tick'],
                          'route': self.breaks and (self.breaks[stage - 1] if stage else 0)})
            if stage not in self.acted and free(state):
                # Where a stage's first break flatters (the target taken from further off, by a longer move),
                # the first state past it that can act is what the route's own is to be set against.
                self.acted[stage] = depth
                self.log({'event': 'acts', 'stage': stage, 'depth': depth, 'tick': state['tick'],
                          'route': self.breaks and self.acts[stage]})
            if not state['ground_or_air'] and stage not in self.sound:
                for earlier in range(stage + 1):
                    self.sound.setdefault(earlier, depth)
                self.log({'event': 'sound', 'stage': stage, 'depth': depth, 'tick': state['tick']})
            if stage == total:
                # Every target is broken, or will be; the course ends on a later tick.
                left = float(max([0, *(tick - state['tick'] for slot, tick in state.get('promise', {}).items() if not state['broken_targets'] >> slot & 1)]))
                staged.setdefault((stage, 0, None), {}).setdefault(niche(state), []).append((left, left, fine, left, False, left, left, left))
                continue
            # Long after the stage past it stood on ground, a stage's states are let go (score). Where that
            # stage first stood on ground this tick, it is not long after.
            later = sound.get(stage + 1)
            asked.append((fine, state['tick'], mask, ends[fine], later is not None and depth > later + self.args.delta * LINGER))
        for (fine, _, mask, _, _), rows in zip(asked, self.scores(asked)):
            stage, state = self.stage(mask), fresh[fine][2]
            for window, aim, by_guide, by_way, through, both, own, least, whole in rows:
                staged.setdefault((stage, window, aim), {}).setdefault(self.niched(fresh[fine]), []).append(
                    (by_guide, by_way, fine, through, both, own, least, whole))
                levels[stage] = min(levels.get(stage, own), own)
        # What headway each stage has made on its own target: the least any state's way to it by the guide
        # was at first, and has been since. A search given up says both (run).
        for (stage, window, aim), niches in staged.items():
            if stage < total and not window and aim == self.order[stage]:
                best = min(member[0] for members in niches.values() for member in members)
                row = self.headway.setdefault(stage, [depth, best, best])
                if depth - row[0] <= SETTLED:
                    row[1] = min(row[1], best)
                row[2] = min(row[2], best)
        # A stage with a sound one after it keeps the states that can still be ahead of that one's best
        # once both stages' targets are broken: their ticks to that, against its best's.
        for group in sorted(staged):
            stage = group[0]
            if stage + 1 in levels and stage + 1 in self.sound and stage + 1 < total:
                bound = levels[stage + 1] + self.args.delta
                # (With --hold, one with an item in hand may be as much later as coming by it takes.)
                late = lambda member: self.dear.get(fresh[member[2]][2].get('hand'), 0) if getattr(self.args, 'hold', 0.0) else 0
                for key, members in list(staged[group].items()):
                    members[:] = [member for member in members if member[6] <= bound + late(member) or member[4]]
                    if not members:
                        del staged[group][key]
                if not staged[group]:
                    del staged[group]
        along = lambda member: (member[1], member[0])
        onward = lambda member: (member[3], member[0])
        entire = lambda member: (member[7], member[0])
        chosen, self.sizes = [], []
        for (stage, window, aim), niches in staged.items():
            before = len(chosen)
            seldom = lambda member: (self.visits.get(self.place(fresh[member[2]][2], stage), 0), member[0])
            known = stage == total or aim in self.ways
            # The order's own group has the beam; one that takes a target out of turn has a share of it.
            beam = self.args.beam if stage == total or (not window and aim == self.order[stage]) else int(self.args.beam * self.args.side)
            shares = [(along, int(beam * self.args.follow) if known else 0),
                      (onward, int(beam * self.args.through)),
                      (entire, int(beam * getattr(self.args, 'whole', 0.0)) if self.intercept is not None or self.slings else 0),
                      (seldom, int(beam * (self.args.wander if known else self.args.roam)))]
            picked = set()
            for members in niches.values():
                picked.update(sorted(members)[:self.args.per])
                picked.update(sorted((member for member in members if member[4]), key=onward)[:self.args.per])
                for by, share in shares:
                    if share:
                        picked.update(sorted(members, key=by)[:self.args.per])
            # Sure of two targets by one move, first: reckoned to where it can act again, such a state is
            # behind every state that only hopes to be through both sooner, and there are never many.
            taken = [member for member in sorted(picked, key=onward) if member[4]][:int(beam * SURE)]
            picked.difference_update(taken)
            if self.args.each:
                # Every niche's own best few, before any niche has more: the beam then holds each thing
                # its states are doing, somewhere, and the rest of it the best of all of them. Filled by
                # merit alone it is the leading way gone a thousand ways.
                own = sorted(member for members in niches.values() for member in sorted(members, key=onward)[:self.args.each]
                             if member not in taken)[:max(0, beam - len(taken))]
                picked.difference_update(own)
                taken += own
            # States on the ground, next: somewhere to try again from. Every merit is a distance or a
            # count of ticks, and over a pit the states that best them are the ones falling into it. On
            # Samus's course a search had nine targets down and a state standing on a platform below the
            # ninth, kept none but the states already crossing to the last under the course, and lost
            # the whole stage with them a hundred ticks later. A cell once kept is not kept again, so
            # what a standing state tries once those are gone is something else.
            safe = sorted(member for member in picked if not fresh[member[2]][2]['ground_or_air'])[:int(beam * self.args.safe)]
            picked.difference_update(safe)
            taken += safe
            if getattr(self.args, 'hold', 0.0):
                # And states with an item in hand (--hold): what it took to come by it is behind them and what it
                # is good for is ahead, so every other merit has them late until the throw. (An item come by, and
                # thrown: Peach's parasol is in her hand all through her up special.)
                armed = sorted(member for member in picked if fresh[member[2]][2].get('hand') in self.dear)[:int(beam * self.args.hold)]
                picked.difference_update(armed)
                taken += armed
            for by, share in shares:
                best = sorted(picked, key=by)[:share]
                picked.difference_update(best)
                taken += best
            # (Shares that come to more than the beam leave none to the rest: a negative slice would keep all but a few.)
            rest = sorted(picked)[:max(0, beam - len(taken))]
            chosen += taken + rest
            if self.args.soft:
                # A share more, drawn from every state of the group not kept, each as likely as it is
                # near the best of them: e to the minus its ticks behind over --heat. The best few by
                # each merit are the same way gone a little differently, and a way that is behind
                # until it pays (a slower fall that keeps its height; a jump turned round for the move
                # after) has none of them from the tick it falls behind. Drawn so, the states of such
                # a way are kept in proportion to their number and how far behind they are.
                held = {member[2] for member in taken} | {member[2] for member in rest}
                pool = [member for members in niches.values() for member in members
                        if member[2] not in held and math.isfinite(member[3])]
                if pool:
                    least = min(member[3] for member in pool)
                    # (The k largest of u ** (1 / weight): a draw of k without putting back, each by its weight.)
                    keyed = sorted(pool, key=lambda member: -math.log(self.chance.random() or 1e-12) / math.exp(-(member[3] - least) / self.args.heat))
                    chosen += keyed[:int(beam * self.args.soft)]
            self.sizes.append(len(chosen) - before)
        if getattr(self, 'traced', None):
            # Where a route named for tracing stands in the cut: whether its state of this tick is among the
            # children, whether it is kept, and in each group it is scored in, its place by each merit.
            kept = {member[2] for member in chosen}
            for fine, (_, _, state, _, _) in fresh.items():
                if self.traced.get(state['tick']) == like(state):
                    rows = []
                    for group, niches in staged.items():
                        members = [member for found in niches.values() for member in found]
                        mine = next((member for member in members if member[2] == fine), None)
                        if mine is not None:
                            rows.append({'group': [group[0], group[1], group[2]], 'count': len(members), 'mine': [round(value, 1) if isinstance(value, float) else value for value in mine[:2] + mine[3:]],
                                         'plain': sorted(members).index(mine), 'onward': sorted(members, key=onward).index(mine),
                                         'best': [round(value, 1) if isinstance(value, float) else value for value in min(members, key=onward)[:2] + min(members, key=onward)[3:]]})
                    self.log({'event': 'trace', 'tick': state['tick'], 'kept': fine in kept, 'free': free(state), 'motion': state['motion_id'],
                              'place': [round(value, 1) for value in state['position']], 'groups': rows})
        names = {group: str(group[0]) if group[2] is None or (not group[1] and group[2] == self.order[group[0]])
                 else f'{group[0]}+{group[1]:x}>{group[2]}' for group in staged}
        return [member[2] for member in chosen], {names[group]: self.describe(niches, fresh) for group, niches in staged.items()}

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

    def tried(self, frontier, fresh, likely):
        """States tried on known routes' inputs: ({fine cell: (route, its tick, the tick of its next break)}
        for each child the inputs carry to that break, the frontier's riders they carry to theirs
        ({id: the break's tick}) and the ids of those they do not).

        A state boards a route to keep a lead: the rest of the route is a way to the end from where it
        stands, as many ticks sooner as it stands ahead. Boarded by likeness alone (standing in the
        route's cell of place, speed, motion and frame at a later tick), few states board and those that
        do are the wrong ones. From the states of a route eighteen ticks ahead of the one it was grown
        from, that route's inputs reached its next break in 672 of 6,700 trials, at up to twenty ticks
        ahead; half of those states stood more than six units from where the route had and half in
        another motion, and not one in fourteen was like it by the cell. On the stretch where the lead
        was then lost, the route's inputs carried 117 states to the break and none of the 47 the cell
        admitted. What a route's inputs do for a state is found by running them.

        So each count of ticks ahead, from the furthest down to the best already known to work, is
        tried from the few children nearest where the route stood then (and from any the cell
        admits, `likely`): the route's inputs as far as its next break. A child they carry there rides,
        known good to that break; a rider is tried again at each break, on the stretch after, and one
        the inputs fail is let go there and then, where the search around it can begin again from as
        far ahead as it had come. (A stretch may fail every state ahead of the route: the flipper on
        Bowser's course throws the fighter across a floor, the route had set it spinning, and it is not
        where it was fourteen ticks sooner.) A route is tried from a few ticks behind a state as well:
        to a search of another order, a known route boarded late is still a way to the end."""
        origin, asked, tick = self.session.origin, {}, next(iter(fresh.values()))[2]['tick'] if fresh else None
        near = {}
        for fine, (_, _, state, _, _) in fresh.items():
            if state['input_disabled']:
                continue        # before the course lets the fighter move, every state is the route's own
            x, y = state['position']
            near.setdefault((state['broken_targets'], state['ground_or_air'], math.floor(x / NEARBY), math.floor(y / NEARBY)), []).append(fine)

        def ask(node, pads, entry):
            family = asked.setdefault(id(node), (node, [], []))
            family[1].append(entry)
            family[2].append(pads)
            return sum(len(entries) for _, entries, _ in asked.values()) < TRIED

        def fits(rail, at):
            """Whether a route's inputs from a tick go on in the order searched. A search of an order
            that boards a route of another finishes the course in that route's order, and sooner than
            a first search of its own would: it was asked what its order takes. So is a search along
            a route. Free to board any route it stood a tick ahead of, a new order's search along
            itself came back as the best route's order from the first state the two shared (the
            second break, on Samus's course, for two orders of three), and no order that began as
            the best route did was ever searched twice as itself. Where what is left of the two
            orders is the same, the rest of the other route is still a way to the end."""
            mask = rail.joints[at][0]
            return rail.left(at) == [slot for slot in self.order if not mask >> slot & 1]

        for node in frontier:
            # A rider past the break it was known good to: the stretch after.
            if node.rides is not None and node.rides[2] <= node.rides[1] < len(node.rides[0].pads):
                rail, at, _ = node.rides
                ask(node, tuple(rail.pads[at:rail.upto(at)]), (None, node, rail, at))
        for fine, (rail, at) in likely.items():
            node, pad = fresh[fine][:2]
            if fits(rail, at):
                ask(node, (self.pads[pad],) + tuple(rail.pads[at:rail.upto(at)]), (fine, None, rail, at))
        # The best lead each route is already ridden at, by a rider known good to its next break. Along a
        # route, which rides itself, nothing is gained by boarding another behind it.
        least = -self.lags - 1
        known = [max((node.rides[1] - node.state['tick'] for node in frontier
                      if node.rides is not None and node.rides[0] is rail and node.rides[2] > node.rides[1]), default=least)
                 for rail in self.rails]
        for lead in range(LEADS, least, -1) if tick is not None else ():
            full = False
            for rail, best in zip(self.rails, known):
                at = tick + lead
                if lead <= best or not 0 <= at < min(len(rail.pads), len(rail.places)) or not fits(rail, at):
                    continue
                (x, y), (mask, *_, air) = rail.places[at], rail.joints[at]
                around = [fine for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                          for fine in near.get((mask, air, math.floor(x / NEARBY) + dx, math.floor(y / NEARBY) + dy), ())
                          if likely.get(fine, (None,))[0] is not rail]
                for fine in sorted(around, key=lambda fine: math.dist(fresh[fine][2]['position'], (x, y)))[:TRIES]:
                    node, pad = fresh[fine][:2]
                    full = not ask(node, (self.pads[pad],) + tuple(rail.pads[at:rail.upto(at)]), (fine, None, rail, at)) or full
            if full:
                break
        carried, good, failed = {}, {}, set()
        requests = [(node, pads) for node, _, pads in asked.values()]
        for (_, entries, _), replies in zip(asked.values(), self.branches(requests)):
            self.trials += len(entries)
            for (fine, rider, rail, at), end in zip(entries, replies):
                upto = rail.upto(at)
                done = end is not None and (end['terminal'] and end['outcome'] == COMPLETED if upto == len(rail.pads)
                                            else not end['terminal'] and end['broken_targets'] == rail.joints[upto][0])
                if rider is not None:
                    if done:
                        good[id(rider)] = upto
                    else:
                        failed.add(id(rider))
                elif done and (fine not in carried or at > carried[fine][1]):
                    carried[fine] = (rail, at, upto)
        return carried, good, failed

    def keep(self, frontier, fresh, chosen):
        """The next frontier: a snapshot per chosen child, forked from its parent, and the next state of
        every state that rides a route.

        A state rides a route when it takes the route's inputs from where it stands about as the route
        once stood. The route followed rides itself from the start. A child that a known route's inputs
        carry to that route's next break (tried()) is put on the route too, one to each count of ticks
        ahead: the rest of the route is then a way to the end from there, that many ticks sooner, and
        one the cut would have to find again input by input, against every state that looks nearer. (It
        did not: a state seventeen ticks ahead of its route at the top of Bowser's staircase finished
        level with it, pass after pass, where the route's own inputs from there finish seventeen ahead.)
        A rider stays one for as long as it has broken the targets the route had by the same tick of its own."""
        families, likely = {}, {}
        for fine, (node, pad, state, held, stall) in fresh.items():
            key = joint(state)
            for rail in self.rails:
                tick = rail.last.get(key)
                if tick is not None and state['tick'] - (self.lags if self.args.trials else -1) <= tick < len(rail.pads):
                    likely[fine] = (rail, tick)
        if self.args.trials:
            carried, good, failed = self.tried(frontier, fresh, likely)
        else:
            carried, good, failed = {fine: (rail, tick, 0) for fine, (rail, tick) in likely.items()}, {}, set()
        for rail in self.rails:
            rail.leads = {node.rides[1] - node.state['tick'] for node in frontier
                          if node.rides is not None and node.rides[0] is rail and id(node) not in failed}
        boarded = {}
        # The furthest ahead first; one rider to each lead a route has not got one at, and no more than
        # RIDERS to a route but for one further ahead than any.
        for fine, (rail, tick, upto) in sorted(carried.items(), key=lambda item: -item[1][1]):
            lead = tick - fresh[fine][2]['tick']
            if lead not in rail.leads and (len(rail.leads) < RIDERS or lead > max(rail.leads)):
                rail.leads.add(lead)
                boarded[fine] = (rail, tick, upto)
        for fine in dict.fromkeys(list(chosen) + list(boarded)):
            node, pad, state, held, stall = fresh[fine]
            self.seen.add(fine)
            place = self.place(state, self.stage(self.downed(state)))
            self.visits[place] = self.visits.get(place, 0) + 1
            families.setdefault(id(node), (node, []))[1].append((self.pads[pad], state, held, stall, boarded.get(fine), self.settled.get(fine)))
        for node in frontier:
            if node.rides is not None and node.rides[1] < len(node.rides[0].pads) and id(node) not in failed:
                rail, tick, upto = node.rides
                families.setdefault(id(node), (node, []))[1].append((rail.pads[tick], None, 0, 0, (rail, tick + 1, good.get(id(node), upto)), None))
        out, families = [], list(families.values())
        for start in range(0, len(families), KEEPS):
            part = families[start:start + KEEPS]
            requests = [(node, [(pad,) for pad, *_ in children]) for node, children in part]
            for (node, children), replies in zip(part, self.kept(requests)):
                for (pad, state, held, stall, rides, ends), snapshot in zip(children, replies):
                    if snapshot is None:
                        continue
                    if state is None:
                        # The next state of a rider: no cell of the search's, so its own is marked seen.
                        state = snapshot.state
                        self.seen.add(cell_key(*physical(state), 0, 0, 0, grip=grip(state)))
                        rail, tick, _ = rides
                        # It rides for as long as it has broken what the route had by then. Asked to go on
                        # standing just as the route did, a rider a third of a unit off was let go within
                        # ticks, and it is such riders that finish: the route's inputs forgive that much.
                        if tick >= len(rail.joints) or state['broken_targets'] & ~self.virtual != rail.joints[tick][0]:
                            rides = None
                    child = Node(node, pad, snapshot, state, held, stall, rides, ends)
                    if state['terminal']:
                        if state['outcome'] == COMPLETED and self.finished is None:
                            self.finished = child
                        snapshot.close()
                        continue
                    out.append(child)
                    if self.args.until is not None and self.stage(node.state['broken_targets']) < self.args.until <= self.stage(state['broken_targets']):
                        # Through the stage asked for (--until-more): told apart by where the fighter can
                        # next act and with what, and the soonest of each kept. The first through a target
                        # may be the worst off for what comes next: a climbing special that takes it a few
                        # ticks sooner leaves the fighter helpless until it lands, where an aerial from the
                        # same place leaves it a jump. One that never acts again is no arrival.
                        after = [state] if free(state) else [end for _, _, end in (ends or {}).values() if end is not None and not end['terminal']]
                        if after:
                            end = min(after, key=lambda end: end['tick'])
                            x, y = end['position']
                            grain = self.args.until_grain
                            key = (round(x / grain), round(y / grain), end['ground_or_air'], min(end['jumps_used'], 2), end['motion_id'] in HELPLESS)
                            if key not in self.arrivals or end['tick'] < self.arrivals[key][1]['tick']:
                                self.arrivals[key] = (child, end)
                    if rides is None:
                        # Through a stage, and through every one before it: two targets may fall in one tick.
                        for stage in range(self.stage(state['broken_targets']), -1, -1):
                            if self.leaders.setdefault(stage, child) is not child:
                                break
                    elif node.rides is None:
                        self.log({'event': 'rides', 'tick': state['tick'], 'of': rides[1], 'route': self.rails.index(rides[0]),
                                  'to': rides[2]})
        return out

    def placed(self, fresh, kept, tick):
        """For a diagnosis (BTT_TRACE_PLACES): by stage, what became of the chances to fire at the stage's
        target from a place it is known to break from. A chance is a parent that can act within a
        distance of such a place; counted are its children, those that press the special, those of
        them owed the target by what they fired, and those of each kept by the cut."""
        if not hasattr(self, 'chances'):
            self.chances, self.spots = {}, {}
            for (x, y, slot) in self.shots:
                self.spots.setdefault(slot, []).append((x, y, 0))
            for (x, y, slot), (_, mask) in self.vocabulary.behind.get(self.session.origin.id, {}).items():
                self.spots.setdefault(slot, []).append((x, y, mask))
        count, special = len(STICKS), BUTTONS.index(('B',))
        for fine, (node, pad, state, _, _) in fresh.items():
            stage = self.stage(node.state['broken_targets'])
            if stage >= len(self.order):
                continue
            slot, (px, py), mask = self.order[stage], node.state['position'], node.state['broken_targets']
            row = self.chances.setdefault(stage, {'target': slot, 'places': len(self.spots.get(slot, ())), 'nearest': None, 'first': {},
                                                   'tight': [0] * 8, 'loose': [0] * 8, 'anywhere': [0] * 4,
                                                   'presses': [0] * 5, 'owed': [0] * 5, 'above': 0.0, 'aimed': [0] * 6})
            owed, pressed, held = slot in state.get('promise', ()) and not mask >> slot & 1, pad % self.plain // count == special, fine in kept
            hit = state['broken_targets'] >> slot & 1 and not owed
            row['anywhere'] = [a + b for a, b in zip(row['anywhere'], (owed, owed and held, hit, hit and held))]
            if not free(node.state):
                continue
            least = min((math.dist((px, py), (x, y)) for x, y, need in self.spots.get(slot, ()) if need & mask == need), default=None)
            if least is None:
                continue
            if pressed:
                # Every press by its distance from the nearest place, and those owed the target: how far
                # from a place the presses that work are made, and how far over it (`above`, summed).
                bucket = sum(least > reach for reach in (6.0, 16.0, 32.0, 64.0))
                row['presses'][bucket] += 1
                if owed:
                    row['owed'][bucket] += 1
                    row['above'] += py - min((math.dist((px, py), (x, y)), y) for x, y, need in self.spots.get(slot, ()) if need & mask == need)[1]
            if row['nearest'] is None or least < row['nearest']:
                row['nearest'] = round(least, 1)
            if pressed and least <= 6.0:
                # Of the presses at a place: those of the special with the stick let go, those of them
                # facing as the survey's shot from the place did, and of each those owed the target.
                aims = self.vocabulary.aims.get(self.session.origin.id, {})
                spot = min((math.dist((px, py), (x, y)), x, y) for x, y, need in self.spots.get(slot, ()) if need & mask == need)[1:]
                entry = next(iter(aims.get((*spot, slot), {}).values()), None)
                plain = pad % count == 0
                faced = plain and entry is not None and (state['facing'] > 0) == (entry[1] > 0)
                row['aimed'] = [a + b for a, b in zip(row['aimed'], (plain, plain and owed, faced, faced and owed, not plain, not plain and owed))]
            for name, reach in (('tight', 6.0), ('loose', 16.0)):
                if least <= reach:
                    row['first'].setdefault(name, tick)
                    row[name] = [a + b for a, b in zip(row[name], (1, held, pressed, pressed and held, pressed and owed, pressed and owed and held,
                                                                  pressed and state['flying'] > node.state['flying'], 0))]
        if tick % 50 == 0:
            self.log({'event': 'places', 'tick': tick, 'stages': self.chances})

    def frontier_saved(self, frontier, start, depth, stood):
        """The frontier as it stood before the tick a stage was first reached, to a file a search of another
        order that begins the same way is begun from (--frontier): each state's inputs and what the search
        held of it, and what the search had made of its stages until then.

        Two orders alike in their first targets are one search until those are broken, and an order
        one move from a searched one is alike in most of them: searched from the origin, it is that
        search made again for as long as they agree."""
        index = {pad: number for number, pad in enumerate(self.pads) if pad is not None}
        first, sound, acted, headway = stood
        # A pad of the search's own by its number; one a state took riding a known route (--ways) may be
        # none of those, and is kept whole.
        rows = [{'pads': [index.get(pad, pad.hex()) for pad in node.pads()], 'held': node.held, 'stall': node.stall, 'state': node.state}
                for node in frontier if node.rides is None]
        taken = pickle.dumps({'tick': start + depth - 1, 'order': list(self.order), 'nodes': rows,
                              'first': {stage: at + start for stage, at in first.items()}, 'sound': {stage: at + start for stage, at in sound.items()},
                              'acted': {stage: at + start for stage, at in acted.items()},
                              'headway': {stage: [row[0] + start, row[1], row[2]] for stage, row in headway.items()}})
        self.args.save_frontiers.mkdir(parents=True, exist_ok=True)
        for stage in self.first:
            if stage not in first:
                tidy.publish(self.args.save_frontiers / f'stage-{stage:02d}.pkl', taken)

    def reroot(self, frontier, start):
        """Every frontier state again, replayed from the origin.

        A snapshot is a fork of its parent's, and forking costs more with every generation of ancestry
        behind it: a whole route's search, left to itself, ran at a seventh of its pace by its 500th tick
        with nine tenths of the machine's time in the kernel. A replayed state has none of that ancestry,
        and replaying a frontier takes a second or two on every core."""
        if self.arena is not None:
            return      # an arena's states are images, with no ancestry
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
        followed = self.breaks is not None
        taken = pickle.loads(args.frontier.read_bytes()) if args.frontier is not None else None
        if taken is None:
            root = self.world.root.keep(pads[:start]) if self.arena is None else self.arena.keep(pads[:start])
            frontier = [Node(None, None, root, root.state, rides=(self.rails[0], start, len(pads)) if followed else None)]
        else:
            # Another search's frontier, as it stood the tick before its first state broke some target:
            # every state replayed from the origin by its inputs, and taken as that search held it. An
            # order that begins as that search's did is, to there, that search.
            require(self.arena is not None and not followed and not pads, '--frontier is for an order searched in an arena')
            start, frontier = taken['tick'], []
            befores = [tuple(self.pads[pad] if isinstance(pad, int) else R.Pad.from_hex(pad) for pad in row['pads']) for row in taken['nodes']]
            for first in range(0, len(befores), KEEPS):
                (replies,) = self.arena.run([(b'K', A.ORIGIN, befores[first:first + KEEPS])])
                for row, before, (status, park) in zip(taken['nodes'][first:first + KEEPS], befores[first:first + KEEPS], replies):
                    # (Told by what the game holds of it: an image's hash is of more than the game, and a state
                    # replayed is another image.)
                    require(not status and all(park.state[key] == row['state'][key] for key in ('tick', 'position', 'velocity', 'broken_targets', 'motion_id', 'rng_seed')),
                            'a frontier state does not replay')
                    node = Node(None, None, park, row['state'], row['held'], row['stall'])
                    node.before = before
                    frontier.append(node)
        self.finished, self.most = None, most_states(args.worker_gb * args.arena, args.beam) if args.worker_gb else 0
        # (For a diagnosis: the states of the route named by BTT_TRACE_ROUTE, by tick, looked for in each cut.)
        self.traced = {}
        if os.environ.get('BTT_TRACE_ROUTE'):
            with self.world.root.keep() as walker:
                for tick, pad in enumerate(R.load_route(Path(os.environ['BTT_TRACE_ROUTE']), self.session.origin).pads, 1):
                    self.traced[tick] = like(walker.step((pad,)))
        self.finished = None
        if taken is None:
            self.seen, self.first, self.sound, done = set(), {self.stage(root.state['broken_targets']): 0}, {}, None
            self.acted = {self.stage(root.state['broken_targets']): 0}
            self.headway = {}       # {stage: [the depth of its first cut, its least way to its target at first, and since]}
        else:
            # (What that search had made of its stages, by this one's count of ticks.)
            self.seen, done = set(), None
            self.first, self.sound, self.acted = ({stage: depth - start for stage, depth in taken[name].items()} for name in ('first', 'sound', 'acted'))
            self.headway = {stage: [row[0] - start, row[1], row[2]] for stage, row in taken['headway'].items()}
        self.leaders = {}       # the first state kept at each stage
        self.settling = 0.0     # seconds spent following states to where they can act, the promises among them (settle)
        self.promising = 0.0    # seconds spent asking what projectiles will break (promise)
        self.arrivals = {}      # with --until: {where and with what it can next act: (a state through that stage, where it can act)} (keep)
        started = time.perf_counter()
        if args.scorers:
            # Forked here, with everything score() reads in place; none of them touches the arena.
            global SCORING
            SCORING = self
            self.scorers = multiprocessing.get_context('fork').Pool(args.scorers)
        try:
            spent = [0.0, 0.0, 0.0, 0.0]      # expanding, cutting, keeping, re-rooting
            told = 1
            for depth in range(1, len(pads) - start if followed else args.limit):
                before = time.perf_counter()
                stood = (dict(self.first), dict(self.sound), dict(self.acted), {stage: list(row) for stage, row in self.headway.items()}) if args.save_frontiers else None
                fresh, done = self.expand(frontier, start + depth)
                if done is not None or before - started > args.minutes * 60 or (args.until in self.first and depth >= self.first[args.until] + args.until_more):
                    break
                if not followed and (not fresh or depth - max(self.first.values()) > args.patience):
                    # Said as a deadline missed is, for whoever asked: the stage it was given up in and when.
                    # A stage every state died in is one no patience would have outlasted.
                    spent = depth if fresh else max(self.first.values()) + args.patience + 1
                    self.log({'event': 'late', 'stage': max(self.first) + 1, 'tick': start + spent, 'why': 'patience' if fresh else 'dead',
                              'headway': [round(value, 1) for value in self.headway.get(max(self.first), [0, 0.0, 0.0])[1:]]})
                    break
                expanded = time.perf_counter()
                settling = time.perf_counter()
                settled = self.settle(fresh)
                self.settling += time.perf_counter() - settling
                chosen, counts = self.cut(fresh, settled, depth)
                if stood is not None and len(self.first) > len(stood[0]):
                    self.frontier_saved(frontier, start, depth, stood)
                if os.environ.get('BTT_TRACE_SHOTS'):
                    # For a diagnosis: of this tick's children and of those kept, how many are owed a target
                    # by a projectile, and how many have had one from it and stand away from the target.
                    held = set(chosen)
                    owed = [fine for fine, entry in fresh.items() if entry[2].get('promise')]
                    press = [fine for fine, entry in fresh.items() if entry[2].get('promise') and not entry[2]['flying']]
                    print(json.dumps({'trace': start + depth, 'children': len(fresh), 'kept': len(held), 'owed': len(owed),
                                      'owed_kept': sum(fine in held for fine in owed), 'pressed': len(press),
                                      'pressed_kept': sum(fine in held for fine in press),
                                      'stages': sorted(collections.Counter(self.stage(fresh[fine][2]['broken_targets']) for fine in held).items()),
                                      'high': [sum(entry[2]['position'][1] > float(os.environ['BTT_TRACE_SHOTS']) and self.stage(entry[2]['broken_targets']) == 1
                                                   for fine, entry in fresh.items() if not kept or fine in held) for kept in (0, 1)],
                                      'best': [min((entry[2]['position'][1] > float(os.environ['BTT_TRACE_SHOTS']), round(self.toward(self.order[1], entry[2]), 1), fine in held)
                                                   for fine, entry in fresh.items() if self.stage(entry[2]['broken_targets']) == 1 and (entry[2]['position'][1] > float(os.environ['BTT_TRACE_SHOTS'])) == side)
                                               if any(self.stage(entry[2]['broken_targets']) == 1 and (entry[2]['position'][1] > float(os.environ['BTT_TRACE_SHOTS'])) == side for entry in fresh.values()) else None
                                               for side in (True, False)]}),
                          file=sys.stderr, flush=True)
                if os.environ.get('BTT_TRACE_PLACES'):
                    self.placed(fresh, set(chosen), start + depth)
                if args.worker_gb and args.arena and len(chosen) > self.most:
                    # More states than its share of the host's memory holds (--worker-gb): the best of every group. By count and
                    # not by what is free, so that a search is the same whatever runs beside it.
                    self.log({'event': 'full', 'depth': depth, 'of': len(chosen), 'kept': self.most})
                    chosen = thinned(chosen, self.sizes, self.most)
                if self.arena is not None and tidy.room() < args.room:
                    # (Pages held only to be used again are room to give, and are given before any state is.)
                    self.arena.trim()
                if tidy.room() < args.room:
                    # A host out of memory ends every search on it. Half of each group in merit's order is a
                    # narrower search for as long as it lasts, and is said in the log.
                    chosen = chosen[::2]
                    self.log({'event': 'room', 'depth': depth, 'kept': len(chosen), 'gigabytes': round(tidy.room(), 1)})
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
                if args.vocabulary is not None and not args.frozen and depth % SAVE == 0:
                    self.vocabulary.save(args.vocabulary)      # most of a first search's work is learning it
                if len(self.leaders) > told:
                    # Whoever stops this search, or would go on from part of it, has as far as it has come.
                    told = len(self.leaders)
                    lead = tuple(pads[:start]) + tuple(self.leaders[max(self.leaders)].pads())
                    tidy.publish(args.output.with_suffix('.leader.json'), json.dumps(R.Route(self.session.origin.id, lead).to_json()))
                if depth % args.report == 0:
                    self.log({'event': 'tick', 'depth': depth, 'frontier': len(frontier), 'children': counts,
                              'expansions': self.expansions, 'rollouts': self.rollouts, 'trials': self.trials,
                              **({'steered': self.steered} if self.site is not None else {}),
                              'riders': sorted(node.rides[1] - node.state['tick'] for node in frontier if node.rides is not None),
                              'kinds': len(self.vocabulary.known),
                              'seconds': round(time.perf_counter() - started, 1),
                              'spent': [round(seconds, 1) for seconds in spent]})
        finally:
            if self.scorers is not None:
                # Before the arena is closed: its workers end when the last holder of their sockets lets go.
                self.scorers.terminate()
                self.scorers.join()
                self.scorers = None
            for node in frontier:
                if node.snapshot is not None:
                    node.snapshot.close()
        if TALLIED:
            self.log({'event': 'settled', 'rollouts': {' '.join(kind): row for kind, row in sorted(TALLIED.items())},
                      'expansions': self.expansions})
        if not followed and done is None and self.finished is None and len(self.leaders) > 1:
            # An order given up: the inputs of the first state through the last stage it reached. Each
            # break before its last is a state that went on to the next, and somewhere to begin another
            # order from that starts the same way.
            lead = tuple(pads[:start]) + tuple(self.leaders[max(self.leaders)].pads())
            args.output.with_suffix('.reached.json').write_text(json.dumps(R.Route(self.session.origin.id, lead).to_json()))
        if args.until in self.leaders:
            # A stretch measured: the inputs of the first state through it, to look at, as a route that ends there.
            lead = tuple(pads[:start]) + tuple(self.leaders[args.until].pads())
            args.output.with_suffix('.until.json').write_text(json.dumps(R.Route(self.session.origin.id, lead).to_json()))
            if args.until_more:
                # And of the first through it at each place, for whoever would go on from more than one.
                index = []
                for number, (node, end) in enumerate(sorted(self.arrivals.values(), key=lambda item: item[1]['tick'])):
                    path = args.output.with_suffix(f'.arrival-{number:02d}.json')
                    path.write_text(json.dumps(R.Route(self.session.origin.id, tuple(pads[:start]) + tuple(node.pads())).to_json()))
                    index.append({'route': path.name, 'tick': node.state['tick'], 'motion': node.state['motion_id'],
                                  'stage': self.stage(node.state['broken_targets']),
                                  'acts': end['tick'], 'place': [round(value, 1) for value in end['position']],
                                  'air': end['ground_or_air'], 'jumps': end['jumps_used']})
                args.output.with_suffix('.arrivals.json').write_text(json.dumps(index))
        if done is not None:
            node, pad = done
            return tuple(pads[:start]) + tuple(node.pads()) + (self.pads[pad],)
        if self.finished is not None:
            return tuple(pads[:start]) + tuple(self.finished.pads())
        return None


def argument_parser():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--case', type=R.start_argument, required=True, help="where runs start: a fixed start such as mario@link, or a captured origin's case.json")
    parser.add_argument('--route', type=Path, help='a completing route: its order is followed')
    parser.add_argument('--order', type=lambda text: [int(slot) for slot in text.split(',')],
                        help="every target in an order to search on the guide alone, from the origin or, with a "
                             "route, from its --from-tick: the route's order up to there and any other after")
    parser.add_argument('--floor', type=lambda text: [float(value) for value in text.split(',')], nargs='*', default=[],
                        help="floors to stand on as part of an --order, each a line's ends x0,y0,x1,y1: the first is "
                             f"slot {WAY} of the order, the next {WAY + 1}, and is down for a state that stands on it with "
                             "everything before it in the order down")
    parser.add_argument('--output', type=Path, required=True,
                        help="the route found: written when sooner than the route's, or when an order completes")
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--beam', type=int, default=1500, help='states kept per stage and tick')
    parser.add_argument('--per', type=int, default=6, help='states kept per niche')
    parser.add_argument('--each', type=int, default=0,
                        help="states of every niche kept before any niche has more: its best this many through its "
                             "next targets (0: the beam is filled by merit from each niche's best --per)")
    parser.add_argument('--soft', type=float, default=0.0,
                        help="share of the beam kept besides it, drawn from a group's other states by how near "
                             "the best of them each is through its next targets (--heat)")
    parser.add_argument('--heat', type=float, default=25.0,
                        help="ticks behind the best at which a state is e times less likely to be drawn for --soft")
    parser.add_argument('--spread', type=float, default=0.0,
                        help="units to a side of the places a niche is kept apart by: states doing the same thing "
                             "this far apart do not compete (0: a niche is what its states are doing, wherever)")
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
    parser.add_argument('--steer', action=argparse.BooleanOptionalAction, default=False,
                        help="follow a state that cannot act in the air with the stick let go and held hard and half "
                             "either way, not only let go and hard toward its target: a search of a climb took 1.7 times as long")
    parser.add_argument('--save-frontiers', type=Path,
                        help='a folder the frontier is written to as each stage is first reached, for --frontier')
    parser.add_argument('--frontier', type=Path,
                        help="begin from a frontier another search of an order wrote (--save-frontiers): stage-NN.pkl of it for an "
                             "order that agrees with that search's in its first NN targets")
    parser.add_argument('--steers', type=int, default=5, choices=(3, 5),
                        help='with --steer: the sticks followed, let go and hard either way (3) and half either way too (5)')
    parser.add_argument('--promise', action=argparse.BooleanOptionalAction, default=True,
                        help='credit a state for the targets its articles in flight will break (Beam.promise)')
    parser.add_argument('--pin', action='store_true',
                        help="a moving target's phases measured on the field of each phase's own time alone (for fine phases: window_survey --phases)")
    parser.add_argument('--launches', action=argparse.BooleanOptionalAction, default=True,
                        help='let the guide go by the launches the course was surveyed for (launch_survey.py)')
    parser.add_argument('--intercept', action='store_true',
                        help="price each target that moves by when the fighter can first meet it on its track (intercept.py), "
                             "and the legs after it on a clock, in place of its window phases and its whole track")
    parser.add_argument('--intercept-step', type=int, default=3, help='ticks between the samples of each track --intercept floods from')
    parser.add_argument('--whole', type=float, default=0.0,
                        help="share of the beam ranked by a state's ticks through every target left in the order, each met "
                             "on --intercept's clock where it will be when the one before it is down (needs --intercept, or a throw survey)")
    parser.add_argument('--joint', action='store_true',
                        help="with --intercept: a state's ticks through its target and the next (--through, --whole) may be "
                             "by one move that takes both where they pass each other (intercept.joint)")
    parser.add_argument('--whole-sided', action='store_true',
                        help="--whole and --through reckon the leg after a state's target on --intercept's clock from where the "
                             "fighter will be when it is down (the target's place moved toward the fighter, as far as it is known "
                             "to strike from)")
    parser.add_argument('--intercept-span', type=int, default=900, help='ticks from the search\'s first that --intercept samples')
    parser.add_argument('--windows', action=argparse.BooleanOptionalAction, default=True,
                        help="price a moving target by the phases of its cycle it breaks in, where surveyed (Beam.windowed)")
    parser.add_argument('--steer-late', action=argparse.BooleanOptionalAction, default=True,
                        help="with --steer: a move is steered from its second tick. On the tick it begins it is followed "
                             "let go and held toward its target only. Following what cannot act is four fifths of a "
                             "search's time, the states that begin a move are most of a tick's children, and few of them "
                             "are kept: whole passes steered so came to 702 for 702 on Yoshi's course and 714 for 717 on "
                             "Zelda's, in two thirds of the time")
    parser.add_argument('--through-depth', type=int, default=2,
                        help="targets the --through share reckons a state's ticks through: 3 prices the leg after its "
                             "next target from the side of that target the state is on")
    parser.add_argument('--through', type=float, default=0.2,
                        help="share of the beam ranked by a state's ticks to its target and on to the one after")
    parser.add_argument('--lift', action=argparse.BooleanOptionalAction, default=False,
                        help="the guide knows how high the fighter can climb from the floor it last stood on: its "
                             "jumps, then the moves that rise, jumps off walls and launches from a wall that "
                             "climb_survey measures of the engine")
    parser.add_argument('--safe', type=float, default=0.04,
                        help='share of the beam kept for states on the ground, whatever else is nearer its target')
    parser.add_argument('--hold', type=float, default=0.0,
                        help='share of the beam kept for states with an item in hand, which may then also be later than the stage after them by what it took to come by it')
    parser.add_argument('--flown', action='store_true',
                        help='a target that what is in flight will break counts as broken from the throw: a state goes on to the next, and is not ranked by how soon the break comes')
    parser.add_argument('--throw-plan', type=Path,
                        help='a plan of throw_plan.py: its throws from about where it has them, for the targets it takes by them')
    parser.add_argument('--band', type=int, default=1,
                        help="how many of the order's next targets a state may make for: 1 holds it to the order, 2 lets "
                             "any two targets next to each other fall the other way round, 3 any three in any order")
    parser.add_argument('--side', type=float, default=0.34,
                        help='share of the beam for each group of states that takes a target out of turn')
    parser.add_argument('--trials', type=int, default=1,
                        help="whether a state boards a known route only once the route's inputs are found to carry it to "
                             "the route's next break (0: wherever it stands as the route stood)")
    parser.add_argument('--passing', type=int, default=1,
                        help="whether a state may pass its stage's target by for the one after, to take both with one move or the first after")
    parser.add_argument('--pace', type=float, default=1.0, help='with --order: units a tick the guide distance is priced at')
    parser.add_argument('--patience', type=int, default=400, help='with --order: ticks a stage may take before the order is given up')
    parser.add_argument('--limit', type=int, default=2400, help='with --order: ticks searched at most')
    parser.add_argument('--deadlines', type=lambda text: [int(tick) for tick in text.split(',')], default=[],
                        help='the tick by which each stage, first to last, must have been reached, or the search stops')
    parser.add_argument('--grain', type=lambda text: [float(value) for value in text.split(',')], default=[POSITION, VELOCITY],
                        help="the fine cell's size: units of position, units a tick of velocity")
    parser.add_argument('--scorers', type=int,
                        help="processes that score a tick's children for the cut (0: none); by default 8 with an arena, "
                             "whose workers are idle while the cut is made, and none without")
    parser.add_argument('--reroot', type=int, default=32, help='ticks between replays of the frontier from the origin')
    parser.add_argument('--arena', type=int, default=0,
                        help="keep the frontier's states as images in an arena of this many workers (arena.py) and "
                             "not as a process each; needs a build with the route arena")
    parser.add_argument('--until-more', type=int, default=0,
                        help='with --until: search on this many ticks past the first state through the stage, and write the states through it that can soonest act again, each where and with what (.arrivals.json)')
    parser.add_argument('--until-grain', type=float, default=ARRIVAL,
                        help='with --until-more: how far apart, in units, two states come to be able to act must be to count as different')
    parser.add_argument('--until', type=int, help="stop once this stage is first reached: a stretch is measured, and the first state's inputs written beside --output as .until.json")
    parser.add_argument('--plan', type=Path,
                        help="a JSON {target: [x, y, whether by a shot]}: the one place each target is to be taken from, as a "
                             "sketch of the order walked it. The guide knows a target's other shot places no longer: a search "
                             "told only the order makes for whichever of a target's places is nearest, which is not the walk "
                             "the order was chosen for")
    parser.add_argument('--held-standing', action='store_true', help='price what a cast holds the fighter only at places it stands at')
    parser.add_argument('--drift', action=argparse.BooleanOptionalAction, default=False,
                        help='with --lift, price a fighter in the air with its jumps spent by where its fall can take it (geometry.Field.fallen)')
    parser.add_argument('--outcomes', action=argparse.BooleanOptionalAction, default=False,
                        help="price the leg after a state's target from where the way it is best placed to break it leaves the fighter (strike_survey's outcomes)")
    parser.add_argument('--chained', action=argparse.BooleanOptionalAction, default=False,
                        help="with --outcomes, price a state's way through the order's next targets that stand still as one "
                             "cost-to-go, each target's break places (a projectile's firing places among them) leading to the next's")
    parser.add_argument('--unheld', action='store_true', help='price a shot place by the ticks to its break alone, and not by what the cast holds the fighter')
    parser.add_argument('--plan-only', action='store_true',
                        help="with --plan: the guide knows no place of a target's but the plan's. (Tried: of five orders "
                             "searched again so, four came later, Pichu's on Samus's course by 82 ticks: the other places "
                             "are what a search falls back on.)")
    parser.add_argument('--from-tick', type=int, default=0, help="the route's tick to search from; its inputs before are kept")
    parser.add_argument('--vocabulary', type=Path, help="a file of pad choices learned for this fighter, read and written")
    parser.add_argument('--frozen', action='store_true',
                        help="the vocabulary is read and not written, and no kind it knows is tried whole again: the "
                             "search is the same search each time it is run, and may share the file with others")
    parser.add_argument('--tether', action='store_true',
                        help="with a vocabulary not yet made: Link, Young Link or Samus has the tether on Z. One already made says for itself")
    parser.add_argument('--worker-gb', type=float, default=0.0,
                        help='gigabytes of memory to each of --arena\'s workers: the search holds no more states than that comes to (0: as many as its groups take)')
    parser.add_argument('--room', type=float, default=3.0,
                        help="gigabytes the host must still have to give: under it, every other state of a cut is let go")
    parser.add_argument('--track-ticks', type=int, default=1500, help='ticks of the neutral run the guide samples')
    parser.add_argument('--tables', type=Path,
                        help="a folder the guide's tables are kept in as files, shared with every search given the same "
                             "one (geometry.keep): in this search's own memory without")
    parser.add_argument('--minutes', type=float, default=600.0)
    parser.add_argument('--report', type=int, default=20, help='ticks between progress rows')
    parser.add_argument('--seed', type=int, default=0)
    return parser


def main(argv=None):
    global POSITION, VELOCITY
    args = argument_parser().parse_args(argv)
    tidy.mortal()
    POSITION, VELOCITY = args.grain
    if args.scorers is None:
        args.scorers = 8 if args.arena else 0
    origin = R.open_start(args.case)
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
        if args.tables is not None:
            G.keep(args.tables)
            G.MAKERS = args.scorers or args.arena or G.MAKERS
        vocabulary, learned = vocabulary_of(origin, args.vocabulary, args.tether, args.seed), None
        if args.vocabulary is not None and args.vocabulary.exists():
            learned = hashlib.sha256(args.vocabulary.read_bytes()).hexdigest()
        vocabulary.frozen = args.frozen
        with S.World(session, ticks=args.track_ticks, calibrate=False) as world, \
                (A.Arena(session, args.arena, slots=SLOTS) if args.arena else contextlib.nullcontext()) as arena:
            beam = Beam(session, world, pads, args, vocabulary, log, args.order,
                        [R.load_route(path, origin).pads for path in args.ways], arena)
            log({'event': 'start', 'route': args.route and str(args.route), 'ticks': was, 'frames': frames,
                 'order': beam.order, 'breaks': beam.breaks, 'executable_sha256': session.executable_sha256, 'vocabulary_sha256': learned,
                 'args': {key: str(value) for key, value in vars(args).items()}})
            started = time.perf_counter()
            found = beam.run(args.from_tick)
        if args.vocabulary is not None and not args.frozen:
            vocabulary.save(args.vocabulary)
        ticks = was
        if found is not None and (was is None or len(found) < was):
            result = session.run(R.Route(origin.id, found), full=False)
            require(result.stop_reason == 'completed' and result.ticks == len(found), 'the route found does not replay')
            tidy.publish(args.output, json.dumps(R.Route(origin.id, found).to_json()))
            ticks, frames = len(found), result.match_frames
        log({'event': 'end', 'ticks': ticks, 'frames': frames, 'was': was, 'stages': beam.first, 'promising': round(getattr(beam, 'promising', 0.0), 1), 'settling': round(getattr(beam, 'settling', 0.0), 1),
             'expansions': beam.expansions, 'seconds': round(time.perf_counter() - started, 1)})
    rows.close()
    return ticks


if __name__ == '__main__':
    main()
