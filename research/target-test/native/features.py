#!/usr/bin/env python3
"""State features shared by the simulation wrapper, the search and learned
models.

A learned price is only as good as the agreement between the features it was
trained on and the ones the search computes when it asks: this module is the
one definition both use. It has no dependencies beyond the standard library,
so search.py imports it without the learning stack, and nothing here talks to
the engine: a feature is a function of a state dict (as the route server and
the branch log report it), the collision lines the guide sampled for the
state's tick, the target's position on that tick, the guide's own path length
and the fighter's measured attributes.

Normalisation is fixed (sim.py's constants), so fighter differences enter only
through the measured attributes; motion ids never enter raw, only through the
search's motion category.
"""
from __future__ import annotations

import math

RAYS = 16            # rays at equal angles from the body point
RAY_MAX = 60.0       # stage units; a ray that hits nothing reports 1.0 (the goal path carries the far field)
BODY_LIFT = 4.0      # ray origin above the position: a standing fighter's position is on its floor line
SPEED_SCALE, HEIGHT_SCALE, DISTANCE_SCALE, PATH_SCALE = 5.0, 100.0, 100.0, 400.0
MAX_TICKS = 10000         # the native ceiling (route.MAX_TICKS); time features are fractions of it
CATEGORIES = ('free', 'damage', 'special-fall', 'ledge', 'attack', 'other')
FIGHTER_NAMES = ('vx', 'vy', 'facing', 'airborne', 'on_platform', 'jumps_used', 'jumps_left', 'can_wall_jump',
                 'wall', 'wall_jumps_used', 'input_disabled', 'allow_interrupt', 'actionable', 'anim_frame',
                 'jumpsquat', 'percent') + tuple(f'category_{c}' for c in CATEGORIES)
RAY_NAMES = tuple(f'ray_{i}_{kind}' for i in range(RAYS) for kind in ('solid', 'platform'))
# The critic's input: the fighter, the goal target, the course's remaining
# work, the local geometry and the measured attributes (sim.Attributes order).
TARGET_NAMES = ('target_dx', 'target_dy', 'target_distance', 'target_cos', 'target_sin', 'target_prior',
                'target_prior_ratio', 'remaining', 'time')
ATTRIBUTE_COUNT = 10
CRITIC_SCHEMA = 'btt.critic-features.v1'
CRITIC_NAMES = FIGHTER_NAMES + TARGET_NAMES + RAY_NAMES + tuple(f'attribute_{i}' for i in range(ATTRIBUTE_COUNT))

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


class LineIndex:
    """One line set bucketed into RAY_MAX squares, so a ray cast tests the few
    lines that can reach it rather than the whole course."""

    def __init__(self, lines):
        self.buckets = {}
        for line in lines:
            if not line[6]:
                continue
            for i in range(math.floor(min(line[0], line[2]) / RAY_MAX) - 1, math.floor(max(line[0], line[2]) / RAY_MAX) + 2):
                for j in range(math.floor(min(line[1], line[3]) / RAY_MAX) - 1, math.floor(max(line[1], line[3]) / RAY_MAX) + 2):
                    self.buckets.setdefault((i, j), []).append(line)

    def near(self, x, y):
        return self.buckets.get((math.floor(x / RAY_MAX), math.floor(y / RAY_MAX)), ())


def kind_of(category, allow_interrupt):
    """The motion category a feature names: the search's category where it
    is one of CATEGORIES, else an interruptible motion counts as 'other' and
    an uninterruptible one as 'attack'."""
    if category in CATEGORIES:
        return category
    return 'other' if allow_interrupt else 'attack'


# The state fields the features read, as the archive tree dump keeps them.
STATE_FIELDS = ('tick', 'position', 'velocity', 'facing', 'ground_or_air', 'on_platform', 'jumps_used',
                'can_wall_jump', 'wall', 'wall_jumps_used', 'input_disabled', 'allow_interrupt', 'anim_frame',
                'jumpsquat', 'percent', 'broken_targets')


def fighter(state, kind, actionable, jumps_max):
    """The fighter block (FIGHTER_NAMES): `kind` is the search's motion
    category, `actionable` whether the fighter takes input now."""
    vx, vy = state['velocity']
    out = [vx / SPEED_SCALE, vy / SPEED_SCALE, 1.0 if state['facing'] > 0 else -1.0,
           float(bool(state['ground_or_air'])), float(bool(state['on_platform'])),
           state['jumps_used'] / 5.0, max(0, (jumps_max or 0) - state['jumps_used']) / 5.0,
           float(bool(state['can_wall_jump'])), float(state['wall']), state['wall_jumps_used'] / 2.0,
           float(bool(state['input_disabled'])), float(bool(state['allow_interrupt'])), float(actionable),
           state['anim_frame'] / 60.0, state['jumpsquat'] / 10.0, state['percent'] / 100.0]
    out += [1.0 if kind == c else 0.0 for c in CATEGORIES]
    return out


def local_rays(index, x, y):
    out = []
    for solid, platform in rays(index.near(x, y + BODY_LIFT), x, y + BODY_LIFT):
        out += [solid, platform]
    return out


def critic(state, kind, actionable, target, prior, index, attributes, jumps_max, remaining):
    """The critic's input (CRITIC_NAMES) for pricing `state` toward one
    target: `target` is the target's position on the state's tick, `prior`
    the guide's path length to it (the straight line where it has none),
    `index` a LineIndex of the guide's lines for the tick, `attributes` the
    measured attribute vector (sim.Attributes.vector) and `remaining` the
    count of unbroken targets."""
    x, y = state['position']
    dx, dy = target[0] - x, target[1] - y
    distance = math.hypot(dx, dy)
    out = fighter(state, kind, actionable, jumps_max)
    out += [dx / DISTANCE_SCALE, dy / DISTANCE_SCALE, distance / (2 * DISTANCE_SCALE),
            dx / distance if distance else 0.0, dy / distance if distance else 0.0,
            prior / PATH_SCALE, prior / distance if distance > 1 else 1.0,
            remaining / 10.0, state['tick'] / MAX_TICKS]
    out += local_rays(index, x, y)
    out += list(attributes) if attributes else [0.0] * ATTRIBUTE_COUNT
    return out
