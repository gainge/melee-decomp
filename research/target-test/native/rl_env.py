#!/usr/bin/env python3
"""Goal-conditioned episodes on virtual stages for training a navigator.

The search explores; a learned actor is to propose. Training it needs
episodes the search never runs: start from a state it reached, chase one
target, stop at the break, a death or a horizon. This module builds them on
sim.py (World, Start, Sim): a `StageWorld` is one stage (a virtual stage hosted
by an origin's pairing, or a real course) with the origin's attributes as
measured on its real course; an `EnvBatch` steps many episodes across stage
worlds in one pipelined round, as SimBatch does, but with a pad sequence of
its own length per episode and per-episode errors, so one native stop resets
its episode rather than the batch.

Actions (`ActionsV2`) are a press, a stick and a wait: the press as sim.py's
(a tap presses on the first tick; a held jump keeps X down), the full stick
set, and a wait of 1 to 18 ticks, so a decision can hit a one-frame window or
coast. A hold of the button the previous pad already held continues it, so
chained jump holds make a full hop for any jumpsquat; any other press of a
held button releases it for one tick first, since the game reads presses on
their edge. Decisions are therefore semi-Markov: a reward's discount is
gamma to the ticks it took.

Reward, per decision of `dt` ticks toward a target goal: -dt/100, plus the
potential term gamma^dt * phi(s') - phi(s) with phi the negative guide path
length to the target in ticks at the search's nominal speed (straight line
where the guide has no path, clipped), which leaves the optimal policy the
fastest one. A break ends the episode; the horizon truncates and bootstraps,
so a failure that survives also pays the value of the distance it still has
to go. A death or the course's end therefore costs the remaining horizon plus
the clipped potential's full range, or dying would be the cheapest way to fail. Nothing here is
evidence: episodes on virtual stages are training data, and any route a
policy finds is a prediction until a capture matches it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import gzip
import json
import math
from pathlib import Path
import random

import route as R
import sim as S
import techniques as T
from dtm_intake import ROOT, require

PRESSES = S.PRESSES
STICKS = tuple(sorted(T.STICKS))
WAITS = (1, 2, 3, 4, 6, 9, 12, 18)
SPEED = 2.0               # the search's nominal guide speed, units per tick
PHI_CLIP = 600.0          # potential clipped to this many ticks
GAMMA = 0.997             # per tick
ACTION_SCHEMA = 'btt.actions.v2'


class ActionsV2:
    """(press, stick, wait) to pads for one origin's controller."""

    def __init__(self, origin):
        self.base = S.Actions(origin, 'full')
        self.sizes = (len(PRESSES), len(STICKS), len(WAITS))

    def pads(self, press, stick, wait, previous=None):
        press, stick_xy, wait = PRESSES[press], T.STICKS[STICKS[stick]], WAITS[wait]
        hold = self.base.pad(stick=stick_xy)
        if press == 'none':
            return (hold,) * wait
        if press in S.CSTICK:
            return (self.base.pad(stick=stick_xy, cstick=S.CSTICK[press]),) + (hold,) * (wait - 1)
        button = S.PRESS_BUTTON[press]
        down = self.base.pad((button,), stick_xy)
        held = previous is not None and S.pressed(previous, button)
        if held and press == 'jump-hold':
            return (down,) * wait
        lead = (hold,) if held else ()
        rest = wait - len(lead)
        if rest <= 0:
            return lead
        if press == 'jump-hold':
            return lead + (down,) * rest
        return lead + (down,) + (hold,) * (rest - 1)


def load_attributes(origin_id, executable_sha256):
    """The origin's attributes as measured on its real course (sim.py --origin)."""
    path = S.CALIBRATION / f'{origin_id}-{executable_sha256[:12]}.json'
    require(path.is_file(), f'no calibration {path.name}: run sim.py --origin {origin_id} first')
    value = json.loads(path.read_text())
    require(value.get('schema') == S.CALIBRATION_SCHEMA, f'{path} has an older calibration schema')
    return S.Attributes(**value['attributes'])


class StageWorld:
    """One stage's simulation context and its episode starts."""

    def __init__(self, executable, asset_root, origin, geometry=None, folder=None, start_cap=24):
        self.session = R.RouteSession(executable, asset_root, origin, virtual_stage=geometry)
        self.world = S.World(self.session, calibrate=False)
        self.world.attributes = load_attributes(origin.id, self.session.executable_sha256)
        self.folder, self.start_cap = folder, start_cap
        self.starts = {}            # pads -> Start, at most start_cap kept
        self.cells = []             # archive starts (btt.archive-starts.v1) from the stage's search
        self.route, self.breaks = None, []
        if folder is not None:
            starts = Path(folder) / 'starts.json.gz'
            if starts.is_file():
                with gzip.open(starts, 'rt') as source:
                    value = json.load(source)
                self.cells = value['cells']
            best = Path(folder) / 'best.json'
            if best.is_file():
                self.route = R.load_route(best, origin)
                self.breaks = self.break_ticks(self.route.pads)

    def close(self):
        for start in self.starts.values():
            start.close()
        self.world.close()
        self.session.close()

    def break_ticks(self, pads):
        """(tick from the root, slot) of each target break along a route."""
        found, mask = [], self.world.root.state['broken_targets']
        with self.world.root.keep() as walker:
            for i, pad in enumerate(pads):
                state = walker.step((pad,))
                new = state['broken_targets'] & ~mask
                for slot in range(10):
                    if new >> slot & 1:
                        found.append((i + 1, slot))
                mask = state['broken_targets']
                if state['terminal']:
                    break
        return found

    def start(self, pads):
        pads = tuple(pads)
        found = self.starts.get(pads)
        if found is None:
            if len(self.starts) >= self.start_cap:
                oldest = next(iter(self.starts))
                self.starts.pop(oldest).close()
            found = self.starts[pads] = self.world.start(pads)
        return found


@dataclass
class Episode:
    world: StageWorld
    sim: S.Sim
    goal: S.Goal
    horizon: int
    started: int
    phi: float
    ret: float = 0.0
    decisions: int = 0
    source: str = ''
    tags: dict = field(default_factory=dict)


def potential(world, goal, state):
    """phi: the negative guide path length to the goal in ticks (clipped)."""
    x, y = state['position']
    path, _ = world.path(goal, x, y, state['tick'])
    if path is None:
        gx, gy = goal.nearest(x, y) if goal.kind == 'zone' else goal.position(world, state['tick'])
        path = math.hypot(gx - x, gy - y)
    return -min(path / SPEED, PHI_CLIP)


class EnvBatch:
    """Episodes stepped together across stage worlds. `sampler(rng)` returns
    (stage world, start pads, goal, horizon, source) for each reset; a
    sampler with a `release(world)` hears when an episode leaves its world."""

    def __init__(self, worlds, count, sampler, seed=0, observe=True):
        require(worlds, 'an environment needs a stage world')
        self.worlds, self.sampler, self.rng = worlds, sampler, random.Random(seed)
        self.actions = {}           # by id(world): a sampler may bring new worlds
        self.episodes = [None] * count
        self.observe = observe
        self.native_stops = []
        for i in range(count):
            self.reset(i)

    def reset(self, i):
        if self.episodes[i] is not None:
            self.episodes[i].sim.close()
            if hasattr(self.sampler, 'release'):
                self.sampler.release(self.episodes[i].world)
        world, pads, goal, horizon, source = self.sampler(self.rng)
        start = world.start(pads)
        sim = S.Sim(world.world, start, goal, observe=self.observe)
        self.episodes[i] = Episode(world, sim, goal, horizon, sim.tick, potential(world.world, goal, sim.state),
                                   source=source)
        return self.observation(i)

    def observation(self, i):
        episode = self.episodes[i]
        return S.observation(episode.world.world, episode.sim.state, episode.goal, episode.world.world.attributes,
                             episode.started)

    def step(self, actions):
        """One decision per episode: actions are (press, stick, wait) index
        triples. Returns per episode (observation, reward, done, truncated,
        info); a finished episode is reset, and its observation is the new
        episode's first."""
        held = []
        for episode, (press, stick, wait) in zip(self.episodes, actions):
            sim = episode.sim
            actions = self.actions.get(id(episode.world))
            if actions is None:
                actions = self.actions[id(episode.world)] = ActionsV2(episode.world.world.origin)
            pads = actions.pads(press, stick, wait, sim.pads[-1] if sim.pads else None)
            sim.snap.send_step(pads, episode.world.world.binary)
            held.append(pads)
        out = []
        for i, (episode, pads) in enumerate(zip(self.episodes, held)):
            sim = episode.sim
            try:
                state = sim.snap.receive_step()
            except Exception as failure:          # a native stop: keep its reproducer, reset the episode
                self.native_stops.append({'origin': episode.world.world.origin.id, 'error': str(failure)[:200],
                                          'pads': [p.hex() for p in sim.route().pads] + [p.hex() for p in pads]})
                obs = self.reset(i)
                out.append((obs, 0.0, True, False, {'native_stop': True, 'excluded': True}))
                continue
            before = sim.tick
            info = sim._advance(state, pads)
            dt = sim.tick - before
            world = episode.world.world
            reward = -dt / 100.0
            done = truncated = False
            if info['reached']:
                phi = 0.0
                done = True
            elif state['terminal']:
                phi = 0.0
                reward -= (max(0, episode.horizon - (sim.tick - episode.started)) + PHI_CLIP) / 100.0
                done = True
            else:
                phi = potential(world, episode.goal, state)
                truncated = sim.tick - episode.started >= episode.horizon
            reward += (GAMMA ** dt * phi - episode.phi) / 100.0
            episode.phi, episode.ret, episode.decisions = phi, episode.ret + reward, episode.decisions + 1
            ended = done or truncated
            summary = {'dt': dt, 'reached': info['reached'], 'terminal': bool(state['terminal']),
                       'episode_return': episode.ret if ended else None, 'decisions': episode.decisions,
                       'ticks': sim.tick - episode.started, 'source': episode.source,
                       'bootstrap_obs': None}
            if ended:
                if truncated:
                    summary['bootstrap_obs'] = self.observation(i)
                obs = self.reset(i)
            else:
                obs = self.observation(i) if self.observe else None
            out.append((obs, reward, done, truncated, summary))
        return out

    def close(self):
        for episode in self.episodes:
            if episode is not None:
                episode.sim.close()


def backward_sampler(worlds, delta_range=(30, 240), horizon=240, share_archive=0.3):
    """Starts along each world's completing route a few ticks before a break,
    with that target as the goal (the backward curriculum's fixed form), and a
    share from the search's archive starts toward an unbroken target."""
    def sample(rng):
        world = rng.choice(worlds)
        if world.cells and (not world.breaks or rng.random() < share_archive):
            cell = rng.choice(world.cells)
            pads = tuple(R.Pad.from_hex(cell['pads'][i:i + 16]) for i in range(0, len(cell['pads']), 16))
            unbroken = [s for s in range(10) if not cell['mask'] >> s & 1]
            if unbroken:
                return world, pads, S.Goal.target(rng.choice(unbroken)), horizon, 'archive'
        tick, slot = rng.choice(world.breaks)
        back = min(tick - 1, rng.randint(*delta_range))
        return world, world.route.pads[:tick - back], S.Goal.target(slot), horizon, f'route-{back}'
    return sample
