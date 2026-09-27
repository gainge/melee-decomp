import copy
import json
import unittest
from audit_gdb_inputs import BASE
from gameplay_phase_order_v1 import audit_order
from audit_gameplay_phases_v1 import point
from audit_terminal_v1 import pairs
from gameplay_phase_view_v1 import state_view


def fixture():
 g={'targets':'000a000a'};row={'before':'000000000000000000000000','finish':'000000010000000000000000','route':'0f0f01010000','gameplay':g}
 def p(kind,priority=-1,head=None,state=True):
  return dict(kind=kind,tick=1,scene_dispatched=False,pre_gobj_dispatched=False,counters=row['finish'] if kind=='completed' else row['before'],route=row['route'],priority=priority,head=head,
              state={'gameplay':g,'scheduler':{'init':'000001000000000000000000','current_owner':'00000000','globals':'00'*24,'delayed':'00'*16}} if state else None)
 return dict(phase_ticks=[1],samples=[row],phase_points=[p('after_pad'),p('after_scene'),p('after_pre_gobj'),p('priority_begin',0,'80001000',False),p('priority_end',0,'80001000'),p('priority_begin',1,'00000000',False),p('priority_end',1,'00000000',False),p('completed')])

class PhaseOrderTests(unittest.TestCase):
 def test_empty_and_occupied_distinguished(self):
  s=audit_order(fixture());self.assertEqual(s[0]['occupied_priorities'],[0]);self.assertEqual(s[0]['snapshot_count'],5)
 def test_missing_occupied_state_rejects(self):
  r=fixture();r['phase_points'][4]['state']=None
  with self.assertRaisesRegex(ValueError,'Occupied'):audit_order(r)
 def test_empty_priority_not_promoted(self):
  r=fixture();r['phase_points'][6]['state']=copy.deepcopy(r['phase_points'][4]['state'])
  with self.assertRaisesRegex(ValueError,'Occupied'):audit_order(r)
 def test_priority_reorder_rejects(self):
  r=fixture();r['phase_points'][3]['priority']=1
  with self.assertRaisesRegex(ValueError,'Priority order'):audit_order(r)
 def test_missing_after_scene_rejects(self):
  r=fixture();r['phase_points'].pop(1)
  with self.assertRaisesRegex(ValueError,'Missing/reordered'):audit_order(r)
 def test_invented_dispatch_rejects(self):
  r=fixture();r['phase_points'][1]['scene_dispatched']=True
  with self.assertRaisesRegex(ValueError,'Dispatch history'):audit_order(r)
 def test_deferred_mutation_not_completed(self):
  r=fixture();r['phase_points'][4]['state']['scheduler']['delayed']='40000000'+'00'*12
  with self.assertRaisesRegex(ValueError,'deferred mutation'):audit_order(r)

class CapturedPhaseTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  root=BASE/'local/gdb-r21/gameplay-phases-01'
  if not (root/'result.json').exists():raise unittest.SkipTest('Completed local phase capture required')
  cls.raw=json.loads((root/'result.json').read_text());cls.stream=pairs(json.loads((root/'rsp-events.json').read_text()))
 def test_complete_actual_phase_order(self):self.assertEqual(len(audit_order(self.raw)),4)
 def test_changed_collision_byte_rejects(self):
  p=copy.deepcopy(next(p for p in self.raw['phase_points'] if p['state'] is not None));b=bytearray.fromhex(p['state']['fighter_ranges']['collision']);b[0]^=1;p['state']['fighter_ranges']['collision']=b.hex()
  with self.assertRaisesRegex(ValueError,'packet/payload'):point(p,self.stream)
 def test_changed_joint_matrix_byte_rejects(self):
  p=copy.deepcopy(next(p for p in self.raw['phase_points'] if p['state'] is not None));b=bytearray.fromhex(p['state']['joint_data'][0]['data']);b[68]^=1;p['state']['joint_data'][0]['data']=b.hex()
  with self.assertRaisesRegex(ValueError,'packet/payload'):point(p,self.stream)
 def test_matrix_value_changes_partial_view(self):
  s=copy.deepcopy(next(p['state'] for p in self.raw['phase_points'] if p['state'] is not None));before=state_view(s)
  b=bytearray.fromhex(s['joint_data'][0]['data']);b[68]^=1;s['joint_data'][0]['data']=b.hex()
  self.assertNotEqual(state_view(s),before)
 def test_stage_reference_relocation_preserves_value_view(self):
  s=copy.deepcopy(next(p['state'] for p in self.raw['phase_points'] if p['state'] is not None));before=state_view(s)
  mapping={n['pointer']:format(int(n['pointer'],16)+0x100000,'08x') for n in s['stage_joints']}
  for n in s['stage_joints']:n['pointer']=mapping[n['pointer']]
  for item in s['geometry']['items']:
   if 'target_joint' in item:item['target_joint']=mapping[item['target_joint']]
  self.assertEqual(state_view(s),before)
 def test_excluded_joint_header_remains_raw_difference(self):
  s=copy.deepcopy(next(p['state'] for p in self.raw['phase_points'] if p['state'] is not None));original=copy.deepcopy(s);before=state_view(s)
  b=bytearray.fromhex(s['joint_data'][0]['data']);b[0]^=1;s['joint_data'][0]['data']=b.hex()
  self.assertEqual(state_view(s),before);self.assertNotEqual(s,original)
 def test_unknown_hurt_joint_rejects(self):
  s=copy.deepcopy(next(p['state'] for p in self.raw['phase_points'] if p['state'] is not None));b=bytearray.fromhex(s['fighter_ranges']['hurt']);b[36:40]=bytes.fromhex('80001000');s['fighter_ranges']['hurt']=b.hex()
  with self.assertRaisesRegex(ValueError,'Unknown phase collision joint'):state_view(s)
 def test_unqualified_ecb_variant_rejects(self):
  s=copy.deepcopy(next(p['state'] for p in self.raw['phase_points'] if p['state'] is not None));b=bytearray.fromhex(s['fighter_ranges']['collision']);b[260:264]=(2).to_bytes(4,'big');s['fighter_ranges']['collision']=b.hex()
  with self.assertRaisesRegex(ValueError,'Unqualified phase ECB'):state_view(s)
 def test_hurt_world_position_changes_view(self):
  s=copy.deepcopy(next(p['state'] for p in self.raw['phase_points'] if p['state'] is not None));before=state_view(s);b=bytearray.fromhex(s['fighter_ranges']['hurt']);b[44]^=1;s['fighter_ranges']['hurt']=b.hex();self.assertNotEqual(state_view(s),before)
 def test_declared_count_excludes_unused_capsule_only_from_view(self):
  s=copy.deepcopy(next(p['state'] for p in self.raw['phase_points'] if p['state'] is not None));before=state_view(s);b=bytearray.fromhex(s['fighter_ranges']['hurt']);self.assertEqual(b[2],14);b[4+76*14]^=1;s['fighter_ranges']['hurt']=b.hex();self.assertEqual(state_view(s),before)
 def test_primary_joint_reference_relocation_preserves_view(self):
  from build_gameplay_phases_report_v1 import relocate_primary_joints
  s=next(p['state'] for p in self.raw['phase_points'] if p['state'] is not None);changed=relocate_primary_joints(s);self.assertNotEqual(changed,s);self.assertEqual(state_view(changed),state_view(s))

if __name__=='__main__':unittest.main()
