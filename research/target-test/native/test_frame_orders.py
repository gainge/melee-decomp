#!/usr/bin/env python3
"""frame_orders: the ranking of orders is the brute-force one, a pair of targets
costs what a searched route took it and otherwise what a fit to the searched
pairs says of the way across, up and down between them,
and along Fox's recorded clear the search asks the beam for the order its model
likes best from where that order leaves the kept route's, compares it with the
kept order searched from the same tick, gives each candidate the ticks by which
its targets must fall to stay ahead of that control, learns from a search given
up, and searches again and keeps an order only when it is ahead of its control. The beam itself is replaced here by a stand-in that answers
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
    calls, candidates = [], iter([880, 950, None])
    kept_text = (folder / 'route.json').read_text()

    def stand_in(argv):
        """frame_beam.main: a control takes 900 ticks, the candidates 880, 950 and one given up after two of
        its targets, a search along a route 870; the route written is the kept one."""
        argv, ways = (argv[:argv.index('--ways')], argv[argv.index('--ways') + 1:]) if '--ways' in argv else (argv, None)
        options = dict(zip(argv[::2], argv[1::2]), ways=ways)
        calls.append(options)
        ticks = 870 if '--order' not in options else next(candidates) if '--deadlines' in options else 900
        if ticks is None:
            rows = [{'event': 'stage', 'stage': 1, 'tick': 200}, {'event': 'stage', 'stage': 2, 'tick': 201},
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
    assert orders[0]['--order'] == ','.join(map(str, report['order'])), 'the control is the kept order'
    assert orders[1]['--order'] == ','.join(map(str, first['order']))
    assert {orders[0]['--from-tick'], orders[1]['--from-tick']} == {str(first['from'])}, 'both from where the orders part'
    assert orders[0]['ways'] == [str(folder / 'route.json')] and len(orders[-1]['ways']) > 1, 'each search goes by the routes before it'
    assert (first['from'] == 0) == (together == 0)
    assert (first['control'], first['first'], first['again']) == (900, 880, 870), 'ahead of its control, and searched again'
    follow = next(call for call in calls if '--order' not in call)
    assert follow['--route'] == orders[1]['--output'], 'along the route just found'
    assert (folder / 'out' / 'best.json').read_text() == kept_text, 'an order ahead of its control is kept'
    assert (second['control'], second['first']) == (900, 950) and 'again' not in second, 'one behind its control is not'
    assert all(call['--route'] == first['route'] for call in orders[2:]), 'the next orders part from the route now kept'
    assert '--deadlines' not in orders[0] and len(orders[1]['--deadlines'].split(',')) == 10
    assert orders[1]['--deadlines'].split(',')[-1] == '900', "a candidate's last target is due by its control's time"
    assert third['first'] is None and [third['order'][0], third['order'][1], 1] in report['taken'], \
        'a search given up still teaches what it measured'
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
