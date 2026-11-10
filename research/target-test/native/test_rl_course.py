#!/usr/bin/env python3
"""Whole-course episodes on the engine, along Fox's recorded clear: the course
action vocabulary indexes ActionsV3 and drops the C-stick; the potential is zero
with no target left and otherwise below minus the targets left; a lineage forks
to the state its pads reach from the origin, before and after a replacement
that shares only a prefix (whose snapshots it keeps); random episodes end with
returns that are their rewards' sum, a completion's return is its time and
starting potential alone and above every failure's, and a completion reported
as beating its lineage cold-runs to its own last tick; worker shards step as
one batch and adopt a lineage. Skips without numpy or the qualified Fox case."""
import argparse
import json
from pathlib import Path
import random

import route as R
from test_learn import origin_fox


def check_vocabulary(C, E, S):
    assert C.SIZES == (len(C.PRESSES), len(C.STICKS), len(C.WAITS))
    assert not set(C.PRESSES) & set(S.CSTICK), 'a C-stick press does nothing in single-player input'
    assert [E.PRESSES_V3[i] for i in C._PRESS_V3] == list(C.PRESSES)
    assert [E.STICKS_V3[i] for i in C._STICK_V3] == list(C.STICKS)
    assert len(C.OBSERVATION_NAMES) == len(set(C.OBSERVATION_NAMES))


def check_potential(C):
    track = [{0: (0.0, 0.0), 1: (500.0, 0.0)}]
    state = dict(tick=1, position=(0.0, 0.0), broken_targets=0, remaining_targets=2)
    assert C.potential(dict(state, remaining_targets=0, broken_targets=3), track, 1.0) == 0.0
    assert C.potential(state, track, 1.0) == -2.0
    far = C.potential(dict(state, broken_targets=1, remaining_targets=1), track, 1.0)
    near = C.potential(dict(state, broken_targets=1, remaining_targets=1, position=(440.0, 0.0)), track, 1.0)
    assert -2.0 <= far < near < -1.0, 'approaching the nearest target raises the potential, within one break'
    assert C.potential(dict(state, broken_targets=1, remaining_targets=1), track, 0.0) == -1.0


def check_lineage(C, env, pads):
    lineage, root = env.lineages[0], env.world.root

    def agrees(tick):
        with lineage.fork(tick) as forked, root.keep(lineage.pads[:tick]) as cold:
            return forked.state['hash'] == cold.state['hash'] and forked.state['tick'] == cold.state['tick']

    ticks = (0, 1, C.ANCHOR - 1, C.ANCHOR, C.ANCHOR + 1, len(pads) // 2, len(pads) - 1)
    assert all(agrees(tick) for tick in ticks), 'a fork is not the state its pads reach'
    cut = 3 * C.ANCHOR + 5
    before = list(lineage.anchors)
    lineage.replace(pads[:cut] + (env.origin.neutral(),) * 40)
    assert lineage.anchors[:4] == before[:4], 'the shared prefix keeps its snapshots'
    assert len(lineage.anchors) == -(-(cut + 40) // C.ANCHOR)
    assert all(agrees(tick) for tick in (0, cut - 1, cut, cut + 39))
    lineage.replace(pads)
    assert all(agrees(tick) for tick in ticks)


def check_episodes(C, env, session, steps, rng):
    import numpy as np
    count = len(env.episodes)
    totals, starts = np.zeros(count), [episode.phi for episode in env.episodes]
    completions, failures, beat = [], [], 0
    for _ in range(steps):
        actions = [[rng.randrange(size) for size in C.SIZES] for _ in range(count)]
        observations, motions, rewards, dones, finished = env.step(actions)
        assert observations.shape == (count, len(C.OBSERVATION_NAMES)) and np.isfinite(observations).all()
        assert motions.shape == (count,) and (0 <= motions).all() and (motions < C.MOTIONS).all()
        assert int(dones.sum()) == len(finished)
        totals += rewards
        ended = iter(finished)
        for slot in np.flatnonzero(dones):
            summary = next(ended)
            assert abs(summary['return'] - totals[slot]) < 1e-4, "an episode's return is its rewards' sum"
            assert summary['ticks'] == summary['end'] - summary['start'] > 0
            if summary['completed']:
                assert abs(summary['return'] - (-summary['ticks'] / C.UNIT - starts[slot])) < 1e-4, \
                    "a completion's return is its time and starting potential"
                completions.append(summary['return'] + starts[slot])
            else:
                failures.append(summary['return'] + starts[slot])
            if summary['route']:
                route = C.pads_of(summary['route'])
                assert summary['completed'] and len(route) == summary['end'] < len(env.lineages[summary['lineage']].pads)
                result = session.run(R.Route(session.origin.id, route), full=False)
                assert result.stop_reason == 'completed' and result.ticks == len(route), \
                    'a route reported as beating its lineage does not cold-run'
                beat += 1
            else:
                assert not summary['completed'] or summary['end'] >= len(env.lineages[summary['lineage']].pads)
            totals[slot], starts[slot] = 0.0, env.episodes[slot].phi
    assert failures, 'random play ended no episode'
    assert not completions or min(completions) > max(failures), 'a failure outranks a completion'
    return {'completions': len(completions), 'failures': len(failures), 'beat': beat}


def check_shards(C, config, text, pads):
    import numpy as np
    shards = C.Shards(config, [text], 2, 3, seed=4)
    try:
        assert shards.count == 6 and shards.observations.shape == (6, len(C.OBSERVATION_NAMES))
        actions = np.zeros((6, 3), np.int64)
        for _ in range(4):
            observations, motions, rewards, dones, finished = shards.step(actions)
            assert observations.shape == (6, len(C.OBSERVATION_NAMES)) and rewards.shape == dones.shape == (6,)
        shorter = ''.join(pad.hex() for pad in pads[:len(pads) // 2])
        assert shards.adopt(0, shorter) == 0
        shards.step(actions)
    finally:
        shards.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    try:
        import numpy  # noqa: F401
    except ImportError:
        print('skip: numpy missing')
        return 0
    import rl_course as C
    import rl_env as E
    import sim as S
    check_vocabulary(C, E, S)
    check_potential(C)
    origin = origin_fox()
    if origin is None:
        print('skip: qualified Fox case missing')
        return 0
    executable, asset_root = str(args.executable.resolve()), str(args.asset_root.resolve())
    with R.RouteSession(executable, asset_root, origin) as session:
        result = session.run(origin.recorded, full=False)
        assert result.stop_reason == 'completed'
        pads = origin.recorded.pads[:result.ticks]
        # Near-end starts and a generous deadline, so random play completes some episodes.
        config = C.Config(case=str(origin.case_path), executable=executable, asset_root=asset_root,
                          stretch=3.0, spawn_share=0.0)
        env = C.CourseEnv(config, [pads], 24, seed=2)
        try:
            check_lineage(C, env, pads)
            report = check_episodes(C, env, session, 400, random.Random(3))
        finally:
            env.close()
    check_shards(C, config, ''.join(pad.hex() for pad in pads), pads)
    report['passed'] = True
    if args.report:
        args.report.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
