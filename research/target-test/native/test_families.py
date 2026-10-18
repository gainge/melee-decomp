#!/usr/bin/env python3
"""Proposal family contracts: direction classes follow the facing, technique
names map to their classes, a state's openings come from its techniques, and
the bandit's weights start neutral, grow with advantage, clip above, floor
below and draw reproducibly. Then on Fox's origin, a short family-weighted
search runs, credits families and is reproducible for its seed. Skips the
native part without cases."""
import argparse
import json
from pathlib import Path
import random
import unittest

import families as F


class SyntheticTests(unittest.TestCase):
    def test_direction_classes_follow_facing(self):
        self.assertEqual(F.direction_class((0, 0), 1), 'neutral')
        self.assertEqual(F.direction_class((80, 0), 1), 'forward')
        self.assertEqual(F.direction_class((80, 0), -1), 'back')
        self.assertEqual(F.direction_class((-57, 57), -1), 'up-forward')
        self.assertEqual(F.direction_class((0, -80), 1), 'down')
        self.assertEqual(F.direction_class((75, -27), 1), 'forward')      # a shallow angle stays forward
        self.assertEqual(F.direction_class((57, -57), -1), 'down-back')

    def test_technique_classes(self):
        self.assertEqual(F.technique_class('wavedash-down-left'), 'wavedash')
        self.assertEqual(F.technique_class('wall-jump-in-left-up20'), 'wall-jump')
        self.assertEqual(F.technique_class('fast-fall'), 'fast-fall')
        self.assertIsNone(F.technique_class('nothing-like-it'))
        openings = F.openings_for({'ground_or_air': 0}, ['short-hop-neutral', 'short-hop-left', 'wavedash-down'])
        self.assertEqual(openings[:3], ['plain', 'tech:short-hop', 'tech:wavedash'])
        self.assertEqual(len(openings), 3 + len(F.TRIGGERS))

    def test_bandit_weights(self):
        b = F.Bandit(beta=0.5, w_max=8.0, floor=0.1)
        sclass, good, bad = (False, False), ('plain', 'jump', 'forward'), ('plain', 'shield', 'back')
        self.assertEqual(b.weight(sclass, good), 1.0)
        for _ in range(5):
            b.observe(sclass, good, 0.6)
            b.observe(sclass, bad, -2.0)
        self.assertAlmostEqual(b.weight(sclass, good), min(8.0, 2.718281828 ** 1.2), places=3)
        self.assertEqual(b.weight(sclass, bad), 0.1)
        b.observe(sclass, good, 50.0)
        self.assertEqual(b.weight(sclass, good), 8.0)
        self.assertEqual(b.weight((True, False), good), 1.0)      # another state class is untouched
        draws = b.choose(sclass, [good, bad], random.Random(1), 200)
        self.assertGreater(draws.count(good), 150)
        self.assertEqual(draws, b.choose(sclass, [good, bad], random.Random(1), 200))
        summary = b.summary()
        self.assertEqual(summary['arms'], 2)
        self.assertEqual(summary['best'][0]['family'], list(good))


def native(session, origin):
    from search import Moves, Search
    import route as R
    # Every triggered kind and every family build a valid program from the
    # standing state and from an airborne one.
    moves = Moves(origin, random.Random(3))
    with R.RouteServer(session) as server, server.keep() as root:
        stand = root.keep((origin.neutral(),) * 170)
        try:
            grounded = stand.state
            airborne = dict(grounded, ground_or_air=1, jumps_used=1)
            for state in (grounded, airborne):
                for kind in ('waveland', 'apex', 'apex-chain', 'wall-jump', 'land'):
                    steps = moves.triggered(state, kind)
                    assert steps and all(isinstance(step, R.Step) for step in steps), kind
                for family in moves.candidates(state)[::7]:
                    program = moves.program_for(48, state, family)
                    assert isinstance(program, R.Program) and program.steps, family
                result = stand.programs([R.Program(tuple(moves.triggered(grounded, 'apex-chain')), 200)])[0]
                assert not isinstance(result, R.RouteExecutionError), result.stderr
        finally:
            stand.close()
    reports = []
    for _ in range(2):
        with Search(session, 4, 7, branches=16, snapshot_cap=400, families=True) as search:
            for _ in range(6):
                search.round()
            reports.append(search.report())
    first, second = reports
    assert first['families']['observations'] > 0, 'no family was credited'
    assert first['branches'] == second['branches'] and first['families'] == second['families'], 'not reproducible'
    return {'observations': first['families']['observations'], 'arms': first['families']['arms'],
            'best': first['families']['best'][:3]}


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
            with R.RouteSession(args.executable, args.asset_root, origin) as session:
                summary['native'] = native(session, origin)
    if args.report:
        args.report.write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps(summary))
    raise SystemExit(0 if summary['passed'] else 1)


if __name__ == '__main__':
    main()
