#!/usr/bin/env python3
"""PPO for the meso skill: from standing on one landing to standing on another,
in as few ticks as possible (rl_meso.py's tasks).

The route search fails most often because it never commits to the climb from
one landing to the next, so this trains that unit on its own. It reuses
rl_train's actor-critic, rollouts, semi-Markov GAE, update and checkpoint, and
rl_env's episodes and reward; what is meso-specific lives here:

- **Task pools.** Training stages are generated from the declared training
  seed range (offset so no other dataset's seeds collide), cycling generator
  presets seed by seed, plus optional v2 jitters of declared jitter sources.
  Evaluation stages come from held-out generator and jitter seeds outside
  suite V, plus optional held-out stage-suite folders whose oracle runs give
  `Task.oracle_ticks`. `rl_meso.tasks_for` costs about half a second per start
  landing (the reachability fill), so task lists are cached on disk per stage
  key and per fingerprint of the code that derives them, and built in
  parallel.
- **Live start worlds.** A start world (a stage with its spawn moved onto one
  landing) takes about a second to open, so training keeps a live set,
  restricts the curriculum to its tasks and replaces a few of them every few
  iterations (`Rotation`), as rl_train rotates its stage worlds.
- **Warm start.** Training begins from a target-goal checkpoint (ppo-pilot-02
  by default): the observation and action schemas are shared, and a zone goal
  fills the same goal features. `--actions v3` trains in rl_env.ActionsV3
  and widens a v2 checkpoint (rl_train.widen_state): kept rows are copied, and each
  new row starts from the v2 row nearest it, its bias lowered so the new
  rows sharing one v2 row together take exp(-penalty) of that row's weight;
  the probabilities among v2 actions are unchanged. An optional value warm-up fits only the value
  head on meso returns before the policy moves, for when the critic's scale
  from target goals misleads the first advantages.
- **Demonstration prior.** `--demos` adds a weighted cross-entropy on
  demonstration actions (meso_demos.py shards) whose coefficient decays
  linearly to zero, so it only bootstraps: the objective stays ticks, and
  real routes climb faster than any demonstration with wall jumps, airdodges
  and wavelands.
- **Evaluation.** The greedy policy, the policy sampled at temperature 1 (a
  few seeded episodes per task; the search's proposer plays it so),
  `ClimbScript` and seeded random play on the same held-out tasks, per rise
  band: success, median ticks, the paired comparison of the greedy policy
  with the script (an unsolved task is worse than any solved one) and, where
  an oracle run labels the pair, the ratio to its ticks. The oracle started
  wherever its search stood on the landing, not at the moved spawn, so that
  ratio is a reference, not a bound. The baselines never change, so they run
  once per training run.

Checkpoints are rl_train's (`btt.policy.v1`, the same schemas and split hash)
with `task_kind: 'meso'`, and each save is also exported for numpy inference
(rl_policy.py). Episodes on virtual stages are training data, never evidence.

    rl_meso_train.py tasks                  build the task caches and print the pools
    rl_meso_train.py train --output RUN     train (see --help for the pools and schedule)
    rl_meso_train.py evaluate --policy RUN/policy.pt
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
import hashlib
import inspect
import json
from pathlib import Path
import random
import statistics
import time
from types import SimpleNamespace

import landings as LZ
import ledger as L
import reachability as RE
import rl_env as E
import rl_meso as M
import rl_train as T
from rl_train import WIDEN_PENALTY, checkpoint_space, shown, warm_start, widen_state
import sim as S
import stage_suite as SS
import virtual_stage as V
from dtm_intake import ROOT, require

TASKS = ROOT / 'research/target-test/local/search/meso/tasks'
TASKS_SCHEMA = 'btt.meso-tasks.v1'
EVAL_SCHEMA = 'btt.meso-eval.v1'
PRESETS = ('pieces', 'pieces-static', 'voids', 'default', 'static', 'easy')
TRAIN_OFFSET = 700_000            # into the training range: clear of every earlier dataset's seeds
EVAL_FIRST = 900_800              # held-out generator seeds past suite V's
EVAL_JITTER_FIRST = 910_800       # held-out jitter seeds
BENCH_V = Path(__file__).resolve().parent / 'puzzles/bench-V-v1.json'
WARM_START = ROOT / 'research/target-test/local/search/learn/ppo-pilot-02/policy.pt'
DEMO_SOURCES = {0: 'oracle', 1: 'script'}
DEMO_PROBE = 65_536               # demonstration rows the per-iteration NLL is measured on


# Stages ------------------------------------------------------------------

def suite_v_seeds():
    """Stage seeds suite V uses: never trained on, and kept out of meso
    evaluation so V stays an independent discriminator."""
    value = json.loads(BENCH_V.read_text())
    return {int(item['name'].rsplit('-', 1)[1]) for item in value['items']}


def generated(split, first, count, presets):
    """[(name, geometry, None)] for `count` generator seeds from `first`, the
    preset cycling seed by seed (each seed one stage: a static preset and its
    moving twin draw the same layout from one seed)."""
    low, high = SS.split_range(split)
    require(low <= first and first + count - 1 <= high,
            f'seeds {first}..{first + count - 1} leave the {split} generator range {low}..{high}')
    if split == 'held_out':
        clash = suite_v_seeds() & set(range(first, first + count))
        require(not clash, f'seeds {sorted(clash)[:5]} are suite V stages')
    out = []
    for i in range(count):
        seed, preset = first + i, presets[i % len(presets)]
        try:
            geometry = SS.make_stage(SimpleNamespace(course=None, params=preset), seed, SS.PARAMS[preset])
        except ValueError:
            continue
        out.append((f'{preset}-{seed}', geometry, None))
    return out


def jittered(split, courses, first, count, asset_root):
    """[(name, geometry, None)]: `count` v2 jitters per declared jitter source,
    seeds from `first` in the split's jitter range."""
    low, high = SS.split_range(split, jitter=True)
    require(not courses or (low <= first and first + count - 1 <= high),
            f'jitter seeds {first}..{first + count - 1} leave the {split} jitter range {low}..{high}')
    out = []
    for course in courses:
        SS.jitter_source(course)
        try:
            source = SimpleNamespace(course=course, source=V.from_course(asset_root, course),
                                     frame=V.course_frame(asset_root, course), jitter='v2',
                                     params=f'jitter-{course}')
        except Exception as error:      # a source the converter cannot represent contributes nothing
            print(json.dumps({'jitter_source_skipped': course, 'error': str(error)[:160]}), flush=True)
            continue
        for seed in range(first, first + count):
            try:
                out.append((f'jitter-{course}-{seed}', SS.make_stage(source, seed, None), None))
            except ValueError:
                continue
    return out


def suite_stages(folders, split):
    """[(name, geometry, oracle moves)] from stage-suite folders of the split
    with their oracle runs' moves (landings.stage_report); suite V's seeds are
    skipped."""
    skip = suite_v_seeds()
    out = []
    for folder in folders:
        folder = Path(folder)
        settings = json.loads((folder / 'suite.json').read_text())
        require(settings['split'] == split, f'{folder} is a {settings["split"]} suite, not {split}')
        for labels in sorted(folder.glob('*/labels.json'), key=lambda p: int(p.parent.name)):
            seed = int(labels.parent.name)
            if seed in skip or 'generator_failure' in json.loads(labels.read_text()):
                continue
            geometry = V.Geometry.from_json(json.loads((labels.parent / 'stage.json').read_text()))
            report = LZ.stage_report(labels.parent)
            moves = {(m['from'], m['to']): m['ticks'] for m in report['moves'] if m['from'] is not None}
            out.append((f'{folder.name}/{seed}', geometry, moves))
    return out


# Task caches -------------------------------------------------------------

def fingerprint():
    """The code tasks_for's answer depends on: a change re-derives every cache."""
    parts = [Path(LZ.__file__).read_bytes(), Path(RE.__file__).read_bytes()]
    parts += [inspect.getsource(f).encode() for f in (M.spawn_on, M.zones_reached, M.tasks_for)]
    parts.append(json.dumps([M.SPAWN_LIFT, M.SPAWN_HEADROOM, M.MIN_START_WIDTH, list(map(list, M.BANDS))]).encode())
    return hashlib.sha256(b'\0'.join(parts)).hexdigest()[:12]


def _derive(job):
    key, geometry_json = job
    geometry = V.Geometry.from_json(geometry_json)
    try:
        return key, [asdict(t) for t in M.tasks_for(key, geometry)], None
    except Exception as error:
        return key, [], f'{type(error).__name__}: {error}'[:200]


def tasks_of(stage_list, stages, workers=8, cache=TASKS):
    """Every task of the stages (added to `stages`), cached on disk per stage
    key; missing caches are derived in parallel. Oracle moves, where a stage
    has them, label their pairs' ticks."""
    cache = Path(cache)
    cache.mkdir(parents=True, exist_ok=True)
    stamp = fingerprint()
    found, missing, names, unique = {}, [], {}, []
    for name, geometry, moves in stage_list:
        key = stages.add(geometry)
        if key in names:            # the same stage twice would double its tasks' share
            continue
        names[key] = name
        unique.append((key, moves))
        path = cache / f'{key}-{stamp}.json'
        if path.is_file():
            found[key] = json.loads(path.read_text())['tasks']
        else:
            missing.append((key, geometry.to_json()))
    if missing:
        with ProcessPoolExecutor(max(1, min(workers, len(missing)))) as pool:
            for key, rows, error in pool.map(_derive, missing):
                found[key] = rows
                (cache / f'{key}-{stamp}.json').write_text(json.dumps(
                    {'schema': TASKS_SCHEMA, 'stage': key, 'name': names[key], 'fingerprint': stamp,
                     'error': error, 'tasks': rows}) + '\n')
    out = []
    for key, moves in unique:
        for row in found[key]:
            task = M.Task(**dict(row, spawn=tuple(row['spawn'])))
            if moves:
                task = replace(task, oracle_ticks=moves.get((task.start, task.goal)))
            out.append(task)
    return out


def select(tasks, per_band, seed):
    """Up to `per_band` tasks per rise band, round-robin across stages so no
    stage dominates a band; within a stage a start world already chosen is
    preferred, since each start world costs a second to open per evaluation.
    A fixed seed declares the set."""
    rng = random.Random(seed)
    out, starts = [], set()
    for band in sorted({t.band for t in tasks}):
        by_stage = {}
        for task in tasks:
            if task.band == band:
                by_stage.setdefault(task.stage, []).append(task)
        queues = [rng.sample(by_stage[k], len(by_stage[k])) for k in sorted(by_stage)]
        rng.shuffle(queues)
        picked = []
        while len(picked) < per_band and any(queues):
            for queue in queues:
                if queue and len(picked) < per_band:
                    known = [i for i, t in enumerate(queue) if (t.stage, t.spawn) in starts]
                    task = queue.pop(known[-1] if known else -1)
                    starts.add((task.stage, task.spawn))
                    picked.append(task)
        out += picked
    return out


def bands_summary(tasks):
    out = {}
    for task in tasks:
        label = band_label(task.band)
        out[label] = out.get(label, 0) + 1
    return {'tasks': len(tasks), 'stages': len({t.stage for t in tasks}),
            'start_worlds': len({(t.stage, t.spawn) for t in tasks}),
            'with_oracle': sum(t.oracle_ticks is not None for t in tasks), 'bands': out}


def band_label(band):
    low, high = M.BANDS[band]
    return f'{low:g}..{high:g}'


# Training ----------------------------------------------------------------

def open_starts(stages, tasks, threads):
    """Open the start worlds of `tasks`; returns {(stage, spawn): reason} for
    starts that cannot serve: a fighter that never stands after its entry
    (about one start in twenty), or one standing off the start landing."""
    bad = stages.open_many(tasks, threads)
    for task in {(t.stage, t.spawn): t for t in tasks}.values():
        key = (task.stage, task.spawn)
        world = stages.worlds.get(key)
        if key in bad or world is None:
            continue
        x, y = world.start(world.ready).state['position']
        zone = LZ.zone_at(list(stages.zones[task.stage].values()), x, y)
        if zone != task.start:
            bad[key] = f'stands on zone {zone}, not {task.start}'
            stages.drop(key)
    return bad


class Rotation:
    """The live start worlds the curriculum samples from; `rotate` replaces
    the oldest few with fresh ones and moves their episodes off them. Starts
    that cannot serve leave the rotation for good."""

    def __init__(self, stages, curriculum, live, rng, threads=4):
        self.stages, self.curriculum, self.rng, self.threads = stages, curriculum, rng, threads
        self.groups = {}
        for task in curriculum.tasks:
            self.groups.setdefault((task.stage, task.spawn), []).append(task)
        self.order = sorted(self.groups)
        self.opened, self.bad = 0, {}
        self.live = self._fill(rng.sample(self.order, len(self.order)), live)
        require(self.live, 'no start world could open')
        curriculum.restrict(set(self.live))

    def _fill(self, candidates, count):
        """Up to `count` openable starts from the candidates, in order."""
        out = []
        while candidates and len(out) < count:
            batch, candidates = candidates[:count - len(out)], candidates[count - len(out):]
            bad = open_starts(self.stages, [self.groups[k][0] for k in batch], self.threads)
            self.opened += len(batch)
            self.bad.update({f'{k[0]}:{k[1]}': v for k, v in bad.items()})
            for key in bad:
                self.order.remove(key)
            out += [k for k in batch if k not in bad]
        return out

    def rotate(self, count, env):
        live = set(self.live)
        fresh = [k for k in self.order if k not in live]
        new = self._fill(self.rng.sample(fresh, len(fresh)), min(count, len(fresh)))
        if not new:
            return 0
        old = self.live[:len(new)]
        self.live = self.live[len(new):] + new
        self.curriculum.restrict(set(self.live))
        old = set(old)
        for i, episode in enumerate(env.episodes):
            if episode.world.key in old:
                env.reset(i)
        for key in old:
            self.stages.drop(key)
        env.actions = {}            # keyed by world identity; closed worlds' ids may be reused
        return len(new)


class Demos:
    """Demonstration rows from meso_demos.py shards: `obs [N, D]` float32,
    `actions [N, 3]` (press, stick, wait indices), `dt [N]`, `weight [N]` and
    `source [N]` (0 oracle, 1 script). A folder is read through its
    manifest.json (its shard list, and its schema fields, which must match
    the trainer's action space or one it extends); a file is read alone."""

    def __init__(self, paths, device, source_weight=None, space=E.SPACES['v2']):
        import numpy as np
        import torch
        files = []
        for path in map(Path, paths):
            manifest = path / 'manifest.json'
            if path.is_dir() and manifest.is_file():
                value = json.loads(manifest.read_text())
                check_manifest(value, manifest, space)
                listed = [s['path'] if isinstance(s, dict) else s for s in value.get('shards', [])]
                files += [path / name for name in listed] if listed else sorted(path.glob('*.npz'))
            elif path.is_dir():
                files += sorted(path.glob('*.npz'))
            else:
                files.append(path)
        require(files, f'no demonstration shards in {paths}')
        parts = {k: [] for k in ('obs', 'actions', 'weight', 'source')}
        sizes = space.sizes
        for path in files:
            with np.load(path) as shard:
                obs = shard['obs'].astype(np.float32)
                actions = shard['actions'].astype(np.int64)
                require(obs.ndim == 2 and obs.shape[1] == len(S.OBSERVATION_NAMES),
                        f'{path}: observations of width {obs.shape[1:]} (want {len(S.OBSERVATION_NAMES)})')
                require(actions.shape == (len(obs), 3), f'{path}: actions of shape {actions.shape}')
                require(((actions >= 0) & (actions < np.array(sizes))).all(), f'{path}: action index out of range')
                parts['obs'].append(obs)
                parts['actions'].append(actions)
                parts['weight'].append(shard['weight'].astype(np.float32))
                parts['source'].append(shard['source'].astype(np.int64))
        weight = np.concatenate(parts['weight'])
        source = np.concatenate(parts['source'])
        for code, factor in (source_weight or {}).items():
            weight = np.where(source == code, weight * factor, weight)
        keep = weight > 0
        require(keep.any(), 'every demonstration row has zero weight')
        self.rows = int(keep.sum())
        self.counts = {DEMO_SOURCES.get(int(c), str(int(c))): int(((source == c) & keep).sum())
                       for c in np.unique(source)}
        self.files = [str(f) for f in files]
        tensor = lambda a, dtype: torch.tensor(a[keep], dtype=dtype, device=device)
        self.obs = tensor(np.concatenate(parts['obs']), torch.float32)
        self.actions = tensor(np.concatenate(parts['actions']), torch.long)
        self.weight = tensor(weight, torch.float32)
        generator = torch.Generator().manual_seed(0)
        self.probe = torch.randperm(self.rows, generator=generator)[:DEMO_PROBE].to(device)

    def nll(self, model, idx):
        """Weighted negative log-likelihood of the demonstrated (press, stick,
        wait) under the policy's factorized heads."""
        import torch.nn.functional as F
        logits, _ = model(self.obs[idx])
        loss = sum(F.cross_entropy(l, self.actions[idx, k], reduction='none') for k, l in enumerate(logits))
        w = self.weight[idx]
        return (w * loss).sum() / w.sum()

    def loss(self, model, batch):
        import torch
        idx = torch.randint(self.rows, (min(batch, self.rows),), device=self.obs.device)
        return self.nll(model, idx)

    def probe_nll(self, model):
        import torch
        with torch.no_grad():
            return self.nll(model, self.probe).item()


def check_manifest(value, path, space=E.SPACES['v2']):
    """A demonstration set's declared schemas against the trainer's; fields
    may be flat or nested ({'schema', 'names'} and {'schema', 'presses',
    'sticks', 'waits'}), and absent ones are not checked. A set in an action
    space the trainer's extends (v2 demonstrations for a v3 trainer) is
    accepted, its indices being the same decisions."""
    observation, actions = value.get('observation'), value.get('actions')
    if not isinstance(observation, dict):
        observation = {'schema': observation, 'names': value.get('observation_names')}
    if not isinstance(actions, dict):
        actions = {'schema': actions}
    declared = space
    if actions.get('schema') not in (None, space.schema):
        try:
            declared = E.space(actions['schema'])
        except ValueError:
            declared = None
        require(declared is not None and E.extends(space, declared), f"{path}: its action schema differs from the trainer's")
    expect = [('observation schema', observation.get('schema'), T.OBSERVATION_SCHEMA),
              ('observation names', observation.get('names'), list(S.OBSERVATION_NAMES)),
              ('presses', actions.get('presses'), list(declared.presses)),
              ('sticks', actions.get('sticks'), list(declared.sticks)),
              ('waits', actions.get('waits'), list(declared.waits)),
              ('split', value.get('split_sha256'), L.split_sha256())]
    for name, found, want in expect:
        require(found is None or found == want, f"{path}: its {name} differs from the trainer's")


def demo_coefficient(args, iteration):
    """Linear decay to zero over --demo-decay iterations: a prior that never caps the policy."""
    if not args.demos or args.demo_decay <= 0:
        return 0.0
    return args.demo_coef * max(0.0, 1.0 - iteration / args.demo_decay)


def explained_variance(buffer, ret):
    pairs = [(buffer['value'][t][i], ret[t][i]) for t in range(len(ret)) for i in range(len(ret[0]))
             if not buffer['excluded'][t][i]]
    if len(pairs) < 2:
        return None
    returns = [r for _, r in pairs]
    spread = statistics.pvariance(returns)
    return None if spread == 0 else round(1 - statistics.pvariance([r - v for v, r in pairs]) / spread, 4)


def fit_value(model, buffer, ret, device, args):
    """Value-head-only regression on the iteration's returns: the trunk (and
    with it the policy) stays fixed."""
    import torch
    keep = [(t, i) for t in range(len(ret)) for i in range(len(ret[0])) if not buffer['excluded'][t][i]]
    obs = torch.tensor([buffer['obs'][t][i] for t, i in keep], dtype=torch.float32, device=device)
    returns = torch.tensor([ret[t][i] for t, i in keep], dtype=torch.float32, device=device)
    with torch.no_grad():
        features = model.trunk(obs)
    optim = torch.optim.Adam(model.value.parameters(), lr=args.lr, eps=1e-5)
    losses = []
    for _ in range(args.epochs):
        order = torch.randperm(len(keep), device=device)
        for start in range(0, len(keep), args.minibatch):
            idx = order[start:start + args.minibatch]
            loss = ((model.value(features[idx]).squeeze(-1) - returns[idx]) ** 2).mean()
            optim.zero_grad()
            loss.backward()
            optim.step()
            losses.append(loss.item())
    return sum(losses) / max(1, len(losses))


def action_space(args):
    return E.space(getattr(args, 'actions', None) or 'v2')


def build_model(args, device):
    provenance, hidden = None, list(args.hidden or ())
    state = None
    space = action_space(args)
    if args.warm_start and str(args.warm_start) != 'none':
        state, hidden, provenance = warm_start(args.warm_start, space, getattr(args, 'widen_penalty', WIDEN_PENALTY))
        args.hidden = hidden
    model = T.network(len(S.OBSERVATION_NAMES), space.sizes, tuple(hidden))
    if state is not None:
        model.load_state_dict(state)
    return model.to(device), provenance


def save(args, model, history, origin_id, exe_sha, extra):
    """policy.pt in rl_train's format plus its numpy export (policy.json); the
    action schema and sizes are the run's space's."""
    import rl_policy as P
    space = action_space(args)
    T.save(args.output / 'policy.pt', model, args, history, origin_id, exe_sha, task_kind='meso',
           **extra, actions=space.schema, sizes=list(space.sizes), action_space=space.describe())
    P.export(args.output / 'policy.pt', args.output / 'policy.json')


def train(args, tasks, stages, origin_id, eval_tasks=None, eval_stages=None, train_description=()):
    """PPO on meso tasks whose stages `stages` holds; evaluates the policy
    (and, once, the baselines) on `eval_tasks` (on `eval_stages`) every
    --eval-every iterations and at the end. Returns (model, history)."""
    import torch
    require(tasks, 'no training tasks')
    args.output.mkdir(parents=True, exist_ok=True)
    # Validation only re-checks the network's own outputs, at a measurable cost per sampled batch.
    torch.distributions.Distribution.set_default_validate_args(False)
    device = 'cuda' if torch.cuda.is_available() and not args.cpu else 'cpu'
    torch.manual_seed(args.seed)
    rng = random.Random(args.seed)
    model, provenance = build_model(args, device)
    space = action_space(args)
    optim = torch.optim.Adam(model.parameters(), lr=args.lr, eps=1e-5)
    demos = Demos(args.demos, device, {0: args.oracle_demo_weight, 1: args.script_demo_weight},
                  space) if args.demos else None
    curriculum = M.Curriculum(tasks)
    by_key = {t.key: t for t in tasks}
    rotation = Rotation(stages, curriculum, args.live, rng, args.open_threads)
    env = E.EnvBatch(list(stages.worlds.values()), args.envs, M.sampler(stages, curriculum, args.horizon),
                     seed=args.seed, actions=space.actions)
    exe_sha = next(iter(stages.worlds.values())).session.executable_sha256
    extra = {'train': list(train_description), 'warm_start': provenance, 'horizon': args.horizon,
             'tasks': bands_summary(tasks),
             'demos': {'files': demos.files, 'rows': demos.rows, 'sources': demos.counts} if demos else None}
    baselines = {}
    history, decisions, started = [], 0, time.perf_counter()
    log = (args.output / 'log.jsonl').open('w')
    initial = {'iteration': -1, 'tasks': bands_summary(tasks), 'warm_start': provenance,
               'demo_nll': demos.probe_nll(model) if demos else None}
    log.write(json.dumps(initial) + '\n')
    print(json.dumps(initial), flush=True)

    def record(row):
        nonlocal decisions
        decisions += args.steps * args.envs
        row['decisions'] = decisions
        history.append({k: v for k, v in row.items() if k not in ('bands',)})
        log.write(json.dumps(row) + '\n')
        log.flush()
        print(json.dumps({k: row[k] for k in ('phase', 'iteration', 'decisions', 'episodes', 'success', 'deaths',
                                              'median_ticks', 'decisions_per_second', 'explained_variance',
                                              'value_loss', 'demo_coef', 'demo_nll', 'entropy', 'kl') if k in row} |
                         ({'eval': row['eval']} if 'eval' in row else {})), flush=True)

    def outcomes(finished):
        for f in finished:
            curriculum.update(f['source'], f['reached'])
        bands = {}
        for f in finished:
            entry = bands.setdefault(band_label(by_key[f['source']].band), [0, 0])
            entry[0] += f['reached']
            entry[1] += 1
        won = sorted(f['ticks'] for f in finished if f['reached'])
        return {'episodes': len(finished),
                'success': round(sum(f['reached'] for f in finished) / len(finished), 4) if finished else None,
                'deaths': sum(f['terminal'] and not f['reached'] for f in finished),
                'median_ticks': won[len(won) // 2] if won else None,
                'bands': {k: round(w / n, 3) for k, (w, n) in sorted(bands.items())}}

    try:
        for iteration in range(args.value_warmup):
            t0 = time.perf_counter()
            buffer, last, finished = T.rollouts(env, model, device, args.steps)
            t1 = time.perf_counter()
            adv, ret = T.advantages(buffer, last, args.lam)
            row = {'phase': 'value-warmup', 'iteration': iteration, **outcomes(finished),
                   'explained_variance': explained_variance(buffer, ret),
                   'value_loss': fit_value(model, buffer, ret, device, args),
                   'rollout_seconds': round(t1 - t0, 2), 'decisions_per_second': round(args.steps * args.envs / (t1 - t0))}
            record(row)
        for iteration in range(args.iterations):
            opened = 0
            if iteration and iteration % args.rotate_every == 0:
                t = time.perf_counter()
                opened = rotation.rotate(args.rotate_count, env)
                rotate_seconds = time.perf_counter() - t
            t0 = time.perf_counter()
            buffer, last, finished = T.rollouts(env, model, device, args.steps)
            t1 = time.perf_counter()
            adv, ret = T.advantages(buffer, last, args.lam)
            coef = demo_coefficient(args, iteration)
            auxiliary = None
            if coef > 0:
                def auxiliary(m, coef=coef):
                    loss = demos.loss(m, args.minibatch)
                    return coef * loss, {'demo_loss': loss.item()}
            ev = explained_variance(buffer, ret)
            stats = T.update(model, optim, buffer, adv, ret, device, args, auxiliary)
            row = {'phase': 'ppo', 'iteration': iteration, **outcomes(finished), 'explained_variance': ev,
                   'demo_coef': round(coef, 6), 'demo_nll': demos.probe_nll(model) if demos else None,
                   'rollout_seconds': round(t1 - t0, 2), 'update_seconds': round(time.perf_counter() - t1, 2),
                   'decisions_per_second': round(args.steps * args.envs / (t1 - t0)),
                   'worlds_opened': opened, 'rotate_seconds': round(rotate_seconds, 2) if opened else 0.0,
                   'native_stops': len(env.native_stops), **stats}
            last_iteration = iteration + 1 == args.iterations
            if eval_tasks and ((iteration + 1) % args.eval_every == 0 or last_iteration):
                report = evaluate(model, device, eval_stages, eval_tasks, args, baselines,
                                  arms=('policy', 'script', 'random') if not baselines else ('policy',))
                report.update(checkpoint=shown(args.output / 'policy.pt'), iteration=iteration,
                              decisions=decisions + args.steps * args.envs)
                for name in (f'eval-{iteration + 1:05d}.json', 'eval.json'):
                    (args.output / name).write_text(json.dumps(report, indent=1) + '\n')
                row['eval'] = compact(report)
            record(row)
            if (iteration + 1) % args.eval_every == 0 or last_iteration:
                save(args, model, history, origin_id, exe_sha, extra | {'curriculum': curriculum.report()})
    finally:
        log.close()
        (args.output / 'native-stops.json').write_text(json.dumps(env.native_stops, indent=1) + '\n')
        (args.output / 'curriculum.json').write_text(json.dumps(
            {'report': curriculum.report(), 'stats': curriculum.stats, 'worlds_opened': rotation.opened,
             'start_failures': rotation.bad}) + '\n')
        env.close()
    print(json.dumps({'decisions': decisions, 'seconds': round(time.perf_counter() - started, 1),
                      'worlds_opened': rotation.opened}), flush=True)
    return model, history


# Evaluation --------------------------------------------------------------

def policy_episodes(model, device, stages, tasks, horizon, samples=0, seed=0, batch=48, actions=E.ActionsV2):
    """The policy's episodes per task, `batch` stepped together (each is a
    snapshot process): greedy (one per task) without `samples`, else
    `samples` per task drawn at temperature 1 (as the search's proposer plays
    it), each from its own seeded stream. {key: outcome} or {key: [outcome,
    ...]}, an outcome being {reached, ticks, decisions, native_stop}. An
    episode runs until it lands, dies or passes the horizon, as
    rl_meso.rollout runs the baselines. `actions` is the policy's action
    class (rl_env.ActionsV2 or ActionsV3)."""
    runs = [(task, k) for task in tasks for k in range(max(1, samples))]
    results = []
    for first in range(0, len(runs), batch):
        results += _play(model, device, stages, runs[first:first + batch], horizon, samples, seed, actions)
    out = {}
    for (task, _), result in zip(runs, results):
        if samples:
            out.setdefault(task.key, []).append(result)
        else:
            out[task.key] = result
    return out


def _play(model, device, stages, runs, horizon, samples, seed, action_class=E.ActionsV2):
    import torch
    sims, actions, results = [], {}, [None] * len(runs)
    streams = [random.Random(f'{seed}:{task.key}:{k}') for task, k in runs]
    try:
        for task, _ in runs:
            world = stages.world(task)
            sims.append((world, S.Sim(world.world, world.start(world.ready), stages.goal(task))))
            actions.setdefault(id(world), action_class(world.world.origin))
        active = [i for i, (_, sim) in enumerate(sims) if not sim.done]
        decisions = [0] * len(sims)
        while active:
            with torch.no_grad():
                obs = torch.tensor([sims[i][1].observe() for i in active], dtype=torch.float32, device=device)
                if samples:
                    probs = [torch.softmax(l, -1).cpu().tolist() for l in model(obs)[0]]
                    acts = [[pick(head[j], streams[i]) for head in probs] for j, i in enumerate(active)]
                else:
                    acts = model.act(obs, greedy=True)[0].cpu().tolist()
            sent = []
            for i, act in zip(active, acts):
                world, sim = sims[i]
                pads = actions[id(world)].pads(*act, sim.pads[-1] if sim.pads else None)
                sim.snap.send_step(pads, world.world.binary)
                sent.append((i, pads))
            still = []
            for i, pads in sent:
                _, sim = sims[i]
                decisions[i] += 1
                try:
                    state = sim.snap.receive_step()
                except Exception as failure:      # a native stop counts as a failure, kept apart
                    results[i] = {'reached': False, 'ticks': sim.tick - sim.episode_start,
                                  'decisions': decisions[i], 'native_stop': str(failure)[:200]}
                    continue
                sim._advance(state, pads)
                if not sim.done and sim.tick - sim.episode_start < horizon:
                    still.append(i)
            active = still
        for i, (_, sim) in enumerate(sims):
            if results[i] is None:
                results[i] = {'reached': sim.reached, 'ticks': sim.tick - sim.episode_start,
                              'decisions': decisions[i], 'native_stop': None}
    finally:
        for _, sim in sims:
            sim.close()
    return results


def pick(probabilities, rng):
    """An index drawn from a probability row with a Python stream (reproducible across devices)."""
    target, total = rng.random(), 0.0
    for k, p in enumerate(probabilities):
        total += p
        if target < total:
            return k
    return len(probabilities) - 1


def baseline(stages, task, name, seed, horizon):
    """One ClimbScript or seeded random episode on a task."""
    world = stages.world(task)
    policy = M.ClimbScript(world.world.attributes) if name == 'script' else M.RandomPolicy(
        random.Random(f'{seed}:{task.key}'))
    try:
        reached, ticks, pads = M.rollout(stages, task, policy, horizon)
        return {'reached': reached, 'ticks': ticks, 'decisions': None, 'native_stop': None}
    except Exception as failure:
        return {'reached': False, 'ticks': None, 'decisions': None, 'native_stop': str(failure)[:200]}


def evaluate(model, device, stages, tasks, args, baselines, arms=('policy', 'script', 'random')):
    """Per-task outcomes of each arm and the per-band summary. Start worlds
    open --eval-worlds at a time; `baselines` ({arm: {key: outcome}})
    caches the arms that do not change between evaluations."""
    started = time.perf_counter()
    groups = {}
    for task in tasks:
        groups.setdefault((task.stage, task.spawn), []).append(task)
    order = sorted(groups)
    results = {arm: dict(baselines.get(arm, {})) for arm in ('script', 'random')}
    results['policy'], results['sampled'] = {}, {}
    failed = {}
    for first in range(0, len(order), args.eval_worlds):
        chunk = [t for key in order[first:first + args.eval_worlds] for t in groups[key]]
        try:
            bad = open_starts(stages, chunk, args.open_threads)
            failed.update(bad)
            chunk = [t for t in chunk if (t.stage, t.spawn) not in bad]
            if 'policy' in arms and model is not None:
                model.eval()
                played = action_space(args).actions
                results['policy'].update(policy_episodes(model, device, stages, chunk, args.horizon,
                                                         batch=args.eval_batch, actions=played))
                if args.eval_samples:
                    results['sampled'].update(policy_episodes(model, device, stages, chunk, args.horizon,
                                                              args.eval_samples, args.seed, args.eval_batch,
                                                              played))
                model.train()
            for arm in ('script', 'random'):
                if arm in arms:
                    for task in chunk:
                        results[arm][task.key] = baseline(stages, task, arm, args.seed, args.horizon)
        finally:
            for key in order[first:first + args.eval_worlds]:
                stages.drop(key)
    for arm in ('script', 'random'):
        baselines[arm] = results[arm]
    rows = []
    for task in tasks:
        if (task.stage, task.spawn) in failed:
            continue
        rows.append({'task': task.key, 'band': band_label(task.band), 'rise': task.rise, 'run': task.run,
                     'oracle_ticks': task.oracle_ticks,
                     **{arm: results[arm].get(task.key) for arm in ('policy', 'sampled', 'script', 'random')}})
    return {'schema': EVAL_SCHEMA, 'horizon': args.horizon, 'split_sha256': L.split_sha256(),
            'eval_seed': args.seed, 'tasks': bands_summary(tasks),
            'start_failures': {f'{k[0]}:{k[1]}': v for k, v in sorted(failed.items())}, 'summary': summarize(rows),
            'seconds': round(time.perf_counter() - started, 1), 'rows': rows}


def summarize(rows):
    """Per band and overall: each arm's success and median ticks to land, the
    paired policy-against-script count (an unsolved task is worse than any
    solved one; exact sign test), and ratios to the oracle's ticks."""
    def arm(group, name):
        outcomes = [r[name] for r in group if r.get(name)]
        if not outcomes:
            return None
        won = sorted(o['ticks'] for o in outcomes if o['reached'])
        return {'success': round(len(won) / len(outcomes), 3), 'solved': len(won), 'tasks': len(outcomes),
                'median_ticks': statistics.median(won) if won else None,
                'native_stops': sum(bool(o.get('native_stop')) for o in outcomes)}

    def sampled(group):
        runs = [r['sampled'] for r in group if r.get('sampled')]
        if not runs:
            return None
        flat = [o for run in runs for o in run]
        won = sorted(o['ticks'] for o in flat if o['reached'])
        best = [min(o['ticks'] for o in run if o['reached']) for run in runs if any(o['reached'] for o in run)]
        return {'success': round(len(won) / len(flat), 3), 'any_success': round(len(best) / len(runs), 3),
                'episodes': len(flat), 'median_ticks': statistics.median(won) if won else None,
                'median_best_ticks': statistics.median(best) if best else None,
                'native_stops': sum(bool(o.get('native_stop')) for o in flat)}

    def cost(o):
        return o['ticks'] if o and o['reached'] else float('inf')

    def paired(group, a, b):
        pairs = [(cost(r[a]), cost(r[b])) for r in group if r.get(a) and r.get(b)]
        if not pairs:
            return None
        better = sum(y < x for x, y in pairs)
        worse = sum(y > x for x, y in pairs)
        both = [y / x for x, y in pairs if x < float('inf') and y < float('inf') and x > 0]
        return {f'{b}_better': better, f'{b}_worse': worse, 'ties': len(pairs) - better - worse,
                'sign_p': round(L.sign_test(better, worse), 6), 'both_solved': len(both),
                f'median_ratio_{b}_over_{a}': round(statistics.median(both), 3) if both else None}

    def oracle(group):
        labelled = [r for r in group if r['oracle_ticks']]
        if not labelled:
            return None
        out = {'tasks': len(labelled)}
        for name in ('policy', 'script'):
            ratios = [r[name]['ticks'] / r['oracle_ticks'] for r in labelled if r.get(name) and r[name]['reached']]
            out[name] = {'solved': len(ratios), 'median_ratio': round(statistics.median(ratios), 3) if ratios else None}
        return out

    groups = {}
    for row in rows:
        groups.setdefault(row['band'], []).append(row)
    out = {}
    for label, group in sorted(groups.items(), key=lambda kv: float(kv[0].split('..')[0])) + [('all', rows)]:
        out[label] = {'tasks': len(group), **{name: arm(group, name) for name in ('policy', 'script', 'random')},
                      'sampled': sampled(group),
                      'policy_vs_script': paired(group, 'script', 'policy'), 'oracle': oracle(group)}
    return out


def compact(report):
    """The headline of an evaluation for the log."""
    out = {}
    for label, entry in report['summary'].items():
        policy = entry.get('policy') or {}
        out[label] = {'policy': policy.get('success'), 'policy_ticks': policy.get('median_ticks'),
                      'sampled': (entry.get('sampled') or {}).get('success'),
                      'script': (entry.get('script') or {}).get('success')}
    return out


def ledger_rows(report, args, checkpoint_sha, exe_sha, origin_id, arm_name):
    """Ledger rows (btt.ledger.v1) for an evaluation: item a task, cost its
    episode ticks (unsolved: none, so ledger.compare counts it worse), branches
    its decisions, max_program_ticks the horizon so arms evaluated under
    another horizon are refused as pairs."""
    names = {'policy': arm_name, 'script': 'meso-climb-script', 'random': 'meso-random'}
    rows = []
    for row in report['rows']:
        for arm, name in names.items():
            outcome = row.get(arm)
            if not outcome:
                continue
            rows.append({'suite': args.ledger_suite, 'arm': name, 'item': row['task'], 'seed': args.seed,
                         'completed': outcome['reached'], 'cost': outcome['ticks'] if outcome['reached'] else None,
                         'program_ticks': outcome['ticks'], 'branches': outcome['decisions'], 'seconds': None,
                         'max_program_ticks': args.horizon, 'executable_sha256': exe_sha,
                         'split_sha256': report['split_sha256'], 'origin': origin_id,
                         'checkpoint_sha256': checkpoint_sha if arm == 'policy' else None,
                         'task_kind': 'meso', 'cost_unit': 'episode_ticks', 'band': row['band'],
                         'oracle_ticks': row['oracle_ticks'], 'native_stops': int(bool(outcome.get('native_stop'))),
                         'run': report.get('report_path')})
    return rows


# Command line ------------------------------------------------------------

def add_pool_args(p):
    low, _ = SS.split_range('training')
    p.add_argument('--origin', default='fox-fox-on-fox-cal-01')
    p.add_argument('--build-dir', type=Path, default=ROOT / 'build/learn-01/native-gate')
    p.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    p.add_argument('--task-cache', type=Path, default=TASKS)
    p.add_argument('--task-workers', type=int, default=8, help='processes deriving missing task caches')
    p.add_argument('--presets', nargs='+', choices=sorted(SS.PARAMS), default=list(PRESETS))
    p.add_argument('--train-first', type=int, default=low + TRAIN_OFFSET)
    p.add_argument('--train-count', type=int, default=240, help='generated training stages')
    p.add_argument('--jitter-courses', nargs='*', default=[], help='declared jitter sources to add v2 jitters of')
    p.add_argument('--train-jitters', type=int, default=0, help='training jitters per course')
    p.add_argument('--eval-first', type=int, default=EVAL_FIRST)
    p.add_argument('--eval-count', type=int, default=24, help='held-out generated stages')
    p.add_argument('--eval-jitters', type=int, default=0, help='held-out jitters per course')
    p.add_argument('--eval-suite', type=Path, action='append', default=[],
                   help='held-out stage-suite folder whose oracle runs label pairs with ticks (suite V seeds skipped)')
    p.add_argument('--eval-per-band', type=int, default=24)
    p.add_argument('--eval-worlds', type=int, default=8, help='start worlds open at once during evaluation')
    p.add_argument('--open-threads', type=int, default=4, help='start worlds opened concurrently')
    p.add_argument('--eval-batch', type=int, default=48, help='policy episodes (snapshot processes) stepped at once')
    p.add_argument('--eval-samples', type=int, default=4,
                   help='episodes per task of the policy sampled at temperature 1 (the search plays it so); 0: none')
    p.add_argument('--horizon', type=int, default=M.HORIZON)
    p.add_argument('--seed', type=int, default=0)


def parser():
    top = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = top.add_subparsers(dest='command', required=True)
    t = sub.add_parser('tasks', help='derive (or load) the task caches and print the pools')
    add_pool_args(t)
    r = sub.add_parser('train', help='PPO on meso tasks')
    add_pool_args(r)
    r.add_argument('--output', type=Path, required=True, help='run folder (checkpoints, log, evaluations)')
    r.add_argument('--warm-start', default=str(WARM_START), help="rl_train checkpoint, or 'none'")
    r.add_argument('--actions', choices=sorted(E.SPACES), default='v2',
                   help='action space (v3: rl_env.ActionsV3; a v2 warm start is widened)')
    r.add_argument('--widen-penalty', type=float, default=WIDEN_PENALTY,
                   help='log-odds the new rows widened from one v2 row start below it, together')
    r.add_argument('--envs', type=int, default=48)
    r.add_argument('--live', type=int, default=24, help='start worlds open for training')
    r.add_argument('--rotate-every', type=int, default=4, help='iterations between start-world rotations')
    r.add_argument('--rotate-count', type=int, default=3, help='start worlds replaced per rotation')
    r.add_argument('--steps', type=int, default=64, help='decisions per episode slot per iteration')
    r.add_argument('--iterations', type=int, default=650)
    r.add_argument('--hidden', type=int, nargs='+', default=[256, 256], help='without a warm start')
    r.add_argument('--lr', type=float, default=3e-4)
    r.add_argument('--lam', type=float, default=0.95)
    r.add_argument('--clip', type=float, default=0.2)
    r.add_argument('--epochs', type=int, default=4)
    r.add_argument('--minibatch', type=int, default=1024)
    r.add_argument('--value-coef', type=float, default=0.5)
    r.add_argument('--entropy-coef', type=float, default=0.01)
    r.add_argument('--value-warmup', type=int, default=0, help='iterations fitting only the value head first')
    r.add_argument('--demos', type=Path, nargs='*', default=[], help='demonstration shards or shard folders')
    r.add_argument('--demo-coef', type=float, default=0.05, help='initial weight of the demonstration loss')
    r.add_argument('--demo-decay', type=int, default=100, help='iterations over which it decays to zero')
    r.add_argument('--oracle-demo-weight', type=float, default=1.0)
    r.add_argument('--script-demo-weight', type=float, default=1.0)
    r.add_argument('--eval-every', type=int, default=100)
    r.add_argument('--cpu', action='store_true', help='keep the network on the CPU')
    e = sub.add_parser('evaluate', help='greedy policy, ClimbScript and random play on the held-out tasks')
    add_pool_args(e)
    e.add_argument('--policy', type=Path, help='policy.pt (omit for the baselines alone)')
    e.add_argument('--report', type=Path, help='default: eval-meso.json beside the checkpoint')
    e.add_argument('--ledger', type=Path, help='append ledger rows here (e.g. experiments/ledger.jsonl)')
    e.add_argument('--ledger-suite', default='meso-heldout-v1')
    e.add_argument('--arm', help='ledger arm name of the policy (default meso-policy-<checkpoint sha>)')
    e.add_argument('--cpu', action='store_true')
    return top


def pools(args, stages_train=None, stages_eval=None):
    """(training tasks, evaluation tasks, training description), each pool's
    stages added to its Stages."""
    train, description = [], []
    if stages_train is not None:
        stage_list = generated('training', args.train_first, args.train_count, args.presets)
        description.append(f'generated:{",".join(args.presets)}:{args.train_first}..'
                           f'{args.train_first + args.train_count - 1}')
        if args.jitter_courses and args.train_jitters:
            stage_list += jittered('training', args.jitter_courses, args.train_first, args.train_jitters,
                                   args.asset_root)
            description.append(f'jitter-v2:{",".join(args.jitter_courses)}:{args.train_first}..'
                               f'{args.train_first + args.train_jitters - 1}')
        train = tasks_of(stage_list, stages_train, args.task_workers, args.task_cache)
    held = []
    if stages_eval is not None:
        stage_list = generated('held_out', args.eval_first, args.eval_count, args.presets)
        if args.jitter_courses and args.eval_jitters:
            stage_list += jittered('held_out', args.jitter_courses, EVAL_JITTER_FIRST, args.eval_jitters,
                                   args.asset_root)
        stage_list += suite_stages(args.eval_suite, 'held_out')
        held = select(tasks_of(stage_list, stages_eval, args.task_workers, args.task_cache), args.eval_per_band, 0)
    return train, held, description


def main():
    args = parser().parse_args()
    from puzzles import find_origin
    origin = find_origin(args.origin)
    exe = (args.build_dir / 'scene-start-probe').resolve()
    assets = args.asset_root.resolve()
    args.asset_root = assets
    if args.command == 'tasks':
        train_stages, eval_stages = M.Stages(exe, assets, origin), M.Stages(exe, assets, origin)
        training, held, description = pools(args, train_stages, eval_stages)
        print(json.dumps({'train': bands_summary(training), 'train_sets': description, 'eval': bands_summary(held)},
                         indent=1))
        return 0
    if args.command == 'train':
        output = args.output
        require(not output.exists() or not any(output.iterdir()), 'preserve existing training output')
        train_stages = M.Stages(exe, assets, origin, capacity=args.live + args.rotate_count + 2)
        eval_stages = M.Stages(exe, assets, origin, capacity=args.eval_worlds + 1)
        tasks, held, description = pools(args, train_stages, eval_stages)
        try:
            train(args, tasks, train_stages, origin.id, held, eval_stages, description)
        finally:
            train_stages.close()
            eval_stages.close()
        return 0
    import torch
    eval_stages = M.Stages(exe, assets, origin, capacity=args.eval_worlds + 1)
    _, held, _ = pools(args, None, eval_stages)
    device = 'cuda' if torch.cuda.is_available() and not args.cpu else 'cpu'
    model, checkpoint_sha = None, None
    if args.policy:
        args.warm_start, args.hidden = args.policy, None
        # The policy plays in the space it was trained in.
        args.actions = checkpoint_space(torch.load(args.policy, map_location='cpu', weights_only=False),
                                        args.policy).schema
        model, _ = build_model(args, device)
        checkpoint_sha = L.file_sha256(args.policy)
    try:
        report = evaluate(model, device, eval_stages, held, args, {},
                          arms=(('policy',) if model is not None else ()) + ('script', 'random'))
    finally:
        eval_stages.close()
    exe_sha = L.file_sha256(exe)
    path = args.report or ((args.policy.parent if args.policy else Path('.')) / 'eval-meso.json')
    report.update(checkpoint=shown(args.policy) if args.policy else None, checkpoint_sha256=checkpoint_sha,
                  executable_sha256=exe_sha, origin=origin.id, report_path=shown(path))
    path.write_text(json.dumps(report, indent=1) + '\n')
    if args.ledger:
        arm = args.arm or (f'meso-policy-{checkpoint_sha[:12]}' if checkpoint_sha else None)
        for row in ledger_rows(report, args, checkpoint_sha, exe_sha, origin.id, arm):
            if row['arm'] is not None:
                L.append(row, args.ledger)
    print(json.dumps({'report': str(path), 'summary': {k: compact(report)[k] for k in compact(report)}}, indent=1))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
