import copy
import json
import unittest

from audit_gdb_inputs import BASE
from audit_transition_probe import first_difference
from build_joint_bindings_report_v1 import victim_diagnostics
from project_reference_v2 import project
from reference_joint_controls_v1 import controls
from reference_projection_controls_v1 import replace_bytes

TRIAL = BASE / 'local/gdb-r21/joint-bindings-01/result.json'


@unittest.skipUnless(TRIAL.exists(), 'Requires retained joint binding capture')
class JointProjectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = json.loads(TRIAL.read_text())
        cls.canonical, cls.view = project(cls.raw)

    def test_relocation_and_joint_counterexamples(self):
        result = controls(self.raw, self.canonical, self.view)
        self.assertIsNone(result['relocation_difference'])
        self.assertEqual(len(result['mutations']), 3)

    def test_missing_snapshot_rejected(self):
        changed = copy.deepcopy(self.raw)
        changed['joint_points'].pop()
        with self.assertRaisesRegex(ValueError, 'coverage'):
            project(changed)

    def test_unknown_node_field_rejected(self):
        changed = copy.deepcopy(self.raw)
        changed['joint_points'][0]['nodes'][0]['extra'] = '00000000'
        with self.assertRaisesRegex(ValueError, 'inventory'):
            project(changed)

    def test_input_history_still_compared(self):
        changed = copy.deepcopy(self.raw)
        replace_bytes(changed, ('samples', 129, 'gameplay', 'control', 'input'), 60, '00000001')
        self.assertIsNotNone(first_difference(self.canonical, project(changed)[0]))

    def test_numeric_bits_still_compared(self):
        changed = copy.deepcopy(self.raw)
        replace_bytes(changed, ('samples', 0, 'gameplay', 'fighter', 'position'), 8, '80000000')
        self.assertIsNotNone(first_difference(self.canonical, project(changed)[0]))

    def test_disabled_joint_remains_explicitly_excluded(self):
        changed = copy.deepcopy(self.raw)
        gap = next(x for x in self.view.exclusions if x['reason'] == 'inactive_hit_joint')
        replace_bytes(changed, gap['path'], gap['offset'], '03030303')
        self.assertIsNone(first_difference(self.canonical, project(changed)[0]))

    def test_zero_replacement_cursor_does_not_hide_remembered_victims(self):
        diagnostics = victim_diagnostics(self.raw)
        self.assertEqual(len(diagnostics), 14)
        self.assertEqual({d['previously_seen_target_slot'] for d in diagnostics}, {202, 208})
        for entry in diagnostics:
            geometry = next(p for p in self.raw['geometry_points'] if p['tick'] == entry['tick'])
            capsules = bytes.fromhex(geometry['fighter_hit_capsules'])
            self.assertEqual(capsules[entry['hitbox'] * 312 + 68], 0)
            self.assertFalse(entry['present_in_current_item_list'])


if __name__ == '__main__':
    unittest.main()
