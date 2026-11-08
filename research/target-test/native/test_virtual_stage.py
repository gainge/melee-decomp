#!/usr/bin/env python3
"""Virtual stages (virtual_stage.py) run the real engine on synthetic maps.

Round trips: a real course's own map (collision joints, the map object's tree
and raw tracks, semantic pairs, collision bindings, the lines its touch-line
callback answers with a hit record) fed through the BTTVST2 trailer replays
its registered recordings exactly: every observation the cold run prints after
the startup rows is identical, tick for tick, through completion. Fox's course
covers moving targets and the burners (its whole-course recording and the
hazard-hit case), Pichu's bound moving platforms, targets under animated
parents and nonzero start frames (through the integrated stage path, which
its own retained package predates, so the real run is checked against the
case's ending too), Young Link's flippers and bound joints, Zelda's and Sheik's
a static tree. Then generated stages load as written on Fox's course as host:
the server's geometry equals what the generator wrote, moving platforms,
moving hazard blocks and targets are where the codec says after a run of
neutral ticks, a generated stage loads as written on Pichu's course too (its
camera and blast-zone points differ from the Fox frame every generated stage
carries, which the startup verifies it takes), jittered copies of Fox's
(moving targets, burners), Pichu's (bound moving platforms) and Zelda's
courses load as written in their own frames on Fox's course, an appearing
platform disables while hidden, a burner floor damages the fighter, flippers
are live items at their points, and a short search on an easy moving stage
breaks a target. Virtual stages are training data only: nothing here is
evidence."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import random
import time

import fobj as F
import route as R
import stage_elements as E
import test_stage_elements as TE
import virtual_stage as V
from definitions import setup_for
from dtm_intake import ROOT
from search import Search

HOSTS = (('fox', 'fox-targets'), ('pichu', 'pichu-targets'), ('young-link', 'young-link-targets'),
         ('zelda', 'zelda-targets'), ('sheik', 'zelda-targets'))
HAZARD_CASE = ROOT / 'research/target-test/local/phase5/fox-on-fox-element-01-case/case.json'
GENERATED_HOST = 'fox'
# The server prints positions with nine significant digits of the engine's
# single-precision arithmetic; the codec samples in double precision.
TOLERANCE = 1e-4
RUN_TICKS = 50


def after_startup(stdout):
    """Every line the cold run prints after the stage OnLoad row; the rows
    before it name the host's own collision joint count and bindings."""
    lines = stdout.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(b'{"integrated_stage_onload_complete"'))
    return lines[start + 1:]


def close(actual, expected, tolerance=TOLERANCE):
    return len(actual) == len(expected) and all(
        len(a) == len(b) and all(abs(x - y) <= tolerance for x, y in zip(a, b)) for a, b in zip(actual, expected))


def compare_runs(expected, actual, label):
    assert (expected.ticks, expected.outcome, expected.stop_reason) == (actual.ticks, actual.outcome, actual.stop_reason), \
        (label, 'virtual round trip ends differently', (expected.ticks, expected.outcome, expected.stop_reason),
         (actual.ticks, actual.outcome, actual.stop_reason))
    expected_lines, actual_lines = after_startup(expected.stdout), after_startup(actual.stdout)
    first = next((i for i, (a, b) in enumerate(zip(expected_lines, actual_lines)) if a != b), None)
    assert first is None and len(expected_lines) == len(actual_lines), \
        (label, 'virtual round trip diverges at observation line', first,
         None if first is None else (expected_lines[first][:300], actual_lines[first][:300]))
    return len(actual_lines)


def round_trip(executable, asset_root, fighter, course, origin=None):
    """The origin's recorded route on the real course and through the trailer."""
    origin = R.origin_for(setup_for(fighter)) if origin is None else origin
    geometry = V.from_course(asset_root, course)
    # Pichu's own pairing keeps a retained pre-integration package; the
    # trailer needs the integrated path, so the real run takes it too, and its
    # ending is checked against the case so that path is itself evidence.
    integrated = True if fighter == 'pichu' else None
    with R.RouteSession(executable, asset_root, origin, integrated=integrated) as real, \
            R.RouteSession(executable, asset_root, origin, virtual_stage=geometry) as virtual:
        expected = real.run(origin.recorded)
        actual = virtual.run(origin.recorded)
    case = json.loads(origin.case_path.read_text())
    if case['endpoint']['kind'] == 'terminal':
        assert expected.stop_reason == {6: 'completed', 4: 'failed'}[case['endpoint']['outcome']] and \
            expected.ticks == case['endpoint']['tick'], (origin.id, expected.ticks, expected.stop_reason)
    lines = compare_runs(expected, actual, (fighter, course, origin.id))
    return {'origin': origin.id, 'course': course, 'ticks': actual.ticks, 'outcome': actual.outcome,
            'observation_lines': lines, 'lines': len(geometry.lines), 'vertices': len(geometry.vertices),
            'collision_joints': geometry.joint_count(), 'tracks': sum(len(j.tracks) for j in geometry.joints),
            'bindings': len(geometry.bindings), 'hazard_lines': sum(l.hazard >= 0 for l in geometry.lines),
            'flippers': len(geometry.flippers)}


def loaded_as_written(executable, asset_root, geometry, origin, ticks=RUN_TICKS):
    """Frame 0 as written, then the moving parts where the codec says."""
    with R.RouteSession(executable, asset_root, origin, virtual_stage=geometry) as session, R.RouteServer(session) as server:
        assert close(server.geometry(), geometry.expected_lines(0), 0), 'server geometry differs from the generated stage'
        assert tuple(server.state['position']) == geometry.spawn[:2], (server.state['position'], geometry.spawn)
        assert server.state['remaining_targets'] == 10
        # A target spawns grounded, so the constructor rests it on the floor
        # below its joint; the first physics tick returns it to the joint, as on
        # the real courses.
        server.step((origin.neutral(),))
        items = server.items()
        targets = sorted(item[2:4] for item in items if item[0] == V.MATO)
        assert len(targets) == 10 and close(targets, sorted(geometry.target_positions(1))), (targets, geometry.target_positions(1))
        flippers = sorted(item[2:4] for item in items if item[0] == V.FLIPPER)
        assert close(flippers, sorted(f[:2] for f in geometry.flippers)), (flippers, geometry.flippers)
        assert len(items) == 10 + len(geometry.flippers), [item[0] for item in items]
        # The map's animation frame is the server tick: a moving platform and a
        # sweeping target are where their tracks say.
        server.step((origin.neutral(),) * (ticks - 1))
        lines = server.geometry()
        assert close(lines, geometry.expected_lines(ticks)), [(a, b) for a, b in zip(lines, geometry.expected_lines(ticks)) if not close([a], [b])]
        targets = sorted(item[2:4] for item in server.items() if item[0] == V.MATO)
        assert close(targets, sorted(geometry.target_positions(ticks))), (targets, geometry.target_positions(ticks))
        moved = sum(a[:4] != b[:4] for a, b in zip(lines, geometry.expected_lines(0)))
        return {'name': geometry.name, 'lines': len(geometry.lines), 'vertices': len(geometry.vertices),
                'collision_joints': geometry.joint_count(), 'bindings': len(geometry.bindings),
                'tracks': sum(len(j.tracks) for j in geometry.joints), 'hazards': len(geometry.hazards),
                'flippers': len(geometry.flippers), 'lines_moved_by_tick': {str(ticks): moved},
                'position_after_run': server.state['position'], 'percent': server.state['percent']}


def jitter_loads(executable, asset_root, geometry, origin, ticks=RUN_TICKS):
    """A jittered real course loads where its spec says. Its scaled keys sit
    on a 1/64 grain, so the descriptor and the interpolated first key can
    differ by that much; lines on a rotating chain are out of the codec's
    prediction (expected_lines models translation and visibility only), as on
    the unjittered course."""
    rotating = {c for c, m in geometry.bindings.items()
                if any(geometry.joints[k].rotation != (0.0, 0.0, 0.0) or
                       any(t.channel in (F.ROTX, F.ROTY, F.ROTZ) for t in geometry.joints[k].tracks)
                       for k in geometry.chain(m))}
    predicted = [line.joint not in rotating for _, line in geometry.ordered()]
    tolerance = 1 / 64
    with R.RouteSession(executable, asset_root, origin, virtual_stage=geometry) as session, R.RouteServer(session) as server:
        assert close([server.state['position']], [geometry.spawn[:2]]), (server.state['position'], geometry.spawn)
        assert server.state['remaining_targets'] == 10
        for frame in (0, ticks):
            if frame:
                server.step((origin.neutral(),) * frame)
            lines = [l for l, keep in zip(server.geometry(), predicted) if keep]
            expected = [l for l, keep in zip(geometry.expected_lines(frame), predicted) if keep]
            assert close(lines, expected, tolerance), (geometry.name, frame)
        targets = sorted(item[2:4] for item in server.items() if item[0] == V.MATO)
        assert len(targets) == 10
    return {'name': geometry.name, 'lines': len(geometry.lines), 'predicted_lines': sum(predicted),
            'bindings': len(geometry.bindings), 'semantic': sorted(geometry.semantic)}


def burner_stage():
    """A flat ground whose floor is a burner: the fighter lands on it at once."""
    vertices = [(-100.0, 0.0), (100.0, 0.0), (100.0, -40.0), (-100.0, -40.0)]
    lines = [V.Line(0, 1, V.FLOOR, 0, 0, 0), V.Line(1, 2, V.RIGHT_WALL), V.Line(2, 3, V.CEILING), V.Line(3, 0, V.LEFT_WALL)]
    targets = [(-80.0 + 18 * i, 60.0, 0.0) for i in range(10)]
    return V.Geometry(vertices, lines, (0.0, 15.0, 0.0), targets, name='burner', hazards=[V.fire_record(V.FLOOR)])


def burner_hurts(executable, asset_root, origin):
    with R.RouteSession(executable, asset_root, origin, virtual_stage=burner_stage()) as session, R.RouteServer(session) as server:
        assert server.state['percent'] == 0
        percent, airborne = [], []
        for _ in range(60):
            server.step((origin.neutral(),))
            percent.append(server.state['percent'])
            airborne.append(server.state['ground_or_air'])
        assert max(percent) >= 10, ('the burner floor dealt no damage', percent)
        hit = next(i for i, p in enumerate(percent) if p >= 10)
        # The record's knockback (angle 90) lifts the fighter off the floor.
        assert any(airborne[hit:]), ('no knockback after the burner hit', airborne)
        return {'first_hit_tick': hit + 1, 'percent': percent[-1]}


def appearing_stage():
    """A ground and one platform visible for 40 frames of an 80-frame loop."""
    vertices = [(-100.0, 0.0), (100.0, 0.0), (100.0, -40.0), (-100.0, -40.0), (0.0, 0.0), (30.0, 0.0)]
    lines = [V.Line(0, 1, V.FLOOR), V.Line(1, 2, V.RIGHT_WALL), V.Line(2, 3, V.CEILING), V.Line(3, 0, V.LEFT_WALL),
             V.Line(4, 5, V.FLOOR, V.PLATFORM, 1)]
    joints = [V.Joint(-1)] + [V.Joint(0, (-80.0 + 18 * i, 60.0, 0.0)) for i in range(10)] + \
        [V.Joint(0, (-20.0, 40.0, 0.0), tracks=[V.Track(F.NODE, [F.Key(F.CON, 1.0, None, 40), F.Key(F.CON, 0.0, None, 40)])])]
    return V.Geometry(vertices, lines, (-60.0, 15.0, 0.0), None, name='appearing', joints=joints,
                      pairs={slot: 1 + i for i, slot in enumerate(V.TARGET_SLOTS)}, bindings={1: 11},
                      vertex_joints=[0, 0, 0, 0, 1, 1], end_frame=80.0)


def appearing_platform(executable, asset_root, origin):
    geometry = appearing_stage()
    with R.RouteSession(executable, asset_root, origin, virtual_stage=geometry) as session, R.RouteServer(session) as server:
        enabled = {}
        for tick in (0, 39, 40, 41, 79, 80, 81):
            if tick > server.tick:
                server.step((origin.neutral(),) * (tick - server.tick))
            platform = server.geometry()[1]
            assert close([platform], [geometry.expected_lines(tick)[1]]), (tick, platform, geometry.expected_lines(tick)[1])
            enabled[tick] = platform[6]
    assert enabled == {0: 1, 39: 1, 40: 0, 41: 0, 79: 0, 80: 1, 81: 1}, enabled
    return {'enabled_by_tick': {str(k): v for k, v in enabled.items()}}


def ramp_stage():
    """A ground rising at 45 degrees to a plateau: one sloped floor between flat ones."""
    vertices = [(-100.0, 0.0), (0.0, 0.0), (40.0, 40.0), (100.0, 40.0), (100.0, -40.0), (-100.0, -40.0)]
    kinds = [V.line_kind(vertices[i], vertices[(i + 1) % 6]) for i in range(6)]
    assert kinds == [V.FLOOR, V.FLOOR, V.FLOOR, V.RIGHT_WALL, V.CEILING, V.LEFT_WALL], kinds
    lines = [V.Line(i, (i + 1) % 6, kind) for i, kind in enumerate(kinds)]
    targets = [(-80.0 + 18 * i, 120.0, 0.0) for i in range(10)]
    return V.Geometry(vertices, lines, (-60.0, 15.0, 0.0), targets, name='ramp')


def ramp_walkable(executable, asset_root, origin):
    """A fighter runs up the 45-degree floor grounded and stands on the plateau."""
    with R.RouteSession(executable, asset_root, origin, virtual_stage=ramp_stage()) as session, R.RouteServer(session) as server:
        server.step((origin.neutral(),) * 110)
        on_slope = []
        for _ in range(90):
            state = server.step((origin.pad((), (79, 0)),))
            x, y = state['position']
            if 2 < x < 38:
                on_slope.append((round(x, 2), round(y, 2), state['ground_or_air']))
            if x > 60:
                break
        server.step((origin.neutral(),) * 30)
        assert on_slope and all(not air and abs(y - x) < 1 for x, y, air in on_slope), on_slope
        assert abs(server.state['position'][1] - 40) < 1 and not server.state['ground_or_air'], server.state['position']
        return {'ticks_on_slope': len(on_slope), 'end': server.state['position']}


def easy_search(executable, asset_root, geometry, origin, rounds):
    started = time.perf_counter()
    with R.RouteSession(executable, asset_root, origin, virtual_stage=geometry) as session, \
            Search(session, workers=3, seed=7, branches=16, approach_cap=64, launch_cap=64) as search:
        for _ in range(rounds):
            search.round()
            if search.archive.levels().get(1) is not None:
                break
        levels = search.archive.levels()
        assert levels.get(1) is not None, ('no target broken on an easy virtual stage', levels)
        # The archived route replays to its state on a fresh snapshot.
        cell = min((c for c in search.retained_cells() if c.state['broken_targets']), key=lambda c: c.tick)
        with search.root.keep(cell.pads) as replayed:
            assert replayed.state['hash'] == cell.state['hash'], 'virtual archive replay'
            assert replayed.state['broken_targets'] == cell.state['broken_targets']
        report = search.report()
    return {'name': geometry.name, 'levels': {str(k): v for k, v in levels.items()}, 'cells': report['cells'],
            'first_break_tick': cell.tick, 'seconds': round(time.perf_counter() - started, 1)}


def generated_with(predicate, params, seeds=range(1, 200)):
    """The first seeded stage with the wanted feature."""
    for seed in seeds:
        try:
            geometry = V.generate(random.Random(seed), params, name=f'seed-{seed}')
        except ValueError:
            continue
        if predicate(geometry):
            return geometry
    raise AssertionError('no generated stage with the wanted feature')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--report', type=Path)
    parser.add_argument('--rounds', type=int, default=8)
    args = parser.parse_args()
    executable, asset_root = args.executable.resolve(), args.asset_root.resolve()
    if not all(R.origin_cases(setup_for(f)) for f, _ in HOSTS):
        print('skip: qualified cases missing')
        return 0
    # Each round trip replays a whole recording; they are independent.
    with ProcessPoolExecutor(len(HOSTS)) as pool:
        trips = [pool.submit(round_trip, executable, asset_root, f, c) for f, c in HOSTS]
        report = {'round_trips': [trip.result() for trip in trips]}
    # A hazard hit is checked only where a qualified route takes one.
    if HAZARD_CASE.exists():
        report['round_trips'].append(round_trip(executable, asset_root, 'fox', 'fox-targets', R.Origin(HAZARD_CASE)))
    report['hazard_checked'] = HAZARD_CASE.exists()
    origin = R.origin_for(setup_for(GENERATED_HOST))
    report['generated'] = [loaded_as_written(executable, asset_root, V.generate(random.Random(seed)), origin)
                           for seed in (1, 2, 3)]
    moving = generated_with(lambda g: any(g.joints[m].track(F.TRAX) or g.joints[m].track(F.TRAY)
                                          for c, m in g.bindings.items()
                                          if any(l.joint == c and l.platform for l in g.lines)), V.Params())
    report['moving_platform'] = loaded_as_written(executable, asset_root, moving, origin)
    assert report['moving_platform']['lines_moved_by_tick'][str(RUN_TICKS)] > 0, 'the moving platform did not move'
    moving_hazard = generated_with(lambda g: any(l.hazard >= 0 and l.joint for l in g.lines), V.Params())
    report['moving_hazard'] = loaded_as_written(executable, asset_root, moving_hazard, origin)
    assert report['moving_hazard']['lines_moved_by_tick'][str(RUN_TICKS)] > 0, 'the moving hazard did not move'
    report['other_host'] = loaded_as_written(executable, asset_root, V.generate(random.Random(1)),
                                             R.origin_for(setup_for('pichu')))
    report['jittered'] = []
    for course in ('fox-targets', 'pichu-targets', 'zelda-targets'):
        source = V.from_course(asset_root, course)
        frame = V.course_frame(asset_root, course)
        for version in sorted(V.JITTERS):
            for seed in range(910000, 910040):
                try:
                    jittered = V.jitter(source, random.Random(seed), V.JITTERS[version], frame=frame,
                                        name=f'{course}-jitter-{version}-{seed}')
                    break
                except ValueError:
                    continue
            report['jittered'].append(jitter_loads(executable, asset_root, jittered, origin))
    with_flipper = generated_with(lambda g: g.flippers, V.Params())
    report['flipper'] = loaded_as_written(executable, asset_root, with_flipper, origin)
    report['burner'] = burner_hurts(executable, asset_root, origin)
    report['appearing'] = appearing_platform(executable, asset_root, origin)
    sloped = generated_with(lambda g: sum(V.line_kind(g.vertices[l.v0], g.vertices[l.v1]) in (V.FLOOR, V.CEILING) and
                                          g.vertices[l.v0][1] != g.vertices[l.v1][1] for l in g.lines) >= 4, V.SLOPED)
    report['sloped'] = loaded_as_written(executable, asset_root, sloped, origin)
    report['ramp'] = ramp_walkable(executable, asset_root, origin)
    # Transformed stage elements: every edge re-classified by its new direction.
    report['elements'] = [loaded_as_written(executable, asset_root, E.preview(name, None, E.Transform(mirror, angle)), origin)['name']
                          for name, mirror, angle in (('alcove', False, 90), ('alcove', True, 33), ('reach-cell', False, 0),
                                                      ('ramp-dome', False, 205), ('hook-pocket', True, 270))]
    # Targets with no floor beneath them (the constructor has none to rest
    # them on), ledges at island ends over a void, and composed pieces.
    void = generated_with(lambda g: sum(TE.floorless(g, t) for t in g.targets) >= 3 and
                          any(l.lo_flags & V.LEDGE for l in g.lines), V.VOIDS)
    report['voids'] = loaded_as_written(executable, asset_root, void, origin)
    pieces = generated_with(lambda g: len(g.pieces) >= 2 and any(p['transform']['angle'] for p in g.pieces), V.PIECES)
    report['pieces'] = dict(loaded_as_written(executable, asset_root, pieces, origin),
                            pieces=[p['element'] for p in pieces.pieces])
    easy = generated_with(lambda g: g.bindings, V.EASY_MOVING)
    report['easy'] = loaded_as_written(executable, asset_root, easy, origin)
    report['easy_search'] = easy_search(executable, asset_root, easy, origin, args.rounds)
    report['passed'] = True
    if args.report:
        args.report.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({'passed': True, 'round_trips': [r['origin'] for r in report['round_trips']],
                      'easy_search': report['easy_search']}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
