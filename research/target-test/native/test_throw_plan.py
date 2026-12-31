#!/usr/bin/env python3
"""throw_plan: on an open floor with one target beside the fighter and two far off, the far two are taken by the one throw that breaks both and
the near one gone to; without that throw they are walked to; and the end waits for what is in the air. A search held to the plan prices the
two by that throw's places alone."""
import json
import math

import frame_beam as F
import geometry as G
import throw_plan as P
import throw_survey as T

SWORD, TURNIP = 13, 100


def main():
    targets = {0: (-40.0, 20.0), 1: (180.0, 20.0), 2: (190.0, 40.0)}
    field = G.Field([(-200.0, 0.0, 200.0, 0.0, 1, 0, 1)], {slot: [place] for slot, place in targets.items()})
    both = {SWORD: [(8.0, 2.0, True, {1: 60, 2: 90}), (12.0, 2.0, True, {1: 58, 2: 88}), (100.0, 2.0, True, {1: 5})], TURNIP: [(8.0, 2.0, True, {1: 70})]}
    dear = {SWORD: 30, TURNIP: 30}
    best = P.plans(field, targets, both, dear, (0.0, 2.0), 84, 3)
    first = best[0]
    assert [throw['targets'] for throw in first['throws']] == [[1, 2]] and first['throws'][0]['item'] == SWORD, first
    assert set(first['order']) == {0, 1, 2} and first['breaks'] == sorted(first['breaks'])
    # 30 for the pull, the throw at once and 88 or 90 of flight, and the near target gone to meanwhile.
    assert 84 + 30 + 88 <= first['ticks'] <= 84 + 30 + 100, first['ticks']
    assert sorted(map(tuple, (place[:2] for place in first['throws'][0]['places']))) == [(8.0, 2.0), (12.0, 2.0)], 'every like throw about there'
    walked = P.plans(field, targets, {SWORD: both[SWORD][2:]}, dear, (0.0, 2.0), 84, 1)[0]
    assert walked['ticks'] > first['ticks'] + 20, (walked['ticks'], first['ticks'])
    assert len({tuple(plan['order']) for plan in best}) == len(best) and [plan['ticks'] for plan in best] == sorted(plan['ticks'] for plan in best)
    json.dumps(best)
    # A climb is dear the way it is climbed, whichever end the ways are reckoned from.
    low, high = field.open_cell(0.0, 2.0), field.open_cell(0.0, 60.0)
    up, down = P.flood(field, [(low, 0.0)], 1.0, True)[high], P.flood(field, [(high, 0.0)], 1.0, True)[low]
    assert up > down and math.isclose(P.flood(field, [(high, 0.0)], 1.0, False)[low], up) and math.isclose(P.flood(field, [(low, 0.0)], 1.0, False)[high], down)
    # What the survey keeps for it: a set of targets from a place, by the throw that has the last of them soonest, and none that move.
    rows = [(240, 8.0, 0.0, True, 1, 0.0, 'A', {0: 30, 1: 50}), (240, 8.4, 0.0, True, 1, 0.0, 'Z', {0: 40, 1: 44}), (240, 8.0, 0.0, True, 1, 0.0, 'A', {0: 9})]
    assert T.volleys(rows, set()) == [(8.0, 0.0, True, {0: 9}), (8.4, 0.0, True, {0: 40, 1: 44})]
    assert T.volleys(rows, {1}) == [(8.0, 0.0, True, {0: 9})]
    # A planned throw stands in the place of every other for its targets, and leaves the rest as they were.
    items = {SWORD: {'still': {0: [(1.0, 0.0, 5)], 1: [(100.0, 2.0, 5)]}}, TURNIP: {'still': {1: [(8.0, 2.0, 70)], 2: [(8.0, 2.0, 71)]}}}
    held = F.planned_throws(items, json.loads(json.dumps(first))['throws'])
    assert held[SWORD]['still'] == {0: [(1.0, 0.0, 5)], 1: [(8.0, 2.0, 60), (12.0, 2.0, 58)], 2: [(8.0, 2.0, 90), (12.0, 2.0, 88)]}, held
    assert held[TURNIP]['still'] == {1: [], 2: []} and items[TURNIP]['still'][1], 'and the survey itself untouched'
    print(json.dumps({'passed': True, 'ticks': first['ticks'], 'walked': walked['ticks']}))


if __name__ == '__main__':
    main()
