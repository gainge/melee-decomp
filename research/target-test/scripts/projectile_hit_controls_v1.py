"""Packet, causal, value and scoped relocation controls for the first jolt hit."""
import copy
from audit_gdb_inputs import require
from audit_projectile_hit_v1 import normalize
from projectile_hit_model_v1 import view


def controls(raw, events):
    out=[];baseline=view(raw)
    for case in ('changed_body','missing_wrapper'):
        changed=copy.deepcopy(raw)
        if case=='changed_body':
            s=changed['projectile_boundaries'][0]['items'][0];b=bytearray.fromhex(s['data']);b[0xca0]^=1;s['data']=b.hex()
        else:changed['projectile_points'].pop(0)
        try:normalize(changed,events)
        except ValueError as e:out.append(dict(case=case,result='rejected',reason=str(e)))
        else:raise ValueError('Projectile packet corruption escaped: '+case)
    for case in ('wrong_caller','wrong_hit_member','lost_userdata_free','uncleared_gobj','wrong_callback_owner'):
        changed=copy.deepcopy(raw);p=next(p for p in changed['projectile_points'] if p['kind']=='damage_log')
        if case=='wrong_caller':p['registers']['43']='802705e8'
        elif case=='wrong_hit_member':p['registers']['5']=format(int(p['registers']['5'],16)+4,'08x')
        elif case=='lost_userdata_free':changed['projectile_lifecycle_points'].pop(1)
        elif case=='uncleared_gobj':
            s=changed['projectile_lifecycle_points'][2]['subject'];b=bytearray.fromhex(s['gobj']);b[7]=6;s['gobj']=b.hex()
        else:changed['damage_points'][0]['r3']='80001000'
        try:view(changed)
        except ValueError as e:out.append(dict(case=case,result='rejected',reason=str(e)))
        else:raise ValueError('Projectile causal corruption escaped: '+case)
    changed=copy.deepcopy(raw);p=next(p for p in changed['projectile_points'] if p['kind']=='damage_log');s=p['attacker'];b=bytearray.fromhex(s['data']);b[0x5d4+100]^=1;s['data']=b.hex()
    require(view(changed)!=baseline,'Stored projectile collision position difference lost');out.append(dict(case='stored_collision_position',result='partial_view_difference'))
    changed=copy.deepcopy(raw);s=changed['projectile_boundaries'][0]['items'][0];b=bytearray.fromhex(s['data']);b[0x5d4+72]^=1;s['data']=b.hex()
    require(changed!=raw and view(changed)==baseline,'Inactive target storage exclusion differs');out.append(dict(case='inactive_target_storage',result='partial_view_equal_raw_difference'))
    changed=copy.deepcopy(raw);hit=next(p for p in changed['projectile_points'] if p['kind']=='damage_log')
    mapping={s['item_pointer']:format(int(s['item_pointer'],16)+0x100000,'08x') for s in (hit['attacker'],hit['victim'])};references=0
    def walk(value):
        nonlocal references
        if isinstance(value,dict):
            if {'item_pointer','gobj'}<=value.keys() and value['item_pointer'] in mapping:
                old=value['item_pointer'];value['item_pointer']=mapping[old]
                if value['gobj'][88:96]==old:value['gobj']=value['gobj'][:88]+mapping[old]+value['gobj'][96:]
                references+=1
            for child in value.values():walk(child)
        elif isinstance(value,list):
            for child in value:walk(child)
    walk(changed)
    for p in changed['projectile_points']:
        if p['kind']!='damage_log':continue
        for key in ('4','1b','6','1f'):p['registers'][key]=mapping[p['registers'][key]]
        for key in ('5','7'):p['registers'][key]=format(int(p['registers'][key],16)+0x100000,'08x')
    for p in changed['projectile_lifecycle_points']:
        if p['kind']=='item_userdata_free':p['registers']['4']=mapping[p['registers']['4']]
    require(references>0 and changed!=raw and view(changed)==baseline,'Scoped projectile userdata relocation differs')
    out.append(dict(case='scoped_item_userdata_relocation',result='partial_view_equal_raw_difference',item_records=references,scope='Named Item userdata, containing hit/hurt and free-argument references only; raw packet equality and whole-guest relocation are not claimed.'))
    return out
