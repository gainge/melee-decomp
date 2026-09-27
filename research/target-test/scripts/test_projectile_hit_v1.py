import copy
import unittest
from audit_projectile_hit_v1 import item, Cursor
from projectile_hit_model_v1 import bind_hit


def fixture():
    body=bytearray(4044);obj=bytearray(56)
    def put(data,off,value):data[off:off+4]=value.to_bytes(4,'big')
    obj[0:3]=bytes.fromhex('000609');obj[7]=6
    put(obj,40,0x80c00200);put(obj,44,0x80c01000);put(obj,48,0x8026ae10)
    put(body,4,0x80c00100);put(body,16,91);put(body,28,10)
    put(body,0x5d4,1);put(body,0x61c,0x80c00200)
    s=dict(gobj_pointer='80c00100',item_pointer='80c01000',gobj=obj.hex(),item_header=body[:32].hex(),data=body.hex(),root_pointer='80c00200',root_data='00'*136,hit_joints=[dict(index=0,pointer='80c00200',data='00'*136)])
    q=[('m80c01004,4','80c00100'),('m80c00100,38',obj.hex()),('m80c01000,20',body[:32].hex())]
    for off,n in [(0,1024),(1024,1024),(2048,1024),(3072,972)]:q.append((f'm{0x80c01000+off:x},{n:x}',body[off:off+n].hex()))
    q += [('m80c00200,88','00'*136)]*2
    return s,q


class ProjectilePacketTests(unittest.TestCase):
    def test_userdata_full_item_root_and_active_joint(self):
        s,q=fixture();c=Cursor(q,0,2*len(q));item(c,s,'80c01000');c.done()
    def test_active_joint_omission_rejects(self):
        s,q=fixture();s['hit_joints']=[]
        with self.assertRaisesRegex(ValueError,'active joint coverage'):item(Cursor(q,0,2*len(q)),s,'80c01000')
    def test_damage_payload_change_rejects(self):
        s,q=fixture();b=bytearray.fromhex(s['data']);b[0xca0]^=1;s['data']=b.hex()
        with self.assertRaisesRegex(ValueError,'packet/payload'):item(Cursor(q,0,2*len(q)),s,'80c01000')
    def test_wrong_userdata_binding_rejects(self):
        s,q=fixture()
        with self.assertRaisesRegex(ValueError,'userdata association'):item(Cursor(q,0,2*len(q)),s,'80c02000')
    def test_wrong_destructor_rejects(self):
        s,q=fixture();b=bytearray.fromhex(s['gobj']);b[48:52]=bytes(4);s['gobj']=b.hex()
        with self.assertRaisesRegex(ValueError,'destructor'):item(Cursor(q,0,2*len(q)),s,'80c01000')


def hit_fixture():
    a,_=fixture();d=bytearray.fromhex(a['data']);d[0x5e0:0x5e4]=bytes.fromhex('3f800000');d[0xc34:0xc38]=(1).to_bytes(4,'big');d[0x518:0x51c]=bytes.fromhex('80c0e000');a['data']=d.hex()
    v=copy.deepcopy(a);vd=bytearray(4044)
    for off,value in [(4,0x80c00500),(16,209),(0xacc+32,0x80c00400),(0xca0,1),(0xdd4,0x80c05000)]:vd[off:off+4]=value.to_bytes(4,'big')
    vd[0xac8]=1;v.update(data=vd.hex(),item_pointer='80c03000',gobj_pointer='80c00500',root_pointer='80c00400')
    regs={'3':'00000002','4':'80c01000','5':'80c015d4','6':'80c03000','7':'80c03acc','16':'00000000','17':'00000001','1b':'80c01000','1f':'80c03000','43':'80270bf4'}
    return dict(registers=regs,attacker=a,victim=v,fighter=dict(gobj_pointer='80c0e000'),counters='00000095'*3,invocation=11,log_count='00000000'),{'80c05000':199}


class ProjectileBindingTests(unittest.TestCase):
    def test_direct_item_hit_hurt_and_damage(self):
        p,slots=hit_fixture();h=bind_hit(p,slots)
        self.assertEqual((h['tick'],h['target_slot'],h['damage_integer'],h['hit_index'],h['hurt_index']),(150,199,1,0,0))
    def test_wrong_call_site_rejects(self):
        p,slots=hit_fixture();p['registers']['43']='802705e8'
        with self.assertRaisesRegex(ValueError,'source/caller'):bind_hit(p,slots)
    def test_hit_pointer_inside_wrong_member_rejects(self):
        p,slots=hit_fixture();p['registers']['5']='80c015d8'
        with self.assertRaisesRegex(ValueError,'outside attacker'):bind_hit(p,slots)
    def test_undeclared_hurt_member_rejects(self):
        p,slots=hit_fixture();p['registers']['7']='80c03b10';p['registers']['16']='00000001'
        with self.assertRaisesRegex(ValueError,'declared victim'):bind_hit(p,slots)
    def test_damage_conversion_disagreement_rejects(self):
        p,slots=hit_fixture();p['registers']['17']='00000002'
        with self.assertRaisesRegex(ValueError,'damage integer'):bind_hit(p,slots)
    def test_wrong_target_attachment_rejects(self):
        p,slots=hit_fixture();slots['80c05000']=202
        with self.assertRaisesRegex(ValueError,'slot199'):bind_hit(p,slots)


if __name__=='__main__':unittest.main()
