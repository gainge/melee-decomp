#!/usr/bin/env python3
"""Learned navigation on the engine: the data, the critic hook and the
episodes.

On a generated easy stage hosted by Fox's course: a logged search's archive
tree (Search.dump_tree) rebuilds every sampled cell's pads from its chain of
segments, and those pads replay to the cell's logged state; a search with a
learned critic (a fixed random checkpoint) is reproducible for its seed and
prices cells through the critic, and so is a search with a fixed random
policy, whose rollouts it replays as proposals and counts as program ticks,
and so is a search with a fixed random meso skill played toward the macro
planner's next landings, whose proposals the branch log tags with their
zone, while a checkpoint of the wrong task kind or action set is refused;
ActionsV2 continues a held jump and releases
any other held button for one tick before pressing it again; fixed-seed
episodes (rl_env.EnvBatch) step identically twice, and an episode's route
replays cold to the length it ran. Skips without qualified cases or numpy."""
import argparse
import gzip
import json
from pathlib import Path
import random
import tempfile

import route as R
import virtual_stage as V
from search import Search


def origin_fox():
    return next((R.Origin(p) for p in R.origin_cases() if p.is_file() and
                 json.loads(p.read_text())['id'] == 'fox-fox11-18'), None)


def ensure_calibration(executable, asset_root, origin):
    """The critic and the episodes read attributes measured on the real course."""
    import sim as S
    with R.RouteSession(executable, asset_root, origin) as session, S.World(session, calibrate=False) as world:
        if not S.Attributes.path(world).is_file():
            S.Attributes.load_or_calibrate(world)


def tree_replays(executable, asset_root, origin, geometry, folder, rounds):
    log = folder / 'branches.jsonl.gz'
    with V.open_session(executable, asset_root, origin, geometry) as session, \
            Search(session, 2, 5, branches=16, branch_log=str(log)) as search:
        for _ in range(rounds):
            search.round()
        search.dump_tree(folder / 'tree.json.gz')
        search.dump_starts(folder / 'starts.json.gz')
        with gzip.open(folder / 'tree.json.gz', 'rt') as source:
            tree = json.load(source)
        cells = {c['id']: c for c in tree['cells']}
        assert all(c['parent'] is None or c['parent'] in cells for c in cells.values()), 'tree has orphans'

        def pads(cell):
            out = []
            while cell is not None:
                segment = cell['segment']
                out[:0] = [R.Pad.from_hex(segment[i:i + 16]) for i in range(0, len(segment), 16)]
                cell = cells.get(cell['parent'])
            return out
        sample = random.Random(0).sample(sorted(cells), min(20, len(cells)))
        for key in sample:
            cell = cells[key]
            with search.root.keep(pads(cell)) as replayed:
                state = replayed.state
                assert state['tick'] == cell['tick'] and state['position'] == cell['state']['position'] and \
                    state['velocity'] == cell['state']['velocity'] and state['broken_targets'] == cell['mask'], key
    # The log is complete once the search closes it.
    rows = 0
    with gzip.open(log, 'rt') as source:
        for line in source:
            row = json.loads(line)
            assert row['cell'] is not None and ('parent' in row)
            assert 'prior' in row and 'input_disabled' in row and 'jumpsquat' in row
            rows += 1
    assert rows > 0, 'the branch log is empty'
    return {'cells': len(cells), 'replayed': len(sample), 'rows': rows}


def random_critic(path, seed=0):
    """A fixed random pick critic in the checkpoint format (rl_model.save)."""
    import features as X
    import rl_model as M
    from ledger import split_sha256
    rng = random.Random(seed)
    n = len(X.CRITIC_NAMES)
    layers = [{'weight': [[rng.gauss(0, 0.2) for _ in range(n)] for _ in range(16)], 'bias': [0.0] * 16},
              {'weight': [[rng.gauss(0, 0.2) for _ in range(16)]], 'bias': [0.0]}]
    Path(path).write_text(json.dumps({'schema': M.SCHEMA, 'features': X.CRITIC_SCHEMA, 'names': list(X.CRITIC_NAMES),
                                      'mean': [0.0] * n, 'std': [1.0] * n, 'layers': layers, 'activation': 'silu',
                                      'kind': 'pick', 'output': 'advantage', 'split_sha256': split_sha256()}))


def critic_reproducible(executable, asset_root, origin, geometry, checkpoint, rounds):
    reports = []
    for _ in range(2):
        with V.open_session(executable, asset_root, origin, geometry) as session, \
                Search(session, 2, 9, branches=16, critic=checkpoint, critic_share=0.5) as search:
            for _ in range(rounds):
                search.round()
            report = search.report()
        reports.append({k: report[k] for k in ('branches', 'program_ticks', 'cells', 'levels', 'critic_calls',
                                                'critic_rows')})
    assert reports[0] == reports[1], reports
    assert reports[0]['critic_rows'] > 0, 'the critic priced nothing'
    return reports[0]


def random_policy(path, seed=0, actions=None, task_kind=None):
    """A fixed random navigator in the exported format (rl_policy.export):
    ActionsV2 unless `actions` names another schema, and without a task kind
    (an export from before they were recorded) unless one is given."""
    import rl_env as E
    import rl_policy as P
    import sim as S
    from ledger import split_sha256
    rng = random.Random(seed)
    n, width = len(S.OBSERVATION_NAMES), 16
    layer = lambda rows, cols: {'weight': [[rng.gauss(0, 0.2) for _ in range(cols)] for _ in range(rows)],
                                'bias': [0.0] * rows}
    try:
        sizes = list(E.space(actions or E.ACTION_SCHEMA).sizes)
    except ValueError:
        sizes = [len(E.PRESSES), len(E.STICKS), len(E.WAITS)]
    Path(path).write_text(json.dumps({
        'schema': P.SCHEMA, 'observation': P.OBSERVATION_SCHEMA, 'observation_names': list(S.OBSERVATION_NAMES),
        'actions': actions or E.ACTION_SCHEMA, 'sizes': sizes, 'activation': 'tanh', 'trunk': [layer(width, n)],
        'heads': [layer(k, width) for k in sizes], 'value': layer(1, width), 'split_sha256': split_sha256(),
        'origin': None, 'executable_sha256': None, 'train': [], 'source_sha256': f'random-{task_kind or "target"}',
        'decisions': 0, 'last_eval': None, **({'task_kind': task_kind} if task_kind else {})}))


def policy_reproducible(executable, asset_root, origin, geometry, checkpoint, rounds):
    reports = []
    for _ in range(2):
        with V.open_session(executable, asset_root, origin, geometry) as session, \
                Search(session, 2, 9, branches=16, policy=checkpoint, policy_share=0.5, policy_limit=60) as search:
            for _ in range(rounds):
                search.round()
            report = search.report()
        reports.append({k: report[k] for k in ('branches', 'program_ticks', 'cells', 'levels', 'policy_rollouts',
                                                'policy_decisions', 'policy_ticks', 'policy_stops')})
    assert reports[0] == reports[1], reports
    assert reports[0]['policy_rollouts'] > 0 and reports[0]['policy_ticks'] > 0, 'the policy proposed nothing'
    assert reports[0]['program_ticks'] >= reports[0]['policy_ticks'], 'rollout ticks are not counted'
    return reports[0]


def refused(make):
    try:
        make()
    except ValueError as error:
        return str(error)
    raise AssertionError('a mismatched checkpoint was accepted')


def meso_reproducible(executable, asset_root, origin, folder, rounds):
    """A search with a random meso skill twice from one seed; its proposals
    are counted and tagged, and mismatched checkpoints are refused. The stage
    is a static one whose plan from the spawn crosses to another landing
    first (the easy stage's plan only strikes and chains)."""
    import rl_env as E
    import rl_policy as P
    geometry = V.generate(random.Random(12), V.STATIC, name='learn-static-12')
    meso = folder / 'meso.json'
    random_policy(meso, 1, E.ACTION_SCHEMA_V3, 'meso')
    reports, tagged = [], []
    for run in range(2):
        log = folder / f'meso-{run}.branches.jsonl.gz'
        with V.open_session(executable, asset_root, origin, geometry) as session, \
                Search(session, 2, 9, branches=8, meso_policy=meso, meso_share=0.5, meso_limit=60,
                       branch_log=str(log)) as search:
            for _ in range(rounds):
                search.round()
            report = search.report()
            if run == 0:
                target = folder / 'target.json'
                random_policy(target, 2, task_kind='target')
                random_policy(folder / 'v9.json', 3, 'btt.actions.v9', 'meso')
                messages = [refused(lambda: P.MesoProposer(search, target, search.meso.planner)),
                            refused(lambda: P.MesoProposer(search, folder / 'v9.json', search.meso.planner)),
                            refused(lambda: P.Proposer(search, meso))]
        reports.append({k: report[k] for k in report if k.startswith('meso_') or
                        k in ('branches', 'program_ticks', 'cells', 'levels', 'branch_rows')})
        with gzip.open(log, 'rt') as source:
            rows = [json.loads(line) for line in source]
        # Cell ids count across the process, so a row is known by its cell's state.
        tagged.append([(r['tick'], r['position'], r['meso']['zone'], r['stop'], r['pads']) for r in rows if 'meso' in r])
    assert reports[0] == reports[1], reports
    assert tagged[0] == tagged[1], 'meso proposals differ between runs'
    first = reports[0]
    assert first['meso_rollouts'] > 0 and first['meso_ticks'] > 0, f'the meso skill proposed nothing: {first}'
    assert first['program_ticks'] >= first['meso_ticks'], 'rollout ticks are not counted'
    assert first['meso_goals'] >= 1 and tagged[0], 'no logged proposal is tagged meso'
    assert all(zone is not None and pads <= 60 for _, _, zone, _, pads in tagged[0])
    # The tagged rows are the rollouts themselves, not macros beside them. A
    # rollout that dies runs out its last decision's wait (at most 18 ticks),
    # which its replay, stopping at the terminal tick, does not.
    logged = sum(pads for *_, pads in tagged[0])
    deaths = sum(stop == 'terminal' for _, _, _, stop, _ in tagged[0])
    assert first['meso_stops'] or logged <= first['meso_ticks'] <= logged + 18 * deaths, \
        f"meso tags do not mark the rollouts ({logged} logged, {first['meso_ticks']} rolled out)"
    assert first['meso_checkpoint'] == 'random-meso'
    return {**first, 'tagged_rows': len(tagged[0]), 'refused': messages}


def actions_v2(origin):
    import rl_env as E
    import sim as S
    actions = E.ActionsV2(origin)
    press = {p: i for i, p in enumerate(E.PRESSES)}
    neutral = E.STICKS.index('neutral')
    held_x = actions.pads(press['jump-hold'], neutral, E.WAITS.index(2))[-1]
    assert S.pressed(held_x, 'X')
    more = actions.pads(press['jump-hold'], neutral, E.WAITS.index(6), held_x)
    assert len(more) == 6 and all(S.pressed(p, 'X') for p in more), 'a held jump continues'
    tap = actions.pads(press['jump-tap'], neutral, E.WAITS.index(3), held_x)
    assert not S.pressed(tap[0], 'X') and S.pressed(tap[1], 'X') and not S.pressed(tap[2], 'X'), 'a tap releases first'
    held_a = actions.pads(press['attack'], neutral, E.WAITS.index(1))[0]
    again = actions.pads(press['attack'], neutral, E.WAITS.index(1), held_a)
    assert len(again) == 1 and not S.pressed(again[0], 'A'), 'a one-tick press of a held button only releases it'
    return {'checked': 4}


def episodes(executable, asset_root, origin, geometry, folder):
    import rl_env as E
    import sim as S
    world = E.StageWorld(executable, asset_root, origin, geometry, folder)
    traces, verified = [], 0
    try:
        for _ in range(2):
            rng = random.Random(3)
            env = E.EnvBatch([world], 4, E.backward_sampler([world], horizon=60, share_archive=1.0), seed=11)
            trace = []
            for _ in range(12):
                acts = [(rng.randrange(len(E.PRESSES)), rng.randrange(len(E.STICKS)), rng.randrange(len(E.WAITS)))
                        for _ in env.episodes]
                for _, reward, done, truncated, info in env.step(acts):
                    trace.append((round(reward, 9), done, truncated, info.get('dt'), info.get('ticks')))
            sim = env.episodes[0].sim
            if not sim.done:
                world.world.verify(sim)
                verified += 1
            traces.append(trace)
            env.close()
    finally:
        world.close()
    assert traces[0] == traces[1], 'fixed-seed episodes differ'
    return {'decisions': len(traces[0]), 'verified': verified}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--report', type=Path)
    parser.add_argument('--rounds', type=int, default=6)
    args = parser.parse_args()
    executable, asset_root = args.executable.resolve(), args.asset_root.resolve()
    origin = origin_fox()
    try:
        import numpy  # noqa: F401
    except ImportError:
        numpy = None
    if origin is None or numpy is None:
        print('skip: qualified Fox case or numpy missing')
        return 0
    ensure_calibration(executable, asset_root, origin)
    geometry = V.generate(random.Random(7), V.EASY, name='learn-easy-7')
    report = {}
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        report['tree'] = tree_replays(executable, asset_root, origin, geometry, tmp, args.rounds)
        random_critic(tmp / 'critic.json')
        report['critic'] = critic_reproducible(executable, asset_root, origin, geometry, tmp / 'critic.json', args.rounds)
        random_policy(tmp / 'policy.json')
        report['policy'] = policy_reproducible(executable, asset_root, origin, geometry, tmp / 'policy.json', args.rounds)
        report['meso'] = meso_reproducible(executable, asset_root, origin, tmp, args.rounds)
        report['actions'] = actions_v2(origin)
        report['episodes'] = episodes(executable, asset_root, origin, geometry, tmp)
    report['passed'] = True
    if args.report:
        args.report.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
