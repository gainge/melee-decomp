"""Partial movement values and action-scoped jump evidence; never a full snapshot."""
from audit_gdb_inputs import require
from gameplay_phase_view_v1 import cut, integer, joint

ATTRIBUTES = dict(walk_accel_mul=0,walk_accel_base=4,walk_max_vel=8,
    slow_walk_max=12,mid_walk_point=16,fast_walk_min=20,ground_friction=24,
    dash_initial_velocity=28,dash_accel_mul=32,dash_accel_base=36,dash_max_velocity=40,
    run_animation_scaling=44,max_run_brake_frames=48,ground_max_horizontal_velocity=52,
    jump_startup_time=56,jump_h_initial_velocity=60,jump_v_initial_velocity=64,
    ground_to_air_jump_momentum_multiplier=68,jump_h_max_velocity=72,
    hop_v_initial_velocity=76,air_jump_v_multiplier=80,air_jump_h_multiplier=84,
    max_jumps=88,gravity=92,terminal_velocity=96,air_drift_stick_mul=100,
    aerial_drift_base=104,air_drift_max=108,aerial_friction=112,
    fast_fall_velocity=116,air_max_horizontal_velocity=120)


def action_variables(action,data):
    if action==24:
        flag=integer(data,0)
        require(flag in (0,1),'Invalid KneeBend short-hop flag')
        return dict(kind='kneebend',is_short_hop=flag,jump_input=integer(data,4))
    if action in (25,26):
        flag=integer(data,0);advanced=integer(data,4)
        require(flag in (0,1) and advanced in (0,1),'Invalid Jump flag')
        return dict(kind='jump',is_short_hop=flag,first_physics_processed=advanced,
                    jump_multiplier=cut(data,8,4))
    return dict(kind='other_action_storage_raw_only')


def state(p,row):
    r=p['fighter_ranges'];core=r['core'];coll=r['collision'];damage=r['damage_jumps']
    action=integer(core,16);kind=integer(coll,260)
    require(kind==1,'Movement value view only qualifies JObj ECB source')
    require(len(p['ecb_joints'])==7,'Movement value ECB reference coverage')
    for i,n in enumerate(p['ecb_joints']):
        require(n['source_index']==i and n['pointer']==cut(coll,264+4*i,4) and
                n['pointer']==cut(p['parts']['records'],16*n['part_index'],4),'Movement value ECB binding')
    refs=[f'player/0/entity/0/part/{n["part_index"]}' for n in p['ecb_joints']]
    surfaces={name:dict(index=integer(coll,off,signed=True),flags=cut(coll,off+4,4),normal=cut(coll,off+8,12))
              for name,off in [('floor',332),('left_wall',352),('right_wall',372),('ceiling',392)]}
    fighter=dict(id='player/0/entity/0',action=action,animation_id=integer(core,20),
        facing=cut(core,44,4),scale=cut(core,52,12),self_acceleration=cut(core,116,12),
        self_velocity=cut(core,128,12),knockback_velocity=cut(core,140,12),
        shield_knockback_velocity=cut(core,152,12),position=cut(core,176,12),
        previous_position=cut(core,188,12),position_delta=cut(core,200,12),
        ground_air=integer(core,224),ground_acceleration=cut(core,228,8),ground_velocity=cut(core,236,4),
        ground_knockback=cut(core,240,8),player_nudge_velocity=cut(core,248,8),
        input=row['gameplay']['control']['input'],input_timers=cut(r['input_timers'],88,28),
        animation_values=cut(r['animation'],0,24),damage_percent=cut(damage,8,4),
        hitlag_frames=cut(damage,308,4),jumps_used=integer(damage,320,1),
        attributes={name:cut(r['attributes'],off,4) for name,off in ATTRIBUTES.items()},
        action_variables=action_variables(action,r['motion_variables']))
    collision=dict(owner='player/0/entity/0',positions=cut(coll,4,48),flags=cut(coll,52,2),
        facing=integer(coll,54,2,signed=True),floor_skip=integer(coll,60,signed=True),
        ledges=[integer(coll,off,signed=True) for off in (64,68)],
        joint_skip=integer(coll,72,signed=True),joint_only=integer(coll,76,signed=True),
        ledge_snap_values=cut(coll,84,12),lstick_x=cut(coll,96,4),
        ecbs={name:cut(coll,off,32) for name,off in [('x64',100),('desired',132),('current',164),('previous',196),('xE4',228)]},
        source=dict(kind=kind,root=refs[0],joints=refs[1:],parameters=cut(coll,292,12)),
        environment_flags=cut(coll,304,12),contact=cut(coll,320,12),surfaces=surfaces,ecb_lock=cut(coll,412,4))
    return dict(tick=p['tick'],counters=row['finish'],rng=row['rng'],targets=row['gameplay']['targets'],
        fighter=fighter,collision=collision,
        ecb_joints=[joint(n,identity) for n,identity in zip(p['ecb_joints'],refs)],
        stage_joints=[joint(n,f'stage/56/slot/{n["slot"]}/joint') for n in p['stage_joints']])


def jump_evidence(values):
    result=[]
    for before,after in zip(values,values[1:]):
        a=before['fighter'];b=after['fighter']
        if a['action']!=24 or b['action'] not in (25,26):continue
        old=a['action_variables'];new=b['action_variables']
        require(old['is_short_hop']==new['is_short_hop'],'Jump short-hop flag changed at entry')
        require(new['jump_multiplier']=='3f800000' and new['first_physics_processed']==1,'Unqualified jump multiplier/physics phase')
        attr='hop_v_initial_velocity' if new['is_short_hop'] else 'jump_v_initial_velocity'
        require(b['self_velocity'][8:16]==b['attributes'][attr],'Jump entry velocity differs from selected live attribute')
        require(after['tick']==before['tick']+1 and b['ground_air']==1,'Jump boundary/air state')
        result.append(dict(tick=after['tick'],last_kneebend_tick=before['tick'],
            classification='short_hop' if new['is_short_hop'] else 'full_jump',
            is_short_hop=new['is_short_hop'],jump_input=old['jump_input'],
            last_kneebend_held_buttons=cut(a['input'],60,4),
            entry_vertical_velocity=b['self_velocity'][8:16],live_attribute=attr,
            attribute_value=b['attributes'][attr],jump_multiplier=new['jump_multiplier']))
    require([r['tick'] for r in result]==[188,270,399],'Ground-jump fixture coverage differs')
    require([r['classification'] for r in result]==['full_jump','full_jump','short_hop'],'Ground-jump height classes differ')
    return result


def view(raw):
    require(len(raw['movement_points'])==len(raw['samples'])==446,'Movement view tick coverage')
    values=[state(p,row) for p,row in zip(raw['movement_points'],raw['samples'])]
    return dict(states=values,jumps=jump_evidence(values),limits=LIMITS)


LIMITS=[
    'This is the unchanged route companion, not the complete movement matrix. Walking, Run/RunBrake and platform Pass need separate fixtures.',
    'Full raw range/part/joint payloads remain authoritative. Omitted core, attribute, flag and action-union bytes remain raw-only; this is not a complete snapshot.',
    'The union at fp+2340 is decoded only in KneeBend and ground JumpF/JumpB. Other actions cannot inherit those field meanings.',
    'The first crouch ends in an aerial special at the completed boundary; this view does not invent a Jump snapshot for that transition.',
    'Only the observed JObj ECBSource variant is qualified. Stored matrices, ECB history and collision positions can be stale; no guest geometry evaluation is invoked.',
    'Stage slots 199..219 identify captured stored joints, not every stage node or a surface-index-to-platform topology proof.',
    'Matching source-selected jump-entry velocity is bounded reference evidence; no native movement integrator or full jump trajectory is reproduced.',
    'RNG seeds lack complete draw ordering; broader observer/reset and input gates remain open. R21 remains in progress.'
]
