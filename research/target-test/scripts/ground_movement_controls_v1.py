"""Packet, case-order and physical-stop controls for corrected ground fixtures."""
import copy
from audit_gdb_inputs import require
from audit_movement_route_v1 import point
from audit_ground_movement_v1 import coverage
from audit_terminal_v1 import pairs
from ground_movement_model_v1 import input_actions,view
from movement_route_view_v1 import state


def controls(raw,events,recipe):
    stream=pairs(events);cases=coverage(raw['samples'],recipe)['cases'];baseline=view(raw,cases);out=[]
    i=cases[0]['start']-1;original=raw['movement_points'][i];row=raw['samples'][i];boundary=raw['boundary_points'][i]
    def reject_point(name,change,expected):
        p=copy.deepcopy(original);change(p)
        try:point(p,row,boundary,stream)
        except ValueError as e:
            require(expected in str(e),'Ground packet control rejected for wrong reason: '+str(e));out.append(dict(name=name,status='rejected',diagnostic=str(e)));return
        raise ValueError('Ground packet corruption accepted: '+name)
    def mutate_range(p,key,off):
        d=bytearray.fromhex(p['fighter_ranges'][key]);d[off]^=1;p['fighter_ranges'][key]=d.hex()
    reject_point('changed_ground_velocity',lambda p:mutate_range(p,'core',239),'packet/payload')
    reject_point('missing_ecb_reference',lambda p:p['ecb_joints'].pop(),'reference coverage')
    reject_point('wrong_grounded_boundary',lambda p:p.update(tick=p['tick']+1),'boundary placement')
    def reject_model(name,changed,expected,fn):
        try:fn(changed)
        except ValueError as e:
            require(expected in str(e),'Ground model control rejected for wrong reason: '+str(e));out.append(dict(name=name,status='rejected',diagnostic=str(e)));return
        raise ValueError('Ground model corruption accepted: '+name)
    changed=copy.deepcopy(raw);changed['samples'][i]['raw']='00'*48
    reject_model('lost_first_walk_input',changed,'case order',lambda r:coverage(r['samples'],recipe))
    changed=copy.deepcopy(raw)
    for sample in changed['samples'][cases[0]['start']-1:cases[0]['end']]:sample['gameplay']['fighter']['action']='0000000e'
    reject_model('lost_walking_action',changed,'Missing walking action',lambda r:input_actions(r,cases))
    changed=copy.deepcopy(raw)
    d=bytearray.fromhex(changed['movement_points'][84]['fighter_ranges']['core']);d[224:228]=(1).to_bytes(4,'big');changed['movement_points'][84]['fighter_ranges']['core']=d.hex()
    reject_model('airborne_ground_fixture',changed,'became airborne',lambda r:view(r,cases))
    changed=copy.deepcopy(raw)
    for p in changed['movement_points'][cases[-1]['start']-1:cases[-1]['end']]:
        d=bytearray.fromhex(p['fighter_ranges']['core']);d[236:240]=bytes.fromhex('3dcccccd');p['fighter_ranges']['core']=d.hex()
    reject_model('nonzero_final_ground_stop',changed,'stable zero-ground-velocity stop',lambda r:view(r,cases))
    p=copy.deepcopy(original);mutate_range(p,'collision',340)
    require(state(p,row)!=state(original,row),'Ground surface change disappeared')
    out.append(dict(name='surface_normal_change',status='typed_view_difference',scope='Synthetic value change, not a packet-valid trace'))
    p=copy.deepcopy(original);mutate_range(p,'attributes',387)
    require(p!=original and state(p,row)==state(original,row),'Ground excluded byte affected partial view')
    out.append(dict(name='excluded_attribute_byte',status='raw_difference_view_equal'))
    return out
