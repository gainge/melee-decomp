import copy
import json
import unittest
from audit_gdb_inputs import BASE
from audit_completed_observer_v1 import audit_row,projection
from audit_transition_probe import first_difference

TRIAL=BASE/'local/gdb-r21/completed-observer-01'

@unittest.skipUnless((TRIAL/'result.json').exists(),'Requires retained completed-observer-01')
class ObserverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        r=json.loads((TRIAL/'result.json').read_text());e=json.loads((TRIAL/'rsp-events.json').read_text())
        a,b=r['sample_event_ranges'][0];cls.row=r['samples'][0];cls.events=e[a:b]

    def test_retained_row_matches_packets(self):audit_row(self.row,self.events,1)

    def test_padding_corruption_rejected(self):
        row=copy.deepcopy(self.row);row['master']=row['master'][:-2]+('ff' if row['master'][-2:]!='ff' else '00')
        with self.assertRaisesRegex(ValueError,'packet/metadata'):audit_row(row,self.events,1)

    def test_extra_raw_read_rejected(self):
        events=self.events+[{'direction':'send','body':'m804c1f78,34'},{'direction':'receive','body':'00'*52}]
        with self.assertRaisesRegex(ValueError,'packet/metadata'):audit_row(self.row,events,1)

    def test_wrong_boundary_rejected(self):
        events=copy.deepcopy(self.events);events[1]['body']='801a4fec'
        with self.assertRaisesRegex(ValueError,'packet/metadata'):audit_row(self.row,events,1)

    def test_shared_fields_include_input_histories(self):
        row=copy.deepcopy(self.row);value=row['gameplay']['control']['input'];row['gameplay']['control']['input']=('ff' if value[:2]!='ff' else '00')+value[2:]
        difference=first_difference(projection(self.row),projection(row))
        self.assertEqual(difference['field'],'.gameplay.control.input')
