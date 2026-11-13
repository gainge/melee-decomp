#!/usr/bin/env python3
"""Tour segments and their table on the engine, along Fox's recorded clear: the
break states of the route replay from the origin to their keys and end in a
completion; the table keeps the earliest arrival per key, restores a displaced
arrival when its successor proves barren, bans the barren one, prices what is
left by the cheapest order over the segments seen between targets and leaves alone entries that cannot beat the
best route and names pairs to dig by the time to gain; random segments end with returns that are their rewards' sum, a
success's return is its time and potentials alone, a failure pays its whole
horizon and a margin, and each arrival offered is sooner than the table's, replays to
its own state and completes the course if it says so; worker shards step
segments as two courses of one controller (geometry observed after rl_course's
columns, the course named beside the motion) and take assignments; a demonstration segment starts on its route between
two breaks toward the target the route broke next; a key tells a grounded
arrival from one in the air with a jump left, one without and one that can only
fall; a dig keeps the earliest state per cell with pads that replay to it from
its entry, starts segments at its cells and times them from the entry; an
episode named a second goal runs on past its first break. Skips
without numpy or the qualified Fox case."""
import argparse
import json
from pathlib import Path
import random

from dataclasses import replace as dataclasses_replace

import route as R
from test_learn import origin_fox


def check_seeds(C, U, world, pads):
    seeds = list(U.arrivals_along(world, pads))
    assert seeds and seeds[-1]['complete'] and not any(seed['complete'] for seed in seeds[:-1])
    assert [seed['tick'] for seed in seeds] == sorted(seed['tick'] for seed in seeds)
    for seed in seeds[::3]:
        with world.root.keep(C.pads_of(seed['route'])) as cold:
            assert cold.state['hash'] == seed['id'] and cold.state['tick'] - world.root.tick == seed['tick']
            assert U.key_of(cold.state) == seed['key']
    return seeds


def check_keys(U):
    state = lambda **changed: {'broken_targets': 5, 'break_order': '13', 'remaining_targets': 8, 'ground_or_air': 1,
                               'motion_id': 68, 'jumps_used': 1, 'position': [-40.0, 70.0]} | changed
    assert U.key_of(state()) == (5, 2, U.JUMP_LEFT, -2, 2) and U.key_of(state(jumps_used=2))[2] == U.NO_JUMP
    assert U.key_of(state(ground_or_air=0, jumps_used=2))[2] == U.GROUNDED
    assert U.key_of(state(motion_id=U.FALL_SPECIAL[0]))[2] == U.HELPLESS
    assert U.key_of(state(position=[-40.0, 30.0])) != U.key_of(state()), 'an arrival elsewhere is another key'
    assert U.key_of(state(remaining_targets=0, jumps_used=2)) == (5, 2, U.GROUNDED, 0, 0), 'a completion has one key per last target'


def check_dig(C, U, config, session, entries, earliest):
    """Every segment starts at a cell of one dig: cells replay from the entry,
    and a segment's time and arrival count from the entry."""
    import dataclasses
    name, tick, route, _ = entries[-1]
    env = U.TourEnv(dataclasses.replace(config, dig_share=1.0), (entries[-1:], earliest, []), 16, seed=8)
    try:
        with env.world.root.keep(C.pads_of(route)) as there:
            goals = tuple(sorted(C.standing(there.state, env.world.track))[:2])
        assert env.assign(entries[-1:], earliest, [(name, route, goals)]) == (0, [(name, goals, 1, None)])
        dig = env.digs[name, goals]
        rng, led = random.Random(9), 0
        for _ in range(200):
            observations, motions, rewards, dones, finished, found, forced = env.step(
                [[rng.randrange(size) for size in C.SIZES] for _ in env.episodes])
            led += sum(summary['cell'] for summary in finished)
            for episode in env.episodes:
                # Segments begun before the dig was assigned run out as they were.
                assert episode.dig is None or episode.prefix == dig.pads + episode.lead.whole() and \
                    episode.goal == goals[dig.stage(episode.snap.state)] and episode.started >= dig.tick
            for arrival in found:
                with env.world.root.keep(C.pads_of(arrival['route'])) as cold:
                    assert cold.state['hash'] == arrival['id'] and arrival['parent'] == name
        assert len(dig.cells) > 8 and led, 'no segment started beyond the entry'
        for key, (ticks, lead, path, starts, since, origin) in list(dig.cells.items())[::5]:
            assert len(lead) == ticks and since <= ticks and bool(since) == bool(key[0])
            with dig.parked.keep(lead.whole()) if lead else dig.parked.keep() as there:
                assert dig.cell(there.state) == key
        assert env.assign(entries[-1:], earliest, [(name, route, goals)])[1][0][2] == len(dig.cells), 'a dig named again keeps its cells'
        assert env.assign(entries[-1:], earliest) == (env.native_stops, []) and not env.digs
        return {'cells': len(dig.cells), 'from_cells': led}
    finally:
        env.close()


def check_follow(C, U, config, session, entries, earliest, route):
    """Segments that go on: an episode named a second goal keeps running past
    its first break toward it, and the table hears of the break all the same."""
    import dataclasses
    env = U.TourEnv(dataclasses.replace(config, follow_share=1.0, geometry=True), (entries, earliest, []), 24, seed=10)
    try:
        assert all(episode.after != episode.goal and (episode.after != C.NO_GOAL or episode.snap.state['remaining_targets'] < 2)
                   for episode in env.episodes)
        rng, onward = random.Random(11), 0
        for _ in range(300):
            before = [(episode, episode.goal, episode.after) for episode in env.episodes]
            observations, motions, rewards, dones, finished, found, forced = env.step(
                [[rng.randrange(size) for size in C.SIZES] for _ in env.episodes])
            onward += sum(summary['onward'] for summary in finished)
            for slot, (episode, goal, after) in enumerate(before):
                if env.episodes[slot] is episode and episode.goal != goal:
                    assert not dones[slot] and episode.goal == after and episode.first != C.NO_GOAL and \
                        episode.after not in (goal, after)
            lit = observations[:, len(observations[0]) - len(U.AFTER_NAMES):][:, :C.TARGETS].sum(1)
            assert lit.tolist() == [float(episode.after != C.NO_GOAL) for episode in env.episodes]
    finally:
        env.close()
    # Every episode a whole order from the origin: it starts there on the order's first goal, the rest queued.
    env = U.TourEnv(dataclasses.replace(config, order_share=1.0), (entries, earliest, []), 4, seed=12)
    try:
        order = sorted(env.world.track[0])
        env.assign(entries, earliest, orders=[('', order)])
        env.episodes = [env.start() for _ in env.episodes]
        assert all((episode.goal, episode.after, episode.queue, episode.prefix) == (order[0], order[1], tuple(order[2:]), ())
                   and episode.tick == env.base for episode in env.episodes)
        env.step([[0, 0, 0, 0]] * 4)
        # With a route, from one of its breaks, on what is left of the order there.
        env.assign(entries, earliest, orders=[(route, order)])
        for episode in [env.start() for _ in range(12)]:
            assert episode.tick - env.base in env.best.breaks and episode.prefix == env.best.whole[:episode.tick - env.base]
            assert not episode.snap.state['broken_targets'] >> episode.goal & 1
            episode.snap.close()
    finally:
        env.close()
    # Every episode the route replayed: whatever is sent, the decisions made are the route's and are reported.
    env = U.TourEnv(dataclasses.replace(config, teach_share=1.0), (entries, earliest, []), 6, seed=13)
    try:
        own = [found['order'] for found in U.arrivals_along(env.world, C.pads_of(route))][-1]
        env.assign(entries, earliest, orders=[(route, own)])
        env.episodes = [env.start() for _ in env.episodes]
        whole, ended = env.best.whole, 0
        for _ in range(120):
            before = list(env.episodes)
            if _ == 30:
                # A better route is adopted mid-replay: replays under way keep the route they began.
                env.assign(entries, earliest, orders=[(route[:-16], own)])
                env.best_route()
            if _ == 31:
                env.assign(entries, earliest, orders=[(route, own)])
                env.best_route()
                whole = env.best.whole
            *_, dones, finished, found, forced = env.step([[rng.randrange(size) for size in C.SIZES] for _ in env.episodes])
            # A break seen at a decision's end can stand in a cell its route's break tick did not: no completion does.
            assert (forced != -1).all() and not any(arrival['complete'] for arrival in found), 'a replay completes no sooner than its route'
            for slot, episode in enumerate(before):
                assert episode.prefix + tuple(episode.pads) == whole[:len(episode.prefix) + len(episode.pads)]
                if dones[slot]:
                    assert len(episode.prefix) + len(episode.pads) == len(whole), 'a replay ends where its route does'
                    ended += 1
        assert ended
        # A route's decisions are its own whatever stood at its address before it.
        shifted = whole[1:] + whole[:1]
        tick = next(tick for tick in range(100, len(whole) - 30) if env.decision(whole, tick) != env.decision(shifted, tick))
        expected = env.decision(shifted, tick)
        for _ in range(64):
            gone = tuple(list(whole))
            env.decision(gone, tick)
            del gone
            assert env.decision(tuple(list(shifted)), tick) == expected, 'a freed route lent its decisions to the next'
        # A replay whose route stops short of the course is the controller's from there, with a segment's time.
        env.episodes[0].snap.close()
        env.episodes[0] = episode = env.start()
        episode.script = episode.script[:episode.shown + 2]
        while env.episodes[0] is episode and episode.shown >= 0:
            env.step([[0, 0, 0, 0] for _ in env.episodes])
        assert env.episodes[0] is not episode or episode.deadline <= episode.tick + config.horizon, 'a replay past its route has no end'
    finally:
        env.close()
    # Joining the route.
    env = U.TourEnv(dataclasses.replace(config, geometry=True), (entries, earliest, []), 2, seed=14)
    try:
        # Hops: each starts on the route with the same targets broken as where it is to stand, and its
        # deadline is the route's time and half again.
        hopper = U.TourEnv(dataclasses.replace(config, hop_share=1.0, geometry=True), (entries, earliest, []), 8, seed=15)
        try:
            hopper.assign(entries, earliest, orders=[(route, own)])
            started = [hopper.hop() for _ in range(40)]
            hops = [segment for segment in started if segment is not None]
            assert len(hops) > 5
            for segment in hops:
                known, first = segment.home, segment.tick - hopper.base
                assert segment.point in [(x, y) for tick, x, y in known.stands if tick == first + segment.pace]
                assert known.masks[first] == known.masks[first + segment.pace] == segment.snap.state['broken_targets']
                assert segment.deadline - segment.tick == segment.pace * 3 // 2 + 20 and segment.prefix == known.whole[:first]
                segment.snap.close()
            hopper.episodes = [hopper.start() for _ in hopper.episodes]
            made = 0
            for _ in range(200):
                *_, finished, found, forced = hopper.step([[rng.randrange(size) for size in C.SIZES] for _ in hopper.episodes])
                made += sum('hop' in summary for summary in finished)
        finally:
            hopper.close()
        # A dig past its goals: a state with the route's targets broken sooner than the route had them
        # goes on through the rest of the route's order; the route's own state does not.
        env.assign(entries, earliest, orders=[(route, own)])
        known = env.best_route()
        tick = known.breaks[3]
        episode = U.Segment(env.world.root.keep(known.whole[:tick]), 'dug', known.whole[:tick - 9], list(known.whole[tick - 9:tick]),
                            own[2], 0, 0, 0.0, 0)
        state = episode.snap.state
        assert env.beyond(episode, state) is None, 'no sooner than its route'
        past = env.beyond(episode, dict(state, tick=state['tick'] - 4))
        assert (past.goal, past.after, past.queue) == (own[3], own[4], tuple(own[5:])) and past.home is known
        assert past.prefix == known.whole[:tick] and not past.pads and past.dig is None and past.via == 'dig '
        episode.snap.close()
        # Joining the route: a grounded state as far through its motion as the route is at a later tick is
        # offered the rest of the route from that tick. Whatever comes of it is a completion sooner than
        # the route that replays cold.
        env.assign(entries, earliest, orders=[(route, own)])
        env.best_route()
        whole, tried, joined = env.best.whole, 0, []
        with env.world.root.keep() as walker:
            for tick, pad in enumerate(whole[:-1], 1):
                state = walker.step((pad,))
                later = env.best.joins.get(env.join_key(state)) if not state['ground_or_air'] else None
                if later is not None and tried < 40 and tick % 7 == 0:
                    tried += 1
                    with walker.keep() as there:
                        episode = U.Segment(there, 'x', whole[:tick], [], own[-1], state['tick'], 0, 0.0, state['tick'])
                        # Where the route is this far through its motion only now, the state is taken for
                        # one that got here two ticks sooner: it is offered the rest from this tick.
                        env.join(episode, dict(state, tick=state['tick'] - 2 * (later == tick)), env.best)
                        assert episode.joined == later
        for arrival in env.found:
            pads = C.pads_of(arrival['route'])
            result = session.run(R.Route(session.origin.id, pads), full=False)
            assert arrival['complete'] and result.stop_reason == 'completed' and result.ticks == len(pads) < len(whole)
        joined, env.found = len(env.found), []
        assert tried
        return {'onward': onward, 'replays': ended, 'joins_tried': tried, 'joined': joined}
    finally:
        env.close()


def check_stage(C, U, env, pads):
    """Along the route, the lines the stage model gives for a state's rays cast the same rays as the state's own."""
    import features as F
    stage, seen, asked = env.stage, {}, 0
    with env.world.root.keep() as walker:
        for first in range(0, len(pads) - 8, 5):
            state = walker.step(pads[first:first + 5])
            x, y = state['position']
            mine = F.rays(stage.near(walker, state, seen), x, y + F.BODY_LIFT)
            assert mine == F.rays([tuple(line) for line in walker.geometry()], x, y + F.BODY_LIFT)
    assert not stage.always and 0 < stage.asked < len(pads) // 5, 'the model asked every time, or never'
    return {'looks': len(pads) // 5, 'asked': stage.asked, 'moving': len(stage.moving), 'lines': stage.count}


def check_table(U):
    table = U.Table(range(3))
    entry = lambda name, key, tick, complete=False, parent='root': {
        'id': name, 'key': key, 'tick': tick, 'route': '', 'complete': complete, 'parent': parent}
    assert table.offer(entry('root', U.ROOT_KEY, 0, parent=None)) and table.offer(entry('a', (1, 0, 0), 50, parent=None))
    assert not table.offer(entry('late', (1, 0, 0), 50)) and table.offer(entry('b', (1, 0, 0), 40))
    assert table.entries[(1, 0, 0)]['id'] == 'b' and table.entries[(1, 0, 0)]['displaced']['id'] == 'a'
    assert table.to_go()[1, 0] == 2 * table.OPTIMISTIC
    # Half of all segments succeed, so an entry with none is barren once it was due BARREN of them.
    done = {'entry': 'b', 'goal': 1, 'success': False, 'ticks': 400}
    table.record([{'entry': 'root', 'goal': 1, 'success': True, 'ticks': 30}] * (4 * table.BARREN))
    assert table.record([done] * table.BARREN) == 0 and table.record([done] * (3 * table.BARREN)) == 1
    assert table.entries[(1, 0, 0)]['id'] == 'a' and not table.offer(entry('b', (1, 0, 0), 40)), 'a barren arrival is banned'
    done = dict(done, entry='a')
    assert table.record([done] * (40 * table.BARREN)) == 0, "a given route's break state is never barren"
    assert table.record([{'entry': U.DEMO, 'goal': 2, 'success': True, 'ticks': 3}]) == 0 and 2 not in table.quickest, \
        'part of a segment is not a segment time'
    assert table.quickest == {1: 30} and table.pairs == {(U.C.NO_GOAL, U.GROUNDED, 1): 30}
    assert table.edge(U.C.NO_GOAL, 1, U.NO_JUMP) == table.OPTIMISTIC, 'a segment timed with a jump left is not one without'
    assert table.to_go()[5, U.C.NO_GOAL] == 30 and table.to_go()[0, U.C.NO_GOAL] == 3 * table.OPTIMISTIC, \
        'the rest is the cheapest order by the segments seen between targets'
    assert table.offer(entry('end', (7, 2, 0), 300, complete=True))
    assert {level: len(rows) for level, rows in table.live().items()} == {0: 1, 1: 1}, 'a completion starts no segment'
    table.best = 100
    assert list(table.live()) == [0], 'an entry the quickest segments cannot bring under the best route is left alone'
    weights = table.goal_weights(table.entries[(1, 0, 0)])
    assert set(weights) == {1, 2} and abs(sum(weights.values()) - 1) < 1e-9
    assert weights[1] < weights[2], 'a goal tried often for no arrival loses weight to an untried one'
    assert table.take([entry('c', (3, 1, 0), 70) | {'parent': 'a', 'goal': 1}]) == 1
    assert table.entries[(1, 0, 0)]['goals'][1][2] == 1 and table.goal_weights(table.entries[(1, 0, 0)])[1] > weights[1], \
        'an arrival the table took is credited to the pair that made it'
    assert table.returns(table.entries[(3, 1, 0)]) > table.returns(table.entries[(1, 0, 0)]), 'an untried entry is worth more trials'
    near = table.goal_weights(dict(table.entries[(3, 1, 0)], paths={2: 20.0}))[2]
    assert near == 1.0 and table.worth(dict(table.entries[(3, 1, 0)], paths={2: 400.0}))[2] * 3 == \
        table.worth(table.entries[(3, 1, 0)])[2], 'a goal far by the guide is worth less'
    before = table.entries[(1, 0, 0)]['trials']
    table.record([{'entry': 'a', 'goal': 2, 'success': True, 'ticks': 25, 'cell': True}])
    assert table.quickest[2] == 25 and table.entries[(1, 0, 0)]['trials'] == before, "a segment from a dig's cell is no trial"
    del table.quickest[2]
    rng, best, table.best = random.Random(5), table.best, None
    pairs = [table.dig(rng, 400) for _ in range(300)]
    assert {pair[0]['id'] for pair in pairs} <= {'root', 'a', 'c'} and all(
        not pair[0]['key'][0] >> goal & 1 for pair in pairs for goal in pair[1]), 'a dig is an entry that can be left and standing goals'
    assert {len(pair[1]) for pair in pairs} == {1, 2, 3} and all(len(set(pair[1])) == len(pair[1]) for pair in pairs)
    assert sum(table.dug.values()) == 300 and len(table.dug) > 3 and max(table.dug.values()) < 300, \
        'a segment dug before is believed less, so digs move on'
    table.best = best
    assert sorted(table.order(random.Random(6))) == [0, 1, 2]
    given = table.assignments(random.Random(0), 3, 2)
    assert len(given) == 3 and all(len(rows) == 1 and rows[0][:3] == ('root', 0, '') for rows in given)
    assert [row['broken'] for row in table.summary()] == [[], [0], [0, 1], [0, 1, 2]]
    assert table.levels() == {0: 0, 1: 50, 2: 70, 3: 300} and table.earliest()[(1, 0, 0)] == 50
    import json
    later = U.Table(range(3))
    later.offer(entry('slow', (1, 0, 0), 60, parent=None))
    later.offer(entry('quick', (3, 1, 0), 65))
    later.restore(json.loads(json.dumps(table.dump())), lambda held: tuple(held['key']))
    assert later.entries[(1, 0, 0)]['id'] == 'a' and later.entries[(1, 0, 0)]['displaced']['id'] == 'slow'
    assert later.entries[(3, 1, 0)]['id'] == 'quick' and later.best == 100 and later.quickest == table.quickest and later.pairs == table.pairs
    assert 'b' in later.banned and later.entries[(1, 0, 0)]['goals'] == table.entries[(1, 0, 0)]['goals']


def check_segments(C, U, env, session, steps, rng, earliest):
    import numpy as np
    count = len(env.episodes)
    totals, starts = np.zeros(count), [episode.phi for episode in env.episodes]
    successes, failures, arrivals, completed = 0, 0, 0, 0
    for _ in range(steps):
        actions = [[rng.randrange(size) for size in C.SIZES] for _ in range(count)]
        lefts = [episode.snap.state['remaining_targets'] for episode in env.episodes]
        horizons = [episode.deadline - episode.started for episode in env.episodes]
        observations, motions, rewards, dones, finished, found, forced = env.step(actions)
        assert observations.shape == (count, len(C.OBSERVATION_NAMES)) and np.isfinite(observations).all()
        # An episode that goes on to a second goal reports its first break and does not end.
        assert not observations[:, C.NEED_GOAL].any() and int(dones.sum()) <= len(finished)
        totals += rewards
        ended = iter(summary for summary in finished if not summary.get('onward'))
        for slot in np.flatnonzero(dones):
            summary = next(ended)
            assert abs(summary['return'] - totals[slot]) < 1e-4, "a segment's return is its rewards' sum"
            assert 0 < summary['ticks'] <= horizons[slot] + max(C.WAITS)
            if summary['success']:
                assert summary['cell'] or summary['return'] > -summary['ticks'] / C.UNIT - starts[slot] - lefts[slot] - 1e-4, \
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
                    assert U.key_of(cold.state) == arrival['key']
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
        assert shards.call('assign', [(payload[0][:1], {}), (payload[0][-1:], {})]) == [(0, []), (0, [])]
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
    check_keys(U)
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
        report['dig'] = check_dig(C, U, config, session, entries, earliest)
        staged = U.TourEnv(dataclasses_replace(config, geometry=True), (entries[-1:], earliest, []), 1, seed=16)
        try:
            report['stage'] = check_stage(C, U, staged, pads)
        finally:
            staged.close()
        report['follow'] = check_follow(C, U, config, session, entries[-6:], earliest, ''.join(pad.hex() for pad in pads))
    check_shards(C, U, config, (entries, earliest, []))
    report['passed'] = True
    if args.report:
        args.report.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
