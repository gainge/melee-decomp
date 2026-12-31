"""How far every place and every climb left is from a target: the table under geometry.Field.climbed.

The distances are those of the shortest way over the steps geometry.py describes, and there is one answer to
that whatever order the steps are taken in: this takes all states of about one distance together, in arrays, where
a queue of single states (test_climbing.plain, which says the same rules one at a time) is many times slower.
A course that moves has hundreds of these tables, and a search of it waits for them.
"""
import math

import numpy as np


def table(width, height, blocked, stands, sources, levels, strike, walled, launched, slow, leaps, cell_size, upward):
    """[jumps made off walls, cell, climb left] as one flat array of doubles. `sources` is [(state, distance)] to
    begin from; the rest is as in geometry.Field._climb."""
    size, top, across = width * height * levels, levels - 1, width * height
    distance = np.full(size * (len(walled) + 1), np.inf)
    blocked, stands = np.frombuffer(bytes(blocked), np.uint8).astype(bool), np.frombuffer(bytes(stands), np.uint8).astype(bool)
    grid = np.pad(blocked.reshape(height, width), 1, constant_values=False)
    # Open cells with a wall beside them: a blocked cell to a side, and another over or under that.
    beside = np.zeros((height, width), bool)
    for side in (0, 2):
        wall = grid[1:-1, side:side + width]
        beside |= wall & (grid[:-2, side:side + width] | grid[2:, side:side + width])
    beside = beside.ravel() & ~blocked
    dear = np.array([slow[2] if level <= strike else slow[1] if level <= strike + slow[0] else 1.0 for level in range(levels + 1)])
    moves = []
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            if di or dj:
                # By the climb left before the step: a step up is as dear as the climb it is taken from.
                cost = np.array([cell_size * math.hypot(di, dj * (upward if dj < 0 else 1.0))] * (levels + 1))
                if dj < 0:
                    cost = np.array([cell_size * math.hypot(di, upward * dear[level]) if dear[level] != 1.0 else cost[level] for level in range(levels + 1)])
                    if slow[3]:
                        cost[strike] += slow[3]
                moves.append((di, dj, cost))
    # A step's cells are where they may be come from, worked out once for each of the eight.
    columns, rows = np.arange(across) % width, np.arange(across) // width
    steps = []
    for di, dj, cost in moves:
        i, j = columns + di, rows + dj
        good = (i >= 0) & (i < width) & (j >= 0) & (j < height)
        neighbour = np.where(good, j * width + i, 0)
        good &= ~blocked[neighbour]
        if di and dj:
            good &= ~blocked[np.where(good, rows * width + i, 0)] & ~blocked[np.where(good, j * width + columns, 0)]
        steps.append((good, di + dj * width, dj < 0, cost))
    thrown = np.zeros(across, bool)
    thrown[list(leaps)] = True

    waiting = {}

    def reach(at, value):
        better = value < distance[at]
        at, value = at[better], value[better]
        if len(at):
            np.minimum.at(distance, at, value)
            kind = (value // cell_size).astype(np.int64)
            low, high = int(kind.min()), int(kind.max())
            for bucket in range(low, high + 1) if high > low else (low,):
                some = at[kind == bucket] if high > low else at
                if len(some):
                    waiting.setdefault(bucket, []).append(some)

    if sources:
        at, value = zip(*sources)
        reach(np.array(at, np.int64), np.array(value, float))
    mark = np.zeros(len(distance), bool)
    while waiting:
        now = min(waiting)
        states = np.concatenate(waiting.pop(now))
        d = distance[states]
        # Those since come to sooner were gone on from there. Each once.
        states = states[(d // cell_size).astype(np.int64) == now]
        mark[states] = True
        if len(states) > len(mark) // 64:
            states = np.flatnonzero(mark)
        else:
            states = np.unique(states)
        mark[states] = False
        d = distance[states]
        used, state = np.divmod(states, size)
        cell, left = np.divmod(state, levels)
        base = states - left                    # the state's block of climbs left
        for index in np.flatnonzero(thrown[cell]).tolist() if leaps else ():
            # Thrown, the fighter keeps what it had left of its climb.
            for touched, cost in leaps[int(cell[index])]:
                reach(np.array([used[index] * size + touched * levels + left[index]]), np.array([d[index] + cost]))
        on = np.flatnonzero((left == top) & (used == 0) & stands[cell])
        if len(on):
            # Standing gives the whole climb back, and the walls' jumps.
            for block in range(len(walled) + 1):
                reach((block * size + cell[on, None] * levels + np.arange(levels)).ravel(), np.repeat(d[on], levels))
        if launched:
            off = np.flatnonzero((used > 0) & (left + strike <= top))
            i, j = columns[cell[off]], rows[cell[off]]
            for out, rise, contact in launched if len(off) else ():
                for side in (-1, 1):
                    oi, oj, mj = i - side * out, j - rise, j - rise + contact
                    good = (oi >= 0) & (oi < width) & (oj >= 0) & (mj >= 0) & (mj < height) & (i + side >= 0) & (i + side < width)
                    good[good] = blocked[(mj * width + i + side)[good]] & ~blocked[(mj * width + i)[good]] & ~blocked[(oj * width + oi)[good]]
                    some = off[good]
                    reach((used[some] - 1) * size + (oj * width + oi)[good] * levels + left[some] + strike, d[some] + cell_size * (out + rise * upward))
        if walled:
            for made, gave in enumerate(walled, 1):
                # From before this jump off the wall to after it: the climb it gave, up to the whole.
                some = np.flatnonzero((used == made) & beside[cell])
                if len(some):
                    before = (made - 1) * size + cell[some] * levels
                    enough = left[some] >= gave
                    reach((before + left[some] - gave)[enough], d[some][enough])
                    full, less = left[some] == top, np.arange(max(0, top - gave + 1), levels)
                    reach((before[full, None] + less).ravel(), np.repeat(d[some][full], len(less)))
        for good, offset, rises, cost in steps:
            some = good[cell] & (left < top) if rises else good[cell]
            before = left[some] + rises
            reach(base[some] + offset * levels + before, d[some] + cost[before])
    return distance
