#!/usr/bin/env python3
"""Virtual stages (virtual_stage.py) run the real engine on synthetic geometry.

Round trip: a static real course's own collision map, spawn and target
positions, serialized through the virtual path (one collision joint, semantic
overrides), replays its registered recording exactly: every observation the
cold run prints after the startup rows is identical, tick for tick, through
completion. Zelda's course is the host (no collision bindings, no hazards, no
animated semantic joints); Fox's course cannot round-trip because its targets
199 and 204 move with the host animation, which the virtual path strips, so its
divergence is checked to be exactly that. Then a generated stage loads on
Fox's course as host: the server's geometry equals what the generator wrote,
the ten targets are live items at the spec positions, the fighter starts at the
spec spawn, and a short search on a trivially easy stage breaks a target.
Virtual stages are training data only: nothing here is evidence."""
import argparse
import json
from pathlib import Path
import random
import time

import route as R
import virtual_stage as V
from definitions import setup_for
from search import Search

HOSTS = (('zelda', 'zelda-targets'), ('sheik', 'zelda-targets'))
GENERATED_HOST = 'fox'
TARGET_KIND = V.MATO


def after_startup(stdout):
    """Every line the cold run prints after the stage OnLoad row; the rows
    before it name the host's own collision joint count and bindings."""
    lines = stdout.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(b'{"integrated_stage_onload_complete"'))
    return lines[start + 1:]


def round_trip(executable, asset_root, fighter, course):
    origin = R.origin_for(setup_for(fighter))
    geometry = V.from_course(asset_root, course)
    with R.RouteSession(executable, asset_root, origin) as real, \
            R.RouteSession(executable, asset_root, origin, virtual_stage=geometry) as virtual:
        expected = real.run(origin.recorded)
        actual = virtual.run(origin.recorded)
    assert (expected.ticks, expected.outcome, expected.stop_reason) == (actual.ticks, actual.outcome, actual.stop_reason), \
        (fighter, course, 'virtual round trip ends differently')
    expected_lines, actual_lines = after_startup(expected.stdout), after_startup(actual.stdout)
    first = next((i for i, (a, b) in enumerate(zip(expected_lines, actual_lines)) if a != b), None)
    assert first is None and len(expected_lines) == len(actual_lines), \
        (fighter, course, 'virtual round trip diverges at observation line', first)
    return {'origin': origin.id, 'course': course, 'ticks': actual.ticks, 'outcome': actual.outcome,
            'observation_lines': len(actual_lines), 'lines': len(geometry.lines), 'vertices': len(geometry.vertices)}


def moving_host_diverges(executable, asset_root):
    """Fox's course: the first observation line already differs, and only in
    target 204's z (its track's quantized key against the descriptor)."""
    origin = R.origin_for(setup_for(GENERATED_HOST))
    geometry = V.from_course(asset_root, 'fox-targets')
    with R.RouteSession(executable, asset_root, origin) as real, \
            R.RouteSession(executable, asset_root, origin, virtual_stage=geometry) as virtual:
        expected = after_startup(real.run(R.Route(origin.id, origin.recorded.pads[:2])).stdout)
        actual = after_startup(virtual.run(R.Route(origin.id, origin.recorded.pads[:2])).stdout)
    first = next((i for i, (a, b) in enumerate(zip(expected, actual)) if a != b), None)
    assert first is not None, 'a host with moving targets round-tripped; the animation strip is gone'
    real_targets = {t['slot']: t['position'] for t in json.loads(expected[first])['targets']}
    virtual_targets = {t['slot']: t['position'] for t in json.loads(actual[first])['targets']}
    differing = sorted(slot for slot in real_targets if real_targets[slot] != virtual_targets[slot])
    assert differing == [204] and real_targets[204][:2] == virtual_targets[204][:2], (real_targets, virtual_targets)
    return {'first_differing_line': first, 'slot': 204, 'real_z': real_targets[204][2],
            'virtual_z': virtual_targets[204][2]}


def loaded_as_written(executable, asset_root, geometry, origin):
    with R.RouteSession(executable, asset_root, origin, virtual_stage=geometry) as session, R.RouteServer(session) as server:
        assert server.geometry() == geometry.expected_lines(), 'server geometry differs from the generated stage'
        assert tuple(server.state['position']) == geometry.spawn[:2], (server.state['position'], geometry.spawn)
        assert server.state['remaining_targets'] == 10
        # A target spawns grounded, so the constructor rests it on the floor
        # below its joint; the first physics tick returns it to the joint, as on
        # the real courses.
        server.step((origin.neutral(),))
        items = server.items()
        targets = sorted((item[2], item[3]) for item in items if item[0] == TARGET_KIND)
        assert len(items) == 10 and targets == sorted(t[:2] for t in geometry.targets), (targets, geometry.targets)
        server.step((origin.neutral(),))
        return {'name': geometry.name, 'lines': len(geometry.lines), 'vertices': len(geometry.vertices),
                'position_after_two_ticks': server.state['position']}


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
    return {'levels': {str(k): v for k, v in levels.items()}, 'cells': report['cells'],
            'first_break_tick': cell.tick, 'seconds': round(time.perf_counter() - started, 1)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--report', type=Path)
    parser.add_argument('--rounds', type=int, default=8)
    args = parser.parse_args()
    executable, asset_root = args.executable.resolve(), args.asset_root.resolve()
    if not all(R.origin_cases(setup_for(f)) for f, _ in HOSTS) or not R.origin_cases(setup_for(GENERATED_HOST)):
        print('skip: qualified cases missing')
        return 0
    report = {'round_trips': [round_trip(executable, asset_root, f, c) for f, c in HOSTS],
              'moving_host': moving_host_diverges(executable, asset_root)}
    origin = R.origin_for(setup_for(GENERATED_HOST))
    report['generated'] = [loaded_as_written(executable, asset_root, V.generate(random.Random(seed)), origin)
                           for seed in (1, 2, 3)]
    easy = V.generate(random.Random(5), V.EASY)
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
