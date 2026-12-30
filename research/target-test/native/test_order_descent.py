#!/usr/bin/env python3
"""order_descent's queues without the engine: the corpus of searches' logs gives each state of the course
(the targets down) the soonest tick any search had it and the order it broke them in; where one had the
base's first targets down sooner by another order, that order and the base's after is asked first of each
round of the queues, even when it is more than one move from the base; a different set of targets down
sooner is no comparison, and a state the base itself had soonest asks for nothing."""
import json
import sys
import tempfile
from pathlib import Path

import order_descent as D


def write(folder, name, order, stages):
    rows = [{'event': 'start', 'order': list(order)}] + [{'event': 'stage', 'stage': stage, 'tick': tick} for stage, tick in stages.items()]
    (folder / f'{name}.log.jsonl').write_text(''.join(json.dumps(row) + '\n' for row in rows))


def main():
    base = (0, 1, 2, 3, 4, 5)
    reached = {1: 50, 2: 90, 3: 130, 4: 170, 5: 210, 6: 250}
    with tempfile.TemporaryDirectory() as root:
        folder = Path(root)
        (folder / 'descent-01').mkdir()
        write(folder / 'descent-01', 'base-00', base, reached)
        # The base's first four down sooner by 2,0,3,1: four moves of the base, not a neighbour.
        write(folder, 'other', (2, 0, 3, 1, 5, 4), {1: 40, 2: 70, 3: 100, 4: 140, 5: 260})
        # A different two down sooner (0 and 5): no comparison with the base's 0 and 1.
        write(folder, 'apart', (0, 5, 1, 2, 3, 4), {1: 50, 2: 60})
        # The base's first three down later by another order: nothing to gain.
        write(folder, 'later', (1, 0, 2, 3, 4, 5), {1: 60, 2: 95, 3: 140})
        earliest = D.corpus([folder])
        assert earliest[frozenset(base[:4])] == (140, (2, 0, 3, 1)), earliest[frozenset(base[:4])]
        assert earliest[frozenset((0, 5))] == (60, (0, 5)), earliest
        sooner = D.known(base, reached, earliest)
        assert sooner == [(2, 0, 3, 1, 4, 5)], sooner
        assert all(other[:2] != (0, 5) for other in sooner), sooner
        # The base had its own states soonest: nothing asked.
        assert D.known(base, {stage: tick - 100 for stage, tick in reached.items()}, earliest) == []
    # Asked first of the queues, with the targets it disturbs, though no single move makes it.
    walk = (base, [50, 90, 130, 170, 210, 250], [(0.0, 0.0)] * 300, [{slot: (10.0 * slot, 0.0) for slot in base}] * 300)
    waiting = D.queue(base, walk, {base}, 0, sooner)
    assert waiting[0] == (0, 3, (2, 0, 3, 1, 4, 5), 'known'), waiting[:2]
    assert sum(1 for row in waiting if row[3] == 'known') == 1
    assert waiting[1][3] != 'known' and len(waiting) == len(D.neighbours(base)) + 1, waiting[1]
    # Without it, the queues are as they were.
    assert all(row[3] != 'known' for row in D.queue(base, walk, {base}, 0))
    # A fighter's throws have a queue of their own, one ask of each round.
    by = (*base[1:2], base[0], *base[2:])
    far = (base[-1], *base[:-1])
    asked = D.queue(base, (*walk, [far, by]), {base}, 0)
    assert [row[2] for row in asked if row[3] == 'thrown'][:1] == [far] and asked.index(next(row for row in asked if row[3] == 'thrown')) <= D.TURN, asked[:5]
    assert len({row[2] for row in asked}) == len(asked) == len(D.queue(base, walk, {base}, 0)), 'asked once each, and no other order'
    print(json.dumps({'corpus': True, 'known': True, 'queue': True, 'passed': True}))


if __name__ == '__main__':
    sys.exit(main())
