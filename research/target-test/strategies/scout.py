"""From nothing to a planned route: which order of the targets, and a way through it.

It measures what every target costs from every other (`lab.legs`, kept for the next time), and
searches the whole course held to one order after another (`lab.tour`), the ones that adds up to least for
first. What a leg really took is its price from then on, so an order that turns on a leg that was dearer
than it looked falls back, and one never tried keeps its place. A search that can no longer come in
before the best is given up. Where no order is left that might, it begins again wider. Each route
is trimmed as `tweak` does.

    ./btt search sheik@captain-falcon --strategy scout --minutes 5

What it finds is a way round, and there is more to be had of one: `rework` looks for a better way
through each stretch of it.
"""
import random
import time

import numpy as np

import tweak


def arguments(parser):
    parser.add_argument('--width', type=int, default=150, help='states kept a step, at first')
    parser.add_argument('--seed', type=int, default=0, help='of its own dice: what is left out of each search')


def search(lab, args, best):
    rng, began, width = random.Random(args.seed), time.monotonic(), args.width
    minutes = lambda: f'{(time.monotonic() - began) / 60:6.1f} min  '
    legs = lab.legs(told=lambda target, row: print(f'{minutes()}measured the legs from {target}', flush=True))
    prices, taken, tried = {at: dict(row) for at, row in legs.items()}, set(), set()
    first, last, fewest, patience = lab.begin.tick, 1 << 30, 10, 1.5
    if best is not None and not lab.check(best).remaining_targets:
        last, fewest = max(lab.breaks(best).values()), 0
    while True:
        priced, order = next(((ticks, order) for ticks, order in lab.orders(400, prices) if order not in tried and first + 0.9 * ticks < last), (0, None))
        if order is None:
            width, patience, tried = int(width * 1.6), patience + 0.5, set()
            continue
        tried.add(order)
        # Trimming is worth some ticks, and a search that is further behind than that, or than its price by far, is over.
        limit, tour = first + min((last - first) * 1.06, patience * priced), lab.tour(order, prices)
        moves = [move for move in lab.presses(rng.choice([4, 4, 5])) if rng.random() < 0.9]
        ends = lab.reach(lab.begin, range(10), toward=lambda e: np.where(e.tick + 0.8 * tour(e) < limit, tour(e), np.inf), moves=moves,
                         width=width, ticks=int(limit) - first, spare=4)
        way = ends[0] if ends else lab.look(lab.root, [ends.nearest.pads])[0] if ends.nearest is not None else None
        if way is None:
            continue
        at, before, breaks = None, first, lab.breaks(way)
        for target, tick in breaks.items():
            # The first time it is taken a leg has the price it was taken at, and after that the least.
            took = tick - before
            prices.setdefault(at, {})[target] = min(took, prices[at].get(target, took)) if (at, target) in taken else took
            taken.add((at, target))
            at, before = target, tick
        if not ends:
            # What it was given up in costs at the least the time that went by.
            onward = next(target for target in order if target not in breaks)
            until = ends.front[0].tick if ends.front else before + 400
            prices.setdefault(at, {})[onward] = max(prices[at].get(onward, 0), until - before)
        print(f'{minutes()}width {width}: {",".join(map(str, order))} ' + (f'in at tick {before}' if ends else f'given up at {len(breaks)}, tick {way.tick}'), flush=True)
        if way.targets < fewest:
            fewest = way.targets
            yield way.pads
        trimming, pads = time.monotonic(), way.pads if ends else None
        while pads is not None:
            if (tick := max(lab.breaks(pads).values())) < last:
                last = tick
                yield pads
            pads = tweak.shorter(lab, rng, pads, 400, batches=5) if time.monotonic() - trimming < 5 else None
        lab.free(*ends)
