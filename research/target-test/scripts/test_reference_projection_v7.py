import json
import unittest

from audit_gdb_inputs import BASE
from audit_transition_probe import first_difference
from project_reference_v6 import project as project_v6
from project_reference_v7 import as_v6, project
from reference_partmaps_controls_v1 import controls

TRIAL = BASE/'local/gdb-r21/partmaps-01/result.json'


@unittest.skipUnless(TRIAL.exists(), 'Local part-map capture required')
class PartMapProjectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = json.loads(TRIAL.read_text())
        cls.baseline, cls.view = project(cls.raw)

    def test_old_full_route_view_is_recovered(self):
        old = json.loads((BASE/'local/gdb-r21/invocation-01/result.json').read_text())
        self.assertIsNone(first_difference(as_v6(self.baseline), project_v6(old)[0]))

    def test_new_graph_and_asset_identities_replace_old_exclusions(self):
        self.assertEqual(len(self.view.identities), 370)
        self.assertEqual(len(self.view.interpolation_addresses), 46)
        self.assertFalse(any(x['reason'] in ('part_mapping', 'interpolation_joint') for x in self.view.exclusions))
        self.assertEqual(len(self.baseline['records']['partmap_points']), 97)

    def test_relocation_and_corruption_controls(self):
        result = controls(self.raw, self.baseline, self.view)
        self.assertEqual(result['synthetic_relocation_locations'], 71451)
        self.assertEqual([r['result'] for r in result['mutations']], ['rejected']*7+['different'])


if __name__ == '__main__':
    unittest.main()
