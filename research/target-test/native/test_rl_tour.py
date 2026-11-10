#!/usr/bin/env python3
"""Tour segments and their table on the engine, along Fox's recorded clear: the
break states of the route replay from the origin to their keys and end in a
completion; the table keeps the earliest arrival per key, restores a displaced
arrival when its successor proves barren, bans the barren one, bounds what is
left by the quickest segments seen and leaves alone entries that cannot beat the
best route; random segments end with returns that are their rewards' sum, a
success's return is its time and potentials alone, a failure pays its whole
horizon and a margin, and each arrival offered is sooner than the table's, replays to
its own state and completes the course if it says so; worker shards step
segments as two courses of one controller (geometry observed after rl_course's
columns, the course named beside the motion) and take assignments; a demonstration segment starts on its route between
two breaks toward the target the route broke next. Skips without numpy or the
qualified Fox case."""
import argparse
import json
from pathlib import Path
import random

import route as R
from test_learn import origin_fox


def check_seeds(C, U, world, pads):
    seeds = list(U.arrivals_along(world, pads))
    assert seeds and seeds[-1]['complete'] and not any(seed['complete'] for seed in seeds[:-1])
    assert [seed['tick'] for seed in seeds] == sorted(seed['tick'] for seed in seeds)
    for seed in seeds[::3]:
        with world.root.keep(C.pads_of(seed['route'])) as cold:
            assert cold.state['hash'] == seed['id'] and cold.state['tick'] - world.root.tick == seed['tick']
            assert (cold.state['broken_targets'], C.last_broken(cold.state)) == seed['key']
    return seeds


def check_table(U):
    table = U.Table(range(3))
    entry = lambda name, key, tick, complete=False, parent='root': {
        'id': name, 'key': key, 'tick': tick, 'route': '', 'complete': complete, 'parent': parent}
    assert table.offer(entry('root', U.ROOT_KEY, 0, parent=None)) and table.offer(entry('a', (1, 0), 50, parent=None))
    assert not table.offer(entry('late', (1, 0), 50)) and table.offer(entry('b', (1, 0), 40))
    assert table.entries[(1, 0)]['id'] == 'b' and table.entries[(1, 0)]['displaced']['id'] == 'a'
    assert table.rest(1) == 2 * table.OPTIMISTIC
    # Half of all segments succeed, so an entry with none is barren once it was due BARREN of them.
    done = {'entry': 'b', 'goal': 1, 'success': False, 'ticks': 400}
    table.record([{'entry': 'root', 'goal': 1, 'success': True, 'ticks': 30}] * (4 * table.BARREN))
    assert table.record([done] * table.BARREN) == 0 and table.record([done] * (3 * table.BARREN)) == 1
    assert table.entries[(1, 0)]['id'] == 'a' and not table.offer(entry('b', (1, 0), 40)), 'a barren arrival is banned'
    done = dict(done, entry='a')
    assert table.record([done] * (40 * table.BARREN)) == 0, "a given route's break state is never barren"
    assert table.record([{'entry': U.DEMO, 'goal': 2, 'success': True, 'ticks': 3}]) == 0 and 2 not in table.quickest, \
        'part of a segment is not a segment time'
    assert table.quickest == {1: 30} and table.rest(1) == 30 + table.OPTIMISTIC
    assert table.offer(entry('end', (7, 2), 300, complete=True))
    assert {level: len(rows) for level, rows in table.live().items()} == {0: 1, 1: 1}, 'a completion starts no segment'
    table.best = 100
    assert list(table.live()) == [0], 'an entry the quickest segments cannot bring under the best route is left alone'
    weights = table.goal_weights(table.entries[(1, 0)])
    assert set(weights) == {1, 2} and abs(sum(weights.values()) - 1) < 1e-9
    assert weights[1] < weights[2], 'a goal tried often for no arrival loses weight to an untried one'
    assert table.take([entry('c', (3, 1), 70) | {'parent': 'a', 'goal': 1}]) == 1
    assert table.entries[(1, 0)]['goals'][1][2] == 1 and table.goal_weights(table.entries[(1, 0)])[1] > weights[1], \
        'an arrival the table took is credited to the pair that made it'
    assert table.returns(table.entries[(3, 1)]) > table.returns(table.entries[(1, 0)]), 'an untried entry is worth more trials'
    near = table.goal_weights(dict(table.entries[(3, 1)], paths={2: 20.0}))[2]
    assert near == 1.0 and table.worth(dict(table.entries[(3, 1)], paths={2: 400.0}))[2] * 3 == \
        table.worth(table.entries[(3, 1)])[2], 'a goal far by the guide is worth less'
    given = table.assignments(random.Random(0), 3, 2)
    assert len(given) == 3 and all(len(rows) == 1 and rows[0][:3] == ('root', 0, '') for rows in given)
    assert [row['broken'] for row in table.summary()] == [[], [0], [0, 1], [0, 1, 2]]
    assert table.levels() == {0: 0, 1: 50, 2: 70, 3: 300} and table.earliest()[(1, 0)] == 50
    import json
    later = U.Table(range(3))
    later.offer(entry('slow', (1, 0), 60, parent=None))
    later.offer(entry('quick', (3, 1), 65))
    later.restore(json.loads(json.dumps(table.dump())))
    assert later.entries[(1, 0)]['id'] == 'a' and later.entries[(1, 0)]['displaced']['id'] == 'slow'
    assert later.entries[(3, 1)]['id'] == 'quick' and later.best == 100 and later.quickest == table.quickest
    assert 'b' in later.banned and later.entries[(1, 0)]['goals'] == table.entries[(1, 0)]['goals']


def check_segments(C, U, env, session, steps, rng, earliest):
    import numpy as np
    count = len(env.episodes)
    totals, starts = np.zeros(count), [episode.phi for episode in env.episodes]
    successes, failures, arrivals, completed = 0, 0, 0, 0
    for _ in range(steps):
        actions = [[rng.randrange(size) for size in C.SIZES] for _ in range(count)]
        lefts = [episode.snap.state['remaining_targets'] for episode in env.episodes]
        horizons = [episode.deadline - episode.started for episode in env.episodes]
        observations, motions, rewards, dones, finished, found = env.step(actions)
        assert observations.shape == (count, len(C.OBSERVATION_NAMES)) and np.isfinite(observations).all()
        assert not observations[:, C.NEED_GOAL].any() and int(dones.sum()) == len(finished)
        totals += rewards
        ended = iter(finished)
        for slot in np.flatnonzero(dones):
            summary = next(ended)
            assert abs(summary['return'] - totals[slot]) < 1e-4, "a segment's return is its rewards' sum"
            assert 0 < summary['ticks'] <= horizons[slot] + max(C.WAITS)
            if summary['success']:
                assert summary['return'] > -summary['ticks'] / C.UNIT - starts[slot] - lefts[slot] - 1e-4, \
                    "a success's return is its time and potentials"
                successes += 1
            else:
                # A failure pays its whole horizon and the margin; approach and other breaks can offset part.
                assert summary['return'] <= -horizons[slot] / C.UNIT - C.FAIL_MARGIN + 1 + lefts[slot] + 1e-4
                failures += 1
            totals[slot], starts[slot] = 0.0, env.episodes[slot].phi
        for arrival in found:
            assert arrival['tick'] < earliest.get(arrival['key'], R.MAX_TICKS), 'an arrival no sooner than known was offered'
            earliest[arrival['key']] = arrival['tick']
            pads = C.pads_of(arrival['route'])
            assert len(pads) == arrival['tick']
            if arrival['complete']:
                result = session.run(R.Route(session.origin.id, pads), full=False)
                assert result.stop_reason == 'completed' and result.ticks == len(pads)
                completed += 1
            else:
                with env.world.root.keep(pads) as cold:
                    assert cold.state['hash'] == arrival['id']
                    assert (cold.state['broken_targets'], C.last_broken(cold.state)) == arrival['key']
            arrivals += 1
    assert failures and successes, 'random segments ended one way only'
    return {'successes': successes, 'failures': failures, 'arrivals': arrivals, 'completed': completed}


def check_demos(C, U, config, session, pads, seeds, entries, earliest):
    """With every segment a demonstration, each starts on the route between two
    of its breaks, toward the target the route broke next, and its arrivals are
    the route's pads to the start and its own after."""
    import dataclasses
    text = ''.join(pad.hex() for pad in pads)
    segments = U.segments_of(seeds)
    assert [last for _, last, _ in segments] == [seed['tick'] for seed in seeds] and segments[0][0] == 0
    env = U.TourEnv(dataclasses.replace(config, demo_share=1.0), (entries, earliest, [(text, segments)]), 24, seed=6)
    try:
        for episode in env.episodes:
            tick = episode.tick - env.base
            first, last, goal = next(row for row in segments if row[0] <= tick < row[1])
            assert episode.entry == U.DEMO and episode.goal == goal and episode.prefix == pads[:tick]
            assert episode.deadline - episode.tick >= max(config.horizon, last - tick)
        return check_segments(C, U, env, session, 300, random.Random(7), dict(earliest))
    finally:
        env.close()


def check_shards(C, U, config, payload):
    """Two workers as two courses of one controller: each observes geometry
    after rl_course's columns and names its course beside the motion."""
    import dataclasses
    import numpy as np
    configs = [dataclasses.replace(config, geometry=True, course=course) for course in (3, 5)]
    shards = C.Shards(configs, [payload, payload], 2, 3, seed=4, make=U.tour, each=True)
    try:
        assert shards.count == 6 and len(U.OBSERVATION_NAMES) == len(set(U.OBSERVATION_NAMES))
        assert U.OBSERVATION_NAMES[:len(C.OBSERVATION_NAMES)] == C.OBSERVATION_NAMES
        actions = np.zeros((6, len(C.SIZES)), np.int64)
        for _ in range(4):
            observations, motions, rewards, dones, finished, found = shards.step(actions)
            assert observations.shape == (6, len(U.OBSERVATION_NAMES)) and rewards.shape == dones.shape == (6,)
            assert np.isfinite(observations).all() and motions[:, 1].tolist() == [3, 3, 3, 5, 5, 5]
            assert all(summary['worker'] in (0, 1) for summary in finished)
        assert shards.call('assign', [(payload[0][:1], {}), (payload[0][-1:], {})]) == [0, 0]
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
    import rl_tour as U
    check_table(U)
    origin = origin_fox()
    if origin is None:
        print('skip: qualified Fox case missing')
        return 0
    executable, asset_root = str(args.executable.resolve()), str(args.asset_root.resolve())
    config = U.Config(case=str(origin.case_path), executable=executable, asset_root=asset_root, horizon=240)
    with R.RouteSession(executable, asset_root, origin) as session:
        result = session.run(origin.recorded, full=False)
        assert result.stop_reason == 'completed'
        pads = origin.recorded.pads[:result.ticks]
        # A worker's own world gives the seeds; late entries leave targets a random segment can reach.
        env = U.TourEnv(config, ([('root', 0, '', {})], {}, []), 2, seed=1)
        try:
            seeds = check_seeds(C, U, env.world, pads)
        finally:
            env.close()
        entries = [(seed['id'], seed['tick'], seed['route'], {}) for seed in seeds if not seed['complete']]
        earliest = {seed['key']: seed['tick'] for seed in seeds}
        env = U.TourEnv(config, (entries[-4:], earliest, []), 24, seed=2)
        try:
            report = check_segments(C, U, env, session, 500, random.Random(3), dict(earliest))
        finally:
            env.close()
        report['demos'] = check_demos(C, U, config, session, pads, seeds, entries, earliest)
    check_shards(C, U, config, (entries, earliest, []))
    report['passed'] = True
    if args.report:
        args.report.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
