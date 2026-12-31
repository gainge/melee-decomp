"""Take a route that works and shorten it, a small change at a time.

Each try drops, repeats or changes a few inputs somewhere in the route, and is kept if the
route still clears the course and does it sooner. Give it a route with --route; it goes
on for as long as it is let.

It cannot find another way round the course, only a tidier run of the one it is given.
"""
import random


def arguments(parser):
    parser.add_argument('--seed', type=int, default=0, help='of its own dice: the same seed makes the same tries')
    parser.add_argument('--batch', type=int, default=400, help='tries made at once')


def changed(rng, pads, tick):
    """The route from `tick` on, one thing about it different."""
    rest = list(pads[tick:])
    span = rng.randint(1, min(6, len(rest)))
    kind = rng.random()
    if kind < 0.55:
        del rest[:span]
    elif kind < 0.7:
        rest[:0] = [rest[0]] * rng.randint(1, 3)
    elif kind < 0.85:
        rest[:span] = [rng.choice(pads)] * span
    else:
        # Something done a little sooner: ticks taken out here and put back later.
        later = rng.randint(span, min(len(rest), span + 40))
        rest = rest[span:later] + [rest[min(later, len(rest) - 1)]] * span + rest[later:]
    return rest


def search(lab, args, best):
    if best is None:
        raise SystemExit('tweak needs a route to start from: --route FILE')
    rng, soonest = random.Random(args.seed), None
    pads = tuple(best)
    if lab.check(pads).remaining_targets:
        raise SystemExit('tweak shortens a route that breaks all ten targets, and this one does not')
    while True:
        # States along the route, so that a try costs only what follows the change.
        points = list(range(lab.begin.tick, len(pads) - 2, 10))
        along = lab.keep(lab.root, [pads[:tick] for tick in points])
        if soonest is None:
            soonest = lab.look(along[-1], [pads[points[-1]:]])[0].tick
        shorter = None
        while shorter is None:
            asks = {}
            for _ in range(args.batch):
                index = rng.randrange(len(points))
                asks.setdefault(index, []).append(changed(rng, pads, points[index]))
            for ends in lab.look_all([(along[index], tries) for index, tries in asks.items()]):
                for end in ends:
                    if end is not None and end.won and end.tick < soonest:
                        soonest, shorter = end.tick, end.pads
        yield shorter
        lab.free(*along)
        pads = shorter
