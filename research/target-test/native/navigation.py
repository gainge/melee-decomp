"""Parameterized, sustained movement proposals. No course coordinates or routes.

The search samples broad jump chains then refines their timing from the same
snapshot. Physics, collisions, and success still come from the native runner.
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


def drift_sample(side, rng):
    # Full drift stays common; partial drift and braking are independent at
    # every action boundary, rather than shared by the remainder of a chain.
    return side * rng.choice((80, 80, 80, 40, 20, 0, -20, -40, -80))


@dataclass(frozen=True)
class Phase:
    action: str
    wait: int
    drift: int
    anchor: str = 'none'
    side: int = 1
    angle: int = 90

    @classmethod
    def sample(cls, side, can_wall, rng):
        action = rng.choice(('coast', 'jump', 'jump', 'dodge') + (('wall',) if can_wall else ()))
        angle = rng.randint(0, 90)
        return cls(action, rng.choice((0, 0, rng.randint(1, 32))), drift_sample(side, rng),
                   'falling' if action != 'wall' and rng.random() < .2 else 'none',
                   side if rng.random() < .75 else -side, angle if side > 0 else 180 - angle)


@dataclass(frozen=True)
class Continuation:
    """Editable action sequence, also usable from an already airborne snapshot.

    No mandatory aerial jump or delay. Repeated jumps are allowed for fighters
    with multiple jumps; the native runner decides whether an input takes effect.
    Only wall-jump capability is available as a proposal gate in the observation.
    """
    run: int
    takeoff: int
    phases: tuple
    finish: int
    finish_drift: int
    attack: tuple
    can_wall: bool

    @property
    def kind(self):
        return tuple(p.action for p in self.phases)

    @classmethod
    def sample(cls, state, toward, rng):
        side = toward if rng.random() < .75 else -toward
        phases = []
        for _ in range(rng.choice((1, 2, 2, 3))):
            phases.append(Phase.sample(side, state['can_wall_jump'], rng))
            if phases[-1].action == 'dodge':
                break
        return cls(rng.randint(0, 24), side * 80, tuple(phases), rng.randint(8, 32),
                   drift_sample(side, rng), rng.choice(((0, 0), (0, 0), (0, 80), (80, 0), (-80, 0), (0, -80))),
                   bool(state['can_wall_jump']))

    def mutate(self, rng):
        result = self
        for _ in range(rng.choice((1, 2))):
            phases = list(result.phases)
            index = rng.randrange(len(phases))
            phase = phases[index]
            field = rng.choice(('wait', 'wait', 'drift', 'drift', 'angle', 'anchor',
                                'action', 'insert', 'delete', 'run', 'takeoff', 'finish', 'finish_drift', 'attack'))
            if field == 'wait':
                phase = replace(phase, wait=max(0, min(40, phase.wait + rng.choice((-10, -5, -2, -1, 1, 2, 5, 10)))))
            elif field == 'drift':
                phase = replace(phase, drift=max(-80, min(80, phase.drift + rng.choice((-40, -20, -5, 5, 20, 40)))))
            elif field == 'angle':
                phase = replace(phase, angle=max(0, min(180, phase.angle + rng.choice((-15, -5, -1, 1, 5, 15)))))
            elif field == 'anchor':
                phase = replace(phase, anchor='none' if phase.anchor == 'falling' else 'falling')
            elif field == 'action':
                sampled = Phase.sample(phase.side, self.can_wall, rng)
                phase = replace(phase, action=sampled.action, side=sampled.side)
            phases[index] = phase
            if field == 'insert' and len(phases) < 4:
                phases.insert(rng.randrange(len(phases) + 1), Phase.sample(phase.side, self.can_wall, rng))
            elif field == 'delete' and len(phases) > 1:
                phases.pop(index)
            # A dodge commits the fighter. Its subsequent coast/attack is the
            # tail; don't spend this option's budget requesting more air actions.
            first_dodge = next((i for i, p in enumerate(phases) if p.action == 'dodge'), len(phases) - 1)
            result = replace(result, phases=tuple(phases[:first_dodge + 1]))
            if field in ('run', 'finish'):
                value = getattr(result, field) + rng.choice((-10, -5, -1, 1, 5, 10))
                result = replace(result, **{field: max(0, min(40, value))})
            elif field in ('takeoff', 'finish_drift'):
                result = replace(result, **{field: drift_sample(1, rng)})
            elif field == 'attack':
                result = replace(result, attack=rng.choice(((0, 0), (0, 80), (80, 0), (-80, 0), (0, -80))))
        return result

    def program(self, origin, state, limit):
        S, pad = R.Step, origin.pad
        # An actionable airborne snapshot can continue immediately. Waiting
        # for a committed action uses neutral input, preserving the sampled
        # drift phases rather than applying an unparameterized run-up in air.
        steps = [S(origin.neutral(), 0, 90, 'actionable')]
        if not state['ground_or_air']:
            drift = pad(stick=(self.takeoff, 0))
            steps += [S(drift, max(1, self.run), max(1, self.run)),
                      S(pad(('X',), stick=(self.takeoff, 0)),
                        round(state['jumpsquat']) + 1, round(state['jumpsquat']) + 1),
                      S(drift, 0, 8, 'airborne')]
        for phase in self.phases:
            drift = pad(stick=(phase.drift, 0))
            if phase.anchor != 'none':
                steps.append(S(drift, 0, 90, phase.anchor))
            if phase.wait:
                steps.append(S(drift, phase.wait, phase.wait))
            if phase.action == 'jump':
                # Release X even when continuing from a checkpoint on a held
                # jump. Each subsequent phase owns its drift/countersteer.
                steps += [S(drift, 1, 1), S(pad(('X',), stick=(phase.drift, 0)), 1, 1)]
            elif phase.action == 'wall':
                steps += [S(pad(stick=(phase.side * 80, 0)), 0, 35, 'wall'),
                          S(pad(stick=(-phase.side * 80, 0)), 1, 1)]
            elif phase.action == 'dodge':
                angle = math.radians(phase.angle)
                stick = (round(80 * math.cos(angle)), round(80 * math.sin(angle)))
                steps += [S(drift, 1, 1), S(pad(('L',), stick=stick, triggers=(140, 0)), 1, 1)]
        if self.attack != (0, 0):
            steps.append(S(pad(stick=(self.finish_drift, 0), cstick=self.attack), 1, 1))
        steps.append(S(pad(stick=(self.finish_drift, 0)), self.finish, self.finish))
        return R.Program(steps, limit)


@dataclass(frozen=True)
class GroundTravel:
    """Reach/reposition on the ground without automatically taking off again."""
    kind: str
    side: int
    drift: int
    angle: int
    height: float
    run: int
    reverse: int

    @classmethod
    def sample(cls, state, toward, rng):
        side = toward if rng.random() < .75 else -toward
        kind = rng.choice(('land', 'waveland')) if state['ground_or_air'] else 'dash'
        return cls(kind, side, drift_sample(side, rng), rng.choice((10, 20, 30, 45, 90)),
                   rng.choice((2., 4., 8., 12.)), rng.randint(4, 32),
                   rng.randint(4, 20) if rng.random() < .25 else 0)

    def program(self, origin, state, limit):
        S, pad = R.Step, origin.pad
        drift = pad(stick=(self.drift, 0))
        steps = []
        if self.kind == 'waveland':
            angle = math.radians(self.angle)
            dodge = (self.side * round(80 * math.cos(angle)), -round(80 * math.sin(angle)))
            steps += [S(drift, 1, 1), S(drift, 0, 90, 'near-floor', self.height),
                      S(pad(('L',), stick=dodge, triggers=(140, 0)), 1, 1),
                      S(origin.neutral(), 0, 40, 'grounded')]
        elif self.kind == 'land':
            steps.append(S(drift, 0, 90, 'grounded'))
        if self.kind != 'dash' or state['motion_id'] in (42, 43):
            # The broad 'actionable' predicate admits normal Landing before
            # its IASA window. A dash flick then expires in landing lag and
            # becomes a walk. Let the native landing animation actually end.
            steps.append(S(origin.neutral(), 0, 40, 'motion-changed'))
        # Release held buttons/stick, wait out landing lag, then attempt a
        # fresh dash. No jump is attached to the end of a successful landing.
        steps += [S(origin.neutral(), 1, 40, 'actionable'),
                  S(pad(stick=(self.side * 80, 0)), self.run, self.run)]
        if self.reverse:
            steps.append(S(pad(stick=(-self.side * 80, 0)), self.reverse, self.reverse))
        return R.Program(steps, limit)


def refine(run, origin, state, toward, count, limit, rng, score, composable=False, memory=None):
    """One broad batch and one local batch. Native stops cannot become elites.
    All choices use the caller's seeded RNG; completion order cannot affect them.
    Returns programs and their outcomes, just like ordinary search expansion.
    """
    broad = (count + 1) // 2
    proposal = Continuation if composable else Maneuver
    options = [proposal.sample(state, toward, rng) for _ in range(broad)]
    if memory:
        # Keep fresh exploration; spend half the first batch repairing prior
        # elites from this exact launch snapshot (including their run-up).
        for i in range(broad // 2):
            options[i] = rng.choice(memory)[0].mutate(rng)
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
    more_options = [(rng.choice(elites).mutate(rng) if elites else proposal.sample(state, toward, rng))
                    for _ in range(rest)]
    more = [o.program(origin, state, limit) for o in more_options]
    if more:
        outcomes += run(more)
        programs += more
    if memory is not None:
        candidates = list(memory)
        for option, result in zip(options + more_options, outcomes):
            if isinstance(result, R.RouteExecutionError):
                continue
            arrivals = [s for s in result.arrivals() if not s['terminal'] and math.isfinite(score(s))]
            if arrivals:
                candidates.append((option, min(arrivals, key=score)))
        # Re-score saved observations in case the advisory guide has changed.
        candidates.sort(key=lambda pair: score(pair[1]))
        kept, families, seen = [], set(), set()
        for diverse in (True, False):
            for option, arrival in candidates:
                if len(kept) >= 8:
                    break
                if option in seen or not math.isfinite(score(arrival)) or (diverse and option.kind in families):
                    continue
                kept.append((option, arrival))
                seen.add(option)
                families.add(option.kind)
        memory[:] = kept
    return programs, outcomes
