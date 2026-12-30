#!/usr/bin/env python3
"""Train a route policy on one pairing and let its episodes improve the route.

PPO over rl_course's whole-course episodes. Episodes start along the lineages
(completing routes given with --route); any episode that finishes sooner than
its lineage is cold-run and, if the cold run agrees, becomes the lineage, so
later episodes start along the faster route and must beat it. The loop is the
whole refinement: no schedule, splice point or target order is chosen by hand.
The policy's fourth head names the target an episode pursues (rl_course's goal
layer); it is trained on the same return as the controls it steers. With
--frontier-share, episodes also start at the frontier's arrivals, which the
critic ranks by the time it expects the rest of the course to take.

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


def networks(hidden, goal_explore, embed=16, width=len(C.OBSERVATION_NAMES), courses=0):
    """The actor and critic. `width` is the observation's (rl_course's columns
    first, whatever follows them); with `courses`, the context beside each
    observation is (motion id, course index) and each course has an embedding,
    the part of one network that is a course's own."""
    import torch
    from torch import nn
    course_embed = 8

    class Body(nn.Module):
        def __init__(self, out):
            super().__init__()
            self.embed = nn.Embedding(C.MOTIONS, embed)
            self.course = nn.Embedding(courses, course_embed) if courses else None
            layers, size_in = [], width + embed + (course_embed if courses else 0)
            for size in hidden:
                layers += [nn.Linear(size_in, size), nn.ReLU()]
                size_in = size
            self.trunk, self.out = nn.Sequential(*layers), nn.Linear(size_in, out)

        def forward(self, observation, context):
            if context.dim() < observation.dim():
                context = context.unsqueeze(-1)
            parts = [observation, self.embed(context[..., 0])]
            if self.course is not None:
                parts.append(self.course(context[..., 1]))
            return self.out(self.trunk(torch.cat(parts, -1)))

    class Model(nn.Module):
        """Separate actor and critic, so the value's scale never shapes the policy's features."""

        def __init__(self):
            super().__init__()
            self.actor, self.critic = Body(sum(C.SIZES)), Body(1)

        def forward(self, observation, motion):
            *control, goal = self.actor(observation, motion).split(C.SIZES, -1)
            # Only a standing target can be named. A share of choices is uniform over them: naming the
            # nearest target is the best choice for as long as the controls cannot reach a named one,
            # and a head left to settle there has stopped sampling orders by the time they can.
            standing = observation[..., C.LEFT_COLUMNS] >= 0.5
            uniform = standing / standing.sum(-1, keepdim=True).clamp(min=1)
            named = (1 - goal_explore) * goal.masked_fill(~standing, -1e9).softmax(-1) + goal_explore * uniform
            return [*(torch.distributions.Categorical(logits=head) for head in control),
                    torch.distributions.Categorical(probs=named)], self.critic(observation, motion).squeeze(-1)

    return Model()


class Book:
    """The trainer's frontier: the arrivals workers offered, ranked by arrival
    tick plus the critic's time to finish from there, the best few per key kept.

    Earliest arrival alone is the wrong rank: a later arrival with more speed or
    a jump left can finish sooner. The critic's value at an arrival is minus the
    time it expects the rest to take (and the arrival's potential), so tick plus
    that estimate is the completion time the entry promises. Sampling is a
    softmax over that promise with a uniform share, since the critic is least
    reliable exactly where no episode has started yet.

    Workers hold only the entries promised to finish within their own deadline.
    An arrival made by a policy that cannot yet play is a start it fails from,
    and episodes that all fail teach nothing: a run given every arrival from its
    first iteration learned at a third of the rate of one without a frontier."""
    UNIFORM = 0.1
    PER_KEY = 4

    def __init__(self, config, cap, temperature):
        self.config, self.cap, self.temperature = config, cap, temperature
        self.entries, self.sent = {}, set()
        self.time_left = C.OBSERVATION_NAMES.index('time_left')

    def merge(self, found):
        for arrival in found:
            self.entries.setdefault(arrival['id'], arrival)

    def rank(self, model, length):
        """(new entries, ids, weights) for Shards.rank, and the best promised completion tick."""
        import torch
        self.entries = {name: entry for name, entry in self.entries.items() if entry['tick'] < length - 1}
        if not self.entries:
            self.sent = set()
            return [], [], [], None
        ids = list(self.entries)
        entries = [self.entries[name] for name in ids]
        ticks = torch.tensor([entry['tick'] for entry in entries], dtype=torch.float32)
        rows = torch.tensor([entry['observation'] for entry in entries], dtype=torch.float32)
        # An entry's episode would start now, against the lineage as it now stands.
        deadline = torch.tensor([float(C.deadline_for(self.config, length, entry['tick'])) for entry in entries])
        rows[:, self.time_left] = (deadline - ticks) / 1000
        with torch.no_grad():
            value = model.critic(rows, torch.tensor([entry['motion'] for entry in entries])).squeeze(-1)
        promise = ticks + (-(value + torch.tensor([entry['phi'] for entry in entries])) * C.UNIT).clamp(min=0)
        kept, per_key = [], {}
        for i in promise.argsort().tolist():
            key = entries[i]['key']
            if per_key.get(key, 0) < self.PER_KEY and len(kept) < self.cap:
                per_key[key] = per_key.get(key, 0) + 1
                kept.append(i)
        self.entries = {ids[i]: entries[i] for i in kept}
        best = float(promise[kept[0]])
        kept = [i for i in kept if promise[i] <= deadline[i]]
        if not kept:
            self.sent = set()
            return [], [], [], best
        promise = promise[kept]
        weights = (1 - self.UNIFORM) * (-(promise - promise[0]) / self.temperature).softmax(0) + self.UNIFORM / len(kept)
        new = [(ids[i], entries[i]['key'], entries[i]['tick'], entries[i]['route']) for i in kept if ids[i] not in self.sent]
        self.sent = {ids[i] for i in kept}
        return new, [ids[i] for i in kept], weights.tolist(), best


def decision(heads, action, need_goal):
    """Log-probability and entropy of each row's decision: the goal head's where
    the episode needed a goal, the control heads' everywhere else."""
    *control, goal = heads
    logp = sum(head.log_prob(action[..., k]) for k, head in enumerate(control))
    entropy = sum(head.entropy() for head in control)
    return (need_goal * goal.log_prob(action[..., -1]) + (1 - need_goal) * logp,
            need_goal * goal.entropy() + (1 - need_goal) * entropy)


def rollout(model, shards, steps, observation, motion):
    """`steps` decisions of every episode slot. Returns the stored transitions,
    the ended episodes' summaries, the arrivals offered, the next observation
    and motions, and the seconds taken."""
    import torch
    torch.set_num_threads(2)             # the workers own the cores while episodes step
    count, width = shards.count, shards.observations.shape[1]
    store = {'observation': torch.zeros(steps, count, width),
             'motion': torch.zeros(steps, count, *shards.motions.shape[1:], dtype=torch.long),
             'action': torch.zeros(steps, count, len(C.SIZES), dtype=torch.long), 'logp': torch.zeros(steps, count),
             'value': torch.zeros(steps, count), 'reward': torch.zeros(steps, count), 'done': torch.zeros(steps, count),
             'taught': torch.zeros(steps, count)}
    finished, found = [], []
    started = time.perf_counter()
    for t in range(steps):
        with torch.no_grad():
            heads, value = model(observation, motion)
            action = torch.stack([head.sample() for head in heads], -1)
            logp, _ = decision(heads, action, observation[:, C.NEED_GOAL])
        store['observation'][t], store['motion'][t], store['action'][t] = observation, motion, action
        store['logp'][t], store['value'][t] = logp, value
        rows, motions, rewards, dones, ended, arrivals = shards.step(action.numpy())
        observation, motion = torch.from_numpy(rows), torch.from_numpy(motions)
        store['reward'][t], store['done'][t] = torch.from_numpy(rewards), torch.from_numpy(dones.astype(np.float32))
        if shards.forced is not None:
            # A decision the environment made itself (a route being shown) is stored as made, to be imitated.
            forced = torch.from_numpy(shards.forced)
            shown = forced[:, 0] >= 0
            store['action'][t][shown, :forced.shape[1]] = forced[shown]
            store['taught'][t] = shown.float() + 2 * (forced[:, 0] == -2).float()
        finished += ended
        found += arrivals
    return store, finished, found, observation, motion, time.perf_counter() - started


def update(model, optim, store, observation, motion, args):
    """PPO epochs over one rollout; returns (policy loss, value loss, entropy, goal entropy) per minibatch.
    Decisions the environment made itself (store['taught']) are no samples of the policy: they are left
    out of its loss and the critic's and imitated instead, by their log-probability times args.teach_coef."""
    import torch
    steps, count = store['reward'].shape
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

    torch.set_num_threads(args.threads)
    flat = {name: tensor.reshape(steps * count, *tensor.shape[2:]) for name, tensor in store.items()}
    flat_advantage, flat_target = advantage.reshape(-1), target.reshape(-1)
    losses = []
    for _ in range(args.epochs):
        for batch in torch.randperm(steps * count).split(args.minibatch):
            heads, value = model(flat['observation'][batch], flat['motion'][batch])
            need_goal = flat['observation'][batch][:, C.NEED_GOAL]
            logp, entropy = decision(heads, flat['action'][batch], need_goal)
            goal_entropy = (entropy * need_goal).sum() / need_goal.sum().clamp(min=1)
            entropy = entropy.mean()
            taught = (flat['taught'][batch] == 1).float()
            own = (flat['taught'][batch] == 0).float()
            count_own = own.sum().clamp(min=1)
            adv = flat_advantage[batch]
            mean = (adv * own).sum() / count_own
            adv = (adv - mean) / (((adv - mean).pow(2) * own).sum() / count_own).sqrt().add(1e-8)
            ratio = (logp - flat['logp'][batch]).exp()
            policy_loss = -(torch.min(ratio * adv, ratio.clamp(1 - args.clip, 1 + args.clip) * adv) * own).sum() / count_own
            value_loss = ((value - flat_target[batch]).pow(2) * own).sum() / count_own
            loss = policy_loss + 0.5 * value_loss - args.entropy_coef * entropy
            if taught.any():
                loss = loss - getattr(args, 'teach_coef', 1.0) * (logp * taught).sum() / taught.sum()
            optim.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 0.5)
            optim.step()
            losses.append((policy_loss.item(), value_loss.item(), entropy.item(), goal_entropy.item()))
    return losses


def ppo_arguments(parser):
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
    parser.add_argument('--threads', type=int, default=16, help='torch threads for the update')
    parser.add_argument('--checkpoint-every', type=int, default=10)
    parser.add_argument('--seed', type=int, default=0)


def load_pads(path, origin):
    return ''.join(pad.hex() for pad in R.load_route(path, origin).pads)


def verified(session, text):
    """The cold run of a route (pad hex) if it completes on its last tick, else None."""
    pads = C.pads_of(text)
    result = session.run(R.Route(session.origin.id, pads), full=False)
    return result if result.stop_reason == 'completed' and result.ticks == len(pads) else None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--case', type=R.start_argument, required=True, help="where runs start: a fixed start such as mario@link, or a captured origin's case.json")
    parser.add_argument('--route', type=Path, action='append', required=True, help='a completing route; one lineage each')
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--resume', type=Path, help='an earlier output folder: its policy and lineages')
    ppo_arguments(parser)
    parser.add_argument('--stretch', type=float, default=C.Config.stretch)
    parser.add_argument('--slack', type=int, default=C.Config.slack)
    parser.add_argument('--spawn-share', type=float, default=C.Config.spawn_share)
    parser.add_argument('--shaping', type=float, default=C.Config.shaping)
    parser.add_argument('--no-goals', action='store_true',
                        help='no goal layer: phi measures the nearest target throughout')
    parser.add_argument('--goal-explore', type=float, default=0.1,
                        help='share of goal choices drawn uniformly from the standing targets')
    parser.add_argument('--frontier-share', type=float, default=C.Config.frontier_share,
                        help='share of episodes started at frontier arrivals')
    parser.add_argument('--frontier-cap', type=int, default=512, help='frontier entries kept, by promised completion')
    parser.add_argument('--frontier-temperature', type=float, default=45.0,
                        help='ticks of promised completion per e-fold of sampling weight')
    args = parser.parse_args(argv)
    require(not args.output.exists() or not any(args.output.iterdir()), 'preserve existing training output')
    args.output.mkdir(parents=True, exist_ok=True)

    origin = R.open_start(args.case)
    config = C.Config(case=str(args.case), executable=str((args.build_dir / 'scene-start-probe').resolve()),
                      asset_root=str(args.asset_root.resolve()), stretch=args.stretch, slack=args.slack,
                      spawn_share=args.spawn_share, shaping=args.shaping, goals=not args.no_goals,
                      frontier_share=args.frontier_share)
    book = Book(config, args.frontier_cap, args.frontier_temperature)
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
    model = networks(tuple(args.hidden), args.goal_explore)
    if args.resume:
        checkpoint = torch.load(args.resume / 'policy.pt', weights_only=False)
        require((checkpoint['actions'], checkpoint['observation']) == (C.ACTION_SCHEMA, C.OBSERVATION_SCHEMA),
                'the checkpoint was trained on another action or observation schema')
        model.load_state_dict(checkpoint['model'])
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
                    'goal_explore': args.goal_explore,
                    'executable_sha256': session.executable_sha256, 'frames': frames}, args.output / 'policy.pt')

    started, decisions = time.perf_counter(), 0
    observation = torch.from_numpy(shards.observations)
    motion = torch.from_numpy(shards.motions)
    try:
        for iteration in range(args.iterations):
            if time.perf_counter() - started > args.hours * 3600:
                break
            store, finished, found, observation, motion, rollout_seconds = rollout(model, shards, steps, observation, motion)
            decisions += steps * count
            losses = update(model, optim, store, observation, motion, args)

            # The shortest verified completion per lineage becomes that lineage.
            adopted = []
            for index in range(len(lineages)):
                faster = sorted((f for f in finished if f['route'] and f['lineage'] == index), key=lambda f: f['end'])
                for candidate in faster[:3]:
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
                           'ticks': result.ticks, 'frames': result.match_frames, 'order': candidate['order'],
                           'frontier': candidate['frontier'],
                           'decisions': decisions,
                           'seconds': round(time.perf_counter() - started, 1)}
                    improvements.write(json.dumps(row) + '\n')
                    improvements.flush()
                    adopted.append(row)
                    break

            promise = None
            if args.frontier_share:
                book.merge(found)
                *ranked, promise = book.rank(model, min(len(text) for text in lineages) // 16)
                shards.rank(*ranked)

            spawn = [f for f in finished if f['start'] == 0]
            mean = lambda values: round(float(np.mean(values)), 4) if len(values) else None
            row = {'iteration': iteration, 'decisions': decisions, 'seconds': round(time.perf_counter() - started, 1),
                   'rollout_rate': round(steps * count / rollout_seconds), 'episodes': len(finished),
                   'completed': mean([f['completed'] for f in finished]), 'death': mean([f['death'] for f in finished]),
                   'return': mean([f['return'] for f in finished]), 'broken': mean([f['broken'] for f in finished]),
                   'beat': sum(f['route'] is not None for f in finished),
                   'spawn_episodes': len(spawn), 'spawn_completed': mean([f['completed'] for f in spawn]),
                   'spawn_best': min((f['end'] for f in spawn if f['completed']), default=None),
                   'spawn_order': min(((f['end'], f['order']) for f in spawn if f['completed']), default=(None, None))[1],
                   'frames': list(frames), 'adopted': adopted,
                   'frontier': len(book.entries), 'frontier_live': len(book.sent),
                   'frontier_promise': promise and round(promise),
                   'frontier_episodes': sum(f['frontier'] for f in finished),
                   'frontier_beat': sum(f['route'] is not None and f['frontier'] for f in finished),
                   'policy_loss': mean([l[0] for l in losses]), 'value_loss': mean([l[1] for l in losses]),
                   'entropy': mean([l[2] for l in losses]), 'goal_entropy': mean([l[3] for l in losses])}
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
