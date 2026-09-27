"""Declared-reference relocation and falsification for the allocation ledger only."""
import copy
from audit_gdb_inputs import require
from audit_transition_probe import first_difference
from allocation_ledger_v1 import ledger
from reference_projection_controls_v1 import replace_bytes


def relocate(raw,life):
    moved=copy.deepcopy(raw);addresses={int(a,16) for kind,a in life.history}
    tables=('plink_heads_pointer','plink_tails_pointer','queue_heads_pointer','queue_index_pointer')
    addresses.update(int(p[k],16) for p in raw['scheduler_points'] for k in tables)
    mapping={a:0x81000000+256*(len(addresses)-i) for i,a in enumerate(sorted(addresses))};locations=set()
    def ref(path,off=0):
        value=raw
        for k in path:value=value[k]
        address=int(value[off*2:off*2+8],16)
        if address==0:return
        require(address in mapping,'Relocation field lacks observed allocation/table')
        key=(tuple(path),off)
        if key not in locations:replace_bytes(moved,path,off,f'{mapping[address]:08x}');locations.add(key)
    def header(path):
        for off in (8,12,24):ref(path,off)
    def proc(path):
        for off in (0,4,8,16):ref(path,off)
    for i,p in enumerate(raw['scheduler_points']):
        root=['scheduler_points',i]
        for k in tables:ref(root+[k])
        for k in ('plink_heads','plink_tails','queue_heads','queue_index'):
            for off in range(0,len(p[k])//2,4):ref(root+[k],off)
        for off in (0,8,16,20):ref(root+['globals'],off)
        ref(root+['current_owner'])
        for j,o in enumerate(p['objects']):ref(root+['objects',j,'pointer']);header(root+['objects',j,'data'])
        for j,n in enumerate(p['procs']):ref(root+['procs',j,'pointer']);proc(root+['procs',j,'data'])
    for i,p in enumerate(raw['scheduler_events']):
        root=['scheduler_events',i];ref(root+['pointer'])
        if p['kind']=='gobj_constructor_fields':
            ref(root+['registers','1f'])
        else:
            ref(root+['registers','1e' if p['kind']=='proc_queued' else '4'])
            proc(root+['before']);ref(root+['owner_pointer']);header(root+['owner'])
            if p['after'] is not None:proc(root+['after'])
    for i,p in enumerate(raw['lifecycle_points']):
        sub=p['subject']
        if sub is None:continue
        root=['lifecycle_points',i,'subject'];ref(root+['gobj_pointer'])
        if 'item_pointer' in sub:
            ref(root+['item_pointer']);ref(root+['gobj'],44);ref(root+['item_header'],4)
    for i,p in enumerate(raw['geometry_points']):
        if p['tick']<154:continue
        for j,it in enumerate(p['items']):
            root=['geometry_points',i,'items',j]
            ref(root+['gobj_pointer']);ref(root+['item_pointer']);ref(root+['gobj'],44);ref(root+['item_header'],4)
    return moved,len(locations)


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
