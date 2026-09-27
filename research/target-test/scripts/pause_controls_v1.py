"""Relocation and deliberate corruption of the bounded pause scheduler view."""
import copy
from audit_gdb_inputs import require
from audit_transition_probe import first_difference
from project_pause_v1 import project
from reference_projection_controls_v1 import replace_bytes


def relocate(raw,view):
    changed=copy.deepcopy(raw)
    mapping={address:0x81000000+256*(len(view.addresses)-i) for i,address in enumerate(sorted(view.addresses))}
    seen=set()
    for ref in view.references:
        if ref['mode']!='dynamic' or ref['resolved'] is None:continue
        key=(tuple(ref['path']),ref['byte_offset'])
        if key in seen:continue
        seen.add(key);replace_bytes(changed,ref['path'],ref['byte_offset'] or 0,f'{mapping[int(ref["raw"],16)]:08x}')
    return changed,len(seen)


def controls(raw,canonical,view):
    moved,count=relocate(raw,view)
    require(first_difference(canonical,project(moved)[0]) is None,'Pause relocation differs')
    outcomes=[]
    visit=next(p for p in raw['invocation_events'] if p['kind']=='visit')
    invoke=next(p for p in raw['invocation_events'] if p['kind']=='invoke')
    advance=next(p for p in raw['invocation_events'] if p['kind']=='advance' and p['after_registers']['1b']!='00000000')
    cases=[('wrong_callback_target',['invocation_events',invoke['index'],'registers','c'],0,'80000000'),
           ('wrong_advance',['invocation_events',advance['index'],'after_registers','1b'],0,'00000000'),
           ('unresolved_process',['invocation_events',visit['index'],'registers','1b'],0,'817ffffc'),
           ('wrong_pass_mask',['invocation_events',visit['index'],'registers','1e'],0,'00000000'),
           ('changed_owner_link',['scheduler_points',0,'procs',0,'data'],16,'817ffffc'),
           ('changed_pause_flag',['pause_points',1,'scene_state'],16,'00000000'),
           ('changed_scene_padding',['pause_points',1,'scene_state'],64,'80000000')]
    for name,path,off,bits in cases:
        altered=copy.deepcopy(raw);replace_bytes(altered,path,off,bits)
        try:diff=first_difference(canonical,project(altered)[0])
        except ValueError as e:outcomes.append({'case':name,'result':'rejected','reason':str(e)});continue
        if name=='changed_scene_padding':
            require(diff is None and first_difference(raw,altered) is not None,'Raw-only padding boundary differs')
            outcomes.append({'case':name,'result':'raw_differs_sidecar_equal'});continue
        require(diff is not None,'Mutation escaped '+name);outcomes.append({'case':name,'result':'sidecar_differs'})
    altered=copy.deepcopy(raw)
    index=next(p['index'] for p in altered['invocation_events'] if p['kind']=='return')
    del altered['invocation_events'][index]
    for i,p in enumerate(altered['invocation_events']):p['index']=i
    try:project(altered)
    except ValueError as e:outcomes.append({'case':'missing_callback_return','result':'rejected','reason':str(e)})
    else:raise ValueError('Missing callback return escaped')
    return {'synthetic_relocation_locations':count,'relocation_difference':None,'mutations':outcomes}
