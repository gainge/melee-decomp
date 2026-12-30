#!/usr/bin/env python3
"""Projectile reach envelopes measured from the engine.

A fighter's projectiles let it break targets the search's guide cannot price:
the guide measures the body's path to a target and strikes are tried only
within STRIKE_RADIUS, so a laser across a gap breaks a target only by
accident. The envelope is the set of (ticks since the press, offset from the
fighter) points the fighter's own items pass through after each special in a
fixed vocabulary: the special in each stick direction, standing and at the
top of a full hop, tapped, held and tapped twice (charge moves). It is
measured once per origin and executable, through the route server's item
report (route_server.c 'I'), from the origin's standing state facing both
ways, and cached beside the attribute calibration. Nothing in it is authored
per fighter: a fighter without projectiles has an empty envelope.

Geometry is deliberately not modelled. The probe fires on the course itself,
so a projectile that dies on a wall is recorded to the wall and one fired the
other way may fly further; the union over both facings is in forward
coordinates (dx positive ahead of the fighter). Projectiles self-destruct on
walls, bounce or ignore geometry for part of their path, so the envelope is
optimistic guidance only: the search tries the covering special as a strike
and the server's actual break decides, and the learned guide prices misses up
as it does walls (geometry.py, search.py Archive.learn_round).
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import json
import math
from pathlib import Path
import threading

import route as R
from dtm_intake import ROOT, require
import techniques as T

ENVELOPES = ROOT / 'research/target-test/local/search/sim/calibration'
ENVELOPE_SCHEMA = 'btt.sim-envelope.v1'
SETTLE = 110         # neutral ticks until every fighter stands after its entry (sim.py)
FLIGHT = 240         # ticks an item is followed after the press
SPAWN_WAIT = 90      # ticks after the last press before a variant without items gives up
DIRECTIONS = ('neutral', 'up', 'down', 'forward', 'back')
# (name, press ticks held, gap, second press ticks): a tap, a hold through a
# charge, and two taps for moves that charge on one press and fire on another.
TIMINGS = (('tap', 1, 0, 0), ('hold', 30, 0, 0), ('charge', 90, 0, 0),
           ('tap-tap', 1, 30, 1), ('tap-charge-tap', 1, 90, 1))
STANCES = ('ground', 'air')
COVER = 10.0         # an envelope point within this distance of a target offset covers it
MIN_RANGE = 30.0     # points nearer the fighter are the ordinary strikes' business (search.py STRIKE_RADIUS) ...
NEAR_TICKS = 20      # ... unless they land after the ordinary strike's hold (search.py STRIKE_HOLD): a boomerang's return
DEFAULT_SPEED = 2.0  # units per tick the guide prices a projectile's flight at (search.py --speed default)


@dataclass(frozen=True)
class Variant:
    stance: str
    direction: str
    timing: str

    @property
    def name(self):
        return f'{self.stance}/{self.direction}/{self.timing}'


VARIANTS = [Variant(stance, direction, timing[0]) for stance in STANCES for direction in DIRECTIONS
            for timing in TIMINGS]


def stick_for(direction, facing):
    """Stick for a direction in forward coordinates, for a fighter facing `facing`."""
    if direction in ('forward', 'back'):
        side = facing if direction == 'forward' else -facing
        return T.STICKS['right' if side > 0 else 'left']
    return T.STICKS[direction]


def press_steps(origin, variant, facing, squat):
    """The variant's inputs as program steps (route.Program): the steps before
    the press (a hop to its apex for the air stance) and the press itself as
    pads, one per tick. Offsets are measured from where the fighter was when
    the variant began (a grounded cell fires the whole variant, hop included);
    ticks from the first press tick."""
    S = R.Step
    neutral = origin.neutral()
    stick = stick_for(variant.direction, facing)
    special = origin.pad(('B',), stick)
    before = []
    if variant.stance == 'air':
        before += [S(origin.pad(('X',)), squat + 1, squat + 1), S(neutral, 1, 90, 'falling')]
    _, held, gap, again = next(t for t in TIMINGS if t[0] == variant.timing)
    press = [special] * held + [neutral] * gap + [special] * again
    return before, press


class Envelope:
    """Per-variant projectile trajectories in forward coordinates, and the
    union the guide seeds from."""

    def __init__(self, variants):
        # variant name: list of [dt, dx, dy] over every item the press spawned
        self.variants = {name: [tuple(p) for p in points] for name, points in variants.items()}

    @property
    def empty(self):
        return not any(self.variants.values())

    def merge(self, other):
        """Add another envelope's points (a probe from another surface); True
        when any point was new."""
        grew = False
        for name, points in other.variants.items():
            mine = self.variants.setdefault(name, [])
            have = set(mine)
            new = [p for p in points if p not in have]
            if new:
                mine.extend(new)
                grew = True
        return grew

    def reach(self, cell=4.0):
        """(dx, dy, dt) offsets coarsened to `cell`, the earliest tick per cell:
        the guide seeds a target's field from the target minus each offset."""
        best = {}
        for points in self.variants.values():
            for dt, dx, dy in points:
                if math.hypot(dx, dy) < MIN_RANGE:
                    continue
                key = (math.floor(dx / cell), math.floor(dy / cell))
                if key not in best or dt < best[key][2]:
                    best[key] = ((key[0] + .5) * cell, (key[1] + .5) * cell, dt)
        return sorted(best.values(), key=lambda p: p[2])

    def covering(self, dx, dy, radius=COVER):
        """Variants whose trajectory passes within `radius` of a forward offset,
        each with the tick it gets there, nearest first."""
        found = []
        near = math.hypot(dx, dy) < MIN_RANGE
        for name, points in self.variants.items():
            hit = min(((math.hypot(px - dx, py - dy), dt) for dt, px, py in points if not near or dt > NEAR_TICKS),
                      default=None)
            if hit is not None and hit[0] <= radius:
                found.append((name, hit[1]))
        return sorted(found, key=lambda f: f[1])

    def strike(self, origin, name, facing, squat, dt, limit):
        """A program that performs the variant and then holds still long enough
        for the projectile to arrive (route.Program)."""
        stance, direction, timing = name.split('/')
        before, press = press_steps(origin, Variant(stance, direction, timing), facing, squat)
        hold = min(max(1, dt + 20 - len(press)), 0xFFFF)   # a little past the projectile's due tick
        steps = before + [R.Step(pad, 1, 1) for pad in press] + [R.Step(origin.neutral(), hold, hold)]
        return R.Program(tuple(steps), limit)

    @staticmethod
    def path(origin, session):
        return ENVELOPES / f'{origin.id}-{session.executable_sha256[:12]}-envelope.json'

    @classmethod
    def load_or_calibrate(cls, root, origin, session):
        path = cls.path(origin, session)
        if path.is_file():
            value = json.loads(path.read_text())
            require(value.get('schema') == ENVELOPE_SCHEMA, 'unknown envelope schema')
            return cls(value['variants'])
        envelope, report = cls.calibrate(root, origin)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({'schema': ENVELOPE_SCHEMA, 'origin': origin.id,
                                    'executable_sha256': session.executable_sha256,
                                    'report': report, 'variants': envelope.variants}, indent=1) + '\n')
        return envelope

    @classmethod
    def calibrate(cls, root, origin):
        """Fire every variant from the root's standing state facing each way;
        returns the envelope and a report of what each variant spawned, with
        the ticks the probe simulated. The root may be any grounded,
        input-enabled snapshot: the search grows its envelope from the launch
        pool's surfaces this way.
        """
        probes = Probes(root, origin)
        try:
            return probes.run()
        finally:
            probes.close()


class Probes:
    def __init__(self, root, origin):
        self.origin, self.neutral = origin, origin.neutral()
        self.stand = root.keep()
        program = R.Program([R.Step(self.neutral, 0, SETTLE + 60, 'grounded'),
                             R.Step(self.neutral, 0, SETTLE + 60, 'actionable')], 2 * (SETTLE + 60))
        result = self.stand.programs([program])[0]
        if isinstance(result, R.RouteExecutionError):
            raise result
        if result.pads:
            self.stand.step(result.pads)
        state = self.stand.state
        require(not state['ground_or_air'] and not state['input_disabled'] and not state['terminal'],
                'envelope calibration needs a grounded, input-enabled standing state')
        self.squat = round(state['jumpsquat'])
        self.baseline = {item[:2] for item in self.stand.items()}
        self.ticks = len(result.pads) if not isinstance(result, R.RouteExecutionError) else 0
        self.lock = threading.Lock()

    def close(self):
        self.stand.close()

    def stands(self):
        """The standing snapshot facing each way: itself, and a copy turned
        around by a tap of the stick behind it, where the turn takes."""
        yield self.stand
        facing = 1 if self.stand.state['facing'] > 0 else -1
        back = self.origin.pad(stick=T.STICKS['left' if facing > 0 else 'right'])
        turned = self.stand.keep()
        try:
            result = turned.programs([R.Program([R.Step(back, 3, 3), R.Step(self.neutral, 1, 60, 'actionable')], 64)])[0]
            if not isinstance(result, R.RouteExecutionError) and result.pads:
                turned.step(result.pads)
            state = turned.state
            if (state['facing'] > 0) != (facing > 0) and not state['ground_or_air'] and not state['input_disabled']:
                yield turned
        finally:
            turned.close()

    def fire(self, stand, variant):
        """One variant from one stand: the items it spawned, as (dt, dx, dy)
        in forward coordinates, and whether any spawned."""
        facing = 1 if stand.state['facing'] > 0 else -1
        before, press = press_steps(self.origin, variant, facing, self.squat)
        probe = stand.keep()
        points, seen, lost, ticks = [], {}, 0, 0
        fx, fy = stand.state['position']
        try:
            if before:
                result = probe.programs([R.Program(tuple(before), sum(s.max for s in before))])[0]
                if isinstance(result, R.RouteExecutionError) or result.stop != 'complete':
                    return points, False
                probe.step(result.pads)
                ticks += len(result.pads)
            state = probe.state
            for dt in range(1, FLIGHT + 1):
                if state['terminal']:
                    break
                state = probe.step((press[dt - 1] if dt <= len(press) else self.neutral,))
                ticks += 1
                live = {item[:2]: item for item in probe.items() if item[:2] not in self.baseline}
                for key, item in live.items():
                    seen[key] = dt
                    # Only where the item can hit: a dash's trail or a bomb in
                    # flight has no enabled hitbox; the explosion does.
                    if item[10] > 0:
                        points.append((dt, round((item[2] - fx) * facing, 3), round(item[3] - fy, 3)))
                lost = lost + 1 if seen and not live else 0
                if (not seen and dt >= SPAWN_WAIT) or lost >= 10:
                    break
        finally:
            probe.close()
            with self.lock:
                self.ticks += ticks
        return points, bool(seen)

    def run(self, threads=8):
        """Every variant from every stand; variants run in parallel, each on
        its own snapshot process, in a fixed order so the result is the same
        whatever the thread count."""
        variants, report = {v.name: [] for v in VARIANTS}, {}
        with ThreadPoolExecutor(threads) as pool:
            for index, stand in enumerate(self.stands()):
                for variant, (points, spawned) in zip(VARIANTS, pool.map(lambda v: self.fire(stand, v), VARIANTS)):
                    variants[variant.name] += points
                    report.setdefault(variant.name, []).append({'stand': index, 'spawned': spawned, 'points': len(points)})
        report['ticks'] = self.ticks
        return Envelope(variants), report


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--case', type=R.start_argument, required=True, help='origin case')
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--recalibrate', action='store_true', help='measure again even if cached')
    args = parser.parse_args()
    origin = R.open_start(args.case)
    with R.RouteSession(args.build_dir / 'scene-start-probe', args.asset_root, origin) as session:
        path = Envelope.path(origin, session)
        if args.recalibrate and path.is_file():
            path.unlink()
        with R.RouteServer(session) as server, server.keep() as root:
            envelope = Envelope.load_or_calibrate(root, origin, session)
    summary = {name: (len(points), max((p[0] for p in points), default=0),
                      round(max((abs(p[1]) for p in points), default=0.0), 1))
               for name, points in envelope.variants.items() if points}
    print(json.dumps({'path': str(path), 'empty': envelope.empty, 'reach_cells': len(envelope.reach()),
                      'variants': summary}, indent=1))


if __name__ == '__main__':
    main()
