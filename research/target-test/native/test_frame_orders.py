#!/usr/bin/env python3
"""frame_orders: the ranking of orders is the brute-force one, a pair of targets
costs what a searched route took it and otherwise what a fit to the searched
pairs says of the way across, up and down between them,
and along Fox's recorded clear the search asks the beam for the order its model
likes best from where that order leaves the kept route's, gives it the ticks by
which its targets must fall to come within reach of the best route, searches it
again along itself while that gains, keeps it when it ends ahead of the best
route, and learns from a search given up; asked for swaps, it searches each
two targets next to each other the other way round on their own stretch, from
the break before them until the target after them breaks, and only the one
ahead of the route there is then searched whole. The beam itself is replaced here by a stand-in that answers
with the kept route (test_frame_beam covers the real one). A route given as a seed
teaches nothing and no order begins from its breaks; a known route teaches as the
route does; an order that begins as a search given up did is begun from what that
search had reached; a join is one route's ticks to a set of targets and another's from the same place on; picks beyond the moves leave the orders one move away alone, and a search beside
others passes over the orders they have claimed. Skips the engine part without the
qualified Fox case."""
import argparse
import itertools
import json
from pathlib import Path
import random
import tempfile

import frame_orders as O
import route as R


def check_ranked():
    rng = random.Random(3)
    slots = list(range(7))
    spots = {slot: (rng.uniform(-100, 100), rng.uniform(-100, 100)) for slot in [None] + slots}
    distance = {(a, b): rng.uniform(10, 200) for a in [None] + slots for b in slots if a != b}
    costs = O.Costs(distance, 1.5, spots)
    costs.learn([3, 1, 4], [20, 420, 430], 5)
    assert costs.leg(None, 3) == 15 and costs.leg(3, 1) == 400 and costs.leg(1, 4) == 10, 'a pair searched costs its ticks'
    assert costs.leg(4, 2) == distance[4, 2] / 1.5, 'with few pairs searched, another costs its distance at the pace'
    costs.learn([3, 1], [9, 500], 5)
    assert costs.leg(None, 3) == 4 and costs.leg(3, 1) == 400, 'the fewest ticks a pair has taken stand'
    brute = sorted(itertools.permutations(slots), key=costs.estimate)
    assert O.ranked(slots, costs, 6) == brute[:6]
    assert O.ranked(slots, costs, 3, {brute[0], brute[2]}) == [brute[1], brute[3], brute[4]], 'orders searched are passed over'
    costs.short = 40.0
    wary = sorted(itertools.permutations(slots), key=costs.estimate)
    hope = sorted(itertools.permutations(slots), key=lambda order: costs.estimate(order, True))
    assert O.ranked(slots, costs, 4) == wary[:4] and O.ranked(slots, costs, 4, hopeful=True) == hope[:4] == brute[:4] and wary[:4] != hope[:4], \
        'by what untried pairs have cost over hope, or by hope alone'
    costs.short = 0.0
    assert O.ranked(slots, costs, 6, width=len(brute)) == brute[:6], 'a beam as wide as every order is the walk'
    narrow = O.ranked(slots, costs, 6, width=50)
    assert len(narrow) == 6 and sorted(narrow, key=costs.estimate) == narrow and narrow[0] == brute[0], \
        'a narrow beam keeps its orders least first'
    late = costs.deadlines([3, 1, 4, 2], 1000)
    assert late[-1] == 1000 and late[-2] == int(1000 - costs.leg(4, 2)) and late[0] == int(1000 - 400 - 10 - costs.leg(4, 2))
    hoped = costs.leg(4, 2)
    costs.least[4, 2] = hoped + 50
    assert costs.leg(4, 2) == hoped + 50 and costs.leg(3, 1) == 400, 'a pair a search gave up on costs at least what it had spent'
    kept, costs.offsets[4], costs.stuck[4, 2] = costs.offsets.get(4), [(18.0, 0.0)], [(17.0, 5.0)]
    costs.fit()
    assert costs.leg(4, 2) == hoped + 50, 'from about where it had broken the first of the two'
    costs.offsets[4].append((-19.0, -5.0))
    costs.fit()
    assert costs.leg(4, 2) < hoped + 50, 'and nothing where that is known to be broken from its other side'
    # A target a search could not leave, on the same terms: held against every pair from it, unless it is broken from elsewhere.
    del costs.least[4, 2]
    costs.left[4], costs.pinned[4] = hoped + 50, [(17.0, 5.0)]
    costs.fit()
    assert costs.leg(4, 2) < hoped + 50, 'nothing against a target broken from its other side'
    costs.offsets[4].pop()
    costs.fit()
    assert costs.leg(4, 2) == hoped + 50, 'from about where the search was that could not leave it'
    del costs.left[4], costs.pinned[4]
    costs.least[4, 2] = hoped + 50
    del costs.stuck[4, 2]
    costs.offsets.pop(4) if kept is None else costs.offsets.update({4: kept})
    costs.fit()
    del costs.least[4, 2]
    costs.took(4, 2, hoped + 30, rough=True)
    assert costs.leg(4, 2) == hoped, 'a pair measured only in a search given up is still hoped better of'
    costs.took(4, 2, hoped - 30, rough=True)
    assert costs.leg(4, 2) == hoped - 30
    costs.least[4, 2] = hoped + 50
    assert costs.leg(4, 2) == hoped - 30, 'what one search spent on a pair before giving it up does not outweigh another that took it'
    del costs.rough[4, 2], costs.least[4, 2]
    # A target three pairs from which have each taken long: a fourth hoped at under half the least of them costs
    # that least, and one hoped at more is left as hoped.
    floored = O.Costs({**distance, (4, 0): 30.0, (4, 5): 150.0}, 1.5, spots)
    for after, ticks in ((1, 100), (2, 120)):
        floored.took(4, after, ticks)
    floored.least[4, 3] = 90.0
    floored.fit()
    assert floored.floors == {4: 90.0}
    assert floored.leg(4, 0) == 90.0 and floored.leg(4, 5) == 100.0, 'the least any pair from its target has taken, for a hope under half of it'
    assert floored.leg(3, 0) == distance[3, 0] / 1.5, 'and nothing of a target with fewer pairs known'
    # A target three pairs into which have each taken long: a fourth into it hoped at under half the least costs that.
    climb = O.Costs({**distance, (6, 5): 30.0, (4, 5): 300.0}, 1.5, spots)
    for before, ticks in ((1, 190), (2, 210)):
        climb.took(before, 5, ticks)
    climb.least[3, 5] = 200.0
    climb.fit()
    assert climb.arrivals == {5: 190.0} and climb.leg(6, 5) == 190.0, 'the least any pair into its target has taken'
    assert climb.leg(4, 5) == 200.0, 'and a pair into it hoped at more is left as hoped'
    # A target a search could not leave: every pair from it costs what was spent there, but one a route has taken.
    other = costs.leg(4, 6)
    costs.left[4] = max(hoped, other) + 70
    assert costs.leg(4, 2) == costs.leg(4, 6) == max(hoped, other) + 70 and costs.leg(3, 1) == 400 and costs.leg(1, 4) == 10
    del costs.left[4]
    # Pairs enough, each costing two ticks a unit up, a fifth of one down and one across: the fit prices the rest so.
    fitted = O.Costs(distance, 1.5, spots)
    price = lambda a, b: round(abs(spots[b][0] - spots[a][0]) + 2 * max(0, spots[b][1] - spots[a][1]) + 0.2 * max(0, spots[a][1] - spots[b][1]) + 7)
    for a, b in list(distance)[:20]:
        fitted.took(a, b, price(a, b))
    fitted.fit()
    weights, error = fitted.fitted
    assert [round(weight, 1) for weight in weights[:3]] == [1.0, 2.0, 0.2] and error < 1.0
    untried = next(pair for pair in distance if pair not in fitted.taken)
    assert abs(fitted.leg(*untried) - price(*untried)) < 2.0, 'a pair not searched costs what the fit to the searched ones says'
    assert O.ranked(slots, fitted, 4) == sorted(itertools.permutations(slots), key=fitted.estimate)[:4]
    # A target that moves is priced by where it will be when the order comes to it: one that stands eighty units
    # higher from tick 1500 on costs what it was measured at only to a leg that finds it where it was measured.
    track = [{slot: spots[slot] if slot != 2 else (spots[2][0], spots[2][1] + (80.0 if tick >= 1500 else 0.0)) for slot in slots}
             for tick in range(2400)]
    timed = O.Costs(distance, 1.5, spots, track)
    assert timed.moving == {2}

    def cost(a, b, since, tick):
        (ax, ay), (bx, by) = timed.place(a, since), timed.place(b, tick)
        return abs(bx - ax) + 2 * max(0, by - ay) + 0.2 * max(0, ay - by) + 7

    for a, b in list(distance)[:24]:
        timed.took(a, b, cost(a, b, 10, 50), at=(10, 50))
    timed.fit()
    assert [round(weight, 1) for weight in timed.fitted[0][:3]] == [1.0, 2.0, 0.2] and (1, 2) in timed.taken
    assert timed.leg(1, 2, 10) == timed.taken[1, 2] == timed.leg(1, 2), 'found as it was measured, or asked with no tick'
    assert abs(timed.leg(1, 2, 1600) - cost(1, 2, 1600, 1650)) < 1.0 and timed.leg(1, 2, 1600) != timed.taken[1, 2], \
        'found elsewhere, it costs what the fit says of where it is'
    assert timed.leg(0, 1, 1600) == timed.taken[0, 1], 'targets that stand still cost what they took, whenever'
    assert O.ranked(slots, timed, 3) == sorted(itertools.permutations(slots), key=timed.estimate)[:3]
    # Where an order is searched from. Of routes searched whole, the break from which it is expected to finish
    # soonest: a route that shares three targets but has them late loses to one that shares two and has them soon.
    slow, quick = ((3, 1, 4, 2), [100, 200, 300, 400], 'slow.json'), ((3, 1, 2, 4), [20, 40, 60, 80], 'quick.json')
    legs = [15.0, 20.0, 20.0, 20.0]
    assert O.begin((3, 1, 4, 0), [slow], [], legs, 5, 'seed.json') == (0, Path('seed.json')), 'the origin, where every break is late'
    assert O.begin((3, 1, 4, 0), [slow, quick], [], legs, 5, 'seed.json') == (40, Path('quick.json'))
    assert O.begin((3, 1, 2, 4), [slow, quick], [], legs, 5, 'seed.json') == (80, Path('quick.json')), 'its own order: from its last break'
    # A route with the first target a little sooner, and nothing else as soon: the pairs' best times from there
    # (17 + 20 + 20) say the three are down by 57 where the refined route has them at 60, which is no margin.
    early = ((3, 0, 1, 2), [17, 300, 400, 500], 'early.json')
    assert O.begin((3, 1, 2, 0), [quick, early], [], legs, 5, 'seed.json') == (60, Path('quick.json')), \
        'the longest beginning shared, where a shorter one is expected to save little'
    # What a search given up had reached is begun from where no whole route shares as many targets, whatever
    # the model hopes of the pairs; with as many shared by a whole route, the choice is among whole routes.
    gave = ((3, 1, 4), [90, 190, 290], 'gave.reached.json')
    assert O.begin((3, 1, 4, 0), [quick], [gave], legs, 5, 'seed.json') == (290, Path('gave.reached.json'))
    assert O.begin((3, 1, 0, 4), [quick], [gave], legs, 5, 'seed.json') == (40, Path('quick.json'))
    assert O.begin((3, 0, 1, 4), [], [gave], legs, 5, 'seed.json') == (90, Path('gave.reached.json'))
    assert O.begin((0, 3, 1, 4), [], [gave], legs, 5, 'seed.json') == (0, Path('seed.json'))
    # Before a stretch of it that whole routes are quicker over, as far back as they have taken every pair.
    first, *_ = gave[1]
    assert O.begin((3, 1, 4, 0), [], [gave], legs, 5, 'seed.json', [None, 20, 20, None]) == (first, Path('gave.reached.json'))
    assert O.begin((3, 1, 4, 0), [], [gave], legs, 5, 'seed.json', [None, None, 20, None])[0] == gave[1][1]
    assert O.begin((3, 1, 4, 0), [], [gave], legs, 5, 'seed.json', [None, None, None, None])[0] == gave[1][-1]
    # The orders one move from an order: each target put at each other place, a swap of neighbours counted once.
    near = O.nearby([3, 1, 4, 2])
    assert len(near) == 9 and {(1, 3, 4, 2), (1, 4, 2, 3), (2, 3, 1, 4)} <= near and (3, 1, 4, 2) not in near
    assert len(O.nearby(range(10))) == 81


def check_passing():
    """A target the route is long in coming to is asked for on an earlier leg whose path has it in reach, or passes a few
    steps from where it breaks: at the way there and back, and not where that is as long as what it saves."""
    order, breaks = [0, 1, 2, 3], [100, 200, 500, 600]
    places = [(float(tick), 0.0) for tick in range(601)]
    hoped = lambda before, after, since=None: 100.0
    asked = lambda reach, away=None: [(round(row[0]), row[1], row[4]) for row in O.passing(order, breaks, places, reach, hoped, away) if row[2] == 2]
    assert asked({}) == [], 'nothing known of it, nothing asked'
    on = asked({(40.0, 0.0, 2): (9, 0)})
    assert on and on[0][:2] == (300 - O.PASS, (2, 0, 1, 3)), on
    beside = lambda far: lambda slot, x, y, tick: far + abs(x - 40.0) if slot == 2 else float('inf')
    assert asked({}, beside(50.0))[0] == (200, (2, 0, 1, 3), 40), 'the path passes it by fifty ticks at tick 40'
    assert all(row[1] != (2, 0, 1, 3) for row in asked({}, beside(160.0))), 'a way there and back that costs all it saves'
    assert asked({(40.0, 0.0, 2): (9, 0)}, beside(50.0))[0][0] == 300 - O.PASS, 'in reach is no detour'
    # Far out of its way, by a throw on the way: from the tick it costs the fighter the least.
    toss = lambda slot, x, y, tick: 60.0 + abs(x - 70.0) if slot == 2 else float('inf')
    far = [(round(row[0]), row[1], row[4]) for row in O.passing(order, breaks, places, {}, hoped, None, toss) if row[2] == 2]
    assert far[0] == (240, (2, 0, 1, 3), 70), far
    # The ticks before the fighter can move are no target's: moved from first to last, the first saves its own leg less them.
    whole, less = (next(row[0] for row in O.passing(order, breaks, places, {(448.0, 0.0, 0): (9, 0)}, lambda *_: 10.0, None, None, moved) if row[2] == 0) for moved in (0, 80))
    assert whole - less == 80, (whole, less)


def check_stranded():
    def rows(headway, *sound, why='patience'):
        return [*({'event': 'sound', 'stage': stage, 'tick': 90} for stage in sound), {'event': 'stage', 'stage': 1, 'tick': 100},
                {'event': 'stage', 'stage': 2, 'tick': 200}, {'event': 'late', 'stage': 3, 'tick': 600, 'why': why, 'headway': headway}]
    order, spent = (4, 7, 5), O.FIRST * 400
    assert O.stranded(rows([120.0, 118.0], 0, 1, 2), order, 40) == (7, spent), 'no nearer the next target than it began'
    assert O.stranded(rows([120.0, 40.0], 0, 1, 2), order, 40) is None, 'given up on the way to the next'
    assert O.stranded(rows([560.0, 140.0], 0, 1), order, 40) == (7, spent), 'nearer only as it fell'
    assert O.stranded(rows([560.0, 140.0], 0, 1, why=None), order, 40) is None, 'a deadline says nothing of the target'
    assert O.stranded(rows([560.0, 140.0])[-1:], order, 40) is None, 'nor a stage the log has no break of'


def check_joins():
    """joins(): one route's way to a set of targets, joined with another's way on from the same place."""
    # Both have targets 0, 1 and 2 down with 2 last: `b` fifty ticks the sooner there, `a` a hundred the sooner from there on.
    a = ((0, 1, 2, 3, 4), [100, 200, 300, 350, 400], 'a')
    b = ((1, 0, 2, 4, 3), [80, 160, 250, 400, 450], 'b')
    stands = {'a': {2: (0.0, 0.0)}, 'b': {2: (5.0, 0.0)}}
    assert O.joins([a, b], stands, {}) == [(351, (1, 0, 2, 3, 4), 3, b, a)], "the sooner's ticks to there and the other's from there on"
    assert O.joins([a, b], {'a': {2: (0.0, 0.0)}, 'b': {2: (O.BESIDE + 1.0, 0.0)}}, {}) == [], 'not where the two stood apart'
    assert O.joins([a, b], stands, {(1, 0, 2, 3, 4): 352}) == [], 'nor again for what was hoped of it before'
    assert len(O.joins([a, b], stands, {(1, 0, 2, 3, 4): 400})) == 1, 'again for more'
    c = ((1, 0, 2, 3, 4), [80, 160, 250, 300, 350], 'c')
    assert O.joins([a, b, c], {**stands, 'c': {2: (5.0, 0.0)}}, {}) == [], 'nor for what a route of the order has come to'


def check_grafts():
    """grafts(): the beginning of a search given up, and the best route's order of what it left."""
    best = ((0, 1, 2, 3, 4), [100, 200, 300, 400, 500])
    leg = lambda before, after: 50.0 if (before, after) == (3, 1) else 100.0
    gave = ((0, 3, 1), [40, 60, 400], 'gave.reached.json')
    asked = O.grafts([gave], [best], leg, {})
    assert asked[0] == (60 + 50 + 100 + 100 + 1, (0, 3, 1, 2, 4), 2, gave), asked[0]
    assert all(row[1] != best[0] for row in asked), 'never the route again'
    assert sum(row[1] == (0, 3, 1, 2, 4) for row in asked) == 1, 'once, from where it is hoped soonest: not after its slow third'
    assert O.grafts([gave], [best], leg, {(0, 3, 1, 2, 4): 311}) == [], 'nor again for what was hoped of it before'


def check_known_sooner():
    """A first search that comes back as another order is not searched again where a known route has that order as soon."""
    routes = [((0, 1, 2), [100, 200, 299], 'best.json'), ((1, 0, 2), [100, 200, 349], 'other.json')]
    assert O.known_sooner((0, 1, 2), (0, 2, 1), 330, routes), 'the best route\'s own order, from behind it'
    assert not O.known_sooner((0, 2, 1), (0, 2, 1), 330, routes), 'the order asked for'
    assert not O.known_sooner((2, 1, 0), (0, 2, 1), 330, routes), 'an order no route has'
    assert not O.known_sooner((1, 0, 2), (0, 2, 1), 330, routes), 'an order a route has, and later than this'
    return True


def check_search(origin, args, whole, folder):
    (folder / 'route.json').write_text(json.dumps(R.Route(origin.id, whole).to_json()))
    calls = []
    kept_text = (folder / 'route.json').read_text()
    best = len(whole)
    # First searches: one within reach of the best route, one far behind, one given up after two targets.
    # Searched again, the first gains twice and then too little to go on.
    firsts, agains = iter([best + 40, best * 2, None]), iter([best - 30, best - 60, best - 61])

    before_short = None

    def stand_in(argv):
        """frame_beam.main: answers the next ticks and writes the kept route as the route found."""
        argv, ways = (argv[:argv.index('--ways')], argv[argv.index('--ways') + 1:]) if '--ways' in argv else (argv, None)
        options = dict(zip(argv[::2], argv[1::2]), ways=ways)
        calls.append(options)
        ticks = next(firsts) if '--order' in options else next(agains)
        if ticks is None:
            nonlocal before_short
            before_short = json.loads((folder / 'out' / 'report.json').read_text())['short']
            rows = [{'event': 'stage', 'stage': 1, 'tick': 200}, {'event': 'stage', 'stage': 2, 'tick': 210},
                    {'event': 'late', 'stage': 3, 'tick': 400, 'why': 'patience', 'headway': [120.0, 118.0]}]
            Path(options['--output']).with_suffix('.log.jsonl').write_text(''.join(json.dumps(row) + '\n' for row in rows))
            Path(options['--output']).with_suffix('.reached.json').write_text(kept_text)
        else:
            Path(options['--output']).write_text(kept_text)
        return ticks

    real, O.F.main = O.F.main, stand_in
    sooner, O.known_sooner = O.known_sooner, lambda *_: False    # (the stand-in writes the kept route whatever it is asked)
    try:
        report = O.main(['--case', str(origin.case_path), '--route', str(folder / 'route.json'),
                         '--output', str(folder / 'out'), '--build-dir', str(args.executable.resolve().parent),
                         '--asset-root', str(args.asset_root), '--tries', '3'])
    finally:
        O.F.main = real
        O.known_sooner = sooner
    first, second, third = report['searched']
    assert sorted(first['order']) == sorted(report['order']) and first['order'] != report['order']
    together = next(k for k, (a, b) in enumerate(zip(report['order'], first['order'])) if a != b)
    orders = [call for call in calls if '--order' in call]
    assert orders[0]['--order'] == ','.join(map(str, first['order'])) and orders[0]['--from-tick'] == str(first['from'])
    assert (first['from'] == 0) == (together == 0)
    assert orders[0]['ways'] == [str(folder / 'route.json')] and len(orders[-1]['ways']) > 1, 'each search goes by the routes before it'
    late = [int(tick) for tick in orders[0]['--deadlines'].split(',')]
    assert len(late) == 10 and late[-1] == int(best * O.ROUGH), 'a first search may end some way behind the best route'
    follows = [call for call in calls if '--order' not in call]
    assert first['first'] == best + 40 and first['again'] == [best - 30, best - 60, best - 61] and first['ticks'] == best - 61
    assert len(follows) == 3 and follows[0]['--route'] == orders[0]['--output'], 'searched again along the route just found'
    assert (folder / 'out' / 'best.json').read_text() == kept_text, 'an order that ends ahead of the best route is kept'
    assert second['first'] == best * 2 and second['again'] == [] and second['best'] == best - 61, 'one far behind is not searched again'
    known = {str(folder / 'route.json'), first['route']}
    assert all(call['--route'] in known for call in orders[1:]), 'the next orders part from a route searched whole'
    assert third['first'] is None and [third['order'][0], third['order'][1], O.FIRST * 10] in report['rough'], \
        'a search given up still teaches what it measured, as no more than that'
    assert [third['order'][1], third['order'][2], O.FIRST * 190] in report['least'], 'and how long the pair it was given up on had taken'
    assert third['reached'] == str(folder / 'out' / 'order-02.reached.json'), 'and where to find what it had reached'
    assert report['left'] == [[third['order'][1], O.FIRST * 190]], 'given up no nearer its target than it began: it could not leave the one before'
    assert third['gave'] == 'patience' and report['short'] == before_short, \
        'an order that outlasted its patience is charged by the pair it stopped at, and not as an order that came to its bound'
    assert len({tuple(entry['order']) for entry in report['searched']} | {tuple(report['order'])}) == 4
    return {'orders': [entry['order'] for entry in report['searched']], 'from': [entry['from'] for entry in report['searched']]}


def check_swaps(origin, args, whole, folder):
    (folder / 'route.json').write_text(json.dumps(R.Route(origin.id, whole).to_json()))
    kept_text, calls, best = (folder / 'route.json').read_text(), [], len(whole)

    def stand_in(argv):
        """frame_beam.main: the swap of the second and third targets is ahead on its stretch, no other is."""
        argv, ways = (argv[:argv.index('--ways')], argv[argv.index('--ways') + 1:]) if '--ways' in argv else (argv, None)
        options = dict(zip(argv[::2], argv[1::2]), ways=ways)
        calls.append(options)
        output = Path(options['--output'])
        if '--until' in options:
            until, by = int(options['--until']), int(options['--deadlines'].split(',')[0])
            ahead = until == 4
            rows = [{'event': 'stage', 'stage': until, 'tick': by - 5}] if ahead else [{'event': 'late', 'stage': until, 'tick': by + 1}]
            output.with_suffix('.log.jsonl').write_text(''.join(json.dumps(row) + '\n' for row in rows))
            if ahead:
                output.with_suffix('.until.json').write_text(kept_text)
            return None
        output.write_text(kept_text)
        return best - 20 if '--order' in options else best - 21

    real, O.F.main = O.F.main, stand_in
    sooner, O.known_sooner = O.known_sooner, lambda *_: False    # (the stand-in writes the kept route whatever it is asked)
    try:
        report = O.main(['--case', str(origin.case_path), '--route', str(folder / 'route.json'),
                         '--output', str(folder / 'swaps'), '--build-dir', str(args.executable.resolve().parent),
                         '--asset-root', str(args.asset_root), '--swaps', '--tries', '0'])
    finally:
        O.F.main = real
        O.known_sooner = sooner
    order = report['order']
    stretches = [call for call in calls if '--until' in call]
    assert len(report['searched']) == len(stretches) == 9, 'every two targets next to each other, once'
    for index, (entry, call) in enumerate(zip(report['searched'], stretches)):
        swapped = order[:index] + [order[index + 1], order[index]] + order[index + 2:]
        assert entry['order'] == swapped == [int(slot) for slot in call['--order'].split(',')] and entry['swap'] == index
        assert call['--until'] == str(min(index + 3, 10)) and call['--from-tick'] == str(entry['from'])
        assert set(call['--deadlines'].split(',')) == {str(entry['by'])}, 'a stretch is given up once the route is through it'
        assert (entry['from'] == 0) == (index == 0)
    first, second = report['searched'][:2]
    assert first['at'] is None and first['first'] is None and first['route'] is None, 'a swap behind on its stretch goes no further'
    assert second['at'] == second['by'] - 5 and second['first'] == best - 20 and second['again'] == [best - 21] and second['ticks'] == best - 21
    onward = [call for call in calls if '--order' in call and '--until' not in call]
    assert len(onward) == 1 and onward[0]['--from-tick'] == str(second['from']) and onward[0]['--route'] == str(folder / 'route.json'), \
        'searched whole from where the orders part: the first state through a stretch is seldom one to go on from'
    assert (folder / 'swaps' / 'best.json').read_text() == kept_text
    return [entry['at'] for entry in report['searched']]


def check_windows(origin, args, whole, folder):
    """Three targets wide: every other order of every three next to each other, once each, on its own stretch."""
    (folder / 'route.json').write_text(json.dumps(R.Route(origin.id, whole).to_json()))
    calls = []

    def stand_in(argv):
        """frame_beam.main: no window is ahead on its stretch."""
        argv = argv[:argv.index('--ways')] if '--ways' in argv else argv
        options = dict(zip(argv[::2], argv[1::2]))
        calls.append(options)
        row = {'event': 'late', 'stage': int(options['--until']), 'tick': int(options['--deadlines'].split(',')[0]) + 1}
        Path(options['--output']).with_suffix('.log.jsonl').write_text(json.dumps(row) + '\n')
        return None

    real, O.F.main = O.F.main, stand_in
    sooner, O.known_sooner = O.known_sooner, lambda *_: False    # (the stand-in writes the kept route whatever it is asked)
    try:
        report = O.main(['--case', str(origin.case_path), '--route', str(folder / 'route.json'),
                         '--output', str(folder / 'windows'), '--build-dir', str(args.executable.resolve().parent),
                         '--asset-root', str(args.asset_root), '--windows', '3', '--tries', '0'])
    finally:
        O.F.main = real
        O.known_sooner = sooner
    order = report['order']
    wanted = {}
    for index in range(8):
        for turned in itertools.permutations(range(3)):
            other = tuple(order[:index] + [order[index + place] for place in turned] + order[index + 3:])
            if other != tuple(order):
                wanted.setdefault(other, index)
    assert len(wanted) == 33 and [tuple(entry['order']) for entry in report['searched']] == list(wanted), \
        'each order a window gives, at the first window that gives it'
    for entry, call in zip(report['searched'], calls):
        index = entry['window'][0]
        assert index == wanted[tuple(entry['order'])] and call['--until'] == str(min(index + 4, 10)), 'judged at the target after the window'
        assert entry['at'] is None and entry['route'] is None
    return len(calls)


def check_rejoined(origin, args, whole, folder):
    """An order far behind whose search along itself comes back as the kept route's own order, a few ticks
    sooner than the kept route, has boarded that route: it is not searched again, however much it gained."""
    (folder / 'route.json').write_text(json.dumps(R.Route(origin.id, whole).to_json()))
    kept_text, best, calls = (folder / 'route.json').read_text(), len(whole), []

    def stand_in(argv):
        calls.append(argv)
        Path(argv[argv.index('--output') + 1]).write_text(kept_text)
        return best + 300 if '--order' in argv else best - 5

    real, O.F.main = O.F.main, stand_in
    sooner, O.known_sooner = O.known_sooner, lambda *_: False    # (the stand-in writes the kept route whatever it is asked)
    try:
        report = O.main(['--case', str(origin.case_path), '--route', str(folder / 'route.json'), '--output', str(folder / 'rejoined'),
                         '--build-dir', str(args.executable.resolve().parent), '--asset-root', str(args.asset_root), '--tries', '1'])
    finally:
        O.F.main = real
        O.known_sooner = sooner
    entry, = report['searched']
    assert entry['first'] == best + 300 and entry['again'] == [best - 5] and len(calls) == 2, entry
    assert entry['found'] == report['order'] and entry['order'] != report['order']
    return entry['again']


def check_seed(origin, args, whole, folder):
    """A seed is a time to beat and a way: none of its pairs is learned and no order is begun from its
    breaks, where a route given as searched teaches all ten; a known route teaches as the route does;
    and picks beyond the moves leave the orders one move from the best routes alone."""
    (folder / 'route.json').write_text(json.dumps(R.Route(origin.id, whole).to_json()))
    kept_text, calls = (folder / 'route.json').read_text(), []
    with R.RouteSession(args.executable.resolve(), args.asset_root.resolve(), origin) as session:
        with R.RouteServer(session) as server, server.keep() as walker:
            breaks = O.F.breaks_of(walker, whole)[1]

    def stand_in(argv):
        argv, ways = (argv[:argv.index('--ways')], argv[argv.index('--ways') + 1:]) if '--ways' in argv else (argv, None)
        calls.append(dict(zip(argv[::2], argv[1::2]), ways=ways))
        Path(calls[-1]['--output']).write_text(kept_text)
        return len(whole) - 10

    def ask(name, *more):
        real, O.F.main = O.F.main, stand_in
        sooner, O.known_sooner = O.known_sooner, lambda *_: False    # (the stand-in writes the kept route whatever it is asked)
        try:
            return O.main(['--case', str(origin.case_path), '--route', str(folder / 'route.json'), '--output', str(folder / name),
                           '--build-dir', str(args.executable.resolve().parent), '--asset-root', str(args.asset_root), *more])
        finally:
            O.F.main = real
            O.known_sooner = sooner

    plain, seeded = ask('plain', '--tries', '0'), ask('seeded', '--seed', '--tries', '0')
    assert len(plain['taken']) == 10 and seeded['taken'] == [] and seeded['fitted'] is None, "a seed's pairs are not learned"
    assert all(entry['from'] == 0 and entry['untried'] == 10 for entry in seeded['next']), 'nor an order begun from its breaks'
    assert any(entry['from'] > 0 for entry in plain['next'])
    first = ask('first', '--seed', '--tries', '1', '--again', '0')
    assert calls[-1]['--from-tick'] == '0' and calls[-1]['ways'] == [str(folder / 'route.json')], 'its first search is from the origin, by the seed'
    assert first['searched'][0]['ticks'] == len(whole) - 10 and (folder / 'first' / 'best.json').exists()
    known = ask('known', '--seed', '--known', str(folder / 'route.json'), '--tries', '0')
    assert known['taken'] == plain['taken'], 'a known route is learned from as the route is'
    assert all(entry['order'] != plain['order'] for entry in known['next']), 'and its order not searched again'
    # What a search given up had reached comes back from its report as somewhere to begin from: its targets but the last.
    (folder / 'gave.reached.json').write_text(json.dumps(R.Route(origin.id, whole[:breaks[3]]).to_json()))
    (folder / 'gave.report.json').write_text(json.dumps({'searched': [
        {'order': plain['order'][:4] + plain['order'][:3:-1], 'reached': str(folder / 'gave.reached.json')}]}))
    resumed = ask('resumed', '--seed', '--tries', '0', '--resume', str(folder / 'gave.report.json'))
    for entry in resumed['next']:
        shared = next(k for k, (a, b) in enumerate(zip(entry['order'], plain['order'][:3] + [None])) if a != b)
        assert 0 <= ([0] + breaks)[shared] - entry['from'] <= (O.BACK if shared else 0), \
            'each order from where the fighter last stood before the last break it shares with what was reached'
    assert resumed['starts'] == [[plain['order'][:3], breaks[:3], str(folder / 'gave.reached.json')]]
    # And the target it could not leave is the last it broke, not the last it was asked for: the band may take one early.
    first, second, third, fourth, *rest = plain['order']
    (folder / 'gave.log.jsonl').write_text(''.join(json.dumps(row) + '\n' for row in (
        {'event': 'stage', 'stage': 4, 'tick': breaks[3]}, {'event': 'late', 'stage': 5, 'tick': breaks[3] + 400, 'why': 'patience', 'headway': [500.0, 100.0]})))
    (folder / 'gave.report.json').write_text(json.dumps({'searched': [
        {'order': [first, fourth, second, third, *rest], 'gave': 'patience', 'reached': str(folder / 'gave.reached.json')}]}))
    assert [slot for slot, _ in ask('turned', '--seed', '--tries', '0', '--resume', str(folder / 'gave.report.json'))['left']] == [fourth]
    # Beside another search: an order the other has claimed is passed over, and what this one searches it claims.
    alone = ask('alone', '--tries', '2', '--again', '0')
    claims = folder / 'claims'
    claims.mkdir()
    (claims / ('-'.join(map(str, alone['searched'][0]['order'])) + '.txt')).write_text('')
    beside = ask('beside', '--tries', '2', '--again', '0', '--claims', str(claims))
    assert alone['searched'][0]['order'] not in [entry['order'] for entry in beside['searched']] and len(beside['searched']) == 2
    assert {path.name for path in claims.iterdir()} >= {'-'.join(map(str, entry['order'])) + '.txt' for entry in beside['searched']}
    # An order searched since a search along a route kept to that route's order counts as searched whatever it came
    # back as; one from before that came back as an order already known was never searched as itself.
    back = {'order': alone['searched'][0]['order'], 'found': plain['order'], 'ticks': len(whole) - 10, 'route': str(folder / 'route.json')}
    for name, entry in (('before', back), ('since', {**back, 'own': True})):
        (folder / f'{name}.report.json').write_text(json.dumps({'searched': [entry]}))
    assert ask('before', '--tries', '1', '--again', '0', '--resume', str(folder / 'before.report.json'))['searched'][0]['order'] == back['order']
    assert ask('since', '--tries', '1', '--again', '0', '--resume', str(folder / 'since.report.json'))['searched'][0]['order'] != back['order']
    # Told to stop, a search makes no further order: none at all where the word was there before it began.
    (folder / 'stop').write_text('')
    assert ask('stopped', '--tries', '2', '--moves', '2', '--again', '0', '--stop', str(folder / 'stop'))['searched'] == []
    (folder / 'stop').unlink()
    beyond = ask('beyond', '--tries', '2', '--beyond', '--again', '0')
    near = O.nearby(plain['order'])
    assert all(tuple(entry['order']) not in near for entry in beyond['searched']) and len(beyond['searched']) == 2
    assert any(tuple(entry['order']) in near for entry in ask('within', '--tries', '2', '--again', '0')['searched']), \
        "left to itself the model's first picks are a move from the route"
    return len(calls)


class Passing:
    """intercept.Intercept's answers for three targets: 0 is ten ticks from anywhere and 1 and 2 fifty each, but
    1 and 2 pass each other until tick 100, where one move from anywhere takes both twenty ticks on."""

    def covers(self, slot, tick):
        return True

    def ticks(self, slot, x, y, tick, pace):
        return 10.0 if slot == 0 else 50.0

    def joint(self, one, other, x, y, tick, pace):
        return 20.0 if {one, other} == {1, 2} and tick <= 100 else None


def check_joint():
    spots = {slot: (10.0 * (slot or 0), 0.0) for slot in (None, 0, 1, 2)}
    costs = O.Costs({(a, b): 100.0 for a in (None, 0, 1, 2) for b in (0, 1, 2) if a != b}, 1.5, spots)
    costs.intercept, costs.met_pace = Passing(), 1.0
    assert costs.estimate((0, 1, 2)) == 110.0 and costs.joint(0, 1, 2, 10) is None, 'a target at a time'
    costs.joined = True
    assert costs.estimate((0, 1, 2)) == 30.0 and costs.estimate((1, 2, 0)) == 30.0, 'the two that pass by one leg'
    assert costs.estimate((1, 0, 2)) == 110.0, 'apart in the order, apart in the price'
    assert costs.chain((0, 1, 2)) == costs.start + 30.0 + 1 and costs.chain((1, 0, 2)) == costs.start + 110.0 + 1
    late = O.Costs(costs.distance, 1.5, spots)
    late.intercept, late.met_pace, late.joined, late.start = Passing(), 1.0, True, 95
    assert late.estimate((0, 1, 2)) == 110.0 and late.estimate((1, 2, 0)) == 30.0, 'not once they have passed'
    best = O.ranked((0, 1, 2), costs, 6, width=10)
    assert set(best[:4]) == {(0, 1, 2), (0, 2, 1), (1, 2, 0), (2, 1, 0)} and len(best) == 6, best
    assert sorted(best, key=costs.estimate) == best


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--report', type=Path, help="where the gate keeps this run's result")
    args = parser.parse_args()
    check_ranked()
    check_stranded()
    check_passing()
    check_joins()
    check_grafts()
    check_known_sooner()
    check_joint()
    origin = R.completing_origin('fox')
    if origin is None:
        print('skip: qualified Fox case missing')
        return 0
    with R.RouteSession(args.executable.resolve(), args.asset_root.resolve(), origin) as session:
        result = session.run(origin.recorded, full=False)
        assert result.stop_reason == 'completed'
        whole = origin.recorded.pads[:result.ticks]
    with tempfile.TemporaryDirectory() as folder:
        report = check_search(origin, args, whole, Path(folder))
        swaps = check_swaps(origin, args, whole, Path(folder))
        windows = check_windows(origin, args, whole, Path(folder))
        seed = check_seed(origin, args, whole, Path(folder))
        check_rejoined(origin, args, whole, Path(folder))
    report = {**report, 'swaps': swaps, 'windows': windows, 'seed': seed, 'passed': True}
    print(json.dumps(report))
    if args.report:
        args.report.write_text(json.dumps(report) + '\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
