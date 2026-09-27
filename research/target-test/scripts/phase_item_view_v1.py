"""Explicit target item values and references; full Item bytes remain authoritative."""
from audit_gdb_inputs import require
from audit_item_lifetimes_v1 import lifetime_ledger
from gameplay_phase_view_v1 import cut, integer, joint

OWNER_FIELDS = {'owner':0x518, 'reflect_gobj':0xc64, 'absorb_gobj':0xc90,
                'xCEC_fighterGObj':0xcec, 'xCF0_itemGObj':0xcf0, 'xCF4_fighterGObjUnk':0xcf4,
                'toucher':0xcf8, 'xCFC':0xcfc, 'grab_victim':0xd00, 'atk_victim':0xd04}


def object_bindings(phase, ledger, events):
    s = phase['state']; result = {s['gameplay']['gobj_pointer']:dict(id='player/0/entity/0', lifetime='live')}
    for item in s['geometry']['items']:
        h = item['item_header']; identity = f'item/kind/{integer(h,16)}/creation_serial/{integer(h,28)}'
        require(item['gobj_pointer'] not in result, 'Ambiguous phase item owner')
        result[item['gobj_pointer']] = dict(id=identity, lifetime='live')
    if 154 < phase['tick'] <= 180:
        for item in ledger['identities']:
            freed = item['gobj_freed']
            if freed is not None and events[freed]['event_range'][1] <= phase['event_range'][0]:
                require(item['gobj_pointer'] not in result, 'Retired owner address reused in no-allocation phase')
                result[item['gobj_pointer']] = dict(id=f'item/kind/{item["kind"]}/creation_serial/{item["serial"]}', lifetime='retired')
    return result


def target(item, original, phase, objects):
    d = item['data']; require(len(d) == 8088 and integer(d,16) == 209, 'Unqualified full item kind/size')
    identity = f'item/kind/209/creation_serial/{integer(d,28)}'
    def owner(pointer):
        if pointer == '00000000': return None
        require(pointer in objects, 'Unknown phase item GObj reference: '+pointer)
        return objects[pointer]
    root_id = identity+'/root_joint'
    alternate_enabled=bool(integer(d,0xdc8,1)&0x80)
    alternate=dict(enabled=alternate_enabled,reference=owner(cut(d,0x51c,4)) if alternate_enabled else None,qualification='enabled_reference' if alternate_enabled else 'disabled_storage_raw_only')
    def bone(pointer):
        require(pointer == item['root_pointer'], 'Unknown target item joint')
        return root_id
    c = cut(d,0x378,416); kind = integer(c,260)
    ecb = dict(kind=kind, parameters=cut(c,292,12))
    if kind == 1: ecb.update(root=bone(cut(c,264,4)), joints=[bone(cut(c,o,4)) for o in range(268,292,4)])
    elif kind == 2: ecb['fixed_values'] = cut(c,264,20)
    else: require(kind == 0, 'Unknown item ECB variant')
    count = integer(d,0xac8,1); require(count <= 2, 'Invalid item hurt count')
    hurt = []
    for i in range(count):
        h = cut(d,0xacc+68*i,68)
        hurt.append(dict(id=identity+f'/hurt/{i}', state=integer(h,0), a_offset=cut(h,4,12), b_offset=cut(h,16,12), scale=cut(h,28,4), bone=bone(cut(h,32,4)), flags=cut(h,36,1), stored_a_position=cut(h,40,12), stored_b_position=cut(h,52,12), bone_index=integer(h,64,signed=True)))
    hit_states = [integer(d,0x5d4+0x13c*i) for i in range(4)]
    require(hit_states == [0]*4, 'Active target hitbox requires separate containing-field qualification')
    slots = {n['pointer']:n['slot'] for n in phase['state']['stage_joints']}
    attachment = cut(d,0xdd4,4); require(attachment in slots, 'Unbound target stage attachment')
    require(attachment == original['target_joint'], 'Target attachment overlap differs')
    return dict(id=identity, target_slot=slots[attachment], references={name:owner(cut(d,off,4)) for name,off in OWNER_FIELDS.items()},alternate_owner=alternate,
                ground_air=integer(d,0xc0), animation_frame=cut(d,0x5cc,4), animation_speed=cut(d,0x5d0,4),
                collision=dict(owner=owner(cut(c,0,4)), positions=cut(c,4,48), flags=cut(c,52,2), facing=integer(c,54,2,signed=True), floor_skip=integer(c,60,signed=True), ledge_ids=cut(c,64,8), joint_filters=cut(c,72,8), limits=cut(c,80,20), ecbs=cut(c,100,160), source=ecb, environment=cut(c,304,16), contact=cut(c,320,12), surfaces={name:dict(index=integer(c,off,signed=True), flags=cut(c,off+4,4), normal=cut(c,off+8,12)) for name,off in [('floor',332),('left_wall',352),('right_wall',372),('ceiling',392)]}, ecb_lock=cut(c,412,4)),
                item_ecb_history=cut(d,0xbdc,80), damage=dict(xC34_damageDealt=integer(d,0xc34,signed=True), xC9C=integer(d,0xc9c,signed=True), xCA0=integer(d,0xca0,signed=True), xCA8=integer(d,0xca8,signed=True), xCB0_source_ply=integer(d,0xcb0,signed=True), xCBC_hitlagFrames=cut(d,0xcbc,4), xCC8_knockback=cut(d,0xcc8,4)),
                life_timer=cut(d,0xd44,4), half_life_timer=cut(d,0xd48,4), destroy_type=integer(d,0xd60), attack_id=integer(d,0xd88), attack_instance=integer(d,0xd8c,2), command_variables=cut(d,0xdac,20), flags=cut(d,0xdc8,12), declared_hurt_count=count, hurt_capsules=hurt, hitbox_states=hit_states,
                root_joint=joint(dict(data=item['root_data']), root_id))


def view(raw):
    phases = [p for p in raw['phase_points'] if p['state'] is not None]
    require(len(phases) == len(raw['phase_item_points']), 'Item view coverage differs')
    ledger = lifetime_ledger(raw); out = []
    for phase, item_phase in zip(phases,raw['phase_item_points']):
        require((phase['tick'],phase['kind'],phase.get('priority',-1)) == (item_phase['tick'],item_phase['kind'],item_phase['priority']), 'Item view phase association differs')
        objects = object_bindings(phase,ledger,raw['lifecycle_points'])
        require(len(item_phase['items']) == len(phase['state']['geometry']['items']), 'Item view list coverage differs')
        rows = [target(i,o,phase,objects) for i,o in zip(item_phase['items'],phase['state']['geometry']['items'])]
        out.append(dict(tick=phase['tick'],kind=phase['kind'],priority=phase.get('priority',-1),items=sorted(rows,key=lambda r:r['id'])))
    return out


LIMITS = ['This typed view qualifies target kind209 and its observed disabled hitboxes. Other items/projectiles and active item hitbox owner variants require their own fixture.',
          'Whole4044-byte Items and136-byte root joints are retained and compared raw. Only named values/references enter this view; resource pointers, script cursors, callbacks, inactive capsules and unused kind-variable storage remain raw-only.',
          'Null owner references are retained as null. Nonnull GObj references must resolve to a phase-live fighter/item or an observed retired item in the no-allocation epoch; arbitrary GObj classes and reuse are not inferred.',
          'The x51C alternate owner is interpreted only when xDC8 byte mask80 is enabled, following the original reader/writer branches. Disabled x51C storage remains raw-only even when it resembles a pointer or zero; its initialization is not assumed.',
          'The observed target records use Fixed ECBSource kind2, disabled alternate ownership and zero hitlag. Other ECB variants, enabled alternate ownership and nonzero hitlag behavior are not runtime-qualified by this fixture.',
          'Stored target hurt positions and root matrices are not fresh world-space evaluation. The target stage attachment is distinct from its item-root joint.',
          'Field names such as xC9C preserve pinned-source uncertainty rather than inventing additional damage semantics.']
