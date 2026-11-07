#!/usr/bin/env python3
"""Meso demonstrations on the engine: ActionsV2 decoding reproduces pads
exactly with the fewest decisions and names what it cannot express; ActionsV3
keeps every v2 decision's pads, round-trips its own and expresses what v2
dropped (search air-dodge angles, the shield drop, a held special or
shield); an oracle move built from a scripted climb lands before its
archived child, decodes, replays to the same tick and state and becomes an
episode, while a move with a held special is dropped and counted in v2 and
kept in v3; the scripted episode is rl_meso.rollout's own; shards round-trip
with their action schema; held-out suites are refused. Skips without the
qualified Fox case or numpy."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import random
import tempfile

import landings as LZ
import meso_demos as D
import rl_env as E
import rl_meso as M
import sim as S
from test_learn import ensure_calibration, origin_fox
from test_meso import climb_stage


def decoding(origin):
    decoder = D.Decoder(origin)
    rng = random.Random(4)
    for _ in range(200):
        decisions = [(rng.randrange(len(E.PRESSES)), rng.randrange(len(E.STICKS)), rng.randrange(len(E.WAITS)))
                     for _ in range(rng.randint(1, 8))]
        previous = rng.choice([None, decoder.actions.pads(2, 0, 0)[0]])
        pads = decoder.pads(decisions, previous)
        found, why = decoder.decode(pads, previous)
        assert why is None and decoder.pads(found, previous) == pads, decisions
        assert len(found) <= len(decisions)
    neutral = E.STICKS.index('neutral')
    b = decoder.actions.pads(E.PRESSES.index('special'), E.STICKS.index('up'), 0)[0]
    assert decoder.decode([b, b], None) == (None, 'held'), 'a special held two ticks is not an ActionsV2 decision'
    x = decoder.actions.pads(E.PRESSES.index('jump-hold'), neutral, 0)[0]
    assert decoder.decode([x] * 30, None)[0] is not None, 'a held jump continues'
    assert decoder.reason(origin.pad(('L',), (39, 70), triggers=(140, 0))) == 'stick'
    assert decoder.reason(origin.pad(('Z',))) == 'buttons'
    return {'round_trips': 200}


def decoding_v3(origin):
    v2, v3 = E.SPACES['v2'], E.SPACES['v3']
    assert E.extends(v3, v2) and v3.sizes[0] > v2.sizes[0] and v3.sizes[1] > v2.sizes[1]
    old, new = E.ActionsV2(origin), E.ActionsV3(origin)
    decoder = D.Decoder(origin, v3)
    rng = random.Random(5)
    for _ in range(300):
        previous = rng.choice([None, old.pads(2, 0, 0)[0], new.pads(v3.presses.index('special-hold'), 0, 0)[0],
                               new.pads(v3.presses.index('shield-hold'), 0, 0)[0]])
        triple = tuple(rng.randrange(n) for n in v2.sizes)
        assert new.pads(*triple, previous) == old.pads(*triple, previous), ('a v2 decision changed in v3', triple)
    for _ in range(200):
        decisions = [tuple(rng.randrange(n) for n in v3.sizes) for _ in range(rng.randint(1, 8))]
        previous = rng.choice([None, decoder.actions.pads(2, 0, 0)[0]])
        pads = decoder.pads(decisions, previous)
        found, why = decoder.decode(pads, previous)
        assert why is None and decoder.pads(found, previous) == pads, decisions
        assert len(found) <= len(decisions)
    press = {name: i for i, name in enumerate(v3.presses)}
    neutral, up = v3.sticks.index('neutral'), v3.sticks.index('up')
    # What v2 dropped: a special held two and three ticks (Moves.move), air
    # dodges at navigation's angles and on consecutive ticks, the shield drop.
    v2_decoder = D.Decoder(origin)
    b = origin.pad(('B',), (0, 80))
    for ticks in (2, 3):
        pads = [b] * ticks + [origin.pad(stick=(80, 0))] * 4
        assert v2_decoder.decode(pads, None) == (None, 'held')
        found, why = decoder.decode(pads, None)
        assert why is None and found[0] == (press['special-hold'], up, v3.waits.index(ticks)), found
    dodge = origin.pad(('L',), (39, 70), triggers=(140, 0))
    assert v2_decoder.reason(dodge) == 'stick' and decoder.reason(dodge) is None
    assert v3.vectors[v3.sticks[decoder.stick_of[dodge.record]]] == (39, 70)
    chained = [origin.pad(('L',), (57, 57), triggers=(140, 0)), origin.pad(('L',), (-57, 57), triggers=(140, 0)),
               origin.pad(stick=(-80, 0))]
    assert v2_decoder.decode(chained, None) == (None, 'held')
    found, why = decoder.decode(chained, None)
    assert why is None and [p for p, _, _ in found] == [press['shield'], press['shield-hold'], press['none']], found
    drop = [origin.pad(('L',), triggers=(140, 0)), origin.pad(('L',), (-30, -54), triggers=(140, 0))]
    found, why = decoder.decode(drop, None)
    assert why is None and v3.sticks[found[-1][1]] == 'shield-drop-left', found
    # Every dodge Maneuver.program can press is in the vocabulary.
    for side in (1, -1):
        for degrees in range(1, 91):
            r = math.radians(degrees)
            xy = (side * round(80 * math.cos(r)), round(80 * math.sin(r)))
            assert decoder.reason(origin.pad(('L',), xy, triggers=(140, 0))) is None, xy
    assert decoder.reason(origin.pad(('Z',))) == 'buttons'
    return {'v2_kept': 300, 'round_trips': 200, 'sticks': v3.sizes[1], 'presses': v3.sizes[0]}


def climb(world, goal, start):
    """ClimbScript from a start until it lands on the goal: its pads."""
    script = M.ClimbScript(world.attributes)
    actions = E.ActionsV2(world.origin)
    with S.Sim(world, start, goal, observe=False) as sim:
        while not sim.done and sim.tick - sim.episode_start < M.HORIZON:
            press, stick, wait = script(sim.state, goal)
            sim.step_pads(actions.pads(press, stick, wait, sim.pads[-1] if sim.pads else None))
        assert sim.reached, 'the scripted climb did not land'
        return list(sim.pads[len(start.pads):])


def cell(world, pads):
    with world.root.keep(tuple(pads)) as walker:
        state = walker.state
    assert not state['ground_or_air'], 'a stored cell is grounded'
    x, y = state['position']
    return {'x': round(x, 6), 'y': round(y, 6), 'tick': state['tick'], 'mask': 0, 'pads': ''.join(p.hex() for p in pads)}


def oracle(executable, asset_root, origin, space=E.SPACES['v2']):
    """The moves on the climb stage: up the block, and off it with a special
    held two ticks, which v2 drops and v3 keeps."""
    geometry = climb_stage()
    zone_list = LZ.zones(geometry)
    ground, block = LZ.zone_at(zone_list, 0, -100), LZ.zone_at(zone_list, 40, -10)
    world = E.StageWorld(executable, asset_root, origin, geometry)
    decoder = D.Decoder(origin, space)
    try:
        ready = list(M.ready_pads(world))
        start = world.world.start(ready)
        try:
            up = climb(world.world, S.Goal.landing(zone_list[block]['segments']), start)
        finally:
            start.close()
        actions = E.ActionsV2(origin)
        neutral = actions.pads(0, E.STICKS.index('neutral'), 0)[0]
        # The child is archived after standing a while, so the move lands earlier.
        parent, child = cell(world.world, ready), cell(world.world, ready + up + [neutral] * 20)
        # A special held two ticks, then off the block: a move only ActionsV3 expresses.
        right = actions.pads(0, E.STICKS.index('right'), 0)[0]
        special = actions.pads(E.PRESSES.index('special'), E.STICKS.index('neutral'), 0)[0]
        down = ready + up + [neutral] * 20 + [special] * 2 + [neutral] * 40 + [right] * 30 + [neutral] * 150
        back = cell(world.world, down)
        counts = Counter()
        episodes = D.oracle_stage(world.world, geometry, [[parent, child, back]], decoder, counts)
        if space.schema != E.ACTION_SCHEMA:
            by_pair = {(e['start'], e['goal']): e for e in episodes}
            assert len(episodes) == 2 and set(by_pair) == {(ground, block), (block, ground)}, episodes
            down_episode = by_pair[(block, ground)]
            hold = space.presses.index('special-hold')
            assert any(p == hold for p, _, _ in down_episode['actions']), down_episode['actions']
            assert counts['pairs'] == counts['pairs_kept'] == counts['verified'] == 2 and not counts['pairs_lost'], counts
            episode = by_pair[(ground, block)]
            assert decoder.pads(episode['actions'], ready[-1]) == up[:episode['ticks']]
            return episode, {'decisions': len(episode['actions']), 'held_decisions': len(down_episode['actions']),
                             'counts': dict(counts)}
        assert [(e['start'], e['goal']) for e in episodes] == [(ground, block)], episodes
        episode = episodes[0]
        # The script checks for the goal per decision, the move per tick.
        assert episode['ticks'] <= len(up) < episode['oracle_ticks'] == len(up) + 20, episode
        assert decoder.pads(episode['actions'], ready[-1]) == up[:episode['ticks']], 'decoded decisions differ from the climb'
        assert len(episode['obs']) == len(episode['actions']) == len(episode['dt'])
        assert sum(episode['dt']) == episode['ticks'] and all(len(o) == len(S.OBSERVATION_NAMES) for o in episode['obs'])
        assert episode['rise'] == 90.0 and episode['band'] == 3, episode
        assert counts['pairs'] == 2 and counts['pairs_kept'] == 1 and counts['verified'] == 1, counts
        assert counts['drop_held'] == 1 and counts['pairs_lost'] == 1, counts
        return episode, {'climb_ticks': len(up), 'decisions': len(episode['actions']), 'counts': dict(counts)}
    finally:
        world.close()


def scripted(executable, asset_root, origin):
    stages = M.Stages(executable, asset_root, origin)
    try:
        geometry = climb_stage()
        key = stages.add(geometry)
        up = next(t for t in M.tasks_for(key, geometry) if t.rise > 0)
        world = stages.world(up)
        episode = D.script_episode(stages, up, M.ClimbScript(world.world.attributes))
        reached, ticks, _ = M.rollout(stages, up, M.ClimbScript(world.world.attributes))
        assert episode is not None and reached and episode['ticks'] == ticks == sum(episode['dt']), (episode, ticks)
        return episode, {'ticks': ticks, 'decisions': len(episode['actions'])}
    finally:
        stages.close()


def shards(episodes, schema=E.ACTION_SCHEMA):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'shard-0000.npz'
        rows = D.write_shard(path, 'shard-0000', [dict(e, stage='climb') for e in episodes], schema)
        arrays, meta = D.read_shard(path)
    assert meta['actions'] == schema
    assert [list(a) for e in episodes for a in e['actions']] == arrays['actions'].tolist()
    assert rows == sum(len(e['actions']) for e in episodes) == len(arrays['obs'])
    assert arrays['obs'].shape == (rows, len(S.OBSERVATION_NAMES)) and str(arrays['obs'].dtype) == 'float32'
    assert arrays['actions'].shape == (rows, 3) and str(arrays['actions'].dtype) == 'int16'
    assert str(arrays['dt'].dtype) == str(arrays['weight'].dtype) == 'float32'
    for i, e in enumerate(meta['episodes']):
        rows_of = slice(e['first'], e['first'] + e['decisions'])
        assert (arrays['episode'][rows_of] == i).all() and abs(float(arrays['weight'][rows_of].sum()) - 1) < 1e-5
        assert int(arrays['dt'][rows_of].sum()) == e['ticks']
        assert (arrays['source'][rows_of] == D.SOURCES.index(e['source'])).all()
    return {'rows': rows}


def held_out_refused():
    with tempfile.TemporaryDirectory() as tmp:
        for name, split in (('heldout-x', 'training'), ('plain', 'held_out'), ('train-x', 'training')):
            (Path(tmp) / name).mkdir()
            (Path(tmp) / name / 'suite.json').write_text(json.dumps({'split': split}))
        assert D.training_suites([Path(tmp) / 'train-x'])
        for name in ('heldout-x', 'plain'):
            try:
                D.training_suites([Path(tmp) / name])
            except Exception:
                continue
            raise AssertionError(f'{name} was accepted')
    return {'refused': 2}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    origin = origin_fox()
    try:
        import numpy  # noqa: F401
    except ImportError:
        numpy = None
    if origin is None or numpy is None:
        print('skip: qualified Fox case or numpy missing')
        return 0
    executable, asset_root = args.executable.resolve(), args.asset_root.resolve()
    ensure_calibration(executable, asset_root, origin)
    report = {'decoding': decoding(origin), 'decoding_v3': decoding_v3(origin), 'held_out': held_out_refused()}
    oracle_episode, report['oracle'] = oracle(executable, asset_root, origin)
    v3_episode, report['oracle_v3'] = oracle(executable, asset_root, origin, E.SPACES['v3'])
    script_episode, report['script'] = scripted(executable, asset_root, origin)
    report['shards'] = shards([oracle_episode, script_episode])
    # Script rows are ActionsV2 indices, the same decisions in v3.
    report['shards_v3'] = shards([v3_episode, script_episode], E.ACTION_SCHEMA_V3)
    report['passed'] = True
    if args.report:
        args.report.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
