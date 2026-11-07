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

`ActionsV3` (`btt.actions.v3`) keeps every v2 entry at its v2 index and
appends what the search's own proposals press: air-dodge sticks at every
integer angle navigation.py's maneuvers use, the shield drop's sticks, and
the special and shield held for the wait as the jump is. A v2 decision is
the same v3 decision, so v2 demonstrations stay valid and a v2 network
widens by head rows (`widening`). `SPACES` names both spaces with their
vocabularies; `EnvBatch(actions=ActionsV3)` plays v3.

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


# ActionsV3: ActionsV2's entries at their v2 indices, with new entries appended,
# so every v2 decision is the same v3 decision and a v2 network widens by rows.
# The additions are what the search's own proposals press and meso_demos could
# not express in v2: air dodges at navigation.Maneuver's integer angles (1..90
# degrees above horizontal, either side), the shield drop's sticks
# (techniques.SHIELD_DROP), and the special and shield held for the wait
# (Moves.move holds B for 1 to 3 ticks; macros chain air dodges on
# consecutive ticks, L still down).
def _dodge_sticks():
    out = {}
    known = set(T.STICKS.values())
    for side, name in ((1, 'right'), (-1, 'left')):
        for degrees in range(1, 91):
            radians = math.radians(degrees)
            # navigation.Maneuver.program's rounding, so the pads match its dodges exactly.
            xy = (side * round(80 * math.cos(radians)), round(80 * math.sin(radians)))
            if xy not in known:
                known.add(xy)
                out[f'{name}-up{degrees}'] = xy
    return out


STICK_VECTORS_V3 = {**T.STICKS, **T.SHIELD_DROP, **_dodge_sticks()}
STICKS_V3 = STICKS + tuple(name for name in STICK_VECTORS_V3 if name not in T.STICKS)
PRESSES_V3 = PRESSES + ('special-hold', 'shield-hold')
PRESS_BUTTON_V3 = {**S.PRESS_BUTTON, 'special-hold': 'B', 'shield-hold': 'L'}
HOLDS_V3 = ('jump-hold', 'special-hold', 'shield-hold')
# The v2 entry each new one is closest to in effect, for widening a v2 network.
PRESS_PARENT_V3 = {'special-hold': 'special', 'shield-hold': 'shield'}
ACTION_SCHEMA_V3 = 'btt.actions.v3'


class ActionsV3:
    """ActionsV2's (press, stick, wait) over the v3 vocabularies. Every hold
    press behaves as v2's jump-hold: the button stays down for the wait, and
    a hold of the button the previous pad already held continues it."""

    def __init__(self, origin):
        self.base = S.Actions(origin, 'full')
        self.sizes = (len(PRESSES_V3), len(STICKS_V3), len(WAITS))

    def pads(self, press, stick, wait, previous=None):
        press, stick_xy, wait = PRESSES_V3[press], STICK_VECTORS_V3[STICKS_V3[stick]], WAITS[wait]
        hold = self.base.pad(stick=stick_xy)
        if press == 'none':
            return (hold,) * wait
        if press in S.CSTICK:
            return (self.base.pad(stick=stick_xy, cstick=S.CSTICK[press]),) + (hold,) * (wait - 1)
        button = PRESS_BUTTON_V3[press]
        down = self.base.pad((button,), stick_xy)
        held = previous is not None and S.pressed(previous, button)
        if held and press in HOLDS_V3:
            return (down,) * wait
        lead = (hold,) if held else ()
        rest = wait - len(lead)
        if rest <= 0:
            return lead
        if press in HOLDS_V3:
            return lead + (down,) * rest
        return lead + (down,) + (hold,) * (rest - 1)


@dataclass(frozen=True)
class ActionSpace:
    schema: str
    presses: tuple
    sticks: tuple
    waits: tuple
    vectors: dict           # stick name -> (x, y)
    actions: type

    @property
    def sizes(self):
        return (len(self.presses), len(self.sticks), len(self.waits))

    def describe(self):
        """The manifest and checkpoint form: schema and vocabularies."""
        return {'schema': self.schema, 'presses': list(self.presses), 'sticks': list(self.sticks),
                'waits': list(self.waits)}


SPACES = {'v2': ActionSpace(ACTION_SCHEMA, PRESSES, STICKS, WAITS, dict(T.STICKS), ActionsV2),
          'v3': ActionSpace(ACTION_SCHEMA_V3, PRESSES_V3, STICKS_V3, WAITS, STICK_VECTORS_V3, ActionsV3)}


def space(name_or_schema):
    """An action space by short name ('v2', 'v3') or schema."""
    for name, found in SPACES.items():
        if name_or_schema in (name, found.schema):
            return found
    raise ValueError(f'unknown action space {name_or_schema!r}')


def extends(wide, narrow):
    """True when every entry of `narrow` sits at the same index in `wide`, so
    narrow decisions are wide decisions unchanged."""
    return all(w[:len(n)] == n for w, n in ((wide.presses, narrow.presses), (wide.sticks, narrow.sticks),
                                              (wide.waits, narrow.waits)))


def widening(wide, narrow):
    """Per head, for each wide row: (the narrow row it starts from, whether it
    is new, how many new rows share that narrow row). Kept entries map to
    themselves; a new stick to the nearest narrow stick by (x, y); a new press
    to PRESS_PARENT_V3's entry."""
    require(extends(wide, narrow), f'{wide.schema} does not extend {narrow.schema}')
    heads = []
    for head, (names, old) in enumerate(((wide.presses, narrow.presses), (wide.sticks, narrow.sticks),
                                         (wide.waits, narrow.waits))):
        rows = []
        for name in names[len(old):]:
            if head == 1:
                x, y = wide.vectors[name]
                source = min(range(len(old)), key=lambda k: (math.hypot(x - narrow.vectors[old[k]][0],
                                                                          y - narrow.vectors[old[k]][1]), k))
            else:
                parent = PRESS_PARENT_V3.get(name)
                require(parent in old, f'no {narrow.schema} entry to widen {name!r} from')
                source = old.index(parent)
            rows.append(source)
        shared = {s: rows.count(s) for s in rows}
        heads.append([(k, False, 0) for k in range(len(old))] + [(s, True, shared[s]) for s in rows])
    return heads


def load_attributes(origin_id, executable_sha256):
    """The origin's attributes as measured on its real course (sim.py --origin)."""
    path = S.CALIBRATION / f'{origin_id}-{executable_sha256[:12]}.json'
    require(path.is_file(), f'no calibration {path.name}: run sim.py --origin {origin_id} first')
    value = json.loads(path.read_text())
    require(value.get('schema') == S.CALIBRATION_SCHEMA, f'{path} has an older calibration schema')
    return S.Attributes(**value['attributes'])


class StageWorld:
    """One stage's simulation context and its episode starts: the archive
    starts of a search run (`folder`) and the breaks along its completing
    route (`route`, a route file in that folder; best.json, or a refined
    route such as best-refined.json)."""

    def __init__(self, executable, asset_root, origin, geometry=None, folder=None, start_cap=24, route='best.json'):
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
            best = Path(folder) / route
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

    def __init__(self, worlds, count, sampler, seed=0, observe=True, actions=ActionsV2):
        require(worlds, 'an environment needs a stage world')
        self.worlds, self.sampler, self.rng = worlds, sampler, random.Random(seed)
        self.action_class = actions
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
                actions = self.actions[id(episode.world)] = self.action_class(episode.world.world.origin)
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
