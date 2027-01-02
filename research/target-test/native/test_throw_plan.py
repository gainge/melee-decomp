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
    both = {SWORD: [(8.0, 2.0, True, {1: 60, 2: 90}, 'a'), (12.0, 2.0, True, {1: 58, 2: 88}, 'b'), (100.0, 2.0, True, {1: 5}, 'c')], TURNIP: [(8.0, 2.0, True, {1: 70}, 'd')]}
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
    # A sword that breaks 1 from beside the start and comes back there is thrown again at 2, for less than another pull; and what it
    # would have broken after it is taken back, it has not.
    twice = {SWORD: [(8.0, 2.0, True, {1: 18}, 'out'), (8.0, 2.0, True, {2: 45}, 'on')]}
    back = lambda asked: [[(ticks, 8.0 + (180.0 - 8.0) * (ticks if ticks <= 18 else max(0, 36 - ticks)) / 18.0, 4.0) for ticks in range(2, 200)] for _ in asked]
    pulled, caught = (P.plans(field, targets, twice, dear, (0.0, 2.0), 84, 1, paths=paths)[0] for paths in (None, back))
    assert [bool(throw['caught']) for throw in caught['throws']] == [False, True] and caught['ticks'] < pulled['ticks'], (caught, pulled)
    assert abs(caught['throws'][1]['caught'][0] - 8.0) <= 12.0
    away = lambda asked: [[(ticks, 500.0, 500.0) for ticks in range(2, 200)] for _ in asked]
    assert P.plans(field, targets, twice, dear, (0.0, 2.0), 84, 1, paths=away)[0]['ticks'] == pulled['ticks'], 'one that goes where none can follow is not caught'
    # A sword thrown up is long in coming down: in the meantime a turnip is pulled and thrown, and the sword taken out of the air and thrown on. Nothing is waited for.
    two = {SWORD: [(0.0, 2.0, True, {0: 30}, ('up', 'Z(0, 80)')), (0.0, 30.0, False, {2: 20}, ('on', 'Z(80, 0)'))], TURNIP: [(0.0, 10.0, False, {1: 50}, ('aside', 'A(-80, 0)'))]}
    apart = {0: (0.0, 100.0), 1: (-180.0, 20.0), 2: (180.0, 20.0)}
    open_ = G.Field([(-200.0, 0.0, 200.0, 0.0, 1, 0, 1)], {slot: [place] for slot, place in apart.items()})
    down = lambda asked: [[(ticks, 0.0, 100.0 - 1.0 * (ticks - 30)) for ticks in range(30, 125)] if how[0] == 'up' else [] for _, _, how in asked]
    meanwhile = P.plans(open_, apart, two, dear, (0.0, 2.0), 84, 1, paths=down, lift=60.0, cstick=True)[0]
    assert [(throw['item'], throw['targets'], bool(throw['caught'])) for throw in meanwhile['throws']] == [(SWORD, [0], False), (TURNIP, [1], False), (SWORD, [2], True)], meanwhile
    # The search is held to the order they are made sure of in: 1 is thrown at before 2, which falls first.
    far_off = P.plans(open_, apart, {SWORD: [(0.0, 2.0, True, {1: 300}, ('far', 'Z(-80, 0)'))]}, dear, (0.0, 2.0), 84, 1, lift=120.0)[0]
    assert far_off['order'][-1] == 1 and far_off['claims'][0] == 1, far_off
    assert meanwhile['ticks'] < P.plans(open_, apart, two, dear, (0.0, 2.0), 84, 1, lift=60.0)[0]['ticks']
    assert P.plans(open_, apart, {**two, 8: [(0.0, 10.0, False, {1: 55}, ('too', 'A(-80, 0)'))]}, {**dear, 8: 30}, (0.0, 2.0), 84, 1, paths=down, lift=60.0, cstick=True)[0]['throws'][1]['others'] == {SWORD: [], 8: [(0.0, 10.0, {1: 55})]}
    # Taking it out of the air she has one jump at the most to go up by: from 2 over the floor not to a throw 50 over it, and with two she would.
    lofty = {SWORD: [(0.0, 2.0, True, {0: 30}, ('up', 'Z(0, 80)')), (0.0, 52.0, False, {2: 20}, ('on', 'Z(80, 0)'))], TURNIP: [(0.0, 10.0, False, {1: 50}, ('aside', 'A(-80, 0)'))]}
    by = lambda jump: P.plans(open_, apart, lofty, {SWORD: 300, TURNIP: 30}, (0.0, 2.0), 84, 1, paths=down, lift=60.0, cstick=True, jump=jump)[0]['ticks']
    assert by(4.0) > by(60.0), 'she has to land with it first'
    # Thrown from a jump's height, it is what is left of the jumps that she has to climb by.
    start, up = open_.open_cell(0.0, 2.0), open_.open_cell(0.0, 30.0)
    tops = P.climbs(open_, [(start, 0.0)], 1.0, 60.0, 60.0)[1]
    assert P.remains(open_, tops, start, True) is None and 60.0 - 30.0 - 4.0 <= P.remains(open_, tops, up, False) <= 60.0 - 30.0 + 8.0, P.remains(open_, tops, up, False)
    # An item is not to be had out of the air within forty ticks of a press of A or Z, unless the C-stick made the throw, which a tilt it cannot.
    soon = lambda name, cstick: P.plans(field, targets, {SWORD: [(8.0, 2.0, True, {1: 18}, (name,)), (8.0, 2.0, True, {2: 45}, (name,))]}, dear, (0.0, 2.0), 84, 1, paths=back, cstick=cstick)[0]['ticks']
    assert soon('Z(0, 80)', False) == soon('Z(0, 40)', True) == soon('held Z(0, 80)', True) >= soon('Z(0, 80)', True) + 4, [soon(*one) for one in (('Z(0, 80)', False), ('Z(0, 80)', True))]
    # A target that moves is met where it is when the fighter can be there, and nothing is thrown at it.
    there = lambda near: {1: [(180.0, 20.0)] * near + [(20.0, 20.0)] * 200}
    early, late = (P.plans(field, targets, {SWORD: [(0.0, 2.0, True, {2: 60}, 'a')]}, dear, (0.0, 2.0), 84, 1, tracks=there(near))[0] for near in (0, 60))
    assert dict(zip(late['order'], late['breaks']))[1] > dict(zip(early['order'], early['breaks']))[1] + 20, (early, late)
    assert all(1 not in throw['targets'] for throw in P.plans(field, targets, both, dear, (0.0, 2.0), 84, 1, tracks=there(0))[0]['throws'])
    # And it runs out: a shelf a jump over the floor, and the height over the shelf that no jump from the floor comes to. Straight up, and by way of it.
    shelf = G.Field([(-200.0, 0.0, 200.0, 0.0, 1, 0, 1), (40.0, 40.0, 80.0, 40.0, 1, 0, 1)], {0: [(0.0, 90.0)]})
    start, high_ = shelf.open_cell(0.0, 2.0), shelf.open_cell(0.0, 80.0)
    free_, held_ = P.flood(shelf, [(start, 0.0)], 1.0, True)[high_], P.climbed(shelf, [(start, 0.0)], 1.0, 50.0, 50.0)[high_]
    assert held_ > free_ + 20 and math.isfinite(held_), (free_, held_)
    assert math.isinf(P.climbed(field, [(field.open_cell(0.0, 2.0), 0.0)], 1.0, 30.0, 30.0)[field.open_cell(0.0, 40.0)])
    assert math.isinf(P.climbed(field, [(field.open_cell(0.0, 30.0), 0.0)], 1.0, 20.0, 4.0)[field.open_cell(0.0, 38.0)]), 'its jumps spent in the air'
    # A target at the top of the fighter's jumps leaves it next to none to go on up with.
    tall = P.nearest(shelf, [high_], *(lambda going, tops: (going, going, tops))(*P.climbs(shelf, [(shelf.open_cell(60.0, 42.0), 0.0)], 1.0, 50.0, 50.0)), 50.0)
    assert math.isfinite(tall[0]) and 42.0 + 50.0 - 4.0 <= tall[1] <= 42.0 + 50.0 + 4.0, tall
    # A cell just over the jumps, which the shelf's own jumps come to later: thrown from by a dodge out of the one under it, with that one's climb left and not theirs.
    ticks_, tops_ = P.climbs(shelf, [(shelf.open_cell(-60.0, 2.0), 0.0)], 1.0, 50.0, 50.0)
    edge = next(cell for cell in (shelf.open_cell(-60.0, y) for y in range(40, 80, 2)) if tops_[cell] > 80.0 and tops_[cell - shelf.width] < 60.0)
    assert P.thrown_from(shelf, ticks_, edge, False, tops_)[1] <= P.RAISED + P.G.CELL and P.remains(shelf, tops_, edge, False) > 20.0
    # What the dodge gives is added to the climb there is: with no more than the jumps and the special a shelf 12 over them is come to by throwing on the way, and by nothing else.
    high_shelf = G.Field([(-200.0, 0.0, 200.0, 0.0, 1, 0, 1), (60.0, 76.0, 120.0, 76.0, 1, 0, 1)], {0: [(90.0, 84.0)], 1: [(-180.0, 20.0)]})
    climb = lambda volleys: P.plans(high_shelf, {0: (90.0, 84.0), 1: (-180.0, 20.0)}, volleys, dear, (0.0, 2.0), 84, 1, lift=50.0, special=20.0)
    assert not climb({SWORD: [(0.0, 400.0, False, {1: 40}, 'none')]}) and [throw['targets'] for throw in climb({SWORD: [(-4.0, 10.0, False, {1: 40}, 'aside')]})[0]['throws']] == [[1]]
    # Where the course throws the fighter is a way like another: up to a shelf that nothing else comes to.
    flung = P.thrown_by(high_shelf, [(0.0, 2.0, 40.0, 70.0, 25)], 20.0)
    assert P.plans(high_shelf, {0: (90.0, 84.0), 1: (-180.0, 20.0)}, {SWORD: [(0.0, 400.0, False, {1: 40}, 'none')]}, dear, (0.0, 2.0), 84, 1, lift=50.0, leaps=flung)[0]['ticks'] < 500
    # And from a target it is that height from whichever of its cells: no more from the highest than from the lowest.
    low_, over_ = shelf.open_cell(0.0, 60.0), shelf.open_cell(0.0, 100.0)
    above = P.climbs(shelf, [(low_, 0.0), (high_, 0.0)], 1.0, 50.0, 0.0, 88.0)[0]
    assert math.isinf(above[over_]) and math.isfinite(above[shelf.open_cell(0.0, 84.0)])
    # A throw from a cell over the highest the jumps go is made by an air dodge, and two over it by nothing.
    high = lambda y: P.plans(field, {1: targets[1]}, {SWORD: [(0.0, y, False, {1: 40}, 'up')]}, dear, (0.0, 2.0), 84, 1, lift=40.0)[0]['throws']
    assert high(40.0) and high(49.0) and not high(58.0), [bool(high(y)) for y in (40.0, 49.0, 58.0)]
    # A dodge off one side of the course is not onto the other.
    far = P.plans(field, {0: targets[0], 1: targets[1]}, {SWORD: [(field.centre(field.width - 1)[0], 2.0, False, {1: 40}, 'right'), (field.centre(0)[0], 2.0, False, {0: 40}, 'left')]},
                  dear, (0.0, 2.0), 84, 1)[0]
    near = P.plans(field, {0: targets[0], 1: targets[1]}, {SWORD: [(0.0, 300.0, False, {1: 40}, 'none')]}, dear, (0.0, 2.0), 84, 1)[0]
    assert far['ticks'] == near['ticks'] and not far['throws'], 'both gone to, as where nothing can be thrown'
    # A climb is dear the way it is climbed, whichever end the ways are reckoned from.
    low, high = field.open_cell(0.0, 2.0), field.open_cell(0.0, 60.0)
    up, down = P.flood(field, [(low, 0.0)], 1.0, True)[high], P.flood(field, [(high, 0.0)], 1.0, True)[low]
    assert up > down and math.isclose(P.flood(field, [(high, 0.0)], 1.0, False)[low], up) and math.isclose(P.flood(field, [(low, 0.0)], 1.0, False)[high], down)
    # What the survey keeps for it: a set of targets from a place, by the throw that has the last of them soonest, and none that move.
    rows = [(240, 8.0, 0.0, True, 1, 0.0, name, (8.0, 4.0), breaks) for name, breaks in (('A', {0: 30, 1: 50}), ('Z', {0: 40, 1: 44}), ('B', {0: 9}))]
    assert T.volleys(rows, set()) == [(8.0, 0.0, True, {0: 9}, (8.0, 4.0, 1, 0.0, 'B')), (8.0, 0.0, True, {0: 40, 1: 44}, (8.0, 4.0, 1, 0.0, 'Z'))]
    assert T.volleys(rows, {1}) == [(8.0, 0.0, True, {0: 9}, (8.0, 4.0, 1, 0.0, 'B'))]
    # A planned throw stands in the place of every other for its targets, and leaves the rest as they were.
    items = {SWORD: {'still': {0: [(1.0, 0.0, 5)], 1: [(100.0, 2.0, 5)]}}, TURNIP: {'still': {1: [(8.0, 2.0, 70)], 2: [(8.0, 2.0, 71)]}}}
    held = F.planned_throws(items, json.loads(json.dumps(first))['throws'])
    assert held[SWORD]['still'] == {0: [(1.0, 0.0, 5)], 1: [(8.0, 2.0, 60), (12.0, 2.0, 58)], 2: [(8.0, 2.0, 90), (12.0, 2.0, 88)]}, held
    either = F.planned_throws({8: {'still': {1: [(99.0, 0.0, 1)]}}, TURNIP: {'still': {1: [(99.0, 0.0, 1)]}}}, [{'item': TURNIP, 'targets': [1], 'places': [[0.0, 10.0, {'1': 50}]], 'others': {'8': [[0.0, 10.0, {'1': 55}]]}}])
    assert either[8]['still'][1] == [(0.0, 10.0, 55)] and either[TURNIP]['still'][1] == [(0.0, 10.0, 50)], either
    assert all(not throw['others'] for throw in (meanwhile['throws'][0], meanwhile['throws'][2])), 'one that is taken back is the item it is'
    assert held[TURNIP]['still'] == {1: [], 2: []} and items[TURNIP]['still'][1], 'and the survey itself untouched'
    print(json.dumps({'passed': True, 'ticks': first['ticks'], 'walked': walked['ticks']}))


if __name__ == '__main__':
    main()
