import copy
import json
import unittest

from audit_gdb_inputs import BASE
from audit_invocation_v1 import event_packets
from audit_terminal_v1 import pairs
from project_reference_v5 import project
from reference_invocation_controls_v1 import controls

TRIAL=BASE/'local/gdb-r21/invocation-01'


@unittest.skipUnless((TRIAL/'result.json').exists(),'Local invocation fixture required')
class InvocationProjectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw=json.loads((TRIAL/'result.json').read_text());cls.baseline,cls.view=project(cls.raw)
        cls.stream=pairs(json.loads((TRIAL/'rsp-events.json').read_text()))
        cls.sites=json.loads((BASE/'experiments/invocation-contract-v1.json').read_text())['sites']

    def test_relocation_and_falsification(self):
        out=controls(self.raw,self.baseline,self.view)
        self.assertEqual(out['synthetic_relocation_locations'],53215);self.assertEqual(len(out['mutations']),12)

    def test_observed_branches_are_all_invocations(self):
        p=self.baseline['invocation_summary']['passes']
        self.assertEqual([r['visits'] for r in p],[146,146,145]);self.assertEqual([r['decisions'] for r in p],[{'invoke':146},{'invoke':146},{'invoke':145}])

    def test_current_process_is_removed_after_return(self):
        s=self.baseline['invocation_summary'];self.assertEqual(len(s['delayed_owner_removals']),1)
        row=s['delayed_owner_removals'][0];self.assertEqual(row['owner'],'stage/56/slot/202/target/gobj')
        self.assertEqual(row['flags_at_return'],'40000000')
        self.assertEqual({r['phase'] for r in s['retirements']},{'returned'})
        self.assertEqual(sum(not r['already_visited'] for r in s['retirements']),1)

    def test_missing_delayed_request_rejects(self):
        raw=copy.deepcopy(self.raw);i=self.view.invocation_ledger['delayed_owner_removals'][0]['return_event']
        raw['invocation_events'][i]['delayed']='00'*16
        with self.assertRaisesRegex(ValueError,'Retirement without'):project(raw)

    def test_advance_never_dereferences_freed_current_process(self):
        row=self.view.invocation_ledger['delayed_owner_removals'][0];p=self.raw['invocation_events'][row['advance_event']]
        self.assertEqual(p['registers']['1b'],row['pointer']);self.assertIsNone(p['process_data']);self.assertIsNone(p['owner_header'])
        event_packets(p,self.stream,self.sites)

    def test_injected_return_read_rejects(self):
        p=copy.deepcopy(next(p for p in self.raw['invocation_events'] if p['kind']=='return'));p['process_data']='00'*24
        with self.assertRaisesRegex(ValueError,'Unqualified process dereference'):event_packets(p,self.stream,self.sites)

    def test_packet_payload_corruption_rejects(self):
        p=self.raw['invocation_events'][1];event_packets(p,self.stream,self.sites)
        stream=self.stream.copy();i=p['event_range'][0]//2+3;stream[i]=(stream[i][0],'00000000')
        with self.assertRaisesRegex(ValueError,'packet/metadata'):event_packets(p,stream,self.sites)

    def test_unknown_invocation_field_rejects(self):
        raw=copy.deepcopy(self.raw);raw['invocation_events'][0]['unexpected']=0
        with self.assertRaisesRegex(ValueError,'inventory'):project(raw)


if __name__=='__main__':unittest.main()
