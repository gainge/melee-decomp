import copy
import unittest
from audit_phase_items_v1 import item_point,exact
from phase_item_view_v1 import target


def fixture():
    data=bytearray(4044)
    def put(off,value):data[off:off+4]=value.to_bytes(4,'big')
    put(4,0x80c00100);put(16,209);put(28,1);put(0xdd4,0x80c00300)
    data[0xac8]=1;put(0xacc+32,0x80c00200)
    obj=bytearray(56);obj[40:44]=(0x80c00200).to_bytes(4,'big')
    original=dict(item_pointer='80c01000',gobj_pointer='80c00100',gobj=obj.hex(),item_header=data[:88].hex(),hurt_capsules=data[0xac8:0xac8+140].hex(),target_joint='80c00300')
    item=dict(item_pointer='80c01000',gobj_pointer='80c00100',data=data.hex(),root_pointer='80c00200',root_data='00'*136)
    stream=[('m'+format(0x80c01000+off,'x')+','+format(min(1024,4044-off),'x'),data[off:off+1024].hex()) for off in range(0,4044,1024)]+[('m80c00200,88','00'*136)]
    phase=dict(tick=84,kind='after_pad',state=dict(geometry=dict(items=[original]),stage_joints=[dict(pointer='80c00300',slot=202)]),event_range=[0,10])
    point=dict(tick=84,kind='after_pad',priority=-1,items=[item],event_range=[0,10])
    return point,phase,stream


class ItemPayloadTests(unittest.TestCase):
    def test_first_difference_localizes_record_and_field(self):
        left=[{'damage':0},{'damage':2},{'damage':3}]
        right=[{'damage':0},{'damage':4},{'damage':5}]
        with self.assertRaises(ValueError) as caught:exact(left,right,'Item comparison')
        self.assertEqual(str(caught.exception),'Item comparison: {"field": "[1].damage", "left": 2, "right": 4}')
    def test_complete_body_and_root_packets(self):
        point,phase,stream=fixture();self.assertEqual(item_point(point,phase,stream),1)
    def test_damage_byte_without_matching_packet_rejects(self):
        point,phase,stream=fixture();b=bytearray.fromhex(point['items'][0]['data']);b[0xcbc]^=1;point['items'][0]['data']=b.hex()
        with self.assertRaisesRegex(ValueError,'packet/payload'):item_point(point,phase,stream)
    def test_wrong_phase_association_rejects(self):
        point,phase,stream=fixture();point['priority']=1
        with self.assertRaisesRegex(ValueError,'association'):item_point(point,phase,stream)
    def test_missing_item_rejects(self):
        point,phase,stream=fixture();point['items']=[]
        with self.assertRaisesRegex(ValueError,'coverage'):item_point(point,phase,stream)
    def test_old_header_overlap_mismatch_rejects(self):
        point,phase,stream=fixture();phase['state']['geometry']['items'][0]['item_header']='ff'+phase['state']['geometry']['items'][0]['item_header'][2:]
        with self.assertRaisesRegex(ValueError,'header overlap'):item_point(point,phase,stream)
    def test_unknown_owner_rejects(self):
        point,phase,stream=fixture();item=point['items'][0];b=bytearray.fromhex(item['data']);b[0x518:0x51c]=bytes.fromhex('80001000');item['data']=b.hex()
        with self.assertRaisesRegex(ValueError,'Unknown phase item GObj'):target(item,phase['state']['geometry']['items'][0],phase,{})
    def test_hitlag_value_difference_preserved(self):
        point,phase,stream=fixture();item=point['items'][0];original=phase['state']['geometry']['items'][0];before=target(item,original,phase,{})
        b=bytearray.fromhex(item['data']);b[0xcbc:0xcc0]=bytes.fromhex('3f800000');item['data']=b.hex();after=target(item,original,phase,{})
        self.assertEqual(after['damage']['xCBC_hitlagFrames'],'3f800000');self.assertNotEqual(after,before)
    def test_inactive_item_bytes_remain_raw_only(self):
        point,phase,stream=fixture();item=point['items'][0];original=phase['state']['geometry']['items'][0];before=target(item,original,phase,{})
        old=copy.deepcopy(item);b=bytearray.fromhex(item['data']);b[0x5d4+72]^=1;item['data']=b.hex()
        self.assertEqual(target(item,original,phase,{}),before);self.assertNotEqual(item,old)
    def test_unknown_target_joint_rejects(self):
        point,phase,stream=fixture();item=point['items'][0];b=bytearray.fromhex(item['data']);b[0xacc+32:0xacc+36]=bytes.fromhex('80001000');item['data']=b.hex()
        with self.assertRaisesRegex(ValueError,'Unknown target item joint'):target(item,phase['state']['geometry']['items'][0],phase,{})
    def test_disabled_alternate_owner_is_not_promoted(self):
        point,phase,stream=fixture();item=point['items'][0];original=phase['state']['geometry']['items'][0];before=target(item,original,phase,{})
        b=bytearray.fromhex(item['data']);b[0x51c:0x520]=bytes.fromhex('897b7bce');item['data']=b.hex();self.assertEqual(target(item,original,phase,{}),before)
        self.assertEqual(before['alternate_owner']['qualification'],'disabled_storage_raw_only')
    def test_enabled_unknown_alternate_owner_rejects(self):
        point,phase,stream=fixture();item=point['items'][0];b=bytearray.fromhex(item['data']);b[0xdc8]|=128;b[0x51c:0x520]=bytes.fromhex('897b7bce');item['data']=b.hex()
        with self.assertRaisesRegex(ValueError,'Unknown phase item GObj'):target(item,phase['state']['geometry']['items'][0],phase,{})


if __name__=='__main__':unittest.main()
