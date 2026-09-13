import copy
import json
import tempfile
import unittest
from pathlib import Path
from audit_gdb_inputs import BASE
from audit_state_transport_v1 import validate_transport
from inspect_modern_state_v1 import inspect

TRIAL=BASE/'local/gdb-r21/state-transport-03'

@unittest.skipUnless((TRIAL/'result.json').exists(), 'Requires retained state-transport-03 evidence')
class StateTransportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result=json.loads((TRIAL/'result.json').read_text())
        cls.events=json.loads((TRIAL/'rsp-events.json').read_text())

    def test_diagnostic_is_not_boundary_qualification(self):
        report=validate_transport(self.result,self.events,TRIAL)
        self.assertFalse(report['exact_completed_boundary_restored'])
        self.assertFalse(report['suffix_replay_attempted'])
        self.assertEqual(report['saved_pc_confirmed_by_load'],'8037e23c')

    def test_rejects_metadata_without_packet_support(self):
        result=copy.deepcopy(self.result)
        result['state_transport']['observations'][-2]['pc']='801A4FF0'
        with self.assertRaises(ValueError):
            validate_transport(result,self.events,TRIAL)

    def test_rejects_extra_transport_packet(self):
        events=copy.deepcopy(self.events)
        events.extend([{'direction':'send','body':'s'}, {'direction':'receive','body':'T05'}])
        with self.assertRaisesRegex(ValueError,'suffix length'):
            validate_transport(self.result,events,TRIAL)

    def test_rejects_wrong_ui_target(self):
        result=copy.deepcopy(self.result)
        result['process_id']+=1
        with self.assertRaisesRegex(ValueError,'wrong process'):
            validate_transport(result,self.events,TRIAL)

    def test_state_movie_prefix(self):
        report=inspect(TRIAL/'User/StateSaves/GALE01.s01')
        self.assertEqual(report['movie']['input_count'],3931)
        self.assertEqual(report['movie']['byte'],3931*8)
        self.assertEqual(report['state_version'],167)

class HeaderTests(unittest.TestCase):
    def test_rejects_truncated_state(self):
        with tempfile.TemporaryDirectory() as root:
            file=Path(root)/'bad.s01'
            file.write_bytes(b'GALE01')
            with self.assertRaisesRegex(ValueError,'truncated'):
                inspect(file)
