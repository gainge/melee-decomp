import copy
import json
import unittest
from audit_gdb_inputs import BASE
from phase_hit_provenance_v1 import view as hit_view


class PhaseHitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw=json.loads((BASE/'local/gdb-r21/gameplay-phases-01/result.json').read_text())

    def active_phase(self, raw):
        return next(p for p in raw['phase_points'] if p['state'] is not None and int(p['state']['geometry']['fighter_hit_capsules'][:8],16))

    def test_target_live_then_retired_with_same_insertion(self):
        rows=hit_view(self.raw)
        before=next(p for p in rows if (p['tick'],p['kind'],p['priority'])==(157,'priority_end',13))
        after=next(p for p in rows if (p['tick'],p['kind'],p['priority'])==(157,'priority_end',14))
        refs=lambda p:[s['reference'] for h in p['hitboxes'] for s in h['victims'] if s.get('reference')]
        a,b=refs(before),refs(after);self.assertEqual(len(a),2);self.assertEqual(len(b),2)
        for x,y in zip(a,b):
            self.assertEqual(x['id'],y['id']);self.assertEqual(x['insertion_event'],y['insertion_event'])
            self.assertEqual(x['lifetime'],'live');self.assertEqual(y['lifetime'],'retired')

    def test_missing_leaf_event_rejects(self):
        r=copy.deepcopy(self.raw);r['lifecycle_points'].pop(0)
        with self.assertRaisesRegex(ValueError,'sequence gap'):hit_view(r)

    def test_unknown_active_joint_rejects(self):
        r=copy.deepcopy(self.raw);p=self.active_phase(r);g=p['state']['geometry'];b=bytearray.fromhex(g['fighter_hit_capsules']);b[72:76]=bytes.fromhex('80001000');g['fighter_hit_capsules']=b.hex()
        with self.assertRaisesRegex(ValueError,'Unknown active phase hit joint'):hit_view(r)

    def test_missing_insertion_at_phase_rejects(self):
        r=copy.deepcopy(self.raw);p=next(p for p in r['phase_points'] if (p['tick'],p['kind'],p.get('priority'))==(157,'priority_end',13));g=p['state']['geometry'];b=bytearray.fromhex(g['fighter_hit_capsules']);b[116:120]=b'\0'*4;g['fighter_hit_capsules']=b.hex()
        with self.assertRaisesRegex(ValueError,'Unobserved phase victim mutation'):hit_view(r)

    def test_hit_position_difference_preserved(self):
        r=copy.deepcopy(self.raw);p=self.active_phase(r);g=p['state']['geometry'];b=bytearray.fromhex(g['fighter_hit_capsules']);b[76]^=1;g['fighter_hit_capsules']=b.hex();self.assertNotEqual(hit_view(r),hit_view(self.raw))

    def test_active_flag_and_residual_have_distinct_scope(self):
        r=copy.deepcopy(self.raw);p=self.active_phase(r);g=p['state']['geometry'];b=bytearray.fromhex(g['fighter_hit_capsules']);b[311]^=1;g['fighter_hit_capsules']=b.hex();self.assertEqual(hit_view(r),hit_view(self.raw));self.assertNotEqual(r,self.raw)
        b[308]^=128;g['fighter_hit_capsules']=b.hex();self.assertNotEqual(hit_view(r),hit_view(self.raw))

    def test_pre_window_disabled_victims_not_promoted(self):
        rows=[p for p in hit_view(self.raw) if p['tick']==84]
        self.assertTrue(all('victims' not in h and h['victims_qualification']=='outside_observed_lifecycle_window' for p in rows for h in p['hitboxes']))

    def test_active_joint_relocation_preserves_hit_view(self):
        r=copy.deepcopy(self.raw)
        for p in r['phase_points']:
            if p['state'] is None:continue
            s=p['state'];mapping={n['pointer']:format(int(n['pointer'],16)+0x100000,'08x') for n in s['joint_data']}
            for n in s['joint_data']:n['pointer']=mapping[n['pointer']]
            b=bytearray.fromhex(s['geometry']['fighter_hit_capsules'])
            for off in range(0,1248,312):
                if int.from_bytes(b[off:off+4],'big'):b[off+72:off+76]=bytes.fromhex(mapping[b[off+72:off+76].hex()])
            s['geometry']['fighter_hit_capsules']=b.hex()
        self.assertNotEqual(r,self.raw);self.assertEqual(hit_view(r),hit_view(self.raw))


if __name__=='__main__':unittest.main()
