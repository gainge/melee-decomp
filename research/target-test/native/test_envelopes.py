#!/usr/bin/env python3
"""Projectile envelope contracts: on synthetic data, reach offsets seed a
target's field from firing positions (mirrored, at the flight's cost, beyond
the ordinary strike radius) and covering finds the variant whose trajectory
passes a target offset; then on Fox's origin, the measured envelope holds
lasers beyond strike range, caches, and a covering strike's program replays
from the standing state as the pads it held. Skips the native part without
cases."""
import argparse
import json
from pathlib import Path
import unittest

import route as R
from envelopes import COVER, Envelope, MIN_RANGE, VARIANTS
from geometry import CELL, Field


class SyntheticTests(unittest.TestCase):
    def envelope(self):
        # A laser straight ahead at 4 units a tick for 30 ticks, and a lob.
        laser = [(dt, 4.0 * dt, 0.0) for dt in range(1, 31)]
        lob = [(dt, 2.0 * dt, 3.0 * dt - 0.1 * dt * dt) for dt in range(1, 31)]
        return Envelope({'ground/forward/tap': laser, 'air/up/tap': lob, 'ground/down/tap': []})

    def test_reach_is_coarse_beyond_strike_range(self):
        reach = self.envelope().reach(CELL)
        self.assertTrue(reach)
        self.assertTrue(all((dx * dx + dy * dy) ** .5 >= MIN_RANGE - CELL for dx, dy, _ in reach))
        self.assertEqual(reach, sorted(reach, key=lambda p: p[2]))
        self.assertLess(len(reach), 60)

    def test_covering_names_the_variant_and_its_tick(self):
        e = self.envelope()
        self.assertEqual(e.covering(80, 0), [('ground/forward/tap', 20)])
        self.assertEqual(e.covering(10, 0), [])      # ordinary strikes' business
        e.merge(Envelope({'ground/back/tap': [(45, 8.0, 2.0)]}))   # a boomerang returning past the fighter
        self.assertEqual(e.covering(10, 0), [('ground/back/tap', 45)])
        self.assertEqual(e.covering(80, -60), [])
        names = [name for name, _ in e.covering(40, 20)]
        self.assertIn('air/up/tap', names)

    def test_reach_seeds_the_field_from_firing_positions(self):
        reach = [(dx, dy, dt * 2.0) for dx, dy, dt in self.envelope().reach(CELL)]
        plain = Field([(-200, -4, 200, -4, 1, 0, 1)], {0: [(0, 0)]})
        seeded = Field([(-200, -4, 200, -4, 1, 0, 1)], {0: [(0, 0)]}, reach)
        # 100 units from the target: a 25-tick laser prices at 50 units, not 100.
        for x in (100, -100):
            self.assertGreater(plain.distance(0, x, 2), 80)
            self.assertLess(seeded.distance(0, x, 2), 60)
            self.assertGreater(seeded.distance(0, x, 2), 40)
        # Near the target nothing changed.
        self.assertEqual(plain.distance(0, 5, 2), seeded.distance(0, 5, 2))

    def test_merge_adds_only_new_points(self):
        e = self.envelope()
        before = sum(len(p) for p in e.variants.values())
        self.assertFalse(e.merge(Envelope({'ground/forward/tap': e.variants['ground/forward/tap'][:5]})))
        self.assertTrue(e.merge(Envelope({'ground/forward/tap': [(31, 124.0, 0.0)], 'air/down/tap': [(3, 0.0, -9.0)]})))
        self.assertEqual(sum(len(p) for p in e.variants.values()), before + 2)
        self.assertEqual(e.covering(124, 0), [('ground/forward/tap', 31)])

    def test_strike_program_holds_for_the_flight(self):
        origin = FakeOrigin()
        program = self.envelope().strike(origin, 'air/up/tap', -1, 3, 20, 200)
        self.assertEqual(program.limit, 200)
        self.assertEqual(program.steps[0].pad, origin.pad(('X',)))
        self.assertEqual(program.steps[1].until, 'falling')
        self.assertEqual(program.steps[2].pad, origin.pad(('B',), (0, 80)))
        self.assertEqual(program.steps[-1].max, 39)      # due at 20 after a one-tick press, plus margin
        self.assertTrue(all(v.name for v in VARIANTS))


class FakeOrigin:
    def pad(self, buttons=(), stick=(0, 0), cstick=(0, 0), triggers=(0, 0)):
        return (tuple(buttons), tuple(stick), tuple(cstick), tuple(triggers))

    def neutral(self):
        return self.pad()


def native(session, origin):
    with R.RouteServer(session) as server, server.keep() as root:
        path = Envelope.path(origin, session)
        envelope = Envelope.load_or_calibrate(root, origin, session)
        assert not envelope.empty, 'Fox has lasers'
        assert path.is_file() and Envelope.load_or_calibrate(root, origin, session).variants == envelope.variants
        farthest = max((p for points in envelope.variants.values() for p in points), key=lambda p: abs(p[1]))
        far = abs(farthest[1])
        assert far > MIN_RANGE, f'a laser reaches only {far}'
        # A covering strike from the standing state replays as the pads it held
        # and reaches the same state cold.
        stand = root.keep()
        try:
            program = R.Program([R.Step(origin.neutral(), 0, 200, 'grounded'),
                                 R.Step(origin.neutral(), 0, 200, 'actionable')], 400)
            result = stand.programs([program])[0]
            if result.pads:
                stand.step(result.pads)
            state = stand.state
            facing = 1 if state['facing'] > 0 else -1
            found = envelope.covering(farthest[1], farthest[2], COVER)
            assert found, 'the farthest point covers itself'
            name, dt = found[0]
            strike = envelope.strike(origin, name, facing, round(state['jumpsquat']), dt, 400)
            fired = stand.programs([strike])[0]
            assert not isinstance(fired, R.RouteExecutionError), fired.stderr
            replayed = stand.branches([fired.pads])[0]
            assert replayed == fired.state, 'strike pads replay to the strike state'
        finally:
            stand.close()
        return {'variants': {name: len(points) for name, points in envelope.variants.items() if points},
                'reach_cells': len(envelope.reach()), 'farthest': far, 'strike': name, 'strike_ticks': dt}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path)
    parser.add_argument('--asset-root', type=Path)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    result = unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.loadTestsFromTestCase(SyntheticTests))
    summary = {'passed': result.wasSuccessful(), 'synthetic_tests': result.testsRun}
    if result.wasSuccessful() and args.executable:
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
