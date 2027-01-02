#!/usr/bin/env python3
"""Geometry guidance contracts on synthetic, character-independent obstacles."""
import argparse
import json
from pathlib import Path
import tempfile
import unittest

import geometry
from geometry import CELL, Field, Guide


def field(lines, target=(10, 0)):
    return Field(lines, {0: [target]})


class GeometryTests(unittest.TestCase):
    def test_thin_wall_requires_detour(self):
        f = field([(0, -40, 0, 40, 8, 0, 1)], (30, 0))
        self.assertGreater(f.distance(0, -5, 0), 80)
        self.assertLess(f.distance(0, 20, 0), 12)
        for cell, distance in enumerate(f.distances[0]):
            if distance == 0:
                self.assertFalse(f.blocked[cell])

    def test_a_target_is_not_reached_through_a_wall(self):
        # A target eight units inside a wall: the cells across the wall are within REACH of it and are
        # not at it. Their way is round the wall's end.
        f = field([(0, -40, 0, 40, 8, 0, 1)], (8, 0))
        self.assertEqual(f.distance(0, 6, 0), 0.0)
        self.assertGreater(f.distance(0, -6, 0), 60)
        lift = (40.0, 40.0)
        self.assertGreater(f.distance(0, -6, 0, 80.0, lift), 60)

    def test_costs_spread_from_seeds_round_walls(self):
        # Two places with costs of their own, one behind a wall: a cell takes the cheaper of each
        # seed's cost and its way round, not the nearer seed's.
        f = field([(0, -40, 0, 40, 8, 0, 1)], (30, 0))
        costs = f.spread([(-20, 0, 5.0), (20, 0, 50.0)], scale=2.0)
        at = lambda x, y: costs[f.cell(x, y)]
        self.assertEqual(at(-20, 0), 5.0)
        self.assertAlmostEqual(at(-28, 0), 5.0 + 2.0 * 8, delta=2.0 * CELL)
        self.assertEqual(at(20, 0), 50.0)        # its own seed, cheaper than 5 and the long way round the wall
        self.assertGreater(at(4, 0), 50.0)
        self.assertLess(at(-4, 0), 50.0)

    def test_a_throw_is_a_way_of_its_own(self):
        # A wall between the fighter and its target, and a throw from beside the wall to the target's side
        # at a cost: from the throw's place the way is the throw and what is left, in both the plain and the
        # climbing distances.
        f = field([(0, -40, 0, 40, 8, 0, 1)], (30, 0))
        lift = (40.0, 40.0)
        before, climbed = f.distance(0, -6, 0), f.distance(0, -6, 0, 80.0, lift)
        f.leap([(-6, 0, 20, 0, 10.0)])
        self.assertAlmostEqual(f.distance(0, -6, 0), 10.0 + f.distance(0, 20, 0), delta=CELL)
        self.assertLess(f.distance(0, -6, 0), before - 40)
        self.assertLess(f.distance(0, -6, 0, 80.0, lift), climbed - 40)

    def test_climb_runs_out_above_the_floor(self):
        # A target 100 over a floor, a fighter whose jumps climb 40 and special 40 more: straight up it
        # cannot strike it. A ledge 70 up to one side is in its climb, and the target is in its jumps'
        # from there; the climbing distance from the floor goes by the ledge, the plain one straight up.
        lines = [(-60, 0, 60, 0, 1, 0, 1), (30, 70, 60, 70, 1, 1, 1)]
        f = Field(lines, {0: [(0, 100)]})
        lift = (40.0, 40.0)
        plain, climbed = f.distance(0, 0, 0), f.distance(0, 0, 0, 80.0, lift)
        self.assertLess(plain, 160)
        self.assertGreater(climbed, plain + 20)
        # On the ledge, the whole climb is back: as near as its plain way.
        self.assertAlmostEqual(f.distance(0, 40, 70, 0.0, lift), f.distance(0, 40, 70, 80.0, lift))
        # In the air beside the target with the special spent, the way is down to a floor and back up.
        self.assertGreater(f.distance(0, 0, 80, 20.0, lift), f.distance(0, 0, 80, 60.0, lift) + 50)

    def test_a_climb_is_counted_from_where_in_its_cell_it_begins(self):
        # The ledge again, and a fighter in the air under its height: what it reaches is its height and its climb
        # together, and the same wherever a cell's edge falls between the two.
        f = field([(-60, 0, 60, 0, 1, 0, 1), (30, 70, 60, 70, 1, 0, 1)], target=(0, 100))
        lift = (40.0, 40.0)
        cell = f.open_cell(0, 30)
        bottom = f.centre(cell)[1] - CELL / 2
        whole = [f.distance(0, 0, bottom + within, 46.0 - within, lift) for within in (0.0, 1.0, 2.0, 3.0, 3.9)]
        self.assertEqual(len(set(whole)), 1, whole)
        self.assertGreater(f.distance(0, 0, bottom, 38.0, lift), whole[0])
        # Standing, its body a cell over the floor's line, it has its climb and no more.
        self.assertEqual(f.distance(0, 0, 0, 80.0, lift), f.climbed(0, lift)[f.open_cell(0, 0) * 21 + 20])

    def test_a_fall_reaches_only_what_its_drift_allows(self):
        # A fighter 80 over a wide floor with its jumps spent, a target on the floor 60 to its left: it
        # can fall 80 and drift 40 at a ratio of a half, so it lands short and walks the rest. A target
        # under it is a straight fall; one 30 to the side is within its drift and costs no more than one
        # under it would from that place.
        # (A platform high over it, to make the grid that tall.)
        lines = [(-100, 0, 100, 0, 1, 0, 1), (90, 140, 100, 140, 1, 1, 1)]
        lift = (40.0, 40.0)
        far = Field(lines, {0: [(-60, 4)]})
        table = far.fallen(0, lift, 0.5)
        here = far.open_cell(0, 80)
        self.assertLess(far.distance(0, 0, 80, 0.0, lift), 110)      # the climbing field drifts straight there
        landed = far.distance(0, -40, 4, 80.0, lift)
        self.assertAlmostEqual(table[here], 80 + landed, delta=3 * CELL)
        near = Field(lines, {0: [(-30, 4)]})
        self.assertAlmostEqual(near.fallen(0, lift, 0.5)[near.open_cell(0, 80)], 76, delta=3 * CELL)
        # A ratio of nothing falls straight down.
        self.assertGreater(far.fallen(0, lift, 0.0)[here], far.distance(0, 0, 4, 80.0, lift) + 75)

    def test_via_says_which_seed_is_cheapest_whole(self):
        # Two places to break from, 80 apart on a floor: the left one leaves 50 to go after the break,
        # the right one nothing, and each costs what it leaves. Near the left one it is the cheaper
        # whole and the one named; half way and past, the right one.
        f = Field([(-100, 0, 100, 0, 1, 0, 1)], {0: [(0, 50)]})
        cost, left = f.via([(-40, 4, 50.0, 50.0), (40, 4, 0.0, 0.0)])
        self.assertEqual(left[f.open_cell(-44, 4)], 50.0)      # 4 + 50 against 84
        self.assertEqual(left[f.open_cell(-60, 4)], 50.0)
        self.assertEqual(left[f.open_cell(-4, 4)], 0.0)        # 36 + 50 against 44
        self.assertEqual(left[f.open_cell(60, 4)], 0.0)
        self.assertAlmostEqual(cost[f.open_cell(60, 4)], 20, delta=CELL)
        self.assertAlmostEqual(cost[f.open_cell(-60, 4)], 70, delta=CELL)

    def test_headroom_stops_at_a_ceiling(self):
        # Under a ceiling 40 up a rise is cut short there; beside it, it is all the rise asked for.
        f = Field([(-60, 0, 60, 0, 1, 0, 1), (20, 40, -20, 40, 2, 0, 1)], {0: [(50, 100)]})
        self.assertLessEqual(f.headroom(0, 1, 100.0), 40.0)
        self.assertGreater(f.headroom(0, 1, 100.0), 40.0 - 3 * CELL)
        self.assertEqual(f.headroom(40, 1, 100.0), 100.0)

    def test_a_floor_added_is_priced_as_a_target(self):
        # A floor to stand on, added after the field is made: near it the way is short, from anywhere along it.
        f = Field([(-60, 0, 60, 0, 1, 0, 1), (30, 70, 60, 70, 1, 1, 1)], {0: [(0, 100)]})
        f.add(16, [(30, 70), (45, 70), (60, 70)])
        self.assertLess(f.distance(16, 58, 72), 6)
        self.assertGreater(f.distance(16, -50, 1), 80)
        self.assertLess(f.distance(0, 0, 95), 12)

    def test_a_place_a_shot_broke_a_target_from_is_near_it(self):
        # Across a wall from the target, a place a shot is known to break it from: the way there and the
        # shot's cost, where the way round the wall is longer; with a climb that runs out as well.
        f = field([(0, -40, 0, 40, 8, 0, 1)], (30, 0))
        far = f.distance(0, -30, 0)
        f.shoot({0: [(-20, 0, 10.0)]})
        self.assertAlmostEqual(f.distance(0, -20, 0), 10.0)
        self.assertAlmostEqual(f.distance(0, -30, 0), 20.0, delta=CELL)
        self.assertLess(f.distance(0, -30, 0), far)
        self.assertLess(f.distance(0, 20, 0), 12, 'beside the target the way to it is the shorter')
        self.assertAlmostEqual(f.distance(0, -20, 0, 0.0, (16.0, 12.0)), 10.0)

    def test_blocked_query_has_no_answer(self):
        # A query inside a wall is unknown, never a path through it; the
        # search prices it as the straight line and its corrections take over.
        f = field([(0, -40, 0, 40, 8, 0, 1)])
        self.assertIsNone(f.distance(0, 1, 0))
        self.assertIsNone(f.cell(f.x0 - CELL, f.y0 + CELL))
        self.assertIsNone(f.cell(f.x0 + CELL, f.y0 - CELL))

    def test_floor_query_lifts_to_the_body(self):
        # A standing fighter's position is on its floor line; the cells just
        # above stand in for it, and a ceiling above the target does not.
        f = field([(-40, 0, 40, 0, 1, 0, 1)], (10, 8))
        self.assertLess(f.distance(0, 10, 0), 12)
        ceiling = field([(40, 0, -40, 0, 2, 0, 1)], (0, 30))
        self.assertGreater(ceiling.distance(0, 0, -5), 80)
        self.assertLess(ceiling.distance(0, 0, 20), 12)

    def test_climb_costs_more_than_descent(self):
        f = field([(-100, -100, 100, -100, 1, 1, 1), (-100, 100, 100, 100, 1, 1, 1)], (0, 0))
        self.assertGreater(f.distance(0, 0, -60), f.distance(0, 0, 60))
        self.assertAlmostEqual(f.distance(0, -60, 0), f.distance(0, 60, 0))

    def test_platforms_and_disabled_lines_are_passable(self):
        for platform, enabled in ((1, 1), (0, 0)):
            f = field([(0, -40, 0, 40, 8, platform, enabled)])
            self.assertFalse(any(f.blocked))
            self.assertLess(f.distance(0, -5, 0), 12)

    def test_translation_and_field_selection(self):
        a = field([(0, -40, 0, 40, 8, 0, 1)])
        dx, dy = 13.7, -9.3
        b = field([(dx, -40 + dy, dx, 40 + dy, 8, 0, 1)], (10 + dx, dy))
        self.assertAlmostEqual(a.distance(0, -5, 0), b.distance(0, -5 + dx, dy), delta=CELL)
        clear = field([(0, -40, 0, 40, 8, 1, 1)])
        guide = Guide([(0, a), (60, clear)])
        self.assertEqual(guide.distance(0, -5, 0, 59), a.distance(0, -5, 0))
        self.assertEqual(guide.distance(0, -5, 0, 60), clear.distance(0, -5, 0))


class Stepped:
    """A snapshot's part in Guide.along: lines of which the second is switched off after a given tick."""

    def __init__(self, lines, off, last):
        self.tick, self.lines, self.off, self.last = 0, lines, off, last

    def step(self, pads):
        self.tick += len(pads)
        return {'terminal': self.tick >= self.last}

    def geometry(self):
        return [line[:6] + (0,) if index == 1 and self.tick >= self.off else line for index, line in enumerate(self.lines)]


class AlongTests(unittest.TestCase):
    def test_a_line_switched_off_is_a_sample_of_its_own(self):
        wall, block = (0, -40, 0, 40, 8, 0, 1), (-40, 20, 40, 20, 2, 0, 1)
        track = [{0: (10, 60)}] * 200
        neutral = Guide([(0, Field([wall, block], {0: [(10, 60)]})), (120, Field([wall, block], {0: [(10, 60)]}))])
        guide = Guide.along(Stepped([wall, block], 7, 100), [None] * 100, track, neutral)
        self.assertEqual([tick for tick, _ in guide.samples], [0, 7, 120], 'the same lines again are no new sample')
        # Under the block the target is a way round it, until the block is gone.
        self.assertGreater(guide.distance(0, 10, 0, 6), guide.distance(0, 10, 0, 7) + 20)
        self.assertIs(guide.field_at(130), neutral.samples[1][1], "past the route's end the neutral run's samples stand")


class TableTests(unittest.TestCase):
    def test_kept_tables_are_the_tables_made_in_memory(self):
        lines, lift, seeds = [(0, -40, 0, 40, 8, 0, 1), (-40, 20, 40, 20, 2, 0, 1)], (16.0, 12.0), [(10, 0, 3.0), (-20, 30, 9.0)]
        plain = Field(lines, {0: [(10, 60)]})
        climbed, spread = list(plain.climbed(0, lift)), list(plain.spread(seeds, 0.5, 2.0))
        with tempfile.TemporaryDirectory() as folder:
            try:
                geometry.keep(folder)
                guide = Guide([(0, Field(lines, {0: [(10, 60)]})), (60, Field(lines[:1], {0: [(10, 60)]}))])
                guide.lift = lift
                guide.prepare([0])
                kept = guide.samples[0][1]
                self.assertEqual(list(kept.climbed(0, lift)), climbed)
                self.assertEqual(list(kept.spread(seeds, 0.5, 2.0)), spread)
                self.assertNotEqual(list(guide.samples[1][1].climbed(0, lift)), climbed, 'other lines are another table')
                files = sorted(Path(folder).iterdir())
                self.assertEqual(len(files), 3, 'one file a table, and the same table asked again is the same file')
                Field(lines, {0: [(10, 60)]}).climbed(0, lift)
                self.assertEqual(sorted(Path(folder).iterdir()), files)
            finally:
                geometry.TABLES = None


def check_inside():
    """A block is solid all through, whatever its size; what lies under a floor with no ceiling of its own is open, and so is a room; a block a target lies in stays as it was."""
    wall = lambda x, y0, y1, kind: (x, y0, x, y1, kind, 0, 1)
    block = [(0.0, 60.0, 80.0, 60.0, 1, 0, 1), (80.0, 0.0, 0.0, 0.0, 2, 0, 1), wall(0.0, 0.0, 60.0, 8), wall(80.0, 60.0, 0.0, 4)]
    ground = [(-100.0, -60.0, 200.0, -60.0, 1, 0, 1)]
    field = Field(block + ground, {0: [(140.0, 20.0)]})
    assert all(field.blocked[field.cell(x, y)] for x in (10.0, 40.0, 70.0) for y in (10.0, 30.0, 50.0)) and field.open_cell(40.0, 30.0) is None
    assert not any(field.blocked[field.cell(x, y)] for x, y in ((40.0, 80.0), (40.0, -20.0), (-20.0, 30.0), (100.0, 30.0)))
    within = Field(block + ground, {0: [(40.0, 30.0)]})
    assert not within.blocked[within.cell(40.0, 30.0)] and within.struck([(40.0, 30.0)])


def main():
    check_inside()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path)  # gate interface; no native process needed
    parser.add_argument('--asset-root', type=Path)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    loader = unittest.defaultTestLoader
    result = unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite(
        [loader.loadTestsFromTestCase(GeometryTests), loader.loadTestsFromTestCase(AlongTests),
         loader.loadTestsFromTestCase(TableTests)]))
    if args.report:
        args.report.write_text(json.dumps({'passed': result.wasSuccessful(), 'tests': result.testsRun}) + '\n')
    raise SystemExit(0 if result.wasSuccessful() else 1)


if __name__ == '__main__':
    main()
