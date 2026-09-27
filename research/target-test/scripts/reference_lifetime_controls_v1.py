"""Relocation and falsification controls for the bounded lifetime projection."""
import copy

from audit_gdb_inputs import require
from audit_transition_probe import first_difference
from project_reference_v3 import project
from reference_projection_controls_v1 import replace_bytes


def relocate(raw,view):
    changed=copy.deepcopy(raw)
    mapping={address:0x81000000+256*(len(view.addresses)-i) for i,address in enumerate(sorted(view.addresses))}
    fighter=view.identities['player/0/entity/0/fighter']
    for identity,address in view.identities.items():
        if identity.startswith('controller/queue/slot/'):
            mapping[address]=0x81100000+48*int(identity.rsplit('/',1)[1])
        if identity.startswith('player/0/entity/0/hitbox/'):
            mapping[address]=mapping[fighter]+2324+312*int(identity.rsplit('/',1)[1])
    require(len(set(mapping.values()))==len(mapping),'Synthetic relocation aliases identities')
    seen=set()
    for ref in view.references:
        if ref['mode']!='dynamic' or ref['resolved'] is None:continue
        path,off=ref['path'],ref['byte_offset'];key=(tuple(path),off)
        if key in seen:continue
        seen.add(key)
        replace_bytes(changed,path,off or 0,f'{mapping[int(ref["raw"],16)]:08x}')
    return changed,len(seen)


def controls(raw,baseline,view):
    moved,count=relocate(raw,view)
    require(first_difference(baseline,project(moved)[0]) is None,'V3 relocation changes projection')
    first=next(p for p in raw['lifecycle_points'] if p['kind']=='item_userdata_free')
    insertion=next(p for p in raw['lifecycle_points'] if p['hitbox_index'] is not None and p['kind']=='victims_insert_1')
    ref=view.ledger['active_victim_references'][0]
    geo_index=next(i for i,p in enumerate(raw['geometry_points']) if p['tick']==ref['tick'])
    alt=next(r['item_pointer'] for r in view.ledger['identities'] if r['item_pointer']!=ref['raw_pointer'])
    cases=[('changed_live_serial',['lifecycle_points',first['index'],'subject','item_header'],28,'00000063'),
           ('changed_remembered_victim',['geometry_points',geo_index,'fighter_hit_capsules'],ref['hitbox']*312+116+8*ref['entry'],alt),
           ('unresolved_insertion',['lifecycle_points',insertion['index'],'registers','5'],0,'817ffffc'),
           ('unobserved_allocation',['lifecycle_boundaries',5,'next_serial'],0,'00000063')]
    outcomes=[]
    for name,path,off,bits in cases:
        altered=copy.deepcopy(raw);replace_bytes(altered,path,off,bits)
        try:project(altered)
        except ValueError as e:outcomes.append({'case':name,'result':'rejected','reason':str(e),'mutation':{'path':path,'byte_offset':off,'bits':bits}})
        else:raise ValueError('Lifetime mutation escaped: '+name)
    altered=copy.deepcopy(raw);del altered['lifecycle_points'][first['index']]
    for i,p in enumerate(altered['lifecycle_points']):p['index']=i
    try:project(altered)
    except ValueError as e:outcomes.append({'case':'missing_userdata_free','result':'rejected','reason':str(e)})
    else:raise ValueError('Missing free escaped')
    return {'synthetic_relocation_locations':count,'relocation_difference':None,'mutations':outcomes}
