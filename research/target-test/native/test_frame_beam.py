#!/usr/bin/env python3
"""frame_beam: a vocabulary's choices are the pads whose children have ever
differed, on their own tick or a few ticks of nothing later, and only split
with more expansions, a pad that differs only later having a rank that keys
its child apart; from standing, the search's own expansions reach a jump that
leaves the ground sideways (the stick on the squat's last tick, which shows in
no cell until the tick after); an exchange with several
snapshots pairs every reply with its request, and with the replies before
it, whatever order and pieces the bytes arrive in, and a request longer than
a socket holds reaches a snapshot that answers as it reads; a fine cell keeps
the two children that lean furthest either way; the fine cell ignores the frame of motions where it changes
nothing; a state can act in free movement and in an attack's interrupt
window, and not wherever the attacks' flag was left set; with a band a state
may make for the order's next targets not yet broken, and is reckoned by the
target it makes for and then the ones it left, each owing nothing where the
same move might take both; and along Fox's recorded clear the search from
the route's last break writes a route that completes no later than the one
given, logging each stage it reaches, as does a search with a band from two
breaks before the end, whose states are also ranked making for the last
target first. Skips the engine part without the qualified Fox case."""
import argparse
import ast
import json
import math
from pathlib import Path
import socket
import tempfile
import threading

import definitions as D
import frame_beam as F
import geometry as G
from definitions import setup_for
import route as R


def check_names():
    """A name a module of the harness gives at its top is given once. Two constants of one name leave both their uses with the
    later's value, which a search may run on with and nothing else here would show."""
    for path in sorted(Path(F.__file__).parent.glob('*.py')):
        given = set()
        for node in ast.parse(path.read_text()).body:
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                names = {node.name}
            else:
                targets = node.targets if isinstance(node, ast.Assign) else ()
                names = {name.id for target in targets for name in ast.walk(target) if isinstance(name, ast.Name) and isinstance(name.ctx, ast.Store)}
            assert not names & given, f'{path.name} gives {names & given} twice'
            given |= names


def check_vocabulary():
    vocabulary = F.Vocabulary(6)
    vocabulary.AGAIN = 0.0
    assert vocabulary.choose('kind') is None, 'a kind never expanded is tried whole'
    same = ['z'] * 6
    vocabulary.learn('kind', ['a', 'a', 'b', 'b', 'c', None], same)
    assert vocabulary.known['kind'][2] == [0, 2, 4, 5], 'pads with one child are one choice, the first of them'
    vocabulary.learn('kind', ['a', 'b', 'b', 'b', 'c', None], same)
    assert vocabulary.known['kind'][2] == [0, 1, 2, 4, 5], 'pads that differed once stay apart'
    assert vocabulary.choose('kind') is None
    vocabulary.learn('kind', ['a', 'a', 'a', 'a', 'a', 'a'], same)
    assert vocabulary.choose('kind') == [0, 1, 2, 4, 5], 'an expansion where nothing differed merges nothing back'
    assert [vocabulary.rank('kind', pad) for pad in range(6)] == [0] * 6 and vocabulary.rank('another', 3) == 0
    vocabulary.learn('kind', ['a', 'a', 'a', 'a', 'a', 'a'], ['z', 'z', 'z', 'y', 'z', 'x'])
    assert vocabulary.choose('kind') == [0, 1, 2, 3, 4, 5], 'pads whose children part only later are choices too'
    assert [vocabulary.rank('kind', pad) for pad in range(6)] == [0, 0, 0, 1, 0, 0], \
        'and the later of two that share a cell has a rank to key its child by'
    late = F.Vocabulary(6)
    late.learn('kind', ['a'] * 6, ['z', 'y', 'z', 'x', 'y', 'z'])
    assert late.known['kind'][2] == [0, 1, 3] and [late.rank('kind', pad) for pad in range(6)] == [0, 1, 0, 2, 1, 0]
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / 'vocabulary.pkl'
        vocabulary.save(path)
        again, other = F.Vocabulary(6), F.Vocabulary(7)
        again.load(path)
        other.load(path)
        assert again.known == vocabulary.known and not other.known, 'choices are indices into one pad list'
        # A file written before pads were followed past their own tick: its choices stand, and are learned from again.
        path.write_bytes(F.pickle.dumps({'pads': 6, 'known': {'kind': [5, [0, 0, 1, 1, 2, 3], [0, 2, 4, 5]]}}))
        old = F.Vocabulary(6)
        old.load(path)
        assert old.choose('kind') is None and old.known['kind'][1:] == [[0, 0, 1, 1, 2, 3], [0, 2, 4, 5], [0, 0, 1, 1, 2, 3], [0] * 6]


class Fake:
    """A snapshot's socket end, answered by a thread in ragged pieces."""

    def __init__(self, name, replies):
        self.connection, self.far = socket.socketpair()
        self.thread = threading.Thread(target=self.serve, args=(name, replies))
        self.thread.start()

    def serve(self, name, replies):
        request = self.far.recv(1 << 16)
        assert request == name
        data = b''.join(json.dumps(reply, separators=(',', ':')).encode() + b'\n' for reply in replies)
        for start in range(0, len(data), 37):
            self.far.sendall(data[start:start + 37])

    def close(self):
        self.thread.join()
        self.connection.close()
        self.far.close()


class Eager(Fake):
    """A snapshot that answers as it reads: a reply for every piece of its request."""

    def serve(self, size, replies):
        reply = json.dumps({'route_server': 'branch', 'child_status': 1, 'stderr': 'x' * 400}).encode() + b'\n'
        read = 0
        while read < size:
            piece = len(self.far.recv(min(size - read, 4096)))
            # A reply for each 4096 bytes read, however the bytes came.
            self.far.sendall(reply * ((read + piece) // 4096 - read // 4096))
            read += piece


def check_exchange():
    def branches(name, count):
        out = []
        for index in range(count):
            if index % 3:
                out.append({'route_server': 'state', 'tick': index, 'of': name, 'pad': 'x' * 300})
            out.append({'route_server': 'branch', 'child_status': 0 if index % 3 else 1, 'stderr': ''})
        return out
    fakes = [Fake(b'B%d' % index, branches(index, 40 + index)) for index in range(5)]
    try:
        out = R.exchange([(fake, b'B%d' % index, 40 + index) for index, fake in enumerate(fakes)], 'branch')
    finally:
        for fake in fakes:
            fake.close()
    for index, replies in enumerate(out):
        assert len(replies) == 40 + index
        for position, (reply, before) in enumerate(replies):
            state = before.get('state')
            assert (state is None) == (not position % 3) == bool(reply['child_status']), 'a stopped branch has no state'
            assert state is None or (state['of'], state['tick']) == (index, position), 'a state belongs to the branch after it'
    fake = Fake(b'KK', [{'route_server': 'kept', 'pid': 7}, {'route_server': 'kept', 'pid': 0, 'stderr': 'stopped'}])
    try:
        assert [reply['pid'] for reply, _ in R.exchange([(fake, b'KK', 2), (None, b'', 0)], 'kept')[0]] == [7, 0]
    finally:
        fake.close()
    # Replies enough to fill the socket back before the request is all sent: neither end may wait on the other.
    size = 4096 * 3000
    eager = Eager(size, None)
    try:
        assert len(R.exchange([(eager, b'B' * size, 3000)], 'branch')[0]) == 3000
        assert eager.connection.getblocking(), 'the socket is left as it was found'
    finally:
        eager.close()
    # A program answers its state, then how long each step ran, then the line that ends it.
    lines = [{'route_server': 'state', 'tick': 9}, {'route_server': 'durations', 'ticks': [1, 8], 'stop': 'condition'},
             {'route_server': 'program', 'index': 0, 'child_status': 0, 'stderr': ''}]
    fake = Fake(b'N', lines)
    try:
        (reply, before), = R.exchange([(fake, b'N', 1)], 'program')[0]
        assert reply['index'] == 0 and before['state']['tick'] == 9 and before['durations']['ticks'] == [1, 8]
    finally:
        fake.close()


def check_standing():
    """What is known of shots at targets that move goes, in place; what is known of those that stand stays."""
    shots = {(0.0, 4.0, 1): 9, (0.0, 4.0, 2): 7, (8.0, 4.0, 2): 5}
    volleys = {(0.0, 4.0): {frozenset({1, 2}), frozenset({1, 3})}, (8.0, 4.0): {frozenset({2, 4})}}
    same = shots
    F.let_go(shots, volleys, frozenset({2}))
    assert same is shots and shots == {(0.0, 4.0, 1): 9} and volleys == {(0.0, 4.0): {frozenset({1, 3})}}
    F.let_go(shots, volleys, frozenset())
    assert len(shots) == 1 and len(volleys) == 1


def check_cells():
    state = {'position': [10.2, -3.6], 'velocity': [0.6, -1.1], 'motion_id': 29, 'anim_frame': 12.0, 'facing': 1.0,
             'jumps_used': 1, 'ground_or_air': 1, 'broken_targets': 5, 'allow_interrupt': 0, 'wall': 0, 'on_platform': 0}
    later = dict(state, anim_frame=30.0)
    assert F.physical(state) == F.physical(later) and F.niche(state) == F.niche(later), 'a fall is one state at any frame'
    attack = dict(state, motion_id=66)
    assert F.physical(attack) != F.physical(dict(attack, anim_frame=13.0)), 'an attack is not'
    assert F.physical(state) != F.physical(dict(state, velocity=[0.6, -1.4]))
    slow, slower = F.physical(dict(state, velocity=[0.6, -0.25])), F.physical(dict(state, velocity=[0.6, -0.5]))
    assert hash(F.FINE.pack(*slow, 0, 0, 0)) != hash(F.FINE.pack(*slower, 0, 0, 0)) and hash(slow) == hash(slower), \
        'cells a grain apart at -1 and -2 are two keys, which their tuples\' hashes are not'
    assert F.kind(state, 0) != F.kind(state, 1), 'a held button is not pressed again'
    # An item in hand: what a press does is another thing with each, and by whether a throw would be strong. With none
    # a state is known by what it always was, so what other fighters' searches learned still holds.
    empty, sword, turnip = dict(state, hand=0, taps=0), dict(state, hand=13, taps=0), dict(state, hand=100, taps=0)
    fresh = dict(sword, taps=1)
    cell = lambda one, roll=0: F.cell_key(*F.physical(one), 0, 0, 0, roll=roll, grip=F.grip(one))
    assert (F.kind(empty, 0), F.niche(empty), cell(empty)) == (F.kind(state, 0), F.niche(state), F.cell_key(*F.physical(state), 0, 0, 0))
    assert len({F.kind(one, 0) for one in (empty, sword, turnip, fresh)}) == 4
    assert len({cell(one, roll) for one in (empty, sword, turnip, fresh) for roll in (0, 1)}) == 8
    assert F.niche(sword) == F.niche(fresh) != F.niche(turnip), 'items compete apart, a throw\'s strength does not'
    assert F.BUTTONS + (('Z',),) == F.buttons_of(argparse.Namespace(setup=D.setup_for('peach', 'luigi-targets')))
    assert F.BUTTONS == F.buttons_of(argparse.Namespace(setup=D.setup_for('fox', 'luigi-targets')))
    let = argparse.Namespace(setup=D.setup_for('peach', 'luigi-targets'), cstick=True)
    assert F.buttons_of(let) == F.BUTTONS + (('Z',),) + F.CSTICKS and F.pads_of(let) == (len(F.BUTTONS) + 5) * len(F.STICKS), 'and the C-stick last of all, where it is let through'
    # A vocabulary made without it keeps what its surveys found, and learns its kinds anew.
    with tempfile.TemporaryDirectory() as folder:
        old, path = F.Vocabulary(F.pads_of(argparse.Namespace(setup=let.setup))), Path(folder) / 'v.pkl'
        old.known, old.throws = {(14,): [3, [], [0], [], []]}, {'course': {'ways': {}}}
        old.save(path)
        new = F.vocabulary_of(let, path)
        assert new.pads == F.pads_of(let) and not new.known and new.throws == old.throws
    # How long a press of A is yet too soon to take an item is in the cell by eights of ticks, and whether it is, in the kind.
    waits = lambda taps, hand=0: {'motion_id': 29, 'anim_frame': 1.0, 'ground_or_air': 1, 'velocity': [0.0, -1.0], 'jumps_used': 1, 'allow_interrupt': 0, 'on_platform': 0, 'wall': 0, 'hand': hand, 'taps': taps}
    assert len({F.grip(waits(taps)) for taps in (0, 8, 16, 40)}) == 4 and len({F.kind(waits(taps), 0) for taps in (0, 8, 16, 40)}) == 2
    assert F.kind(waits(4), 0)[-2:] == (0, 4) and F.kind(waits(3, 13), 0)[-2:] == (13, 3) and F.kind(waits(0), 0)[-1] == 0
    # A fighter with a tether has it on Z, and a state whose tether is spent is another: the same press does nothing there.
    for name in F.TETHERS:
        has = argparse.Namespace(setup=D.setup_for(name, 'luigi-targets'))
        assert F.BUTTONS == F.buttons_of(has) and F.BUTTONS + (('Z',),) == F.buttons_of(has, True), 'where it is asked for'
        # A vocabulary keeps the pads it was made for: read without asking again, and never taken for one made without.
        with tempfile.TemporaryDirectory() as folder:
            plain, tethered = Path(folder) / 'plain.pkl', Path(folder) / 'tethered.pkl'
            F.vocabulary_of(has).save(plain), F.vocabulary_of(has, tether=True).save(tethered)
            assert F.vocabulary_of(has, plain).pads == F.pads_of(has) < F.vocabulary_of(has, tethered).pads == F.pads_of(has, True)
            try:
                F.vocabulary_of(has, plain, tether=True)
            except ValueError as error:
                assert 'without the tether' in str(error)
            else:
                raise AssertionError('a vocabulary made without the tether was taken for one with it')
    spent = dict(state, hand=0, taps=4)
    assert F.kind(spent, 0) != F.kind(empty, 0) and cell(spent) != cell(empty) and F.niche(spent) != F.niche(empty)
    # A cell keeps the child moving least to the right and the one moving most, whatever order they come in.
    child = lambda speed, name: (name, 0, {'velocity': [speed, 0.0]}, 0, 0)
    for order in ([0.70, 0.76, 0.72, 0.78, 0.78, 0.66], [0.78, 0.66, 0.70], [0.66, 0.70, 0.78, 0.72], [0.72, 0.78, 0.66]):
        fresh = {}
        for index, speed in enumerate(order):
            F.lodge(fresh, 7, child(speed, index))
        assert (fresh[7][2]['velocity'][0], fresh[~7][2]['velocity'][0]) == (0.66, 0.78) and len(fresh) == 2, order
        assert fresh[~7][0] == order.index(0.78), 'of two that lean alike, the first'
    fresh = {}
    F.lodge(fresh, 7, child(0.5, 'a'))
    F.lodge(fresh, 7, child(0.5, 'b'))
    assert fresh == {7: child(0.5, 'a')}, 'children that lean alike are one state, the first'
    root = F.Node(None, None, None, state)
    assert F.Node(F.Node(root, 'a', None, state), 'b', None, state).pads() == ['a', 'b'] and root.pads() == []
    # A route to ride: the ticks its targets break at, and the targets it has left after a tick, in its order.
    stood = lambda mask: (mask, 0, 0, 0, 0, 0, 0, True, 0, 0)
    rail = F.Rail(tuple(range(6)), [stood(mask) for mask in (0, 0, 4, 4, 14, 14, 15)], [(0.0, 0.0)] * 7)
    assert rail.breaks == [2, 4, 6] and rail.upto(0) == 2 and rail.upto(2) == 4 and rail.upto(4) == 6 and rail.upto(6) == 6
    assert rail.left(0) == [2, 1, 3, 0] and rail.left(2) == [1, 3, 0] and rail.left(5) == [0] and rail.left(6) == []


def check_free():
    state = {'motion_id': 29, 'input_disabled': 0, 'allow_interrupt': 0}
    assert F.free(state) and not F.free(dict(state, input_disabled=1)), 'a fall takes input unless the course withholds it'
    assert not F.free(dict(state, motion_id=68)) and F.free(dict(state, motion_id=68, allow_interrupt=1)), \
        "an attack can be left in its interrupt window"
    assert F.free(dict(state, motion_id=F.PASS)), 'a drop through a platform can be acted out of'
    assert all(F.free(dict(state, motion_id=motion)) for motion in F.TEETER), 'and so can a teeter at an edge'
    for motion in (35, 43, 236, 354):
        assert not F.free(dict(state, motion_id=motion, allow_interrupt=1)), \
            'a helpless fall, a landing, an air dodge and a special cannot, whatever the last attack left the flag at'


class Banded(F.Beam):
    """A beam with only what aims() and chain() read: an order, a band, and ways and legs of fixed lengths."""

    def __init__(self, order, band):
        self.order, self.args, self.outcomes, self.intercept = order, argparse.Namespace(band=band, passing=1, through_depth=2), {}, None

    def after(self, end, slot, hand=0):
        return 100.0 + slot

    def leg(self, before, slot, tick):
        return 10.0

    def near(self, one, other, tick):
        return {one, other} == {1, 4}

    def back(self, passed, onward, tick):
        return 0.0 if self.near(passed, onward, tick) else 50.0


def check_band():
    order = [3, 1, 4, 2]
    held, pair = Banded(order, 1), Banded(order, 2)
    assert held.aims(0) == [3] and held.aims(0b1000) == [1] and held.aims(0b11110) == [], 'held to its order, a state makes for the next target'
    assert pair.aims(0) == [3, 1] and pair.aims(0b0010) == [3], 'with a band, for either of the next two, or the one not yet broken'
    assert pair.aims(0b1000) == [1, 4] and pair.aims(0b11000) == [1] and Banded(order, 3).aims(0b1000) == [1, 4, 2]
    state = {'tick': 10, 'broken_targets': 0b1000}
    merit = (7.0, 5.0)
    # Making for its order's own target: by its way to the next where one move might take both, then on by where it is.
    assert pair.chain(state, merit, state, 1, 3) == 104.0 and pair.chain(state, merit, state, 1, 2) == 5.0
    # Making for the one after first: the same reckoning of the pair the other way round, and at the least
    # (what it is retired by) its ticks to its own target with nothing owed for the one the same move might take.
    assert pair.chain(state, merit, state, 4, 3) == 101.0 and pair.chain(state, merit, state, 4, 3, True) == 5.0
    assert pair.chain(state, merit, state, 4, 4) == 111.0 and pair.chain(state, merit, state, 4, 4, True) == 15.0, \
        'a target left that no one move takes owes the way to it'
    # With a band of three, the targets left are owed in whichever order of them is quickest.
    wide = Banded(order, 3)
    assert wide.chain(state, merit, state, 2, 4) == 5.0 + 101.0 + 10.0 and wide.chain(state, merit, state, 2, 4, True) == 25.0
    assert wide.chain(state, merit, state, 1, 4) == 102.0 + 10.0, 'the order\'s own target first, then the nearer of the two after'
    through = {'tick': 14, 'broken_targets': 0b1010, 'marks': [(12, 0b1010)]}
    assert pair.chain(state, merit, through, 1, 2) == 2 and pair.chain(state, merit, through, 1, 3) == 4 + 104.0, \
        'a target broken on the way counts to its break, and what is left from where the state can act again'


class Coming:
    """intercept.Intercept's answers on a line: targets 0 and 2 stand at x 0 and 100, and target 1 sets off from
    x 0 toward 2 at tick 50, three units a tick; a target is met as soon as the fighter covers the way to where it
    is then."""

    def covers(self, slot, tick):
        return True

    def place(self, slot, tick):
        return ((0.0, 0.0), (min(90.0, max(0.0, (tick - 50) * 3.0)), 0.0), (100.0, 0.0))[slot]

    def ticks(self, slot, x, y, tick, pace):
        return abs(self.place(slot, tick)[0] - x) / pace


class Clocked(F.Beam):
    """A beam with only what chain() reads on --intercept's clock."""

    def __init__(self):
        self.order, self.outcomes, self.intercept, self.span, self.met_pace = [0, 1, 2], {}, Coming(), 0.0, 1.0
        self.args = argparse.Namespace(band=1, passing=1, through_depth=2)

    def leg(self, before, slot, tick):
        raise AssertionError('every leg is met on the clock')

    def back(self, passed, onward, tick):
        return 1000.0


def check_whole():
    """Of two states making for target 0, the one ten ticks later to it breaks it when target 1 has come thirty
    units on toward the last: behind through the next two targets, ahead through all three."""
    beam = Clocked()
    soon, late = {'tick': 40, 'broken_targets': 0}, {'tick': 40, 'broken_targets': 0}
    through = [beam.chain(state, merit, state, 0, 2) for state, merit in ((soon, (10.0, 10.0)), (late, (20.0, 20.0)))]
    whole = [beam.chain(state, merit, state, 0, 3) for state, merit in ((soon, (10.0, 10.0)), (late, (20.0, 20.0)))]
    assert through == [10.0, 50.0], through
    assert whole == [110.0, 60.0], whole


def check_whole_sided():
    """With --whole-sided, the leg after a target is reckoned from the side of it the fighter comes from, as far
    off as it is known to strike from (span 20: ten units), or from where the fighter is once it is down."""
    beam = Clocked()
    beam.order, beam.span = [0, 2], 20.0
    far, near = ({'tick': 40, 'broken_targets': 0, 'position': (x, 0.0)} for x in (-50.0, 50.0))
    merit = (10.0, 10.0)
    assert [beam.chain(state, merit, state, 0, 2) for state in (far, near)] == [110.0, 110.0], 'from the target alike'
    assert [beam.chain(state, merit, state, 0, 2, sided=True) for state in (far, near)] == [120.0, 100.0]
    state = {'tick': 40, 'broken_targets': 0}
    down = {'tick': 44, 'broken_targets': 1, 'position': (30.0, 0.0)}
    assert beam.chain(state, merit, down, 0, 2, sided=True) == 4.0 + 70.0, 'down: from where it acts again'


class Pass(Coming):
    """Target 0 ten ticks from anywhere and 1 sixty, and the two by one move fifteen ticks on until tick 45."""

    def ticks(self, slot, x, y, tick, pace):
        return 10.0 if slot == 0 else 60.0

    def place(self, slot, tick):
        return ((0.0, 0.0), (100.0, 0.0), (200.0, 0.0))[slot]

    def joint(self, one, other, x, y, tick, pace):
        return 15.0 if {one, other} == {0, 1} and tick <= 45 else None


def check_joint():
    """With --joint, a state's ticks through its target and the next are by the one move that takes both while
    they pass each other, where that is sooner; once they have passed, a target at a time."""
    beam = Clocked()
    beam.intercept, beam.pace = Pass(), {0: 1.0, 1: 1.0, 2: 1.0}
    beam.toward = lambda slot, end: 0.0
    early = {'tick': 40, 'broken_targets': 0, 'position': (50.0, 0.0), 'velocity': (0.0, 0.0)}
    late = dict(early, tick=50)
    merit = (10.0, 10.0)
    assert beam.chain(early, merit, early, 0, 2) == 70.0, 'a target at a time'
    beam.args.joint = True
    assert beam.chain(early, merit, early, 0, 2) == 15.0 and beam.chain(late, merit, late, 0, 2) == 70.0
    assert beam.chain(early, merit, early, 0, 3) == 15.0 + 60.0, 'and on from the second'


class Throwing(F.Beam):
    """A beam with only what prices a target that stands still: an open floor, target 0 over its middle and 1 far to the right
    of it, and an item (13, thirty ticks to come by) that breaks 1 from beside 0 in twenty ticks."""

    def __init__(self):
        floor = [(-200.0, 0.0, 200.0, 0.0, 1, 0, 1)]
        self.world = argparse.Namespace(track=[{0: (0.0, 20.0), 1: (180.0, 20.0)}] * 400)
        self.guide = G.Guide([(0, G.Field(floor, {slot: [place] for slot, place in self.world.track[0].items()}))])
        self.args = argparse.Namespace(from_tick=0, onward=0.0, passing=1, band=1, through_depth=2, whole=0.2, scorers=1)
        self.order, self.floors, self.sought, self.phases, self.cycled = [0, 1], {}, frozenset(), {}, {}
        self.ways, self.legs, self.outcomes, self.intercept, self.lift, self.drift, self.span = {}, {}, {}, None, None, None, 0.0
        self.pace, self.dear, self.log, self.rows = {0: 2.0, 1: 2.0}, {13: 30}, lambda row: self.rows.append(row), []
        self.slings = self.slinging({13: {'relative': [], 'timed': {}, 'still': {1: [(0.0, 2.0, 20)]}}})


def check_slings():
    """A target that stands still is priced by a throw where that is sooner than going: by what is in hand, or with nothing in
    it by a floor and the item to come by first; and so is each leg after. A search's scorers are told what is in hand."""
    beam = Throwing()
    state = lambda x, hand, mask=0, y=2.0: {'tick': 10, 'terminal': False, 'broken_targets': mask, 'position': (x, y), 'velocity': (0.0, 0.0), 'jumps_used': 0,
                                            'ground_or_air': 0, 'motion_id': 14, 'hand': hand}
    ticks = lambda one, aim: beam.merits(one, one, aim)[0]
    armed, bare = ticks(state(0.0, 13), 1), ticks(state(0.0, 0), 1)
    assert armed == 20.0 and bare == 50.0, (armed, bare)
    assert ticks(state(0.0, 7), 1) == bare, 'an item no survey knows is thrown nowhere'
    assert ticks(state(170.0, 0), 1) < 20.0, 'beside it, by going'
    assert ticks(state(0.0, 0, y=40.0), 1) > bare, 'over the floor, the way down to it first'
    assert ticks(state(-60.0, 13), 0) == ticks(state(-60.0, 0), 0), 'and one no throw breaks by going alone'
    # With its own item in the air, by the way to where a plan has it taken back; and by a pull where no plan says so.
    out = dict(state(0.0, 0), flying=1)
    assert ticks(out, 1) == bare
    beam.planned = [{'item': 13, 'targets': [1], 'caught': [0.0, 2.0]}]
    beam.slings = beam.slinging({13: {'relative': [], 'timed': {}, 'still': {1: [(0.0, 2.0, 20)]}}})
    assert ticks(out, 1) == 20.0 + F.TAKEN and ticks(state(0.0, 0), 1) == bare and ticks(state(0.0, 13), 1) == armed
    # And told where its items are, by when it can be there for one: in reach as it comes down, gone by, or not to be taken yet for a press of A too late.
    falling = lambda y, taps=0: dict(state(0.0, 0), flying=1, taps=taps, loose=[[13, 0.0, y, 0.0, -2.0, 0.08, 2.0]])
    beam.lift = None
    soon, late, barred = ticks(falling(40.0), 1), ticks(falling(90.0), 1), ticks(falling(40.0, 4 << 3), 1)
    assert soon < bare and soon < late and soon <= barred, (soon, late, barred, bare)
    assert ticks(dict(falling(40.0), loose=[[7, 0.0, 40.0, 0.0, -2.0, 0.08, 2.0]]), 1) == bare, 'an item that breaks nothing there is none to wait for'
    assert F.falls([13, 0.0, 10.0, 1.0, 0.0, 0.1, 2.0], 10) == (10.0, 5.0) and F.falls([13, 3.0, 4.0, 0.0, 0.0, 0.1, 2.0], 50) == (3.0, 4.0)
    near, far = dict(falling(20.0), position=[0.0, 0.0]), dict(falling(28.0), position=[0.0, 0.0])
    assert F.about(near) != F.about(far) and F.about(dict(near, hand=13)) == () == F.about(dict(near, loose=[[13, 300.0, 0.0, 0.0, 0.0, 0.0, 2.0]]))
    # An air dodge can be cut short by a throw for three ticks, by a fighter with something to throw.
    dodge = lambda frame, hand: dict(state(0.0, hand), motion_id=F.DODGE, anim_frame=frame, ground_or_air=1)
    assert [beam.boosted(dodge(frame, 13)) for frame in (1.0, 3.0, 4.0)] == [True, True, False] and not beam.boosted(dodge(1.0, 0)) and not beam.boosted(dodge(1.0, 7))
    # Targets a planned throw takes together are priced by it alone, and a state with one of them down by another way is let go.
    beside = state(170.0, 0)
    near = ticks(beside, 1)
    beam.paired = {0: frozenset((0, 1)), 1: frozenset((0, 1))}
    assert ticks(beside, 1) > near and ticks(state(0.0, 13), 1) == armed
    assert beam.parted(state(0.0, 0, 0b01)) and not beam.parted(state(0.0, 0, 0b11)) and not beam.parted(state(0.0, 0))
    assert not beam.parted(dict(state(0.0, 0, 0b01), promise={1: 60})), 'owed the other by what is in the air'
    beam.paired = {}
    # Through 0 and on to 1: from where it is, with what it holds.
    through = lambda one: beam.chain(one, beam.merits(one, one, 0), one, 0, 2)
    assert through(state(0.0, 0)) - through(state(0.0, 13)) == 30.0
    assert beam.leg(0, 1, 10) < beam.reach(1, 0.0, 20.0, 0.0, 0.0, 10) / 2.0
    # The same by the scorers, which are sent of a state only what is named for them.
    asked = [(number, 10, 0, [state(0.0, hand)], False) for number, hand in enumerate((13, 0))]
    alone = beam.scores(asked) if setattr(beam, 'scorers', None) is None else None
    scoring, pooled = F.SCORING, F.POOLED
    try:
        F.SCORING, F.POOLED, beam.scorers = beam, 0, argparse.Namespace(map=lambda score, parts: [score(part) for part in parts])
        assert beam.scores(asked) == alone and alone[0] != alone[1], (alone, beam.scores(asked))
    finally:
        F.SCORING, F.POOLED = scoring, pooled


class Cutting(F.Beam):
    """A beam with only what cut() reads: one stage, and every merit of a state the number it carries."""

    def __init__(self, safe):
        self.order, self.first, self.acted, self.sound, self.breaks, self.visits, self.ways = [0, 1], {0: 0}, {0: 0}, {0: 0}, None, {}, {}
        self.scorers, self.headway, self.intercept = None, {}, None
        self.args = argparse.Namespace(band=1, beam=50, per=1, delta=14, follow=0.5, through=0.2, through_depth=2, spread=0.0, each=0, steer_late=True, promise=False, windows=False, until=None, until_more=0, frozen=False, room=0.0, soft=0.0, heat=25.0, wander=0.0, roam=0.2,
                                       side=0.34, safe=safe, passing=1)
        self.log = lambda row: None

    def stage(self, mask):
        return 0

    def aims(self, mask):
        return [0]

    def merits(self, state, end, aim):
        return (end['merit'], end['merit'])

    def chain(self, state, merit, end, aim, upto, hopeful=False, sided=False):
        return end.get('whole', end['merit']) if upto == len(self.order) else end['merit']


def check_safe():
    """Two hundred states in the air, each a niche of its own and each nearer its target than any of three on
    the ground: a beam of fifty keeps the two best of those three first, and with no share for them, none."""
    def state(number, motion, air):
        return {'tick': 5, 'broken_targets': 0, 'motion_id': motion, 'anim_frame': 3.0, 'ground_or_air': air, 'jumps_used': 2 * air,
                'facing': 1.0, 'velocity': [0.0, -2.0 * air], 'position': [float(number), 0.0], 'merit': float(number)}
    states = {number: state(number, 100 + number, 1) for number in range(200)}
    states.update({number: state(number, 14, 0) for number in (1000, 1001, 1002)})
    states[1001]['facing'], states[1002]['velocity'] = -1.0, [1.0, 0.0]     # three niches on the ground
    fresh = {number: (None, 0, found, 0, 0) for number, found in states.items()}
    ends = {number: [found] for number, found in states.items()}
    chosen, _ = Cutting(0.04).cut(dict(fresh), ends, 5)
    assert len(chosen) == 50 and chosen.count(1000) == chosen.count(1001) == 1 and 1002 not in chosen, 'the best two on the ground'
    assert set(range(18)) <= set(chosen), 'and the rest of the beam as it was'
    chosen, _ = Cutting(0.0).cut(dict(fresh), ends, 5)
    assert len(chosen) == 50 and not {1000, 1001, 1002} & set(chosen)


def check_flown():
    """With --flown a target that what is in flight will break is down from the throw: the state is a stage on, and with every target so, the one to end
    soonest is ahead. Without it, it is held to its target until the break."""
    beam = Cutting(0.0)
    beam.order, beam.stage, beam.aims = [0, 1], lambda mask: F.Beam.stage(beam, mask), lambda mask: F.Beam.aims(beam, mask)
    state = lambda number, broken, promise: {'tick': 5, 'broken_targets': broken, 'motion_id': 100 + number, 'anim_frame': 3.0, 'ground_or_air': 1, 'jumps_used': 2, 'facing': 1.0,
                                             'velocity': [0.0, -2.0], 'position': [float(number), 0.0], 'merit': float(number), 'hand': 0, 'taps': 0, 'input_disabled': False, 'promise': promise}
    thrown, both, later, none = state(0, 0, {0: 60}), state(1, 1, {1: 30}), state(2, 1, {1: 20}), state(3, 0, {})
    assert [beam.downed(one) for one in (thrown, both, none)] == [0, 1, 0]
    beam.args.flown = True
    assert [beam.downed(one) for one in (thrown, both, none)] == [1, 3, 0]
    fresh = {number: (None, 0, one, 0, 0) for number, one in enumerate((thrown, both, later, none))}
    beam.args.per, staged = 6, []
    beam.describe = lambda niches, _: staged.append(sorted(member[:3] for members in niches.values() for member in members))
    chosen, _ = beam.cut(dict(fresh), {number: [one[2]] for number, one in fresh.items()}, 5)
    assert set(chosen) == {0, 1, 2, 3} and {2} <= set(beam.first), (chosen, beam.first)
    assert [(15.0, 15.0, 2), (25.0, 25.0, 1)] in staged, staged


def check_hold():
    """The --hold share keeps the states with an item in hand, late as they are: the soonest of them; none without it."""
    def state(number, hand):
        return {'tick': 5, 'broken_targets': 0, 'motion_id': 100 + number, 'anim_frame': 3.0, 'ground_or_air': 1, 'jumps_used': 2,
                'facing': 1.0, 'velocity': [0.0, -2.0], 'position': [float(number), 0.0], 'merit': float(number), 'hand': hand, 'taps': 0}
    states = {number: state(number, 13 if number >= 180 else 0) for number in range(200)}
    fresh = {number: (None, 0, found, 0, 0) for number, found in states.items()}
    ends = {number: [found] for number, found in states.items()}
    beam = Cutting(0.0)
    beam.args.hold, beam.dear = 0.2, {13: 30}
    chosen, _ = beam.cut(dict(fresh), ends, 5)
    assert len(chosen) == 50 and {number for number in chosen if number >= 180} == set(range(180, 190)), 'ten of fifty hold an item'
    beam.args.hold = 0.0
    chosen, _ = beam.cut(dict(fresh), ends, 5)
    assert len(chosen) == 50 and max(chosen) < 180
    beam.args.hold, beam.dear = 0.2, {7: 30}
    chosen, _ = beam.cut(dict(fresh), ends, 5)
    assert max(chosen) < 180, 'an item no way is known to is no item to hold: a parasol'


def check_full():
    """A cut of more states than a search's share of memory holds keeps of each group a like share, its first; a cut within it,
    all of them. The share is a count known before the search, and never less than a beam."""
    chosen = list(range(100)) + list(range(1000, 1050)) + [5000]
    assert F.thinned(chosen, [100, 50, 1], 200) is chosen
    kept = F.thinned(chosen, [100, 50, 1], 75)
    assert kept == list(range(50)) + list(range(1000, 1025)) + [5000], 'half of each, and one of a group of one'
    assert F.most_states(13.0, 1500) == int((13.0 - F.SEARCH) / F.STATE) and F.most_states(5.0, 1500) == 1500
    # 44 searches run alone peaked at no more than is reckoned for the states they held (the fullest three).
    assert all(F.SEARCH + held * F.STATE >= peak for held, peak in ((10504, 18.2), (6000, 13.8), (3487, 8.7)))
    # What the cut says of its groups is what it chose.
    states = {number: {'tick': 5, 'broken_targets': 0, 'motion_id': 100 + number, 'anim_frame': 3.0, 'ground_or_air': 1, 'jumps_used': 2, 'facing': 1.0,
                       'velocity': [0.0, -2.0], 'position': [float(number), 0.0], 'merit': float(number)} for number in range(200)}
    beam = Cutting(0.0)
    chosen, _ = beam.cut({number: (None, 0, state, 0, 0) for number, state in states.items()}, {number: [state] for number, state in states.items()}, 5)
    assert beam.sizes == [50] == [len(chosen)] and F.thinned(chosen, beam.sizes, 20) == chosen[:20]


def check_whole_share():
    """The --whole share keeps the states soonest through every target left, which the other shares rank last;
    with no share, or with no clock to reckon it on, none of them."""
    def state(number):
        return {'tick': 5, 'broken_targets': 0, 'motion_id': 100 + number, 'anim_frame': 3.0, 'ground_or_air': 1, 'jumps_used': 2,
                'facing': 1.0, 'velocity': [0.0, -2.0], 'position': [float(number), 0.0], 'merit': float(number), 'whole': 1000.0 - number}
    states = {number: state(number) for number in range(200)}
    fresh = {number: (None, 0, found, 0, 0) for number, found in states.items()}
    ends = {number: [found] for number, found in states.items()}
    beam = Cutting(0.0)
    beam.order = [0, 1, 2]
    beam.args.whole, beam.intercept = 0.1, Coming()
    chosen, _ = beam.cut(dict(fresh), ends, 5)
    assert len(chosen) == 50 and set(range(195, 200)) <= set(chosen), 'five of fifty kept by their ticks through the whole order'
    beam.intercept = None
    chosen, _ = beam.cut(dict(fresh), ends, 5)
    assert len(chosen) == 50 and not set(range(195, 200)) & set(chosen), 'none without the clock'
    beam.args.whole, beam.intercept = 0.0, Coming()
    chosen, _ = beam.cut(dict(fresh), ends, 5)
    assert len(chosen) == 50 and not set(range(195, 200)) & set(chosen), 'none without the share'


def check_sideways(origin, args, whole):
    """From the fighter standing, the search's expansions through a squat: some jump leaves the ground sideways."""
    with R.RouteSession(args.executable.resolve(), args.asset_root.resolve(), origin) as session:
        with F.S.World(session, ticks=300, calibrate=False) as world:
            with world.root.keep() as walker:
                # The tick before the route's first squat: the fighter stands, and its next input is taken.
                start = next(tick for tick, pad in enumerate(whole, 1) if walker.step((pad,))['motion_id'] == F.SQUAT) - 1
            beam = F.Beam(session, world, whole, argparse.Namespace(hits=0, trials=0, lift=True, promise=False, windows=False, until=None, until_more=0, plan=None, plan_only=False, drift=False, pin=False, launches=False, intercept=False), F.Vocabulary(len(F.BUTTONS) * len(F.STICKS)), lambda row: None)
            # The climb the guide is given: two heights and a gravity, each measured from the engine.
            (jumps, special), gravity = beam.lift, beam.gravity
            assert jumps > 0 and special >= 0 and 0 < gravity < 1, (beam.lift, gravity)
            assert beam.left({'ground_or_air': 0}) == (jumps + special, 0), 'standing, the whole climb and no jump off a wall made'
            helpless = {'ground_or_air': 1, 'motion_id': F.HELPLESS[0], 'jumps_used': 9, 'velocity': (0.0, -1.0)}
            assert beam.left(helpless)[0] == 0.0, 'a helpless fall climbs no further'
            beam.seen, beam.leaders, beam.finished = set(), {}, None
            root = world.root.keep(whole[:start])
            frontier, jumps = [F.Node(None, None, root, root.state)], []
            try:
                for depth in range(1, int(root.state['jumpsquat']) + 3):
                    fresh, _ = beam.expand(frontier, start + depth)
                    kept = beam.keep(frontier, fresh, [fine for fine, child in fresh.items() if child[2]['motion_id'] == F.SQUAT])
                    jumps += [child[2]['velocity'][0] for child in fresh.values() if child[2]['motion_id'] in (25, 26)]
                    for node in frontier:
                        node.snapshot.close()
                    frontier = kept
            finally:
                for node in frontier:
                    node.snapshot.close()
    assert min(jumps) < -0.5 and max(jumps) > 0.5, 'a jump takes its speed sideways from the stick on the squat\'s last tick'
    return sorted({round(speed, 1) for speed in jumps})


def check_drop(args):
    """From a fighter standing on a platform, the search's expansions through a shield drop: down through it on the
    second tick, a double jump out of it on the third, and the shield before it judged by the drop it can become.
    Of Mewtwo, whose own course has it stand on one from the start."""
    cases = R.origin_cases(setup_for('mewtwo'))
    if not cases:
        return None
    origin = R.Origin(cases[0])
    flags = F.argument_parser().parse_args(['--case', '-', '--output', '-', '--build-dir', '-', '--order', ','.join(map(str, range(10)))])
    with R.RouteSession(args.executable.resolve(), args.asset_root.resolve(), origin) as session, \
            F.S.World(session, ticks=300, calibrate=False) as world:
        beam = F.Beam(session, world, (), flags, F.Vocabulary(len(F.BUTTONS) * len(F.STICKS)), lambda row: None, list(range(10)))
        beam.promising = 0.0
        assert len(beam.dropping) == 3 and beam.vocabulary.pads == beam.plain, 'the drops are no choices of the vocabulary\'s'
        beam.seen, beam.leaders, beam.finished, seen = set(), {}, None, []
        root = world.root.keep([origin.neutral()] * 140)
        assert root.state['on_platform'] and root.state['motion_id'] == 14 and not F.drops(root.state)
        frontier, start = [F.Node(None, None, root, root.state)], root.state['tick']
        try:
            for depth, wanted in enumerate((F.SHIELDING, (F.PASS,), (27, 28)), 1):
                fresh, _ = beam.expand(frontier, start + depth)
                ends = beam.settle(fresh)
                found = [fine for fine, child in fresh.items() if child[2]['motion_id'] in wanted]
                assert found, (depth, 'no child in', wanted)
                soonest = min(end['tick'] for fine in found for end in ends[fine])
                assert soonest == start + max(depth, 2), 'a drop is judged where it is, and the shield before it by the drop'
                seen.append(len(found))
                kept = beam.keep(frontier, fresh, found)
                for node in frontier:
                    node.snapshot.close()
                frontier = kept
        finally:
            for node in frontier:
                node.snapshot.close()
    return dict(zip(('shields', 'drops', 'jumps'), seen))


def check_tether(args):
    """A tether as the search has it, in each fighter's captured routes: spent from its cast until the fighter stands,
    and a fighter hanging by one judged by where reeling in throws it, which letting go never comes to."""
    out = {}
    for name, (cast, hang) in F.TETHERS.items():
        path = F.ROOT / f'research/target-test/local/phase5/{name}-tether-01-case/case.json'
        if not path.exists():
            continue
        origin = R.Origin(path)
        pads = origin.recorded.pads
        flags = F.argument_parser().parse_args(['--case', '-', '--output', '-', '--build-dir', '-', '--order', ','.join(map(str, range(10)))])
        with R.RouteSession(args.executable.resolve(), args.asset_root.resolve(), origin) as session, \
                F.S.World(session, ticks=300, calibrate=False) as world:
            states = world.root.branches([pads[:tick] for tick in range(1, len(pads) + 1)])
            states = [state for state in states if state and not state['terminal']]
            spent = [state['taps'] == 4 for state in states]
            thrown = next(tick for tick, now in enumerate(spent) if now)
            assert all(state['ground_or_air'] for state, now in zip(states, spent) if now), 'standing gives it back'
            assert F.kind(states[thrown], 0) != F.kind(dict(states[thrown], taps=0), 0) and states[thrown]['motion_id'] == cast
            # (Samus's first hold in hers gives way on the next tick.)
            at = next(tick for tick, pair in enumerate(zip(states, states[1:])) if all(state['motion_id'] == hang for state in pair))
            beam = F.Beam(session, world, (), flags, F.vocabulary_of(origin, tether=True), lambda row: None, list(range(10)))
            beam.promising, beam.seen = 0.0, set()
            assert beam.plain == (len(F.BUTTONS) + 1) * len(F.STICKS) and beam.flight == F.PROMISE
            with world.root.keep(pads[:at + 1]) as held:
                node = F.Node(None, None, held, held.state)
                fresh, _ = beam.expand([node], held.state['tick'] + 1)
                hanging = [fine for fine, child in fresh.items() if child[2]['motion_id'] == hang]
                ends = beam.settle(fresh)
                assert hanging and all(beam.settled[fine][0][1] == 'reel' for fine in hanging)
                # (A thrown fighter can act on its way up or down: how high it came is asked of the inputs themselves.)
                y = held.state['position'][1]
                top = lambda button: max(state['position'][1] for state in held.branches(
                    [tuple(origin.pad(button if step % 2 == 0 else ()) for step in range(ticks)) for ticks in range(1, 80)])
                    if state and not state['terminal']) - y
                let, reeled = top(()), top(('A',))
                assert reeled > let + 10, (name, let, reeled)
                assert any(fine in ends for fine in hanging)
                out[name] = [round(let, 1), round(reeled, 1)]
            # The cast that came to hang is kept from its first tick and judged as thrown up by it; one over nothing is not kept.
            first = max(tick for tick in range(at) if states[tick]['motion_id'] != cast)
            press = F.BUTTONS.index(('A',)) + 3
            assert F.buttons_of(origin, True)[press] == ('Z',) and not F.Beam(session, world, (), flags, F.vocabulary_of(origin), lambda row: None, list(range(10))).tethered
            with world.root.keep(pads[:first + 1]) as before:
                node, z = F.Node(None, None, before, before.state), range(press * len(F.STICKS), (press + 1) * len(F.STICKS))
                fresh = {pad: (node, pad, state, press, 0) for pad, state in zip(z, before.branches([(beam.pads[pad],) for pad in z]))
                         if state and state['motion_id'] == cast}
                assert fresh
                ends = beam.settle(fresh)
                assert fresh and any(end['ground_or_air'] and F.free(end) for fine in fresh for end in ends[fine])
            # In the open, with no wall or target in its reach, it is dropped.
            field = world.guide.field_at(130)
            clear = min((field.centre(cell) for cell in range(field.width * field.height) if not field.blocked[cell]),
                        key=lambda place: -min(math.dist(place, spot) for spot in world.track[130].values()))
            with world.root.keep([origin.neutral()] * 130 + [R.Place(origin, clear[0], field.height * F.S.CELL + field.centre(0)[1], 1, origin.neutral())]) as before:
                state, = before.branches([(beam.pads[press * len(F.STICKS)],)])
                assert state['motion_id'] == cast
                fresh = {0: (F.Node(None, None, before, before.state), press * len(F.STICKS), state, press, 0)}
                assert not beam.settle(fresh) and not fresh, 'a cast at nothing'
    return out


def check_search(origin, args, whole, folder):
    (folder / 'route.json').write_text(json.dumps(R.Route(origin.id, whole).to_json()))
    with R.RouteSession(args.executable.resolve(), args.asset_root.resolve(), origin) as session:
        with R.RouteServer(session) as server, server.keep() as walker:
            order, breaks, places, jumps, acts, joints = F.breaks_of(walker, whole)
    assert len(order) == len(breaks) == 10 and breaks == sorted(breaks) and breaks[-1] <= len(whole)
    assert len(places) == len(jumps) == len(acts) == len(joints) == len(whole) + 1, 'a place per tick, and the one before the first'
    ticks = F.main(['--case', str(origin.case_path), '--route', str(folder / 'route.json'),
                    '--output', str(folder / 'out.json'), '--build-dir', str(args.executable.resolve().parent),
                    '--asset-root', str(args.asset_root), '--beam', '40', '--per', '2',
                    '--from-tick', str(breaks[-2]), '--vocabulary', str(folder / 'vocabulary.pkl'), '--report', '10'])
    assert ticks <= len(whole)
    if ticks < len(whole):
        found = R.load_route(folder / 'out.json', origin)
        assert len(found.pads) == ticks and found.pads[:breaks[-2]] == whole[:breaks[-2]], 'the inputs before the search are kept'
    else:
        assert not (folder / 'out.json').exists(), 'a route no sooner is not written'
    rows = [json.loads(line) for line in (folder / 'out.log.jsonl').read_text().splitlines()]
    assert rows[0]['event'] == 'start' and rows[0]['order'] == order and rows[-1]['event'] == 'end'
    assert rows[-1]['ticks'] == ticks and rows[-1]['was'] == len(whole)
    stages = [row for row in rows if row['event'] == 'stage']
    assert all(row['stage'] == 10 and row['tick'] <= row['route'] for row in stages), 'only the last target is left'
    ticks_rows = [row for row in rows if row['event'] == 'tick']
    assert all(0 in row['riders'] for row in ticks_rows) and ticks_rows[-1]['trials'] > 0, \
        'the route rides itself, and states near where it stood later are tried on its inputs'
    kept = F.Vocabulary(len(F.BUTTONS) * len(F.STICKS))
    kept.load(folder / 'vocabulary.pkl')
    assert kept.known, 'what the search learned of the fighter is kept for the next'
    # With a band, from two breaks before the end: the states with both targets left are ranked making for either.
    banded = F.main(['--case', str(origin.case_path), '--route', str(folder / 'route.json'),
                     '--output', str(folder / 'band.json'), '--build-dir', str(args.executable.resolve().parent),
                     '--asset-root', str(args.asset_root), '--beam', '40', '--per', '2', '--band', '2',
                     '--from-tick', str(breaks[-3]), '--vocabulary', str(folder / 'vocabulary.pkl'), '--report', '10'])
    assert banded <= len(whole)
    groups = {name for line in (folder / 'band.log.jsonl').read_text().splitlines()
              for name in json.loads(line).get('children', ())}
    assert f'8+0>{order[9]}' in groups and {'8', '9'} <= groups, 'a group for the order\'s own target and one for the target after'
    # The same search with its states in an arena: no later than the route either, and its replies the
    # fork server's, so what it expands is what the first search did but for the order ties fall in.
    # Its children are scored by two scorers, whatever their number here, and every answer is this process's own.
    pooled, real, least = [], F.Beam.scores, F.POOLED

    def both(self, asked):
        answers = real(self, asked)
        if self.scorers is not None:
            assert answers == [self.score(tick, mask, ends, late) for _, tick, mask, ends, late in asked], 'a scorer answered otherwise'
            pooled.append(len(asked))
        return answers

    F.Beam.scores, F.POOLED = both, 1
    try:
        held = F.main(['--case', str(origin.case_path), '--route', str(folder / 'route.json'),
                       '--output', str(folder / 'arena.json'), '--build-dir', str(args.executable.resolve().parent),
                       '--asset-root', str(args.asset_root), '--beam', '40', '--per', '2', '--arena', '4', '--scorers', '2',
                       '--from-tick', str(breaks[-2]), '--vocabulary', str(folder / 'vocabulary.pkl'), '--report', '10'])
    finally:
        F.Beam.scores, F.POOLED = real, least
    assert held <= len(whole) and len(pooled) > 10 and max(pooled) > 100, pooled[:5]
    if held < len(whole):
        assert len(R.load_route(folder / 'arena.json', origin).pads) == held
    # An order given up: searched from a tick before the route's ninth break with patience for a few ticks
    # more, it says where it stopped as a deadline missed is said, and leaves the inputs it had reached.
    assert breaks[-1] - breaks[-2] > 12, 'the last target is more than a few ticks after the ninth'
    gave = F.main(['--case', str(origin.case_path), '--route', str(folder / 'route.json'), '--order', ','.join(map(str, order)),
                   '--output', str(folder / 'gave.json'), '--build-dir', str(args.executable.resolve().parent),
                   '--asset-root', str(args.asset_root), '--beam', '40', '--per', '2', '--patience', '5',
                   '--from-tick', str(breaks[-2] - 1), '--vocabulary', str(folder / 'vocabulary.pkl'), '--report', '10'])
    assert gave is None and not (folder / 'gave.json').exists()
    late, = [json.loads(line) for line in (folder / 'gave.log.jsonl').read_text().splitlines() if '"late"' in line]
    assert late['stage'] == 10 and late['why'] == 'patience' and breaks[-2] + 5 < late['tick'] <= breaks[-2] + 7, late
    assert len(late['headway']) == 2 and 0 < late['headway'][1] <= late['headway'][0], 'and what headway its last stage had made'
    with R.RouteSession(args.executable.resolve(), args.asset_root.resolve(), origin) as session:
        with R.RouteServer(session) as server, server.keep() as walker:
            partial = R.load_route(folder / 'gave.reached.json', origin).pads
            begun = F.breaks_of(walker, partial)
    assert partial[:breaks[-2] - 1] == whole[:breaks[-2] - 1] and begun[0] == order[:9] and begun[1][:8] == breaks[:8], \
        'the first state through the last stage reached: the route to where it was searched from, and its own inputs on'
    return {'ticks': ticks, 'was': len(whole), 'banded': banded, 'arena': held, 'expansions': rows[-1]['expansions'],
            'kinds': len(kept.known), 'gave': late['tick']}



def check_drop_steered(args):
    """A shield drop beside a fighter's steered draws, whichever way its outcomes are asked for: of Bowser, on the
    platform in the middle of Ness's course."""
    cases = R.calibrated_cases(setup_for('bowser', 'ness-targets'), rng_codes=True)
    if not cases:
        return None
    origin = R.Origin(cases[0])
    flags = F.argument_parser().parse_args(['--case', '-', '--output', '-', '--build-dir', '-', '--order', ','.join(map(str, range(10)))])
    nothing, found = origin.neutral(), {}
    with R.RouteSession(args.executable.resolve(), args.asset_root.resolve(), origin) as session, \
            F.S.World(session, ticks=300, calibrate=False) as world:
        beam = F.Beam(session, world, (), flags, F.Vocabulary(len(F.BUTTONS) * len(F.STICKS)), lambda row: None, list(range(10)))
        beam.promising, stream = 0.0, beam.stream
        assert stream, 'his flame rolls all through its press'
        root = world.root.keep((nothing,) * 130 + (R.Place(origin, -4, 6, 1, nothing),) + (nothing,) * 60 + (origin.pad(('L',)),) * 12)
        try:
            assert F.drops(root.state), root.state
            for name, way in (('stream', stream), ('one', None)):
                beam.stream, beam.seen = way, set()
                fresh, _ = beam.expand([F.Node(None, None, root, root.state)], root.state['tick'] + 1)
                found[name] = sum(child[2]['motion_id'] == F.PASS for child in fresh.values())
                assert found[name], 'the drop is among the children'
        finally:
            root.close()
    return found


def check_climbs(args):
    """What a fighter climbs with is its own and not its course's: from under the roofs Kirby's and Luigi's courses start
    a fighter beneath, with nothing measured of it before, the same as from a course that starts it in the open."""
    found, kept = {}, F.S.CALIBRATION
    for fighter, roofed, clear in (('bowser', 'kirby-targets', 'ness-targets'), ('ice-climbers', 'luigi-targets', 'ice-climbers-targets')):
        climbs = []
        for course in (roofed, clear):
            cases = R.calibrated_cases(setup_for(fighter, course), rng_codes=True) or R.origin_cases(setup_for(fighter, course))
            if not cases:
                return None
            origin = R.Origin(cases[0])
            with tempfile.TemporaryDirectory() as folder, R.RouteSession(args.executable.resolve(), args.asset_root.resolve(), origin) as session:
                F.S.CALIBRATION = Path(folder)
                try:
                    with F.S.World(session, ticks=300) as world:
                        (jumps, special), gravity, attributes = F.climbing(world)
                finally:
                    F.S.CALIBRATION = kept
            climbs.append([round(value, 1) for value in (attributes.full_hop, attributes.double_jump, attributes.jumps_max, jumps, special, gravity)])
        assert climbs[0] == climbs[1] and climbs[0][1] > 0 and climbs[0][2] == 2, (fighter, climbs)
        found[fighter] = climbs[0]
    return found


def check_waits(args):
    """A state that waits comes no nearer for it: at a floor's edge the runner and the beam both take it as free where it
    is, and one still committed at the tick its parent was followed to is followed afresh. Of Bowser, walked to the edge
    he starts beside on Kirby's course, and in his flame."""
    cases = R.calibrated_cases(setup_for('bowser', 'kirby-targets'), rng_codes=True)
    if not cases:
        return None
    origin = R.Origin(cases[0])
    flags = F.argument_parser().parse_args(['--case', '-', '--output', '-', '--build-dir', '-', '--order', ','.join(map(str, range(10)))])
    nothing, walk = origin.neutral(), origin.pad((), (40, 0))
    with R.RouteSession(args.executable.resolve(), args.asset_root.resolve(), origin) as session, \
            F.S.World(session, ticks=300, calibrate=False) as world:
        path, seen = (nothing,) * 130, []
        while not seen or seen[-1] not in F.TEETER:
            assert len(path) < 400, seen[-5:]
            path += (walk,)
            with world.root.keep(path) as root:
                seen.append(root.state['motion_id'])
        with world.root.keep(path + (nothing,) * 100) as root:
            assert root.state['motion_id'] == F.TEETER[1] and F.free(root.state), 'he stands there until something is pressed'
            (end, _), = root.programs([R.Program((R.Step(nothing, 1, 1), R.Step(nothing, 0, 90, 'free')), 91, False, True)]) \
                if hasattr(root, 'programs') else ((root.state, ()),)
            assert end['tick'] <= root.state['tick'] + 2, 'and the runner stops at once'
        beam = F.Beam(session, world, (), flags, F.Vocabulary(len(F.BUTTONS) * len(F.STICKS)), lambda row: None, list(range(10)))
        beam.promising, beam.seen, beam.leaders, beam.finished = 0.0, set(), {}, None
        root = world.root.keep((nothing,) * 130 + (origin.pad(('B',)),) + (nothing,) * 30)
        try:
            assert not F.free(root.state)
            (state,), used = root.branches([(nothing,)]), {}
            for name, tick in (('ahead', state['tick'] + 20), ('past', state['tick'])):
                node, was = F.Node(None, None, root, root.state), dict(state, tick=tick, marks=[])
                node.ends = {0: (0, None, was)}
                used[name] = any(end is was for end in beam.settle({1: (node, 0, state, 0, 0)})[1])
            assert used == {'ahead': True, 'past': False}, used
        finally:
            root.close()
    return len(seen)


def check_steered(args):
    """A steerable draw is a branch of its own on the tick it is made and on no other; a press is judged by the best
    its roll can come to; and of its outcomes one of each that comes to the same is kept. Of a needle Sheik throws
    where she stands, and of Luigi's Green Missile, whose misfire shows in nothing until it fires. Of Peach's pull every
    item is kept, which come to the same in everything but what is in her hand; and one begun as a Bob-omb goes off
    beside her is in her hand after the hit."""
    found = {}
    for fighter, course in (('sheik', 'zelda-targets'), ('luigi', 'luigi-targets'), ('peach', 'peach-targets')):
        cases = R.calibrated_cases(setup_for(fighter, course), rng_codes=True)
        if not cases:
            return None
        origin = R.Origin(cases[0])
        flags = F.argument_parser().parse_args(['--case', '-', '--output', '-', '--build-dir', '-', '--order', ','.join(map(str, range(10)))])
        nothing = origin.neutral()
        with R.RouteSession(args.executable.resolve(), args.asset_root.resolve(), origin) as session, \
                F.S.World(session, ticks=300, calibrate=False) as world:
            beam = F.Beam(session, world, (), flags, F.Vocabulary(F.pads_of(origin)), lambda row: None, list(range(10)))
            beam.promising = 0.0
            assert beam.dropping[0] // beam.plain == 1 + beam.site.options and beam.vocabulary.pads == beam.plain

            def at(*pads):
                """The children of the state after `pads`, and what each is judged from."""
                beam.seen, root = set(), world.root.keep(pads)
                try:
                    node = F.Node(None, None, root, root.state)
                    before = beam.steered
                    fresh, _ = beam.expand([node], root.state['tick'] + 1)
                    asked, rolls = beam.steered - before, {}
                    for _, pad, state, _, _ in fresh.values():
                        rolls.setdefault(F.physical(state), set()).add(state['roll'])
                    return asked, rolls, fresh, beam.settle(fresh)
                finally:
                    root.close()

            if fighter == 'sheik':
                press = origin.pad(('B',))
                asked, _, fresh, ends = at(*[nothing] * 140)
                assert asked == 0, 'a tick that draws nothing asks for nothing'
                pressed = next(fine for fine, child in fresh.items() if child[1] == F.SPECIAL)
                looked = [key for key in beam.settled[pressed] if type(key) is tuple]
                assert len(looked) == 9, 'a press is followed with every height held for'
                breaks = {next(tick for tick, mask in end['marks'] if mask) for end in ends[pressed]}
                assert len(breaks) == 2, 'a low needle reaches the target beside her a tick after a high one'
                asked, rolls, fresh, ends = at(*[nothing] * 140, press, *[nothing] * 9)
                assert asked and max(map(len, rolls.values())) == 9, 'the tick of the throw has nine needles'
                kept = list(fresh.values())
                assert len(kept) == 2 * len({child[3] for child in kept}), 'and those that come to the same are one'
                assert len({tuple(child[2]['promise'].items()) for child in kept}) == 2
                found[fighter] = len(kept)
            elif fighter == 'peach':
                turnip, bomb = 96, 7        # (a turnip's face is part of what is in hand)
                asked, _, fresh, ends = at(*[nothing] * 140)
                hands = sorted(child[2]['hand'] for child in fresh.values() if child[2]['steer_draws'])
                assert asked == 3 and hands[:3] == [bomb, 8, 13] and hands[3] >= turnip, 'a turnip and each item'
                # Pulled, and dropped late out of a short hop: it goes off as she pulls again.
                pull = F.RS.steered(origin, origin.pad(('B',), stick=(0, -80)), F.RS.PULL.id, 1)
                boost = [*[nothing] * 127, pull, *[nothing] * 30, origin.pad(('X',)), *[nothing] * 21, origin.pad(('Z',)),
                         *[origin.pad(stick=(0, -80))] * 15, pull, *[nothing] * 5]
                _, _, fresh, ends = at(*boost)
                after = {(end['percent'], end['hand']) for found_ends in ends.values() for end in found_ends}
                assert after == {(25.0, bomb)}, 'the hit leaves the second in her hand'
                found[fighter] = len(hands)
            else:
                # (Over the flipper that crosses his spawn.)
                jump, side = origin.pad(('X',)), F.STICKS.index((F.T.FULL, 0))
                asked, rolls, fresh, ends = at(*[nothing] * 126, *[jump] * 5, *[nothing] * 20, *[jump] * 3, *[nothing] * 8)
                missiles = [child for child in fresh.values() if child[1] % beam.plain == F.SPECIAL + side]
                assert len(missiles) == 2 and len({child[2]['roll'] for child in missiles}) == 2, 'one cell, two states'
                assert len({F.physical(child[2]) for child in missiles}) == 1
                found[fighter] = len(missiles)
    return found


def check_breath(args):
    """A special that rolls all through its press is asked of each roll only what its own article changes: over the top
    right of Bowser's course one breath breaks target 1 by one flame and 4 by another, and no one height held for
    breaks both. The press is judged by the two, a search going on straight down has the state that
    breaks them, played again its inputs do, and a puff with no target in reach asks for nothing."""
    cases = R.calibrated_cases(setup_for('bowser', 'bowser-targets'), rng_codes=True)
    if not cases:
        return None
    origin = R.Origin(cases[0])
    flags = F.argument_parser().parse_args(['--case', '-', '--output', '-', '--build-dir', '-', '--order', ','.join(map(str, range(10)))])
    nothing, press, every = origin.neutral(), origin.pad(('B',)), {1, 4}
    over = R.Place(origin, 82, 104, -1, press)
    with R.RouteSession(args.executable.resolve(), args.asset_root.resolve(), origin) as session, \
            F.S.World(session, ticks=300, calibrate=False) as world:
        beam = F.Beam(session, world, (), flags, F.Vocabulary(len(F.BUTTONS) * len(F.STICKS)), lambda row: None, list(range(10)))
        beam.promising = 0.0
        broken = lambda state: {slot for slot in range(10) if state['broken_targets'] >> slot & 1}

        def children(path, owed):
            beam.seen, root = set(), world.root.keep(path)
            try:
                root.state['owed'] = owed
                fresh, _ = beam.expand([F.Node(None, None, root, root.state)], root.state['tick'] + 1)
                ends = beam.settle(fresh)
                # (Of each roll the child nearest to where he goes with the stick let go.)
                near, plain = {}, root.branches([(nothing,)])[0]['position']
                apart = lambda state: abs(state['position'][0] - plain[0]) + abs(state['position'][1] - plain[1])
                for fine, (_, pad, state, _, _) in fresh.items():
                    if state['roll'] not in near or apart(state) < apart(near[state['roll']][1]):
                        near[state['roll']] = pad, state, ends[fine]
                return list(near.values())
            finally:
                root.close()

        start = (nothing,) * 130 + (over,)
        with world.root.keep(start) as held:
            single = [broken(end) for end in held.branches([(beam.pads[beam.plain * look],) * 88 for look in range(1, beam.site.options + 1)]) if end]
        assert set().union(*single) >= every and not any(every <= one for one in single), single
        (_, _, ends), = children(start, {})
        assert any(every <= broken(end) for end in ends), 'the press is worth both'
        ways, most = [(start, {})], 0
        for _ in range(66):
            ways = [(path + (beam.pads[pad],), state['owed']) for path, owed in ways for pad, state, _ in children(path, owed)]
            most = max(most, len(ways))
        found = [path for path, _ in ways if every <= broken(world.root.branches([path + (nothing,) * 26])[0])]
        assert found, 'and the search has the breath that breaks them'
        assert most <= 24, 'of few states'
        beam.steered = 0
        far = (nothing,) * 130 + (R.Place(origin, -100, 200, -1, press),) + (nothing,) * 21
        children(far, {})
        assert beam.steered == 0, 'a puff out of reach of every target asks for nothing'
        return {'most': most, 'all': len(found)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--report', type=Path, help="where the gate keeps this run's result")
    args = parser.parse_args()
    check_names()
    check_vocabulary()
    check_exchange()
    check_cells()
    check_standing()
    check_free()
    check_band()
    check_safe()
    check_whole()
    check_whole_share()
    check_flown()
    check_hold()
    check_slings()
    check_full()
    check_whole_sided()
    check_joint()
    origin = R.completing_origin('fox')
    if origin is None:
        print('skip: qualified Fox case missing')
        return 0
    with R.RouteSession(args.executable.resolve(), args.asset_root.resolve(), origin) as session:
        result = session.run(origin.recorded, full=False)
        assert result.stop_reason == 'completed'
        whole = origin.recorded.pads[:result.ticks]
    sideways = check_sideways(origin, args, whole)
    steered, breath, dropped, beside = check_steered(args), check_breath(args), check_drop(args), check_drop_steered(args)
    waits, climbs = check_waits(args), check_climbs(args)
    tethers = check_tether(args)
    with tempfile.TemporaryDirectory() as folder:
        report = check_search(origin, args, whole, Path(folder))
    report = {**report, 'jumps': sideways, 'drop': dropped, 'drop_steered': beside, 'waits': waits, 'climbs': climbs, 'steered': steered, 'breath': breath, 'tethers': tethers, 'passed': True}
    print(json.dumps(report))
    if args.report:
        args.report.write_text(json.dumps(report) + '\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
