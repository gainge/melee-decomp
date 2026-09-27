"""Corruption, value and scoped relocation controls for the movement companion."""
import copy
from audit_gdb_inputs import require
from audit_movement_route_v1 import point
from audit_terminal_v1 import pairs
from movement_route_view_v1 import view, state, jump_evidence


def controls(raw,events):
    stream=pairs(events);out=[]
    # Exercise all new packet classes without repeatedly copying the entire RSP log.
    index=187;original=raw['movement_points'][index];row=raw['samples'][index];boundary=raw['boundary_points'][index]
    def reject(name,change,expected):
        p=copy.deepcopy(original);change(p)
        try:point(p,row,boundary,stream)
        except ValueError as e:
            require(expected in str(e),'Movement control rejected for another reason: '+str(e))
            out.append(dict(name=name,status='rejected',diagnostic=str(e)));return
        raise ValueError('Movement corruption accepted: '+name)
    def byte(p,key,offset):
        d=bytearray.fromhex(p['fighter_ranges'][key]);d[offset]^=1;p['fighter_ranges'][key]=d.hex()
    reject('changed_collision_body',lambda p:byte(p,'collision',164),'packet/payload')
    reject('missing_ecb_joint',lambda p:p['ecb_joints'].pop(),'reference coverage')
    reject('wrong_ecb_part',lambda p:p['ecb_joints'][0].update(part_index=45 if p['ecb_joints'][0]['part_index']!=45 else 44),'part binding')
    reject('wrong_stage_slot',lambda p:p['stage_joints'][0].update(slot=999),'slot coverage')
    reject('wrong_completed_boundary',lambda p:p.update(tick=187),'boundary placement')
    baseline=view(raw)
    changed=copy.deepcopy(baseline['states']);changed[398]['fighter']['action_variables']['is_short_hop']=0
    try:jump_evidence(changed)
    except ValueError as e:
        require('flag changed' in str(e),'Wrong jump control failure');out.append(dict(name='wrong_short_hop_flag',status='rejected',diagnostic=str(e)))
    else:raise ValueError('Wrong jump height accepted')
    p=copy.deepcopy(original);byte(p,'collision',340)
    require(state(p,row)!=state(original,row),'Changed surface normal lost from value view')
    out.append(dict(name='surface_normal_change',status='typed_view_difference',scope='Synthetic value mutation, not a packet-valid capture'))
    p=copy.deepcopy(original);byte(p,'attributes',387)
    require(p!=original and state(p,row)==state(original,row),'Excluded attribute storage changed value view')
    out.append(dict(name='excluded_attribute_storage',status='raw_difference_view_equal'))
    # Relocate every declared primary ECB pointer and matching main-part slot;
    # leave unrelated fields and all packet provenance untouched and explicitly out of scope.
    count=0
    for p,row in zip(raw['movement_points'],raw['samples']):
        moved=copy.deepcopy(p);mapping={n['pointer']:f'{0x81000000+n["part_index"]*0x100:x}' for n in moved['ecb_joints']}
        for n in moved['ecb_joints']:n['pointer']=mapping[n['pointer']];count+=1
        for key,offsets in [('collision',range(264,292,4))]:
            d=bytearray.fromhex(moved['fighter_ranges'][key])
            for off in offsets:d[off:off+4]=bytes.fromhex(mapping[d[off:off+4].hex()])
            moved['fighter_ranges'][key]=d.hex()
        d=bytearray.fromhex(moved['parts']['records'])
        for i in range(46):
            old=d[16*i:16*i+4].hex()
            if old in mapping:d[16*i:16*i+4]=bytes.fromhex(mapping[old])
        moved['parts']['records']=d.hex()
        require(moved!=p and state(moved,row)==state(p,row),'Scoped ECB relocation changed value view')
    out.append(dict(name='scoped_ecb_reference_relocation',status='raw_difference_view_equal',references=count,
                    scope='Only declared ECB references and corresponding primary part slots move. No packet, full guest graph, root or lifecycle relocation is claimed.'))
    return out
