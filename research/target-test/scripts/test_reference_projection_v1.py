"""Counterexamples for identity erasure, numeric rounding and lost input history."""
import copy
import json
import unittest

from project_reference_v1 import BASE, project
from audit_transition_probe import first_difference

TRIAL = BASE / 'local/gdb-r21/route-aligned-02/result.json'


from reference_projection_controls_v1 import replace_bytes, relocate, counterexamples


@unittest.skipUnless(TRIAL.exists(), 'Requires accepted full route fixture')
class ProjectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = json.loads(TRIAL.read_text())
        cls.baseline, cls.view = project(cls.raw)

    def test_fresh_repeat_equal(self):
        other = json.loads((TRIAL.parent.parent / 'route-aligned-03/result.json').read_text())
        self.assertIsNone(first_difference(self.baseline, project(other)[0]))

    def test_dynamic_relocation_is_equal(self):
        changed, count = relocate(self.raw, self.view)
        self.assertGreater(count, 10000)
        self.assertIsNone(first_difference(self.baseline, project(changed)[0]))

    def test_counterexamples(self):
        self.assertEqual(len(counterexamples(self.raw, self.baseline)), 15)

    def test_unknown_field_rejected(self):
        for path in ((), ('samples', 0), ('geometry_points', 0, 'items', 0)):
            changed = copy.deepcopy(self.raw)
            obj = changed
            for key in path:
                obj = obj[key]
            obj['new_uncatalogued_field'] = '00000000'
            with self.assertRaisesRegex(ValueError, 'inventory mismatch'):
                project(changed)

    def test_missing_field_and_truncated_payload_rejected(self):
        changed = copy.deepcopy(self.raw)
        del changed['samples'][0]['copy']
        with self.assertRaisesRegex(ValueError, 'inventory mismatch'):
            project(changed)
        changed = copy.deepcopy(self.raw)
        changed['samples'][0]['copy'] = '00'
        with self.assertRaisesRegex(ValueError, 'Payload size'):
            project(changed)

    def test_unresolved_excluded_bytes_are_explicit(self):
        changed = copy.deepcopy(self.raw)
        replace_bytes(changed, ('geometry_points', 0, 'fighter_hit_capsules'), 72, '817ffffc')
        self.assertIsNone(first_difference(self.baseline, project(changed)[0]))
        self.assertIn({'path': ['geometry_points', 0, 'fighter_hit_capsules'], 'offset': 72,
                       'bytes': 4, 'reason': 'hit_joint'}, self.view.exclusions)

    def test_list_order_is_preserved(self):
        changed = copy.deepcopy(self.raw)
        items = changed['geometry_points'][0]['items']
        items[0], items[1] = items[1], items[0]
        with self.assertRaisesRegex(ValueError, 'traversal'):
            project(changed)


if __name__ == '__main__':
    unittest.main()
