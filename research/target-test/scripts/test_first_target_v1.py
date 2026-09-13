import copy
import json
import unittest
from audit_gdb_inputs import BASE
from audit_first_target_v1 import validate_route_pads
from make_pichu_route_v1 import build

TRIAL=BASE/'local/gdb-r21/first-target-01'

@unittest.skipUnless((TRIAL/'result.json').exists(),'Requires retained first-target-01')
class RouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.rows=json.loads((TRIAL/'result.json').read_text())['samples']

    def test_recorded_route_conditioning(self):self.assertEqual(len(validate_route_pads(self.rows)),150)

    def test_normalized_axis_corruption_rejected(self):
        rows=copy.deepcopy(self.rows);s=rows[84]['master'];rows[84]['master']=s[:64]+'00000000'+s[72:]
        with self.assertRaisesRegex(ValueError,'Normalized pad axes'):validate_route_pads(rows)

    def test_adc_direction_corruption_rejected(self):
        rows=copy.deepcopy(self.rows);s=rows[84]['game'];rows[84]['game']='00000000'+s[8:]
        with self.assertRaisesRegex(ValueError,'button/history'):validate_route_pads(rows)

    def test_pre_serial_analog_assumption_rejected(self):
        rows=copy.deepcopy(self.rows);s=rows[89]['raw'];rows[89]['raw']=s[:18]+'ff'+s[20:]
        with self.assertRaisesRegex(ValueError,'trigger/analog'):validate_route_pads(rows)

    def test_candidate_movie_reproduces_without_navigation_edits(self):
        root=BASE/'local/gdb-r21';base=(root/'pichu-calibration-v3.dtm').read_bytes()
        data,recipe=build(base,(root/'pichu-route-source-v1.lua').read_bytes())
        self.assertEqual(data,(root/'pichu-route-candidate-v1.dtm').read_bytes())
        self.assertEqual(data[:256+3900*8],base[:256+3900*8])
        self.assertEqual(recipe['status'],'candidate_requires_consumed_input_and_start_alignment')

    def test_unpinned_source_rejected(self):
        root=BASE/'local/gdb-r21'
        with self.assertRaisesRegex(ValueError,'Pinned'):build((root/'pichu-calibration-v3.dtm').read_bytes(),b'changed')
