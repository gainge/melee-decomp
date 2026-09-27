import copy
import json
import unittest

from audit_gdb_inputs import BASE
from two_jolt_timeline_v1 import timeline


class CapturedTwoJoltTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = BASE / 'local/gdb-r21/two-jolt-01/result.json'
        if not path.exists():
            raise unittest.SkipTest('Local original-DOL capture required')
        cls.raw = json.loads(path.read_text())

    def test_both_specials_recover_and_survive(self):
        result = timeline(self.raw)
        self.assertEqual(len(result['jolt_births']), 2)
        self.assertEqual(result['final_action'], 14)

    def test_consumed_b_during_dash_does_not_count(self):
        raw = copy.deepcopy(self.raw)
        raw['samples'][177]['gameplay']['fighter']['action'] = '00000014'
        with self.assertRaisesRegex(ValueError, 'Dash/run'):
            timeline(raw)

    def test_second_b_requires_idle_before_it(self):
        raw = copy.deepcopy(self.raw)
        raw['samples'][236]['gameplay']['fighter']['action'] = '00000155'
        with self.assertRaisesRegex(ValueError, 'start from Wait'):
            timeline(raw)

    def test_one_projectile_cannot_count_twice(self):
        raw = copy.deepcopy(self.raw)
        births = [p for p in raw['lifecycle_points'] if p['kind'] == 'item_identity_initialized'
                  and p['subject']['item_header'][32:40] == '0000005b']
        old = births[0]['subject']['item_header']
        births[1]['subject']['item_header'] = births[1]['subject']['item_header'][:56] + old[56:64]
        with self.assertRaisesRegex(ValueError, 'two distinct'):
            timeline(raw)

    def test_lost_stock_invalidates_survival(self):
        raw = copy.deepcopy(self.raw)
        point = raw['boundary_points'][280]
        point['stock_stats'] = point['stock_stats'][:12] + '00' + point['stock_stats'][14:]
        with self.assertRaisesRegex(ValueError, 'Stock lost'):
            timeline(raw)

    def test_wrong_conditioned_edge_rejects(self):
        raw = copy.deepcopy(self.raw)
        row = raw['samples'][237]
        row['game'] = row['game'][:16] + '00000000' + row['game'][24:]
        with self.assertRaisesRegex(ValueError, 'press/release'):
            timeline(raw)

    def test_retirement_cannot_rebind_a_jolt(self):
        raw = copy.deepcopy(self.raw)
        point = next(p for p in raw['lifecycle_points'] if p['kind'] == 'item_userdata_free'
                     and p['subject']['item_header'][32:40] == '0000005b')
        point['subject']['item_pointer'] = '80c00000'
        with self.assertRaisesRegex(ValueError, 'Retired jolt identity'):
            timeline(raw)

    def test_missing_overlap_snapshot_rejects(self):
        raw = copy.deepcopy(self.raw)
        point = next(p for p in raw['geometry_points'] if p['tick'] == 266)
        point['items'] = [it for it in point['items'] if it['item_header'][32:40] != '0000005b']
        with self.assertRaisesRegex(ValueError, 'continuous interval'):
            timeline(raw)


if __name__ == '__main__':
    unittest.main()
