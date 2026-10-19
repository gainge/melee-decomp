#!/usr/bin/env python3
"""Mined macro contracts: state classes and signatures are what the library
indexes by, a synthetic branch log mines to the rows its rules select
(advantage quantile, breaks, landings) with identical programs merged, and a
library draws by class with the signature preferred. Then on Fox's origin a
short logged search is mined and a short search replaying the library counts
mined branches, logs them as such, and is reproducible for its seed. Skips
the native part without cases."""
import argparse
import gzip
import json
from pathlib import Path
import random
import tempfile
import unittest

import mined as M

# A flat floor at y 0 from -100 to 100, a floor at y 30 from 40 to 80, a wall
# up from (100, 0): (x0, y0, x1, y1, kind, platform, enabled).
LINES = [(-100.0, 0.0, 100.0, 0.0, 1, 0, 1), (40.0, 30.0, 80.0, 30.0, 1, 0, 1), (100.0, 0.0, 100.0, 50.0, 8, 0, 1)]
PAD = '0' * 16


def row(advantage, position=(0.0, 0.0), air=0, arrivals=(), steps=((PAD, 1, 1, 'none', 0.0),), mask=0):
    return {'round': 1, 'tick': 100, 'mask': mask, 'position': list(position), 'velocity': [0, 0], 'facing': 1,
            'air': air, 'jumps_used': 1 if air else 0, 'wall': 0, 'wall_jumps_used': 0, 'motion': 14,
            'category': 'free', 'slot': 6, 'estimate': 50.0, 'family': None,
            'program': [dict(zip(('pad', 'min', 'max', 'until', 'param'), s)) for s in steps],
            'durations': [1], 'stop': 'completed', 'pads': 1,
            'arrivals': [{'tick': 110, 'position': list(p), 'velocity': [0, 0], 'mask': m, 'air': a,
                          'motion': 14, 'terminal': False} for p, a, m in arrivals] or
                        [{'tick': 110, 'position': list(position), 'velocity': [0, 0], 'mask': mask, 'air': air,
                          'motion': 14, 'terminal': False}],
            'advantage': advantage}


class SyntheticTests(unittest.TestCase):
    def test_classes_and_signatures(self):
        self.assertEqual(M.class_of_row(row(0.0)), (False, False, 0, 'free'))
        self.assertEqual(M.class_of_state({'ground_or_air': 1, 'wall': 1, 'jumps_used': 2, 'motion_id': 35}),
                         (True, True, 2, 'special-fall'))
        self.assertEqual(M.class_key((True, False, 2, 'free')), '1|0|2|free')
        open_air, near_wall = M.signature(LINES, 0.0, 100.0), M.signature(LINES, 95.0, 5.0)
        self.assertEqual(len(open_air), 17)
        self.assertNotEqual(open_air, near_wall)
        self.assertEqual(M.signature(LINES, 0.0, 100.0), open_air)      # deterministic
        self.assertEqual(M.floor_below(LINES, 0.0, 0.0), 0)
        self.assertEqual(M.floor_below(LINES, 60.0, 45.0), 1)
        self.assertEqual(M.floor_below(LINES, 60.0, 10.0), 0)           # the platform is above
        self.assertIsNone(M.floor_below(LINES, 150.0, 10.0))

    def test_mining_rules(self):
        rows = [row(a, steps=((PAD, 1, 1, 'none', 0.0), (PAD, k, k, 'none', 0.0))) for k, a in enumerate([-1.0] * 8 + [0.0, 0.9], 1)]
        rows.append(row(-2.0, steps=((PAD, 3, 3, 'none', 0.0),), arrivals=[((0.0, 0.0), 0, 1)]))     # a break
        rows.append(row(-2.0, steps=((PAD, 4, 4, 'none', 0.0),), arrivals=[((60.0, 30.0), 0, 0)]))   # a landing on the platform
        rows.append(row(-2.0, steps=((PAD, 5, 5, 'none', 0.0),), arrivals=[((20.0, 0.0), 0, 0)]))    # the same floor: not a landing
        rows.append(row(0.5, air=1, position=(60.0, 10.0), steps=((PAD, 6, 6, 'none', 0.0),),
                        arrivals=[((60.0, 30.0), 0, 0)]))                                               # airborne under the platform, lands on it
        rows.append(row(-3.0, steps=((PAD, 3, 3, 'none', 0.0),), arrivals=[((0.0, 0.0), 0, 1)]))     # the break's program again, merged
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / 'branches.jsonl.gz'
            with gzip.open(log, 'wt') as out:
                out.writelines(json.dumps(r) + '\n' for r in rows)
            (Path(folder) / 'archive.json').write_text(json.dumps({'origin': 'synthetic', 'lines': LINES}))
            library = M.mine([log], 'test')
        self.assertEqual(library['schema'], M.SCHEMA)
        why = {tuple(step['min'] for step in s['program']): s for s in library['segments']}
        self.assertEqual(sorted(why), [(1, 10), (3,), (4,), (6,)])
        self.assertEqual(why[(3,)]['why'], ['break'])
        self.assertEqual(why[(3,)]['seen'], 2)
        self.assertEqual(why[(4,)]['why'], ['landing'])
        self.assertEqual(why[(1, 10)]['why'], ['advantage'])
        self.assertEqual(why[(6,)]['why'], ['advantage', 'landing'])
        self.assertEqual(library['counts'], {'0|0|0|free': 3, '1|0|1|free': 1})
        lib = M.Library(library)
        rng = random.Random(1)
        ground = {'ground_or_air': 0, 'wall': 0, 'jumps_used': 0, 'motion_id': 14, 'position': (0.0, 0.0)}
        picks, matched = lib.draw(ground, LINES, rng, 4)
        self.assertTrue(matched and len(picks) == 4)
        self.assertTrue(all(lib.segments[i]['class'] == [False, False, 0, 'free'] for i in picks))
        picks, matched = lib.draw(dict(ground, position=(95.0, 5.0)), LINES, rng, 2)
        self.assertFalse(matched)                   # a different signature falls back to the class
        self.assertEqual(len(picks), 2)
        self.assertEqual(lib.draw(dict(ground, jumps_used=3), LINES, rng, 2), ([], False))
        self.assertEqual(lib.draw(ground, LINES, rng, 0), ([], False))


def native(executable, asset_root, origin):
    import route as R
    from search import Search
    with tempfile.TemporaryDirectory() as folder, R.RouteSession(executable, asset_root, origin) as session:
        log = Path(folder) / 'branches.jsonl.gz'
        with Search(session, 4, 7, branches=16, snapshot_cap=400, branch_log=str(log)) as search:
            for _ in range(5):
                search.round()
            search.dump(Path(folder) / 'archive.json')
        library = M.Library(M.mine([log], 'test'))
        assert library.segments, 'nothing mined from a short search'
        # A mined program runs as written from the standing state.
        with R.RouteServer(session) as server, server.keep((origin.neutral(),) * 170) as stand:
            result = stand.programs([library.program(0, 48)])[0]
            assert not isinstance(result, R.RouteExecutionError), result.stderr
        reports, rows = [], []
        for n in range(2):
            replay_log = Path(folder) / f'replay-{n}.jsonl.gz'
            with Search(session, 4, 7, branches=16, snapshot_cap=400, branch_log=str(replay_log), mined=library) as search:
                for _ in range(5):
                    search.round()
                reports.append(search.report())
            rows.append([json.loads(l) for l in gzip.open(replay_log, 'rt')])
        first, second = reports
        assert first['mined_branches'] > 0, 'no mined branch ran'
        assert first['branches'] == second['branches'] and first['mined_branches'] == second['mined_branches'], 'not reproducible'
        tagged = [r for r in rows[0] if 'mined' in r]
        assert len(tagged) == first['mined_branches'] and all(r['mined']['library'] == 'test' for r in tagged)
        assert all(r['family'] is None for r in tagged)
        assert [r['mined'] for r in rows[0] if 'mined' in r] == [r['mined'] for r in rows[1] if 'mined' in r]
        return {'segments': len(library.segments), 'mined_branches': first['mined_branches'],
                'signature_hits': first['mined_signature_hits'], 'branches': first['branches']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path)
    parser.add_argument('--asset-root', type=Path)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    result = unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.loadTestsFromTestCase(SyntheticTests))
    summary = {'passed': result.wasSuccessful(), 'synthetic_tests': result.testsRun}
    if result.wasSuccessful() and args.executable:
        import route as R
        origin = next((R.Origin(p) for p in R.origin_cases() if p.is_file() and
                       json.loads(p.read_text())['id'] == 'fox-fox11-18'), None)
        if origin is None:
            print('skip: no qualified Fox case')
        else:
            summary['native'] = native(args.executable, args.asset_root, origin)
    if args.report:
        args.report.write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps(summary))
    raise SystemExit(0 if summary['passed'] else 1)


if __name__ == '__main__':
    main()
