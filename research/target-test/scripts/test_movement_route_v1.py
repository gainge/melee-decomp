import copy
import unittest
from audit_movement_route_v1 import point, RANGES
from movement_route_view_v1 import action_variables, state, jump_evidence


def fixture():
    fp=0x80c01000;gp='80c00100'
    data={name:bytearray(n) for name,(off,n) in RANGES.items()}
    def put(b,off,value):b[off:off+4]=value.to_bytes(4,'big')
    put(data['core'],0,int(gp,16));put(data['core'],4,23);put(data['core'],16,24)
    put(data['collision'],0,int(gp,16));put(data['collision'],260,1)
    records=bytearray(736)
    for i in range(46):put(records,16*i,0x80d00000+256*i)
    nodes=[]
    for i in range(7):
        jp=f'{0x80d00000+256*i:x}';put(data['collision'],264+4*i,int(jp,16))
        nodes.append(dict(source_index=i,part_index=i,pointer=jp,data='00'*136))
    r={k:v.hex() for k,v in data.items()}
    g=dict(fighter_pointer=f'{fp:x}',gobj_pointer=gp,fighter_header=r['core'][:32],
        fighter=dict(action='00000018',position='00'*12,velocity='00'*12,animation='00'*4),
        control=dict(input='00'*80,flags='00'*16),targets='000a000a')
    row=dict(scene_after=1,gameplay=g,finish='000000010000000000000001',rng='00000001')
    j=dict(table_pointer='80c08000',kind_table_pointer='80c09000',descriptor='80c0a00080c0b0000000002e',parts_pointer='80c0c000',records=records.hex())
    p=dict(tick=1,fighter_pointer=f'{fp:x}',fighter_ranges=r,ecb_joints=nodes,
           stage_joints=[dict(slot=199,pointer='80e00000',data='00'*136)],
           stage_slots='80e00000'+'00'*80,parts=j)
    stream=[(f'm{fp+off:x},{n:x}',r[name]) for name,(off,n) in RANGES.items()]
    stream += [('m804d6544,4',j['table_pointer']),('m80c0805c,4',j['kind_table_pointer']),
               ('m80c09000,c',j['descriptor']),(f'm{fp+1512:x},4',j['parts_pointer']),('m80c0c000,2e0',j['records'])]
    stream += [(f'm{n["pointer"]},88',n['data']) for n in nodes]
    stream += [('m8049ec64,54',p['stage_slots']),('m80e00000,88','00'*136)]
    p['event_range']=[0,2*len(stream)]
    return p,row,dict(tick=1,event_range=[0,0]),stream


class MovementPacketTests(unittest.TestCase):
    def test_all_ranges_joints_and_stage_are_packet_bound(self):
        point(*fixture())
    def test_changed_ecb_body_rejects(self):
        p,r,b,q=fixture();p['fighter_ranges']['collision']='ff'+p['fighter_ranges']['collision'][2:]
        with self.assertRaisesRegex(ValueError,'packet/payload'):point(p,r,b,q)
    def test_missing_reference_rejects(self):
        p,r,b,q=fixture();p['ecb_joints'].pop()
        with self.assertRaisesRegex(ValueError,'reference coverage'):point(p,r,b,q)
    def test_wrong_part_index_rejects(self):
        p,r,b,q=fixture();p['ecb_joints'][0]['part_index']=1
        with self.assertRaisesRegex(ValueError,'part binding'):point(p,r,b,q)
    def test_wrong_stage_slot_rejects(self):
        p,r,b,q=fixture();p['stage_joints'][0]['slot']=200
        with self.assertRaisesRegex(ValueError,'slot coverage'):point(p,r,b,q)
    def test_wrong_boundary_rejects(self):
        p,r,b,q=fixture();p['tick']=2
        with self.assertRaisesRegex(ValueError,'boundary placement'):point(p,r,b,q)
    def test_unclaimed_read_rejects(self):
        p,r,b,q=fixture();q.append(('m80000000,4','00000000'));p['event_range'][1]+=2
        with self.assertRaisesRegex(ValueError,'Unclaimed'):point(p,r,b,q)
    def test_old_velocity_overlap_rejects(self):
        p,r,b,q=fixture();r['gameplay']['fighter']['velocity']='ff'*12
        with self.assertRaisesRegex(ValueError,'velocity overlap'):point(p,r,b,q)


class MovementValueTests(unittest.TestCase):
    def test_action_union_is_scoped(self):
        self.assertEqual(action_variables(341,'ff'*172),dict(kind='other_action_storage_raw_only'))
        with self.assertRaisesRegex(ValueError,'short-hop flag'):action_variables(24,'ff'*172)
    def test_surface_value_change_survives_view(self):
        p,r,_,_=fixture();before=state(p,r);d=bytearray.fromhex(p['fighter_ranges']['collision']);d[335]=1;p['fighter_ranges']['collision']=d.hex()
        self.assertNotEqual(state(p,r),before)
    def test_excluded_attribute_storage_remains_raw_only(self):
        p,r,_,_=fixture();before=state(p,r);d=bytearray.fromhex(p['fighter_ranges']['attributes']);d[387]=1;p['fighter_ranges']['attributes']=d.hex()
        self.assertEqual(state(p,r),before)
    def test_ecb_joint_relocation_is_bound_by_part_identity(self):
        p,r,_,_=fixture();before=state(p,r)
        old=p['ecb_joints'][0]['pointer'];new='80f00000'
        p['ecb_joints'][0]['pointer']=new
        for obj,key,offset in [(p['fighter_ranges'],'collision',264),(p['parts'],'records',0)]:
            s=obj[key];self.assertEqual(s[2*offset:2*offset+8],old);obj[key]=s[:2*offset]+new+s[2*offset+8:]
        self.assertEqual(state(p,r),before)


def jumps():
    values=[]
    for tick,short in [(188,0),(270,0),(399,1)]:
        v='3fd9999a' if short else '40266666'
        a=dict(action=24,input='00'*80,action_variables=dict(is_short_hop=short,jump_input=1))
        b=dict(action=25,ground_air=1,action_variables=dict(is_short_hop=short,jump_multiplier='3f800000',first_physics_processed=1),
               self_velocity='00000000'+v+'00000000',attributes=dict(hop_v_initial_velocity='3fd9999a',jump_v_initial_velocity='40266666'))
        values += [dict(tick=tick-1,fighter=a),dict(tick=tick,fighter=b)]
    return values


class JumpEvidenceTests(unittest.TestCase):
    def test_live_flag_and_attribute_distinguish_height(self):
        self.assertEqual([r['classification'] for r in jump_evidence(jumps())],['full_jump','full_jump','short_hop'])
    def test_jump_action_alone_does_not_prove_height(self):
        v=jumps();v[-1]['fighter']['action_variables']['is_short_hop']=0
        with self.assertRaisesRegex(ValueError,'flag changed'):jump_evidence(v)
    def test_wrong_velocity_rejects(self):
        v=jumps();v[-1]['fighter']['self_velocity']='00'*12
        with self.assertRaisesRegex(ValueError,'velocity differs'):jump_evidence(v)
    def test_multiplier_must_be_qualified(self):
        v=jumps();v[-1]['fighter']['action_variables']['jump_multiplier']='40000000'
        with self.assertRaisesRegex(ValueError,'multiplier'):jump_evidence(v)


if __name__=='__main__':unittest.main()
