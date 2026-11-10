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
potential phi = -(targets left) - (clipped time to the nearest one), undiscounted.
Every completion ends at phi = 0, so the shaping moves exploration and never the
ranking of completing episodes: among them the return is the start's phi minus
the ticks taken. A death or deadline pays the time left to the deadline plus a
margin, so no failure outranks a completion and dying is never the cheap way out.

The observation is specific to one pairing by design (absolute position, tick
and every target's offset), since a policy that overfits its course is the
goal here; the fighter's motion id is returned beside it for an embedding.
Nothing here is evidence: a route this finds is a prediction until a capture
matches it.

`Shards` runs episodes in worker processes, each with its own route server and
snapshots, so stepping scales with cores instead of one Python driver.
"""
from __future__ import annotations

from dataclasses import dataclass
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
SIZES = (len(PRESSES), len(STICKS), len(WAITS))
ACTION_SCHEMA = 'btt.course-actions.v1'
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
                     + tuple(f'target_{s}_{n}' for s in range(10) for n in ('left', 'dx', 'dy'))
                     + ('remaining', 'tick', 'time_left'))
OBSERVATION_SCHEMA = 'btt.course-observation.v1'


@dataclass(frozen=True)
class Config:
    case: str                       # the origin's case.json
    executable: str
    asset_root: str
    stretch: float = 1.25           # deadline: the lineage's remaining ticks times this, plus slack
    slack: int = 120
    spawn_share: float = 0.05       # episodes started at the lineage's first tick
    shaping: float = 1.0            # weight of phi's distance term (0: break bonus only)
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


def potential(state, track, shaping):
    """phi: minus the targets left, minus the clipped time to the nearest."""
    left = state['remaining_targets']
    if not left:
        return 0.0
    x, y = state['position']
    targets = track[max(0, min(state['tick'], len(track)) - 1)]
    nearest = min(math.hypot(tx - x, ty - y) for slot, (tx, ty) in targets.items()
                  if not state['broken_targets'] >> slot & 1)
    return -left - shaping * min(1.0, nearest / SPEED / UNIT)


def observation(state, track, previous, deadline):
    x, y = state['position']
    vx, vy = state['velocity']
    out = [x / 100, y / 100, vx / 4, vy / 4, state['facing'], state['ground_or_air'], state['on_platform'],
           state['jumps_used'] / 2, state['can_wall_jump'], state['wall'], state['wall_jumps_used'],
           state['input_disabled'], state['allow_interrupt'], min(state['anim_frame'], 120) / 60,
           state['jumpsquat'] / 8, state['percent'] / 100]
    out += [float(previous is not None and S.pressed(previous, b)) for b in HELD]
    targets = track[max(0, min(state['tick'], len(track)) - 1)]
    for slot in range(10):
        if slot in targets and not state['broken_targets'] >> slot & 1:
            tx, ty = targets[slot]
            out += [1.0, (tx - x) / 100, (ty - y) / 100]
        else:
            out += [0.0, 0.0, 0.0]
    out += [state['remaining_targets'] / 10, state['tick'] / 1000, (deadline - state['tick']) / 1000]
    return out


class Lineage:
    """A completing route with snapshots parked along it for episode starts."""

    def __init__(self, world, pads):
        self.world, self.pads, self.anchors = world, (), []
        self.replace(pads)

    def replace(self, pads):
        """Adopt a route, keeping the snapshots of the prefix it shares."""
        pads = tuple(pads)
        shared = 0
        while shared < min(len(pads), len(self.pads)) and pads[shared] == self.pads[shared]:
            shared += 1
        keep = 1 + shared // ANCHOR if self.anchors else 0
        for anchor in self.anchors[keep:]:
            anchor.close()
        self.anchors, self.pads = self.anchors[:keep], pads
        if not self.anchors:
            self.anchors.append(self.world.root.keep())
        while len(self.anchors) * ANCHOR < len(pads):
            at = (len(self.anchors) - 1) * ANCHOR
            self.anchors.append(self.anchors[-1].keep(pads[at:at + ANCHOR]))

    def fork(self, tick):
        anchor = min(tick // ANCHOR, len(self.anchors) - 1)
        return self.anchors[anchor].keep(self.pads[anchor * ANCHOR:tick])

    def close(self):
        for anchor in self.anchors:
            anchor.close()


class CourseEnv:
    """Episodes of one worker: one route server, its lineages and `count` slots."""

    def __init__(self, config, lineages, count, seed):
        self.config, self.rng = config, random.Random(seed)
        self.origin = R.Origin(config.case)
        self.session = R.RouteSession(config.executable, config.asset_root, self.origin)
        self.world = S.World(self.session, ticks=config.track_ticks, calibrate=False, geometry=False)
        self.base = self.world.root.tick
        self.actions = E.ActionsV3(self.origin)
        self.lineages = [Lineage(self.world, pads) for pads in lineages]
        self.episodes = [self.start() for _ in range(count)]
        self.native_stops = 0

    def close(self):
        for episode in self.episodes:
            episode.snap.close()
        for lineage in self.lineages:
            lineage.close()
        self.world.close()
        self.session.close()

    def start(self):
        index = self.rng.randrange(len(self.lineages))
        lineage = self.lineages[index]
        length = len(lineage.pads)
        tick = 0 if self.rng.random() < self.config.spawn_share else self.rng.randrange(length - 1)
        snap = lineage.fork(tick)
        deadline = min(R.MAX_TICKS - max(WAITS),
                       tick + math.ceil((length - tick) * self.config.stretch) + self.config.slack)
        state = snap.state
        return Episode(snap, index, lineage.pads[:tick], [], state['tick'], self.base + deadline,
                       potential(state, self.world.track, self.config.shaping), state['broken_targets'],
                       started=state['tick'])

    def observe(self):
        rows, motions = [], []
        for episode in self.episodes:
            previous = episode.pads[-1] if episode.pads else episode.prefix[-1] if episode.prefix else None
            rows.append(observation(episode.snap.state, self.world.track, previous, episode.deadline))
            motions.append(min(max(episode.snap.state['motion_id'], 0), MOTIONS - 1))
        return np.asarray(rows, np.float32), np.asarray(motions, np.int64)

    def step(self, actions):
        """One decision per episode. Returns (observations, motions, rewards,
        dones, finished): a finished episode is replaced, its observation the
        new episode's first, and `finished` holds one summary per ended episode
        (with the whole route as pad hex when it beat its lineage)."""
        held = []
        for episode, (press, stick, wait) in zip(self.episodes, actions):
            previous = episode.pads[-1] if episode.pads else episode.prefix[-1] if episode.prefix else None
            pads = self.actions.pads(_PRESS_V3[press], _STICK_V3[stick], wait, previous)
            episode.snap.send_step(pads, self.world.binary)
            held.append(pads)
        rewards, dones, finished = np.zeros(len(held), np.float32), np.zeros(len(held), np.bool_), []
        for i, (episode, pads) in enumerate(zip(self.episodes, held)):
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
                phi = potential(state, self.world.track, self.config.shaping)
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
                           'left': state['remaining_targets'], 'return': episode.ret,
                           'ticks': state['tick'] - episode.started, 'route': None}
                if completed and end < len(lineage.pads):
                    summary['route'] = ''.join(p.hex() for p in episode.prefix + tuple(episode.pads))
                finished.append(summary)
                episode.snap.close()
                self.episodes[i] = self.start()
            else:
                episode.snap.state = state
        observations, motions = self.observe()
        return observations, motions, rewards, dones, finished


def pads_of(text):
    return tuple(R.Pad.from_hex(text[i:i + 16]) for i in range(0, len(text), 16))


def _serve(pipe, config, lineages, count, seed):
    env = None
    try:
        env = CourseEnv(config, [pads_of(text) for text in lineages], count, seed)
        pipe.send(('ready', env.observe()))
        while True:
            command, value = pipe.recv()
            if command == 'step':
                pipe.send(('stepped', env.step(value)))
            elif command == 'lineage':
                index, text = value
                env.lineages[index].replace(pads_of(text))
                pipe.send(('adopted', env.native_stops))
            elif command == 'close':
                break
    except (EOFError, KeyboardInterrupt):
        pass
    except BaseException:
        pipe.send(('error', traceback.format_exc()))
    finally:
        if env is not None:
            env.close()


class Shards:
    """Course environments in worker processes, stepped as one batch."""

    def __init__(self, config, lineages, workers, envs_per_worker, seed=0):
        context = mp.get_context('fork')
        self.pipes, self.processes, self.per = [], [], envs_per_worker
        for w in range(workers):
            ours, theirs = context.Pipe()
            process = context.Process(target=_serve, args=(theirs, config, lineages, envs_per_worker, seed * 1000 + w),
                                      daemon=True)
            process.start()
            theirs.close()
            self.pipes.append(ours)
            self.processes.append(process)
        first = [self._receive(pipe, 'ready') for pipe in self.pipes]
        self.observations = np.concatenate([f[0] for f in first])
        self.motions = np.concatenate([f[1] for f in first])
        self.count = len(self.motions)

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
        finished = [summary for p in parts for summary in p[4]]
        return (self.observations, self.motions, np.concatenate([p[2] for p in parts]),
                np.concatenate([p[3] for p in parts]), finished)

    def adopt(self, index, text):
        """Make a route (pad hex) lineage `index` in every worker; returns their native stops so far."""
        for pipe in self.pipes:
            pipe.send(('lineage', (index, text)))
        return sum(self._receive(pipe, 'adopted') for pipe in self.pipes)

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
