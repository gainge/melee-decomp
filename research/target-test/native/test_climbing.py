"""The climbing distances (climbing.py) against the same rules followed one state at a time.

The courses here are made at random and small, with every rule in play: jumps off walls, moves launched at one,
climbs that cost more than others, throws and shots. The answers must be the same to the bit.
"""
import argparse
from array import array
import heapq
import json
import math
from pathlib import Path
import random

import numpy as np

import climbing
from geometry import CELL, UPWARD


def plain(width, height, blocked, stands, cells, levels, strike, shots, walled, launched, slow, leaps):
    """geometry.Field._climb's table by a queue of single states: the rules, as they are said there."""
    size, blocks = width * height * levels, len(walled) + 1
    distance = array('d', [math.inf]) * (size * blocks)
    queue = []
    for cell in cells:
        for left in range(strike, levels):
            distance[cell * levels + left] = 0.0
            queue.append((0.0, cell * levels + left))
        # After a jump off a wall the fighter can strike, whatever its climb left says of its special.
        for at in range(size + cell * levels, size * blocks, size):
            for left in range(levels):
                distance[at + left] = 0.0
                queue.append((0.0, at + left))
    for cell, cost in shots:
        # Whatever climb is left: the place is one a shot was fired from, not one to strike from.
        for at in range(cell * levels, size * blocks, size):
            for left in range(levels):
                if cost < distance[at + left]:
                    distance[at + left] = cost
                    queue.append((cost, at + left))
    heapq.heapify(queue)
    moves = [(di, dj, CELL * math.hypot(di, dj * (UPWARD if dj < 0 else 1.0)))
             for di in (-1, 0, 1) for dj in (-1, 0, 1) if di or dj]
    top = levels - 1
    # What a cell of climb costs by which of the fighter's climbs it is taken to be: its jumps first,
    # then the moves that leave it able to act, and its last move with what is left. A cell climbed
    # is as far as any other, and not as long: Mario's down special carries him eighteen units in
    # the time his jumps carry him ninety, and priced alike a way up by it was as good as one by a
    # wall, which a search then took at three times the ticks.
    dear = [slow[2] if level <= strike else slow[1] if level <= strike + slow[0] else 1.0 for level in range(levels + 1)]
    beside = bytearray(width * height)      # open cells with a wall beside them: a blocked cell to a side, and another over or under that
    for cell in range(width * height) if walled else ():
        i, j = cell % width, cell // width
        beside[cell] = not blocked[cell] and any(
            0 <= i + di < width and blocked[j * width + i + di] and any(
                0 <= j + dj < height and blocked[(j + dj) * width + i + di] for dj in (-1, 1)) for di in (-1, 1))

    def reach(at, d):
        if d < distance[at]:
            distance[at] = d
            heapq.heappush(queue, (d, at))

    while queue:
        d, state = heapq.heappop(queue)
        if d > distance[state]:
            continue
        used, state = divmod(state, size)
        cell, left = divmod(state, levels)
        for touched, cost in leaps.get(cell, ()):
            # Thrown, the fighter keeps what it had left of its climb.
            reach(used * size + touched * levels + left, d + cost)
        if left == top and not used and stands[cell]:
            # Standing gives the whole climb back, and the walls' jumps: from this cell with any climb
            # left and any of them made, it is as far.
            for at in range(cell * levels, size * blocks, size):
                for less in range(levels):
                    reach(at + less, d)
        for out, rise, contact in launched if used and left + strike <= top else ():
            # From where a move was begun away from the wall, its special unspent, to where it left
            # the fighter: beside the wall and `rise` cells up, having met the wall `contact` cells up.
            # The wall has only to be where the fighter meets it. It need not come down to where the move
            # is begun (one that begins over a ledge or a bevel is met only from the side, part way
            # up), nor go on up to where the jump off it carries the fighter: a short face of wall with
            # room beside it is enough.
            i, j = cell % width, cell // width
            for side in (-1, 1):
                oi, oj, mj = i - side * out, j - rise, j - rise + contact
                if (0 <= oi < width and 0 <= oj and 0 <= mj < height and 0 <= i + side < width
                        and blocked[mj * width + i + side] and not blocked[mj * width + i] and not blocked[oj * width + oi]):
                    reach((used - 1) * size + (oj * width + oi) * levels + left + strike, d + CELL * (out + rise * UPWARD))
        if used and beside[cell]:
            # From before this jump off the wall to after it: the climb it gave, up to the whole.
            gave, before = walled[used - 1], (used - 1) * size + cell * levels
            if left - gave >= 0:
                reach(before + left - gave, d)
            for less in range(max(0, top - gave + 1), levels) if left == top else ():
                reach(before + less, d)
        i, j = cell % width, cell // width
        for di, dj, step in moves:
            ni, nj = i + di, j + dj
            if not (0 <= ni < width and 0 <= nj < height):
                continue
            neighbour = nj * width + ni
            if blocked[neighbour] or (di and dj and (blocked[j * width + ni] or blocked[nj * width + i])):
                continue
            # From `neighbour` to `cell`: a step up spends a cell of climb, which it must have had.
            before = left + 1 if dj < 0 else left
            if before > top:
                continue
            if dj < 0 and dear[before] != 1.0:
                step = CELL * math.hypot(di, UPWARD * dear[before])
            if dj < 0 and before == strike and slow[3]:
                # Its last move begun: one that leaves it helpless holds it again where it lands, for
                # as long as that move's landing does. (A jump off a wall out of the move is a way of
                # its own, and is not charged for a landing it does not make.)
                step += slow[3]
            reach(used * size + neighbour * levels + before, d + step)
    return distance


def sources(cells, levels, strike, shots, size, blocks):
    out = {}
    for cell in cells:
        out.update((cell * levels + left, 0.0) for left in range(strike, levels))
        out.update((at + left, 0.0) for at in range(size + cell * levels, size * blocks, size) for left in range(levels))
    for cell, cost in shots:
        for at in range(cell * levels, size * blocks, size):
            for left in range(levels):
                out[at + left] = min(cost, out.get(at + left, math.inf))
    return list(out.items())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path)  # gate interface; no native process needed
    parser.add_argument('--asset-root', type=Path)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    compared = 0
    for seed in range(60):
        rng = random.Random(seed)
        width, height, levels = rng.randint(6, 22), rng.randint(6, 22), rng.randint(3, 12)
        across = width * height
        blocked = bytearray(rng.random() < 0.18 for _ in range(across))
        stands = bytearray(not blocked[cell] and (cell < width or bool(blocked[cell - width])) and rng.random() < 0.8 for cell in range(across))
        open_ = [cell for cell in range(across) if not blocked[cell]]
        strike = rng.randint(1, levels - 1)
        walled = tuple(rng.randint(1, levels) for _ in range(rng.choice([0, 1, 2])))
        launched = tuple((rng.randint(1, 3), rng.randint(1, 4), rng.randint(0, 3)) for _ in range(rng.choice([0, 2]))) if walled else ()
        slow = rng.choice([(0, 1.0, 1.0, 0.0), (rng.randint(0, 3), 1.37, 2.61, 17.3)])
        leaps = {rng.choice(open_): [(rng.choice(open_), rng.uniform(1, 40)) for _ in range(rng.randint(1, 2))] for _ in range(rng.choice([0, 3]))}
        shots = [(rng.choice(open_), rng.uniform(0, 60)) for _ in range(rng.choice([0, 3]))]
        cells = rng.sample(open_, 2)
        expected = plain(width, height, blocked, stands, cells, levels, strike, shots, walled, launched, slow, leaps)
        found = climbing.table(width, height, blocked, stands, sources(cells, levels, strike, shots, across * levels, len(walled) + 1), levels, strike,
                               walled, launched, slow, leaps, CELL, UPWARD)
        if not np.array_equal(np.array(expected), found):
            raise AssertionError(f'course {seed}: the two tables differ, first at {int(np.flatnonzero(np.array(expected) != found)[0])}')
        compared += int(np.isfinite(found).sum())
    if args.report:
        args.report.write_text(json.dumps({'passed': True, 'compared': compared}) + '\n')
    print(f'climbing: 60 courses, {compared:,} distances, the same to the bit')


if __name__ == '__main__':
    main()
