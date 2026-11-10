#!/usr/bin/env python3
"""Train a route policy on one pairing and let its episodes improve the route.

PPO over rl_course's whole-course episodes. Episodes start along the lineages
(completing routes given with --route); any episode that finishes sooner than
its lineage is cold-run and, if the cold run agrees, becomes the lineage, so
later episodes start along the faster route and must beat it. The loop is the
whole refinement: no schedule, splice point or target order is chosen by hand.

The output folder holds log.jsonl (one row per iteration), improvements.jsonl,
each lineage's current route (lineage-N.json, btt.route.v1) and policy.pt.
Routes written here are native predictions, not evidence.

  .venv/bin/python -B research/target-test/native/rl_course_train.py \\
      --case research/target-test/local/phase5/gx-cal-01-case/case.json \\
      --route research/target-test/local/routes/gx-first-complete-01/route.json \\
      --build-dir build/host-09/native-gate --output research/target-test/local/course/gx-01 --hours 2
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import time

import numpy as np

import route as R
import rl_course as C
from dtm_intake import ROOT, require

CHECKPOINT_SCHEMA = 'btt.course-policy.v1'


def networks(hidden, embed=16):
    import torch
    from torch import nn

    class Body(nn.Module):
        def __init__(self, out):
            super().__init__()
            self.embed = nn.Embedding(C.MOTIONS, embed)
            layers, width = [], len(C.OBSERVATION_NAMES) + embed
            for size in hidden:
                layers += [nn.Linear(width, size), nn.ReLU()]
                width = size
            self.trunk, self.out = nn.Sequential(*layers), nn.Linear(width, out)

        def forward(self, observation, motion):
            return self.out(self.trunk(torch.cat([observation, self.embed(motion)], -1)))

    class Model(nn.Module):
        """Separate actor and critic, so the value's scale never shapes the policy's features."""

        def __init__(self):
            super().__init__()
            self.actor, self.critic = Body(sum(C.SIZES)), Body(1)

        def forward(self, observation, motion):
            logits = self.actor(observation, motion).split(C.SIZES, -1)
            return [torch.distributions.Categorical(logits=head) for head in logits], \
                self.critic(observation, motion).squeeze(-1)

    return Model()


def load_pads(path, origin):
    return ''.join(pad.hex() for pad in R.load_route(path, origin).pads)


def verified(session, text):
    """The cold run of a route (pad hex) if it completes on its last tick, else None."""
    pads = C.pads_of(text)
    result = session.run(R.Route(session.origin.id, pads), full=False)
    return result if result.stop_reason == 'completed' and result.ticks == len(pads) else None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--case', type=Path, required=True, help="the origin's case.json")
    parser.add_argument('--route', type=Path, action='append', required=True, help='a completing route; one lineage each')
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--resume', type=Path, help='an earlier output folder: its policy and lineages')
    parser.add_argument('--workers', type=int, default=28)
    parser.add_argument('--envs', type=int, default=36, help='episodes per worker')
    parser.add_argument('--steps', type=int, default=128, help='decisions per episode slot per iteration')
    parser.add_argument('--hours', type=float, default=1.0)
    parser.add_argument('--iterations', type=int, default=10 ** 9)
    parser.add_argument('--hidden', type=int, nargs='+', default=[512, 512])
    parser.add_argument('--lr', type=float, default=3e-4)
    parser.add_argument('--lam', type=float, default=0.95)
    parser.add_argument('--clip', type=float, default=0.2)
    parser.add_argument('--epochs', type=int, default=3)
    parser.add_argument('--minibatch', type=int, default=8192)
    parser.add_argument('--entropy-coef', type=float, default=0.01)
    parser.add_argument('--stretch', type=float, default=C.Config.stretch)
    parser.add_argument('--slack', type=int, default=C.Config.slack)
    parser.add_argument('--spawn-share', type=float, default=C.Config.spawn_share)
    parser.add_argument('--shaping', type=float, default=C.Config.shaping)
    parser.add_argument('--checkpoint-every', type=int, default=10)
    parser.add_argument('--seed', type=int, default=0)
    args = parser.parse_args(argv)
    require(not args.output.exists() or not any(args.output.iterdir()), 'preserve existing training output')
    args.output.mkdir(parents=True, exist_ok=True)

    origin = R.Origin(args.case)
    config = C.Config(case=str(args.case.resolve()), executable=str((args.build_dir / 'scene-start-probe').resolve()),
                      asset_root=str(args.asset_root.resolve()), stretch=args.stretch, slack=args.slack,
                      spawn_share=args.spawn_share, shaping=args.shaping)
    session = R.RouteSession(config.executable, config.asset_root, origin)
    lineages, frames = [], []
    sources = [args.resume / f'lineage-{i}.json' for i in range(len(args.route))] if args.resume else args.route
    for path in sources:
        text = load_pads(path, origin)
        result = verified(session, text)
        require(result is not None, f'{path} does not complete on its last tick')
        lineages.append(text)
        frames.append(result.match_frames)
    # Workers fork before torch starts its threads.
    shards = C.Shards(config, lineages, args.workers, args.envs, args.seed)

    import torch
    torch.manual_seed(args.seed)
    model = networks(tuple(args.hidden))
    if args.resume:
        model.load_state_dict(torch.load(args.resume / 'policy.pt', weights_only=False)['model'])
    optim = torch.optim.Adam(model.parameters(), lr=args.lr, eps=1e-5)
    count, steps, width = shards.count, args.steps, len(C.OBSERVATION_NAMES)
    log, improvements = (args.output / 'log.jsonl').open('w'), (args.output / 'improvements.jsonl').open('w')
    for i, text in enumerate(lineages):
        (args.output / f'lineage-{i}.json').write_text(json.dumps(R.Route(origin.id, C.pads_of(text)).to_json()))
    log.write(json.dumps({'iteration': -1, 'args': {k: str(v) for k, v in vars(args).items()},
                          'executable_sha256': session.executable_sha256, 'frames': frames,
                          'actions': C.ACTION_SCHEMA, 'observation': C.OBSERVATION_SCHEMA}) + '\n')

    def save():
        torch.save({'schema': CHECKPOINT_SCHEMA, 'model': model.state_dict(), 'hidden': list(args.hidden),
                    'actions': C.ACTION_SCHEMA, 'observation': C.OBSERVATION_SCHEMA, 'origin': origin.id,
                    'executable_sha256': session.executable_sha256, 'frames': frames}, args.output / 'policy.pt')

    started, decisions = time.perf_counter(), 0
    observation = torch.from_numpy(shards.observations)
    motion = torch.from_numpy(shards.motions)
    try:
        for iteration in range(args.iterations):
            if time.perf_counter() - started > args.hours * 3600:
                break
            torch.set_num_threads(2)             # the workers own the cores while episodes step
            store = {'observation': torch.zeros(steps, count, width), 'motion': torch.zeros(steps, count, dtype=torch.long),
                     'action': torch.zeros(steps, count, 3, dtype=torch.long), 'logp': torch.zeros(steps, count),
                     'value': torch.zeros(steps, count), 'reward': torch.zeros(steps, count),
                     'done': torch.zeros(steps, count)}
            finished, ticks = [], 0
            rollout_started = time.perf_counter()
            for t in range(steps):
                with torch.no_grad():
                    heads, value = model(observation, motion)
                    action = torch.stack([head.sample() for head in heads], -1)
                    logp = sum(head.log_prob(action[:, k]) for k, head in enumerate(heads))
                store['observation'][t], store['motion'][t], store['action'][t] = observation, motion, action
                store['logp'][t], store['value'][t] = logp, value
                rows, motions, rewards, dones, ended = shards.step(action.numpy())
                observation, motion = torch.from_numpy(rows), torch.from_numpy(motions)
                store['reward'][t], store['done'][t] = torch.from_numpy(rewards), torch.from_numpy(dones.astype(np.float32))
                finished += ended
            rollout_seconds = time.perf_counter() - rollout_started
            decisions += steps * count

            # Undiscounted GAE: every episode end is a true terminal (completion, death or deadline).
            with torch.no_grad():
                _, last = model(observation, motion)
            advantage, running = torch.zeros(steps, count), torch.zeros(count)
            for t in reversed(range(steps)):
                alive = 1.0 - store['done'][t]
                following = last if t == steps - 1 else store['value'][t + 1]
                delta = store['reward'][t] + following * alive - store['value'][t]
                running = delta + args.lam * alive * running
                advantage[t] = running
            target = advantage + store['value']

            torch.set_num_threads(16)
            flat = {name: tensor.reshape(steps * count, *tensor.shape[2:]) for name, tensor in store.items()}
            flat_advantage, flat_target = advantage.reshape(-1), target.reshape(-1)
            losses = []
            for _ in range(args.epochs):
                for batch in torch.randperm(steps * count).split(args.minibatch):
                    heads, value = model(flat['observation'][batch], flat['motion'][batch])
                    logp = sum(head.log_prob(flat['action'][batch][:, k]) for k, head in enumerate(heads))
                    entropy = sum(head.entropy() for head in heads).mean()
                    adv = flat_advantage[batch]
                    adv = (adv - adv.mean()) / (adv.std() + 1e-8)
                    ratio = (logp - flat['logp'][batch]).exp()
                    policy_loss = -torch.min(ratio * adv, ratio.clamp(1 - args.clip, 1 + args.clip) * adv).mean()
                    value_loss = (value - flat_target[batch]).pow(2).mean()
                    loss = policy_loss + 0.5 * value_loss - args.entropy_coef * entropy
                    optim.zero_grad()
                    loss.backward()
                    torch.nn.utils.clip_grad_norm_(model.parameters(), 0.5)
                    optim.step()
                    losses.append((policy_loss.item(), value_loss.item(), entropy.item()))

            # The shortest verified completion per lineage becomes that lineage.
            adopted = []
            for index in range(len(lineages)):
                found = sorted((f for f in finished if f['route'] and f['lineage'] == index), key=lambda f: f['end'])
                for candidate in found[:3]:
                    if len(candidate['route']) >= len(lineages[index]):
                        break
                    result = verified(session, candidate['route'])
                    if result is None:
                        continue
                    lineages[index], frames[index] = candidate['route'], result.match_frames
                    (args.output / f'lineage-{index}.json').write_text(
                        json.dumps(R.Route(origin.id, C.pads_of(candidate['route'])).to_json()))
                    shards.adopt(index, candidate['route'])
                    row = {'iteration': iteration, 'lineage': index, 'start': candidate['start'],
                           'ticks': result.ticks, 'frames': result.match_frames, 'decisions': decisions,
                           'seconds': round(time.perf_counter() - started, 1)}
                    improvements.write(json.dumps(row) + '\n')
                    improvements.flush()
                    adopted.append(row)
                    break

            spawn = [f for f in finished if f['start'] == 0]
            mean = lambda values: round(float(np.mean(values)), 4) if len(values) else None
            row = {'iteration': iteration, 'decisions': decisions, 'seconds': round(time.perf_counter() - started, 1),
                   'rollout_rate': round(steps * count / rollout_seconds), 'episodes': len(finished),
                   'completed': mean([f['completed'] for f in finished]), 'death': mean([f['death'] for f in finished]),
                   'return': mean([f['return'] for f in finished]), 'broken': mean([f['broken'] for f in finished]),
                   'beat': sum(f['route'] is not None for f in finished),
                   'spawn_episodes': len(spawn), 'spawn_completed': mean([f['completed'] for f in spawn]),
                   'spawn_best': min((f['end'] for f in spawn if f['completed']), default=None),
                   'frames': list(frames), 'adopted': adopted,
                   'policy_loss': mean([l[0] for l in losses]), 'value_loss': mean([l[1] for l in losses]),
                   'entropy': mean([l[2] for l in losses])}
            log.write(json.dumps(row) + '\n')
            log.flush()
            if iteration % args.checkpoint_every == 0:
                save()
    finally:
        save()
        shards.close()
        session.close()
        log.close()
        improvements.close()


if __name__ == '__main__':
    main()
