"""The simulator as something to question: a start, states, and what comes of pressing things.

    from lab import Lab

    with Lab('mario@link') as lab:
        state = lab.begin                               # the first tick that listens to the controller
        right = lab.pad(stick=(80, 0))
        ends = lab.ask(state, [[right] * 10, [lab.neutral] * 10])       # what each would come to
        print(ends.x, ends.y, ends.targets)             # columns: an entry to a move, to compute with
        kept = lab.take(ends, [ends.x.argmax()])        # states to go on from
        there = lab.reach(kept, 3)                      # ways to break target 3, soonest first
        print(there)                                    # or why there were none
        lab.save('opening', there)                      # for the next script: lab.load('opening')
        result = lab.check(there[0].pads)               # the whole route again, from nothing

A move is a list of pads, one per tick (60 a second). A state can be branched from while it
is kept, any number of times and in any order. Everything is said in stage units, x to the
right and y up, and in ticks since the start; targets are numbered 0 to 9.

What can be asked, from the engine's own answers up:

    ask, follow, take    every move from every state; and then what; keep the ones wanted
    reach                a search for anything that can be said of a state
    where                the places on the course from which a move would break a target
    place                the fighter put somewhere: "if it were here, could it...?"
    trace, flight        a route tick by tick; where a shot goes
    compare, graft       plans side by side; the rest of a route from another way into it
    trim                 the same ends, sooner
    legs, orders         what each target costs from each other, and the orders that adds up to least for
    tour                 what looks nearer on the way round the whole course
    short                whether the fighter can still land
    way, pick            what looks nearer, and which states go on: the parts of a search of one's own
    distance, way        how far things are, round the walls
    picture              the course drawn, with routes and places on it

`ask` is the foundation and the rest are conveniences over it: what they assume is in their
arguments, and a few lines of a script's own do as well. Many moves from many states in one call
is what is fast: they are dealt to one worker per fast processor, some tens of thousands a second.

Every state is the engine's own, reached by its pads alone, so `check` always agrees with
it. The exception is a state that began with `place` or `put`, which nothing in the game does:
it answers questions and is no part of a route, and `check` and `save` refuse it.

A kept state takes a megabyte or two until it is freed. `Lab(slots=...)` bounds how many
there can be; the default is what the memory now free has room for.
"""
from collections import defaultdict
from functools import cached_property
import heapq
import json
import math
import os
from pathlib import Path
import time

import numpy as np

import arena as A
from geometry import CELL
import route as R
import tidy

BUILD = Path(os.environ.get('BTT_BUILD', R.ROOT / 'build/btt/native-gate'))
ASSETS = R.ROOT / 'research/target-test/local/extracted/files'
KEPT = R.ROOT / 'build/btt'         # what is made once and read again: distances, saved states
STATES_SCHEMA = 'btt.states.v1'
STATE_BYTES = 2 << 20      # what a kept state takes, on the high side (route_arena.c)
TARGETS = 10
TRACKED = 1800             # ticks of the course's own motion that are looked at
AT = 8.0                   # units from a place that count as being there
LAST = 10                  # ticks within which a won run is over
SHOT = 50                  # ticks a projectile is followed for (reach)
MANY = 1000.0              # what a target still standing weighs against any distance (way)
DOOMED = 15.0              # units short of a floor that count as not getting there (a ledge or a wall may still do)
UNKNOWN = 200.0            # what a way the fighter is not known to be able to climb counts for beyond its length (way)
FAR_SHORT = 40.0           # and that count in full against a state (way)
FREE = np.zeros(1 << 10, bool)      # motions a fighter acts out of, as frame_beam.free
FREE[[*range(14, 35), *range(39, 43), 244, 245, 246]] = True
WAIT = 14                  # standing with nothing under way
STRIKES = range(44, 70)    # attacks, which say themselves when they can be acted out of


# What Ends has as columns of their own and a state's fields as pairs.
APART = {'x': ('position', 0), 'y': ('position', 1), 'vx': ('velocity', 0), 'vy': ('velocity', 1)}


class State:
    """A moment of a run. `lab.free` lets a kept one go; what it says of itself stays readable.

    `state['name']` is any field the engine reports (`state.fields` has them all)."""
    __slots__ = ('fields', 'parent', 'move', '_park')

    def __init__(self, fields, parent, move, park=None):
        self.fields, self.parent, self.move, self._park = fields, parent, move, park

    def __getitem__(self, name):
        if name in APART:
            field, axis = APART[name]
            return self.fields[field][axis]
        return self.fields[name]

    @property
    def tick(self):
        return self.fields['tick']

    @property
    def x(self):
        return self.fields['position'][0]

    @property
    def y(self):
        return self.fields['position'][1]

    @property
    def targets(self):
        """Targets still to break."""
        return self.fields['remaining_targets']

    @property
    def broken(self):
        """Which of the ten targets are broken, by number."""
        return {slot for slot in range(TARGETS) if self.fields['broken_targets'] >> slot & 1}

    @property
    def standing(self):
        return self.fields['ground_or_air'] == 0

    @property
    def over(self):
        """Whether the run has ended, a tick after it was `won` or because the fighter fell."""
        return self.fields['terminal']

    @property
    def won(self):
        return self.targets == 0

    @property
    def frames(self):
        """What the match timer has counted: a finished run's score, at 60 to the second."""
        return self.fields['match_frames']

    @property
    def kept(self):
        return self._park is not None and self._park.slot is not None

    @property
    def pads(self):
        """Every pad from the start of the run to here."""
        moves, state = [], self
        while state is not None:
            moves.append(state.move)
            state = state.parent
        return tuple(pad for move in reversed(moves) for pad in move)

    def __repr__(self):
        left = sorted(set(range(TARGETS)) - self.broken)
        return (f'<State tick {self.tick} at ({self.x:.1f}, {self.y:.1f}), {f"targets {left}" if left else "none"} left, '
                f'{"over" if self.over else "standing" if self.standing else "in the air"}>')


class Ends:
    """Where moves end, as columns: an entry to every move from every state asked of.

    A column is a numpy array: `x`, `y`, `vx`, `vy`, `tick`, `targets` (left), and any field the
    engine reports by its name (`names` lists them). `ok` is where the simulator got to the end of
    the move; every other column is only good there. Tests are arrays of True and False, to
    combine with & | ~. `ends[test]` is the entries of a test, `ends.state(i)` one of them as a State."""

    def __init__(self, rows, states, moves, parent=None, move=None, promised=None):
        self.rows, self.states, self.moves = rows, states, moves
        self.parent = np.repeat(np.arange(len(states)), len(moves)) if parent is None else parent     # which state
        self.move = np.tile(np.arange(len(moves)), len(states)) if move is None else move              # and which move
        # Targets (bits, as `broken_targets`) that something of the fighter's in flight will break, where `reach` found out.
        self.promised = np.zeros(len(rows), np.uint32) if promised is None else promised

    names = [name for name, _ in A.RECORD]

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, which):
        if isinstance(which, list) and not which:
            which = np.empty(0, int)
        if isinstance(which, str):
            return self.rows[which]
        which = np.atleast_1d(np.asarray(which))
        return Ends(self.rows[which], self.states, self.moves, self.parent[which], self.move[which], self.promised[which])

    def __getattr__(self, name):
        if name in Ends.names:
            return self.rows[name]
        raise AttributeError(name)

    @property
    def ok(self):
        return self.rows['status'] == 0

    @property
    def targets(self):
        return self.rows['remaining_targets']

    @property
    def over(self):
        return self.ok & (self.rows['terminal'] != 0)

    @property
    def won(self):
        return self.ok & (self.targets == 0)

    @property
    def alive(self):
        """Something can follow it."""
        return self.ok & (self.rows['terminal'] == 0)

    @property
    def standing(self):
        return self.rows['ground_or_air'] == 0

    @property
    def can_act(self):
        """Whether the fighter starts a new action if asked to, and is not held by the one it is in."""
        motion = np.minimum(self.rows['motion_id'], len(FREE) - 1)
        return (self.rows['input_disabled'] == 0) & (FREE[motion] | (motion >= STRIKES.start) & (motion < STRIKES.stop) &
                                                     (self.rows['allow_interrupt'] != 0))

    def broke(self, *targets):
        """Whether all of these targets are broken."""
        wanted = sum(1 << target for target in targets)
        return self.rows['broken_targets'] & wanted == wanted

    def near(self, x, y, within=AT):
        return np.hypot(self.rows['x'] - x, self.rows['y'] - y) <= within

    def state(self, index):
        """One entry as a State, not kept, or None where the simulator stopped."""
        row = self.rows[index]
        if row['status']:
            return None
        fields = A.state_of(row.item())
        parent = self.states[self.parent[index]]
        return State(fields, parent, tuple(self.moves[self.move[index]][:fields['tick'] - parent.tick]))


class Matters:
    """Which of some moves come to anything of their own, by what the fighter is in the middle of.

    Of the states a search keeps nine in ten cannot act, and to an air dodge thirty-six moves are two or
    three. The engine is asked all of them the first few times it is met in a moment of an action, and
    from then on one of each that never differed. Now and then it is asked all of them again, for what
    differs only sometimes (a wall, a ledge, a last jump)."""
    SURE, AGAIN = 6, 12
    SEEN = [name for name in dict(A.RECORD) if name not in ('hash', 'rng_seed', 'taps')]

    def __init__(self, moves):
        self.moves, self.all = moves, np.arange(len(moves))
        self.kinds, self.met, self.one = {}, defaultdict(int), {}

    @staticmethod
    def key(state):
        return state['motion_id'], int(state['anim_frame']) // 3, state['allow_interrupt'], min(state['jumps_used'], 2), state['ground_or_air'], state['velocity'][1] < 0

    def of(self, states):
        """The numbers of the moves to ask of each state."""
        out = []
        for state in states:
            key = self.key(state)
            self.met[key] += 1
            out.append(self.one[key] if key in self.one and self.met[key] > self.SURE and self.met[key] % self.AGAIN else self.all)
        return out

    def learn(self, states, asked, rows):
        """What came of asking: moves apart in any answer are apart from then on."""
        at = 0
        for state, which in zip(states, asked):
            if which is self.all:
                key, mine = self.key(state), rows[at:at + len(which)]
                kinds = self.kinds.get(key, np.zeros(len(which), int))
                fields = [kinds] + [np.round(mine[name].astype(float), 3) for name in self.SEEN]
                fresh = np.unique(np.stack(fields, 1), axis=0, return_inverse=True)[1].reshape(-1)
                if key not in self.kinds or fresh.max() != kinds.max():
                    self.kinds[key] = fresh
                    self.one[key] = np.sort(np.unique(fresh, return_index=True)[1])
            at += len(which)


class Reach(list):
    """The states `lab.reach` came to, kept, soonest first; none if it did not. Printed, it says how it went.

    `why` is that in words, `nearest` the state that came nearest, `front` the states it was at when it
    stopped (neither kept: `lab.again` keeps them, to go on from), `asked` the moves tried and `seconds`
    the time it took."""
    why, nearest, front, asked, seconds = '', None, (), 0, 0.0

    def __repr__(self):
        lines = [f'{self.why} ({self.asked:,} moves, {self.seconds:.1f} s)']
        lines += [f'  {state}' for state in self[:6]] + ([f'  and {len(self) - 6} more'] if len(self) > 6 else [])
        if not self and self.nearest is not None:
            lines.append(f'  nearest: {self.nearest}, moving ({self.nearest["velocity"][0]:.1f}, {self.nearest["velocity"][1]:.1f}), '
                         f'{self.nearest["jumps_used"]} jumps used')
        return '\n'.join(lines)


def varied(rng, pads):
    """Some inputs with one thing about them different: ticks dropped, repeated, changed or moved."""
    rest = list(pads)
    span = rng.randint(1, min(6, len(rest)))
    at = rng.randrange(len(rest) - span + 1)
    kind = rng.random()
    if kind < 0.55:
        del rest[at:at + span]
    elif kind < 0.7:
        rest[at:at] = [rest[at]] * rng.randint(1, 3)
    elif kind < 0.85:
        rest[at:at + span] = [rng.choice(pads)] * span
    else:
        # Something done a little sooner: ticks taken out here and put back later.
        later = rng.randint(at + span, min(len(rest), at + span + 40))
        rest = rest[:at] + rest[at + span:later] + [rest[min(later, len(rest) - 1)]] * span + rest[later:]
    return rest


def placed(pads):
    return any(isinstance(pad, R.Place) for pad in pads)


class Lab:
    def __init__(self, start, build=None, assets=ASSETS, workers=None, slots=None):
        self.start = R.open_start(start)
        self.build = Path(build or BUILD).resolve()
        executable = self.build / 'scene-start-probe'
        if not executable.is_file():
            raise FileNotFoundError(f'no simulator at {executable}: run `btt setup`, or name a build')
        self.workers, self._slots = workers or tidy.cores(), slots
        self.session = R.RouteSession(executable, assets, self.start)
        self.neutral, self.moves = self.start.neutral(), 0
        self._matters = {}         # {moves: {ticks cut off them: Matters}}, learned by every reach for the next

    # Opened when first branched from: a strategy that only has routes checked needs no workers, nor
    # the memory they would share.
    @cached_property
    def slots(self):
        return self._slots or max(64, min(8192, int(tidy.available() * 0.6) // STATE_BYTES))

    @cached_property
    def _arena(self):
        return A.Arena(self.session, self.workers, slots=self.slots)

    # ------------------------------------------------------------------
    # Where to ask from

    @cached_property
    def root(self):
        """The start itself, tick 0. It is always kept."""
        park = self._arena.keep()
        return State(park.state, None, (), park)

    @cached_property
    def begin(self):
        """The last moment before the controller is listened to: the next pad is the first that acts.

        The match timer starts some forty ticks after, so what is done in between is free. Always kept."""
        ends = self.ask(self.root, [[self.neutral] * ticks for ticks in range(1, 200)])
        return self.keep(self.root, [[self.neutral] * (int(ends.tick[ends.input_disabled == 0][0]) - 1)])[0]

    def pad(self, buttons=(), stick=(0, 0), cstick=(0, 0), triggers=(0, 0)):
        """One tick of the controller: `lab.pad(('A',), stick=(80, 0))`. Buttons are A B X Y Z L R;
        sticks go to 80 either way, triggers from 0 to 140. The game ignores the C-stick unless
        the start lets it through (`:cstick`)."""
        return self.start.pad(buttons, stick, cstick, triggers)

    def put(self, x, y, facing=1, pad=None, drift=0.0, rising=0.0):
        """A pad that first puts the fighter in the air at a place, its jumps as after leaving the ground:
        the beginning of a move that asks "from there, what would...?". `drift` and `rising` are its speed,
        in parts of its fastest drift and of its jump."""
        return R.Place(self.start, x, y, facing, pad or self.neutral, drift, rising)

    def place(self, x, y, facing=1, drift=0.0, rising=0.0, after=None, stand=False):
        """A kept state with the fighter put at a place. `after` is the state it is taken from (what is broken,
        where moving things are), else soon after the start. With `stand`, once it has landed on what is under it.
        A place inside solid ground is refused; `put`, being a pad, cannot tell, and what it answers from there means nothing."""
        after = after or self.root
        ways = self._ways
        if ways.grid(int(ways.sample(max(after.tick, 130)))).cells(x, y)[()] < 0:
            raise ValueError(f'({x}, {y}) is inside the ground or off the course')
        wait = max(0, 130 - after.tick) if after is self.root else 0
        first = [self.neutral] * wait + [self.put(x, y, facing, None, drift, rising)]
        if not stand:
            return self.keep(after, [first])[0]
        falls = self.ask(after, [first + [self.neutral] * ticks for ticks in range(1, 120)])
        down = falls.alive & falls.standing & (falls.motion_id == WAIT)
        if not down.any():
            raise ValueError(f'nothing under ({x}, {y}) to stand on')
        return self.take(falls, [int(down.argmax())])[0]

    def beside(self, x, y, tick=130):
        """A place, or for one in the ground, as some targets are, the nearest open one a target there is struck from."""
        grid = self._ways.grid(int(self._ways.sample(tick)))
        if grid.cells(x, y)[()] >= 0:
            return x, y
        return min((grid.centre(cell) for cell in grid.struck([(x, y)])), key=lambda place: math.dist(place, (x, y)), default=(x, y))

    def flight(self, state, pads):
        """What the fighter's own projectiles and items do while `pads` are played from a state:
        [{'tick', 'kind', 'x', 'y', 'vx', 'vy', 'strikes'}], an entry to each tick each is there. Where a shot
        goes, and where it is stopped. What does not strike is in hand or spent (Fox's gun, beside his laser)."""
        out = []
        with R.RouteServer(self.session) as server, server.keep(state.pads) as walker:
            for pad in pads:
                if walker.step((pad,), binary=True)['terminal']:
                    break
                out += [{'tick': walker.tick, 'kind': kind, 'x': x, 'y': y, 'vx': vx, 'vy': vy, 'strikes': hits > 0}
                        for kind, _, x, y, vx, vy, _, own, *_, hits in walker.items() if own]
        return out

    def play(self, pads):
        """The state a route's pads come to, kept."""
        return self.keep(self.root, [tuple(pads)])[0]

    def trace(self, pads):
        """The state after each of a route's pads, none of them kept. `lab.play(trace[t].pads)` is one to go on from."""
        states, before = [], None
        with R.RouteServer(self.session) as server, server.keep(()) as walker:
            for pad in pads:
                before = State(walker.step((pad,), binary=True), before, (pad,))
                states.append(before)
                if before.over:
                    break
        return states

    # ------------------------------------------------------------------
    # Asking

    def ask(self, states, moves, matters=None):
        """What every one of `moves` would come to from every one of `states`: Ends, the moves of the first
        state and then of the next. Nothing is kept: `take` keeps the ones worth it.

        With `matters` (a `Matters` of these moves, kept from one ask to the next) a state is asked only
        those that come to something of their own from the like of it: a fifth of them, mostly."""
        states = [states] if isinstance(states, State) else list(states)
        moves = [tuple(move) for move in moves]
        self._kept(states)
        if not states or not moves:
            return Ends(np.empty(0, A.RECORD), states, moves)
        if matters is not None:
            asked = matters.of(states)
            some = {id(which): [moves[index] for index in which.tolist()] for which in asked}
            replies = self._arena.run([(b'B', state._park.slot, some[id(which)]) for state, which in zip(states, asked)], records=True)
            rows = np.frombuffer(b''.join(data for data, _ in replies), A.RECORD)
            self.moves += len(rows)
            if (rows['status'] == 2).any():
                raise ValueError('one of the states is over: nothing follows it')
            matters.learn(states, asked, rows)
            return Ends(rows, states, moves, np.repeat(np.arange(len(states)), [len(which) for which in asked]), np.concatenate(asked))
        replies = self._arena.run([(b'B', state._park.slot, moves) for state in states], records=True)
        self.moves += len(states) * len(moves)
        rows = np.frombuffer(b''.join(data for data, _ in replies), A.RECORD)
        if (rows['status'] == 2).any():
            over = states[int((rows['status'] == 2).argmax()) // len(moves)]
            raise ValueError(f'{over} is over: nothing follows it')
        return Ends(rows, states, moves)

    def ask_each(self, asks):
        """What some states' own moves would come to, `asks` being [(state, moves)]: Ends, as `ask` gives for moves
        that are the same for all."""
        asks = [(state, [tuple(move) for move in moves]) for state, moves in asks]
        states = [state for state, _ in asks]
        self._kept(states)
        replies = self._arena.run([(b'B', state._park.slot, moves) for state, moves in asks if moves], records=True)
        rows = np.frombuffer(b''.join(data for data, _ in replies), A.RECORD)
        self.moves += len(rows)
        if (rows['status'] == 2).any():
            raise ValueError('one of the states is over: nothing follows it')
        moves = [move for _, some in asks for move in some]
        return Ends(rows, states, moves, np.repeat(np.arange(len(states)), [len(some) for _, some in asks]), np.arange(len(moves)))

    def follow(self, ends, pads):
        """The same entries, each gone on with by the same `pads`: "and then what?", of moves already asked
        about and with nothing kept. What a shot breaks, whether a jump lands, is seen some ticks on."""
        pads, by = tuple(pads), defaultdict(list)
        for index, parent in enumerate(ends.parent.tolist()):
            by[parent].append(index)
        longer, moves = {}, ends.move.tolist()
        for move in set(moves):
            longer[move] = tuple(ends.moves[move]) + pads
        self._kept(ends.states[parent] for parent in by)
        replies = self._arena.run([(b'B', ends.states[parent]._park.slot, [longer[moves[index]] for index in indexes])
                                   for parent, indexes in by.items()], records=True)
        self.moves += len(ends)
        rows = np.empty(len(ends), A.RECORD)
        for indexes, (data, _) in zip(by.values(), replies):
            rows[indexes] = np.frombuffer(data, A.RECORD)
        return Ends(rows, ends.states, [longer.get(move, ()) for move in range(len(ends.moves))], ends.parent, ends.move)

    def take(self, ends, which=None):
        """Keep entries of an `ask`, by number or test (all of them by default): a list of States. The states
        they were asked of must still be kept."""
        if which is not None:
            ends = ends[which]
        self._kept({id(state): state for state in (ends.states[i] for i in np.unique(ends.parent))}.values())
        self._room(len(ends))
        by, out = defaultdict(list), [None] * len(ends)
        for index, parent in enumerate(ends.parent.tolist()):
            by[parent].append(index)
        moves = ends.move.tolist()
        replies = self._arena.run([(b'K', ends.states[parent]._park.slot, [ends.moves[moves[i]] for i in indexes])
                                   for parent, indexes in by.items()])
        self.moves += len(ends)
        for (parent, indexes), kept in zip(by.items(), replies):
            for index, (_, park) in zip(indexes, kept):
                before = ends.states[parent]
                out[index] = park and State(park.state, before, ends.moves[moves[index]][:park.tick - before.tick], park)
        return out

    def _kept(self, states):
        for state in states:
            if not state.kept:
                raise ValueError(f'{state} is not kept: only a kept state can be branched from (lab.play(state.pads) keeps it)')

    def _room(self, wanted):
        free = len(self._arena._free)
        if wanted > free:
            raise MemoryError(f'{wanted} more states asked for and room for {free} of {self.slots}: free some, or give Lab more slots')

    # The same for moves that differ from state to state, answered one State at a time.
    def look_all(self, asks):
        """`asks` is [(state, moves), ...]. For each, a list with the State every move ends in,
        not kept, or None where the simulator stopped (something it does not model was reached)."""
        return self._run(b'B', asks)

    def keep_all(self, asks):
        """As `look_all`, each state kept: it can be branched from until it is freed."""
        asks = [(state, list(moves)) for state, moves in asks]
        self._room(sum(len(moves) for _, moves in asks))
        return self._run(b'K', asks)

    def look(self, state, moves):
        return self.look_all([(state, moves)])[0]

    def keep(self, state, moves):
        return self.keep_all([(state, moves)])[0]

    def _run(self, op, asks):
        asks = [(state, [tuple(move) for move in moves]) for state, moves in asks]
        self._kept(state for state, _ in asks)
        out = []
        for (state, moves), replies in zip(asks, self._arena.run([(op, state._park.slot, moves) for state, moves in asks])):
            self.moves += len(moves)
            ends = []
            for move, (status, end) in zip(moves, replies):
                if status == 1:
                    ends.append(None)
                elif status == 2:
                    raise ValueError(f'{state} is over: nothing follows it')
                elif op == b'K':
                    ends.append(State(end.state, state, move[:end.tick - state.tick], end))
                else:
                    ends.append(State(end, state, move[:end['tick'] - state.tick]))
            out.append(ends)
        return out

    def free(self, *states):
        for state in states:
            if state is not None and state.kept and state not in (self.root, vars(self).get('begin')):
                state._park.close()

    # ------------------------------------------------------------------
    # Searching for a state

    def presses(self, hold=4):
        """A plain set of moves to search with, each `hold` ticks: the stick every way, and tilted to turn or
        walk; jumps held and tapped, attacks, specials and air dodges. A button is pressed once and let go, or the next press
        of it would not count. It is a set to begin from: what it lacks (a smash's stick, a tether, a
        steered special's angles, a one-tick wait) no search with it will find."""
        way = {'n': (0, 0), 'r': (80, 0), 'l': (-80, 0), 'u': (0, 80), 'd': (0, -80),
               'tr': (40, 0), 'tl': (-40, 0), 'ur': (56, 56), 'ul': (-56, 56), 'dr': (56, -56), 'dl': (-56, -56)}
        moves = [[self.pad(stick=stick)] * hold for stick in way.values()]
        moves += [[self.pad(('X',), way[name])] * hold for name in ('n', 'r', 'l', 'ur', 'ul')]
        moves += [[self.pad((button,), way[name])] + [self.pad(stick=way[name])] * (hold - 1)
                  for button, names in (('X', 'nrl'), ('A', 'nrlud'), ('B', 'nrlud')) for name in names]
        moves += [[self.pad(('L',), way[name], triggers=(140, 0))] + [self.neutral] * (hold - 1)
                  for name in ('n', 'r', 'l', 'ur', 'ul', 'dr', 'dl')]
        return moves

    def sticks(self, count=16, buttons=()):
        """Pads with the stick held all the way out, each of `count` ways round from the right."""
        turn = 2 * math.pi / count
        return [self.pad(buttons, (round(80 * math.cos(way * turn)), round(80 * math.sin(way * turn)))) for way in range(count)]

    def timings(self, *parts, most=20000, seed=0):
        """The moves that are some known motion at every timing: a list for `ask`. A part is (pad, ticks), where
        either may be one or several to choose from; there are all the ways to choose, or `most` of them at random.

            run, up, b = lab.pad(stick=(80, 0)), lab.pad(('X',)), lab.pad(('B',), (0, 80))
            lab.timings((run, range(2, 30)), (up, 1), (run, range(1, 20)), (b, 1), (lab.neutral, 40))     # when to
            lab.timings((b, 1), (lab.neutral, range(0, 40, 4)), (lab.sticks(32), 60))                    # a special steered

        For what turns on a tick, where a search in steps of several is always beside it."""
        import itertools
        import random
        choices = [([pads] if isinstance(pads, R.Pad) else list(pads), [ticks] if isinstance(ticks, int) else list(ticks)) for pads, ticks in parts]
        every = [[(pad, count) for pad in pads for count in counts] for pads, counts in choices]
        if math.prod(map(len, every)) <= most:
            chosen = itertools.product(*every)
        else:
            rng = random.Random(seed)
            chosen = {tuple(rng.randrange(len(part)) for part in every) for _ in range(most)}
            chosen = ([part[at] for part, at in zip(every, one)] for one in sorted(chosen))
        moves = (tuple(pad for pad, count in one for _ in range(count)) for one in chosen)
        return [move for move in dict.fromkeys(moves) if move]

    def reach(self, starts, goal=None, *, done=None, toward=None, moves=None, width=200, ticks=300, spare=12, ends=24, alike=None, seconds=None, patience=None):
        """Search from kept states for ones that are wanted: a Reach of them, kept, soonest first.

        `goal` is a target's number, a place (x, y), or a list of these to be come to in any order.
        What is wanted and what looks nearer to it can each be said in full instead, as functions
        of Ends: `done` a test, and `toward` a measure, the less the better (default: `lab.way(goal)`).

            lab.reach(s, 9)                                             # break 9
            lab.reach(s, 9, done=lambda e: e.broke(9) & e.standing)     # and end on the ground
            lab.reach(s, (-78, -88))                                    # be there
            lab.reach(s, done=lambda e: e.x > 60, toward=lambda e: -e.x)

        A state that `toward` gives inf is let go.

        Every state kept tries every one of `moves` (default: `lab.presses()`); of those of a tick, the
        best `width` go on (`lab.pick`), states alike counting once (`alike`: a function of Ends giving columns that tell them apart). It
        goes on `spare` ticks past the first that will do, and returns up to `ends` that differ in where
        they are and how they move: which is best depends on what comes next. For a `goal` with targets left
        after it, the first that will do is one that can still land (`lab.short`); with a `done`, whatever that says. Wider finds sooner ways and
        takes longer in proportion; moves of fewer ticks, the same.

        A target that a projectile on its way will break counts as broken to `lab.way` (`e.promised`), found
        by following each shot as it is fired. After `seconds` it gives the ends it has, and where it was in
        `front`; after `patience` ticks in which nothing came nearer, the same. With moves all of one length, starts at different ticks fall into step: the first of a late
        one is cut short. Moves of different lengths hold states at every tick, a search step to each, and
        several widths of them at once:
        short of room (`Lab(slots=...)`) fewer go on, and `why` says so."""
        began, asked = time.monotonic(), self.moves
        starts = [starts] if isinstance(starts, State) else list(starts)
        if not starts:
            # So that legs in a row need no asking after each.
            out = Reach()
            out.why = 'no states to start from: what was before this came to nothing'
            return out
        if all(state.over for state in starts):
            raise ValueError(f'{starts[0]} is over: nothing follows it')
        starts = [state for state in starts if not state.over]
        goals = [goal] if isinstance(goal, (int, np.integer, tuple)) else list(goal or ())
        if done is None:
            if not goals:
                raise ValueError('say what is wanted: a goal, or done=')
            done = lambda e: np.logical_and.reduce([e.broke(g) if isinstance(g, (int, np.integer)) else e.near(*g) for g in goals])
            doomed = lambda e: (e.targets > 0) & (self.short(e) > DOOMED)
        else:
            doomed = lambda e: np.zeros(len(e), bool)
        toward, moves = toward or (self.way(*goals, each=len(goals) > 1) if goals else lambda e: np.zeros(len(e))), moves or self.presses()
        alike = alike or self.alike
        moves = [tuple(move) for move in moves]
        hold = len(moves[0]) if len({len(move) for move in moves}) == 1 else None
        first, found, out = min(state.tick for state in starts), [], Reach()
        waiting, given, best, died = defaultdict(list), {id(state) for state in starts}, math.inf, 0
        for state in starts:
            waiting[state.tick].append(((-math.inf,), 0, state, (0, 0)))
        soonest, last, late, narrowed, came = None, None, False, False, first
        ours = sum(1 << goal for goal in goals if isinstance(goal, (int, np.integer)))

        def promise(e, shots):
            had = np.array(shots, np.int64)[e.parent]       # each state's projectiles in flight, the targets they will break
            e.promised[:] = np.where(e.flying > 0, had[:, 1], 0)
            fired = np.flatnonzero(e.alive & (e.flying > had[:, 0]))
            if len(fired):
                after = self.follow(e[fired], (self.neutral,) * SHOT)
                e.promised[fired] |= np.where(after.ok, after.broken_targets, 0).astype(np.uint32)
            e.promised[:] &= ~e.broken_targets
        while waiting:
            tick = min(waiting)
            late = seconds is not None and time.monotonic() - began > seconds
            stuck = patience is not None and tick > came + patience and not found
            if tick >= first + ticks or late or stuck or soonest is not None and tick > soonest + spare:
                break
            here, last = waiting.pop(tick), tick
            # (A start has no cost of its own, and goes before all that have.)
            rows = max(len(cost) for cost, *_ in here)
            chosen = set(self._cut(np.array([cost if len(cost) == rows else (-math.inf,) * rows for cost, *_ in here]).T, np.array([kind for _, kind, *_ in here]), width).tolist())
            front, shots = zip(*((state, shot) for index, (_, _, state, shot) in enumerate(here) if index in chosen))
            self.free(*(state for index, (_, _, state, _) in enumerate(here) if index not in chosen and id(state) not in given))
            off = (tick - first) % hold if hold else 0
            if off not in self._matters.setdefault(tuple(moves), {}):
                self._matters[tuple(moves)][off] = Matters([move[:hold - off] for move in moves] if off else moves)
            matters = self._matters[tuple(moves)][off]
            e = self.ask(front, matters.moves, matters)
            promise(e, shots)
            wanted = e.ok & (e.alive | e.won) & (np.asarray(done(e), bool) | e.won)
            if wanted.any():
                hits = np.flatnonzero(wanted)
                lost = np.asarray(doomed(e[hits]), bool)
                order = np.lexsort((e.tick[hits], lost))
                hits, lost = hits[order], lost[order]
                for at in self._apart(self._ends_apart(e[hits]))[:4 * ends].tolist():
                    found.append((bool(lost[at]), e.state(hits[at])))
                if not lost[0]:
                    soonest = min(soonest or math.inf, int(e.tick[hits[0]]))
            on = np.flatnonzero(e.alive & ~wanted)
            died += int((e.over & ~e.won).sum())
            if len(on):
                first_cost = np.atleast_2d(np.asarray(toward(e[on]), float))[0]
                on = on[np.argsort(first_cost, kind='stable')][:np.isfinite(first_cost).sum()]
            if len(on):
                on = on[self._apart((e.tick[on], *(column[on] for column in alike(e))))]
                cost = np.atleast_2d(np.asarray(toward(e[on]), float))
                # With one more of its goals broken a state is nearer, whatever the measure makes of the way on.
                near = cost[0] - 1e6 * np.bitwise_count(e.broken_targets[on] & ours)
                if near.min() < best:
                    best, came, out.nearest = float(near.min()), tick, e.state(int(on[near.argmin()]))
                kinds = e.broken_targets.astype(np.int64) << 10 | e.promised
                for ending in np.unique(e.tick[on]):
                    these = np.flatnonzero(e.tick[on] == ending)
                    # Room is left for the ends to be kept and for other ticks' states.
                    room = min(width, max(1, (len(self._arena._free) - ends) // 2))
                    narrowed |= room < min(width, len(these))
                    these = these[self._cut(cost[:, these], kinds[on[these]], room)]
                    for state, price, will in zip(self.take(e, on[these]), cost[:, these].T.tolist(), e.promised[on[these]].tolist()):
                        if state is not None:
                            waiting[int(ending)].append((price, state['broken_targets'] << 10 | will, state, (state['flying'], will)))
            self.free(*(state for state in front if id(state) not in given))
        out.front = [state for here in waiting.values() for _, _, state, _ in sorted(here, key=lambda one: tuple(one[0]))]
        self.free(*(state for state in out.front if id(state) not in given))
        # Those that cannot land are given where there is room, or nothing else.
        found.sort(key=lambda one: (one[0], one[1].tick))
        hopeless = bool(found) and found[0][0]
        seen, turns, dealt = set(), defaultdict(int), []
        for lost, state in found:
            kind = tuple(int(column) for column in self._ends_apart(state))
            if kind not in seen:
                seen.add(kind)
                # By turns among those with different jumps left: the soonest have mostly spent theirs.
                having = state['jumps_used'], state.standing
                dealt.append((lost, turns[having], state.tick, len(dealt), state))
                turns[having] += 1
        best_ends = [state for *_, state in sorted(dealt, key=lambda one: one[:4])[:ends]]
        best_ends.sort(key=lambda state: state.tick)
        if best_ends:
            # A won run is played to its end, a tick or so on, where its time stands.
            out.extend(self.keep(self.root, [state.pads + ((self.neutral,) * LAST if state.won else ()) for state in best_ends]))
            out.why = f'there at tick {out[0].tick}, {out[0].tick - first} on' + (', but none looks able to land again' if hopeless else '')
        elif late:
            out.why = f'not there in {seconds} seconds, at tick {last}'
        elif waiting:
            out.why = f'not there within {last - first if stuck else ticks} ticks'
        else:
            out.why = f'not there: nothing was left to go on from after tick {last}, {died:,} ways having ended in a fall'
        if not out and last is not None and last - came > 30:
            out.why += f'; nothing came nearer after tick {came}'
        if not out and out.nearest is not None and ours & (ours - 1):
            when = {goal: tick for goal, tick in self.breaks(out.nearest).items() if goal in goals}
            out.why += f'; the nearest broke {", ".join(f"{goal} at {tick}" for goal, tick in when.items()) or "none of them"}'
        if narrowed:
            out.why += f'; there was not room for {width} states a tick'
        out.asked, out.seconds = self.moves - asked, time.monotonic() - began
        return out

    def trim(self, ends, base, done=None, rounds=15, tries=60, seed=0, seconds=None):
        """The same ends come to sooner: a Reach, those of `ends` (States that began at `base`, or each at one of
        several) with their inputs since then tidied, a few at a time dropped, repeated or changed for as long as it helps.

        A search in steps of four ticks is late by some at every turn, and this is most of what it is late by. An end must
        still have broken what it had, with no more jumps used, and stand at that height if it stood; `done` (as `reach`
        takes) can ask for more. Only the stretch is played, so it costs a tenth of what trimming a whole route does; it stops after `seconds`."""
        import random
        rng, began, asked = random.Random(seed), time.monotonic(), self.moves
        ends = [ends] if isinstance(ends, State) else list(ends)
        if not ends:
            return Reach()
        bases = [base] if isinstance(base, State) else list(base)
        begun, whole = [one.pads for one in bases], [end.pads for end in ends]
        from_ = [next((at for at, pads in enumerate(begun) if way[:len(pads)] == pads), None) for way in whole]
        if None in from_:
            raise ValueError(f'{ends[from_.index(None)]} did not begin at {"that state" if len(bases) == 1 else "any of those states"}')
        now = [way[len(begun[at]):] for way, at in zip(whole, from_)]
        here = [one if one.kept else self.again([one])[0] for one in bases]
        heights = np.array([end.y for end in ends])
        for _ in range(rounds):
            if seconds is not None and time.monotonic() - began > seconds:
                break
            moves = [tuple(move) for pads in now for move in [pads[:-1], pads[:-2]] + [varied(rng, pads) for _ in range(tries - 2)]]
            moves = [move or (self.neutral,) for move in moves]
            whose = np.arange(len(moves)) // tries
            e = self.ask_each([(here[from_[index]], moves[index * tries:(index + 1) * tries]) for index in range(len(ends))])
            like = np.array([[end['broken_targets'], end['jumps_used'], end['ground_or_air']] for end in ends])[whose]
            good = e.ok & (e.alive | e.won) & (e.broken_targets & like[:, 0] == like[:, 0]) & (e.jumps_used <= like[:, 1]) & (e['ground_or_air'] <= like[:, 2])
            good &= (like[:, 2] == 1) | (np.abs(e.y - heights[whose]) < 12)
            if done is not None:
                good &= np.asarray(done(e), bool)
            for index in range(len(ends)):
                mine = np.flatnonzero(good & (whose == index))
                if len(mine):
                    # One no later is somewhere else to look from.
                    best = mine[np.argmin(e.tick[mine])]
                    at = here[from_[index]].tick
                    if e.tick[best] <= at + len(now[index]):
                        now[index] = moves[best][:e.tick[best] - at]
        self.free(*(one for one, was in zip(here, bases) if one is not was))
        out = Reach(sorted(self.again([State(end.fields, bases[at], pads) for end, at, pads in zip(ends, from_, now)]), key=lambda state: state.tick))
        out.asked, out.seconds = self.moves - asked, time.monotonic() - began
        if out:
            out.why = f'there at tick {out[0].tick}, {min(end.tick for end in ends) - out[0].tick} sooner'
        return out

    def evolve(self, state, moves, score, keep=60, tries=3000, seconds=10, seed=0):
        """Whole motions from a state, bettered by small changes for as long as `seconds`: a Reach of what the best came to,
        the best first.

        `moves` are some to begin with (`timings`, or the pads of a way already found) and `score` a function of
        Ends, the less the better and inf where it will not do. A smooth score is worth the thought: how far off it is
        for those that miss, and the tick for those that do not, `np.where(e.broke(0), e.tick, 1000 + distance)`.

        For what `reach` steps over: a run and a jump and an aerial that turn on a tick each, all of them together."""
        import random
        rng, began, asked = random.Random(seed), time.monotonic(), self.moves
        pool, asking = [], [tuple(move) for move in moves]
        while True:
            e = self.ask(state, asking)
            cost = np.where(e.ok, np.asarray(score(e), float), np.inf)
            best = np.argsort(cost, kind='stable')
            best = best[np.isfinite(cost[best])]
            # Those alike come of one idea, and would soon be all there is.
            some = best[self._apart([column[best] for column in (np.round(e.x), np.round(e.y), np.round(2 * e.vx), np.round(2 * e.vy), e.tick)])]
            pool = sorted(pool + [(float(cost[index]), asking[index]) for index in some[:keep].tolist()], key=lambda one: one[0])[:keep]
            if not pool or time.monotonic() - began > seconds:
                break
            asking = []
            while len(asking) < tries:
                move = pool[int(len(pool) * rng.random() ** 2)][1]
                for _ in range(rng.choice([1, 1, 2, 3])):
                    move = tuple(varied(rng, move)) or move
                asking.append(move)
        out = Reach(end for end in self.keep(state, [move for _, move in pool[:24]]) if end is not None) if pool else Reach()
        out.why = f'the best scores {pool[0][0]:.1f}' if pool else 'none of these scores at all'
        out.asked, out.seconds = self.moves - asked, time.monotonic() - began
        return out

    def again(self, states):
        """States that were let go, kept once more: played from the start, a few hundred in a second."""
        return [state for state in self.keep(self.root, [state.pads for state in states]) if state is not None]

    def compare(self, starts, plans, told=None, **settings):
        """Each of some plans carried out: [(plan, Reach)], the soonest first and those that broke down last.

        A plan is a list of legs, each what `reach` takes for a goal, or a dict of its arguments; every leg
        goes on from all the ends of the one before. `settings` are for the legs that do not say. What plans
        have in common at their beginning is searched once. `told(legs, reach)` is called as each leg is done,
        to print it or to save its ends: a script that is stopped has then lost nothing.

            for plan, ends in lab.compare(lab.begin, itertools.permutations([3, 7, 8]), width=60, told=print):
                print(plan, ends.why)

        Narrow, it tells orders apart and not what each is worth at its best: a plan a little behind may be
        ahead when searched wide. A Reach that broke down has `why` it did, and at which leg."""
        done, out = {(): starts}, []
        for plan in plans:
            legs, ends = list(plan), Reach()
            for count, leg in enumerate(legs, 1):
                key = repr(legs[:count])
                if key not in done:
                    before = done[repr(legs[:count - 1]) if count > 1 else ()]
                    done[key] = self.reach(before, **{**settings, **(leg if isinstance(leg, dict) else {'goal': leg})})
                    if told:
                        told(legs[:count], done[key])
                ends = done[key]
                if not ends:
                    ends.why = f'leg {count} of {len(legs)}: ' + ends.why.removeprefix(f'leg {count} of {len(legs)}: ')
                    break
            out.append((plan, ends))
        # What broke down is told by how far it got.
        out.sort(key=lambda one: (0, one[1][0].tick) if one[1] else (1, one[1].nearest.targets if one[1].nearest else TARGETS))
        last = {id(ends) for _, ends in out}
        self.free(*(state for ends in done.values() if isinstance(ends, Reach) and id(ends) not in last for state in ends))
        return out

    def soonest(self, starts, goals=None, width=150, ticks=360, moves=None, land=True):
        """{target: ticks} to each of `goals` (default: all still standing) from the first of some states, each by
        itself and with nothing asked of what follows: one search for all of them, its width shared. One it did not
        come to is not in the answer. What a leg takes when it is a leg of a route is mostly more."""
        starts = [starts] if isinstance(starts, State) else list(starts)
        goals = [goal for goal in (range(TARGETS) if goals is None else goals) if goal not in starts[0].broken]
        moves = [tuple(move) for move in moves or self.presses()]
        matters, first, found = self.matters(moves), min(state.tick for state in starts), {}
        measures, front = {goal: self.way(goal, land=land) for goal in goals}, starts
        while front and front[0].tick < first + ticks and measures:
            e = self.ask(front, moves, matters)
            for goal in list(measures):
                there = e.ok & e.broke(goal)
                if there.any():
                    found[goal] = int(e.tick[there].min()) - first
                    del measures[goal]
            if not measures:
                break
            # The first row is for the half that goes by one measure: whichever goal is nearest.
            def ways(ends):
                rows = np.stack([measure(ends) for measure in measures.values()])
                return np.vstack([rows.min(0), rows])
            following = self.take(e, self.pick(e, ways, width))
            self.free(*(state for state in front if state not in starts))
            front = [state for state in following if state is not None]
        self.free(*(state for state in front if state not in starts))
        return found

    def legs(self, width=150, ticks=360, told=None, measure=True):
        """What it takes from each target to each other: {None: {target: ticks}, 0: {...}, ...}, None the start.

        From where a target is, the fighter is put in the air at rest with its air jump, facing either way, soon after the
        start: a leg as a rough price, on a course that moves rougher still. It is measured once for a start and kept; without `measure`, None where it has not been."""
        name = f'legs-8-{self.start.id}-{self.session.executable_sha256[:12]}-{width}-{ticks}.json'
        path = KEPT / 'ways' / name
        if path.exists():
            value = json.loads(path.read_text())
        elif not measure:
            return None
        else:
            def row(starts, goals):
                found = self.soonest(starts, goals, width, ticks)
                # One that none came to is asked by itself before it is called far, and may be broken in a dive.
                for goal in goals:
                    if goal not in found:
                        found.update(self.soonest(starts, [goal], width // 2, ticks, land=False))
                return found
            value = {'null': row(self.begin, range(TARGETS))}
            for target, (x, y) in self.target_positions(130).items():
                starts = [self.place(*self.beside(x, y), facing) for facing in (1, -1)]
                value[str(target)] = row(starts, [goal for goal in range(TARGETS) if goal != target])
                self.free(*starts)
                if told:
                    told(target, value[str(target)])
            tidy.publish(path, json.dumps(value) + '\n')
        return {None if key == 'null' else int(key): {int(goal): took for goal, took in row.items()} for key, row in value.items()}

    @staticmethod
    def _rest(price, allowed=None):
        """[targets gone, the one it is at] = the least that `price` ([from][to]) adds up to for the rest. `allowed(place,
        target)` is whether a target may be the one gone to so many places into the order."""
        whole = (1 << TARGETS) - 1
        rest = np.zeros((1 << TARGETS, TARGETS))
        for gone in range(whole - 1, 0, -1):
            onward = [slot for slot in range(TARGETS) if not gone >> slot & 1 and (allowed is None or allowed(gone.bit_count(), slot))]
            rest[gone] = (price[:, onward] + [rest[gone | 1 << slot, slot] for slot in onward]).min(1) if onward else np.inf
        return rest

    def orders(self, count=10, legs=None, first=(), last=(), missing=400):
        """The orders of the targets that `legs` adds up to least for: [(ticks, order)]. `first` and `last` are targets it
        must begin and end with, in order. A leg not known costs `missing`. They are for `compare` and `tour`, which play them."""
        legs, first, last = legs or self.legs(), list(first), list(last)
        def allowed(place, target):
            if place < len(first):
                return target == first[place]
            if place >= TARGETS - len(last):
                return target == last[place - TARGETS + len(last)]
            return target not in first and target not in last
        price = np.array([[legs.get(a, {}).get(b, missing) for b in range(TARGETS)] for a in [*range(TARGETS), None]], float)
        rest = self._rest(price[:TARGETS], allowed)
        # The rest being known to the tick, whole orders come off the heap best first and no other is looked at for long.
        heap, out = [(0.0, 0.0, 0, ())], []
        while heap and len(out) < count:
            total, so_far, gone, order = heapq.heappop(heap)
            if len(order) == TARGETS:
                out.append((int(total), order))
                continue
            for target in range(TARGETS):
                if not gone >> target & 1 and allowed(len(order), target):
                    ticks = so_far + price[order[-1] if order else TARGETS, target]
                    beyond = ticks + rest[gone | 1 << target, target]
                    if beyond < math.inf:
                        heapq.heappush(heap, (beyond, ticks, gone | 1 << target, (*order, target)))
        return out

    def tour(self, order=None, legs=None, spots=None, each=False, land=True, missing=400, strict=False):
        """A measure of all that is left of the course, a function of Ends, in ticks: the way to some target and then
        the least that `legs` adds up to for the rest from there, for whichever target comes out least.

        Where `way` goes for what is near, this goes for what is on the way round, so that one search can
        be of the whole course. Held to an `order` of the ten it is at its best: of one way round, at one width and in
        one time, `reach(lab.begin, range(10), toward=lab.tour(order), width=200, ticks=900)` came in at tick 688, where
        a reach to each target in turn came in at 929 and a tour of any order at 866.

        `spots` are as for `way`. Give those of the targets that are to be shot: a search told of every shot there is
        (`lab.spots()`) crowds where they are from and comes in later. With `strict` a state that broke a target out of
        its turn is let go, where otherwise what breaks on the way is so much the better.

        With `each`, a row more to every target as the next. Change `legs` to have your own say in it: a leg priced
        high is not taken, and a copy with a few entries made better known is worth the making."""
        legs = legs or self.legs()
        if order is not None:
            order = list(order)
            # Only onward: to the next, or to one after it where those between are broken.
            legs = {a: {b: legs.get(a, {}).get(b, missing) for b in order[(order.index(a) + 1 if a is not None else 0):]} for a in [None, *order]}
            missing = 5 * MANY
        turns = {sum(1 << goal for goal in order[:gone]) for gone in range(TARGETS + 1)} if strict and order is not None else None
        spots = {goal: tuple(tuple(place[:2]) for place in places) for goal, places in (spots or {}).items() if places}
        whole = (1 << TARGETS) - 1
        price = np.array([[legs.get(a, {}).get(b, missing) for b in range(TARGETS)] for a in range(TARGETS)], float)
        rest = self._rest(price)
        # What a unit of way is in ticks, by the legs themselves.
        places, pairs = self.target_positions(130), [(a, b) for a in legs if a is not None for b in legs[a]]
        ways = np.array([float(self.distance(b, *places[a], 130)) for a, b in pairs])
        took = np.array([legs[a][b] for a, b in pairs], float)
        known = np.isfinite(ways) & (ways > 30) & (took < missing)
        rate = float(np.median(took[known] / ways[known])) if known.any() else 0.7
        def measure(e):
            left, gone = self.climb(e), (e.broken_targets | e.promised).astype(int) & whole
            rows = np.full((TARGETS, len(e)), np.inf)
            for goal in range(TARGETS):
                still = np.flatnonzero(gone >> goal & 1 == 0)
                if len(still):
                    some = e[still]
                    far = self._far(goal, some, left[still])
                    if goal in spots:
                        far = np.minimum(far, self._far(spots[goal], some, left[still]))
                    rows[goal, still] = np.where(np.isfinite(far), far, MANY) * rate + rest[gone[still] | 1 << goal, goal]
            cost = np.where(gone == whole, 0.0, rows.min(0))
            lost = MANY * np.minimum(self.short(e) / FAR_SHORT, 1.0) * (e.targets > 1) if land else 0.0
            if turns is not None:
                lost = lost + np.where(np.isin(e.broken_targets, list(turns)), 0.0, np.inf)
            return np.vstack([cost + lost, rows + lost]) if each else cost + lost
        measure.rate = rate
        return measure

    def matters(self, moves):
        """What `ask` takes to leave out moves that come to nothing of their own, learned over a Lab's life."""
        return self._matters.setdefault(tuple(moves), {}).setdefault(0, Matters(moves))

    def graft(self, states, route, offsets=range(-12, 13)):
        """The rest of a route played from each of `states`, which come to some part of it by another way: a
        Reach, those with the fewest targets left first and the soonest of them, all that get as far as the best.

        A state goes on with the route's pads from where the route, with as many targets left, was nearest to it
        in place and speed, and from `offsets` ticks to either side: a tick or two is often what the other way
        in was out by. Only those go on that break the route's next target about when it would."""
        states = [state for state in ([states] if isinstance(states, State) else states) if not state.over]
        pads = route.pads if isinstance(route, State) else tuple(route)
        trace, asks = self.trace(pads), []
        ticks = [one.tick for one, before in zip(trace[1:], trace) if one.targets < before.targets]
        for state in states:
            like = [one for one in trace if one.targets == state.targets]
            if not like:
                continue
            at = min(like, key=lambda one: math.hypot(one.x - state.x, one.y - state.y) +
                     4 * math.dist(one['velocity'], state['velocity'])).tick
            rests = [pads[at + offset:] for offset in offsets if 0 <= at + offset < len(pads)]
            following = next((tick for tick in ticks if tick > like[-1].tick), None)
            if rests and following is not None:
                ahead = self.look(state, [rest[:following - at + 30] for rest in rests])
                rests = [rest for rest, end in zip(rests, ahead) if end is not None and end.targets < state.targets]
            if rests:
                asks.append((state, rests))
        ends = [end for answers in self.look_all(asks) for end in answers if end is not None and (end.won or not end.over)]
        out = Reach()
        if not ends:
            out.why = 'the rest of the route came to nothing from any of them'
            return out
        fewest = min(end.targets for end in ends)
        best = sorted((end for end in ends if end.targets == fewest), key=lambda end: (max(self.breaks(end).values(), default=0) if fewest else end.tick))[:24]
        out.extend(self.again(best))
        out.why = f'{fewest} left at tick {out[0].tick}'
        return out

    def along(self, states, route, tries=100, width=40, offsets=range(-6, 7), slack=0, seed=0, seconds=None):
        """The rest of a route played from each of `states` with its inputs changed a little as it goes, so that what
        does not quite fit is made to: a Reach of runs that are over, the soonest first.

        It goes from one of the route's targets to the next. To each, the inputs of that stretch are tried as they are and with
        `tries` small changes (`varied`), and of those that broke it `width` go on, half of them the soonest and half the least
        changed, for haste at one target is often a miss at the next; those more than `slack` ticks behind the route do not. `graft` is the same with nothing changed, and all but free."""
        import random
        rng, began, asked = random.Random(seed), time.monotonic(), self.moves
        states = [state for state in ([states] if isinstance(states, State) else states) if not state.over]
        pads = route.pads if isinstance(route, State) else tuple(route)
        trace, out = self.trace(pads), Reach()
        ticks = [one.tick for one, before in zip(trace[1:], trace) if one.targets < before.targets]
        # (Where it is in the route's inputs, a state, changes made so far): from about where the route was most like it.
        front = []
        for state in states:
            like = [one for one in trace if one['broken_targets'] == state['broken_targets']]
            if like:
                at = min(like, key=lambda one: math.hypot(one.x - state.x, one.y - state.y) + 4 * math.dist(one['velocity'], state['velocity'])).tick
                front += [(at + offset, state, 0) for offset in offsets if 0 <= at + offset < len(pads) and state.tick - at - offset <= slack]
        given, made = {id(state) for state in states}, []
        while front:
            asks, whose = [], []
            for at, state, changes in front:
                # A few ticks past the break: what the route does next has begun, and a change there is tried as well.
                to = next((tick + 3 for tick in ticks if tick > at and trace[tick - 1].targets < state.targets), None)
                to = len(pads) if to is None or to >= ticks[-1] else to
                part = pads[at:to] + ((self.neutral,) * LAST if to == len(pads) else ())
                share = max(4, tries * width // len(front))
                asks.append((state, [part] + [varied(rng, part) for _ in range(share)]))
                whose += [(to, state, changes)] + [(to, state, changes + 1)] * share
            e = self.ask_each(asks)
            had, changed = np.array([state.targets for _, state, _ in whose]), np.array([changes for *_, changes in whose])
            behind = e.tick - np.array([to for to, *_ in whose])
            last = np.array([to == len(pads) for to, *_ in whose])
            good = np.flatnonzero(e.ok & (e.won | ~last & e.alive & (e.targets < had) & (behind <= slack)))
            if len(good):
                good = good[np.lexsort((changed[good], np.where(e.won, e.tick - len(pads), behind)[good]))]
                good = good[self._apart([column[good] for column in (np.round(e.x / 2), np.round(e.y / 2), np.round(e.vy * 2), e.jumps_used, e.tick)])]
                same = np.argsort(changed[good], kind='stable')[:width - width // 2]
                good = good[np.unique(np.concatenate([np.arange(min(width // 2, len(good))), same]))]
            ends = self.take(e, good) if len(good) else []
            self.free(*(state for state in made if state.kept))
            front, made = [], []
            for index, state in zip(good, ends):
                if state is None:
                    continue
                if state.won:
                    out.append(state)
                else:
                    front.append((whose[index][0], state, whose[index][2]))
                    made.append(state)
            if seconds is not None and time.monotonic() - began > seconds:
                break
        self.free(*(state for state in made if id(state) not in given))
        out.sort(key=lambda state: state.tick)
        self.free(*out[24:])
        del out[24:]
        out.asked, out.seconds = self.moves - asked, time.monotonic() - began
        out.why = f'over at tick {out[0].tick}' if out else 'the rest of the route could not be made to fit'
        return out

    def join(self, states, route, ahead=1, width=300, ticks=100, within=6.0, holds=(1, 2, 4), seconds=20):
        """From each of `states`, which are sooner than a route or somewhere else than it, a way into the route itself: a
        Reach of States that have gone on to the route's end, the soonest first.

        `graft` plays the rest of a route from where a state is, and what is sooner mostly comes in a little too fast or
        too low for it. This searches for some moment of the route to come to, in place, speed, footing and jumps, while
        still `ahead` ticks of it, and plays the rest from there (`along`). `within` is how near, in units (a unit a tick of
        speed being four), is worth the try; `holds` the ticks to a move, each a search of its own."""
        began, asked = time.monotonic(), self.moves
        states = [state for state in ([states] if isinstance(states, State) else states) if not state.over]
        out = Reach()
        if not states:
            out.why = 'no states to start from'
            return out
        pads = route.pads if isinstance(route, State) else tuple(route)
        end = min(state.tick for state in states) + ticks
        rows = [one for one in self.trace(pads) if not one.over and one.tick > min(state.tick for state in states)]
        if not rows:
            out.why = 'the route is over before any of them'
            return out
        table = np.array([(one.tick, one['broken_targets'], one.x, one.y, *one['velocity'], one['jumps_used'], one['ground_or_air']) for one in rows], float)
        nearest = [math.inf]

        def apart(e):
            """How far each is from the nearest of what the route is at some later tick."""
            far = np.full(len(e), np.inf)
            for broken in np.unique(e.broken_targets):
                these, there = np.flatnonzero(e.broken_targets == broken), table[table[:, 1] == broken]
                if not len(there):
                    continue
                some = e[these]
                cost = (np.hypot(some.x[:, None] - there[:, 2], some.y[:, None] - there[:, 3])
                        + 4 * np.hypot(some.vx[:, None] - there[:, 4], some.vy[:, None] - there[:, 5])
                        + 12 * np.maximum(0, some.jumps_used[:, None].astype(int) - there[:, 6]) + 12 * (some.ground_or_air[:, None] != there[:, 7]))
                cost[some.tick[:, None].astype(int) + ahead > there[:, 0]] = np.inf
                far[these] = cost.min(1)
            if len(far):
                nearest[0] = min(nearest[0], float(far.min()))
            return far
        wins = list(self.along(states, pads, slack=-ahead))
        for hold in holds:
            left = seconds - (time.monotonic() - began)
            if left < 1:
                break
            met = self.reach(states, done=lambda e: apart(e) < within, toward=apart, moves=self.presses(hold), width=width,
                             ticks=end - min(state.tick for state in states), spare=12, ends=64, seconds=left / (len(holds) - holds.index(hold)))
            wins += self.along(met, pads, offsets=range(-3, 4), slack=1 - ahead)
            self.free(*met)
        wins.sort(key=lambda state: state.tick)
        out.extend(wins[:24])
        self.free(*wins[24:])
        out.asked, out.seconds = self.moves - asked, time.monotonic() - began
        out.why = f'joined, over at tick {out[0].tick}' if out else f'not joined: the nearest it came was {nearest[0]:.1f} off the route while {ahead} ahead of it'
        return out

    def breaks(self, pads):
        """{target: the tick it breaks on}, in the order they do."""
        out, before = {}, set()
        for state in self.trace(pads.pads if isinstance(pads, State) else pads):
            out.update(dict.fromkeys(sorted(state.broken - before), state.tick))
            before = state.broken
        return out

    @staticmethod
    def _ends_apart(e):
        vy = e['velocity'][1] if isinstance(e, State) else e.vy
        return tuple(np.round(v) for v in (e.x / 8, e.y / 8, vy / 1.5)) + (e['jumps_used'], e['ground_or_air'], e['broken_targets'])

    @staticmethod
    def _apart(columns):
        """The first entry of each kind, in the order they come."""
        key = np.zeros(len(columns[0]), np.uint64)
        for column in columns:
            key = (key ^ np.asarray(column).astype(np.int64).astype(np.uint64)) * np.uint64(0x9E3779B97F4A7C15)
            key ^= key >> np.uint64(29)
        return np.sort(np.unique(key, return_index=True)[1])

    @staticmethod
    def alike(e):
        """Columns that are the same for states that are much the same."""
        return (e.broken_targets, np.round(e.x / 4), np.round(e.y / 4), np.round(e.vx), np.round(e.vy), e.jumps_used, e.motion_id, e.flying, e.facing)

    def pick(self, ends, measure, width, alike=None):
        """The entries to go on from, by number: the living, one of any that are alike, and of those the best `width`.

        The better half go by the measure alone. The rest are dealt in turn to the best of each set of
        targets broken, or a beam is soon all of one opinion. A measure that gives rows (`lab.way(..., each=True)`)
        goes by the first, and the best by each of the others have their turn as well."""
        on = np.flatnonzero(ends.alive)
        if not len(on):
            return on
        cost = np.atleast_2d(np.asarray(measure(ends[on]), float))
        order = np.argsort(cost[0], kind='stable')
        order = order[self._apart([column[on[order]] for column in (alike or self.alike)(ends)])]
        kinds = ends.broken_targets[on].astype(np.int64) << 10 | ends.promised[on]
        return on[order[self._cut(cost[:, order], kinds[order], width)]]

    @staticmethod
    def _cut(costs, kind, width):
        """The best `width`: half by the first cost, the rest dealt in turn to each kind's best by each."""
        costs = np.atleast_2d(costs)
        cost = costs[0]
        order = np.argsort(cost, kind='stable')
        if len(order) <= width:
            return order
        turn = np.full(len(order), len(order))
        for row in costs[1:] if len(costs) > 1 else costs:
            by = np.lexsort((row, kind))
            fresh = np.flatnonzero(np.diff(kind[by], prepend=kind[by[0]] - 1))
            place = np.arange(len(by)) - np.repeat(fresh, np.diff(fresh, append=len(by)))
            turn[by] = np.minimum(turn[by], np.where(np.isfinite(row[by]), place, len(by)))
        half = order[:width // 2]
        rest = order[width // 2:]
        return np.concatenate([half, rest[np.lexsort((cost[rest], turn[rest]))][:width - len(half)]])

    def where(self, target, move, step=8.0, facing=(1, -1), after=None, follow=60, drift=0.0, rising=0.0):
        """The places on the course from which `move` (a list of pads) would break a target, soonest first:
        [(x, y, facing, ticks from the press to the break)]. A place is where the fighter is as it presses; it
        falls on through the move, so a shot leaves from lower. The fighter is put in the air at each open place
        `step` apart, still or with a speed (`drift`, forward, and `rising`, as `put`), and what breaks only at
        another speed is not in the answer. The `follow` ticks after the move are waited out, for a projectile.
        `after` is a state to ask at, for what moves and what is already broken."""
        base = self._then(after)
        found = list(self._sweep(base, [target], move, step, facing, follow, drift, rising))
        cuts = range(1, len(move) + follow + 1)
        e = self.ask(base, [pads[:cut] for _, pads, _ in found for cut in cuts])
        took = e.broke(target).reshape(len(found), -1).argmax(1) + 1 if found else []
        self.free(base)
        return sorted(((*place, int(ticks)) for (place, _, _), ticks in zip(found, took)), key=lambda entry: entry[3])

    def hits(self, moves=None, targets=None, step=8.0, facing=(1, -1), after=None, follow=30, drift=0.0, rising=0.0):
        """What each of `moves` (default: every attack and special of `presses`) breaks, and from where: {the targets
        it breaks, as a tuple: [(x, y, facing, which move)]}, the move by its place in the list. As `where` in all else,
        which asks one move of one target and says how soon.

        For a target no way is found to, or two that one move might break; a rising or falling fighter's moves
        reach otherwise than a still one's, so ask at a speed as well (`rising=-2`)."""
        moves = self.attacks() if moves is None else moves
        base, out = self._then(after), defaultdict(list)
        wanted = [target for target in (range(TARGETS) if targets is None else targets) if target not in base.broken]
        for index, move in enumerate(moves):
            for place, _, broken in self._sweep(base, wanted, move, step, facing, follow, drift, rising):
                out[tuple(target for target in range(TARGETS) if broken >> target & 1)].append((*place, index))
        self.free(base)
        return dict(sorted(out.items()))

    def attacks(self, hold=4):
        """The moves of `presses` that press A or B: a list."""
        both = R.RECORD.unpack(self.pad(('A', 'B')).record)[0] & ~R.RECORD.unpack(self.neutral.record)[0]
        return [move for move in self.presses(hold) if R.RECORD.unpack(move[0].record)[0] & both]

    def spots(self):
        """{target: places} from which the fighter's plain special breaks it from far off, for `way` and `tour`; none for
        a fighter that has no such shot. Measured once for a start and kept. A target behind another is not in it."""
        path = KEPT / 'ways' / f'spots-2-{self.start.id}-{self.session.executable_sha256[:12]}.json'
        if not path.exists():
            found, at, press = {}, self.target_positions(130), self.pad(('B',))
            shoots = self.ask(self.begin, [[press] + [self.neutral] * wait for wait in range(60)]).flying.any()
            for targets, places in (self.hits([[press]], follow=60) if shoots else {}).items():
                for target in targets:
                    found.setdefault(target, []).extend((x, y) for x, y, *_ in places)
            found = {target: sorted(set(places)) for target, places in found.items() if max(math.dist(place, at[target]) for place in places) > 40}
            tidy.publish(path, json.dumps(found) + '\n')
        return {int(target): [tuple(place) for place in places] for target, places in json.loads(path.read_text()).items()}

    def _then(self, after):
        after = after or self.root
        return self.keep(after, [[self.neutral] * max(0, 130 - after.tick)])[0]

    def _sweep(self, base, wanted, move, step, facing, follow, drift, rising):
        """((x, y, facing), pads, targets broken) of each place that `move` breaks one of `wanted` from."""
        grid, wants = self._ways.grid(int(self._ways.sample(base.tick))), sum(1 << target for target in wanted)
        # (Rows twice as close as columns: what a flat shot hits it hits from a narrow band of heights, a long way along.)
        i, j = np.meshgrid(np.arange(grid.width * CELL // step, dtype=int), np.arange(2 * grid.height * CELL // step, dtype=int))
        i, j = i.ravel(), j.ravel()
        # Somewhere the fighter could be: joined to where it starts.
        x, y = grid.x0 + 2 + i * step, grid.y0 + 2 + j * step / 2
        open_ = (grid.cells(x, y, lifts=1) >= 0) & np.isfinite(self.distance((self.root.x, self.root.y + 6), x, y, base.tick))
        cells = set(zip(i[open_].tolist(), j[open_].tolist()))
        whole = tuple(move) + (self.neutral,) * follow
        # A third of them first, then those about any that did: the places that do lie together. Along
        # diagonals, for a flat shot's lie in one row.
        asking = {(i, j) for i, j in cells if not (i + j) % 3}
        asked = set()
        while asking:
            order = sorted(asking)
            fresh = [(float(grid.x0 + 2 + i * step), float(grid.y0 + 2 + j * step / 2), side) for i, j in order for side in facing]
            tried = [(self.put(x, y, side, whole[0], drift * side, rising), *whole[1:]) for x, y, side in fresh]
            e = self.ask(base, tried)
            broken = e.broken_targets.astype(int) & ~base['broken_targets']
            did = np.flatnonzero(e.ok & (broken & wants > 0)).tolist()
            for index in did:
                yield fresh[index], tried[index], int(broken[index])
            asked |= asking
            asking = {(order[index // len(facing)][0] + di, order[index // len(facing)][1] + dj)
                      for index in did for di in (-1, 0, 1) for dj in (-1, 0, 1)} & cells - asked

    # ------------------------------------------------------------------
    # The course

    @cached_property
    def _ways(self):
        from ways import Ways
        return Ways(self.session, KEPT / 'ways', TRACKED)

    def distance(self, goal, x, y, tick=0):
        """How far places are from a target (its number), a place (x, y) or the nearest of some places, round
        the walls: an array, inf where there is no way. A guide: it knows nothing of what the fighter can climb."""
        return self._ways.distance(goal, x, y, tick)

    def way(self, *goals, spots=None, then=None, land=True, each=False):
        """The measure `reach` goes by for goals in any order, a function of Ends: how many are left before
        all else, then the way to the nearest and a part of the mean way to the rest. When none is left,
        it is the way to `then` (a target or a place: back on a platform, on toward what comes next), and
        without one, being high with jumps to spare, for a `done` that asks for more than the goals.

        A state too far from any floor to come down on one (`short`) counts as worse than one with a target
        more to break, unless it has broken all but the last of the course's; `land=False` leaves that out.
        With `each` there is a row more to every goal, the way to it alone, and a search shares its width among
        them (`pick`): the nearest is not always the one to go for.

        `spots` is {target: places}, where else than beside it a target is known to be broken from: what
        `where` found of a projectile. `toward=lab.way(9, spots={9: lab.where(9, [lab.pad(('B',))])})`."""
        spots = {goal: tuple(tuple(place[:2]) for place in places) for goal, places in (spots or {}).items() if places}
        def measure(e):
            left = np.zeros((len(goals), len(e)))
            left_to_climb = self.climb(e)
            for row, goal in enumerate(goals):
                target = isinstance(goal, (int, np.integer))
                far = self._far(goal, e, left_to_climb)
                if goal in spots:
                    far = np.minimum(far, self._far(spots[goal], e, left_to_climb))
                # Where the grid knows no way, as the crow flies and behind every place it knows one from.
                there = self._where(goal, e.tick) if target else goal
                far = np.minimum(np.where(np.isfinite(far), far, MANY / 2 + 0.5 * np.hypot(e.x - there[0], e.y - there[1])), MANY - 1)
                if not target:
                    # The grid's cells are coarser than being there is.
                    far = np.maximum(far, np.hypot(e.x - goal[0], e.y - goal[1]))
                there = (e.broken_targets | e.promised) >> goal & 1 if target else e.near(*goal)
                left[row] = np.where(there, math.inf, far)
            to_go = np.isfinite(left)
            some = to_go.any(0)
            nearest = np.where(some, left.min(0), 0.0)
            rest = (np.where(to_go, left, 0.0).sum(0) - nearest) / np.maximum(1, to_go.sum(0) - 1)
            after = 10.0 * e.jumps_used - 0.3 * e.y if then is None else np.minimum(self._far(then, e, left_to_climb), MANY - 1)
            cost = np.where(some, to_go.sum(0) * MANY + nearest + 0.3 * rest, after)
            lost = 1.5 * MANY * np.minimum(self.short(e) / FAR_SHORT, 1.0) * (e.targets > 1) if land else 0.0
            return np.vstack([cost + lost, left + lost]) if each else cost + lost
        return measure

    @cached_property
    def _landing(self):
        from landing import Landing
        return Landing(self, KEPT / 'ways')

    @staticmethod
    def acts(state):
        """`Ends.can_act` of one state's fields."""
        motion = state['motion_id']
        return not state['input_disabled'] and (motion < len(FREE) and bool(FREE[motion]) or motion in STRIKES and bool(state['allow_interrupt']))

    def short(self, states):
        """How far short of any floor each of `states` (Ends, or States) would come down, whatever it does: 0
        where it can land. From what the fighter's jumps and specials do in the open, measured once, and
        where the floors will be; walls and ledges are not in it. `reach(s, done=lambda e: e.standing)` tries it."""
        if isinstance(states, State):
            states = [states]
        if isinstance(states, Ends):
            e, acts = states, states.can_act
        else:
            rows = np.empty(len(states), A.RECORD)
            for name in ('motion_id', 'anim_frame', 'jumps_used', 'tick', 'ground_or_air'):
                rows[name] = [state[name] for state in states]
            for name, field, axis in (('x', 'position', 0), ('y', 'position', 1), ('vy', 'velocity', 1)):
                rows[name] = [state[field][axis] for state in states]
            e, acts = Ends(rows, [], [], [], []), np.array([self.acts(state) for state in states], bool)
        return self._landing.short(e.x, e.y, e.vy, e.motion_id, e.anim_frame, e.jumps_used, acts, e.standing, e.tick)

    def climb(self, e):
        """How far above where it is the fighter can still get (jumps off walls and ledges not counted), for each entry of Ends: all of it from a floor, and in
        the air what its jumps left and its up special give."""
        return self._landing.climb(e.vy, e.motion_id, e.anim_frame, e.jumps_used, e.standing)

    def _far(self, goal, e, left):
        """The way to a goal that the fighter could climb, or where none is known the plain one and more."""
        plain, climbing = self.distance(goal, e.x, e.y, e.tick), self._ways.climb(goal, e.x, e.y, left, self._landing.whole)
        return np.where(np.isfinite(climbing), np.maximum(plain, climbing), plain + UNKNOWN)

    def target_positions(self, tick):
        """{number: (x, y)} of the targets on a tick, broken ones too: some courses move theirs."""
        track = self._ways.track
        return {slot: tuple(place) for slot, place in enumerate(track[min(max(tick, 1), len(track)) - 1].tolist())}

    def _where(self, target, ticks):
        track = self._ways.track
        return track[np.clip(ticks, 1, len(track)) - 1, target].T

    @cached_property
    def names(self):
        """{motion_id: the action's name}, as the decompiled game has them."""
        import see
        return see.actions(self)

    @property
    def moving_targets(self):
        return set(self._ways.moving)

    def distances(self, state):
        """{number: distance} to each target still standing, round the walls and not through them.
        None for one the grid knows no way to."""
        far = {slot: float(self.distance(slot, state.x, state.y, state.tick)) for slot in range(TARGETS) if slot not in state.broken}
        return {slot: None if math.isinf(value) else value for slot, value in far.items()}

    def lines(self, at=130):
        """The course's lines at a tick with nothing pressed, or as a state's run has them:
        [(x0, y0, x1, y1, kind, passable, there)], kind 1 a floor, 2 a ceiling, 4 and 8 walls."""
        pads = at.pads if isinstance(at, State) else (self.neutral,) * at
        with R.RouteServer(self.session) as server, server.keep(pads) as here:
            return here.geometry()

    def picture(self, path, at=130, routes=(), places=(), grid=50):
        """The course drawn to a PNG file: lines, numbered targets, coordinates every `grid` units; the way
        each of `routes` (pads, or a State's) went, in a colour each with a dot every ten ticks; and a mark
        at each of `places` (x, y, ...), as `where` gives them."""
        import see
        ways = [[(state.x, state.y) for state in self.trace(route.pads if isinstance(route, State) else route)] for route in routes]
        tick = at.tick if isinstance(at, State) else at
        see.draw(path, self.lines(at), self.target_positions(tick), (self.root.x, self.root.y), ways, places, grid,
                 at.broken if isinstance(at, State) else ())
        return Path(path)

    # ------------------------------------------------------------------
    # Keeping what was found

    def _file(self, name):
        name = Path(name)
        return name if name.suffix or name.is_absolute() else KEPT / 'states' / self.start.id / f'{name}.json'

    def save(self, name, states):
        """States under a name (or in a file, if it is a path), for another script or `btt show`: {file}."""
        states = [states] if isinstance(states, State) else list(states)
        if any(placed(state.pads) for state in states):
            raise ValueError('a state that began with the fighter put somewhere is no part of a route')
        path = self._file(name)
        tidy.publish(path, json.dumps({'schema': STATES_SCHEMA, 'start': self.start.id, 'states': [
            {'tick': state.tick, 'x': state.x, 'y': state.y, 'broken': sorted(state.broken), 'pads': [pad.record.hex() for pad in state.pads]}
            for state in states]}) + '\n')
        return path

    def load(self, name):
        """The states saved under a name, or the end of a route file, kept."""
        value = json.loads(self._file(name).read_text())
        if value.get('schema') == STATES_SCHEMA:
            if value['start'] != self.start.id:
                raise ValueError(f'{name} is of {value["start"]}, not {self.start.id}')
            return self.keep(self.root, [[R.Pad.from_hex(text) for text in state['pads']] for state in value['states']])
        return [self.play(R.Route.from_json(value.get('route', value)).pads)]

    def write(self, path, pads):
        """A route file (btt.route.v1), as every tool here reads them."""
        pads = pads.pads if isinstance(pads, State) else tuple(pads)
        if placed(pads):
            raise ValueError('a route cannot put the fighter somewhere')
        tidy.publish(path, json.dumps(R.Route(self.start.id, self.whole(pads)).to_json()) + '\n')
        return Path(path)

    def whole(self, pads):
        """The pads of a way that breaks the last target, to the tick its time stands on and no further, which
        is a route's end to every tool; those of any other way as they are."""
        end = self.look(self.root, [tuple(pads) + (self.neutral,) * LAST])[0]
        return tuple(pads) if end is None or not end.won else end.pads[:end.tick]

    def slack(self, route, most=2, width=300, holds=(3, 4), seconds=6, told=None):
        """Where a route could be sooner: [(ticks sooner, targets, from tick, to tick, Reach)], the most first. Every stretch
        of one to `most` of its targets is searched afresh from where the route enters it, for `seconds` at each length of
        move, and set beside what the route takes; `told(row)` is called as each is done, with None and no ends for one that did not get there.

        What is found is trimmed, and is not made to fit what follows: it may leave the fighter badly off, or wait there for
        something that moves. The ends are kept, for `join` or for a look at how it was done."""
        pads = route.pads if isinstance(route, State) else tuple(route)
        breaks, out = self.breaks(pads), []
        order, ticks = list(breaks), [self.begin.tick, *breaks.values()]
        for count in range(1, most + 1):
            for at in range(len(order) - count + 1):
                goals, first, last = order[at:at + count], max(ticks[at], self.begin.tick), ticks[at + count]
                base, found = self.play(pads[:first]), []
                for hold in holds if last > first else ():
                    then = order[at + count] if at + count < len(order) else None
                    ends = self.reach(base, goals, toward=self.way(*goals, then=then, each=count > 1), moves=self.presses(hold),
                                      width=width, ticks=last - first + 12, seconds=seconds)
                    if ends:
                        found += self.trim(ends[:12], base, seconds=seconds / 3)
                    self.free(*ends)
                self.free(base)
                if not found:
                    if told:
                        told((None, goals, first, last, Reach()))
                    continue
                ends = Reach(sorted(found, key=lambda state: state.tick))
                # A won run is played on to where its time stands.
                soonest = max(self.breaks(ends[0]).values())
                ends.why = f'there at tick {soonest}, {last - soonest} sooner than the route'
                out.append((last - soonest, goals, first, last, ends))
                if told:
                    told(out[-1])
        return sorted(out, key=lambda row: -row[0])

    def splice(self, *routes, most=400):
        """The soonest way to be had of several routes by going on from some tick of one as another does: its pads,
        or the soonest of them as it was. For what two searches found in different stretches of a route.

        The `most` likeliest joins are tried, those where the two are nearest in place and speed with the same
        targets broken and something to be gained, and then joins to what came of that."""
        routes = [route.pads if isinstance(route, State) else tuple(route) for route in routes]
        traces = [self.trace(route) for route in routes]
        won = [at for at, trace in enumerate(traces) if trace[-1].won]
        if not won:
            raise ValueError('none of these breaks all ten targets')
        at = min(won, key=lambda one: traces[one][-1].tick)
        best, best_trace, better = routes[at], traces[at], True
        def columns(trace):
            return np.array([(one.tick, one['broken_targets'], one.x, one.y, *(4 * v for v in one['velocity']), 8 * one['jumps_used'], 8 * one['ground_or_air'])
                             for one in trace if one.tick >= self.begin.tick and not one.over], float)
        while better:
            joins = []
            for front in range(len(routes) + 1):
                for rear in [*won, len(routes)]:
                    if front == rear:
                        continue
                    a, b = (columns(best_trace if one == len(routes) else traces[one]) for one in (front, rear))
                    ends = (best_trace if rear == len(routes) else traces[rear])[-1].tick
                    # What the join comes to if it holds: a's ticks and then b's.
                    total = a[:, None, 0] + ends - b[None, :, 0]
                    apart = np.where((a[:, None, 1] == b[None, :, 1]) & (total < best_trace[-1].tick), np.abs(a[:, None, 2:] - b[None, :, 2:]).sum(2), np.inf)
                    for i, j in zip(*np.unravel_index(np.argsort(apart, axis=None)[:most], apart.shape)):
                        if np.isfinite(apart[i, j]):
                            joins.append((float(apart[i, j]), front, rear, int(a[i, 0]), int(b[j, 0])))
            named = [*routes, best]
            tried = [named[front][:i] + named[rear][j:] + (self.neutral,) * 8 for _, front, rear, i, j in sorted(joins)[:most]]
            ends = [end for end in self.look(self.root, tried) if end is not None and end.won] if tried else []
            soonest = min(ends, key=lambda end: end.tick, default=None)
            better = soonest is not None and soonest.tick < best_trace[-1].tick
            if better:
                best = soonest.pads[:soonest.tick]
                best_trace = self.trace(best)
        return best

    def check(self, pads):
        """A route run whole in a process of its own: route.RouteResult. A claim is what this says."""
        if placed(pads):
            raise ValueError('a route cannot put the fighter somewhere')
        return self.session.run(R.Route(self.start.id, tuple(pads)), full=False)

    def close(self):
        if '_arena' in vars(self):
            self._arena.close()
        self.session.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
