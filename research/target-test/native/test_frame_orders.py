#!/usr/bin/env python3
"""frame_orders: the ranking of orders is the brute-force one, a pair of targets
costs what a searched route took it and the guide's hopeful figure until then,
and along Fox's recorded clear the search asks the beam for the order its model
likes best from where that order leaves the kept route's, compares it with the
kept order searched from the same tick, and searches again and keeps an order
only when it is ahead of that control. The beam itself is replaced here by a stand-in that answers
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
    distance = {(a, b): rng.uniform(10, 200) for a in [None] + slots for b in slots if a != b}
    costs = O.Costs(distance, 1.5)
    costs.learn([3, 1, 4], [20, 420, 430], 5)
    assert costs.leg(None, 3) == 15 and costs.leg(3, 1) == 400 and costs.leg(1, 4) == 10, 'a pair searched costs its ticks'
    assert costs.leg(4, 2) == distance[4, 2] / 1.5, 'a pair never searched costs its distance at the pace'
    costs.learn([3, 1], [9, 500], 5)
    assert costs.leg(None, 3) == 4 and costs.leg(3, 1) == 400, 'the fewest ticks a pair has taken stand'
    brute = sorted(itertools.permutations(slots), key=costs.estimate)
    assert O.ranked(slots, costs, 6) == brute[:6]
    assert O.ranked(slots, costs, 3, {brute[0], brute[2]}) == [brute[1], brute[3], brute[4]], 'orders searched are passed over'


def check_search(origin, args, whole, folder):
    (folder / 'route.json').write_text(json.dumps(R.Route(origin.id, whole).to_json()))
    calls, answers = [], iter([900, 880, 870, 700, 950])
    kept_text = (folder / 'route.json').read_text()

    def stand_in(argv):
        """frame_beam.main: writes the kept route as the route found and answers the next ticks."""
        argv, ways = (argv[:argv.index('--ways')], argv[argv.index('--ways') + 1:]) if '--ways' in argv else (argv, None)
        options = dict(zip(argv[::2], argv[1::2]), ways=ways)
        calls.append(options)
        Path(options['--output']).write_text(kept_text)
        return next(answers)

    real, O.F.main = O.F.main, stand_in
    try:
        report = O.main(['--case', str(origin.case_path), '--route', str(folder / 'route.json'),
                         '--output', str(folder / 'out'), '--build-dir', str(args.executable.resolve().parent),
                         '--asset-root', str(args.asset_root), '--tries', '2'])
    finally:
        O.F.main = real
    first, second = report['searched']
    assert sorted(first['order']) == sorted(report['order']) and first['order'] != report['order']
    together = next(k for k, (a, b) in enumerate(zip(report['order'], first['order'])) if a != b)
    orders = [call for call in calls if '--order' in call]
    assert orders[0]['--order'] == ','.join(map(str, report['order'])), 'the control is the kept order'
    assert orders[1]['--order'] == ','.join(map(str, first['order']))
    assert {orders[0]['--from-tick'], orders[1]['--from-tick']} == {str(first['from'])}, 'both from where the orders part'
    assert orders[0]['ways'] == [str(folder / 'route.json')] and len(orders[-1]['ways']) > 1, 'each search goes by the routes before it'
    assert (first['from'] == 0) == (together == 0)
    assert (first['control'], first['first'], first['again']) == (900, 880, 870), 'ahead of its control, and searched again'
    assert '--order' not in calls[2] and calls[2]['--route'] == orders[1]['--output'], 'along the route just found'
    assert (folder / 'out' / 'best.json').read_text() == kept_text, 'an order ahead of its control is kept'
    assert (second['control'], second['first']) == (700, 950) and 'again' not in second, 'one behind its control is not'
    assert orders[2]['--route'] == first['route'], 'the next orders part from the route now kept'
    assert second['order'] not in (report['order'], first['order'])
    return {'orders': [first['order'], second['order']], 'from': [first['from'], second['from']]}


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
