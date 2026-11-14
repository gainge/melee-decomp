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
fighter's state, the first to reach a cell keeps it, and the frontier is cut
to a beam. All of a tick's requests go out before any reply is read
(route.exchange), so the snapshots run on every core at once and one process
directs them.

The cut needs an order of merit among states of one tick. The route's own
order of targets gives the stages (how many of its leading targets are
broken), and within a stage a state's merit is its guide distance to the
stage's target a few ticks on at its velocity (geometry.Guide, built along
the route so it sees what the route's breaks open). A beam cut on distance
alone fills with one idea's variants (the same jump drifted a little more or
less), so states are first grouped by what the fighter is doing (motion,
phase, facing, jumps left, the sign of its velocity, the targets broken) and
each group keeps only its few best. A stage is carried for some ticks after
the next is first reached: the first state through a target is seldom the
one best placed for the target after it, and the later ones compete in the
next stage on its own terms.

The route's own states stay in the frontier whatever the cut says, so the
search completes no later than the route. Targets broken out of the route's
order are kept (they are part of the cell) and count when their turn comes.

Trying every pad from every state is mostly waste: mid-animation nothing but
the stick matters, and often nothing at all. Which pads can differ is
learned as the search goes (Vocabulary): states are sorted into kinds by
what decides it (motion, frame, airborne, falling, jumps, buttons held), a
kind's first expansions try everything, and pads whose children have always
shared a cell become one choice. One effect is in no cell: a shield press in
the ticks before an aerial lands halves the landing. The search presses it
on alternate ticks of every aerial, as a player would.

The route written is a native prediction like any other.
"""
import argparse
import json
import math
import pickle
import random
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
# ftCo_MS_* whose animation frame changes nothing the fighter can do: standing, walking, running, jumping,
# falling and crouching. Told apart by frame, a fighter waiting in place would be a new state every tick.
FREE = frozenset((14, 15, 16, 17, 21, *range(25, 38), 40))
AERIALS = range(65, 70)
COMPLETED = 6
POSITION, VELOCITY = 1.0, 0.25    # the fine cell's grain, in stage units and units per tick
AHEAD = 4.0                       # ticks of its velocity a state is judged ahead of itself
OFF_GRID = 20.0                   # added to a straight line where the guide has no path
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
    expansions try every pad; pads whose children shared a cell every time
    are one choice from then on, the first of them. A kind is tried whole
    again now and then, which can only split choices further."""
    LEARN, AGAIN = 3, 0.02

    def __init__(self, pads, seed=0):
        self.pads, self.known, self.random = pads, {}, random.Random(seed)

    def choose(self, key):
        """The pads to try, or None for all of them (the expansion is then learned from)."""
        entry = self.known.get(key)
        if entry is None or entry[0] < self.LEARN or self.random.random() < self.AGAIN:
            return None
        return entry[2]

    def learn(self, key, cells):
        """`cells`: the child cell of every pad from one state of the kind, None for a pad that ends the run."""
        entry = self.known.setdefault(key, [0, [0] * self.pads, None])
        ranks = {}
        entry[1] = [ranks.setdefault(pair, len(ranks)) for pair in zip(entry[1], cells)]
        entry[0] += 1
        first = {}
        for pad, label in enumerate(entry[1]):
            first.setdefault(label, pad)
        entry[2] = sorted(first.values())

    def save(self, path):
        path.write_bytes(pickle.dumps({'pads': self.pads, 'known': self.known}))

    def load(self, path):
        """What an earlier search of the same fighter learned: kinds are the fighter's, not the course's."""
        kept = pickle.loads(path.read_bytes())
        if kept['pads'] == self.pads:
            self.known = kept['known']


class Node:
    """A frontier state: its snapshot, and the pad that made it from its parent."""
    __slots__ = ('parent', 'pad', 'snapshot', 'state', 'held', 'stall', 'route')

    def __init__(self, parent, pad, snapshot, state, held=0, stall=0, route=None):
        self.parent, self.pad, self.snapshot, self.state = parent, pad, snapshot, state
        # `held`: the button of its pad, since a press is read on its edge. `stall`: ticks its cell has not
        # changed (a hit's freeze), without which the frozen state would lose its cell to itself.
        # `route`: for the route's own states, the route tick they stand at.
        self.held, self.stall, self.route = held, stall, route

    def pads(self):
        out, node = [], self
        while node.parent is not None:
            out.append(node.pad)
            node = node.parent
        return out[::-1]


def breaks_of(snapshot, pads):
    """A route's order of targets and the tick each breaks at, walked on `snapshot` (which is spent)."""
    order, ticks, mask = [], [], snapshot.state['broken_targets']
    for tick, pad in enumerate(pads, 1):
        state = snapshot.step((pad,))
        new = state['broken_targets'] & ~mask
        for slot in range(new.bit_length()):
            if new >> slot & 1:
                order.append(slot)
                ticks.append(tick)
        mask = state['broken_targets']
        if state['terminal']:
            break
    return order, ticks


class Beam:
    def __init__(self, session, world, pads, args, vocabulary, log):
        self.session, self.world, self.route, self.args, self.vocabulary, self.log = session, world, pads, args, vocabulary, log
        origin = session.origin
        base = S.Actions(origin, 'full')
        self.pads = [base.pad(buttons, stick) for buttons in BUTTONS for stick in STICKS]
        with world.root.keep() as walker:
            # Along the route: what its breaks open or close is in no neutral run.
            self.guide = S.Guide.along(walker, pads, world.track, world.guide)
        with world.root.keep() as walker:
            self.order, self.breaks = breaks_of(walker, pads)
        self.expansions = 0

    def stage(self, mask):
        for index, slot in enumerate(self.order):
            if not mask >> slot & 1:
                return index
        return len(self.order)

    def merit(self, state, stage):
        """Guide distance to the stage's target from where the state will be shortly; less is better."""
        if stage == len(self.order):
            return 0.0      # every target is broken; the course ends on a later tick
        x, y = state['position']
        vx, vy = state['velocity']
        slot, tick = self.order[stage], state['tick']
        distance = self.guide.distance(slot, x + AHEAD * vx, y + AHEAD * vy, tick)
        if distance is None:
            distance = self.guide.distance(slot, x, y, tick)
        if distance is None:
            tx, ty = self.world.track[min(tick, len(self.world.track) - 1)][slot]
            distance = math.hypot(tx - x, (ty - y) * (G.UPWARD if ty > y else 1.0)) + OFF_GRID
        return distance

    def expand(self, frontier, tick):
        """Every frontier state's children by the pads worth trying: {fine cell: (parent, pad, state, held, stall)},
        the first to reach a cell keeping it, and the first child that completes the course, if any."""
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
            requests.append((node.snapshot, R.branch_request(origin, [(self.pads[pad],) for pad in chosen]), len(chosen)))
            asked.append((node, key, chosen, whole))
        fresh, done = {}, None
        for (node, key, chosen, whole), replies in zip(asked, R.exchange(requests, 'branch')):
            self.expansions += len(chosen)
            states = [None if reply['child_status'] else state for reply, state in replies]
            cells = [None if state is None else physical(state) for state in states]
            if whole:
                self.vocabulary.learn(key, cells)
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
                fine = hash((cell, held, stall))
                if fine not in self.seen and fine not in fresh:
                    fresh[fine] = (node, pad, state, held, stall)
        return fresh, done

    def cut(self, fresh, depth):
        """The children kept: per stage, each niche's best few, then the best of those."""
        staged = {}
        for fine, (_, _, state, _, _) in fresh.items():
            stage = self.stage(state['broken_targets'])
            if stage not in self.first:
                self.first[stage] = depth
                self.log({'event': 'stage', 'stage': stage, 'depth': depth, 'tick': state['tick'],
                          'route': self.breaks[stage - 1] if stage else 0})
            later = self.first.get(stage + 1)
            if later is not None and depth > later + self.args.delta:
                continue
            staged.setdefault(stage, {}).setdefault(niche(state), []).append((self.merit(state, stage), fine))
        chosen = []
        for niches in staged.values():
            picked = []
            for members in niches.values():
                members.sort()
                picked += members[:self.args.per]
            picked.sort()
            chosen += picked[:self.args.beam]
        return [fine for _, fine in chosen], {stage: sum(len(members) for members in niches.values())
                                              for stage, niches in staged.items()}

    def keep(self, frontier, fresh, chosen):
        """The next frontier: a snapshot per chosen child, forked from its parent, and the route's own next state."""
        origin, pool = self.session.origin, self.session.snapshot_pool()
        families = {}
        for fine in chosen:
            node, pad, state, held, stall = fresh[fine]
            self.seen.add(fine)
            families.setdefault(id(node), (node, []))[1].append((self.pads[pad], state, held, stall, None))
        for node in frontier:
            if node.route is not None and node.route < len(self.route):
                families.setdefault(id(node), (node, []))[1].append((self.route[node.route], None, 0, 0, node.route + 1))
        out, families = [], list(families.values())
        for start in range(0, len(families), KEEPS):
            part = families[start:start + KEEPS]
            requests = [(node.snapshot, b''.join(R.keep_request(origin, (pad,)) for pad, *_ in children), len(children))
                        for node, children in part]
            for (node, children), replies in zip(part, R.exchange(requests, 'kept')):
                for (pad, state, held, stall, route), (reply, _) in zip(children, replies):
                    if not reply['pid']:
                        continue
                    snapshot = pool.accept(reply['pid'], self.session)
                    if route is not None:
                        self.seen.add(hash((physical(snapshot.state), 0, 0)))
                    out.append(Node(node, pad, snapshot, snapshot.state if state is None else state, held, stall, route))
        return out

    def run(self, start=0):
        """The pads of a route found to complete sooner than the route's own, or None."""
        args, pads = self.args, self.route
        root = self.world.root.keep(pads[:start])
        frontier = [Node(None, None, root, root.state, route=start)]
        self.seen, self.first, done = set(), {self.stage(root.state['broken_targets']): 0}, None
        started = time.perf_counter()
        try:
            for depth in range(1, len(pads) - start):
                fresh, done = self.expand(frontier, start + depth)
                if done is not None or time.perf_counter() - started > args.minutes * 60:
                    break
                chosen, counts = self.cut(fresh, depth)
                kept = self.keep(frontier, fresh, chosen)
                for node in frontier:
                    node.snapshot.close()
                    node.snapshot = None
                frontier = kept
                if depth % args.report == 0:
                    self.log({'event': 'tick', 'depth': depth, 'frontier': len(frontier), 'children': counts,
                              'expansions': self.expansions, 'kinds': len(self.vocabulary.known),
                              'seconds': round(time.perf_counter() - started, 1)})
        finally:
            for node in frontier:
                if node.snapshot is not None:
                    node.snapshot.close()
        if done is None:
            return None
        node, pad = done
        return tuple(pads[:start]) + tuple(node.pads()) + (self.pads[pad],)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--case', type=Path, required=True, help="the origin's case.json")
    parser.add_argument('--route', type=Path, required=True, help='a completing route: its order is followed')
    parser.add_argument('--output', type=Path, required=True, help='the route found, written when it is sooner')
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--beam', type=int, default=1500, help='states kept per stage and tick')
    parser.add_argument('--per', type=int, default=6, help='states kept per niche')
    parser.add_argument('--delta', type=int, default=14, help='ticks a stage is carried after the next is first reached')
    parser.add_argument('--from-tick', type=int, default=0, help="the route's tick to search from; its inputs before are kept")
    parser.add_argument('--vocabulary', type=Path, help="a file of pad choices learned for this fighter, read and written")
    parser.add_argument('--track-ticks', type=int, default=1500, help='ticks of the neutral run the guide samples')
    parser.add_argument('--minutes', type=float, default=600.0)
    parser.add_argument('--report', type=int, default=20, help='ticks between progress rows')
    parser.add_argument('--seed', type=int, default=0)
    args = parser.parse_args(argv)
    origin = R.Origin(args.case.resolve())
    rows = args.output.with_suffix('.log.jsonl').open('w')

    def log(row):
        rows.write(json.dumps(row) + '\n')
        rows.flush()

    with R.RouteSession((args.build_dir / 'scene-start-probe').resolve(), args.asset_root.resolve(), origin) as session:
        pads = R.load_route(args.route, origin).pads
        cold = session.run(R.Route(origin.id, pads), full=False)
        require(cold.stop_reason == 'completed' and cold.ticks == len(pads), 'the route does not complete on its last tick')
        vocabulary = Vocabulary(len(BUTTONS) * len(STICKS), args.seed)
        if args.vocabulary is not None and args.vocabulary.exists():
            vocabulary.load(args.vocabulary)
        with S.World(session, ticks=args.track_ticks, calibrate=False) as world:
            beam = Beam(session, world, pads, args, vocabulary, log)
            log({'event': 'start', 'route': str(args.route), 'ticks': len(pads), 'frames': cold.match_frames,
                 'order': beam.order, 'breaks': beam.breaks, 'executable_sha256': session.executable_sha256,
                 'args': {key: str(value) for key, value in vars(args).items()}})
            started = time.perf_counter()
            found = beam.run(args.from_tick)
        if args.vocabulary is not None:
            vocabulary.save(args.vocabulary)
        ticks, frames = len(pads), cold.match_frames
        if found is not None and len(found) < len(pads):
            result = session.run(R.Route(origin.id, found), full=False)
            require(result.stop_reason == 'completed' and result.ticks == len(found), 'the route found does not replay')
            args.output.write_text(json.dumps(R.Route(origin.id, found).to_json()))
            ticks, frames = len(found), result.match_frames
        log({'event': 'end', 'ticks': ticks, 'frames': frames, 'was': len(pads), 'stages': beam.first,
             'expansions': beam.expansions, 'seconds': round(time.perf_counter() - started, 1)})
    rows.close()
    return ticks


if __name__ == '__main__':
    main()
