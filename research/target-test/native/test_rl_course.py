#!/usr/bin/env python3
"""Whole-course episodes on the engine, along Fox's recorded clear: the course
action vocabulary indexes ActionsV3 and drops the C-stick; the potential is zero
with no target left and otherwise below minus the targets left, measured to the
goal when one stands; naming a goal takes no time, costs the potential between
the nearest target and the named one and holds until that target breaks; a lineage forks
to the state its pads reach from the origin, before and after a replacement
that shares only a prefix (whose snapshots it keeps); an arrival offered to the
frontier is the earliest its worker has seen for its key or soon after it, replays from the origin
to its tick and broken set, and starts an episode at that state with the route
as its prefix; random episodes end with
returns that are their rewards' sum, with the goal layer on and off, a completion's return is its time and
starting potential alone and above every failure's, and a completion reported
as beating its lineage cold-runs to its own last tick; worker shards step as
one batch and adopt a lineage. Skips without numpy or the qualified Fox case."""
import argparse
import dataclasses
import json
from pathlib import Path
import random

import route as R
from test_learn import origin_fox


def check_vocabulary(C, E, S):
    assert C.SIZES == (len(C.PRESSES), len(C.STICKS), len(C.WAITS), C.TARGETS)
    assert not set(C.PRESSES) & set(S.CSTICK), 'a C-stick press does nothing in single-player input'
    assert [E.PRESSES_V3[i] for i in C._PRESS_V3] == list(C.PRESSES)
    assert [E.STICKS_V3[i] for i in C._STICK_V3] == list(C.STICKS)
    assert len(C.OBSERVATION_NAMES) == len(set(C.OBSERVATION_NAMES))
    assert [C.OBSERVATION_NAMES[i] for i in C.LEFT_COLUMNS] == [f'target_{s}_left' for s in range(C.TARGETS)]


def check_potential(C):
    track = [{0: (0.0, 0.0), 1: (500.0, 0.0)}]
    state = dict(tick=1, position=(0.0, 0.0), broken_targets=0, remaining_targets=2)
    assert C.potential(dict(state, remaining_targets=0, broken_targets=3), track, 1.0) == 0.0
    assert C.potential(state, track, 1.0) == -2.0
    far = C.potential(dict(state, broken_targets=1, remaining_targets=1), track, 1.0)
    near = C.potential(dict(state, broken_targets=1, remaining_targets=1, position=(440.0, 0.0)), track, 1.0)
    assert -2.0 <= far < near < -1.0, 'approaching the nearest target raises the potential, within one break'
    assert C.potential(dict(state, broken_targets=1, remaining_targets=1), track, 0.0) == -1.0
    assert C.potential(state, track, 1.0, goal=1) < C.potential(state, track, 1.0, goal=0) == -2.0, \
        'a goal is measured in place of the nearest target'
    assert C.potential(dict(state, broken_targets=1, remaining_targets=1), track, 1.0, goal=0) == far, \
        'a broken goal measures the nearest target'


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


def check_goals(C, env):
    """Every fresh episode names a goal first: no tick passes, the observation
    carries the goal and the reward is the potential given up for it."""
    import numpy as np
    observations, _ = env.observe()
    assert observations[:, C.NEED_GOAL].all(), 'a fresh episode needs a goal'
    before = [(episode.tick, episode.phi) for episode in env.episodes]
    wanted = [max(C.standing(episode.snap.state, env.world.track)) for episode in env.episodes]
    observations, _, rewards, dones, finished, _ = env.step([[0, 0, 0, goal] for goal in wanted])
    assert not dones.any() and not finished and not observations[:, C.NEED_GOAL].any()
    goal_columns = [C.OBSERVATION_NAMES.index(f'goal_{s}') for s in range(C.TARGETS)]
    assert (observations[:, goal_columns].argmax(1) == np.asarray(wanted)).all()
    for episode, (tick, phi), reward, goal in zip(env.episodes, before, rewards, wanted):
        assert episode.tick == tick and episode.goal == goal and not episode.pads, 'naming a goal takes no time'
        named = C.potential(episode.snap.state, env.world.track, env.config.shaping, goal)
        assert abs(reward - (named - phi)) < 1e-6 and reward <= 1e-6 and episode.phi == named
    # A broken or absent target falls back to the nearest standing one.
    episode = env.episodes[0]
    episode.goal = C.NO_GOAL
    env.step([[0, 0, 0, 0]] + [[0, 0, 0, 0]] * (len(env.episodes) - 1))
    assert episode.goal in C.standing(episode.snap.state, env.world.track) or episode.goal == C.NO_GOAL


def check_frontier(C, env, rng):
    """Arrivals random play offers replay to their keys; a frontier holding one
    starts episodes at it."""
    found = []
    for _ in range(400):
        found += env.step([[rng.randrange(size) for size in C.SIZES] for _ in env.episodes])[5]
    assert found, 'random play broke no target'
    earliest = {}
    for arrival in found:
        assert arrival['tick'] < earliest.get(arrival['key'], 10 ** 9) + C.Frontier.LATE, \
            'an arrival long after its key\'s earliest was offered'
        earliest[arrival['key']] = min(arrival['tick'], earliest.get(arrival['key'], 10 ** 9))
        assert len(arrival['observation']) == len(C.OBSERVATION_NAMES) and arrival['observation'][C.NEED_GOAL] == 1.0
    arrival = found[-1]
    pads = C.pads_of(arrival['route'])
    with env.world.root.keep(pads) as cold:
        assert len(pads) == arrival['tick'] == cold.state['tick'] - env.base
        assert (cold.state['broken_targets'], C.last_broken(cold.state)) == arrival['key']
        assert abs(C.potential(cold.state, env.world.track, env.config.shaping) - arrival['phi']) < 1e-9
        assert cold.state['hash'] == arrival['id']
        assert not env.frontier.offer(arrival['key'], arrival['tick'] + C.Frontier.LATE, rng), \
            'an arrival long after the earliest is not offered'
        env.frontier.update([(arrival['id'], arrival['key'], arrival['tick'], arrival['route'])], [arrival['id']], [1.0])
        forced = C.CourseEnv.start(env)
        try:
            assert forced.frontier and forced.prefix == pads and forced.snap.state['hash'] == cold.state['hash']
            assert forced.deadline == env.base + C.deadline_for(env.config, len(env.lineages[0].pads), arrival['tick'])
        finally:
            forced.snap.close()
    env.frontier.update([], [], [])
    assert not env.frontier.entries and not env.frontier.parked and not C.CourseEnv.start(env).frontier


def check_episodes(C, env, session, steps, rng):
    import numpy as np
    count = len(env.episodes)
    # Episodes already under way carry their rewards so far and the potential they started at.
    totals = np.asarray([episode.ret for episode in env.episodes], np.float64)
    starts = [episode.phi - episode.ret - (episode.tick - episode.started) / C.UNIT for episode in env.episodes]
    completions, failures, beat = [], [], 0
    for _ in range(steps):
        actions = [[rng.randrange(size) for size in C.SIZES] for _ in range(count)]
        observations, motions, rewards, dones, finished, _ = env.step(actions)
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
        actions = np.zeros((6, len(C.SIZES)), np.int64)
        for _ in range(4):
            observations, motions, rewards, dones, finished, found = shards.step(actions)
            assert observations.shape == (6, len(C.OBSERVATION_NAMES)) and rewards.shape == dones.shape == (6,)
            assert not found, 'arrivals are offered only with a frontier share'
        shorter = ''.join(pad.hex() for pad in pads[:len(pads) // 2])
        assert shards.adopt(0, shorter) == 0
        shards.rank([], [], [])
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
        report = {}
        for goals in (True, False):
            env = C.CourseEnv(dataclasses.replace(config, goals=goals, frontier_share=1.0 if goals else 0.0),
                              [pads], 24, seed=2)
            try:
                if goals:
                    check_lineage(C, env, pads)
                    check_goals(C, env)
                    check_frontier(C, env, random.Random(5))
                else:
                    assert not env.observe()[0][:, C.NEED_GOAL].any(), 'no goal is asked for with the layer off'
                report['goals' if goals else 'nearest'] = check_episodes(C, env, session, 500, random.Random(3))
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
