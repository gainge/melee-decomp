import copy
import json
import unittest
from audit_gdb_inputs import BASE
from audit_terminal_v1 import matching_reads,pairs,retained_exports
from audit_transition_probe import first_difference

TRIAL=BASE/'local/gdb-r21/terminal-trace-01'

class PacketPolicyTests(unittest.TestCase):
    def test_guest_write_rejected(self):
        with self.assertRaisesRegex(ValueError,'Unexpected guest command'):
            pairs([{'direction':'send','body':'M8045310e,1:00'},{'direction':'receive','body':'OK'}])

    def test_breakpoint_case_preserved(self):
        e=[{'direction':'send','body':'Z0,8016e9c8,4'},{'direction':'receive','body':'OK'},
           {'direction':'send','body':'z0,8016e9c8,4'},{'direction':'receive','body':'OK'}]
        self.assertNotEqual(pairs(e)[0][0],pairs(e)[1][0])

@unittest.skipUnless((TRIAL/'result.json').exists(),'Requires retained terminal-trace-01')
class ExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        r=json.loads((TRIAL/'result.json').read_text());events=json.loads((TRIAL/'rsp-events.json').read_text())
        cls.point=r['export_points'][-1];a,b=cls.point['event_range'];cls.events=events[a:b]
        cls.contract=json.loads((TRIAL/'terminal-contract.json').read_text())

    def test_full_export_matches_packets(self):matching_reads(self.point,self.events,self.contract,True)

    def test_frame_count_corruption_rejected(self):
        p=copy.deepcopy(self.point);p['exit_info']=p['exit_info'][:40]+'ffffffff'+p['exit_info'][48:]
        with self.assertRaisesRegex(ValueError,'packet/metadata'):matching_reads(p,self.events,self.contract,True)

    def test_missing_last_chunk_rejected(self):
        with self.assertRaisesRegex(ValueError,'packet/metadata'):matching_reads(self.point,self.events[:-2],self.contract,True)

    def test_padding_is_compared(self):
        a={'export_points':[copy.deepcopy(self.point)]};b=copy.deepcopy(a)
        s=b['export_points'][0]['exit_info'];b['export_points'][0]['exit_info']=s[:-2]+('ff' if s[-2:]!='ff' else '00')
        self.assertIsNotNone(first_difference(retained_exports(a),retained_exports(b)))
