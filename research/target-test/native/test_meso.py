#!/usr/bin/env python3
"""Meso tasks on the engine: a stage's landings become tasks whose moved
spawn stands the fighter on the start landing, a zone goal is reached exactly
when the fighter stands on the goal landing, the scripted climb makes a
90-unit climb reproducibly, and an EnvBatch over the curriculum steps, resets
and hands every episode's world back; skips without the qualified Fox case."""
import argparse
import json
from pathlib import Path
import random

import rl_env as E
import rl_meso as M
import sim as S
import virtual_stage as V
from test_learn import ensure_calibration, origin_fox


def climb_stage():
    """A ground slab and a block 90 above it, 40 to the right of the spawn."""
    builder = V._Builder(random.Random(0), V.Params())
    builder.block(-150, -110, 150, -100, ledge=False)
    builder.block(20, -20, 60, -10, ledge=False)
    return builder.geometry((0, -85, 0), [(-140 + 25 * i, 150, 0.0) for i in range(10)], [], 'meso-climb')


def tasks_and_climb(stages):
    geometry = climb_stage()
    key = stages.add(geometry)
    tasks = M.tasks_for(key, geometry)
    up = next(t for t in tasks if t.rise > 0)
    down = next(t for t in tasks if t.rise < 0)
    assert (up.rise, up.band) == (90.0, 3) and up.start == down.goal and up.goal == down.start, tasks
    world = stages.world(up)
    with S.Sim(world.world, world.start(world.ready), stages.goal(up), observe=False) as sim:
        assert not sim.state['ground_or_air'] and S.actionable(sim.state)
        assert not sim.reached, 'the start landing is not the goal'
        floor = sim.state['position'][1]
    assert abs(floor - (up.spawn[1] - M.SPAWN_LIFT)) < 0.01, (floor, up.spawn)
    script = M.ClimbScript(world.world.attributes)
    first = M.rollout(stages, up, script)
    again = M.rollout(stages, up, script)
    assert first[0] and first[1] < 200, first[:2]
    assert first == again, 'the scripted rollout is not reproducible'
    # The zone goal: the climb's last state stands on the block, and a point
    # under the block (in the air) is not on it.
    goal = stages.goal(up)
    assert S.reached({'ground_or_air': 0, 'position': (40.0, -10.0)}, goal, None)
    assert not S.reached({'ground_or_air': 1, 'position': (40.0, -10.0)}, goal, None)
    assert not S.reached({'ground_or_air': 0, 'position': (40.0, -100.0)}, goal, None)
    # The observation's goal offset points at the landing's nearest point.
    start = world.start(world.ready)
    observation = S.observation(world.world, start.state, goal, world.world.attributes)
    x, y = start.state['position']
    gx, gy = goal.nearest(x, y)
    names = S.OBSERVATION_NAMES
    assert abs(observation[names.index('goal_dx')] * S.DISTANCE_SCALE - (gx - x)) < 1e-6
    assert abs(observation[names.index('goal_dy')] * S.DISTANCE_SCALE - (gy - y)) < 1e-6
    return {'tasks': len(tasks), 'climb_ticks': first[1], 'rise': up.rise}


def batch(stages):
    geometry = climb_stage()
    key = stages.add(geometry)
    curriculum = M.Curriculum(M.tasks_for(key, geometry))
    sample = M.sampler(stages, curriculum, horizon=60)
    env = E.EnvBatch(list(stages.worlds.values()), 4, sample, seed=3)
    rng = random.Random(5)
    ended = 0
    for _ in range(40):
        actions = [(rng.randrange(len(E.PRESSES)), rng.randrange(len(E.STICKS)), rng.randrange(len(E.WAITS)))
                   for _ in env.episodes]
        for _, _, done, truncated, info in env.step(actions):
            if done or truncated:
                ended += 1
                if not info.get('native_stop'):
                    curriculum.update(info['source'], info['reached'])
    assert ended and sum(stages.in_use.values()) == len(env.episodes), (ended, stages.in_use)
    env.close()
    return {'episodes_ended': ended, 'report': curriculum.report()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    origin = origin_fox()
    if origin is None:
        print('skip: qualified Fox case missing')
        return 0
    executable, asset_root = args.executable.resolve(), args.asset_root.resolve()
    ensure_calibration(executable, asset_root, origin)
    stages = M.Stages(executable, asset_root, origin)
    try:
        report = {'climb': tasks_and_climb(stages), 'batch': batch(stages)}
    finally:
        stages.close()
    report['passed'] = True
    if args.report:
        args.report.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
