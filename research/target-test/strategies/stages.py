"""A way round the course in stages of a few targets, each searched wide and trimmed before the next.

A stage is some targets in any order. It is searched from all the ends of the one before, with moves of more than one
length (which finds the sooner way is not known beforehand), and what is found is trimmed together, so that
the next begins from many ends that are as soon as they can be. After the last it begins again, wider and with other
moves left out.

    ./btt search sheik@captain-falcon --strategy stages --stages 5,4,8/7,6,9/0,1/3,2 --minutes 5
    ./btt search captain-falcon@dr-mario --strategy stages --stages 9/@-57:-105/3/... --minutes 10

A stage @X:Y is a place to stand on the way, which is often what a search has to be told: where to land after a
target, what to climb from.

Without --stages the likeliest orders by `lab.legs` are cut in threes, one after another. That table is rough and an order
that reasons about the course is mostly better. With --route it goes on from --from-tick of a route, for what is left.
Two to four targets to a stage: more share the width too thinly, and one alone is broken without regard to the next.
"""
import random
import time

import tweak


def arguments(parser):
    parser.add_argument('--stages', help='targets by stage, as 5,4,8/7,6,9/0,1/3,2, and places to stand between them, as @-57:-105')
    parser.add_argument('--width', type=int, default=300, help='states kept a step, at first')
    parser.add_argument('--holds', default='4,5', help='ticks to a move: each is a search of its own')
    parser.add_argument('--ends', type=int, default=48, help='ends of a stage that the next begins from')
    parser.add_argument('--from-tick', type=int, default=0, help="with --route: keep the route's inputs before this tick")
    parser.add_argument('--seed', type=int, default=0, help='of its own dice')


def through(lab, starts, targets, then, width, holds, ends, rng, without):
    """Trimmed ends of a stage, the soonest first: from `starts`, with `targets` broken, and able to go on."""
    found, place = [], isinstance(targets, tuple)
    goals = [targets] if place else targets
    done = (lambda e: e.standing & e.near(*targets, 10)) if place else None
    for hold in holds:
        moves = [move for move in lab.presses(hold) if rng.random() >= without]
        some = lab.reach(starts, goals, done=done, toward=lab.way(*goals, then=then, each=len(goals) > 1), moves=moves, width=width,
                         ticks=140 * len(goals) + 80, spare=20, ends=ends, patience=160)
        if not some:
            print(f'            {targets} by {hold}s: {some.why}', flush=True)
            continue
        found += lab.trim(some, starts, done=done or (lambda e: (e.targets == 0) | (lab.short(e) == 0)), seconds=2 + len(goals) * 2)
        lab.free(*some)
    # Those far behind the first come to nothing.
    found.sort(key=lambda state: state.tick)
    kept = [state for state in found if state.tick <= found[0].tick + 16][:ends]
    lab.free(*(state for state in found if state not in kept))
    return kept


def search(lab, args, best):
    rng, began, width, holds = random.Random(args.seed), time.monotonic(), args.width, [int(hold) for hold in args.holds.split(',')]
    minutes = lambda: f'{(time.monotonic() - began) / 60:6.1f} min  '
    first = lab.play(best[:args.from_tick]) if best is not None and args.from_tick > lab.begin.tick else lab.begin
    left = [target for target in range(10) if target not in first.broken]
    if args.stages:
        plans = [[tuple(map(float, stage[1:].split(':'))) if stage.startswith('@') else [int(target) for target in stage.split(',')]
                  for stage in args.stages.split('/')]]
        if sorted(target for stage in plans[0] if isinstance(stage, list) for target in stage) != left:
            raise SystemExit(f'--stages has to have each of {left} once')
    else:
        plans = []
        legs = lab.legs(told=lambda target, row: print(f'{minutes()}measured the legs from {target}', flush=True))
        for _, order in lab.orders(60, legs):
            order = [target for target in order if target in left]
            plan = [order[at:at + 3] for at in range(0, len(order), 3)]
            if len(plan) > 1 and len(plan[-1]) == 1:
                plan[-2:] = [plan[-2] + plan[-1]]
            # Within a stage it finds its own order.
            if not any([set(stage) for stage in plan] == [set(stage) for stage in one] for one in plans):
                plans.append(plan)
        plans = plans[:8]
    soonest = max(lab.breaks(best).values()) if best is not None and not lab.check(best).remaining_targets else None
    fewest, again = 11, False
    while True:
        for plan in plans:
            starts = [first]
            for at, targets in enumerate(plan):
                then = None if at + 1 >= len(plan) else plan[at + 1] if isinstance(plan[at + 1], tuple) else plan[at + 1][0]
                ends = through(lab, starts, targets, then, width, holds, args.ends, rng, 0.08 if again else 0.0)
                lab.free(*(state for state in starts if state is not first))
                starts = ends
                if not ends:
                    break
                print(f'{minutes()}width {width}: {"/".join("@%g:%g" % stage if isinstance(stage, tuple) else ",".join(map(str, stage)) for stage in plan[:at + 1])} at tick {ends[0].tick}', flush=True)
                if ends[0].targets < fewest:
                    fewest = ends[0].targets
                    yield ends[0].pads
                if soonest is not None and ends[0].tick > soonest:
                    break
            pads = starts[0].pads if starts and starts[0].won else None
            lab.free(*starts)
            while pads is not None:
                yield pads
                soonest = min(soonest or 1 << 30, max(lab.breaks(pads).values()))
                pads = tweak.shorter(lab, rng, pads, 400, batches=8)
        width, again = int(width * 1.5), True
