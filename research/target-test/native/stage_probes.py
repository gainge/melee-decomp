#!/usr/bin/env python3
"""Engine probes for stage-element design: what the native engine does with
geometry the virtual-stage generator does not build yet.

Each probe builds a small virtual stage, settles a fighter on it, drives
scripted inputs tick by tick from pushed snapshots and measures the outcome:
the narrowest gaps a fighter drops, rises and runs through, whether attacks
reach a target through a wall, what a ceiling does to a jump, ledge catches
and the jumps they restore, chained wall jumps, riding moving platforms, a
solid appearing on or moving into the fighter, burner launches, and walking
on slopes. The answers set the generator's clearances and say which stage
elements are buildable (research/target-test/stage-elements.md). Virtual
stages are training data, never evidence.

    stage_probes.py --build-dir build/learn-01/native-gate --output report.json
        [--fighters fox mario ...] [--only gap,slope]
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import math
from pathlib import Path
import random
import sys

import route as R
import virtual_stage as V
from definitions import setup_for

ROOT = Path(__file__).resolve().parents[3]
FIGHTERS = ('fox', 'mario', 'ganondorf', 'jigglypuff', 'samus', 'pichu', 'falco')
SETTLE_LIMIT = 240
TRIGGER = 140
CLIFF = (252, 253)        # CliffCatch, CliffWait


def classify(a, b):
    """A clockwise polygon edge's line kind by the engine's rule (Geometry.validate):
    floors and ceilings up to 60 degrees from horizontal, walls beyond."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    if dx > 0 and abs(dy) < V.TAN60 * dx:
        return V.FLOOR
    if dx < 0 and abs(dy) < -V.TAN60 * dx:
        return V.CEILING
    return V.RIGHT_WALL if dy < 0 else V.LEFT_WALL


class Stage:
    """A probe stage: static solids first, then moving and appearing parts
    (their vertices follow the static joint's), ten targets."""

    def __init__(self, name):
        self.name = name
        self.b = V._Builder(random.Random(0), V.Params())
        self.deferred = []

    def poly(self, points, hazard=False, ledge=False):
        ids = [self.b.vertex(x, y) for x, y in points]
        for i in range(len(points)):
            a, b = points[i], points[(i + 1) % len(points)]
            kind = classify(a, b)
            self.b.lines.append(V.Line(ids[i], ids[(i + 1) % len(points)], kind,
                                       V.LEDGE if ledge and kind == V.FLOOR else 0, 0,
                                       self.b.record(kind) if hazard else -1))
        return self

    def rect(self, x0, y0, x1, y1, **kw):
        return self.poly([(x0, y1), (x1, y1), (x1, y0), (x0, y0)], **kw)

    def platform(self, x0, x1, y):
        self.b.platform(x0, y, x1)
        return self

    def moving_platform(self, x0, y, x1, travel, period):
        self.deferred.append(lambda: self.b.moving_platform(x0, y, x1, travel, period))
        return self

    def moving_block(self, x0, y0, x1, y1, travel, period, hazard=False):
        self.deferred.append(lambda: self.b.moving_block(x0, y0, x1, y1, travel, period, hazard))
        return self

    def appearing_block(self, x0, y0, x1, y1, period, hazard=False):
        """A solid visible for the first half of its period (appearing_platform's
        NODE track on a closed loop)."""
        def build():
            b = self.b
            joint = b.collision_joints
            b.collision_joints += 1
            half = period // 2
            tracks = [V.Track(V.F.NODE, [V.F.Key(V.F.CON, 1.0, None, half), V.F.Key(V.F.CON, 0.0, None, period - half)])]
            b.platform_joints.append(((x0, y0, 0.0), tracks, joint))
            b.loop([(x0, y1), (x1, y1), (x1, y0), (x0, y0)], False, hazard, joint, (x0, y0), surface=False)
        self.deferred.append(build)
        return self

    def geometry(self, spawn, targets=()):
        for build in self.deferred:
            build()
        # Unused targets sit high and apart, out of every probe's way.
        spare = [(-200 + 30 * i, 200.0 - 8 * (i % 2)) for i in range(14)]
        points = list(targets) + [p for p in spare if all(abs(p[0] - t[0]) >= 24 for t in targets)]
        return self.b.geometry((spawn[0], spawn[1], 0.0), [(x, y, 0.0) for x, y in points[:10]], [], self.name)


class Run:
    """One fighter on one probe stage, settled; probes branch from here."""

    def __init__(self, ctx, stage, spawn, targets=(), settle=True):
        self.ctx, self.origin = ctx, ctx.origin
        self.geometry = stage.geometry(spawn, targets)
        self.session = V.open_session(ctx.executable, ctx.asset_root, self.origin, self.geometry)
        self.server = R.RouteServer(self.session)
        self.neutral = self.origin.neutral()
        if settle:
            for _ in range(SETTLE_LIMIT // 10):
                state = self.server.step((self.neutral,) * 10)
                if not state['input_disabled'] and not state['ground_or_air']:
                    break

    @property
    def state(self):
        return self.server.state

    def close(self):
        self.server.close()
        self.session.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def trace(self, plan, limit=240):
        """States after each tick of `plan(states)` (a pad, or None to stop),
        from the current state; the server comes back afterwards."""
        self.server.push()
        depth = self.server.depth
        states = []
        try:
            while len(states) < limit:
                pad = plan(states)
                if pad is None:
                    break
                try:
                    states.append(self.server.step((pad,)))
                except R.RouteExecutionError as error:
                    # The stop ends the pushed branch; the server is back at the snapshot.
                    states.append({'native_stop': (error.stderr or b'').decode(errors='replace')[-300:]})
                    break
                if states[-1]['terminal']:
                    break
        finally:
            if self.server.depth == depth:
                self.server.pop()
        return states

    def pad(self, buttons=(), stick=(0, 0), cstick=(0, 0)):
        return self.origin.pad(buttons, stick, cstick, (TRIGGER, 0) if 'L' in buttons else (0, 0))

    def script(self, pads):
        pads = list(pads)
        return lambda states: pads[len(states)] if len(states) < len(pads) else None


class Ctx:
    def __init__(self, fighter, executable, asset_root):
        self.fighter = fighter
        self.origin = R.origin_for(setup_for(fighter))
        self.executable, self.asset_root = executable, asset_root


def ys(states):
    return [s['position'][1] for s in states if 'position' in s]


def xs(states):
    return [s['position'][0] for s in states if 'position' in s]


def jumps(run, presses=6, hold=10, gap=14, stick=(0, 0)):
    """A full hop then each further jump the fighter has, pressed every `gap` ticks."""
    pads = [run.pad(('X',), stick)] * hold
    for _ in range(presses - 1):
        pads += [run.pad((), stick)] * (gap - 2) + [run.pad(('X',), stick)] * 2
    return pads + [run.pad((), stick)] * 60


# -- probes ----------------------------------------------------------------

def probe_gap(ctx):
    """Holes in a 20-thick floor and in a slab overhead: how far off the hole's
    centre a straight drop or a straight jump still passes, and whether a
    running fighter falls into a hole or crosses it."""
    widths = [4, 8, 16, 32]
    out = {'drop': {}, 'rise': {}, 'run_over': {}}
    for w in widths:
        h = w / 2
        floor = lambda: Stage(f'gap-{w}').rect(-150, -20, -h, 0).rect(h, -20, 150, 0).rect(-150, -140, 150, -120)
        passed = []
        for off in (0, h - 1, h + 1, h + 3):
            with Run(ctx, floor(), (off, 30), settle=False) as run:
                states = run.trace(run.script([run.neutral] * 120))
                passed.append((off, min(ys(states)) < -60))
        out['drop'][w] = passed
        with Run(ctx, floor(), (-70, 10)) as run:
            states = run.trace(run.script([run.pad((), (79, 0))] * 120))
            out['run_over'][w] = min(ys(states)) < -60
        passed = []
        for off in (0, h - 1, h + 1, h + 3):
            stage = Stage(f'rise-{w}').rect(-150, -20, 150, 0).rect(-150, 24, -h, 32).rect(h, 24, 150, 32)
            with Run(ctx, stage, (off, 10)) as run:
                states = run.trace(run.script(jumps(run)))
                passed.append((off, max(ys(states)) > 34))
        out['rise'][w] = passed
    return out


def probe_tunnel(ctx):
    """Lowest roof a fighter runs under."""
    heights = [6, 8, 10, 12, 14, 16, 18, 20, 22, 24, 28, 32]
    out = {'heights': heights, 'run': {}}
    for h in heights:
        stage = Stage(f'tunnel-{h}').rect(-150, -20, 200, 0).rect(30, h, 130, h + 10)
        with Run(ctx, stage, (-20, 10)) as run:
            states = run.trace(run.script([run.pad((), (79, 0))] * 150))
            held = sum(1 for a, b in zip(states, states[1:]) if abs(b['position'][0] - a['position'][0]) < 0.05
                       and 20 < a['position'][0] < 40)
            out['run'][h] = {'x_end': round(xs(states)[-1], 1), 'passed': xs(states)[-1] > 140, 'held_ticks': held}
            # Short hop, then drift in under the roof's edge while airborne.
            states = run.trace(run.script([run.pad(('X',), (79, 0))] * 2 + [run.pad((), (79, 0))] * 120))
            out['run'][h]['hop_in_x_end'] = round(xs(states)[-1], 1)
    out['min_height'] = min([h for h in heights if out['run'][h]['passed']], default=None)
    return out


ATTACKS = {
    'jab': lambda r: [r.pad(('A',))] * 2 + [r.neutral] * 40,
    'ftilt': lambda r: [r.pad(('A',), (50, 0))] * 2 + [r.neutral] * 40,
    'fsmash': lambda r: [r.pad(('A',), (79, 0))] * 2 + [r.neutral] * 50,
    'dtilt': lambda r: [r.pad(('A',), (0, -50))] * 2 + [r.neutral] * 40,
    'special': lambda r: [r.pad(('B',))] * 2 + [r.neutral] * 70,
}


def probe_reach(ctx):
    """Attacks against a target behind a wall the fighter stands against, and
    the same distances in open air: do hitboxes and projectiles pass walls?"""
    out = {}
    for thick in (6, 12):
        for d in (4, 8, 12, 18, 26, 40):
            wall = 20.0
            ground = [(-150, 0), (wall, 0), (wall, 60), (wall + thick, 60), (wall + thick, 0), (200, 0), (200, -20), (-150, -20)]
            target = (wall + thick + d, 10.0)
            with Run(ctx, Stage('reach-wall').poly(ground), (-10, 10), [target]) as run:
                # Walk into the wall, face it, settle.
                run.server.step((run.pad((), (60, 0)),) * 40 + (run.neutral,) * 30)
                contact = run.state['position'][0]
                row = {'contact_x': round(contact, 1), 'facing': run.state['facing']}
                for name, attack in ATTACKS.items():
                    states = run.trace(run.script(attack(run)))
                    row[name] = any(s.get('broken_targets', 0) & 1 for s in states)
            # Open-air control at the same standoff from the fighter.
            with Run(ctx, Stage('reach-open').rect(-150, -20, 200, 0), (contact, 10), [target]) as run:
                if run.state['facing'] < 0:
                    run.server.step((run.pad((), (30, 0)),) + (run.neutral,) * 20)
                shift = run.state['position'][0] - contact
                control = {'x': round(run.state['position'][0], 1)}
                for name, attack in ATTACKS.items():
                    states = run.trace(run.script(attack(run)))
                    control[name] = any(s.get('broken_targets', 0) & 1 for s in states)
            out[f't{thick}-d{d}'] = {'wall': row, 'open': control, 'open_shift': round(shift, 1),
                                    'standoff': round(target[0] - contact, 1)}
    return out


def probe_ceiling(ctx):
    """A full hop into a ceiling: the apex it allows and what contact does to
    vertical speed."""
    out = {}
    with Run(ctx, Stage('ceiling-none').rect(-150, -20, 150, 0), (0, 10)) as run:
        free = run.trace(run.script([run.pad(('X',))] * 10 + [run.neutral] * 80))
    out['free_apex'] = round(max(ys(free)), 1)
    out['free_air_ticks'] = sum(1 for s in free if s['ground_or_air'])
    for c in (14, 18, 22, 26, 30, 40):
        stage = Stage(f'ceiling-{c}').rect(-150, -20, 150, 0).rect(-40, c, 40, c + 10)
        with Run(ctx, stage, (0, 5)) as run:
            states = run.trace(run.script([run.pad(('X',))] * 10 + [run.neutral] * 80))
            y, vy = ys(states), [s['velocity'][1] for s in states]
            first = next((i for i in range(1, len(y)) if y[i] <= y[i - 1] and vy[i - 1] > 0.5), None)
            out[c] = {'apex': round(max(y), 1), 'air_ticks': sum(1 for s in states if s['ground_or_air']),
                      'vy_before': None if first is None else round(vy[first - 1], 2),
                      'vy_after': None if first is None else round(vy[first], 2),
                      'stood': not run.state['ground_or_air']}
    return out


def ledge_approach(run, top):
    """From the floor left of a block, jump toward its left ledge: a full hop,
    then each further jump while below the ledge, drifting right throughout."""
    def plan(states):
        n = len(states)
        s = states[-1] if states else None
        if s is not None and s['motion_id'] in CLIFF:
            return None
        if n < 10:
            return run.pad(('X',), (79, 0))
        if s['position'][1] < top - 4 and s['velocity'][1] < 0.5 and n % 12 < 2:
            return run.pad(('X',), (79, 0))
        return run.pad((), (79, 0))
    return plan


def probe_ledge(ctx):
    """Jump at a block's ledge from below: is it caught (with and without the
    LEDGE flag), with how many jumps spent, and does a drop restore a jump?"""
    out = {}
    for name, flag in (('flag', True), ('no_flag', False)):
        # The block's left end hangs over a void beside the launch floor.
        stage = Stage('ledge').rect(-150, -140, 150, -120).rect(-150, -20, 10, 0).rect(40, 34, 120, 44, ledge=flag)
        with Run(ctx, stage, (-10, 10)) as run:
            states = run.trace(ledge_approach(run, 44), limit=200)
            caught = next((i for i, s in enumerate(states) if s['motion_id'] in CLIFF), None)
            row = {'caught': caught is not None, 'motions': sorted(set(s['motion_id'] for s in states)),
                   'max_y': round(max(ys(states)), 1)}
            if caught is not None:
                row['jumps_used_at_catch'] = states[caught]['jumps_used']
                plan, pads = ledge_approach(run, 44), []
                for n in range(caught + 1):
                    pads.append(plan(states[:n]))
                run.server.step(tuple(pads) + (run.neutral,) * 20)
                row['hang_jumps_used'] = run.state['jumps_used']
                after = run.trace(run.script([run.pad((), (0, -79))] * 2 + [run.neutral] * 6 +
                                             [run.pad(('X',))] * 3 + [run.neutral] * 30))
                row['after_drop_jumps_used'] = [s['jumps_used'] for s in after][:14]
                row['jumped_after_drop'] = any(s['velocity'][1] > 1.0 for s in after[8:20])
            out[name] = row
    return out


def probe_walljump(ctx):
    """Climb a shaft by alternating wall jumps; how many chain and how high."""
    out = {}
    for w in (24, 32, 40, 56):
        h = w / 2
        stage = Stage(f'well-{w}').rect(-h - 20, -20, h + 20, 0).rect(-h - 20, 0, -h, 300).rect(h, 0, h + 20, 300)
        with Run(ctx, stage, (-h + 6, 10)) as run:
            side = [-1]

            def plan(states):
                n = len(states)
                if n < 10:
                    return run.pad(('X',), (-79, 0))
                s = states[-1]
                if s['can_wall_jump'] and s['wall']:
                    side[0] = -side[0]
                    return run.pad((), (79 * side[0], 0))
                return run.pad((), (-79 * side[0] // 2, 0)) if n % 2 else run.pad((), (-79 * side[0], 0))
            states = run.trace(plan, limit=300)
            live = [s for s in states if 'position' in s]
            out[w] = {'max_y': round(max(ys(live)), 1),
                      'wall_jumps': max([s['wall_jumps_used'] for s in live], default=0),
                      'wall_contacts': sum(1 for s in live if s['wall']),
                      'native_stop': states[-1].get('native_stop')}
    return out


def probe_rider(ctx):
    """Stand on moving platforms: is the rider carried, and with what speed
    does it leave?"""
    out = {}
    for name, travel in (('horizontal', (60.0, 0.0)), ('vertical', (0.0, 60.0))):
        stage = Stage(f'rider-{name}').rect(-150, -140, 200, -120).moving_platform(0, 30, 40, travel, 240)
        with Run(ctx, stage, (20, 45)) as run:
            platform = [l for l in run.server.geometry() if l[5]][0]
            stand = run.trace(run.script([run.neutral] * 20))
            run.server.push()
            run.server.step((run.neutral,) * 20)
            moved = [l for l in run.server.geometry() if l[5]][0]
            run.server.pop()
            dx_p, dy_p = moved[0] - platform[0], moved[1] - platform[1]
            dx_f = stand[-1]['position'][0] - stand[0]['position'][0]
            dy_f = stand[-1]['position'][1] - stand[0]['position'][1]
            jump = run.trace(run.script([run.pad(('X',))] * 3 + [run.neutral] * 20))
            out[name] = {'platform_moved': [round(dx_p, 2), round(dy_p, 2)], 'fighter_moved': [round(dx_f, 2), round(dy_f, 2)],
                         'grounded': all(not s['ground_or_air'] for s in stand),
                         'jump_vx': [round(s['velocity'][0], 2) for s in jump[3:8]]}
    return out


def probe_crush(ctx):
    """A solid that appears on the fighter, a block pushing it sideways, and a
    block descending onto it."""
    out = {}
    stage = Stage('appear').rect(-150, -20, 200, 0).appearing_block(30, 0, 60, 30, 120)
    with Run(ctx, stage, (0, 10)) as run:
        def enabled():
            return [l[6] for l in run.server.geometry() if l[0] >= 29 and l[2] <= 61 and l[1] >= -1]
        for want in (1, 0):
            for _ in range(80):
                if all(e == want for e in enabled()):
                    break
                run.server.step((run.neutral,) * 2)
        for _ in range(60):
            if run.state['position'][0] >= 44:
                break
            run.server.step((run.pad((), (79, 0)),))
        run.server.step((run.neutral,) * 4)
        start = run.state['position']
        states = run.trace(run.script([run.neutral] * 120))
        out['appear'] = {'inside_at': [round(v, 1) for v in start], 'final': [round(v, 1) for v in states[-1]['position']],
                         'max_percent': max(s['percent'] for s in states), 'terminal': states[-1]['terminal'],
                         'motions': sorted(set(s['motion_id'] for s in states)), 'native_stop': states[-1].get('native_stop')}
    stage = Stage('push').rect(-150, -20, 200, 0).moving_block(60, 0, 90, 30, (-70.0, 0.0), 240)
    with Run(ctx, stage, (10, 10)) as run:
        states = run.trace(run.script([run.neutral] * 150))
        out['push'] = {'x': [round(v, 1) for v in xs(states)[::15]], 'terminal': states[-1]['terminal'],
                       'native_stop': states[-1].get('native_stop')}
    stage = Stage('crusher').rect(-150, -20, 200, 0).moving_block(-15, 40, 15, 60, (0.0, -40.0), 240)
    with Run(ctx, stage, (0, 10)) as run:
        states = run.trace(run.script([run.neutral] * 150))
        out['crusher'] = {'y': [round(v, 1) for v in ys(states)[::15]], 'x': [round(v, 1) for v in xs(states)[::15]],
                          'max_percent': max(s.get('percent', 0) for s in states), 'terminal': states[-1].get('terminal'),
                          'native_stop': states[-1].get('native_stop')}
    return out


def probe_burner(ctx):
    """Repeated hits from a burning floor: launch height against percent; and
    a hidden burning wall walked through."""
    out = {}
    stage = Stage('burner').rect(-150, -20, -30, 0).rect(-30, -20, 30, 0, hazard=True).rect(30, -20, 150, 0)
    with Run(ctx, stage, (0, 40), settle=False) as run:
        states = run.trace(run.script([run.neutral] * 400), limit=400)
        bounces, last_pct = [], 0
        for s in states:
            if s['percent'] > last_pct:
                bounces.append({'percent': s['percent'], 'apex': s['position'][1]})
                last_pct = s['percent']
            elif bounces:
                bounces[-1]['apex'] = max(bounces[-1]['apex'], s['position'][1])
        for b in bounces:
            b['apex'] = round(b['apex'], 1)
        out['floor'] = {'bounces': bounces, 'terminal': states[-1]['terminal']}
    stage = Stage('hidden-burner').rect(-150, -20, 200, 0).appearing_block(30, 0, 36, 40, 240, hazard=True)
    with Run(ctx, stage, (0, 10)) as run:
        for want in (1, 0):
            for _ in range(160):
                if all(l[6] == want for l in run.server.geometry() if 29 <= l[0] <= 37):
                    break
                run.server.step((run.neutral,) * 2)
        states = run.trace(run.script([run.pad((), (79, 0))] * 40))
        out['hidden_wall'] = {'crossed': xs(states)[-1] > 40, 'percent': max(s['percent'] for s in states)}
    return out


def probe_slope(ctx):
    """Walk up and down a slope of each angle; does the fighter stay grounded,
    how fast, and does it slide standing still?"""
    out = {}
    for angle in (10, 20, 30, 40, 45, 50, 55, 59, 62):
        rad = math.radians(angle)
        run_x, rise = 80 * math.cos(rad), 80 * math.sin(rad)
        top = [(-150, 0), (0, 0), (run_x, rise), (run_x + 60, rise), (run_x + 60, -20), (-150, -20)]
        with Run(ctx, Stage(f'slope-{angle}').poly(top), (-40, 10)) as run:
            states = run.trace(run.script([run.pad((), (79, 0))] * 150))
            on = [s for s in states if 2 < s['position'][0] < run_x - 2]
            row = {'kind': 'floor' if classify((0, 0), (run_x, rise)) == V.FLOOR else 'wall',
                   'max_y': round(max(ys(states)), 1), 'top': round(rise, 1),
                   'grounded_on_slope': sum(1 for s in on if not s['ground_or_air']), 'ticks_on_slope': len(on),
                   'reached_top': max(ys(states)) > rise - 1}
            if on:
                row['speed_on_slope'] = round(math.hypot(on[-1]['position'][0] - on[0]['position'][0],
                                                         on[-1]['position'][1] - on[0]['position'][1]) / max(1, len(on) - 1), 2)
        # Standing still mid-slope, then running down from the top.
        mid = (run_x / 2, rise / 2 + 6)
        with Run(ctx, Stage(f'slope-{angle}').poly(top), mid) as run:
            p0 = run.state['position']
            states = run.trace(run.script([run.neutral] * 60))
            row['stand_slide'] = round(states[-1]['position'][0] - p0[0], 2)
            row['stand_grounded'] = not states[-1]['ground_or_air']
        with Run(ctx, Stage(f'slope-{angle}').poly(top), (run_x + 30, rise + 8)) as run:
            states = run.trace(run.script([run.pad((), (-79, 0))] * 120))
            down = [s for s in states if 2 < s['position'][0] < run_x - 2]
            row['down_grounded'] = sum(1 for s in down if not s['ground_or_air'])
            row['down_ticks'] = len(down)
        out[angle] = row
    return out


PROBES = {'gap': probe_gap, 'tunnel': probe_tunnel, 'reach': probe_reach, 'ceiling': probe_ceiling,
          'ledge': probe_ledge, 'walljump': probe_walljump, 'rider': probe_rider, 'crush': probe_crush,
          'burner': probe_burner, 'slope': probe_slope}


def run_fighter(fighter, executable, asset_root, only):
    ctx = Ctx(fighter, executable, asset_root)
    result = {'fighter': fighter, 'origin': ctx.origin.id}
    for name, probe in PROBES.items():
        if only and name not in only:
            continue
        try:
            result[name] = probe(ctx)
        except Exception as error:   # one probe's failure must not hide the rest
            result[name] = {'error': f'{type(error).__name__}: {error}'[:400]}
        print(f'{fighter} {name} done', file=sys.stderr, flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--fighters', nargs='+', default=list(FIGHTERS))
    parser.add_argument('--only', default='', help='comma-separated probe names')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--jobs', type=int, default=7)
    args = parser.parse_args()
    executable = (args.build_dir / 'scene-start-probe').resolve()
    only = {p for p in args.only.split(',') if p}
    with ProcessPoolExecutor(args.jobs) as pool:
        results = list(pool.map(run_fighter, args.fighters, [executable] * len(args.fighters),
                                [args.asset_root] * len(args.fighters), [only] * len(args.fighters)))
    sha = R.RouteSession.executable_digest(executable) if hasattr(R.RouteSession, 'executable_digest') else None
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({'schema': 'btt.stage-probes.v1', 'executable': str(executable),
                                       'executable_sha256': sha, 'results': results}, indent=1, default=str) + '\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
