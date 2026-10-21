#!/usr/bin/env python3
"""The reachability fill without the engine: Fox's course is reachable
everywhere, a thin sealed cell only by a hit through its shell and a thick one
not at all, a target far above every floor is out of reach, a spawn on its floor just
under a ceiling still starts in free space, and fills are quick enough to run
per generated stage."""
import json
import random
import time

import reachability as R
import stage_elements as E
import virtual_stage as V
from test_stage_elements import ASSETS


def known_cases():
    report = {}
    if (ASSETS / 'GrTFx.dat').exists() or any(ASSETS.glob('**/GrTFx.dat')):
        fox = V.from_course(ASSETS, 'fox-targets')
        hows = [t['how'] for t in R.analyse(fox, frame=V.course_frame(ASSETS, 'fox-targets'))['targets']]
        assert all(hows), hows
        report['fox'] = hows
    thin = R.analyse(E.preview('reach-cell', {'inner': 10, 't': 4}))['targets'][0]
    thick = R.analyse(E.preview('reach-cell', {'inner': 32, 't': 12}))['targets'][0]
    assert thin['how'] == 'through-wall' and not thick['reachable'], (thin, thick)
    # A target 200 over the only floor: beyond the rise budget.
    builder = V._Builder(random.Random(0), V.Params())
    builder.block(-60, -110, 60, -100, ledge=False)
    targets = [(-50 + 11 * i, -60 if i else 100, 0.0) for i in range(10)]
    high = R.analyse(builder.geometry((0, -92, 0), targets, [], 'high'))['targets']
    assert not high[0]['reachable'] and all(t['reachable'] for t in high[1:]), high
    # A spawn on its floor and just under a ceiling (a jittered Pichu
    # course): the fill must start in free space.
    builder = V._Builder(random.Random(0), V.Params())
    builder.block(-100, -10, 100, 0, ledge=False)
    builder.block(-5, 3.5, 5, 60, ledge=False)
    targets = [(-90 + 20 * i, 20, 0.0) for i in range(10)]
    tight = R.analyse(builder.geometry((0, 0, 0), targets, [], 'tight'))['targets']
    assert all(t['reachable'] for t in tight), tight
    report['sealed'] = [thin['how'], thick['how']]
    return report


def speed(seeds=range(1000, 1010)):
    started = time.perf_counter()
    for seed in seeds:
        R.analyse(V.generate(random.Random(seed), V.PIECES))
    per = (time.perf_counter() - started) / len(seeds)
    assert per < 3.0, per
    return round(per, 2)


def main():
    print(json.dumps({'passed': True, 'known': known_cases(), 'seconds_per_stage': speed()}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
