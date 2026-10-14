#!/usr/bin/env python3
"""Geometry guidance contracts on synthetic, character-independent obstacles."""
import argparse
import json
import math
from pathlib import Path
import unittest

from geometry import CELL, Field, Guide


def field(lines, target=(10, 0)):
    return Field(lines, {0: [target]}, wall_aware=True)


class GeometryTests(unittest.TestCase):
    def test_thin_wall_requires_detour(self):
        f = field([(0, -40, 0, 40, 8, 0, 1)])
        # Both queries are near the same wall, but on opposite sides.
        self.assertGreater(f.distance(0, -1, 0), 80)
        self.assertLess(f.distance(0, 1, 0), 12)
        for x in (-1e-5, 1e-5):
            connections = f.connections(x, 0)
            self.assertTrue(connections)
            self.assertTrue(all(f.centre(c)[0] * x > 0 for c, _ in connections))
        # The target's attack-radius circle must not seed through the wall.
        for cell, distance in enumerate(f.distances[0]):
            if distance == 0:
                self.assertGreater(f.centre(cell)[0], 0)

    def test_boundary_departure_uses_surface_normal(self):
        for line, point, component, sign in [
                ((-40, 0, 40, 0, 1, 0, 1), (0, 0), 1, 1),
                ((40, 0, -40, 0, 2, 0, 1), (0, 0), 1, -1),
                ((0, 40, 0, -40, 4, 0, 1), (0, 0), 0, 1),
                ((0, -40, 0, 40, 8, 0, 1), (0, 0), 0, -1)]:
            with self.subTest(kind=line[4]):
                f = field([line])
                connections = f.connections(*point)
                self.assertTrue(connections)
                self.assertTrue(all(f.centre(c)[component] * sign > 0 for c, _ in connections))

    def test_ceiling_never_lifts_query_through_surface(self):
        f = field([(40, 0, -40, 0, 2, 0, 1)], (0, 10))
        self.assertGreater(f.distance(0, 0, -1), 80)
        self.assertLess(f.distance(0, 0, 1), 12)
        self.assertTrue(all(f.centre(c)[1] < 0 for c, _ in f.connections(0, -1)))

    def test_corner_and_slope_connectors(self):
        f = field([(-40, 0, 0, 0, 1, 0, 1), (0, 0, 0, -40, 4, 0, 1)])
        connections = f.connections(-1, 1)
        self.assertTrue(connections)
        self.assertTrue(all(not (f.centre(c)[0] < 0 and f.centre(c)[1] < 0)
                            for c, _ in connections))
        slope = field([(-32, -16, 32, 16, 1, 0, 1)])
        self.assertFalse(slope.visible(-2, 2, 2, -2))
        self.assertFalse(slope.visible(-40, -20, 40, 20))  # collinear
        self.assertTrue(slope.visible(-2, 4, 2, 6))
        for y in (-.01, .01):
            connections = slope.connections(0, y)
            self.assertTrue(connections)
            self.assertTrue(all((yy - xx / 2) * y > 0
                                for c, _ in connections for xx, yy in [slope.centre(c)]))
        # Supercover must not leave a navigable grid edge crossing a sliver.
        for cell in range(len(slope.blocked)):
            if slope.blocked[cell]:
                continue
            i, j = cell % slope.width, cell // slope.width
            for di, dj in ((1, 0), (0, 1), (1, 1), (-1, 1)):
                ni, nj = i + di, j + dj
                if 0 <= ni < slope.width and 0 <= nj < slope.height:
                    other = nj * slope.width + ni
                    if not slope.blocked[other] and not (di and dj and (
                            slope.blocked[j * slope.width + ni] or slope.blocked[nj * slope.width + i])):
                        self.assertTrue(slope.visible(*slope.centre(cell), *slope.centre(other)))

    def test_unresolved_is_finite_and_expensive(self):
        box = [(-20, -20, 20, -20, 1, 0, 1), (20, -20, 20, 20, 8, 0, 1),
               (20, 20, -20, 20, 2, 0, 1), (-20, 20, -20, -20, 4, 0, 1)]
        f = field(box, (40, 0))
        for point in ((0, 0), (19, 0), (f.x0 - 1, 0)):
            value = f.distance(0, *point)
            self.assertTrue(math.isfinite(value))
            self.assertGreaterEqual(value, f.unresolved[0])
        self.assertLess(f.distance(0, 30, 0), f.unresolved[0])
        self.assertIsNone(f.cell(f.x0 - .01, f.y0 + CELL))
        self.assertIsNone(f.cell(f.x0 + CELL, f.y0 - .01))

    def test_platforms_and_disabled_lines_are_passable(self):
        for platform, enabled in ((1, 1), (0, 0)):
            f = field([(0, -40, 0, 40, 8, platform, enabled)])
            self.assertFalse(any(f.blocked))
            self.assertTrue(f.visible(-1, 0, 10, 0))
            self.assertLess(f.distance(0, -1, 0), 12)

    def test_translation_and_field_selection(self):
        a = field([(0, -40, 0, 40, 8, 0, 1)])
        dx, dy = 13.7, -9.3
        b = field([(dx, -40 + dy, dx, 40 + dy, 8, 0, 1)], (10 + dx, dy))
        self.assertAlmostEqual(a.distance(0, -1, 0), b.distance(0, -1 + dx, dy))
        clear = field([(0, -40, 0, 40, 8, 1, 1)])
        guide = Guide([(0, a), (60, clear)])
        self.assertEqual(guide.distance(0, -1, 0, 59), a.distance(0, -1, 0))
        self.assertEqual(guide.distance(0, -1, 0, 60), clear.distance(0, -1, 0))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path)  # gate interface; no native process needed
    parser.add_argument('--asset-root', type=Path)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(GeometryTests))
    if args.report:
        args.report.write_text(json.dumps({'passed': result.wasSuccessful(), 'tests': result.testsRun}) + '\n')
    raise SystemExit(0 if result.wasSuccessful() else 1)


if __name__ == '__main__':
    main()
