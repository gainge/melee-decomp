#!/usr/bin/env python3
"""Train a segment controller on one pairing while its table chains a route.

PPO over rl_tour's segments. Every iteration the table hands each worker a few
of its entries to start segments from, takes back the arrivals that reached a
key sooner, and cold-runs any that completed the course sooner than the best
route; the controller is trained on those same segments. Routes given with
--route seed the table with their break states and set the time to beat; with
none the table starts at the origin alone. With --demo-share the same routes
are demonstrations: that share of segments starts partway along one of their
own segments, toward the target it broke.

The output folder holds log.jsonl, improvements.jsonl, the best route as
lineage-0.json (btt.route.v1) and policy.pt, in rl_course_train's layout, so
that trainer can continue from it (--resume) to polish the route whole, and
table.json, the table's entries without their routes.
Routes written here are native predictions, not evidence.

  .venv/bin/python -B research/target-test/native/rl_tour_train.py \\
      --case research/target-test/local/phase5/gx-cal-01-case/case.json \\
      --route research/target-test/local/routes/ev4-gx-transition-s5603/route.json \\
      --build-dir build/host-09/native-gate --output research/target-test/local/tour/gx-01 --hours 2
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import random
import time

import numpy as np

import route as R
import rl_course as C
import rl_course_train as T
import rl_tour as U
import sim as S
from dtm_intake import ROOT, require


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--case', type=Path, required=True, help="the origin's case.json")
    parser.add_argument('--route', type=Path, action='append', default=[],
                        help='a completing route whose break states seed the table')
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--policy', type=Path, help='a policy.pt to start the controller from')
    T.ppo_arguments(parser)
    parser.add_argument('--horizon', type=int, default=U.Config.horizon)
    parser.add_argument('--demo-share', type=float, default=U.Config.demo_share,
                        help="share of segments started partway along a --route's own segment")
    parser.add_argument('--shaping', type=float, default=U.Config.shaping)
    parser.add_argument('--per-worker', type=int, default=6, help='table entries a worker starts from per iteration')
    args = parser.parse_args(argv)
    require(not args.output.exists() or not any(args.output.iterdir()), 'preserve existing training output')
    args.output.mkdir(parents=True, exist_ok=True)

    origin = R.Origin(args.case)
    config = U.Config(case=str(args.case.resolve()), executable=str((args.build_dir / 'scene-start-probe').resolve()),
                      asset_root=str(args.asset_root.resolve()), horizon=args.horizon, shaping=args.shaping,
                      demo_share=args.demo_share)
    session = R.RouteSession(config.executable, config.asset_root, origin)
    world = S.World(session, ticks=config.track_ticks, calibrate=False, geometry=False)
    table = U.Table(sorted(world.track[0]))
    table.offer(U.arrival(dict(world.root.state, break_order='0'), world.root.tick, ()) | {'key': U.ROOT_KEY})
    best, routes = None, []                     # (ticks, frames, route hex); (route hex, segments) per seed route
    for path in args.route:
        text = T.load_pads(path, origin)
        result = T.verified(session, text)
        require(result is not None, f'{path} does not complete on its last tick')
        seeds = list(U.arrivals_along(world, C.pads_of(text)))
        routes.append((text, U.segments_of(seeds)))
        for seed in seeds:
            table.offer(seed)
        if best is None or result.ticks < best[0]:
            best = (result.ticks, result.match_frames, text)
    world.close()
    if best is not None:
        table.best = best[0]
    rng = random.Random(args.seed)
    initial = [(entry['id'], entry['tick'], entry['route'], {}) for entry in table.entries.values() if not entry['complete']]
    # Workers fork before torch starts its threads.
    shards = C.Shards(config, (initial, table.earliest(), routes if args.demo_share else []),
                      args.workers, args.envs, args.seed, make=U.tour)

    import torch
    torch.manual_seed(args.seed)
    model = T.networks(tuple(args.hidden), 0.0)
    if args.policy:
        checkpoint = torch.load(args.policy, weights_only=False)
        require((checkpoint['actions'], checkpoint['observation']) == (C.ACTION_SCHEMA, C.OBSERVATION_SCHEMA),
                'the checkpoint was trained on another action or observation schema')
        model.load_state_dict(checkpoint['model'])
    optim = torch.optim.Adam(model.parameters(), lr=args.lr, eps=1e-5)
    count, steps = shards.count, args.steps
    log, improvements = (args.output / 'log.jsonl').open('w'), (args.output / 'improvements.jsonl').open('w')
    log.write(json.dumps({'iteration': -1, 'args': {k: str(v) for k, v in vars(args).items()},
                          'executable_sha256': session.executable_sha256, 'seeded': len(table.entries),
                          'best': best and {'ticks': best[0], 'frames': best[1]},
                          'actions': C.ACTION_SCHEMA, 'observation': C.OBSERVATION_SCHEMA}) + '\n')

    def save():
        torch.save({'schema': T.CHECKPOINT_SCHEMA, 'model': model.state_dict(), 'hidden': list(args.hidden),
                    'actions': C.ACTION_SCHEMA, 'observation': C.OBSERVATION_SCHEMA, 'origin': origin.id,
                    'goal_explore': 0.0, 'executable_sha256': session.executable_sha256,
                    'frames': [best[1]] if best else []}, args.output / 'policy.pt')
        if best is not None:
            (args.output / 'lineage-0.json').write_text(json.dumps(R.Route(origin.id, C.pads_of(best[2])).to_json()))
        (args.output / 'table.json').write_text(json.dumps(table.summary()))

    started, decisions = time.perf_counter(), 0
    observation = torch.from_numpy(shards.observations)
    motion = torch.from_numpy(shards.motions)
    try:
        for iteration in range(args.iterations):
            if time.perf_counter() - started > args.hours * 3600:
                break
            store, finished, found, observation, motion, rollout_seconds = T.rollout(model, shards, steps, observation, motion)
            decisions += steps * count
            losses = T.update(model, optim, store, observation, motion, args)

            dropped = table.record(finished)
            taken = table.take(found)
            # The soonest completion, if it cold-runs, is the route to beat from here on.
            adopted = None
            for candidate in sorted((f for f in found if f['complete']), key=lambda f: f['tick'])[:3]:
                if best is not None and candidate['tick'] >= best[0]:
                    break
                result = T.verified(session, candidate['route'])
                if result is None:
                    continue
                best = (result.ticks, result.match_frames, candidate['route'])
                table.best = result.ticks
                adopted = {'iteration': iteration, 'ticks': result.ticks, 'frames': result.match_frames,
                           'decisions': decisions, 'seconds': round(time.perf_counter() - started, 1)}
                improvements.write(json.dumps(adopted) + '\n')
                improvements.flush()
                save()
                break
            live = table.live()
            shards.call('assign', [(entries, table.earliest())
                                   for entries in table.assignments(rng, args.workers, args.per_worker)])

            mean = lambda values: round(float(np.mean(values)), 4) if len(values) else None
            row = {'iteration': iteration, 'decisions': decisions, 'seconds': round(time.perf_counter() - started, 1),
                   'rollout_rate': round(steps * count / rollout_seconds), 'episodes': len(finished),
                   'success': mean([f['success'] for f in finished if f['entry'] != U.DEMO]),
                   'demo_success': mean([f['success'] for f in finished if f['entry'] == U.DEMO]),
                   'death': mean([f['death'] for f in finished]),
                   'return': mean([f['return'] for f in finished]),
                   'segment_ticks': mean([f['ticks'] for f in finished if f['success']]),
                   'best_ticks': best and best[0], 'best_frames': best and best[1], 'adopted': adopted,
                   'entries': len(table.entries), 'live': sum(len(rows) for rows in live.values()),
                   'taken': taken, 'dropped': dropped, 'levels': table.levels(), 'quickest': dict(sorted(table.quickest.items())),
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
