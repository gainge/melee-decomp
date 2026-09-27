import copy
import json
import unittest

from audit_gdb_inputs import BASE
from audit_scheduler_v1 import audit_rejected, event_packets, graph_packets
from audit_terminal_v1 import pairs
from project_reference_v4 import project
from reference_scheduler_controls_v1 import controls

TRIAL=BASE/'local/gdb-r21/scheduler-02'


@unittest.skipUnless((TRIAL/'result.json').exists(),'Local scheduler fixture required')
class SchedulerProjectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw=json.loads((TRIAL/'result.json').read_text());cls.baseline,cls.view=project(cls.raw)
        cls.stream=pairs(json.loads((TRIAL/'rsp-events.json').read_text()))

    def test_relocation_and_falsification(self):
        checked=controls(self.raw,self.baseline,self.view)
        self.assertEqual(checked['synthetic_relocation_locations'],38323);self.assertEqual(len(checked['mutations']),11)

    def test_target_process_retirement_identities(self):
        retired=self.baseline['scheduler_summary']['retired_processes']
        self.assertEqual(len(retired),20)
        self.assertEqual({r['owner'] for r in retired},{f'stage/56/slot/{s}/target/gobj' for s in (202,208)})
        self.assertEqual([r['predecessor'] for r in retired],[156]*10+[167]*10)

    def test_graph_packet_payload_corruption_rejected(self):
        p=self.raw['scheduler_points'][0];graph_packets(p,self.stream)
        stream=self.stream.copy();i=p['event_range'][0]//2;stream[i]=(stream[i][0],'00'*12)
        with self.assertRaisesRegex(ValueError,'packet/metadata'):graph_packets(p,stream)

    def test_free_packet_payload_corruption_rejected(self):
        p=self.raw['scheduler_events'][0];sites=json.loads((BASE/'experiments/scheduler-contract-v1.json').read_text())['sites']
        event_packets(p,self.stream,sites);stream=self.stream.copy();i=p['event_range'][0]//2+3;stream[i]=(stream[i][0],'00000000')
        with self.assertRaisesRegex(ValueError,'packet/metadata'):event_packets(p,stream,sites)

    def test_unknown_graph_field_rejected(self):
        raw=copy.deepcopy(self.raw);raw['scheduler_points'][0]['surprise']=0
        with self.assertRaisesRegex(ValueError,'graph fields'):project(raw)

    def test_x34_remains_an_explicit_gap(self):
        raw=copy.deepcopy(self.raw);node=raw['scheduler_points'][0]['objects'][0]
        node['data']=node['data'][:104]+'817ffffc'
        self.assertEqual(self.baseline,project(raw)[0])
        self.assertTrue(any(e['reason']=='scheduler_owner_fields' and e['offset']==52 for e in self.view.exclusions))

    @unittest.skipUnless((BASE/'local/gdb-r21/scheduler-01/result.json').exists(),'Rejected startup fixture required')
    def test_rejected_startup_not_promoted(self):
        out=audit_rejected(BASE/'local/gdb-r21/scheduler-01')
        self.assertEqual(out['constructor_observations'],99);self.assertEqual(out['nonzero_x34_unchanged'],66)
        self.assertEqual([r['byte_offset'] for r in out['raw_byte_differences']],[23,35,47])


if __name__=='__main__':unittest.main()
