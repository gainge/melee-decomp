#!/usr/bin/env python3
"""Simulation wrapper: reset to a kept state, act, observe.

The archive search explores by random macros from kept snapshots. A probed
navigation graph (edges from simulating movement options between surfaces) and
a goal-conditioned controller both need the same narrower interface, which the
search does not expose: a `World` holding one origin's context (server, root
snapshot, target track, geometry guide, calibrated movement attributes), a
`Start` (a parked snapshot any number of episodes fork from), and a `Sim`, one
episode over one snapshot process, that steps either a discrete tick-level
action held for k ticks or a movement-option program (navigation.py,
route.Program), and answers a fixed-length observation: the fighter's state,
the goal's offset and guide distance, the local geometry as rays against the
collision lines, and the fighter's measured attributes.

Nothing here is authored per character or course. Actions depend only on the
origin's controller; attributes are measured by probing the engine from the
start state (Attributes.calibrate); geometry comes from the server's own
collision lines; motion ids never enter an observation raw, only through
search.category. Every state a Sim reaches is reproducible from its pads
(Sim.route), by the root snapshot, a fresh server or a cold run. The wrapper
draws no randomness of its own.
"""
from __future__ import annotations

import argparse
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, asdict, field
import gzip
import json
import math
from pathlib import Path

import route as R
from dtm_intake import ROOT, require
from geometry import CELL, Field, Guide
import search
from search import FREE, category, target_track, TRACK_TICKS
import techniques as T

RAYS = 16            # rays at equal angles from the body point
RAY_MAX = 60.0       # stage units; a ray that hits nothing reports 1.0 (the goal path carries the far field)
BODY_LIFT = 4.0      # ray origin above the position: a standing fighter's position is on its floor line
GOAL_CELL = 8.0      # goal fields are cached at this granularity
GOAL_REACH = 12.0    # a point goal counts as reached within this distance
DEFAULT_K = 6        # ticks one tick-level action is held
SETTLE = 110         # neutral ticks until every fighter stands after its entry (test_techniques)
FLOOR_TOLERANCE = 2.0
CALIBRATION = ROOT / 'research/target-test/local/search/sim/calibration'
CALIBRATION_SCHEMA = 'btt.sim-calibration.v2'   # v2 adds the specials' measured displacement
# Normalisation constants: fixed, so fighter differences enter only through the measured attributes.
SPEED_SCALE, HEIGHT_SCALE, DISTANCE_SCALE, PATH_SCALE = 5.0, 100.0, 100.0, 400.0

STICK_SETS = {'compact': ('neutral', 'right', 'up', 'left', 'down', 'up-right', 'up-left', 'down-left', 'down-right'),
              'full': tuple(T.STICKS)}
PRESSES = ('none', 'jump-tap', 'jump-hold', 'attack', 'special', 'shield', 'c-up', 'c-down', 'c-left', 'c-right')
PRESS_BUTTON = {'jump-tap': 'X', 'jump-hold': 'X', 'attack': 'A', 'special': 'B', 'shield': 'L'}
CSTICK = {'c-up': (0, 80), 'c-down': (0, -80), 'c-left': (-80, 0), 'c-right': (80, 0)}
TRIGGER = 140        # L trigger above its origin, as techniques.py presses shields and dodges
CATEGORIES = ('free', 'damage', 'special-fall', 'ledge', 'attack', 'other')
FIGHTER_NAMES = ('vx', 'vy', 'facing', 'airborne', 'on_platform', 'jumps_used', 'jumps_left', 'can_wall_jump',
                 'wall', 'wall_jumps_used', 'input_disabled', 'allow_interrupt', 'actionable', 'anim_frame',
                 'jumpsquat', 'percent') + tuple(f'category_{c}' for c in CATEGORIES)
GOAL_NAMES = ('goal_dx', 'goal_dy', 'goal_distance', 'goal_cos', 'goal_sin', 'goal_path', 'goal_has_path',
              'goal_descent_x', 'goal_descent_y')
RAY_NAMES = tuple(f'ray_{i}_{kind}' for i in range(RAYS) for kind in ('solid', 'platform'))
ATTRIBUTE_NAMES = ('short_hop', 'full_hop', 'double_jump', 'jumps_max', 'run_speed', 'air_speed',
                   'fall_speed', 'fast_fall_speed', 'wall_jump_dx', 'wall_jump_dy')
OBSERVATION_NAMES = FIGHTER_NAMES + GOAL_NAMES + RAY_NAMES + tuple(f'attribute_{n}' for n in ATTRIBUTE_NAMES) + ('time',)


def pressed(pad, button):
    return bool(R.RECORD.unpack(pad.record)[0] & R.BUTTONS[button])


class Actions:
    """The discrete tick-level action set for one origin's controller: a stick
    direction and a press, held for k ticks. A tap presses on the first tick
    and holds the stick alone after; a hold keeps the button down (a jump held
    through the fighter's squat is a full hop, released during it a short hop,
    so the policy chooses the hop by k against the observed jumpsquat). The
    game reads presses on their edge, so a press the previous pad already held
    is preceded by one release tick when k allows."""

    def __init__(self, origin, sticks='compact'):
        self.origin = origin
        self.sticks = STICK_SETS[sticks]
        self.names = tuple(f'{stick}/{press}' for stick in self.sticks for press in PRESSES)
        self.size = len(self.names)
        self._pads, self._buttons, self._sequences = {}, {}, {}   # pads repeat: every sequence is built once

    def pad(self, buttons=(), stick=(0, 0), cstick=(0, 0)):
        key = (buttons, stick, cstick)
        if key not in self._pads:
            triggers = (TRIGGER, 0) if 'L' in buttons else (0, 0)
            self._pads[key] = self.origin.pad(buttons, stick, cstick, triggers)
        return self._pads[key]

    def decode(self, index):
        require(0 <= index < self.size, f'action {index} out of range')
        return self.sticks[index // len(PRESSES)], PRESSES[index % len(PRESSES)]

    def pads(self, index, k, previous=None):
        """The k pads of an action; `previous` is the pad held before it."""
        require(k >= 1, 'an action needs at least one tick')
        button = self.button(index)
        released = button is not None and k > 1 and previous is not None and pressed(previous, button)
        key = (index, k, released)
        found = self._sequences.get(key)
        if found is None:
            found = self._sequences[key] = self._build(index, k, released)
        return found

    def button(self, index):
        found = self._buttons.get(index)
        if found is None:
            found = self._buttons[index] = PRESS_BUTTON.get(self.decode(index)[1])
        return found

    def _build(self, index, k, released):
        """`released`: one release tick first, the previous pad already holding the button."""
        stick_name, press = self.decode(index)
        stick = T.STICKS[stick_name]
        hold = self.pad(stick=stick)
        if press == 'none':
            return (hold,) * k
        if press in CSTICK:
            return (self.pad(stick=stick, cstick=CSTICK[press]),) + (hold,) * (k - 1)
        down = self.pad((PRESS_BUTTON[press],), stick)
        release = (hold,) if released else ()
        rest = k - len(release)
        if press == 'jump-hold':
            return release + (down,) * rest
        return release + (down,) + (hold,) * (rest - 1)


@dataclass(frozen=True)
class Goal:
    """Where an episode is going: a point (reached within `reach`), a cell of a
    field (its centre), or a target slot (reached when it breaks)."""
    kind: str
    x: float = 0.0
    y: float = 0.0
    slot: int | None = None
    reach: float = GOAL_REACH

    @classmethod
    def point(cls, x, y, reach=GOAL_REACH):
        return cls('point', float(x), float(y), None, reach)

    @classmethod
    def cell(cls, field, cell, reach=GOAL_REACH):
        x, y = field.centre(cell)
        return cls('point', x, y, None, reach)

    @classmethod
    def target(cls, slot):
        return cls('target', slot=slot)

    def position(self, world, tick):
        if self.kind == 'target':
            return world.track[min(tick, len(world.track)) - 1][self.slot]
        return self.x, self.y


def reached(state, goal, world):
    if goal is None:
        return False
    if goal.kind == 'target':
        return bool(state['broken_targets'] >> goal.slot & 1)
    x, y = state['position']
    return math.hypot(x - goal.x, y - goal.y) <= goal.reach


_DIRECTIONS = {}


def directions(count):
    """Unit vectors of `count` rays at equal angles from the +x axis."""
    found = _DIRECTIONS.get(count)
    if found is None:
        found = _DIRECTIONS[count] = [(math.cos(2 * math.pi * i / count), math.sin(2 * math.pi * i / count))
                                      for i in range(count)]
    return found


def rays(lines, x, y, count=RAYS, length=RAY_MAX):
    """For `count` rays from (x, y) at equal angles, the fraction of `length`
    to the nearest enabled solid line and, separately, to the nearest enabled
    pass-through platform; 1.0 where the ray hits nothing within `length`.

    Lines are the outer loop: a line's offset and the numerator of its hit
    distance are the same for every ray, a line no point of which is within
    `length` cannot shorten any ray, and the hit distance is tested before the
    parameter along the line is computed."""
    solid, platform = [length] * count, [length] * count
    unit = directions(count)
    for x0, y0, x1, y1, _, is_platform, enabled in lines:
        if not enabled:
            continue
        sx, sy = x1 - x0, y1 - y0
        ox, oy = x0 - x, y0 - y
        along = sx * sx + sy * sy
        s = -(ox * sx + oy * sy) / along if along else 0.0
        s = 0.0 if s < 0.0 else 1.0 if s > 1.0 else s
        if (ox + s * sx) ** 2 + (oy + s * sy) ** 2 > length * length:
            continue
        numerator = ox * sy - oy * sx
        nearest = platform if is_platform else solid
        for i, (dx, dy) in enumerate(unit):
            denominator = dx * sy - dy * sx
            if abs(denominator) < 1e-12:
                continue
            t = numerator / denominator
            if 0 <= t < nearest[i] and -1e-9 <= (ox * dy - oy * dx) / denominator <= 1 + 1e-9:
                nearest[i] = t
    return [(s / length, p / length) for s, p in zip(solid, platform)]


@dataclass
class Attributes:
    """Movement constants measured from the engine (Attributes.calibrate);
    None where a probe could not measure one."""
    short_hop: float | None = None
    full_hop: float | None = None
    double_jump: float | None = None
    jumps_max: int | None = None
    run_speed: float | None = None
    air_speed: float | None = None
    fall_speed: float | None = None
    fast_fall_speed: float | None = None
    wall_jump_dx: float | None = None
    wall_jump_dy: float | None = None
    full_hop_reach: float | None = None
    # Each special pressed at the top of a full hop (neutral, up, forward,
    # back, down): the height it then gains above the press and how far it
    # carries sideways; special_rise is the best gain, for reach pricing.
    specials: dict | None = None
    special_rise: float | None = None

    SCALES = {'short_hop': HEIGHT_SCALE, 'full_hop': HEIGHT_SCALE, 'double_jump': HEIGHT_SCALE, 'jumps_max': 5.0,
              'run_speed': SPEED_SCALE, 'air_speed': SPEED_SCALE, 'fall_speed': SPEED_SCALE,
              'fast_fall_speed': SPEED_SCALE, 'wall_jump_dx': 50.0, 'wall_jump_dy': 50.0}

    def vector(self):
        return [0.0 if getattr(self, name) is None else getattr(self, name) / self.SCALES[name]
                for name in ATTRIBUTE_NAMES]

    @staticmethod
    def path(world):
        return CALIBRATION / f'{world.origin.id}-{world.session.executable_sha256[:12]}.json'

    @classmethod
    def load_or_calibrate(cls, world):
        path = cls.path(world)
        if path.is_file():
            value = json.loads(path.read_text())
            if value.get('schema') == CALIBRATION_SCHEMA:
                return cls(**value['attributes'])
            # An older schema: measure again rather than serve a partial record.
        attributes = cls.calibrate(world)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({'schema': CALIBRATION_SCHEMA, 'origin': world.origin.id,
                                    'executable_sha256': world.session.executable_sha256,
                                    'attributes': asdict(attributes)}, indent=1) + '\n')
        return attributes

    @classmethod
    def calibrate(cls, world):
        """Probe the engine from a standing state: hops, double jumps, falls,
        air and run speed, and a wall jump where a wall is within reach."""
        probes = Probes(world)
        try:
            return probes.run()
        finally:
            probes.close()


class Probes:
    """Per-tick walks from a standing snapshot; each probe forks its own."""
    LIMIT = 300

    def __init__(self, world):
        self.world, self.origin = world, world.origin
        self.techniques = T.Techniques(self.origin)
        self.neutral = self.origin.neutral()
        self.stand = world.root.keep()
        program = R.Program([R.Step(self.neutral, 0, SETTLE + 60, 'grounded'),
                             R.Step(self.neutral, 0, SETTLE + 60, 'actionable')], 2 * (SETTLE + 60))
        result = self.stand.programs([program])[0]
        if isinstance(result, R.RouteExecutionError):
            raise result
        if result.pads:
            self.stand.step(result.pads)
        state = self.stand.state
        require(not state['ground_or_air'] and not state['input_disabled'] and not state['terminal'],
                'calibration needs a grounded, input-enabled standing state')
        self.state = state
        self.squat = round(state['jumpsquat'])
        self.facing = 1 if state['facing'] > 0 else -1

    def close(self):
        self.stand.close()

    def walk(self, plan):
        """Step a fresh fork tick by tick; `plan(states)` returns the next pad or
        None to stop. Returns the states after each tick."""
        probe = self.stand.keep()
        states = []
        try:
            while len(states) < self.LIMIT:
                pad = plan(states)
                if pad is None or probe.state['terminal']:
                    break
                states.append(probe.step((pad,)))
        finally:
            probe.close()
        return states

    def pad(self, buttons=(), stick=(0, 0)):
        return self.origin.pad(buttons, stick, triggers=(TRIGGER, 0) if 'L' in buttons else (0, 0))

    def hop(self, hold, stick=(0, 0), then=None):
        """Jump with X held `hold` ticks, then `then(states)` or neutral until landing."""
        flown = []
        def plan(states):
            n = len(states)
            if n < hold:
                return self.pad(('X',), stick)
            if states and states[-1]['ground_or_air']:
                flown.append(n)
            elif flown:
                return None     # landed
            return then(states) if then else self.neutral
        return self.walk(plan)

    @staticmethod
    def apex(states, y0):
        return max((s['position'][1] - y0 for s in states), default=0.0)

    def run(self):
        y0 = self.state['position'][1]
        out = Attributes()
        short = self.hop(1)
        full = self.hop(self.squat + 1)
        airborne = [s for s in full if s['ground_or_air']]
        if airborne:
            out.short_hop = round(self.apex(short, y0), 3)
            out.full_hop = round(self.apex(full, y0), 3)
            out.fall_speed = round(max(-s['velocity'][1] for s in airborne), 3)
        out.double_jump, out.jumps_max = self.double_jumps(y0)
        fast = self.hop(self.squat + 1, then=lambda states: self.pad(stick=T.STICKS['down'])
                        if states[-1]['velocity'][1] < 0 else self.neutral)
        falling = [s for s in fast if s['ground_or_air']]
        if falling:
            out.fast_fall_speed = round(max(-s['velocity'][1] for s in falling), 3)
        drift = T.STICKS['right' if self.facing > 0 else 'left']
        flight = self.hop(self.squat + 1, drift, then=lambda states: self.pad(stick=drift))
        if any(s['ground_or_air'] for s in flight):
            out.air_speed = round(max(abs(s['velocity'][0]) for s in flight if s['ground_or_air']), 3)
            out.full_hop_reach = round(abs(flight[-1]['position'][0] - self.state['position'][0]), 3)
        out.run_speed = self.run_speed()
        if self.state['can_wall_jump'] and out.full_hop_reach is not None:
            out.wall_jump_dx, out.wall_jump_dy = self.wall_jump(out)
        out.specials = self.specials()
        rises = [v['rise'] for v in out.specials.values()]
        out.special_rise = round(max(rises), 3) if rises else None
        return out

    def specials(self):
        """Each special pressed once at the top of a full hop: the height
        gained above the press and the sideways carry until landing or 200
        ticks. Nothing per fighter: a special that does not move the fighter
        measures zero."""
        out = {}
        forward = T.STICKS['right' if self.facing > 0 else 'left']
        back = T.STICKS['left' if self.facing > 0 else 'right']
        for name, stick in (('neutral', (0, 0)), ('up', T.STICKS['up']), ('forward', forward),
                            ('back', back), ('down', T.STICKS['down'])):
            pressed = []
            def plan(states):
                n = len(states)
                if n <= self.squat:
                    return self.pad(('X',))
                last = states[-1]
                if not pressed:
                    if last['ground_or_air'] and last['velocity'][1] < 0:
                        pressed.append(n)
                        return self.pad(('B',), stick)
                    return self.neutral
                if n - pressed[0] > 200 or (not last['ground_or_air'] and n - pressed[0] > 2):
                    return None
                return self.neutral
            states = self.walk(plan)
            if not pressed or pressed[0] >= len(states):
                continue
            x0, y0 = states[pressed[0] - 1]['position']
            after = states[pressed[0]:]
            out[name] = {'rise': round(max((s['position'][1] - y0 for s in after), default=0.0), 3),
                         'dx': round(max((abs(s['position'][0] - x0) for s in after), default=0.0), 3),
                         'ticks': len(after)}
        return out

    def double_jumps(self, y0):
        """Height gained by an aerial jump pressed once falling, and how many
        aerial jumps the fighter has, by pressing after each apex until the
        count stops rising."""
        presses, gains = [], []      # presses: (index of the state after the press, jumps used before it)
        def plan(states):
            n = len(states)
            if n <= self.squat:
                return self.pad(('X',))
            last = states[-1]
            if not last['ground_or_air']:
                return None if n > self.squat + 1 else self.neutral
            if last['velocity'][1] < 0 and (not presses or n - presses[-1][0] > 2) and len(presses) < 8:
                if presses and states[presses[-1][0] - 1]['jumps_used'] == presses[-1][1]:
                    return None     # the last press added nothing: no jumps left
                presses.append((n + 1, last['jumps_used']))
                return self.pad(('X',))
            return self.neutral
        states = self.walk(plan)
        for index, before in presses:
            if index <= len(states) and states[index - 1]['jumps_used'] > before:
                y = states[index - 1]['position'][1]
                gains.append(max((s['position'][1] - y for s in states[index - 1:]), default=0.0))
        jumps_max = max((s['jumps_used'] for s in states), default=None)
        return (round(gains[0], 3) if gains else None), jumps_max

    def run_speed(self):
        for side in (self.facing, -self.facing):
            stick = T.STICKS['right' if side > 0 else 'left']
            states = self.walk(lambda states: self.pad(stick=stick) if len(states) < 60 else None)
            if states and not any(s['ground_or_air'] for s in states):
                return round(max(abs(s['velocity'][0]) for s in states), 3)
        return None

    def wall_jump(self, out):
        """Displacement over the 20 ticks after a wall jump off the nearest solid
        wall the stand floor leads to, or None where no wall is within reach."""
        x0, y0 = self.state['position']
        reach = out.full_hop_reach + (out.run_speed or 0) * 60
        walls = []
        for x1, y1, x2, y2, kind, platform, enabled in self.world.lines:
            if not enabled or platform or kind in (1, 2) or abs(x2 - x1) > abs(y2 - y1):
                continue
            if min(y1, y2) <= y0 + (out.full_hop or 0) and max(y1, y2) >= y0 and abs(x1 - x0) <= reach:
                walls.append((abs(x1 - x0), x1))
        if not walls:
            return None, None
        wx = min(walls)[1]
        side = 1 if wx > x0 else -1
        toward, away = T.STICKS['right' if side > 0 else 'left'], T.STICKS['left' if side > 0 else 'right']
        phase, marks = ['run'], {}
        def plan(states):
            n = len(states)
            last = states[-1] if states else self.state
            if phase[0] == 'run':
                if abs(wx - last['position'][0]) > 0.6 * out.full_hop_reach and n < 200:
                    return self.pad(stick=toward)
                phase[0], marks['jump'] = 'jump', n
            if phase[0] == 'jump':
                if n - marks['jump'] <= self.squat:
                    return self.pad(('X',), toward)
                phase[0] = 'fly'
            if phase[0] == 'fly':
                if last['ground_or_air'] and last['wall']:
                    phase[0], marks['flick'] = 'after', n + 1
                    return self.pad(stick=away)
                if not last['ground_or_air'] and n > marks['jump'] + self.squat + 2:
                    return None     # landed without touching the wall
                return self.pad(stick=toward) if n < marks['jump'] + 150 else None
            if last['motion_id'] == 203:
                marks.setdefault('jumped', n)
            return None if n - marks['flick'] >= 20 else self.neutral
        states = self.walk(plan)
        if 'jumped' not in marks or len(states) < marks['flick'] + 20:
            return None, None
        start, end = states[marks['flick'] - 1]['position'], states[marks['flick'] + 19]['position']
        return round(-side * (end[0] - start[0]), 3), round(end[1] - start[1], 3)


def actionable(state):
    return not state['input_disabled'] and (state['motion_id'] in FREE or bool(state['allow_interrupt']))


def category_of(state):
    kind = category(state['motion_id'])
    if kind in CATEGORIES:
        return kind
    return 'other' if state['allow_interrupt'] else 'attack'


def observation(world, state, goal, attributes, tick0=0):
    """The fixed-order observation (OBSERVATION_NAMES) of a state toward a goal."""
    x, y = state['position']
    vx, vy = state['velocity']
    kind = category_of(state)
    jumps_max = attributes.jumps_max if attributes and attributes.jumps_max else 0
    out = [vx / SPEED_SCALE, vy / SPEED_SCALE, 1.0 if state['facing'] > 0 else -1.0,
           float(bool(state['ground_or_air'])), float(bool(state['on_platform'])),
           state['jumps_used'] / 5.0, max(0, jumps_max - state['jumps_used']) / 5.0,
           float(bool(state['can_wall_jump'])), float(state['wall']), state['wall_jumps_used'] / 2.0,
           float(bool(state['input_disabled'])), float(bool(state['allow_interrupt'])), float(actionable(state)),
           state['anim_frame'] / 60.0, state['jumpsquat'] / 10.0, state['percent'] / 100.0]
    out += [1.0 if kind == c else 0.0 for c in CATEGORIES]
    if goal is None:
        out += [0.0] * len(GOAL_NAMES)
    else:
        gx, gy = goal.position(world, state['tick'])
        dx, dy = gx - x, gy - y
        distance = math.hypot(dx, dy)
        path, descent = world.path(goal, x, y, state['tick'])
        out += [dx / DISTANCE_SCALE, dy / DISTANCE_SCALE, distance / (2 * DISTANCE_SCALE),
                dx / distance if distance else 0.0, dy / distance if distance else 0.0,
                -1.0 if path is None else path / PATH_SCALE, 0.0 if path is None else 1.0, *descent]
    for solid, platform in rays(world.lines_near(x, y + BODY_LIFT, state['tick']), x, y + BODY_LIFT):
        out += [solid, platform]
    out += attributes.vector() if attributes else [0.0] * len(ATTRIBUTE_NAMES)
    out.append((state['tick'] - tick0) / R.MAX_TICKS)
    return out


def descent_direction(field, slot, x, y):
    """Unit vector toward the cheapest neighbouring guide cell, or (0, 0)."""
    cell = None
    for lift in (0, 1, 2, 3):
        candidate = field.cell(x, y + lift * CELL)
        if candidate is None:
            return 0.0, 0.0
        if not field.blocked[candidate]:
            cell = candidate
            break
    if cell is None:
        return 0.0, 0.0
    distances, width, height = field.distances[slot], field.width, field.height
    i, j = cell % width, cell // width
    best, direction = distances[cell], (0.0, 0.0)
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            ni, nj = i + di, j + dj
            if (di or dj) and 0 <= ni < width and 0 <= nj < height:
                d = distances[nj * width + ni]
                if d < best:
                    best, direction = d, (di / math.hypot(di, dj), dj / math.hypot(di, dj))
    return direction


@dataclass
class Start:
    """A parked snapshot at `pads` from the world's root; episodes fork from it."""
    pads: tuple
    snapshot: R.Snapshot
    state: dict = field(repr=False)

    @property
    def tick(self):
        return self.snapshot.tick

    def close(self):
        self.snapshot.close()


class World:
    """One origin's simulation context."""

    def __init__(self, session, prefix=(), ticks=TRACK_TICKS, calibrate=True, geometry=True, sticks='compact'):
        self.session, self.origin = session, session.origin
        self.server = R.RouteServer(session)
        self.prefix = tuple(prefix)
        self.root = self.server.keep(self.prefix)
        self.track = target_track(session, ticks)
        self.lines = self.root.geometry()
        self.guide = None
        if geometry:
            with self.root.keep() as walker:
                self.guide = Guide.build(walker, self.origin.neutral(), self.track, ticks)
        self.actions = Actions(self.origin, sticks)
        self._fields, self._buckets = OrderedDict(), {}
        # Sims take the server's binary state reply where it has one (a server
        # built before route_server.c 'T' stops on it); the dict is the same.
        self.binary = self.root.supports_binary_step()
        self.attributes = Attributes.load_or_calibrate(self) if calibrate else Attributes()

    def close(self):
        self.root.close()
        self.server.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def sample_field(self, tick):
        """The guide's field whose sample covers `tick`, or None without geometry."""
        if self.guide is None:
            return None
        samples = self.guide.samples
        return next((f for start, f in reversed(samples) if start <= tick), samples[0][1])

    def sample_tick(self, tick):
        if self.guide is None:
            return 0
        return next((start for start, _ in reversed(self.guide.samples) if start <= tick), self.guide.samples[0][0])

    def sample_lines(self, tick):
        field = self.sample_field(tick)
        return self.lines if field is None else field.lines

    def lines_near(self, x, y, tick):
        """The sample's enabled lines within RAY_MAX of a point: lines are
        bucketed per sample into RAY_MAX squares, so a ray cast tests a few
        lines rather than the whole course."""
        key = self.sample_tick(tick)
        buckets = self._buckets.get(key)
        if buckets is None:
            buckets = self._buckets[key] = {}
            for line in self.sample_lines(tick):
                if not line[6]:
                    continue
                for i in range(math.floor(min(line[0], line[2]) / RAY_MAX) - 1, math.floor(max(line[0], line[2]) / RAY_MAX) + 2):
                    for j in range(math.floor(min(line[1], line[3]) / RAY_MAX) - 1, math.floor(max(line[1], line[3]) / RAY_MAX) + 2):
                        buckets.setdefault((i, j), []).append(line)
        return buckets.get((math.floor(x / RAY_MAX), math.floor(y / RAY_MAX)), ())

    def field_for(self, goal, tick):
        """A field whose only target is the goal point, cached per goal cell and
        geometry sample; None for target goals (the guide serves them)."""
        if goal.kind == 'target':
            return self.sample_field(tick)
        key = (self.sample_tick(tick), math.floor(goal.x / GOAL_CELL), math.floor(goal.y / GOAL_CELL))
        field = self._fields.get(key)
        if field is None:
            field = Field(self.sample_lines(tick), {0: [(goal.x, goal.y)]})
            self._fields[key] = field
            if len(self._fields) > 256:
                self._fields.popitem(last=False)
        else:
            self._fields.move_to_end(key)
        return field

    def path(self, goal, x, y, tick):
        """(guide distance or None, descent direction) from (x, y) to the goal."""
        field = self.field_for(goal, tick)
        if field is None:
            return None, (0.0, 0.0)
        slot = goal.slot if goal.kind == 'target' else 0
        distance = field.distance(slot, x, y)
        return distance, descent_direction(field, slot, x, y)

    def floor_under(self, state, tick=None):
        """Index into the sample's lines of the floor under a grounded state, or None."""
        if state['ground_or_air']:
            return None
        lines = self.sample_lines(state['tick'] if tick is None else tick)
        x, y = state['position']
        best = None
        for i, (x0, y0, x1, y1, kind, _, enabled) in enumerate(lines):
            if not enabled or kind != 1 or abs(x1 - x0) < 1e-6 or not min(x0, x1) - 1 <= x <= max(x0, x1) + 1:
                continue
            error = abs(y - (y0 + (y1 - y0) * (x - x0) / (x1 - x0)))
            if error <= FLOOR_TOLERANCE and (best is None or error < best[0]):
                best = (error, i)
        return None if best is None else best[1]

    def start(self, pads=()):
        pads = tuple(pads)
        snapshot = self.root.keep(pads)
        return Start(pads, snapshot, snapshot.state)

    def start_recorded(self, tick):
        """The origin's recording cut `tick` inputs after the prefix."""
        recorded = self.origin.recorded.pads
        require(recorded[:len(self.prefix)] == self.prefix, 'the recording does not start with the prefix')
        return self.start(recorded[len(self.prefix):tick])

    def record(self, sim):
        """The sim's current state as a start other episodes fork from."""
        return self.start(sim.pads)

    def start_archive(self, path, rng, count):
        """`count` starts chosen by `rng` from a search's archive starts
        (Search.dump_starts: grounded, input-enabled, free-movement cells)."""
        with gzip.open(path, 'rt') as source:
            value = json.load(source)
        require(value.get('schema') == 'btt.archive-starts.v1', 'not an archive starts file')
        require(tuple(R.Pad.from_hex(h) for h in value['prefix']) == self.prefix, 'archive prefix differs from the world')
        chosen = rng.sample(value['cells'], min(count, len(value['cells'])))
        return [self.start(tuple(R.Pad.from_hex(c['pads'][i:i + 16]) for i in range(0, len(c['pads']), 16)))
                for c in chosen]

    def verify(self, sim):
        """Cold-run the sim's route; the run must last the route's length."""
        result = self.session.run(sim.route(), full=False)
        require(result.ticks == len(sim.pads), f'cold run stopped early: {R.summary(result)}')
        return result


class Sim:
    """One episode over one snapshot process."""

    def __init__(self, world, start, goal=None, actions=None, k=DEFAULT_K, observe=True):
        self.world, self.actions, self.k = world, actions or world.actions, k
        self.start, self.goal, self.snap = start, goal, None
        self.observing = observe     # False: steps return None instead of an observation (benchmarks)
        self.reset()

    def reset(self, start=None, goal=None):
        if self.snap is not None:
            self.snap.close()
        if start is not None:
            self.start = start
        if goal is not None:
            self.goal = goal
        self.snap = self.start.snapshot.keep()
        self.pads = list(self.start.pads)
        self.state, self.tick = self.snap.state, self.snap.tick
        self.episode_start, self.done, self.reached = self.tick, False, reached(self.state, self.goal, self.world)
        return self.observe()

    def close(self):
        if self.snap is not None:
            self.snap.close()
            self.snap = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def observe(self, goal=None):
        if not self.observing and goal is None:
            return None
        return observation(self.world, self.state, self.goal if goal is None else goal, self.world.attributes,
                           self.episode_start)

    def route(self):
        return R.Route(self.world.origin.id, self.world.prefix + tuple(self.pads))

    def _advance(self, state, pads):
        self.pads += list(pads)
        self.state, self.tick = state, state['tick']
        self.reached = reached(state, self.goal, self.world)
        self.done = bool(state['terminal']) or self.reached
        return {'state': state, 'reached': self.reached, 'done': self.done, 'ticks': len(pads)}

    def step_pads(self, pads):
        require(not self.done, 'the episode has ended; reset it')
        pads = tuple(pads)
        info = self._advance(self.snap.step(pads, self.world.binary), pads)
        return self.observe(), info

    def step_ticks(self, action, k=None):
        previous = self.pads[-1] if self.pads else None
        return self.step_pads(self.actions.pads(action, k or self.k, previous))

    def step_program(self, program):
        """Run a program (or plain pad sequence) as the server does, then advance
        the episode by the pads it actually held. Costs two runs of the pads."""
        require(not self.done, 'the episode has ended; reset it')
        result = self.snap.programs([program])[0]
        if isinstance(result, R.RouteExecutionError):
            raise result
        if result.pads:
            state = self.snap.step(result.pads)
            require(state['hash'] == result.state['hash'], 'program replay diverged from its run')
            self._advance(state, result.pads)
        return self.observe(), result


class SimBatch:
    """Sims stepped together. Each sim is its own snapshot process, so a batch
    step is pipelined on one thread: every request is sent, then every reply is
    read in order (a reply waits only for its own process), with the Python
    bookkeeping and observation of each sim done as its reply arrives while the
    later sims are still running. Programs still run on a thread per sim: the
    program request itself forks and waits inside the server."""

    def __init__(self, world, starts, goals=None, actions=None, k=DEFAULT_K, workers=None, observe=True):
        goals = goals if goals is not None else [None] * len(starts)
        require(len(goals) == len(starts), 'one goal per start')
        self.sims = [Sim(world, start, goal, actions, k, observe) for start, goal in zip(starts, goals)]
        self.pool = ThreadPoolExecutor(workers or len(self.sims))

    def reset_all(self):
        return [sim.reset() for sim in self.sims]

    def step_all(self, actions, k=None):
        """As Sim.step_ticks on every sim, in one pipelined round."""
        binary = self.sims[0].world.binary if self.sims else False
        held = []
        for sim, action in zip(self.sims, actions):
            require(not sim.done, 'the episode has ended; reset it')
            pads = sim.actions.pads(action, k or sim.k, sim.pads[-1] if sim.pads else None)
            sim.snap.send_step(pads, binary)
            held.append(pads)
        out, error = [], None
        for sim, pads in zip(self.sims, held):
            try:
                state = sim.snap.receive_step()
            except Exception as failure:      # keep reading: every other sim still owes a reply
                error = error or failure
                continue
            info = sim._advance(state, pads)
            out.append((sim.observe(), info))
        if error is not None:
            raise error
        return out

    def programs_all(self, programs):
        return list(self.pool.map(lambda pair: pair[0].step_program(pair[1]), zip(self.sims, programs)))

    def close(self):
        self.pool.shutdown()
        for sim in self.sims:
            sim.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def main():
    parser = argparse.ArgumentParser(description='calibrate an origin and print its attributes and a sample observation')
    parser.add_argument('--origin', required=True, help='qualified or calibrated case id')
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--recalibrate', action='store_true', help='measure again even when a cache exists')
    args = parser.parse_args()
    from puzzles import find_origin
    origin = find_origin(args.origin)
    with R.RouteSession(args.build_dir / 'scene-start-probe', args.asset_root, origin) as session:
        with World(session, calibrate=False) as world:
            path = Attributes.path(world)
            if args.recalibrate and path.is_file():
                path.unlink()
            world.attributes = Attributes.load_or_calibrate(world)
            print(json.dumps(asdict(world.attributes), indent=1))
            with Sim(world, world.start(), Goal.target(0)) as sim:
                print(json.dumps(dict(zip(OBSERVATION_NAMES, sim.observe()))))


if __name__ == '__main__':
    main()
