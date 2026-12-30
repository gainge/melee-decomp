#!/usr/bin/env python3
"""Whole-course episodes on one pairing, for refining routes in policy space.

Input-space refinement (trim.py, shortcuts.py, reorder.py) edits a route and
must replay its suffix open loop, so an edit that shifts the fighter by a
fraction of a unit desyncs everything after it. A closed-loop policy has no
suffix to desync: an episode that starts at any state of a known completing
route and finishes the course sooner than that route does from there is, with
the route's prefix, a faster complete route. Training episodes are therefore
also search trials, and nothing in the loop needs a reviewer.

A *lineage* is a completing route that episodes start along. An episode forks
from the lineage at a sampled tick and runs to the last break, a death or its
deadline (the lineage's own remaining time, stretched). A completion that ends
before the lineage's length is reported whole, as pads from the origin, so the
trainer can cold-run it and make it the lineage.

Reward has one currency at every granularity: ticks until the course is
complete. Per decision of `dt` ticks it is -dt/UNIT plus the change of the
potential phi = -(targets left) - (clipped time to one of them), undiscounted.
Every completion ends at phi = 0, so the shaping moves exploration and never the
ranking of completing episodes: among them the return is the start's phi minus
the ticks taken. A death or deadline pays the time left to the deadline plus a
margin, so no failure outranks a completion and dying is never the cheap way out.

Target order is its own layer (`Config.goals`). Shaped toward the nearest
target, a policy inherits a nearest-neighbour order and the order of whatever
route it started along, and leaves either only by accident. With goals on, the
policy names the target it pursues whenever it has none: a decision that takes
no time, after which phi measures distance to that target until it breaks. The
choice is paid in the same currency (phi with no goal measures the nearest
target, so naming a farther one costs potential that the approach returns), and
the telescoping sum is unchanged, so the order is learned from time to finish
alone. Breaking another target on the way keeps the goal.

An episode can only replace its lineage by finishing the whole remaining course
sooner in one piece, so once a lineage's tail is polished its head stops
moving: a better head must also match the tail. The *frontier* (`Frontier`,
`Config.frontier_share`) lets segments improve separately. It keeps early
arrivals at each (broken set, last broken target), from any episode, as start
states; an episode that starts there carries the ticks its entry saved and has
only the rest of the course to play. The trainer ranks entries by arrival tick
plus the critic's time to finish, which is where a value of the remaining
course selects among states. The earliest arrival is not the best one (it may
be falling to its death, or have spent the jump the next target needs), so
workers also offer a sample of the arrivals shortly after it.

The observation is specific to one pairing by design (absolute position, tick
and every target's offset), since a policy that overfits its course is the
goal here; the fighter's motion id is returned beside it for an embedding.
Nothing here is evidence: a route this finds is a prediction until a capture
matches it.

`Shards` runs episodes in worker processes, each with its own route server and
snapshots, so stepping scales with cores instead of one Python driver.
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
import gc
import math
import multiprocessing as mp
import random
import traceback

import numpy as np

import route as R
import rl_env as E
import sim as S
import techniques as T
from dtm_intake import require

# The C-stick is cleared in single-player input, so its presses do nothing here.
PRESSES = tuple(p for p in E.PRESSES_V3 if p not in S.CSTICK)
STICKS = tuple(sorted(T.STICKS)) + tuple(T.SHIELD_DROP)
WAITS = E.WAITS
TARGETS = 10
SIZES = (len(PRESSES), len(STICKS), len(WAITS), TARGETS)      # the last head names a goal
ACTION_SCHEMA = 'btt.course-actions.v2'
_PRESS_V3 = tuple(E.PRESSES_V3.index(p) for p in PRESSES)
_STICK_V3 = tuple(E.STICKS_V3.index(s) for s in STICKS)

UNIT = 300.0              # ticks per reward unit; one break's bonus is worth this many
SPEED = 2.0               # nominal units per tick, for the distance term of phi
FAIL_MARGIN = 1.0
ANCHOR = 32               # ticks between a lineage's parked snapshots
MOTIONS = 512             # motion ids are clipped below this for the embedding
HELD = ('A', 'B', 'X', 'L')
FIGHTER_NAMES = ('x', 'y', 'vx', 'vy', 'facing', 'airborne', 'on_platform', 'jumps_used', 'can_wall_jump', 'wall',
                 'wall_jumps_used', 'input_disabled', 'allow_interrupt', 'anim_frame', 'jumpsquat', 'percent')
OBSERVATION_NAMES = (FIGHTER_NAMES + tuple(f'held_{b}' for b in HELD)
                     + tuple(f'target_{s}_{n}' for s in range(TARGETS) for n in ('left', 'dx', 'dy'))
                     + ('remaining', 'tick', 'time_left')
                     + tuple(f'goal_{s}' for s in range(TARGETS)) + ('goal_dx', 'goal_dy', 'need_goal'))
OBSERVATION_SCHEMA = 'btt.course-observation.v2'
LEFT_COLUMNS = tuple(OBSERVATION_NAMES.index(f'target_{s}_left') for s in range(TARGETS))
NEED_GOAL = OBSERVATION_NAMES.index('need_goal')
NO_GOAL = -1


@dataclass(frozen=True)
class Config:
    case: str                       # the origin's case.json
    executable: str
    asset_root: str
    stretch: float = 1.25           # deadline: the lineage's remaining ticks times this, plus slack
    slack: int = 120
    spawn_share: float = 0.05       # episodes started at the lineage's first tick
    shaping: float = 1.0            # weight of phi's distance term (0: break bonus only)
    goals: bool = True              # the policy names the target it pursues
    frontier_share: float = 0.0     # episodes started at a frontier entry, once there are any
    track_ticks: int = 6000


@dataclass
class Episode:
    snap: R.Snapshot
    lineage: int
    prefix: tuple                   # the lineage's pads up to the start
    pads: list
    tick: int
    deadline: int
    phi: float
    mask: int
    started: int = 0
    ret: float = 0.0
    goal: int = NO_GOAL
    frontier: bool = False          # started at a frontier entry
    seen: int = 0                   # the broken set at the last decision


def standing(state, track):
    """The unbroken targets' positions at the state's tick, by slot."""
    targets = track[max(0, min(state['tick'], len(track)) - 1)]
    return {slot: at for slot, at in targets.items() if not state['broken_targets'] >> slot & 1}


def potential(state, track, shaping, goal=NO_GOAL):
    """phi: minus the targets left, minus the clipped time to the goal (the nearest without one)."""
    left = state['remaining_targets']
    if not left:
        return 0.0
    x, y = state['position']
    targets = standing(state, track)
    if goal in targets:
        distance = math.hypot(targets[goal][0] - x, targets[goal][1] - y)
    else:
        distance = min(math.hypot(tx - x, ty - y) for tx, ty in targets.values())
    return -left - shaping * min(1.0, distance / SPEED / UNIT)


def observation(state, track, previous, deadline, goal=NO_GOAL, need_goal=False):
    x, y = state['position']
    vx, vy = state['velocity']
    out = [x / 100, y / 100, vx / 4, vy / 4, state['facing'], state['ground_or_air'], state['on_platform'],
           state['jumps_used'] / 2, state['can_wall_jump'], state['wall'], state['wall_jumps_used'],
           state['input_disabled'], state['allow_interrupt'], min(state['anim_frame'], 120) / 60,
           state['jumpsquat'] / 8, state['percent'] / 100]
    out += [float(previous is not None and S.pressed(previous, b)) for b in HELD]
    targets = standing(state, track)
    for slot in range(TARGETS):
        if slot in targets:
            tx, ty = targets[slot]
            out += [1.0, (tx - x) / 100, (ty - y) / 100]
        else:
            out += [0.0, 0.0, 0.0]
    out += [state['remaining_targets'] / 10, state['tick'] / 1000, (deadline - state['tick']) / 1000]
    out += [float(slot == goal) for slot in range(TARGETS)]
    out += [(targets[goal][0] - x) / 100, (targets[goal][1] - y) / 100] if goal in targets else [0.0, 0.0]
    out.append(float(need_goal))
    return out


def deadline_for(config, length, tick):
    """The tick by which an episode started at `tick` must finish a course its lineage finishes at `length`."""
    return min(R.MAX_TICKS - max(WAITS), tick + math.ceil((length - tick) * config.stretch) + config.slack)


def last_broken(state):
    return int(state['break_order'][-1], 16) - 1


class Frontier:
    """One worker's view of the frontier: entries the trainer chose (by state
    hash, each the route to its arrival as pad hex) with their sampling weights,
    and snapshots parked at the entries episodes have started from."""
    PARKED = 48
    LATE = 60               # ticks after a key's earliest arrival in which later ones are still sampled
    LATE_SHARE = 0.05

    def __init__(self, world):
        self.world, self.entries, self.ids, self.weights = world, {}, [], []
        self.earliest = {}              # the earliest arrival tick seen per key, here or anywhere
        self.parked = OrderedDict()     # id -> (pads, snapshot)

    def offer(self, key, tick, rng):
        """Whether to report an arrival: the earliest this worker knows for its
        key, or a sample of those within LATE ticks of it."""
        earliest = self.earliest.get(key, R.MAX_TICKS)
        if tick < earliest:
            self.earliest[key] = tick
            return True
        return tick < earliest + self.LATE and rng.random() < self.LATE_SHARE

    def update(self, new, ids, weights):
        for name, key, tick, route in new:
            self.entries[name] = (tick, route)
            self.earliest[key] = min(tick, self.earliest.get(key, tick))
        live = set(ids)
        for name in [name for name in self.entries if name not in live]:
            del self.entries[name]
            if name in self.parked:
                self.parked.pop(name)[1].close()
        self.ids, self.weights = list(ids), list(weights)

    def fork(self, rng):
        """A sampled entry's (tick, pads, fresh snapshot)."""
        name = rng.choices(self.ids, self.weights)[0]
        tick, route = self.entries[name]
        if name not in self.parked:
            pads = pads_of(route)
            self.parked[name] = (pads, self.world.root.keep(pads))
            while len(self.parked) > self.PARKED:
                self.parked.popitem(last=False)[1][1].close()
        self.parked.move_to_end(name)
        pads, snapshot = self.parked[name]
        return tick, pads, snapshot.keep()

    def close(self):
        for _, snapshot in self.parked.values():
            snapshot.close()


class Lineage:
    """A completing route with snapshots parked along it for episode starts."""

    def __init__(self, world, pads, every=ANCHOR):
        self.world, self.pads, self.anchors, self.every = world, (), [], every
        self.replace(pads)

    def replace(self, pads):
        """Adopt a route, keeping the snapshots of the prefix it shares."""
        pads = tuple(pads)
        shared = 0
        while shared < min(len(pads), len(self.pads)) and pads[shared] == self.pads[shared]:
            shared += 1
        keep = 1 + shared // self.every if self.anchors else 0
        for anchor in self.anchors[keep:]:
            anchor.close()
        self.anchors, self.pads = self.anchors[:keep], pads
        if not self.anchors:
            self.anchors.append(self.world.root.keep())
        while len(self.anchors) * self.every < len(pads):
            at = (len(self.anchors) - 1) * self.every
            self.anchors.append(self.anchors[-1].keep(pads[at:at + self.every]))

    def fork(self, tick):
        anchor = min(tick // self.every, len(self.anchors) - 1)
        return self.anchors[anchor].keep(self.pads[anchor * self.every:tick])

    def close(self):
        for anchor in self.anchors:
            anchor.close()


class CourseEnv:
    """Episodes of one worker: one route server, its lineages and `count` slots."""

    def __init__(self, config, lineages, count, seed):
        self.config, self.rng = config, random.Random(seed)
        self.origin = R.open_start(config.case)
        self.session = R.RouteSession(config.executable, config.asset_root, self.origin)
        self.world = S.World(self.session, ticks=config.track_ticks, calibrate=False, geometry=False)
        self.base = self.world.root.tick
        self.actions = E.ActionsV3(self.origin)
        self.lineages = [Lineage(self.world, pads) for pads in lineages]
        self.frontier, self.found = Frontier(self.world), []
        self.episodes = [self.start() for _ in range(count)]
        self.native_stops = 0

    def close(self):
        for episode in self.episodes:
            episode.snap.close()
        for lineage in self.lineages:
            lineage.close()
        self.frontier.close()
        self.world.close()
        self.session.close()

    def start(self):
        if self.frontier.ids and self.rng.random() < self.config.frontier_share:
            # A frontier episode races the shortest lineage, the route it would replace.
            index = min(range(len(self.lineages)), key=lambda i: len(self.lineages[i].pads))
            length = len(self.lineages[index].pads)
            tick, prefix, snap = self.frontier.fork(self.rng)
            if tick < length - 1:
                return self.episode(snap, index, prefix, tick, length, frontier=True)
            snap.close()                # the entry predates a lineage that now finishes sooner
        index = self.rng.randrange(len(self.lineages))
        lineage = self.lineages[index]
        length = len(lineage.pads)
        tick = 0 if self.rng.random() < self.config.spawn_share else self.rng.randrange(length - 1)
        return self.episode(lineage.fork(tick), index, lineage.pads[:tick], tick, length)

    def episode(self, snap, index, prefix, tick, length, frontier=False):
        state = snap.state
        return Episode(snap, index, prefix, [], state['tick'], self.base + deadline_for(self.config, length, tick),
                       potential(state, self.world.track, self.config.shaping), state['broken_targets'],
                       started=state['tick'], frontier=frontier, seen=state['broken_targets'])

    def arrival(self, episode, state):
        """Offer the state after a break to the frontier: the route to it, and
        the observation and potential an episode started there would begin with."""
        key = (state['broken_targets'], last_broken(state))
        tick = state['tick'] - self.base
        if not self.frontier.offer(key, tick, self.rng):
            return
        length = min(len(lineage.pads) for lineage in self.lineages)
        pads = episode.prefix + tuple(episode.pads)
        self.found.append({
            'id': state['hash'], 'key': key, 'tick': tick, 'route': ''.join(pad.hex() for pad in pads),
            'observation': observation(state, self.world.track, pads[-1], self.base + deadline_for(self.config, length, tick),
                                       NO_GOAL, self.config.goals),
            'motion': min(max(state['motion_id'], 0), MOTIONS - 1),
            'phi': potential(state, self.world.track, self.config.shaping)})

    def needs_goal(self, episode):
        # The last break can precede the terminal tick, leaving nothing to name.
        return self.config.goals and episode.goal == NO_GOAL and episode.snap.state['remaining_targets'] > 0

    def observe(self):
        rows, motions = [], []
        for episode in self.episodes:
            previous = episode.pads[-1] if episode.pads else episode.prefix[-1] if episode.prefix else None
            rows.append(observation(episode.snap.state, self.world.track, previous, episode.deadline,
                                    episode.goal, self.needs_goal(episode)))
            motions.append(min(max(episode.snap.state['motion_id'], 0), MOTIONS - 1))
        return np.asarray(rows, np.float32), np.asarray(motions, np.int64)

    def step(self, actions):
        """One decision per episode. Returns (observations, motions, rewards,
        dones, finished, found): a finished episode is replaced, its observation the
        new episode's first, `finished` holds one summary per ended episode
        (with the whole route as pad hex when it beat its lineage) and `found`
        the arrivals offered to the frontier. An episode
        that needs a goal takes the action's goal and no time; any other takes
        its press, stick and wait."""
        held = []
        for episode, (press, stick, wait, goal) in zip(self.episodes, actions):
            if self.needs_goal(episode):
                held.append(None)
                continue
            previous = episode.pads[-1] if episode.pads else episode.prefix[-1] if episode.prefix else None
            pads = self.actions.pads(_PRESS_V3[press], _STICK_V3[stick], wait, previous)
            episode.snap.send_step(pads, self.world.binary)
            held.append(pads)
        rewards, dones, finished = np.zeros(len(held), np.float32), np.zeros(len(held), np.bool_), []
        for i, (episode, pads) in enumerate(zip(self.episodes, held)):
            if pads is None:
                state = episode.snap.state
                targets = standing(state, self.world.track)
                x, y = state['position']
                # A goal that is not standing (a trainer masks those) falls back to the nearest.
                goal = int(actions[i][3])
                episode.goal = goal if goal in targets else min(
                    targets, key=lambda slot: math.hypot(targets[slot][0] - x, targets[slot][1] - y))
                phi = potential(state, self.world.track, self.config.shaping, episode.goal)
                rewards[i] = phi - episode.phi
                episode.phi, episode.ret = phi, episode.ret + rewards[i]
                continue
            try:
                state = episode.snap.receive_step()
            except R.RouteExecutionError:
                # A native stop (an unported or excluded path): the episode fails where it stood.
                self.native_stops += 1
                state = dict(episode.snap.state, terminal=True)
            dt = state['tick'] - episode.tick
            episode.pads += pads[:dt]
            episode.tick = state['tick']
            completed = bool(state['terminal']) and state['remaining_targets'] == 0
            late = state['tick'] >= episode.deadline
            reward = -dt / UNIT
            if completed:
                phi = 0.0
            elif state['terminal'] or late:
                phi = episode.phi           # a failure keeps its potential: only its time and penalty count
                reward -= max(0, episode.deadline - state['tick']) / UNIT + FAIL_MARGIN
            else:
                if episode.goal != NO_GOAL and state['broken_targets'] >> episode.goal & 1:
                    episode.goal = NO_GOAL
                phi = potential(state, self.world.track, self.config.shaping, episode.goal)
                if self.config.frontier_share and state['broken_targets'] != episode.seen:
                    self.arrival(episode, state)
                episode.seen = state['broken_targets']
            reward += phi - episode.phi
            episode.phi, episode.ret = phi, episode.ret + reward
            rewards[i] = reward
            if completed or state['terminal'] or late:
                dones[i] = True
                lineage = self.lineages[episode.lineage]
                end = state['tick'] - self.base
                summary = {'lineage': episode.lineage, 'start': len(episode.prefix), 'end': end,
                           'completed': completed, 'death': bool(state['terminal']) and not completed,
                           'broken': bin(state['broken_targets'] & ~episode.mask).count('1'),
                           'left': state['remaining_targets'], 'order': state['break_order'], 'return': episode.ret,
                           'ticks': state['tick'] - episode.started, 'frontier': episode.frontier, 'route': None}
                if completed and end < len(lineage.pads):
                    summary['route'] = ''.join(p.hex() for p in episode.prefix + tuple(episode.pads))
                finished.append(summary)
                episode.snap.close()
                self.episodes[i] = self.start()
            else:
                episode.snap.state = state
        observations, motions = self.observe()
        found, self.found = self.found, []
        return observations, motions, rewards, dones, finished, found


def pads_of(text):
    return tuple(R.Pad.from_hex(text[i:i + 16]) for i in range(0, len(text), 16))


def _serve(pipe, make, config, payload, count, seed):
    env = None
    try:
        env = make(config, payload, count, seed)
        pipe.send(('ready', env.observe()))
        while True:
            command, value = pipe.recv()
            if command == 'step':
                pipe.send(('stepped', env.step(value)))
            elif command == 'lineage':
                index, text = value
                env.lineages[index].replace(pads_of(text))
                pipe.send(('adopted', env.native_stops))
            elif command == 'frontier':
                env.frontier.update(*value)
                pipe.send(('ranked', len(env.frontier.entries)))
            elif command == 'call':
                method, arguments = value
                pipe.send(('called', getattr(env, method)(*arguments)))
            elif command == 'close':
                break
    except (EOFError, KeyboardInterrupt):
        pass
    except BaseException:
        pipe.send(('error', traceback.format_exc()))
    finally:
        if env is not None:
            env.close()


def course(config, lineages, count, seed):
    return CourseEnv(config, [pads_of(text) for text in lineages], count, seed)


class Shards:
    """Environments in worker processes, stepped as one batch. `make(config,
    payload, count, seed)` builds one worker's environment (CourseEnv over
    lineages given as pad hex unless told otherwise). With `each`, `config` and
    `payload` are lists with one entry per worker, so workers can run
    different courses. Every summary and arrival a step returns carries its
    worker's index."""

    def __init__(self, config, payload, workers, envs_per_worker, seed=0, make=course, each=False):
        context = mp.get_context('fork')
        # A worker's collector would otherwise walk the trainer's whole heap (a tour's tables with every
        # route) and so copy it: a gigabyte per worker on four courses.
        gc.collect()
        gc.freeze()
        self.pipes, self.processes, self.per = [], [], envs_per_worker
        for w in range(workers):
            ours, theirs = context.Pipe()
            given = (config[w], payload[w]) if each else (config, payload)
            process = context.Process(target=_serve, daemon=True,
                                      args=(theirs, make, *given, envs_per_worker, seed * 1000 + w))
            process.start()
            theirs.close()
            self.pipes.append(ours)
            self.processes.append(process)
        first = [self._receive(pipe, 'ready') for pipe in self.pipes]
        self.observations = np.concatenate([f[0] for f in first])
        self.motions = np.concatenate([f[1] for f in first])
        self.count, self.forced = len(self.motions), None

    @staticmethod
    def _receive(pipe, expected):
        kind, value = pipe.recv()
        if kind == 'error':
            raise RuntimeError(f'course worker failed:\n{value}')
        require(kind == expected, f'course worker replied {kind}, expected {expected}')
        return value

    def step(self, actions):
        for w, pipe in enumerate(self.pipes):
            pipe.send(('step', actions[w * self.per:(w + 1) * self.per]))
        parts = [self._receive(pipe, 'stepped') for pipe in self.pipes]
        self.observations = np.concatenate([p[0] for p in parts])
        self.motions = np.concatenate([p[1] for p in parts])
        finished = [dict(summary, worker=w) for w, p in enumerate(parts) for summary in p[4]]
        found = [dict(arrival, worker=w) for w, p in enumerate(parts) for arrival in p[5]]
        # An environment that overrode decisions says which it took instead (a seventh part: per slot the
        # press, stick and wait, -1 where it took the one sent, or -2 where it took none of its own): what a trainer must learn from is the decision made, not the one sent.
        self.forced = np.concatenate([p[6] for p in parts]) if len(parts[0]) > 6 else None
        return (self.observations, self.motions, np.concatenate([p[2] for p in parts]),
                np.concatenate([p[3] for p in parts]), finished, found)

    def adopt(self, index, text):
        """Make a route (pad hex) lineage `index` in every worker; returns their native stops so far."""
        for pipe in self.pipes:
            pipe.send(('lineage', (index, text)))
        return sum(self._receive(pipe, 'adopted') for pipe in self.pipes)

    def rank(self, new, ids, weights):
        """Give every worker the frontier's new entries (id, key, tick, route) and the
        sampling weight of each id it now holds; other entries are dropped."""
        for pipe in self.pipes:
            pipe.send(('frontier', (new, ids, weights)))
        for pipe in self.pipes:
            self._receive(pipe, 'ranked')

    def call(self, method, arguments):
        """Call a method of every worker's environment, each with its own arguments."""
        for pipe, given in zip(self.pipes, arguments):
            pipe.send(('call', (method, given)))
        return [self._receive(pipe, 'called') for pipe in self.pipes]

    def close(self):
        for pipe in self.pipes:
            try:
                pipe.send(('close', None))
            except (BrokenPipeError, OSError):
                pass
        for process in self.processes:
            process.join(timeout=30)
            if process.is_alive():
                process.terminate()
