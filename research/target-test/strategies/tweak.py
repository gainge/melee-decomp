"""Take a route that works and shorten it, a small change at a time.

Each try drops, repeats or changes a few inputs somewhere in the route, and is kept if the
route still clears the course and does it sooner. Give it a route with --route; it goes
on for as long as it is let, though what it finds it mostly finds in the first half minute.

It cannot find another way round the course, only a tidier run of the one it is given:
`rework` looks for another way through a stretch of it.
"""
import random

from lab import varied

EVERY = 10          # ticks between the states along a route that tries begin from


def arguments(parser):
    parser.add_argument('--seed', type=int, default=0, help='of its own dice: the same seed makes the same tries')
    parser.add_argument('--batch', type=int, default=400, help='tries made at once')


def shorter(lab, rng, pads, batch, batches=None):
    """The first way found to better a route that clears the course, or None in so many batches of tries."""
    # States along the route, so that a try costs only what follows the change.
    points = list(range(lab.begin.tick, len(pads) - 2, EVERY))
    along = lab.keep(lab.root, [pads[:tick] for tick in points])
    soonest, found = lab.look(along[-1], [pads[points[-1]:]])[0].tick, None
    while found is None and batches != 0:
        batches = batches and batches - 1
        asks = {}
        for _ in range(batch):
            index = rng.randrange(len(points))
            asks.setdefault(index, []).append(varied(rng, pads[points[index]:]))
        for ends in lab.look_all([(along[index], tries) for index, tries in asks.items()]):
            for end in ends:
                if end is not None and end.won and end.tick < soonest:
                    soonest, found = end.tick, end.pads
    lab.free(*along)
    return found


def search(lab, args, best):
    if best is None:
        raise SystemExit('tweak needs a route to start from: --route FILE')
    if lab.check(best).remaining_targets:
        raise SystemExit('tweak shortens a route that breaks all ten targets, and this one does not')
    rng, pads = random.Random(args.seed), tuple(best)
    while True:
        pads = shorter(lab, rng, pads, args.batch)
        yield pads
