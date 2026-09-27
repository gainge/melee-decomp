"""Relocation, graph/order/lifetime and numeric controls for scheduler V4."""
import copy

from audit_gdb_inputs import require
from audit_transition_probe import first_difference
from project_reference_v4 import project
from reference_lifetime_controls_v1 import relocate
from reference_projection_controls_v1 import replace_bytes


def controls(raw,baseline,view):
    moved,count=relocate(raw,view)
    require(first_difference(baseline,project(moved)[0]) is None,'V4 relocation differs')
    cases=[('changed_queue_tail',['scheduler_points',0,'queue_index'],0,'817ffffc'),
           ('unresolved_callback',['scheduler_points',0,'procs',0,'data'],20,'817ffffc'),
           ('unresolved_owner',['scheduler_points',0,'procs',0,'data'],16,'817ffffc'),
           ('changed_owner_child',['scheduler_points',0,'objects',0,'data'],24,'817ffffc'),
           ('changed_free_callback',['scheduler_events',0,'before'],20,'80080e18')]
    outcomes=[]
    for name,path,off,bits in cases:
        changed=copy.deepcopy(raw);replace_bytes(changed,path,off,bits)
        try:project(changed)
        except ValueError as e:outcomes.append({'case':name,'result':'rejected','reason':str(e),'mutation':{'path':path,'byte_offset':off,'bits':bits}})
        else:raise ValueError('Scheduler mutation escaped: '+name)
    for name in ('missing_process_free','reordered_process_frees','unsupported_creation','reordered_graph_records'):
        changed=copy.deepcopy(raw)
        if name=='missing_process_free':del changed['scheduler_events'][0]
        elif name=='reordered_process_frees':
            a,b=changed['scheduler_events'][:2];ar,br=a['event_range'],b['event_range']
            changed['scheduler_events'][:2]=[b,a];b['event_range'],a['event_range']=ar,br
        elif name=='unsupported_creation':changed['scheduler_events'][0]['kind']='proc_queued'
        else:changed['scheduler_points'][0]['procs'].reverse()
        for i,e in enumerate(changed['scheduler_events']):e['index']=i
        try:project(changed)
        except ValueError as e:outcomes.append({'case':name,'result':'rejected','reason':str(e)})
        else:raise ValueError('Scheduler mutation escaped: '+name)
    for name,path,off in [('changed_process_flags',['scheduler_points',0,'procs',0,'data'],13),
                          ('changed_process_padding',['scheduler_points',0,'procs',0,'data'],14)]:
        changed=copy.deepcopy(raw);value=changed
        for key in path:value=value[key]
        bits=f'{int(value[off*2:off*2+2],16)^1:02x}';replace_bytes(changed,path,off,bits)
        difference=first_difference(baseline,project(changed)[0]);require(difference is not None,'Scheduler bits mutation escaped')
        outcomes.append({'case':name,'result':'different','difference':difference,'mutation':{'path':path,'byte_offset':off,'bits':bits}})
    return {'synthetic_relocation_locations':count,'relocation_difference':None,'mutations':outcomes}
