import copy
import unittest

from audit_item_lifetimes_v1 import lifetime_ledger, mutation, strip_ranges
from audit_terminal_v1 import pairs


def put(data,off,value):
    data[off:off+4]=value.to_bytes(4,'big')


def ledger_fixture():
    ip,obj,fp,joint=0x80c10000,0x80c11000,0x80c00000,0x80c20000
    head=bytearray(88);put(head,4,obj);put(head,16,209);put(head,28,3)
    gobj=bytearray(56);gobj[:3]=bytes.fromhex('000609');gobj[7]=6;put(gobj,44,ip);put(gobj,48,0x8026ae10)
    item={'item_pointer':f'{ip:08x}','gobj_pointer':f'{obj:08x}','item_header':head.hex(),'gobj':gobj.hex(),'target_joint':f'{joint:08x}'}
    sub={k:item[k] for k in ('item_pointer','gobj_pointer','gobj')};sub['item_header']=head[:32].hex()
    slots=bytearray(84);put(slots,12,joint)
    before=bytearray(312);put(before,0,2)
    after,_=mutation('victims_insert_1',before.hex(),'00000000',f'{ip:08x}')
    counters='0000009c'*3
    def point(i,kind,subject=None):
        return {'index':i,'kind':kind,'subject':subject,'hitbox_index':None,'counters':counters,'event_range':[15602+2*i,15604+2*i]}
    insertion=point(0,'victims_insert_1');insertion.update(hitbox_index=0,capsule_before=before.hex(),capsule_after=after,
        copy_source=None,registers={'4':'00000000','5':f'{ip:08x}'})
    freed=bytearray(gobj);freed[7]=255;put(freed,44,0)
    events=[insertion,point(1,'item_destroy_requested',copy.deepcopy(sub)),point(2,'item_userdata_free',copy.deepcopy(sub)),
            point(3,'gobj_unlinked_free',{'gobj_pointer':f'{obj:08x}','gobj':freed.hex()})]
    geos=[];bounds=[]
    for t in range(154,181):
        data=bytearray(1248)
        if t>=157:
            data[:312]=bytes.fromhex(after)
            if t>=170:put(data,0,0)
        geos.append({'tick':t,'fighter_pointer':f'{fp:08x}','items':[copy.deepcopy(item)] if t<=156 else [],
                     'fighter_hit_capsules':data.hex(),'stage_target_slots':slots.hex(),'event_range':[t*100,t*100+10]})
        bounds.append({'tick':t,'next_serial':'00000004','event_range':[t*100+10,t*100+12]})
    return {'lifecycle_window':[154,180],'geometry_points':geos,'lifecycle_boundaries':bounds,'lifecycle_points':events}


class VictimMutationTests(unittest.TestCase):
    def test_zero_cursor_is_not_count(self):
        c=bytearray(312);put(c,0,2);put(c,116,0x80c10000)
        out,ret=mutation('victims_insert_1',c.hex(),'00000003','80c10000')
        self.assertEqual(out,c.hex());self.assertEqual(ret,0)

    def test_full_array_replacement_and_wrap(self):
        c=bytearray(312);c[68]=11
        for i in range(12):put(c,116+8*i,0x80c10000+256*i)
        out,ret=mutation('victims_insert_1',c.hex(),'00000003','80c20000')
        data=bytes.fromhex(out)
        self.assertEqual(data[68],0);self.assertEqual(data[204:208].hex(),'80c20000');self.assertEqual(ret,1)

    def test_invalid_full_cursor_rejects(self):
        c=bytearray(312);c[68]=12
        for i in range(12):put(c,116+8*i,i+1)
        with self.assertRaisesRegex(ValueError,'cursor'):mutation('victims_insert_1',c.hex(),'00000003','80c20000')

    def test_timeout_and_second_array_type_four_difference(self):
        c=bytearray(312);put(c,0,2);c[64:66]=bytes.fromhex('0120')
        a,_=mutation('victims_insert_1',c.hex(),'00000004','80c10000')
        b,_=mutation('victims_insert_2',c.hex(),'00000004','80c10000')
        self.assertEqual(bytes.fromhex(a)[120:124].hex(),'00000012')
        self.assertEqual(bytes.fromhex(b)[216:220].hex(),'00000000')
        c=bytearray(312);put(c,0,2);put(c,116,0x80c10000);put(c,120,1)
        out,_=mutation('victims_update',c.hex(),'00000000','00000000')
        self.assertEqual(bytes.fromhex(out)[116:124],bytes(8))

    def test_clear_preserves_nonpointer_bits(self):
        c=bytearray([3]*312)
        out,_=mutation('victims_clear',c.hex(),'00000000','00000000')
        data=bytes.fromhex(out)
        self.assertEqual(data[116:120],bytes(4));self.assertEqual(data[120:124],bytes([3]*4))
        self.assertEqual(data[68:70],bytes(2));self.assertEqual(data[:68],c[:68])


class LifetimeLedgerTests(unittest.TestCase):
    def test_remembered_reference_has_retired_identity(self):
        out=lifetime_ledger(ledger_fixture())
        self.assertEqual(out['freed'],1)
        self.assertEqual(len(out['active_victim_references']),13)
        self.assertEqual({r['lifetime'] for r in out['active_victim_references']},{'retired'})
        self.assertEqual({r['identity'] for r in out['active_victim_references']},{'stage/56/slot/202/target'})

    def test_missing_free_rejected(self):
        r=ledger_fixture();r['lifecycle_points'].pop(2)
        for i,p in enumerate(r['lifecycle_points']):p['index']=i
        with self.assertRaisesRegex(ValueError,'free order'):lifetime_ledger(r)

    def test_changed_serial_rejected(self):
        r=ledger_fixture();h=bytearray.fromhex(r['lifecycle_points'][2]['subject']['item_header']);put(h,28,4)
        r['lifecycle_points'][2]['subject']['item_header']=h.hex()
        with self.assertRaisesRegex(ValueError,'rebound'):lifetime_ledger(r)

    def test_unobserved_creation_rejected(self):
        r=ledger_fixture();r['lifecycle_boundaries'][2]['next_serial']='00000005'
        with self.assertRaisesRegex(ValueError,'Unobserved item creation'):lifetime_ledger(r)

    def test_insertion_after_free_rejected(self):
        r=ledger_fixture();p=r['lifecycle_points'][0]
        p['event_range']=[15620,15622];r['lifecycle_points']=r['lifecycle_points'][1:]+[p]
        for i,p in enumerate(r['lifecycle_points']):p['index']=i
        with self.assertRaisesRegex(ValueError,'live item/type'):lifetime_ledger(r)

    def test_unobserved_victim_mutation_rejected(self):
        r=ledger_fixture();r['lifecycle_points'].pop(0)
        for i,p in enumerate(r['lifecycle_points']):p['index']=i
        with self.assertRaisesRegex(ValueError,'Unobserved victim mutation'):lifetime_ledger(r)

    def test_reuse_rejected_instead_of_aliasing_generation(self):
        r=ledger_fixture();sub=copy.deepcopy(r['lifecycle_points'][2]['subject'])
        h=bytearray.fromhex(sub['item_header']);put(h,28,4);sub['item_header']=h.hex()
        r['lifecycle_points'].append({'index':4,'kind':'item_identity_initialized','subject':sub,'hitbox_index':None,
                                      'counters':'0000009c'*3,'event_range':[15620,15622]})
        with self.assertRaisesRegex(ValueError,'Address reuse'):lifetime_ledger(r)

    def test_reordered_event_indices_rejected(self):
        r=ledger_fixture();r['lifecycle_points'][1]['index']=2
        with self.assertRaisesRegex(ValueError,'sequence gap'):lifetime_ledger(r)

    def test_wrong_free_classifier_rejected(self):
        r=ledger_fixture();s=r['lifecycle_points'][3]['subject'];s['gobj']=s['gobj'][:14]+'06'+s['gobj'][16:]
        with self.assertRaisesRegex(ValueError,'userdata not removed'):lifetime_ledger(r)

    def test_guest_write_and_overlapping_ranges_rejected(self):
        with self.assertRaisesRegex(ValueError,'guest command'):
            pairs([{'direction':'send','body':'M80c10000,4:00000000'},{'direction':'receive','body':'OK'}])
        with self.assertRaisesRegex(ValueError,'Overlapping'):
            strip_ranges([None]*10,[(0,4),(2,6)])


if __name__=='__main__':unittest.main()
