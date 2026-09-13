import copy
import json
import unittest
from audit_gdb_inputs import BASE
from audit_phase_alignment_v1 import audit_checkpoint

TRIAL=BASE/'local/gdb-r21/phase-alignment-01'

@unittest.skipUnless((TRIAL/'result.json').exists(),'Requires retained phase-alignment-01')
class CheckpointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        result=json.loads((TRIAL/'result.json').read_text())
        events=json.loads((TRIAL/'rsp-events.json').read_text())
        a,b=result['checkpoint_event_ranges'][0]
        cls.checkpoint=result['checkpoint_before'];cls.events=events[a:b]

    def test_full_checkpoint_matches_packets(self):
        audit_checkpoint(self.checkpoint,self.events)

    def test_queue_corruption_rejected(self):
        cp=copy.deepcopy(self.checkpoint);cp['queue']='ffff'+cp['queue'][4:]
        with self.assertRaisesRegex(ValueError,'packet/metadata'):
            audit_checkpoint(cp,self.events)

    def test_register_corruption_rejected(self):
        cp=copy.deepcopy(self.checkpoint);cp['registers']='ffffffff'+cp['registers'][8:]
        with self.assertRaisesRegex(ValueError,'packet/metadata'):
            audit_checkpoint(cp,self.events)

    def test_extra_checkpoint_read_rejected(self):
        events=copy.deepcopy(self.events)+[{'direction':'send','body':'m80000000,4'}, {'direction':'receive','body':'00000000'}]
        with self.assertRaisesRegex(ValueError,'packet/metadata'):
            audit_checkpoint(self.checkpoint,events)

    def test_incomplete_queue_rejected(self):
        cp=copy.deepcopy(self.checkpoint);cp['queue']=cp['queue'][:-2]
        with self.assertRaisesRegex(ValueError,'Incomplete raw queue'):
            audit_checkpoint(cp,self.events)
