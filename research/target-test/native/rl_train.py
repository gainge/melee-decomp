#!/usr/bin/env python3
"""PPO for the goal-conditioned navigator on virtual stages (rl_env.py).

An actor-critic over sim.py's observation: one shared trunk, three
independent categorical heads (press, stick, wait; ActionsV2) and a value
head. Decisions take different numbers of ticks, so advantages are
semi-Markov GAE: a decision of dt ticks discounts by gamma^dt and the trace
by (gamma lambda)^dt; a truncated episode bootstraps from its last state's
value, a break, death or native stop ends it. Native stops are excluded from
the update (their reproducers go to the run's report), as the search keeps
them out of its archive.

Training stages come from stage-suite folders (stage_suite.py, a training
split), each world rotating out after a number of iterations so the policy
sees the whole set; evaluation runs the greedy policy on held-out folders.
Checkpoints carry the observation and action schemas and the declared split,
and the search refuses one whose schemas differ. Nothing a policy does on a
virtual stage is evidence.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import random
import time

import rl_env as E
import sim as S
import virtual_stage as V
from dtm_intake import ROOT, require
from puzzles import find_origin

SCHEMA = 'btt.policy.v1'
OBSERVATION_SCHEMA = 'btt.sim-observation.v1'


def stage_folders(roots, completed_only=True):
    """(stage json, oracle run folder) per stage under stage-suite folders."""
    out = []
    for root in roots:
        for labels in sorted(Path(root).glob('*/labels.json')):
            value = json.loads(labels.read_text())
            if 'generator_failure' in value:
                continue
            for run in sorted(labels.parent.glob('oracle-s*/report.json')):
                if not completed_only or (run.parent / 'best.json').is_file():
                    out.append((labels.parent / 'stage.json', run.parent))
                    break
    return out


def network(obs_dim, sizes, hidden=(256, 256)):
    import torch
    import torch.nn as nn

    class ActorCritic(nn.Module):
        def __init__(self):
            super().__init__()
            layers, width = [], obs_dim
            for h in hidden:
                layers += [nn.Linear(width, h), nn.Tanh()]
                width = h
            self.trunk = nn.Sequential(*layers)
            self.heads = nn.ModuleList(nn.Linear(width, n) for n in sizes)
            self.value = nn.Linear(width, 1)
            for head in self.heads:
                nn.init.orthogonal_(head.weight, 0.01)
                nn.init.zeros_(head.bias)

        def forward(self, obs):
            h = self.trunk(obs)
            return [head(h) for head in self.heads], self.value(h).squeeze(-1)

        def act(self, obs, greedy=False):
            logits, value = self(obs)
            actions, logp = [], 0
            for l in logits:
                dist = torch.distributions.Categorical(logits=l)
                a = l.argmax(-1) if greedy else dist.sample()
                actions.append(a)
                logp = logp + dist.log_prob(a)
            return torch.stack(actions, -1), logp, value

        def evaluate(self, obs, actions):
            logits, value = self(obs)
            logp, entropy = 0, 0
            for k, l in enumerate(logits):
                dist = torch.distributions.Categorical(logits=l)
                logp = logp + dist.log_prob(actions[:, k])
                entropy = entropy + dist.entropy()
            return logp, entropy, value
    return ActorCritic()


class Worlds:
    """A rotating pool of stage worlds drawn from the training folders."""

    def __init__(self, folders, origin, executable, asset_root, pool, rng):
        self.folders, self.origin, self.exe, self.assets, self.rng = folders, origin, executable, asset_root, rng
        self.live = [self.open(f) for f in rng.sample(folders, min(pool, len(folders)))]

    def open(self, pair):
        stage, run = pair
        geometry = V.Geometry.from_json(json.loads(stage.read_text()))
        world = E.StageWorld(self.exe, self.assets, self.origin, geometry, run)
        world.name = stage.parent.parent.name + '/' + stage.parent.name
        return world

    def rotate(self):
        """Replace the oldest world with a fresh one; True if anything changed."""
        if len(self.folders) <= len(self.live):
            return False
        names = {w.name for w in self.live}
        fresh = [f for f in self.folders if f[0].parent.parent.name + '/' + f[0].parent.name not in names]
        old = self.live.pop(0)
        self.live.append(self.open(self.rng.choice(fresh)))
        return old

    def close(self):
        for w in self.live:
            w.close()


def rollouts(env, model, device, steps):
    """`steps` decisions per episode slot under the current policy."""
    import torch
    obs = [env.observation(i) for i in range(len(env.episodes))]
    buffer = {k: [] for k in ('obs', 'actions', 'logp', 'value', 'reward', 'dt', 'done', 'trunc', 'boot', 'excluded')}
    finished = []
    for _ in range(steps):
        with torch.no_grad():
            o = torch.tensor(obs, dtype=torch.float32, device=device)
            actions, logp, value = model.act(o)
        acts = actions.cpu().tolist()
        out = env.step(acts)
        boots = [info.get('bootstrap_obs') for *_, info in out]
        boot_values = [0.0] * len(out)
        if any(b is not None for b in boots):
            with torch.no_grad():
                idx = [i for i, b in enumerate(boots) if b is not None]
                v = model(torch.tensor([boots[i] for i in idx], dtype=torch.float32, device=device))[1].cpu().tolist()
            for i, value_i in zip(idx, v):
                boot_values[i] = value_i
        buffer['obs'].append(obs)
        buffer['actions'].append(acts)
        buffer['logp'].append(logp.cpu().tolist())
        buffer['value'].append(value.cpu().tolist())
        buffer['reward'].append([r for _, r, *_ in out])
        buffer['dt'].append([info.get('dt', 1) for *_, info in out])
        buffer['done'].append([d for _, _, d, _, _ in out])
        buffer['trunc'].append([t for _, _, _, t, _ in out])
        buffer['boot'].append(boot_values)
        buffer['excluded'].append([bool(info.get('excluded')) for *_, info in out])
        for _, _, d, t, info in out:
            if (d or t) and not info.get('excluded'):
                finished.append({'reached': info['reached'], 'terminal': info['terminal'], 'ticks': info['ticks'],
                                 'return': info['episode_return'], 'source': info['source']})
        obs = [o for o, *_ in out]
    with torch.no_grad():
        last = model(torch.tensor(obs, dtype=torch.float32, device=device))[1].cpu().tolist()
    return buffer, last, finished


def advantages(buffer, last, lam):
    """Semi-Markov GAE over the buffer's [step][episode] arrays."""
    steps, count = len(buffer['reward']), len(last)
    adv = [[0.0] * count for _ in range(steps)]
    ret = [[0.0] * count for _ in range(steps)]
    running = [0.0] * count
    next_value = list(last)
    for t in reversed(range(steps)):
        for i in range(count):
            discount = E.GAMMA ** buffer['dt'][t][i]
            if buffer['done'][t][i]:
                nv, carry = 0.0, 0.0
            elif buffer['trunc'][t][i]:
                nv, carry = buffer['boot'][t][i], 0.0
            else:
                nv, carry = next_value[i], running[i]
            delta = buffer['reward'][t][i] + discount * nv - buffer['value'][t][i]
            running[i] = delta + discount * lam * carry
            adv[t][i] = running[i]
            ret[t][i] = running[i] + buffer['value'][t][i]
            next_value[i] = buffer['value'][t][i]
    return adv, ret


def update(model, optim, buffer, adv, ret, device, args):
    import torch
    keep = [(t, i) for t in range(len(adv)) for i in range(len(adv[0])) if not buffer['excluded'][t][i]]
    obs = torch.tensor([buffer['obs'][t][i] for t, i in keep], dtype=torch.float32, device=device)
    actions = torch.tensor([buffer['actions'][t][i] for t, i in keep], dtype=torch.long, device=device)
    old_logp = torch.tensor([buffer['logp'][t][i] for t, i in keep], dtype=torch.float32, device=device)
    advantage = torch.tensor([adv[t][i] for t, i in keep], dtype=torch.float32, device=device)
    returns = torch.tensor([ret[t][i] for t, i in keep], dtype=torch.float32, device=device)
    advantage = (advantage - advantage.mean()) / (advantage.std() + 1e-8)
    stats = {'policy_loss': 0.0, 'value_loss': 0.0, 'entropy': 0.0, 'kl': 0.0, 'batches': 0}
    for _ in range(args.epochs):
        order = torch.randperm(len(keep), device=device)
        for start in range(0, len(keep), args.minibatch):
            idx = order[start:start + args.minibatch]
            logp, entropy, value = model.evaluate(obs[idx], actions[idx])
            ratio = (logp - old_logp[idx]).exp()
            clipped = torch.clamp(ratio, 1 - args.clip, 1 + args.clip)
            policy_loss = -torch.min(ratio * advantage[idx], clipped * advantage[idx]).mean()
            value_loss = ((value - returns[idx]) ** 2).mean()
            loss = policy_loss + args.value_coef * value_loss - args.entropy_coef * entropy.mean()
            optim.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 0.5)
            optim.step()
            stats['policy_loss'] += policy_loss.item()
            stats['value_loss'] += value_loss.item()
            stats['entropy'] += entropy.mean().item()
            stats['kl'] += (old_logp[idx] - logp).mean().item()
            stats['batches'] += 1
    return {k: v / max(1, stats['batches']) if k != 'batches' else v for k, v in stats.items()}


def save(path, model, args, history, origin, executable_sha256):
    import torch
    from ledger import split_sha256
    torch.save({'schema': SCHEMA, 'observation': OBSERVATION_SCHEMA, 'observation_names': list(S.OBSERVATION_NAMES),
                'actions': E.ACTION_SCHEMA, 'sizes': [len(E.PRESSES), len(E.STICKS), len(E.WAITS)],
                'hidden': list(args.hidden), 'state_dict': model.state_dict(), 'split_sha256': split_sha256(),
                'origin': origin, 'executable_sha256': executable_sha256, 'train': [str(t) for t in args.train],
                'history': history, 'settings': json.loads(json.dumps(vars(args), default=str))}, path)


def evaluate_policy(model, device, folders, origin, exe, assets, episodes, seed, horizon, greedy=True):
    """Greedy success rate on held-out stages from their routes' break approaches."""
    import torch
    rng = random.Random(seed)
    results = []
    for stage, run in folders:
        geometry = V.Geometry.from_json(json.loads(stage.read_text()))
        world = E.StageWorld(exe, assets, origin, geometry, run)
        if not world.breaks:
            world.close()
            continue
        env = E.EnvBatch([world], episodes, E.backward_sampler([world], horizon=horizon, share_archive=0.0),
                         seed=rng.randrange(1 << 30))
        done_eps, obs = [], [env.observation(i) for i in range(episodes)]
        active = [True] * episodes
        while any(active):
            with torch.no_grad():
                acts = model.act(torch.tensor(obs, dtype=torch.float32, device=device), greedy=greedy)[0].cpu().tolist()
            out = env.step(acts)
            obs = []
            for i, (o, r, d, t, info) in enumerate(out):
                obs.append(o)
                if active[i] and (d or t):
                    done_eps.append(info)
                    active[i] = False
        results.append({'stage': str(stage.parent), 'reached': sum(e.get('reached', False) for e in done_eps),
                        'episodes': len(done_eps), 'native_stops': len(env.native_stops)})
        env.close()
        world.close()
    total = sum(r['episodes'] for r in results)
    return {'stages': len(results), 'episodes': total,
            'success': sum(r['reached'] for r in results) / total if total else None, 'per_stage': results}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--train', type=Path, action='append', required=True, help='training stage-suite folder')
    parser.add_argument('--eval', type=Path, action='append', default=[], help='held-out stage-suite folder')
    parser.add_argument('--origin', default='fox-fox-on-fox-cal-01')
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--output', type=Path, required=True, help='run folder (checkpoints and the log)')
    parser.add_argument('--envs', type=int, default=48)
    parser.add_argument('--pool', type=int, default=6, help='live stage worlds')
    parser.add_argument('--rotate-every', type=int, default=5, help='iterations between world rotations')
    parser.add_argument('--steps', type=int, default=64, help='decisions per episode slot per iteration')
    parser.add_argument('--iterations', type=int, default=200)
    parser.add_argument('--horizon', type=int, default=240)
    parser.add_argument('--hidden', type=int, nargs='+', default=[256, 256])
    parser.add_argument('--lr', type=float, default=3e-4)
    parser.add_argument('--lam', type=float, default=0.95)
    parser.add_argument('--clip', type=float, default=0.2)
    parser.add_argument('--epochs', type=int, default=4)
    parser.add_argument('--minibatch', type=int, default=1024)
    parser.add_argument('--value-coef', type=float, default=0.5)
    parser.add_argument('--entropy-coef', type=float, default=0.01)
    parser.add_argument('--eval-every', type=int, default=25)
    parser.add_argument('--eval-stages', type=int, default=8)
    parser.add_argument('--eval-episodes', type=int, default=16)
    parser.add_argument('--seed', type=int, default=0)
    args = parser.parse_args()
    import torch
    require(not args.output.exists() or not any(args.output.iterdir()), 'preserve existing training output')
    args.output.mkdir(parents=True, exist_ok=True)
    torch.manual_seed(args.seed)
    rng = random.Random(args.seed)
    device = 'cuda' if torch.cuda.is_available() else 'cpu'
    origin = find_origin(args.origin)
    exe = (args.build_dir / 'scene-start-probe').resolve()
    assets = args.asset_root.resolve()
    train = stage_folders(args.train)
    held = stage_folders(args.eval)
    require(train, 'no completed training stages')
    held = rng.sample(held, min(args.eval_stages, len(held))) if held else []
    worlds = Worlds(train, origin, exe, assets, args.pool, rng)
    sampler = lambda r: E.backward_sampler(worlds.live, horizon=args.horizon)(r)
    env = E.EnvBatch(worlds.live, args.envs, sampler, seed=args.seed)
    model = network(len(S.OBSERVATION_NAMES), (len(E.PRESSES), len(E.STICKS), len(E.WAITS)), tuple(args.hidden)).to(device)
    optim = torch.optim.Adam(model.parameters(), lr=args.lr, eps=1e-5)
    history, decisions, started = [], 0, time.perf_counter()
    log = (args.output / 'log.jsonl').open('w')
    exe_sha = worlds.live[0].session.executable_sha256
    try:
        for iteration in range(args.iterations):
            if iteration and iteration % args.rotate_every == 0:
                old = worlds.rotate()
                if old:
                    for i, episode in enumerate(env.episodes):
                        if episode.world is old:
                            env.reset(i)
                    old.close()
                    env.actions = {id(w): E.ActionsV2(w.world.origin) for w in worlds.live}
            t0 = time.perf_counter()
            buffer, last, finished = rollouts(env, model, device, args.steps)
            t1 = time.perf_counter()
            adv, ret = advantages(buffer, last, args.lam)
            stats = update(model, optim, buffer, adv, ret, device, args)
            decisions += args.steps * args.envs
            row = {'iteration': iteration, 'decisions': decisions, 'episodes': len(finished),
                   'success': sum(f['reached'] for f in finished) / len(finished) if finished else None,
                   'deaths': sum(f['terminal'] and not f['reached'] for f in finished),
                   'return': sum(f['return'] for f in finished) / len(finished) if finished else None,
                   'rollout_seconds': round(t1 - t0, 2), 'update_seconds': round(time.perf_counter() - t1, 2),
                   'decisions_per_second': round(args.steps * args.envs / (t1 - t0)),
                   'native_stops': len(env.native_stops), 'worlds': [w.name for w in worlds.live], **stats}
            if held and (iteration + 1) % args.eval_every == 0:
                row['eval'] = evaluate_policy(model, device, held, origin, exe, assets, args.eval_episodes,
                                              args.seed + iteration, args.horizon)
                row['eval'].pop('per_stage')
            history.append({k: v for k, v in row.items() if k != 'worlds'})
            log.write(json.dumps(row) + '\n')
            log.flush()
            print(json.dumps({k: row[k] for k in ('iteration', 'decisions', 'episodes', 'success', 'deaths', 'return',
                                                  'decisions_per_second', 'entropy', 'kl')} |
                             ({'eval': row['eval']} if 'eval' in row else {})), flush=True)
            if (iteration + 1) % args.eval_every == 0 or iteration + 1 == args.iterations:
                save(args.output / 'policy.pt', model, args, history, origin.id, exe_sha)
    finally:
        log.close()
        (args.output / 'native-stops.json').write_text(json.dumps(env.native_stops, indent=1) + '\n')
        env.close()
        worlds.close()
    print(json.dumps({'decisions': decisions, 'seconds': round(time.perf_counter() - started, 1)}))


if __name__ == '__main__':
    main()
