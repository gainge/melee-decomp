#!/usr/bin/env python3
"""Train a segment controller on one pairing while its table chains a route.

PPO over rl_tour's segments. Every iteration the table hands each worker a few
of its entries to start segments from, takes back the arrivals that reached a
key sooner, and cold-runs any that completed the course sooner than the best
route; the controller is trained on those same segments. Routes given with
--route seed the table with their break states and set the time to beat; with
none the table starts at the origin alone. With --demo-share the same routes
are demonstrations: that share of segments starts partway along one of their
own segments, toward the target it broke. With --dig-share each worker keeps
archives (rl_tour's Dig) for a few entries and goals the table names, for
--dig-iterations each, and that share of its segments starts at their cells.

--manifest trains one controller on several courses at once, each with its own
table and workers: a JSON list of {"name", "case", "routes"}. The controller
then observes geometry (rl_tour's Config.geometry) and carries an embedding per
course, and a later run, on those courses or a new one, starts from it with
--policy. A course's route need not complete to seed its table and its
demonstrations; only a completing one sets a time to beat.

The output folder holds log.jsonl, improvements.jsonl, policy.pt, each course's
best route (routes/NAME.json, btt.route.v1), its table without the routes
(tables/NAME.json) and, every --table-every iterations, the whole table
(tables/NAME.full.json.gz). --resume takes such a folder: its controller, and
for each course it also holds, that course's table and best route. A run on one course without geometry also writes its best
route as lineage-0.json, rl_course_train's layout, so that trainer can continue
from it (--resume) to polish the route whole.
Routes written here are native predictions, not evidence.

  .venv/bin/python -B research/target-test/native/rl_tour_train.py \\
      --case research/target-test/local/phase5/gx-cal-01-case/case.json \\
      --route research/target-test/local/routes/ev4-gx-transition-s5603/route.json \\
      --build-dir build/host-09/native-gate --output research/target-test/local/tour/gx-01 --hours 2
"""
from __future__ import annotations

import argparse
import dataclasses
from dataclasses import dataclass
import gzip
import json
import math
from pathlib import Path
import random
import signal
import time

import numpy as np

import route as R
import rl_course as C
import rl_course_train as T
import rl_tour as U
import sim as S
from dtm_intake import ROOT, require


@dataclass
class Course:
    name: str
    index: int
    origin: R.Origin
    session: R.RouteSession
    config: U.Config
    table: U.Table
    routes: list                    # (route hex, segments) per seed route
    best: tuple = None              # (ticks, frames, route hex)
    order: tuple = ()               # the targets in the order the best route breaks them
    pool: dict = None               # per order of the targets, the soonest route kept: (ticks, route hex)
    world: S.World = None           # a world without geometry, to walk routes in
    walked: dict = None             # per kept route walked, the tick each of its segments begins at
    workers: tuple = ()


def open_course(row, index, args):
    """A course of the manifest: its session, its table seeded by its routes (and
    an earlier run's table for it) and the best completing route."""
    case = R.start_argument(row['case'])
    origin = R.open_start(case)
    config = U.Config(case=str(case), executable=str((args.build_dir / 'scene-start-probe').resolve()),
                      asset_root=str(args.asset_root.resolve()), horizon=args.horizon, shaping=args.shaping,
                      demo_share=args.demo_share, geometry=args.geometry, course=index,
                      dig_share=args.dig_share, follow_share=args.follow_share, order_share=args.order_share, hop_share=args.hop_share, teach_share=args.teach_share, track_ticks=args.track_ticks)
    session = R.RouteSession(config.executable, config.asset_root, origin)
    course = Course(row['name'], index, origin, session, config, None, [])
    with S.World(session, ticks=config.track_ticks, calibrate=False, geometry=args.geometry) as world:
        if world.guide is not None:
            U.GUIDES[config.case, config.track_ticks] = world.guide
        course.table = U.Table(sorted(world.track[0]))
        course.table.offer(U.arrival(world, dict(world.root.state, break_order='0'), ()))
        earlier = args.resume / 'routes' / f"{row['name']}.json" if args.resume else None
        for path in [*row['routes'], *([earlier] if earlier is not None and earlier.is_file() else [])]:
            text = T.load_pads(Path(path), origin)
            seeds = list(U.arrivals_along(world, C.pads_of(text)))
            if not seeds:
                continue
            course.routes.append((text, U.segments_of(seeds)))
            for seed in seeds:
                course.table.offer(seed)
            result = T.verified(session, text)
            if result is not None and (course.best is None or result.ticks < course.best[0]):
                course.best, course.order = (result.ticks, result.match_frames, text), tuple(seeds[-1]['order'])
    course.pool = {}
    if course.best is not None:
        course.table.best = course.best[0]
        course.pool[course.order] = (course.best[0], course.best[2])
    earlier = args.resume / 'routes' / f"{row['name']}.pool.json" if args.resume else None
    if earlier is not None and earlier.is_file():
        for order, ticks, text in json.loads(earlier.read_text()):
            if ticks < course.pool.get(tuple(order), (R.MAX_TICKS,))[0] and T.verified(session, text) is not None:
                course.pool[tuple(order)] = (ticks, text)
    earlier = args.resume / 'tables' / f"{row['name']}.full.json.gz" if args.resume else None
    if earlier is not None and earlier.is_file():
        with S.World(session, ticks=config.track_ticks, calibrate=False, geometry=False) as world:
            def key_of(entry):
                with world.root.keep(C.pads_of(entry['route'])) as there:
                    return U.key_of(there.state)
            course.table.restore(json.loads(gzip.decompress(earlier.read_bytes())), key_of)
    course.world, course.walked = S.World(session, ticks=config.track_ticks, calibrate=False, geometry=False), {}
    if args.require:
        # A run held to a kind of order starts from the soonest route of that kind it is given, or from none.
        kept = sorted((ticks, order, text) for order, (ticks, text) in course.pool.items() if allowed(order, args.require))
        course.best, course.order = None, ()
        if kept:
            ticks, course.order, text = kept[0]
            course.best = (ticks, T.verified(session, text).match_frames, text)
        course.table.best = course.best and course.best[0]
    if args.geometry and course.best is not None:
        # The workers' guide follows the best route's own breaks, and so sees what they open.
        with course.world.root.keep() as walker:
            U.GUIDES[config.case, config.track_ticks] = S.Guide.along(
                walker, C.pads_of(course.best[2]), course.world.track, U.GUIDES[config.case, config.track_ticks])
    return course


def allowed(order, require):
    """Whether an order of the targets breaks each (a, b) of `require` in that turn."""
    return all(a in order and (b not in order or order.index(a) < order.index(b)) for a, b in require)


ENTRY = 90          # ticks of a route before a fighter can act, about; for weighing its first segment


def best_dig(course, rng, temperature, require=()):
    """A dig along a kept route: from where one of its segments begins, toward
    the one to three targets it breaks next. The route is drawn as the routes'
    turns are (by how near the best it has come) and the segment by its
    length: the longest stretches of a route are where it has most to give,
    and an order new to the pool is slow mostly in the one or two segments
    nothing has practised. What a dig finds reaches the end of the route
    through the segments that carry on from it."""
    if course.best is None or len(course.order) < 2:
        return None
    kept = [item for item in course.pool.items() if allowed(item[0], require)]
    order, (ticks, text) = rng.choices(kept, [math.exp(-(held - course.best[0]) / temperature) for _, (held, _) in kept])[0]
    if text not in course.walked:
        if len(course.walked) > 64:
            course.walked.clear()
        breaks = [found['tick'] for found in U.arrivals_along(course.world, C.pads_of(text))]
        course.walked[text] = [0] + breaks[:-1] + [ticks]
    starts = course.walked[text]
    # The first segment opens with the entry, when no input counts: that much of it nothing can shorten.
    lengths = [end - start for start, end in zip(starts, starts[1:])]
    lengths[0] = max(1, lengths[0] - ENTRY)
    k = rng.choices(range(len(lengths)), lengths)[0]
    goals = tuple(order[k:k + rng.choice((1, 2, 3))])
    return f'kept@{starts[k]}/{ticks}/{hash(text) & 0xffff:04x}', text[:16 * starts[k]], goals


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--case', type=R.start_argument, help="one course: its origin's case.json")
    parser.add_argument('--route', type=Path, action='append', default=[],
                        help="one course: a route whose break states seed the table")
    parser.add_argument('--manifest', type=Path, help='several courses: a JSON list of {"name", "case", "routes"}')
    parser.add_argument('--geometry', action='store_true',
                        help='observe the goal and surfaces relative to the fighter; implied by --manifest')
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--policy', type=Path, help='a policy.pt to start the controller from')
    parser.add_argument('--resume', type=Path, help="an earlier output folder: its controller, tables and best routes")
    parser.add_argument('--table-every', type=int, default=100, help='iterations between whole-table saves')
    T.ppo_arguments(parser)
    parser.add_argument('--horizon', type=int, default=U.Config.horizon)
    parser.add_argument('--demo-share', type=float, default=U.Config.demo_share,
                        help="share of segments started partway along a seed route's own segment")
    parser.add_argument('--shaping', type=float, default=U.Config.shaping)
    parser.add_argument('--dig-share', type=float, default=U.Config.dig_share,
                        help="share of segments started at a cell of one of the worker's digs")
    parser.add_argument('--follow-share', type=float, default=U.Config.follow_share,
                        help='share of segments from an entry that go on to a second goal in the same episode, so '
                             'the first break is also worth how it leaves the fighter for the next')
    parser.add_argument('--order-share', type=float, default=U.Config.order_share,
                        help="share of episodes that run a whole order of the table's from the origin")
    parser.add_argument('--teach-share', type=float, default=U.Config.teach_share,
                        help='share of episodes that replay the best route for the controller to imitate')
    parser.add_argument('--teach-coef', type=float, default=0.3, help="weight of the imitation of shown decisions")
    parser.add_argument('--require', type=lambda text: [tuple(int(slot) for slot in pair.split('<')) for pair in text.split(',')],
                        default=[], help='hold the run to orders that break A before B, as "5<0,5<2": its best route, the '
                                         'routes it keeps and the orders it runs are of that kind only, so an order '
                                         'that is not yet the quickest gets a whole run')
    parser.add_argument('--hop-share', type=float, default=U.Config.hop_share,
                        help='share of episodes that first race a kept route between two places it stands')
    parser.add_argument('--diggers', type=int, default=0,
                        help="workers per course given over to digs: nine segments in ten at their cells, one "
                             "decision in twenty at random. A dig shared with ordinary segments is too thin to "
                             "find what the same dig finds alone")
    parser.add_argument('--digs', type=int, default=2, help='pairs of entry and goal a worker digs at once')
    parser.add_argument('--pool-temperature', type=float, default=40.0,
                        help="ticks behind the best route per e-fold of a kept route's turns")
    parser.add_argument('--dig-best', type=float, default=0.5,
                        help="share of digs begun along a kept route, at one of its segments")
    parser.add_argument('--dig-iterations', type=int, default=60, help='iterations a worker keeps a dig')
    parser.add_argument('--track-ticks', type=int, default=U.Config.track_ticks,
                        help="ticks of the course each worker's world samples: the longest route and a horizon at "
                             "least; a course with moving geometry holds a guide field per sample")
    parser.add_argument('--per-worker', type=int, default=6, help='table entries a worker starts from per iteration')
    args = parser.parse_args(argv)
    require((args.case is None) != (args.manifest is None), 'give --case or --manifest')
    require(not args.output.exists() or not any(args.output.iterdir()), 'preserve existing training output')
    require(not (args.policy and args.resume), 'give --policy or --resume')
    if args.resume:
        args.policy = args.resume / 'policy.pt'
    args.geometry = args.geometry or args.manifest is not None
    rows = json.loads(args.manifest.read_text()) if args.manifest else \
        [{'name': 'course', 'case': str(args.case), 'routes': [str(path) for path in args.route]}]
    require(len({row['name'] for row in rows}) == len(rows) <= args.workers, 'course names are distinct, one worker each at least')
    schema = U.OBSERVATION_SCHEMA if args.geometry else C.OBSERVATION_SCHEMA
    width = len(U.OBSERVATION_NAMES) if args.geometry else len(C.OBSERVATION_NAMES)

    import torch
    # A controller trained on several courses keeps each one's embedding by name; a new course takes a new row.
    checkpoint, names = None, []
    if args.policy:
        checkpoint = torch.load(args.policy, weights_only=False)
        earlier = U.EARLIER_WIDTHS.get(checkpoint['observation']) if args.geometry else None
        require(checkpoint['actions'] == C.ACTION_SCHEMA and (checkpoint['observation'] == schema or earlier),
                'the checkpoint was trained on another action or observation schema')
        names = list(checkpoint.get('courses', []))
    known = len(names)
    names += [row['name'] for row in rows if row['name'] not in names] if args.geometry else []
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / 'routes').mkdir()
    (args.output / 'tables').mkdir()

    courses = [open_course(row, names.index(row['name']) if args.geometry else 0, args) for row in rows]
    owner = [courses[w % len(courses)] for w in range(args.workers)]
    for course in courses:
        course.workers = tuple(w for w in range(args.workers) if owner[w] is course)
    payloads = []
    for course in owner:
        initial = [(entry['id'], entry['tick'], entry['route'], {}) for entry in course.table.entries.values()
                   if not entry['complete']]
        payloads.append((initial, course.table.earliest(), course.routes if args.demo_share else []))
    rng = random.Random(args.seed)
    # Workers fork before torch starts its threads.
    configs = [dataclasses.replace(course.config, dig_share=0.9, dig_noise=0.05)
               if course.workers.index(w) < args.diggers else course.config for w, course in enumerate(owner)]
    shards = C.Shards(configs, payloads, args.workers, args.envs, args.seed, make=U.tour, each=True)

    torch.manual_seed(args.seed)
    model = T.networks(tuple(args.hidden), 0.0, width=width, courses=len(names))
    if checkpoint is not None:
        state = checkpoint['model']
        for key in [key for key in state if key.endswith('course.weight')]:
            # A course the checkpoint never saw starts from the mean of those it did.
            state[key] = torch.cat([state[key], state[key].mean(0, keepdim=True).expand(len(names) - known, -1)])
        if earlier:
            # Columns the checkpoint never saw start with no weight: the controller acts as it did until they earn one.
            for key in [key for key in state if key.endswith('trunk.0.weight')]:
                state[key] = torch.cat([state[key][:, :earlier], torch.zeros(len(state[key]), width - earlier),
                                        state[key][:, earlier:]], 1)
        model.load_state_dict(state)
    optim = torch.optim.Adam(model.parameters(), lr=args.lr, eps=1e-5)
    count, steps = shards.count, args.steps
    log, improvements = (args.output / 'log.jsonl').open('w'), (args.output / 'improvements.jsonl').open('w')
    log.write(json.dumps({'iteration': -1, 'args': {k: str(v) for k, v in vars(args).items()},
                          'executable_sha256': courses[0].session.executable_sha256,
                          'courses': {course.name: {'seeded': len(course.table.entries), 'routes': len(course.routes),
                                                    'workers': len(course.workers),
                                                    'best': course.best and {'ticks': course.best[0], 'frames': course.best[1]}}
                                      for course in courses},
                          'actions': C.ACTION_SCHEMA, 'observation': schema}) + '\n')

    def save(whole=False):
        torch.save({'schema': T.CHECKPOINT_SCHEMA, 'model': model.state_dict(), 'hidden': list(args.hidden),
                    'actions': C.ACTION_SCHEMA, 'observation': schema, 'courses': names,
                    'origin': courses[0].origin.id, 'goal_explore': 0.0,
                    'executable_sha256': courses[0].session.executable_sha256,
                    'frames': [course.best[1] for course in courses if course.best]}, args.output / 'policy.pt')
        for course in courses:
            if course.best is not None:
                text = json.dumps(R.Route(course.origin.id, C.pads_of(course.best[2])).to_json())
                (args.output / 'routes' / f'{course.name}.json').write_text(text)
                (args.output / 'routes' / f'{course.name}.pool.json').write_text(json.dumps(
                    [[list(order), ticks, route] for order, (ticks, route) in course.pool.items()]))
                if len(courses) == 1 and not args.geometry:
                    (args.output / 'lineage-0.json').write_text(text)
            (args.output / 'tables' / f'{course.name}.json').write_text(json.dumps(course.table.summary()))
            if whole:
                (args.output / 'tables' / f'{course.name}.full.json.gz').write_bytes(
                    gzip.compress(json.dumps(course.table.dump()).encode(), 3))

    # A run stopped from outside saves its tables on the way out; a shell's background job ignores SIGINT.
    def stop(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    mean = lambda values: round(float(np.mean(values)), 4) if len(values) else None
    started, decisions = time.perf_counter(), 0
    digging, dug = [(0, [])] * args.workers, []
    observation = torch.from_numpy(shards.observations)
    motion = torch.from_numpy(shards.motions)
    try:
        for iteration in range(args.iterations):
            if time.perf_counter() - started > args.hours * 3600:
                break
            store, finished, found, observation, motion, rollout_seconds = T.rollout(model, shards, steps, observation, motion)
            decisions += steps * count
            losses = T.update(model, optim, store, observation, motion, args)

            report, adopted, assignments = {}, [], [None] * args.workers
            for course in courses:
                table = course.table
                ended = [f for f in finished if owner[f['worker']] is course]
                arrived = [f for f in found if owner[f['worker']] is course]
                dropped = table.record(ended)
                taken = table.take(arrived)
                # The soonest completion, if it cold-runs, is the route to beat from here on.
                for candidate in sorted((f for f in arrived if f['complete'] and allowed(f.get('order', ()), args.require)),
                                        key=lambda f: f['tick'])[:3]:
                    if course.best is not None and candidate['tick'] >= course.best[0]:
                        break
                    result = T.verified(course.session, candidate['route'])
                    if result is None:
                        continue
                    course.best = (result.ticks, result.match_frames, candidate['route'])
                    course.order = tuple(candidate.get('order', course.order))
                    course.pool[course.order] = (result.ticks, candidate['route'])
                    table.best = result.ticks
                    adopted.append({'iteration': iteration, 'course': course.name, 'ticks': result.ticks,
                                    'frames': result.match_frames, 'via': candidate.get('via', ''), 'decisions': decisions,
                                    'seconds': round(time.perf_counter() - started, 1)})
                    improvements.write(json.dumps(adopted[-1]) + '\n')
                    improvements.flush()
                    break
                # The routes kept beside the best, one per order: an order that is not yet the quickest is
                # bettered against its own route, where against the best it would have to win in one go.
                checked = 0
                for candidate in sorted((f for f in arrived if f['complete'] and f.get('order')), key=lambda f: f['tick']):
                    order = tuple(candidate['order'])
                    worst = max((ticks for ticks, _ in course.pool.values()), default=R.MAX_TICKS)
                    limit = course.pool[order][0] if order in course.pool else worst if len(course.pool) >= U.POOL else R.MAX_TICKS
                    if candidate['tick'] >= limit or checked >= 6:
                        continue
                    checked += 1
                    result = T.verified(course.session, candidate['route'])
                    if result is not None:
                        course.pool[order] = (result.ticks, candidate['route'])
                        while len(course.pool) > U.POOL:
                            del course.pool[max(course.pool, key=lambda kept: course.pool[kept][0])]
                earliest = table.earliest()
                plan = ({(last, goal): table.edge(last, goal) for last in (C.NO_GOAL, *table.slots)
                         for goal in table.slots}, table.to_go()) if args.follow_share else None
                for w, entries in zip(course.workers, table.assignments(rng, len(course.workers), args.per_worker)):
                    if (args.dig_share or args.diggers) and iteration >= digging[w][0]:
                        pairs = {}
                        for _ in range(args.digs):
                            along = best_dig(course, rng, args.pool_temperature, args.require) if rng.random() < args.dig_best else None
                            if along is not None:
                                pairs[along[0], along[2]] = along
                                continue
                            pair = table.dig(rng, args.horizon)
                            if pair is not None:
                                pairs[pair[0]['id'], pair[1]] = (pair[0]['id'], pair[0]['route'], pair[1])
                        digging[w] = (iteration + args.dig_iterations, list(pairs.values()))
                    # Half the whole orders are the best route's own, to better it whole; half are the table's guesses.
                    orders = ()
                    if args.order_share or args.teach_share or args.hop_share:
                        # The best route's own order from its breaks, to better it whole; the same order with one
                        # target taken out and put in elsewhere, since a hard target is often only in the wrong
                        # place; and one of the table's guesses.
                        orders = []
                        if len(course.order) > 1:
                            kept = sorted((item for item in course.pool.items() if allowed(item[0], args.require)),
                                          key=lambda item: item[1][0])
                            for _ in range(30):
                                moved = list(rng.choice(kept)[0])
                                moved.insert(rng.randrange(len(moved)), moved.pop(rng.randrange(len(moved))))
                                if allowed(moved, args.require):
                                    break
                            # The best first (a worker's replays and joins are its), and twice as often; then a
                            # few of the others, drawn by how near the best they have come. An order new to
                            # the pool is far off at first and needs its turns to show what it is worth.
                            others = [item for item in kept if item[0] != course.order]
                            drawn = rng.choices(others, [math.exp(-(ticks - course.best[0]) / args.pool_temperature)
                                                         + 0.05 for _, (ticks, _) in others], k=4) if others else []
                            orders = [(course.best[2], list(course.order))] * 2 + [
                                (route, list(order)) for order, (_, route) in drawn] + [('', moved)] * 2
                        guess = next((order for order in (table.order(rng) for _ in range(30)) if allowed(order, args.require)), None)
                        if guess is not None:
                            orders.append(('', guess))
                    assignments[w] = (entries, earliest, digging[w][1], plan, orders)
                report[course.name] = {
                    'best_ticks': course.best and course.best[0], 'best_frames': course.best and course.best[1],
                    'episodes': len(ended), 'success': mean([f['success'] for f in ended if f['entry'] != U.DEMO]),
                    'demo_success': mean([f['success'] for f in ended if f['entry'] == U.DEMO]),
                    'demo_goals': {goal: mean([f['success'] for f in ended if f['entry'] == U.DEMO and f['goal'] == goal])
                                   for goal in sorted({f['goal'] for f in ended if f['entry'] == U.DEMO})},
                    'death': mean([f['death'] for f in ended]),
                    'segment_ticks': mean([f['ticks'] for f in ended if f['success']]),
                    'entries': len(table.entries), 'live': sum(len(rows) for rows in table.live().values()),
                    'taken': taken, 'dropped': dropped, 'levels': table.levels(),
                    'pool': sorted(ticks for ticks, _ in course.pool.values()),
                    'cell_success': mean([f['success'] for f in ended if f.get('cell')]),
                    # Hops made, and the mean of their time over their route's for the same stretch.
                    'hops': sum('hop' in f for f in ended), 'hop_pace': mean([f['hop'] for f in ended if 'hop' in f]),
                    # Per dig of the course's workers, as the iteration began: (goals, cells, quickest way).
                    'digs': [row[1:] for w in course.workers for row in (dug[w][1] if dug else [])],
                    'quickest': dict(sorted(table.quickest.items()))}
            dug = shards.call('assign', assignments)
            if adopted:
                save()

            row = {'iteration': iteration, 'decisions': decisions, 'seconds': round(time.perf_counter() - started, 1),
                   'rollout_rate': round(steps * count / rollout_seconds), 'return': mean([f['return'] for f in finished]),
                   'adopted': adopted, 'policy_loss': mean([l[0] for l in losses]),
                   'value_loss': mean([l[1] for l in losses]), 'entropy': mean([l[2] for l in losses])}
            # One course's figures stand at the top level; several are listed by name.
            row.update(report[courses[0].name] if len(courses) == 1 else {'courses': report})
            log.write(json.dumps(row) + '\n')
            log.flush()
            if iteration % args.checkpoint_every == 0:
                save(whole=iteration % args.table_every == 0 and iteration > 0)
    finally:
        save(whole=True)
        shards.close()
        for course in courses:
            course.world.close()
            course.session.close()
        log.close()
        improvements.close()


if __name__ == '__main__':
    main()
