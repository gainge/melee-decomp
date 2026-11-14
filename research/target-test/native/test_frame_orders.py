#!/usr/bin/env python3
"""frame_orders: the ranking of orders is the brute-force one, a pair of targets
costs what a searched route took it and otherwise what a fit to the searched
pairs says of the way across, up and down between them,
and along Fox's recorded clear the search asks the beam for the order its model
likes best from where that order leaves the kept route's, gives it the ticks by
which its targets must fall to come within reach of the best route, searches it
again along itself while that gains, keeps it when it ends ahead of the best
route, and learns from a search given up. The beam itself is replaced here by a stand-in that answers
with the kept route (test_frame_beam covers the real one). Skips the engine part
without the qualified Fox case."""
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
    late = costs.deadlines([3, 1, 4, 2], 1000)
    assert late[-1] == 1000 and late[-2] == int(1000 - costs.leg(4, 2)) and late[0] == int(1000 - 400 - 10 - costs.leg(4, 2))
    hoped = costs.leg(4, 2)
    costs.least[4, 2] = hoped + 50
    assert costs.leg(4, 2) == hoped + 50 and costs.leg(3, 1) == 400, 'a pair a search gave up on costs at least what it had spent'
    del costs.least[4, 2]
    costs.took(4, 2, hoped + 30, rough=True)
    assert costs.leg(4, 2) == hoped, 'a pair measured only in a search given up is still hoped better of'
    costs.took(4, 2, hoped - 30, rough=True)
    assert costs.leg(4, 2) == hoped - 30
    del costs.rough[4, 2]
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


def check_search(origin, args, whole, folder):
    (folder / 'route.json').write_text(json.dumps(R.Route(origin.id, whole).to_json()))
    calls = []
    kept_text = (folder / 'route.json').read_text()
    best = len(whole)
    # First searches: one within reach of the best route, one far behind, one given up after two targets.
    # Searched again, the first gains twice and then too little to go on.
    firsts, agains = iter([best + 40, best * 2, None]), iter([best - 30, best - 60, best - 61])

    def stand_in(argv):
        """frame_beam.main: answers the next ticks and writes the kept route as the route found."""
        argv, ways = (argv[:argv.index('--ways')], argv[argv.index('--ways') + 1:]) if '--ways' in argv else (argv, None)
        options = dict(zip(argv[::2], argv[1::2]), ways=ways)
        calls.append(options)
        ticks = next(firsts) if '--order' in options else next(agains)
        if ticks is None:
            rows = [{'event': 'stage', 'stage': 1, 'tick': 200}, {'event': 'stage', 'stage': 2, 'tick': 210},
                    {'event': 'late', 'stage': 3, 'tick': 400}]
            Path(options['--output']).with_suffix('.log.jsonl').write_text(''.join(json.dumps(row) + '\n' for row in rows))
        else:
            Path(options['--output']).write_text(kept_text)
        return ticks

    real, O.F.main = O.F.main, stand_in
    try:
        report = O.main(['--case', str(origin.case_path), '--route', str(folder / 'route.json'),
                         '--output', str(folder / 'out'), '--build-dir', str(args.executable.resolve().parent),
                         '--asset-root', str(args.asset_root), '--tries', '3'])
    finally:
        O.F.main = real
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
    assert len({tuple(entry['order']) for entry in report['searched']} | {tuple(report['order'])}) == 4
    return {'orders': [entry['order'] for entry in report['searched']], 'from': [entry['from'] for entry in report['searched']]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, required=True)
    args = parser.parse_args()
    check_ranked()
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
    print(json.dumps({**report, 'passed': True}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
