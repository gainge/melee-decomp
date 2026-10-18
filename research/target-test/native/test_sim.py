#!/usr/bin/env python3
"""Simulation wrapper contracts: rays and actions on synthetic input, then on
Fox's origin that tick and program steps are deterministic and replay by their
pads from the root, a fresh server and a cold run; that forked episodes are
independent; that observations are well-formed; and that the calibrated
attributes order as the physics does. Skips the native part without cases."""
import argparse
from collections import OrderedDict
import json
import math
from pathlib import Path
import random
import unittest

import route as R
from navigation import Maneuver
import sim as S
from sim import Actions, Attributes, Goal, OBSERVATION_NAMES, Sim, SimBatch, World, observation, rays

STEPS = 40


def fake_state(**overrides):
    state = dict(tick=100, terminal=False, outcome=0, remaining_targets=10, broken_targets=0, break_order='0',
                 match_frames=0, timer_seconds=0, timer_subframes=0, stock=1, rng_seed=0, motion_id=14,
                 anim_frame=3.0, allow_interrupt=0, ground_or_air=0, facing=1, jumps_used=0, percent=0.0,
                 jumpsquat=3.0, on_platform=0, input_disabled=0, wall=0, wall_jumps_used=0, can_wall_jump=1,
                 items=0, own_items=0, position=[0.0, 0.0], velocity=[0.0, 0.0], hash='0' * 16)
    state.update(overrides)
    return state


def stub_world(lines):
    """A World over synthetic lines with no server: enough for observations."""
    world = World.__new__(World)
    world.lines, world.guide, world.track, world._fields, world._buckets = lines, None, [], OrderedDict(), {}
    return world


class SyntheticTests(unittest.TestCase):
    def test_rays(self):
        wall = (10, -40, 10, 40, 8, 0, 1)
        floor = (-40, -4, 40, -4, 1, 0, 1)
        platform = (-40, 20, 40, 20, 1, 1, 1)
        disabled = (-5, -40, -5, 40, 4, 0, 0)
        out = rays([wall, floor, platform, disabled], 0, 0, count=16, length=120)
        self.assertEqual(len(out), 16)
        self.assertAlmostEqual(out[0][0], 10 / 120)          # right: the wall
        self.assertEqual(out[0][1], 1.0)
        self.assertAlmostEqual(out[12][0], 4 / 120)          # down: the floor
        self.assertAlmostEqual(out[4][1], 20 / 120)          # up: the platform, in its own column
        self.assertEqual(out[4][0], 1.0)
        self.assertEqual(out[8], (1.0, 1.0))                 # left: the disabled line does not count
        mirrored = rays([(-10, -40, -10, 40, 4, 0, 1)], 0, 0, count=16, length=120)
        self.assertAlmostEqual(mirrored[8][0], out[0][0])

    def test_actions(self):
        origin = FakeOrigin()
        actions = Actions(origin)
        self.assertEqual(actions.size, 90)
        self.assertEqual(actions.names[0], 'neutral/none')
        self.assertEqual(actions.decode(actions.names.index('up-right/jump-hold')), ('up-right', 'jump-hold'))
        tap = actions.pads(actions.names.index('right/jump-tap'), 6)
        self.assertEqual(len(tap), 6)
        self.assertTrue(S.pressed(tap[0], 'X') and not any(S.pressed(p, 'X') for p in tap[1:]))
        hold = actions.pads(actions.names.index('right/jump-hold'), 6)
        self.assertTrue(all(S.pressed(p, 'X') for p in hold))
        # A press the previous pad already holds gets a release tick first.
        again = actions.pads(actions.names.index('right/jump-tap'), 6, previous=hold[-1])
        self.assertFalse(S.pressed(again[0], 'X'))
        self.assertTrue(S.pressed(again[1], 'X'))
        self.assertEqual(len(again), 6)
        single = actions.pads(actions.names.index('right/jump-tap'), 1, previous=hold[-1])
        self.assertEqual(len(single), 1)
        shield = actions.pads(actions.names.index('down-left/shield'), 3)
        self.assertTrue(S.pressed(shield[0], 'L'))
        self.assertEqual(R.RECORD.unpack(shield[0].record)[1], S.TRIGGER + origin.pad_origin[6])
        cstick = actions.pads(actions.names.index('neutral/c-up'), 2)
        self.assertEqual(R.RECORD.unpack(cstick[0].record)[6], 80 + 128 + origin.cstick_origin[1])

    def test_observation(self):
        wall = (20, -40, 20, 40, 8, 0, 1)
        floor = (-60, 0, 60, 0, 1, 0, 1)
        world = stub_world([wall, floor])
        attributes = Attributes(short_hop=10, full_hop=30, double_jump=35, jumps_max=2, run_speed=2,
                                air_speed=1, fall_speed=3, fast_fall_speed=3.5)
        obs = observation(world, fake_state(), Goal.point(-30, 0), attributes)
        self.assertEqual(len(obs), len(OBSERVATION_NAMES))
        self.assertTrue(all(math.isfinite(v) for v in obs))
        named = dict(zip(OBSERVATION_NAMES, obs))
        for flag in ('airborne', 'on_platform', 'can_wall_jump', 'input_disabled', 'allow_interrupt', 'actionable',
                     'goal_has_path'):
            self.assertIn(named[flag], (0.0, 1.0), flag)
        self.assertEqual(named['category_free'], 1.0)
        self.assertEqual(named['attribute_jumps_max'], 0.4)
        self.assertEqual(named['jumps_left'], 0.4)
        self.assertLess(named['goal_descent_x'], 0)
        self.assertGreater(named['goal_path'], 0)
        self.assertAlmostEqual(named['ray_0_solid'], 20 / S.RAY_MAX)
        none = dict(zip(OBSERVATION_NAMES, observation(world, fake_state(), None, attributes)))
        self.assertTrue(all(none[name] == 0.0 for name in S.GOAL_NAMES))
        inside = dict(zip(OBSERVATION_NAMES, observation(world, fake_state(position=[20.5, 10.0]), Goal.point(-30, 0), attributes)))
        self.assertEqual((inside['goal_path'], inside['goal_has_path']), (-1.0, 0.0))
        attacking = dict(zip(OBSERVATION_NAMES, observation(world, fake_state(motion_id=44), None, attributes)))
        self.assertEqual((attacking['category_attack'], attacking['actionable']), (1.0, 0.0))
        # Goal fields are shared within a goal cell and separate across cells.
        a = world.field_for(Goal.point(-30, 0), 0)
        self.assertIs(a, world.field_for(Goal.point(-29, 1), 0))
        self.assertIsNot(a, world.field_for(Goal.point(-50, 0), 0))


class FakeOrigin:
    """Enough of route.Origin to build pads: a centred controller."""
    pad_origin = bytes(12)
    cstick_origin = (0, 0)

    def pad(self, buttons=(), stick=(0, 0), cstick=(0, 0), triggers=(0, 0)):
        return R.Origin.pad(self, buttons, stick, cstick, triggers)

    def neutral(self):
        return self.pad()


def native(session, origin):
    with World(session) as world:
        attributes = world.attributes
        assert attributes.full_hop > attributes.short_hop > 0, attributes
        assert attributes.double_jump > 0 and attributes.jumps_max >= 1
        assert attributes.run_speed > 0 and attributes.fall_speed > 0
        assert attributes.fast_fall_speed >= attributes.fall_speed
        assert attributes.specials and attributes.special_rise is not None and attributes.special_rise > 0, attributes.specials
        assert Attributes(**json.loads(Attributes.path(world).read_text())['attributes']) == attributes
        start = world.start((origin.neutral(),) * S.SETTLE)
        assert not start.state['ground_or_air'] and not start.state['input_disabled']
        goal = Goal.target(0)
        rng = random.Random(7)
        actions = [rng.randrange(world.actions.size) for _ in range(STEPS)]
        with Sim(world, start, goal) as a, Sim(world, start, goal) as b:
            first = a.observe()
            assert len(first) == len(OBSERVATION_NAMES) and all(math.isfinite(v) for v in first)
            hashes = []
            for action in actions:
                obs, info = a.step_ticks(action)
                hashes.append(info['state']['hash'])
                if info['done']:
                    break
            # Stepping A left B and the start untouched; B then follows A exactly.
            assert b.state['hash'] == start.state['hash'] == start.snapshot.state['hash'], 'fork not independent'
            for action, expected in zip(actions, hashes):
                _, info = b.step_ticks(action)
                assert info['state']['hash'] == expected, 'tick steps are not deterministic'
            assert a.pads == b.pads
            with world.root.keep(a.pads) as replayed:
                assert replayed.state['hash'] == a.state['hash'], 'pads do not replay from the root'
            with R.RouteServer(session) as fresh:
                state = fresh.step(a.route().pads)
            assert {k: v for k, v in state.items() if k != 'hash'} == {k: v for k, v in a.state.items() if k != 'hash'}
            cold = world.verify(a)
            ticks = len(a.pads)
            program = Maneuver.sample(a.state, 1, random.Random(3)).program(origin, a.state, 120)
            if not a.done:
                obs, result = a.step_program(program)
                assert a.state['hash'] == result.state['hash']
                assert len(a.pads) == ticks + sum(result.durations)
        # A pipelined batch (every request sent before any reply is read) gives
        # each sim the states its own sequential steps give.
        rounds = [actions[i:i + 4] for i in range(0, 20, 4)]
        with SimBatch(world, [start] * 4, [goal] * 4) as batch:
            together = [[(info['state']['hash'], obs) for obs, info in batch.step_all(round)] for round in rounds]
        for column in range(4):
            with Sim(world, start, goal) as single:
                for round, expected in zip(rounds, together):
                    obs, info = single.step_ticks(round[column])
                    assert (info['state']['hash'], obs) == expected[column], 'batched steps differ from single ones'
        if world.binary:
            # The binary state reply decodes to the JSON reply's dict, floats
            # included (the server prints them with %.9g and reads them back).
            with start.snapshot.keep() as by_json, start.snapshot.keep() as by_record:
                for action in actions[:12]:
                    pads = world.actions.pads(action, 6)
                    assert by_record.step(pads, binary=True) == by_json.step(pads), 'binary state differs from JSON'
        else:
            print('note: this server has no binary state reply')
        start.close()
        return {'attributes': json.loads(json.dumps(attributes.__dict__)), 'steps': len(hashes),
                'final_tick': ticks, 'cold_ticks': cold.ticks}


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
