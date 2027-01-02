"""The simulator as something to search with: a start, states, and what comes of pressing things.

    from lab import Lab

    with Lab('mario@link') as lab:
        state = lab.root                                # standing at the start, tick 0
        right = lab.pad(stick=(80, 0))
        seen = lab.look(state, [[right] * 10, [lab.neutral] * 10])      # what each would come to
        kept = lab.keep(state, [[right] * 10])[0]       # a state to go on from
        print(kept.tick, kept.x, kept.y, kept.targets)
        lab.free(kept)
        result = lab.check(kept.pads)                   # the whole route again, from nothing

A move is a list of pads, one per tick (60 a second). `look` runs moves from a state and
says how each ends; `keep` also holds on to where it ends. Both take the state back
afterwards, so a state can be branched from any number of times and in any order. Moves
are dealt to one worker per fast processor, so ask for many at once: `look_all` and
`keep_all` take moves from many states in one call, and that is where the speed is.

Nothing here says how to search. It knows no order of targets, no move worth trying and
no measure of progress; a strategy (strategies/README.md) brings those. Every state is
the engine's own, reached by its pads alone, so `check` always agrees with it.

A kept state takes a megabyte or two until it is freed. `Lab(slots=...)` bounds how many
there can be; the default is what the memory now free has room for.
"""
from functools import cached_property
import json
import os
from pathlib import Path

import arena as A
from geometry import Guide
import route as R
import tidy

BUILD = Path(os.environ.get('BTT_BUILD', R.ROOT / 'build/btt/native-gate'))
ASSETS = R.ROOT / 'research/target-test/local/extracted/files'
STATE_BYTES = 2 << 20      # what a kept state takes, on the high side (route_arena.c)
TARGETS, FIRST_SLOT = 10, 199
TRACKED = 1800             # ticks of the course's own motion that are looked at


class State:
    """A moment of a run. `lab.free` lets a kept one go; what it says of itself stays readable.

    `state['name']` is any field the engine reports (`state.fields` has them all)."""
    __slots__ = ('fields', 'parent', 'move', '_park')

    def __init__(self, fields, parent, move, park=None):
        self.fields, self.parent, self.move, self._park = fields, parent, move, park

    def __getitem__(self, name):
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
    def over(self):
        """Whether the run has ended: `won`, or the fighter fell."""
        return self.fields['terminal']

    @property
    def won(self):
        return self.over and self.targets == 0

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
        return f'<State tick {self.tick} at ({self.x:.1f}, {self.y:.1f}), {self.targets} targets left{", over" if self.over else ""}>'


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

    # Opened when first branched from: a strategy that only has routes checked needs no workers, nor
    # the memory they would share.
    @cached_property
    def slots(self):
        return self._slots or max(64, min(8192, int(tidy.available() * 0.6) // STATE_BYTES))

    @cached_property
    def _arena(self):
        return A.Arena(self.session, self.workers, slots=self.slots)

    @cached_property
    def root(self):
        """The start itself. It is always kept."""
        park = self._arena.keep()
        return State(park.state, None, (), park)

    def pad(self, buttons=(), stick=(0, 0), cstick=(0, 0), triggers=(0, 0)):
        """One tick of the controller: `lab.pad(('A',), stick=(80, 0))`. Buttons are A B X Y Z L R;
        sticks go to 80 either way, triggers from 0 to 140. The game ignores the C-stick unless
        the start lets it through (`:cstick`)."""
        return self.start.pad(buttons, stick, cstick, triggers)

    def look_all(self, asks):
        """`asks` is [(state, moves), ...]. For each, a list with the State every move ends in,
        not kept, or None where the simulator stopped (something it does not model was reached)."""
        return self._run(b'B', asks)

    def keep_all(self, asks):
        """As `look_all`, each state kept: it can be branched from until it is freed."""
        asks = [(state, list(moves)) for state, moves in asks]
        wanted, free = sum(len(moves) for _, moves in asks), len(self._arena._free)
        if wanted > free:
            raise MemoryError(f'{wanted} more states asked for and room for {free} of {self.slots}: free some, or give Lab more slots')
        return self._run(b'K', asks)

    def look(self, state, moves):
        return self.look_all([(state, moves)])[0]

    def keep(self, state, moves):
        return self.keep_all([(state, moves)])[0]

    def _run(self, op, asks):
        asks = [(state, [tuple(move) for move in moves]) for state, moves in asks]
        for state, _ in asks:
            if not state.kept:
                raise ValueError(f'{state} is not kept: only a kept state can be branched from')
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
            if state is not self.root and state is not None and state.kept:
                state._park.close()

    def target_positions(self, tick):
        """{number: (x, y)} of the targets on a tick, broken ones too: some courses move theirs."""
        track = self._track
        return track[min(max(tick, 1), len(track)) - 1]

    def distances(self, state):
        """{number: distance} to each target still standing, round the walls and not through them.
        None for one the fighter has no way to."""
        field = self._guide.field_at(state.tick)
        return {slot: field.distance(slot, state.x, state.y) for slot in range(TARGETS) if slot not in state.broken}

    @cached_property
    def _track(self):
        # From a run that presses nothing. A course's cycles are shorter than this.
        result = self.session.run(R.Route(self.start.id, [self.neutral] * TRACKED), full=False)
        return [{target['slot'] - FIRST_SLOT: tuple(target['position'][:2]) for target in json.loads(line)['targets']}
                for line in result.stdout.splitlines() if line.startswith(b'{"course_tick":true')]

    @cached_property
    def _guide(self):
        with R.RouteServer(self.session) as server, server.keep(()) as walker:
            return Guide.build(walker, self.neutral, self._track, len(self._track))

    def check(self, pads):
        """A route run whole in a process of its own: route.RouteResult. A claim is what this says."""
        return self.session.run(R.Route(self.start.id, tuple(pads)), full=False)

    def close(self):
        if '_arena' in vars(self):
            self._arena.close()
        self.session.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
