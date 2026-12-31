"""Take a route that works and look for a better way through one stretch of it after another.

A stretch begins at some tick of the route and has one to four targets in it. They are searched
for afresh (`lab.reach`), in any order, what is found is trimmed (`lab.trim`), and the rest of the route is played from each of those with small changes (`lab.along`). What does
not fit on to the rest is taken on through the targets after, for as long as it is not behind. A better route is trimmed as
`tweak` does and is the route from then on.

    ./btt search fox@peach --strategy rework --route R --minutes 10

It keeps the way round the course that it is given but for neighbours changing places, so it
is worth most on a route whose order is right. It goes on for as long as it is let, says
which stretches it bettered, and its gains come further apart and do not stop at once.
"""
import random
import time

import tweak


def arguments(parser):
    parser.add_argument('--seed', type=int, default=0, help='of its own dice: which stretches, and how each is searched')
    parser.add_argument('--most', type=int, default=4, help='targets in a stretch, at most')
    parser.add_argument('--behind', type=int, default=3, help='ticks behind the route at which a way is given up')
    parser.add_argument('--from-tick', type=int, default=0, help='leave the route as it is before this tick')


def search(lab, args, best):
    if best is None:
        raise SystemExit('rework needs a route to start from: --route FILE')
    if lab.check(best).remaining_targets:
        raise SystemExit('rework betters a route that breaks all ten targets, and this one does not')
    rng, pads, tries, began = random.Random(args.seed), tuple(best), 0, time.monotonic()
    said, gained = began, 0.0
    while True:
        trace, breaks = lab.trace(pads), lab.breaks(pads)
        order, soonest = list(breaks), max(breaks.values())
        while True:
            if time.monotonic() - said > 30:
                said = time.monotonic()
                print(f'{(said - began) / 60:6.1f} min  {tries} stretches tried, the last gain at {gained / 60:.1f} min', flush=True)
            tries += 1
            found = stretch(lab, rng, args, pads, trace, breaks, order)
            if found is None:
                continue
            through, targets = found
            tick = max(lab.breaks(through).values())
            if tick < soonest:
                gained = time.monotonic() - began
                print(f'{(time.monotonic() - began) / 60:6.1f} min  {soonest - tick} ticks from the way through {targets} (try {tries})', flush=True)
                yield through
                while (better := tweak.shorter(lab, rng, through, 400, batches=6)) is not None:
                    through = better
                    yield through
            # One that is no slower is another place to look from.
            pads = through
            break


def stretch(lab, rng, args, pads, trace, breaks, order):
    """One way through the route from some tick of it: (a route no slower than this one, the targets that
    were searched for afresh), or None when it falls behind."""
    first = rng.randrange(len(order))
    if breaks[order[first]] <= max(args.from_tick, lab.begin.tick):
        return None
    # From where the one before broke, or a while to either side of it.
    before = breaks[order[first - 1]] if first else lab.begin.tick
    begin = rng.choice([before, before + rng.randint(0, max(0, breaks[order[first]] - before - 10)), before - rng.randint(0, 40)])
    base = lab.play(pads[:max(begin, args.from_tick, lab.begin.tick)])
    left = [target for target in order if target not in base.broken]
    fresh, kept, ends = [], [base], [base]
    try:
        hold = rng.choice([3, 4, 4, 5])
        # Some moves left out, for otherwise the same stretch is the same search.
        moves = [move for move in lab.presses(hold) if rng.random() < 0.85]
        width = rng.choice([60, 120, 240])
        while left:
            # Enough of them to be through what the stretch began in.
            some = max(rng.randint(1, args.most), sum(target not in fresh and breaks[target] <= base.tick + 20 for target in left))
            targets, left = left[:some], left[some:]
            last = max(breaks[target] for target in targets)
            ends = lab.reach(ends, targets, toward=lab.way(*targets, then=left[0] if left else None, each=len(targets) > 1),
                             moves=moves, width=width, spare=8, seconds=20, ticks=last - min(end.tick for end in ends) + 6 * hold)
            kept += ends
            fresh += targets
            if not ends:
                return None
            if ends[0].tick > last + args.behind + 2 * hold:
                return None
            # Those far behind the first are not trimmed into the lead; a long way from its beginning is dear to play.
            ends = lab.trim([end for end in ends if end.tick <= ends[0].tick + hold][:12], base, tries=40, seed=rng.random(), seconds=4)
            kept += ends
            if ends[0].tick > last + args.behind:
                return None
            wins = ends if not left else lab.along(ends, pads, tries=40, width=24, seconds=6)
            kept += wins
            routes = [state.pads for state in wins if state.won and max(lab.breaks(state).values()) <= max(breaks.values())]
            if routes:
                return min(routes, key=lambda route: max(lab.breaks(route).values())), fresh
        return None
    finally:
        lab.free(*kept)
