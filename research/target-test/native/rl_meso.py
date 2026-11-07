#!/usr/bin/env python3
"""Meso tasks: from one landing zone of a stage to another, scored in ticks.

The oracle's failures split by scale (navigation-search.md, open problems):
it fails most often because it never makes the committed climb to the next
landing, not because it cannot order the targets. A meso task isolates that
unit: start standing on landing A, end on standing on landing B, as fast as
possible. Tasks come from the stage itself, so the generator supplies them
without limit:
- landings are `landings.zones` (static ones only, as goals and as starts);
- a start is the stage's spawn moved onto A (15 above its widest segment, the
  generator's own spawn height), so any static landing is a start for the
  price of one stage world, cached per (stage, start);
- a goal B is any other static landing the reachability fill reaches from
  that spawn, with its rise and run from the spawn as curriculum features;
- an oracle run's moves (`landings.moves`) label the pairs it made, with the
  ticks to beat.

Episodes run on rl_env's machinery (EnvBatch, ActionsV2, the semi-Markov
reward with guide-distance shaping), with a zone goal (`sim.Goal.landing`):
reached on standing on any of the zone's segments. `Curriculum` samples
tasks where success is uncertain (the success boundary moves with the policy)
by rise band, and `ClimbScript` is a scripted jump, double jump and
up-special chain toward the goal: a baseline and a bootstrap prior only, as
real routes climb faster with wall jumps, airdodges and wavelands.

Episodes on virtual stages are training data, never evidence.

    rl_meso.py survey --preset pieces-static --stages 6 --tasks 40
"""
from __future__ import annotations

import argparse
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
import hashlib
import json
import math
import random

import landings as LZ
import reachability as RE
import rl_env as E
import sim as S
import stage_suite as SS
import techniques as T
import virtual_stage as V
from dtm_intake import ROOT

HORIZON = 300               # ticks an episode may take to land on its goal
SPAWN_LIFT = 15.0           # a spawn sits this far above its floor, as the generator places it
SPAWN_HEADROOM = 24.0       # free space a moved spawn needs above it
MIN_START_WIDTH = 20.0      # a start segment's width
READY_CAP = 300             # neutral ticks to wait for the fighter to stand after its entry
BANDS = ((-1e9, -20.0), (-20.0, 20.0), (20.0, 60.0), (60.0, 100.0), (100.0, 1e9))


@dataclass(frozen=True)
class Task:
    stage: str              # Stages key
    start: int              # zone ids
    goal: int
    spawn: tuple            # the moved spawn on the start zone
    rise: float             # goal surface (nearest point) above the spawn's floor
    run: float              # horizontal distance to it
    oracle_ticks: int | None = None

    @property
    def band(self):
        return next(i for i, (low, high) in enumerate(BANDS) if low <= self.rise < high)

    @property
    def key(self):
        return f'{self.stage}:{self.start}->{self.goal}'


def stage_key(geometry):
    return hashlib.sha256(json.dumps(geometry.to_json(), sort_keys=True).encode()).hexdigest()[:16]


def spawn_on(geometry, zone):
    """A spawn standing over the middle of a static zone's widest segment, or
    None when that segment is short, steep or roofed too low."""
    (x0, y0), (x1, y1) = max(zone['segments'], key=lambda s: s[1][0] - s[0][0])
    if x1 - x0 < MIN_START_WIDTH or abs(y1 - y0) > 0.6 * (x1 - x0):
        return None
    x = V._unit((x0 + x1) / 2)
    floor = y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    for lx0, ly0, lx1, ly1, kind, platform, enabled in geometry.expected_lines(0):
        if not enabled or platform or not min(lx0, lx1) - 6 <= x <= max(lx0, lx1) + 6:
            continue
        if lx1 != lx0:
            ly = ly0 + (ly1 - ly0) * (min(max(x, min(lx0, lx1)), max(lx0, lx1)) - lx0) / (lx1 - lx0)
        else:
            ly = min(ly0, ly1)
        if floor + 0.5 < ly < floor + SPAWN_HEADROOM:
            return None
    return (x, V._unit(floor + SPAWN_LIFT))


def zones_reached(geometry, spawn, zone_list):
    """Zones the optimistic fill reaches from a spawn: a reached cell stands
    just above one of their segments."""
    moved = replace(geometry, spawn=(spawn[0], spawn[1], 0.0), targets=None)
    fill = RE.analyse(moved)
    cell, (ox, oy) = fill['cell'], fill['origin']
    cells = {tuple(c) for c in fill['reachable']}
    out = set()
    for zone in zone_list:
        for (x0, y0), (x1, y1) in zone['segments']:
            steps = max(1, int((x1 - x0) / cell))
            if any((int((x - ox) // cell), int((y + 2 - oy) // cell)) in cells
                   for x, y in ((x0 + (x1 - x0) * k / steps, y0 + (y1 - y0) * k / steps) for k in range(steps + 1))):
                out.add(zone['id'])
                break
    return out


def tasks_for(key, geometry, moves=None, max_run=260.0):
    """Every (start, goal) pair of static zones on a stage the fill joins,
    within `max_run` across; `moves` ({(a, b): ticks}, landings.moves) marks
    the pairs an oracle made."""
    zone_list = LZ.zones(geometry)
    static = [z for z in zone_list if z['kind'] != 'moving']
    out = []
    for start in static:
        spawn = spawn_on(geometry, start)
        if spawn is None:
            continue
        reached = zones_reached(geometry, spawn, zone_list)
        floor = spawn[1] - SPAWN_LIFT
        for goal in static:
            if goal['id'] == start['id'] or goal['id'] not in reached:
                continue
            gx, gy = S.Goal.landing(goal['segments']).nearest(*spawn)
            if abs(gx - spawn[0]) > max_run:
                continue
            out.append(Task(key, start['id'], goal['id'], spawn, round(gy - floor, 2), round(abs(gx - spawn[0]), 2),
                            (moves or {}).get((start['id'], goal['id']))))
    return out


class Stages:
    """Stages by key with their zones, and stage worlds per (stage, spawn),
    least recently used first out; a world in use is never closed. A start
    whose fighter never stands is closed and refused from then on."""

    def __init__(self, executable, asset_root, origin, capacity=24):
        self.exe, self.assets, self.origin, self.capacity = executable, asset_root, origin, capacity
        self.geometry, self.zones, self.worlds = {}, {}, OrderedDict()
        self.in_use = {}
        self.unready = set()

    def add(self, geometry):
        key = stage_key(geometry)
        self.geometry[key], self.zones[key] = geometry, {z['id']: z for z in LZ.zones(geometry)}
        return key

    def world(self, task):
        key = (task.stage, task.spawn)
        if key in self.unready:
            raise ValueError('the fighter never stood after its entry')
        found = self.worlds.get(key)
        if found is not None:
            self.worlds.move_to_end(key)
            return found
        self._room(1)
        found = self.worlds[key] = self._open(key)
        return found

    def open_many(self, tasks, threads=4):
        """Open the start worlds of `tasks` that are not open, `threads` at a
        time (much of an opening waits on the engine, so threads overlap).
        Returns {key: reason} for starts whose fighter never stands."""
        keys = list(dict.fromkeys((t.stage, t.spawn) for t in tasks if (t.stage, t.spawn) not in self.worlds))
        if not keys:
            return {}
        self._room(len(keys))
        with ThreadPoolExecutor(max(1, threads)) as pool:
            futures = [pool.submit(self._open, key) for key in keys]
        failures, fatal = {}, None
        for key, future in zip(keys, futures):
            error = future.exception()
            if error is None:
                self.worlds[key] = future.result()
            elif isinstance(error, ValueError):
                failures[key] = str(error)
            else:
                fatal = fatal or error
        if fatal is not None:
            raise fatal
        return failures

    def _room(self, count):
        while len(self.worlds) + count > self.capacity:
            idle = next((k for k in self.worlds if not self.in_use.get(k)), None)
            if idle is None:
                break
            self.worlds.pop(idle).close()

    def _open(self, key):
        stage, spawn = key
        geometry = replace(self.geometry[stage], spawn=(spawn[0], spawn[1], 0.0), targets=None)
        found = E.StageWorld(self.exe, self.assets, self.origin, geometry)
        try:
            found.ready = ready_pads(found)
        except ValueError:
            found.close()
            self.unready.add(key)
            raise
        except Exception:
            found.close()
            raise
        found.key = key
        return found

    def goal(self, task):
        return S.Goal.landing(self.zones[task.stage][task.goal]['segments'])

    def drop(self, key):
        """Close an idle world now rather than when the cache next fills."""
        if not self.in_use.get(key) and key in self.worlds:
            self.worlds.pop(key).close()

    def close(self):
        for world in self.worlds.values():
            world.close()
        self.worlds.clear()


def ready_pads(world):
    """Neutral pads from the root until the fighter stands, free to act."""
    neutral = world.world.origin.neutral()
    pads = []
    with world.world.root.keep() as walker:
        for _ in range(READY_CAP):
            state = walker.step((neutral,))
            pads.append(neutral)
            if not state['ground_or_air'] and S.actionable(state):
                return tuple(pads)
    raise ValueError('the fighter never stood after its entry')


class Curriculum:
    """Tasks sampled toward the success boundary: weight 0.05 + p(1 - p)
    with p the task's smoothed success rate (a fresh task counts as 0.5), and
    a rise band drawn first so a band with many tasks does not crowd the rest.
    `restrict` narrows sampling to the tasks of a few start worlds (opening a
    world costs about a second, so a trainer keeps a live set and rotates
    it); statistics and the report cover every task."""

    def __init__(self, tasks):
        self.tasks = list(tasks)
        self.stats = {t.key: [0, 0] for t in self.tasks}     # successes, attempts
        self.bands = {}
        for task in self.tasks:
            self.bands.setdefault(task.band, []).append(task)
        self.by_band = self.bands

    def restrict(self, starts=None):
        """Sample only tasks whose start world (stage, spawn) is in `starts`;
        None samples every task."""
        if starts is None:
            self.by_band = self.bands
            return
        self.by_band = {}
        for task in self.tasks:
            if (task.stage, task.spawn) in starts:
                self.by_band.setdefault(task.band, []).append(task)

    def rate(self, task):
        wins, tries = self.stats[task.key]
        return (wins + 1) / (tries + 2)

    def sample(self, rng):
        band = rng.choice(sorted(self.by_band))
        pool = self.by_band[band]
        weights = [0.05 + self.rate(t) * (1 - self.rate(t)) for t in pool]
        return rng.choices(pool, weights)[0]

    def update(self, key, success):
        stats = self.stats[key]
        stats[0] += bool(success)
        stats[1] += 1

    def report(self):
        out = {}
        for band, pool in sorted(self.bands.items()):
            wins = sum(self.stats[t.key][0] for t in pool)
            tries = sum(self.stats[t.key][1] for t in pool)
            out[f'{BANDS[band][0]:g}..{BANDS[band][1]:g}'] = {'tasks': len(pool), 'tries': tries,
                                                              'success': round(wins / tries, 3) if tries else None}
        return out


def sampler(stages, curriculum, horizon=HORIZON):
    """An EnvBatch sampler over the curriculum's tasks; an episode's source is
    its task key, which `Curriculum.update` takes back with the outcome."""
    by_key = {t.key: t for t in curriculum.tasks}

    def sample(rng):
        task = curriculum.sample(rng)
        world = stages.world(task)
        stages.in_use[world.key] = stages.in_use.get(world.key, 0) + 1
        return world, world.ready, stages.goal(task), horizon, task.key

    def release(world):
        stages.in_use[world.key] -= 1
    sample.tasks, sample.release = by_key, release
    return sample


STICK_ANGLES = {name: math.atan2(y, x) for name, (x, y) in T.STICKS.items() if (x, y) != (0, 0)}


def toward(dx, dy):
    """The stick name pointing nearest the direction (dx, dy)."""
    if not dx and not dy:
        return 'neutral'
    angle = math.atan2(dy, dx)
    return min(STICK_ANGLES, key=lambda n: abs(math.remainder(STICK_ANGLES[n] - angle, math.tau)))


class ClimbScript:
    """Jump, double jump, then up-special, drifting throughout toward the
    goal; from below a landing it rises beside the landing's nearer end
    rather than into its underside. Stateful per episode: `reset` before
    each."""

    def __init__(self, attributes):
        self.jumps_max = attributes.jumps_max or 2
        self.reset()

    def reset(self):
        self.special_used = self.jump_held = False

    @staticmethod
    def action(press, stick, wait):
        return E.PRESSES.index(press), E.STICKS.index(stick), E.WAITS.index(wait)

    @staticmethod
    def aim(x, y, goal):
        gx, gy = goal.nearest(x, y)
        if y >= gy - 2:
            return gx, gy
        (lx, ly), (rx, ry) = goal.segments[0][0], goal.segments[-1][1]
        if lx - 6 <= x <= rx + 6:
            return (lx - 15, ly + 15) if x - lx < rx - x else (rx + 15, ry + 15)
        return (lx - 4, ly + 15) if x < lx else (rx + 4, ry + 15)

    def __call__(self, state, goal):
        x, y = state['position']
        gx, gy = self.aim(x, y, goal)
        dx, dy = gx - x, gy - y
        side = 'right' if dx > 3 else 'left' if dx < -3 else 'neutral'
        if not state['ground_or_air']:
            self.special_used = False
            if not S.actionable(state):
                return self.action('none', 'neutral', 1)
            if self.jump_held:
                # The game reads a jump on its press: release before the next.
                self.jump_held = False
                return self.action('none', side, 1)
            if dy > 8 or abs(dx) > 50:
                self.jump_held = True
                return self.action('jump-hold', side, 6)
            return self.action('none', side, 4)
        self.jump_held = False
        if state['velocity'][1] > 0:
            return self.action('none', side, 2)
        if state['jumps_used'] < self.jumps_max and dy > -10:
            return self.action('jump-tap', side, 2)
        if not self.special_used and dy > -5:
            self.special_used = True
            return self.action('special', 'up', 1)
        if self.special_used and S.category_of(state) != 'free' and dy > -40:
            return self.action('none', toward(dx, dy + 10), 2)
        return self.action('none', side, 2)


def rollout(stages, task, policy, horizon=HORIZON):
    """One episode of a stateful policy ((state, goal) -> action indices):
    (reached, ticks, pads)."""
    world = stages.world(task)
    goal = stages.goal(task)
    actions = E.ActionsV2(world.world.origin)
    start = world.start(world.ready)
    policy.reset()
    with S.Sim(world.world, start, goal, observe=False) as sim:
        while not sim.done and sim.tick - sim.episode_start < horizon:
            press, stick, wait = policy(sim.state, goal)
            sim.step_pads(actions.pads(press, stick, wait, sim.pads[-1] if sim.pads else None))
        return sim.reached, sim.tick - sim.episode_start, list(sim.pads[len(world.ready):])


class RandomPolicy:
    def __init__(self, rng):
        self.rng = rng

    def reset(self):
        pass

    def __call__(self, state, goal):
        return (self.rng.randrange(len(E.PRESSES)), self.rng.randrange(len(E.STICKS)), self.rng.randrange(len(E.WAITS)))


def survey(args):
    from puzzles import find_origin
    origin = find_origin(args.origin)
    stages = Stages(args.executable, args.asset_root, origin)
    rng = random.Random(args.seed)
    low, _ = SS.split_range('training')
    tasks = []
    for seed in range(low + args.first, low + args.first + args.stages):
        geometry = V.generate(random.Random(seed), SS.PARAMS[args.preset])
        tasks += tasks_for(stages.add(geometry), geometry)
    chosen = rng.sample(tasks, min(args.tasks, len(tasks)))
    rows = {}
    for task in chosen:
        world = stages.world(task)
        for name, policy in (('script', ClimbScript(world.world.attributes)), ('random', RandomPolicy(rng))):
            reached, ticks, _ = rollout(stages, task, policy)
            row = rows.setdefault((name, task.band), [0, 0, []])
            row[0] += reached
            row[1] += 1
            if reached:
                row[2].append(ticks)
    stages.close()
    report = {'tasks_available': len(tasks), 'tasks_run': len(chosen), 'bands': {}}
    for (name, band), (wins, tries, ticks) in sorted(rows.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        label = f'{BANDS[band][0]:g}..{BANDS[band][1]:g}'
        report['bands'].setdefault(label, {})[name] = {'success': f'{wins}/{tries}',
                                                       'median_ticks': sorted(ticks)[len(ticks) // 2] if ticks else None}
    print(json.dumps(report, indent=1))
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    s = sub.add_parser('survey', help='tasks of a few generated stages and the scripted and random baselines on them')
    s.add_argument('--origin', default='fox-fox-on-fox-cal-01')
    s.add_argument('--executable', default=ROOT / 'build/learn-01/native-gate/scene-start-probe')
    s.add_argument('--asset-root', default=ROOT / 'research/target-test/local/extracted/files')
    s.add_argument('--preset', choices=sorted(SS.PARAMS), default='pieces-static')
    s.add_argument('--first', type=int, default=500000, help='offset into the training seed range')
    s.add_argument('--stages', type=int, default=6)
    s.add_argument('--tasks', type=int, default=40)
    s.add_argument('--seed', type=int, default=0)
    args = parser.parse_args()
    return survey(args)


if __name__ == '__main__':
    raise SystemExit(main())
