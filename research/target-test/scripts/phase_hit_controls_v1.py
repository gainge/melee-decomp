"""Corruption and limited relocation controls for phase-local hitbox provenance."""
import copy
from audit_gdb_inputs import require
from phase_hit_provenance_v1 import view


def controls(raw):
    original=view(raw); results=[]
    for label in ('unknown_joint','lost_phase_victim','missing_leaf'):
        r=copy.deepcopy(raw)
        if label=='missing_leaf':r['lifecycle_points'].pop(0)
        else:
            p=next(p for p in r['phase_points'] if (p['tick'],p['kind'],p.get('priority'))==(157,'priority_end',13))
            g=p['state']['geometry'];b=bytearray.fromhex(g['fighter_hit_capsules'])
            off=72 if label=='unknown_joint' else 116;b[off:off+4]=bytes.fromhex('80001000' if label=='unknown_joint' else '00000000');g['fighter_hit_capsules']=b.hex()
        try:view(r)
        except ValueError as e:results.append(dict(case=label,result='rejected',reason=str(e)))
        else:raise ValueError('Phase hit corruption escaped: '+label)
    for label,off,mask,expected in [('stored_hit_position',76,1,False),('active_primary_flag',308,128,False),('residual_primary_flag',311,1,True)]:
        r=copy.deepcopy(raw);p=next(p for p in r['phase_points'] if p['state'] is not None and int(p['state']['geometry']['fighter_hit_capsules'][:8],16));g=p['state']['geometry'];b=bytearray.fromhex(g['fighter_hit_capsules']);b[off]^=mask;g['fighter_hit_capsules']=b.hex()
        require((view(r)==original)==expected and r!=raw,'Phase hit value/raw distinction lost: '+label)
        results.append(dict(case=label,result='raw_difference_preserved_partial_view_equal' if expected else 'partial_view_difference_preserved'))
    r=copy.deepcopy(raw)
    for p in r['phase_points']:
        if p['state'] is None:continue
        s=p['state'];mapping={n['pointer']:format(int(n['pointer'],16)+0x100000,'08x') for n in s['joint_data']}
        for n in s['joint_data']:n['pointer']=mapping[n['pointer']]
        b=bytearray.fromhex(s['geometry']['fighter_hit_capsules'])
        for off in range(0,1248,312):
            if int.from_bytes(b[off:off+4],'big'):b[off+72:off+76]=bytes.fromhex(mapping[b[off+72:off+76].hex()])
        s['geometry']['fighter_hit_capsules']=b.hex()
    require(view(r)==original and r!=raw,'Synthetic active-joint relocation changed hit values')
    results.append(dict(case='active_joint_reference_relocation',result='partial_view_equal_raw_difference_preserved',scope='Named active hitbox and primary-joint references only; not whole-guest relocation.'))
    return results
