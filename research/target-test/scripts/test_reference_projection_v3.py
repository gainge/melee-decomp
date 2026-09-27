import copy
import json
import unittest

from audit_gdb_inputs import BASE
from audit_item_lifetimes_v1 import CONTRACT, point_packets
from audit_terminal_v1 import pairs
from project_reference_v3 import project
from reference_lifetime_controls_v1 import controls
from reference_projection_controls_v1 import replace_bytes

TRIAL=BASE/'local/gdb-r21/item-lifetimes-01'


@unittest.skipUnless((TRIAL/'result.json').exists(),'Local lifetime fixture required')
class LifetimeProjectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw=json.loads((TRIAL/'result.json').read_text())
        cls.baseline,cls.view=project(cls.raw)

    def test_relocation_and_lifetime_falsification(self):
        out=controls(self.raw,self.baseline,self.view)
        self.assertGreater(out['synthetic_relocation_locations'],34000)
        self.assertEqual(len(out['mutations']),5)

    def test_active_and_disabled_provenance(self):
        self.assertEqual(len(self.view.ledger['active_victim_references']),14)
        self.assertEqual(len(self.view.ledger['proven_victim_references']),38)
        self.assertEqual({r['lifetime'] for r in self.view.ledger['proven_victim_references']},{'retired'})

    def test_changed_proven_disabled_victim_rejected(self):
        raw=copy.deepcopy(self.raw)
        i=next(i for i,g in enumerate(raw['geometry_points']) if g['tick']==170)
        replace_bytes(raw,['geometry_points',i,'fighter_hit_capsules'],116,'80c3f2c0')
        with self.assertRaisesRegex(ValueError,'Unobserved victim mutation'):project(raw)

    def test_unknown_lifecycle_field_rejected(self):
        raw=copy.deepcopy(self.raw);raw['lifecycle_points'][0]['unexpected']=0
        with self.assertRaisesRegex(ValueError,'inventory'):project(raw)

    def test_unresolved_primary_joint_still_rejected(self):
        raw=copy.deepcopy(self.raw);i=next(i for i,g in enumerate(raw['geometry_points']) if g['tick']==157)
        replace_bytes(raw,['geometry_points',i,'fighter_hit_capsules'],72,'817ffffc')
        with self.assertRaisesRegex(ValueError,'Unresolved active hitbox joint'):project(raw)

    def test_typed_live_backlink_required(self):
        raw=copy.deepcopy(self.raw);i=next(p['index'] for p in raw['lifecycle_points'] if p['kind']=='item_userdata_free')
        replace_bytes(raw,['lifecycle_points',i,'subject','item_header'],4,'817ffffc')
        with self.assertRaisesRegex(ValueError,'backlink'):project(raw)

    def test_packet_metadata_corruption_rejected(self):
        points=self.raw['lifecycle_points'];p=next(p for p in points if p['kind']=='item_userdata_free')
        stream=pairs(json.loads((TRIAL/'rsp-events.json').read_text()))
        sites=json.loads(CONTRACT.read_text())['sites'];fighter=self.raw['samples'][153]['gameplay']['fighter_pointer']
        point_packets(p,stream,sites,fighter,lambda _:p['resume_word'])
        altered=stream.copy();idx=p['event_range'][0]//2+3
        altered[idx]=(altered[idx][0],'00000000')
        with self.assertRaisesRegex(ValueError,'packet/metadata'):point_packets(p,altered,sites,fighter,lambda _:p['resume_word'])


if __name__=='__main__':unittest.main()
