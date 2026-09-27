"""Declared-reference relocation and falsification for the allocation ledger only."""
import copy
from audit_gdb_inputs import require
from audit_transition_probe import first_difference
from two_jolt_ledger_v1 import ledger
from allocation_controls_v1 import relocate
from reference_projection_controls_v1 import replace_bytes


def controls(raw,canonical,life):
    moved,count=relocate(raw,life);require(first_difference(canonical,ledger(moved)[0]) is None,'Relocation changes allocation generations')
    created=next(p for p in raw['scheduler_events'] if p['kind']=='gobj_constructor_fields')
    queued=next(p for p in raw['scheduler_events'] if p['kind']=='proc_queued')
    item=next(p for p in raw['lifecycle_points'] if p['kind']=='item_identity_initialized')
    freed=next(p for p in raw['lifecycle_points'] if p['kind']=='gobj_unlinked_free')
    out=[]
    cases=[('wrong_new_serial',['lifecycle_points',item['index'],'subject','item_header'],28,'00000063'),
        ('unobserved_allocation',['lifecycle_boundaries',40,'next_serial'],0,'00000063'),
        ('wrong_queue_child',['scheduler_events',queued['index'],'before'],0,'817ffffc'),
        ('wrong_constructor_write',['scheduler_events',created['index'],'after'],16,'00000001'),
        ('unsupported_insertion_mode',['scheduler_events',created['index'],'registers','1a'],0,'00000001')]
    for name,path,off,bits in cases:
        altered=copy.deepcopy(raw);replace_bytes(altered,path,off,bits)
        if name=='wrong_queue_child':replace_bytes(altered,[*path[:-1],'after'],off,bits)
        try:ledger(altered)
        except ValueError as e:out.append({'case':name,'result':'rejected','reason':str(e)})
        else:raise ValueError('Allocation mutation escaped: '+name)
    for name,field,index in [('missing_constructor','scheduler_events',created['index']),('missing_process_create','scheduler_events',queued['index']),('missing_owner_free','lifecycle_points',freed['index']),('missing_item_identity','lifecycle_points',item['index'])]:
        altered=copy.deepcopy(raw);del altered[field][index]
        for i,p in enumerate(altered[field]):p['index']=i
        try:ledger(altered)
        except ValueError as e:out.append({'case':name,'result':'rejected','reason':str(e)})
        else:raise ValueError('Missing allocation event escaped: '+name)
    return {'synthetic_relocation_locations':count,'relocation_difference':None,'mutations':out,
        'scope':'Relocates only declared fields used by this bounded ledger; preserves address reuse. It is not a relocation of the full raw trace or unqualified victim/padding fields.'}
