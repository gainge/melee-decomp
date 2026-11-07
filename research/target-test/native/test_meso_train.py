#!/usr/bin/env python3
"""Meso training on the engine: task lists derive in parallel and reload
from their cache; a ClimbScript demonstration set loads through its manifest
(a shard of the wrong width or a set of another action schema is refused); a
few PPO iterations with a value warm-up, start-world rotation and a decaying
demonstration loss run on three tiny stages, and the demonstration loss
falls; the checkpoint carries the shared schemas and `task_kind: 'meso'`,
reloads to the same outputs, warm-starts a new network and exports to a numpy
policy that agrees; the evaluation report holds every task with the greedy
and sampled policy, script and random outcomes and per-band summaries with
the oracle comparison. The v2 checkpoint widens to ActionsV3 keeping the v2
actions' probabilities up to the new rows' mass (each group of new rows
exp(-penalty) of the row it copies); a v3 run warm-started from it trains on
the v2 demonstrations, saves the v3 schema and exports a numpy policy that
agrees, and a v2 trainer refuses the v3 checkpoint and a v3 demonstration
set. Skips without torch, numpy or the qualified Fox case."""
import argparse
from dataclasses import replace
import json
import math
from pathlib import Path
import random
import tempfile

import rl_env as E
import rl_meso as M
import sim as S
import stage_suite as SS
from test_learn import ensure_calibration, origin_fox
from test_meso import climb_stage


def tiny_stages():
    low, _ = SS.split_range('training')
    import rl_meso_train as MT
    return [('meso-climb', climb_stage(), None)] + MT.generated('training', low + MT.TRAIN_OFFSET + 5, 2, ('easy',))


def script_shard(stages, tasks, folder, horizon=M.HORIZON):
    """ClimbScript's successful episodes in the demonstration shard format."""
    import numpy as np
    obs, actions, dts, episodes = [], [], [], 0
    for task in tasks:
        try:
            world, goal = stages.world(task), stages.goal(task)
        except ValueError:          # a start whose fighter never stands
            continue
        script, pads = M.ClimbScript(world.world.attributes), E.ActionsV2(world.world.origin)
        rows = []
        with S.Sim(world.world, world.start(world.ready), goal) as sim:
            while not sim.done and sim.tick - sim.episode_start < horizon:
                observation, action, before = sim.observe(), script(sim.state, goal), sim.tick
                sim.step_pads(pads.pads(*action, sim.pads[-1] if sim.pads else None))
                rows.append((observation, action, sim.tick - before))
            if sim.reached:
                episodes += 1
                for o, a, dt in rows:
                    obs.append(o)
                    actions.append(a)
                    dts.append(dt)
    assert episodes, 'the script reached no goal'
    folder.mkdir(parents=True, exist_ok=True)
    n = len(obs)
    np.savez(folder / 'script-00000.npz', obs=np.asarray(obs, np.float32), actions=np.asarray(actions, np.int64),
             dt=np.asarray(dts, np.float32), weight=np.ones(n, np.float32), source=np.ones(n, np.int64))
    from ledger import split_sha256
    (folder / 'manifest.json').write_text(json.dumps({
        'schema': 'btt.meso-demos.v1', 'split_sha256': split_sha256(),
        'observation': {'schema': 'btt.sim-observation.v1', 'names': list(S.OBSERVATION_NAMES)},
        'actions': {'schema': E.ACTION_SCHEMA, 'presses': list(E.PRESSES), 'sticks': list(E.STICKS),
                    'waits': list(E.WAITS)},
        'shards': [{'path': 'script-00000.npz', 'rows': n}]}))
    return {'episodes': episodes, 'rows': n}


def bad_shard(folder):
    import numpy as np
    folder.mkdir(parents=True, exist_ok=True)
    np.savez(folder / 'bad.npz', obs=np.zeros((2, 3), np.float32), actions=np.zeros((2, 3), np.int64),
             dt=np.ones(2, np.float32), weight=np.ones(2, np.float32), source=np.zeros(2, np.int64))
    return folder / 'bad.npz'


def run(executable, asset_root, origin, tmp):
    import numpy as np
    import torch
    import rl_meso_train as MT
    import rl_policy as P
    import rl_train as T
    from ledger import split_sha256
    report = {}
    stage_list = tiny_stages()
    train_stages = M.Stages(executable, asset_root, origin, capacity=6)
    eval_stages = M.Stages(executable, asset_root, origin, capacity=4)
    try:
        tasks = MT.tasks_of(stage_list, train_stages, workers=2, cache=tmp / 'tasks')
        again = MT.tasks_of(stage_list, M.Stages(executable, asset_root, origin), workers=2, cache=tmp / 'tasks')
        assert tasks == again and len(list((tmp / 'tasks').glob('*.json'))) == len(stage_list), 'task cache'
        starts = {(t.stage, t.spawn) for t in tasks}
        assert len(starts) >= 3, starts
        report['tasks'] = MT.bands_summary(tasks)

        report['shard'] = script_shard(train_stages, tasks, tmp / 'demos')
        try:
            MT.Demos([bad_shard(tmp / 'bad')], 'cpu')
            raise AssertionError('a shard of the wrong width loaded')
        except ValueError:
            pass
        (tmp / 'bad/manifest.json').write_text(json.dumps({'actions': {'schema': 'btt.actions.v1'}}))
        try:
            MT.Demos([tmp / 'bad'], 'cpu')
            raise AssertionError('a set of another action schema loaded')
        except ValueError as error:
            assert 'action schema' in str(error), error
        for key in list(train_stages.worlds):
            train_stages.drop(key)

        MT.tasks_of(stage_list, eval_stages, workers=1, cache=tmp / 'tasks')
        held = MT.select(tasks, 2, 0)
        held = [replace(t, oracle_ticks=150) if i == 0 else t for i, t in enumerate(held)]
        run_dir = tmp / 'run'
        args = MT.parser().parse_args([
            'train', '--output', str(run_dir), '--warm-start', 'none', '--hidden', '32', '32', '--envs', '4',
            '--steps', '16', '--live', '2', '--rotate-every', '1', '--rotate-count', '1', '--iterations', '3',
            '--value-warmup', '1', '--demos', str(tmp / 'demos'), '--demo-coef', '1.0', '--demo-decay', '3',
            '--eval-every', '3', '--eval-worlds', '2', '--minibatch', '32', '--epochs', '2', '--lr', '3e-3',
            '--eval-samples', '2', '--eval-batch', '3', '--horizon', '200', '--seed', '1', '--cpu'])
        model, history = MT.train(args, tasks, train_stages, origin.id, held, eval_stages, ['tiny'])
        v3_dir = tmp / 'run-v3'
        args3 = MT.parser().parse_args([
            'train', '--output', str(v3_dir), '--actions', 'v3', '--warm-start', str(run_dir / 'policy.pt'),
            '--envs', '4', '--steps', '8', '--live', '2', '--rotate-every', '1', '--rotate-count', '1',
            '--iterations', '1', '--demos', str(tmp / 'demos'), '--demo-coef', '1.0', '--demo-decay', '1',
            '--eval-every', '1', '--eval-worlds', '2', '--minibatch', '32', '--epochs', '1', '--eval-samples', '1',
            '--eval-batch', '3', '--horizon', '120', '--seed', '2', '--cpu'])
        model3, _ = MT.train(args3, tasks, train_stages, origin.id, held, eval_stages, ['tiny'])
    finally:
        train_stages.close()
        eval_stages.close()

    rows = [json.loads(line) for line in (run_dir / 'log.jsonl').read_text().splitlines()]
    phases = [r.get('phase') for r in rows[1:]]
    assert phases == ['value-warmup', 'ppo', 'ppo', 'ppo'], phases
    assert [r['demo_coef'] for r in rows if r.get('phase') == 'ppo'] == [1.0, round(2 / 3, 6), round(1 / 3, 6)]
    first, last = rows[0]['demo_nll'], rows[-1]['demo_nll']
    assert last < first, ('the demonstration loss did not fall', first, last)
    curriculum = json.loads((run_dir / 'curriculum.json').read_text())
    assert curriculum['worlds_opened'] > args.live, 'start worlds never rotated'
    report['training'] = {'decisions': history[-1]['decisions'], 'demo_nll': [round(first, 4), round(last, 4)],
                          'worlds_opened': curriculum['worlds_opened'],
                          'decisions_per_second': [r.get('decisions_per_second') for r in rows[1:]]}

    saved = torch.load(run_dir / 'policy.pt', map_location='cpu', weights_only=False)
    assert saved['schema'] == T.SCHEMA and saved['task_kind'] == 'meso' and saved['split_sha256'] == split_sha256()
    assert saved['observation'] == T.OBSERVATION_SCHEMA and saved['actions'] == E.ACTION_SCHEMA
    probe = torch.tensor(np.load(tmp / 'demos/script-00000.npz')['obs'][:16])
    reloaded = T.network(len(S.OBSERVATION_NAMES), saved['sizes'], tuple(saved['hidden']))
    reloaded.load_state_dict(saved['state_dict'])
    model = model.cpu()
    with torch.no_grad():
        expect = model(probe)
        got = reloaded(probe)
    assert all(torch.equal(a, b) for a, b in zip(expect[0], got[0])) and torch.equal(expect[1], got[1])
    warm = MT.parser().parse_args(['train', '--output', str(tmp / 'unused'), '--warm-start', str(run_dir / 'policy.pt')])
    warmed, provenance = MT.build_model(warm, 'cpu')
    assert provenance['task_kind'] == 'meso' and warm.hidden == [32, 32]
    with torch.no_grad():
        assert torch.equal(warmed(probe)[1], expect[1]), 'the warm start differs from its checkpoint'
    policy = P.NumpyPolicy(run_dir / 'policy.json', split_sha256())
    assert policy.meta['task_kind'] == 'meso'
    for a, b in zip(policy.logits(probe.tolist()), expect[0]):
        assert np.allclose(a, b.numpy(), atol=1e-4), 'the numpy export disagrees'
    report['checkpoint'] = {'hidden': saved['hidden'], 'history': len(saved['history'])}
    report['widened'] = widened(run_dir, v3_dir, model3, probe, tmp)

    evaluation = json.loads((run_dir / 'eval.json').read_text())
    assert evaluation['schema'] == MT.EVAL_SCHEMA and len(evaluation['rows']) == len(held)
    for row in evaluation['rows']:
        for arm in ('policy', 'script', 'random'):
            assert {'reached', 'ticks'} <= set(row[arm]), (arm, row)
    summary = evaluation['summary']
    assert 'all' in summary and summary['all']['tasks'] == len(held)
    for row in evaluation['rows']:
        assert len(row['sampled']) == args.eval_samples, row['sampled']
    for entry in summary.values():
        assert {'policy', 'sampled', 'script', 'random', 'policy_vs_script', 'oracle'} <= set(entry)
        assert {'success', 'median_ticks'} <= set(entry['script'])
        assert {'success', 'any_success', 'median_ticks'} <= set(entry['sampled'])
    assert summary['all']['oracle']['tasks'] == 1
    report['evaluation'] = MT.compact(evaluation)
    return report


def widened(run_dir, v3_dir, model3, probe, tmp):
    """The v2 checkpoint as a v3 network, and the v3 run warm-started from it."""
    import torch
    import rl_meso_train as MT
    import rl_policy as P
    import rl_train as T
    from ledger import split_sha256
    v2, v3 = E.SPACES['v2'], E.SPACES['v3']
    penalty = 1.0
    state, hidden, provenance = MT.warm_start(run_dir / 'policy.pt', v3, penalty)
    assert provenance['widened'] == {'from': v2.schema, 'to': v3.schema, 'penalty': penalty}, provenance
    old, _ = MT.build_model(MT.parser().parse_args(['train', '--output', str(tmp / 'unused'), '--warm-start',
                                                    str(run_dir / 'policy.pt')]), 'cpu')
    new = T.network(len(S.OBSERVATION_NAMES), v3.sizes, tuple(hidden))
    new.load_state_dict(state)
    with torch.no_grad():
        (l2, value2), (l3, value3) = old(probe), new(probe)
    assert torch.equal(value2, value3), 'widening changed the value head'
    mass = []
    for k, (a, b) in enumerate(zip(l2, l3)):
        p2, p3 = a.softmax(-1), b.softmax(-1)
        n = v2.sizes[k]
        extra = p3[:, n:].sum(-1)
        assert torch.allclose(p3[:, :n], p2 * (1 - extra)[:, None], atol=1e-6), f'head {k}: v2 probabilities moved'
        for j in range(n):
            group = [i for i, (source, is_new, _) in enumerate(E.widening(v3, v2)[k]) if is_new and source == j]
            if group:
                assert torch.allclose(p3[:, group].sum(-1), p3[:, j] * math.exp(-penalty), atol=1e-6), (k, j)
        mass.append(round(float(extra.mean()), 4))

    saved = torch.load(v3_dir / 'policy.pt', map_location='cpu', weights_only=False)
    assert saved['actions'] == v3.schema and saved['sizes'] == list(v3.sizes) and saved['action_space'] == v3.describe()
    assert saved['warm_start']['widened']['from'] == v2.schema and saved['demos']['rows'] > 0
    policy = P.NumpyPolicy(v3_dir / 'policy.json', split_sha256())
    assert policy.space == v3
    model3 = model3.cpu()
    with torch.no_grad():
        expect = model3(probe)[0]
    for a, b in zip(policy.logits(probe.tolist()), expect):
        assert np_close(a, b.numpy()), 'the v3 numpy export disagrees'
    evaluation = json.loads((v3_dir / 'eval.json').read_text())
    assert all({'reached', 'ticks'} <= set(row['policy']) for row in evaluation['rows'])
    try:
        MT.warm_start(v3_dir / 'policy.pt', v2)
        raise AssertionError('a v2 trainer took a v3 checkpoint')
    except ValueError as error:
        assert 'action set' in str(error), error
    manifest = {'actions': v3.describe()}
    MT.check_manifest(manifest, 'v3 set', v3)
    try:
        MT.check_manifest(manifest, 'v3 set', v2)
        raise AssertionError('a v2 trainer took a v3 demonstration set')
    except ValueError as error:
        assert 'action schema' in str(error), error
    return {'new_mass': mass, 'sizes': list(v3.sizes)}


def np_close(a, b):
    import numpy as np
    return np.allclose(a, b, atol=1e-4)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    try:
        import numpy  # noqa: F401
        import torch  # noqa: F401
    except ImportError:
        print('skip: torch or numpy missing')
        return 0
    origin = origin_fox()
    if origin is None:
        print('skip: qualified Fox case missing')
        return 0
    executable, asset_root = args.executable.resolve(), args.asset_root.resolve()
    ensure_calibration(executable, asset_root, origin)
    random.seed(0)
    with tempfile.TemporaryDirectory() as tmp:
        report = run(executable, asset_root, origin, Path(tmp))
    report['passed'] = True
    if args.report:
        args.report.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
