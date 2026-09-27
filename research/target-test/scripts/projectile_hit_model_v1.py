"""Causal first-projectile-hit model; whole captured Items remain authoritative."""
import math
import struct
from audit_gdb_inputs import require
from audit_phase_items_v1 import exact
from gameplay_phase_view_v1 import joint as joint_values


def cut(data, offset, size=4):
    require(len(data)>=2*(offset+size),'Truncated projectile field')
    return data[2*offset:2*(offset+size)]


def integer(data, offset, size=4, signed=False):
    return int.from_bytes(bytes.fromhex(cut(data,offset,size)),'big',signed=signed)


def identity(s):
    return f'item/kind/{integer(s["data"],16)}/creation_serial/{integer(s["data"],28)}'


def damage(s):
    d=s['data']
    return dict(dealt=integer(d,0xc34,signed=True),total=integer(d,0xc9c,signed=True),pending=integer(d,0xca0,signed=True),maximum=integer(d,0xca4,signed=True),source_kind=integer(d,0xcb4,signed=True),hitlag=cut(d,0xcbc),knockback=cut(d,0xcc8))


def bind_hit(p, target_slots):
    regs=p['registers'];a=p['attacker'];v=p['victim'];d=a['data'];vd=v['data']
    require(regs['3']=='00000002' and regs['43']=='80270bf4','First-hit fixture has an unexpected damage-log source/caller')
    require(identity(a)=='item/kind/91/creation_serial/10' and identity(v)=='item/kind/209/creation_serial/0','First-hit attacker/victim identity differs')
    require(regs['4']==regs['1b']==a['item_pointer'] and regs['6']==regs['1f']==v['item_pointer'],'Item caller argument copies differ')
    delta=int(regs['5'],16)-int(a['item_pointer'],16)-0x5d4
    require(0<=delta<4*0x13c and delta%0x13c==0,'Hit pointer outside attacker Item hit array')
    index=delta//0x13c;hit=cut(d,0x5d4+delta,312)
    require(integer(hit,0)!=0,'Projectile hit capsule is disabled')
    hurt_delta=int(regs['7'],16)-int(v['item_pointer'],16)-0xacc
    count=integer(vd,0xac8,1)
    require(0<=hurt_delta<68*count and hurt_delta%68==0 and count<=2,'Hurt pointer outside declared victim array')
    hurt_index=hurt_delta//68;require(hurt_index==int(regs['16'],16),'Item caller hurt index differs')
    hurt=cut(vd,0xacc+hurt_delta,68)
    require(cut(hurt,32)==v['root_pointer'],'Target hurt bone does not bind its captured root')
    bone=cut(hit,72);joint=next((j for j in a['hit_joints'] if j['index']==index),None)
    require(joint is not None and joint['pointer']==bone,'Projectile active hit bone not captured')
    attachment=cut(vd,0xdd4);require(target_slots.get(attachment)==199,'Victim does not bind target slot199')
    value=struct.unpack('>f',bytes.fromhex(cut(hit,12)))[0]
    require(math.isfinite(value) and 0<value<2147483648,'Unqualified projectile damage conversion')
    amount=int(value);require(int.from_bytes(bytes.fromhex(regs['17']),'big',signed=True)==amount==damage(a)['dealt'],'Original item damage integer differs')
    owner=cut(d,0x518);require(owner==p['fighter']['gobj_pointer'],'Projectile ordinary owner does not bind Pichu')
    return dict(tick=int(p['counters'][:8],16)+1,invocation=p['invocation'],attacker=identity(a),victim=identity(v),target_slot=199,hit_index=index,hurt_index=hurt_index,
                damage_float_bits=cut(hit,12),damage_integer=amount,
                attacker_owner='player/0/entity/0',hit_state=integer(hit,0),hit_parameters=cut(hit,16,52),
                stored_hit_positions=cut(hit,76,36),stored_collision_distance=cut(hit,112),
                hurt_state=integer(hurt,0),hurt_offsets=cut(hurt,4,28),hurt_flags=cut(hurt,36,1),stored_hurt_positions=cut(hurt,40,24),
                hit_root_alias=bone==a['root_pointer'],hit_joint_values=joint_values(joint,identity(a)+f'/hit/{index}/joint'),
                victim_damage_at_append=damage(v),source_entry_index=int(p['log_count'],16))


def view(raw):
    boundaries=raw['projectile_boundaries'];require([p['tick'] for p in boundaries]==[148,149,150],'Causal boundary coverage')
    seed=boundaries[0];require(len(seed['items'])==11,'First-hit seed must contain ten targets and one jolt')
    slots=next(g['stage_target_slots'] for g in raw['geometry_points'] if g['tick']==148)
    target_slots={slots[8*i:8*i+8]:199+i for i in range(21) if slots[8*i:8*i+8]!='00000000'}
    objects={};by_id={}
    for s in seed['items']:
        ident=identity(s);require(ident not in by_id and s['gobj_pointer'] not in objects,'Ambiguous first-hit seed')
        entry=dict(id=ident,item_pointer=s['item_pointer'],gobj_pointer=s['gobj_pointer'],destroy_requested=None,userdata_freed=None,gobj_freed=None)
        objects[s['gobj_pointer']]=entry;by_id[ident]=entry
    expected={f'item/kind/209/creation_serial/{i}' for i in range(10)}|{'item/kind/91/creation_serial/10'}
    require(set(by_id)==expected,'First-hit seed identities differ')
    require(all(p['next_serial']==seed['next_serial'] for p in boundaries),'Item serial advanced in first-hit fixture')
    def live(s):
        require(s['gobj_pointer'] in objects,'Unobserved Item owner in collision window')
        e=objects[s['gobj_pointer']]
        require(identity(s)==e['id'] and s['item_pointer']==e['item_pointer'] and e['userdata_freed'] is None and e['gobj_freed'] is None,'Collision subject not its observed live Item')
        return e
    timeline=[]
    for kind,key in [('boundary','projectile_boundaries'),('hook','projectile_points'),('lifetime','projectile_lifecycle_points')]:
        timeline.extend((p['event_range'][0],kind,p) for p in raw[key])
    timeline.sort(key=lambda x:x[0]);current=None;wrappers=[];hits=[];lifetime=[];inventory=[];hit_point=None;resolved_hit=None
    for _,group,p in timeline:
        if group=='boundary':
            require(current is None,'Completed boundary inside collision wrapper')
            ids=[live(s)['id'] for s in p['items']]
            require(set(ids)=={e['id'] for e in objects.values() if e['gobj_freed'] is None and e['userdata_freed'] is None},'Boundary/lifetime Item inventory differs')
            inventory.append(dict(tick=p['tick'],items=ids,next_serial=int(p['next_serial'],16)))
        elif group=='lifetime':
            kind=p['kind'];s=p['subject'];gp=s['gobj_pointer']
            require(kind!='item_identity_initialized','New Item birth requires a broader first-hit lifetime model')
            if kind=='gobj_unlinked_free' and (gp not in objects or objects[gp]['gobj_freed'] is not None):
                require(s['gobj'][:6]!='000609','Unobserved or reused Item GObj lifetime')
                lifetime.append(dict(event=p['index'],tick=int(p['counters'][:8],16)+1,kind='other_gobj_free_untyped'));continue
            require(gp in objects,'Unseeded Item lifecycle')
            e=objects[gp]
            if kind!='gobj_unlinked_free':
                require(s['item_pointer']==e['item_pointer'] and f'item/kind/{int(s["item_header"][32:40],16)}/creation_serial/{int(s["item_header"][56:64],16)}'==e['id'],'Lifecycle Item identity changed')
                require(e['userdata_freed'] is None and e['gobj_freed'] is None,'Item lifecycle after free')
            if kind=='item_destroy_requested':
                require(e['destroy_requested'] is None,'Duplicate Item destroy request');e['destroy_requested']=p['index']
            elif kind=='item_userdata_free':
                require(e['destroy_requested'] is not None,'Item free lacks destroy request');e['userdata_freed']=p['index']
            elif kind=='gobj_unlinked_free':
                require(e['userdata_freed'] is not None and e['gobj_freed'] is None,'GObj free before Item free or repeated')
                require(s['gobj'][:6]=='000609' and s['gobj'][14:16]=='ff' and s['gobj'][88:96]=='00000000','GObj userdata not removed before its own free')
                e['gobj_freed']=p['index']
            else:raise ValueError('Unsupported projectile lifetime kind')
            lifetime.append(dict(event=p['index'],tick=int(p['counters'][:8],16)+1,kind=kind,id=e['id']))
        else:
            kind=p['kind'];tick=int(p['counters'][:8],16)+1;require(tick in (149,150),'Hook outside first-hit ticks')
            if kind=='wrapper_entry':
                require(current is None and p['invocation']==len(wrappers),'Wrapper entry/order differs');e=live(p['subject'])
                require(not p['retired'],'Retired wrapper entry')
                current=dict(invocation=p['invocation'],tick=tick,subject=e['id'],entry=damage(p['subject']),reset=None,resolved=None,log_entries=0)
                wrappers.append(current)
            else:
                require(current is not None and p['invocation']==current['invocation'] and tick==current['tick'],'Hook lacks matching wrapper')
                e=by_id[current['subject']]
                if kind=='wrapper_after_reset':
                    require(current['reset'] is None and not p['retired'] and live(p['subject']) is e,'Wrapper reset subject/order')
                    current['reset']=damage(p['subject']);exact(current['entry'],current['reset'],'Reset modified Item damage')
                    require(p['log_count']=='00000000','Log reset missing')
                elif kind=='damage_log':
                    require(current['reset'] is not None,'Append before observed reset');live(p['attacker']);require(live(p['victim']) is e,'Append victim differs from wrapper')
                    h=bind_hit(p,target_slots);require(h['source_entry_index']==current['log_entries'],'Missed damage-log append')
                    current['log_entries']+=1
                    require(current['entry']['pending']==0 and h['victim_damage_at_append']['pending']==h['damage_integer'],'First-hit pending damage accumulation differs')
                    hits.append(h);hit_point=p
                elif kind=='wrapper_after_resolution':
                    require(current['reset'] is not None and int(p['log_count'],16)==current['log_entries'],'Resolution before reset or missing append')
                    retired=e['userdata_freed'] is not None or e['gobj_freed'] is not None
                    require(p['retired']==retired,'Wrapper retired flag lacks lifetime proof')
                    if retired:require(p['subject'] is None,'Read retired wrapper subject')
                    else:
                        require(live(p['subject']) is e,'Resolution subject changed');current['resolved']=damage(p['subject'])
                    if current['log_entries']:
                        require(current['log_entries']==1 and not retired,'Unqualified multiple-hit/retired resolution')
                        require(cut(p['subject']['data'],0xcf0)==hit_point['fighter']['gobj_pointer'] and current['resolved']['source_kind']==91,'Resolved item source does not bind projectile owner/kind')
                        require(current['resolved']['pending']==hits[-1]['damage_integer'],'Resolved target damage differs')
                        resolved_hit=dict(invocation=current['invocation'],source_owner='player/0/entity/0',source_kind=91,damage=current['resolved'])
                    current=None
                else:raise ValueError('Unknown projectile causal hook')
    require(current is None and len(hits)==1 and hits[0]['tick']==150 and resolved_hit is not None,'First projectile-hit coverage incomplete')
    attacker=by_id[hits[0]['attacker']];victim=by_id[hits[0]['victim']]
    for e in (attacker,victim):
        require(all(e[k] is not None for k in ('destroy_requested','userdata_freed','gobj_freed')),'Projectile/target retirement incomplete')
        for k in ('userdata_freed','gobj_freed'):
            p=raw['projectile_lifecycle_points'][e[k]]
            require(p['counters'][:8]=='00000095' and p['event_range'][0]>=hit_point['event_range'][1],'Projectile/target free outside post-hit tick150')
    callbacks=[p for p in raw['damage_points'] if p['counters'][:8]=='00000095']
    require(len(callbacks)==2 and callbacks[0]['label']=='damage_callback_entry' and callbacks[1]['label']=='after_counter_update','First target callback coverage')
    require(callbacks[0]['r3'].lower()==victim['gobj_pointer'] and callbacks[0]['targets']=='000a000a' and callbacks[1]['targets']=='000a0009','Target callback binding/decrement differs')
    require(hit_point['event_range'][1]<=callbacks[0]['event_range'][0]<raw['projectile_lifecycle_points'][victim['userdata_freed']]['event_range'][0],'Target callback/free causal order')
    require(len(inventory[-1]['items'])==9 and hits[0]['attacker'] not in inventory[-1]['items'] and hits[0]['victim'] not in inventory[-1]['items'],'Completed150 retains projectile or target')
    return dict(status='bounded_direct_projectile_hit_causal_view',boundaries=inventory,wrappers=wrappers,hits=hits,resolved_hit=resolved_hit,lifetimes=lifetime,
                subject_lifetimes=[{k:v for k,v in e.items() if k not in ('item_pointer','gobj_pointer')} for e in (attacker,victim)],
                target_callback=dict(tick=150,from_remaining=10,to_remaining=9,id=victim['id']),
                limits=['Seed birth times before completed148 are unknown. This fixture has no observed Item creation; other GObj classes may allocate/free and remain untyped.',
                        'This is a direct reference collision/damage observation, not native collision reproduction or a complete projectile state serializer.',
                        'Raw Items, inactive storage, victim arrays and resource/script state remain retained. Only the named active hit/hurt and causal fields enter this view.',
                        'Stored hit/hurt/joint values may not be freshly evaluated world geometry. Hit-joint/root alias is observed, not a complete joint graph.'])
