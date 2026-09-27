"""Relocation and order/decision/bit falsification for the V5 invocation sidecar."""
import copy

from audit_gdb_inputs import require
from audit_transition_probe import first_difference
from project_reference_v5 import project
from reference_lifetime_controls_v1 import relocate
from reference_projection_controls_v1 import replace_bytes


def controls(raw,baseline,view):
    moved,count=relocate(raw,view);require(first_difference(baseline,project(moved)[0]) is None,'V5 relocation differs')
    events=raw['invocation_events'];visit=next(e['index'] for e in events if e['kind']=='visit');call=visit+1;returned=visit+2;advance=visit+3
    cases=[('wrong_call_target',['invocation_events',call,'registers','c'],0,'817ffffc'),
           ('wrong_call_lr',['invocation_events',call,'after_registers','43'],0,'817ffffc'),
           ('wrong_return_lr',['invocation_events',returned,'registers','43'],0,'80390e04'),
           ('wrong_next_process',['invocation_events',advance,'after_registers','1b'],0,'817ffffc'),
           ('wrong_process_owner',['invocation_events',visit,'process_data'],16,'817ffffc')]
    d=bytes.fromhex(events[visit]['process_data'])
    cases += [('blocked_process_still_invoked',['invocation_events',visit,'process_data'],13,f'{d[13]|128:02x}')]
    out=[]
    for name,path,off,bits in cases:
        changed=copy.deepcopy(raw);replace_bytes(changed,path,off,bits)
        try:project(changed)
        except ValueError as e:out.append({'case':name,'result':'rejected','reason':str(e),'mutation':{'path':path,'byte_offset':off,'bits':bits}})
        else:raise ValueError('Invocation mutation escaped: '+name)
    for name,index in [('missing_visit',visit),('missing_call',call),('missing_return',returned),('missing_advance',advance)]:
        changed=copy.deepcopy(raw);del changed['invocation_events'][index]
        for i,p in enumerate(changed['invocation_events']):p['index']=i
        try:project(changed)
        except ValueError as e:out.append({'case':name,'result':'rejected','reason':str(e)})
        else:raise ValueError('Missing invocation phase escaped: '+name)
    for name,offset in [('changed_reserved_flag_bit',13),('changed_process_padding',14)]:
        changed=copy.deepcopy(raw)
        for i in (visit,call):
            value=bytes.fromhex(events[i]['process_data']);replace_bytes(changed,['invocation_events',i,'process_data'],offset,f'{value[offset]^1:02x}')
        difference=first_difference(baseline,project(changed)[0]);require(difference is not None,'Exact invocation bits lost')
        out.append({'case':name,'result':'different','difference':difference})
    return {'synthetic_relocation_locations':count,'relocation_difference':None,'mutations':out}
