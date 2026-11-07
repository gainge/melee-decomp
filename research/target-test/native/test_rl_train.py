#!/usr/bin/env python3
"""The target navigator's trainer end to end on the engine, through its
command line: a stage-suite folder is built the way `stage_suite.py build`
builds one (the oracle search as a subprocess on an easy generated stage, its
labels beside it), a few PPO iterations under ActionsV2 train and evaluate on
it and export a numpy policy, and a run under ActionsV3 warm-started from that
checkpoint widens the heads, logs its provenance and action schema, evaluates
with the wide action set (the path that decodes v3 decisions in the held-out
rollouts), follows the stage's best known route (`--routes best`), saves the
v3 schema and exports a policy the search's loader accepts as a v3 target
navigator. Skips without torch, numpy or the qualified Fox case."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import tempfile
from types import SimpleNamespace

from test_learn import ensure_calibration, origin_fox


def suite_folder(executable, origin, root, seed):
    """One easy stage with a completing oracle run, laid out as
    `stage_suite.py build` lays out a dataset stage."""
    import stage_suite as SS
    import virtual_stage as V
    folder = root / str(seed)
    folder.mkdir(parents=True)
    geometry = V.generate(random.Random(seed), V.EASY, name=f'rl-train-easy-{seed}')
    stage_path = folder / 'stage.json'
    stage_path.write_text(json.dumps(geometry.to_json(), indent=1) + '\n')
    args = SimpleNamespace(build_dir=executable.parent, workers=2, minutes=3, max_program_ticks=1_500_000,
                           search_flag=[])
    result = SS.oracle(stage_path, origin, folder, 5, args)
    assert result.get('completed'), f'the oracle did not complete the easy stage: {result}'
    (folder / 'labels.json').write_text(json.dumps({
        'seed': seed, 'params': 'easy', 'stage_sha256': hashlib.sha256(stage_path.read_bytes()).hexdigest(),
        'features': SS.features(geometry), 'oracle': [result], 'solvable': 'yes', 'difficulty': result['cost'],
        'oracle_errors': 0, 'best_known': SS.best_known(folder)}, indent=1) + '\n')
    return result


def narrow_routes(run):
    import torch
    return torch.load(run / 'policy.pt', map_location='cpu', weights_only=False)['routes']


def rows_of(run):
    return [json.loads(line) for line in (run / 'log.jsonl').read_text().splitlines()]


def run(executable, asset_root, origin, tmp):
    import torch
    import rl_env as E
    import rl_policy as P
    import rl_train as T
    from ledger import split_sha256
    stages = tmp / 'stages'
    oracle = suite_folder(executable, origin, stages, 9)
    common = ['--train', str(stages), '--eval', str(stages), '--build-dir', str(executable.parent),
              '--asset-root', str(asset_root), '--origin', origin.id, '--envs', '4', '--pool', '1', '--steps', '8',
              '--eval-every', '1', '--eval-stages', '1', '--eval-episodes', '2', '--minibatch', '32', '--epochs', '1',
              '--horizon', '120']
    v2 = tmp / 'run-v2'
    T.main(common + ['--output', str(v2), '--iterations', '2', '--hidden', '32', '32', '--seed', '1'])
    rows = rows_of(v2)
    assert rows[0] == {'iteration': -1, 'warm_start': None, 'actions': E.ACTION_SCHEMA}, rows[0]
    assert len(rows) == 3 and all('eval' in r and 0 <= r['eval']['success'] <= 1 for r in rows[1:]), rows[1:]
    exported = json.loads((v2 / 'policy.json').read_text())
    assert exported['sizes'] == list(E.SPACES['v2'].sizes) and exported['task_kind'] == 'target', exported['sizes']

    v3 = tmp / 'run-v3'
    T.main(common + ['--output', str(v3), '--iterations', '1', '--actions', 'v3', '--warm-start', str(v2 / 'policy.pt'),
                     '--seed', '2', '--routes', 'best'])
    rows = rows_of(v3)
    assert rows[0]['actions'] == E.ACTION_SCHEMA_V3, rows[0]
    assert rows[0]['warm_start']['widened'] == {'from': E.ACTION_SCHEMA, 'to': E.ACTION_SCHEMA_V3,
                                                'penalty': T.WIDEN_PENALTY}, rows[0]
    assert rows[0]['warm_start']['sha256'] == hashlib.sha256((v2 / 'policy.pt').read_bytes()).hexdigest(), rows[0]
    assert len(rows) == 2 and 'eval' in rows[1] and rows[1]['eval']['episodes'] == 2, rows[1]
    value = torch.load(v3 / 'policy.pt', map_location='cpu', weights_only=False)
    assert value['actions'] == E.ACTION_SCHEMA_V3 and value['sizes'] == list(E.SPACES['v3'].sizes), value['sizes']
    assert value['hidden'] == [32, 32] and value['warm_start'] == rows[0]['warm_start'], value['hidden']
    assert value['routes'] == 'best' and value['train_stages'] == 1 and narrow_routes(v2) == 'first'
    # The v2 trunk is the v3 trunk at its start; only the heads widened.
    narrow = torch.load(v2 / 'policy.pt', map_location='cpu', weights_only=False)
    assert narrow['state_dict']['trunk.0.weight'].shape == value['state_dict']['trunk.0.weight'].shape
    policy = P.NumpyPolicy(v3 / 'policy.json', split_sha256(), 'target')
    assert policy.space is E.SPACES['v3'], policy.space.schema
    try:
        P.NumpyPolicy(v3 / 'policy.json', split_sha256(), 'meso')
        raise AssertionError('a target navigator loaded as a meso skill')
    except ValueError as error:
        assert 'target policy' in str(error), error
    return {'oracle_cost': oracle['cost'], 'v2_eval': [r['eval']['success'] for r in rows_of(v2)[1:]],
            'v3_eval': rows[1]['eval']['success'], 'v3_sizes': value['sizes']}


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
    with tempfile.TemporaryDirectory() as tmp:
        report = run(executable, asset_root, origin, Path(tmp))
    report['passed'] = True
    if args.report:
        args.report.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
