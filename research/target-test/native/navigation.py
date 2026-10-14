"""Parameterized, sustained movement proposals. No course coordinates or routes.

A maneuver is a jump chain with optional wall jumps, an air dodge and an
aerial, compiled to a server program whose steps wait on the fighter's own
state (actionable, airborne, wall contact) rather than on fixed tick counts.
The search samples a broad batch from one snapshot, then refines the batch's
best families by mutating their timing, drift and angles. Physics, collisions
and success still come from the native runner.
"""
from dataclasses import dataclass, replace
import math

import route as R


@dataclass(frozen=True)
class Maneuver:
    kind: str
    side: int
    run: int
    first: int
    second: int
    angle: int
    turn: int
    finish: int
    attack: bool

    @classmethod
    def sample(cls, state, toward, rng):
        kinds = ['double', 'double-dodge']
        if state['can_wall_jump']:
            kinds += ['wall-double', 'wall-double-dodge', 'double-wall-dodge']
        side = toward if rng.random() < 0.75 else -toward
        return cls(rng.choice(kinds), side, rng.randint(1, 24), rng.randint(1, 32),
                   rng.randint(1, 28), rng.randint(15, 90), rng.choice((1, 1, 1, 0, -1)),
                   rng.randint(8, 32), rng.random() < 0.5)

    def mutate(self, rng):
        bounds = {'run': (1, 30), 'first': (1, 40), 'second': (1, 40),
                  'angle': (1, 90), 'finish': (1, 40)}
        values = {}
        for name in rng.sample(list(bounds), rng.choice((1, 2))):
            lo, hi = bounds[name]
            radius = 10 if name == 'angle' else rng.choice((2, 5, 10))
            values[name] = max(lo, min(hi, getattr(self, name) + rng.randint(-radius, radius)))
        if rng.random() < 0.15:
            values['turn'] = rng.choice((-1, 0, 1))
        if rng.random() < 0.1:
            values['attack'] = not self.attack
        return replace(self, **values)

    def program(self, origin, state, limit):
        S = R.Step
        pad = origin.pad
        drift = pad(stick=(self.side * 80, 0))
        after = pad(stick=(self.side * self.turn * 80, 0))
        steps = [S(drift, 0, 30, 'actionable')]
        if not state['ground_or_air']:
            # Release X, build speed, and hold both jump and full drift through
            # the fighter's own squat. Never substitute neutral for takeoff drift.
            steps += [S(drift, self.run, self.run),
                      S(pad(('X',), stick=(self.side * 80, 0)),
                        round(state['jumpsquat']) + 1, round(state['jumpsquat']) + 1)]
        steps += [S(drift, 1, 8, 'airborne'), S(drift, self.first, self.first)]

        def wall():
            # Contact then a fresh stick flick; give the wall jump time to leave
            # the wall before steering back toward the destination.
            steps.extend((S(drift, 0, 35, 'wall'),
                          S(pad(stick=(-self.side * 80, 0)), 1, 1), S(after, 3, 3)))

        if self.kind.startswith('wall'):
            wall()
        steps += [S(pad(('X',), stick=(self.side * 80, 0)), 1, 1),
                  S(after, self.second, self.second)]
        if self.kind.startswith('double-wall'):
            wall()
        if self.kind.endswith('dodge'):
            radians = math.radians(self.angle)
            stick = (self.side * round(80 * math.cos(radians)), round(80 * math.sin(radians)))
            steps += [S(pad(('L',), stick=stick, triggers=(140, 0)), 1, 1)]
        if self.attack:
            steps += [S(pad(stick=(self.side * self.turn * 80, 0), cstick=(0, 80)), 1, 1)]
        steps += [S(after, self.finish, self.finish)]
        return R.Program(steps, limit)


def refine(run, origin, state, toward, count, limit, rng, score):
    """One broad batch and one local batch. Native stops cannot become elites.
    All choices use the caller's seeded RNG; completion order cannot affect them.
    Returns programs and their outcomes, just like ordinary search expansion.
    """
    broad = (count + 1) // 2
    options = [Maneuver.sample(state, toward, rng) for _ in range(broad)]
    programs = [o.program(origin, state, limit) for o in options]
    outcomes = run(programs)
    ranked = sorted(((min((score(s) for s in result.arrivals() if not s['terminal']),
                         default=math.inf), i) for i, result in enumerate(outcomes)
                     if not isinstance(result, R.RouteExecutionError)),
                    key=lambda pair: pair)
    ranked = [(value, i) for value, i in ranked if math.isfinite(value)]
    # Preserve distinct technique families before filling remaining elite slots.
    elites, families = [], set()
    for _, i in ranked:
        if len(elites) >= 4:
            break
        if options[i].kind not in families:
            elites.append(options[i])
            families.add(options[i].kind)
    for _, i in ranked:
        if len(elites) >= 4:
            break
        if options[i] not in elites:
            elites.append(options[i])
    rest = count - broad
    more = [(rng.choice(elites).mutate(rng) if elites else Maneuver.sample(state, toward, rng)).program(origin, state, limit)
            for _ in range(rest)]
    if more:
        outcomes += run(more)
        programs += more
    return programs, outcomes
