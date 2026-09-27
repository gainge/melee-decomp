"""Explicit partial value view of phase states; full raw records stay authoritative."""
from audit_gdb_inputs import require


def cut(h,off,n):return h[2*off:2*(off+n)]
def integer(h,off,n=4,signed=False):return int.from_bytes(bytes.fromhex(cut(h,off,n)),'big',signed=signed)

def joint(n,identity):
    d=n['data'];require(len(d)==272,'Joint record size')
    return dict(id=identity,flags=cut(d,20,4),stored_rotation_words=cut(d,28,16),scale=cut(d,44,12),translation=cut(d,56,12),stored_matrix=cut(d,68,48))


def collision_bindings(s):
    # Pinned lb/types.h: HurtCapsule=0x44, FighterHurtCapsule=0x4c.
    # Pinned lb/forward.h: ECBSource_None=0, JObj=1, Fixed=2.
    joints={n['pointer']:f'player/0/entity/0/part/{n["part_index"]}' for n in s['joint_data']}
    require(len(joints)==46,'Ambiguous phase primary joints')
    def bind(pointer):
        require(pointer in joints,'Unknown phase collision joint')
        return joints[pointer]
    h=s['fighter_ranges']['hurt'];count=integer(h,2,1)
    require(count<=15 and len(h)==2288,'Phase hurt count/range differs')
    hurt=[]
    for i in range(count):
        d=cut(h,4+76*i,76)
        hurt.append(dict(id=f'player/0/entity/0/hurt/{i}',state=integer(d,0),a_offset=cut(d,4,12),b_offset=cut(d,16,12),scale=cut(d,28,4),bone=bind(cut(d,32,4)),flags=cut(d,36,1),stored_a_position=cut(d,40,12),stored_b_position=cut(d,52,12),bone_index=integer(d,64,signed=True),height=integer(d,68),grabbable=integer(d,72)))
    c=s['fighter_ranges']['collision']
    require(cut(c,0,4)==s['gameplay']['gobj_pointer'],'Phase collision owner differs')
    require(integer(c,260)==1,'Unqualified phase ECB source kind')
    ecb=dict(kind=1,owner='player/0/entity/0',root_joint=bind(cut(c,264,4)),joints=[bind(cut(c,off,4)) for off in range(268,292,4)],parameters=cut(c,292,12))
    return dict(declared_hurt_count=count,hurt_capsules=hurt,ecb_source=ecb)


def state_view(s):
    r=s['fighter_ranges'];core=r['core'];coll=r['collision'];damage=r['damage_jumps']
    slots={n['pointer']:n['slot'] for n in s['stage_joints']}
    require(len(slots)==len(s['stage_joints']),'Ambiguous phase stage joint')
    items=[]
    for item in s['geometry']['items']:
        h=item['item_header'];kind=integer(h,16);serial=integer(h,28)
        row=dict(id=f'item/kind/{kind}/creation_serial/{serial}',kind=kind,creation_serial=serial,
                 state=integer(h,36),animation=integer(h,40),facing=cut(h,44,4),scale=cut(h,56,4),velocity=cut(h,64,12),position=cut(h,76,12))
        if kind==209:
            require(item['target_joint'] in slots,'Unknown phase target joint')
            row['target_slot']=slots[item['target_joint']]
        items.append(row)
    require(len({i['id'] for i in items})==len(items),'Ambiguous phase item identities')
    # SurfaceData has numeric index/flags/normal; the ECBSource union is deliberately excluded.
    surfaces={name:dict(index=integer(coll,off,signed=True),flags=cut(coll,off+4,4),normal=cut(coll,off+8,12)) for name,off in [('floor',332),('left_wall',352),('right_wall',372),('ceiling',392)]}
    fighter=dict(id='player/0/entity/0',kind=integer(core,4),action=integer(core,16),facing=cut(core,44,4),position=cut(core,176,12),self_velocity=cut(core,128,12),ground_air=integer(core,224),input=s['gameplay']['control']['input'],input_timers=cut(r['input_timers'],88,28),
                 animation_values=cut(r['animation'],0,24),damage_percent=cut(damage,8,4),hitlag_frames=cut(damage,308,4),jumps_used=integer(damage,320,1),
                 collision_positions=cut(coll,4,48),ecbs={name:cut(coll,off,32) for name,off in [('x64',100),('desired',132),('current',164),('previous',196),('xE4',228)]},environment_flags=cut(coll,304,12),contact=cut(coll,320,12),surfaces=surfaces,ecb_lock=cut(coll,412,4))
    fighter.update(collision_bindings(s))
    return dict(fighter=fighter,items=sorted(items,key=lambda i:i['id']),fighter_joints=[joint(n,f'player/0/entity/0/part/{n["part_index"]}') for n in s['joint_data']],stage_joints=[joint(n,f'stage/56/slot/{n["slot"]}/joint') for n in s['stage_joints']])


def view(raw):
    return [dict(tick=p['tick'],phase=p['kind'],priority=p.get('priority',-1),counters=p['counters'],rng=p['rng'],route=p['route'],stage_flags=p['stage_flags'],stock_stats=p['stock_stats'],match=p['state']['gameplay']['match'],targets=p['state']['gameplay']['targets'],state=state_view(p['state'])) for p in raw['phase_points'] if p['state'] is not None]

LIMITS=['This is an explicit partial value view, not a whole-record pointer neutralization or snapshot.',
        'Full raw repeats retain every excluded pointer, padding byte and inactive field. Input/collision blocks, hit/hurt capsules, callbacks and scheduler graphs remain in raw state; only named numeric/value ranges enter this view.',
        'Stored joint matrices may be dirty/stale. No guest matrix setup or evaluation is called, and stored agreement does not prove fresh world geometry or native animation reproduction.',
        'Only the observed JObj ECBSource variant and fighter hurt capsules within the declared count are bound to primary joints. None/Fixed variants, unused hurt entries, hitbox/victim references in these phase records, full item damage/collision and arbitrary stage graphs require further binding. RNG state is retained without draw-order qualification.']
