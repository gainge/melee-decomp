/* Read-only observations use original creation serials, never host addresses.
 * The event is copied at original damage-log insertion before either object
 * can retire. It cannot alter collision, lifetime, scheduling or shared RNG. */
typedef struct {
    int source_serial,target_serial,target_slot,hit_index,hurt_index,pending;
    float damage;
    bool owner_player0;
    Vec3 position,previous_position,hurt_coll_position;
    float collision_distance;
} NativeProjectileCollision;
static NativeProjectileCollision collisions[8];
static unsigned collision_count;
static NativeProjectileCollision fighter_collisions[8];
static unsigned fighter_collision_count;

/* The retained later capture observes the actual Mato damage callback, but
 * contains no corresponding fighter capsule. Copy only initialized target
 * fields while Item/GObj storage is live, before the original count update. */
typedef struct {
    int state;
    float scale;
    bool skip_update_pos, root_alias;
    Vec3 a_offset, b_offset, a_position, b_position;
} NativeTargetHurt;
typedef struct {
    int creation_serial, kind, motion, target_slot, damage_total, damage_pending;
    unsigned remaining_before, remaining_after, hurt_count;
    float facing, scale;
    Vec3 position, self_velocity;
    NativeTargetHurt hurt[2];
} NativeTargetCallback;
static NativeTargetCallback target_callbacks[8];
/* Bit i: the target at stage joint 199+i broke; the order, one hex digit of
 * i+1 per break, oldest first (route-server state). */
unsigned native_broken_targets;
unsigned long long native_break_order;
static unsigned target_callback_count;

bool native_original_it_802D85F4(Item_GObj*);
bool it_802D85F4(Item_GObj* g)
{
    if (!native_integrated_course) return native_original_it_802D85F4(g);
    Item* ip = g ? g->user_data : NULL;
    if (!ip || ip->kind != It_Kind_Mato || ip->xAC8_hurtboxNum > 2 ||
        target_callback_count == ARRAY_SIZE(target_callbacks))
        native_fail("unsupported target damage callback observation");
    NativeTargetCallback* c = &target_callbacks[target_callback_count++];
    c->creation_serial = ip->x1C;
    c->kind = ip->kind;
    c->motion = ip->msid;
    c->target_slot = -1;
    for (unsigned i = 199; i < 209; ++i)
        if (ip->xDD4_itemVar.mato.x0 == stage_info.x280[i]) c->target_slot = i;
    if (c->target_slot < 0) native_fail("target callback stage identity missing");
    c->damage_total = ip->xC9C;
    c->damage_pending = ip->xCA0;
    c->remaining_before = stage_info.x6D4;
    c->facing = ip->facing_dir;
    c->scale = ip->scl;
    c->position = ip->pos;
    c->self_velocity = ip->x40_vel;
    c->hurt_count = ip->xAC8_hurtboxNum;
    for (unsigned i = 0; i < c->hurt_count; ++i) {
        HurtCapsule* h = &ip->xACC_itemHurtbox[i];
        NativeTargetHurt* o = &c->hurt[i];
        o->state = h->state;
        o->scale = h->scale;
        o->skip_update_pos = h->skip_update_pos;
        o->root_alias = h->bone == g->hsd_obj;
        o->a_offset = h->a_offset;
        o->b_offset = h->b_offset;
        if (o->skip_update_pos) {
            o->a_position = h->a_pos;
            o->b_position = h->b_pos;
        }
    }
    bool result = native_original_it_802D85F4(g);
    c->remaining_after = stage_info.x6D4;
    if (c->remaining_after < c->remaining_before) {
        native_broken_targets |= 1u << (c->target_slot - 199);
        native_break_order = native_break_order << 4 | (unsigned) (c->target_slot - 199 + 1);
    }
    return result;
}

/* A primary capsule remembers its Item victim after original Item/GObj
 * destruction. Bind identities while their storage is live and compare the
 * address later without dereferencing it. Earlier modes create ten targets and
 * one projectile. Route399 also creates a second projectile and may reuse an
 * address; append its original creation generation without erasing old binds. */
static struct {
    const void* pointer;
    int serial;
} observed_items[1024];
static unsigned observed_item_count;
/* Victim entries hold raw pointers, and HSD_ObjAlloc's free list hands a freed
 * Item's storage to the next one, so an entry can outlive its victim and then
 * match a new generation, as it does in the original. Each hit binds its owner's
 * entries for that victim (a hitbox group shares its victims) to the generation
 * it hit (native_projectile_collision_record, before the original records the
 * victim), so the observation keeps naming the generation the original hit. */
static struct {
    const void* owner;
    const void* victim;
    int serial;
} victim_bindings[1024];
static unsigned victim_binding_count;
static void bind_victim(const void* owner, const Item* victim)
{
    for (unsigned i = 0; i < victim_binding_count; ++i)
        if (victim_bindings[i].owner == owner && victim_bindings[i].victim == victim) {
            victim_bindings[i].serial = victim->x1C;
            return;
        }
    if (victim_binding_count == ARRAY_SIZE(victim_bindings))
        native_fail("Item victim binding observation overflow");
    victim_bindings[victim_binding_count].owner = owner;
    victim_bindings[victim_binding_count].victim = victim;
    victim_bindings[victim_binding_count++].serial = victim->x1C;
}
static const int* bound_victim_serial(const void* owner, const void* victim)
{
    for (unsigned i = 0; i < victim_binding_count; ++i)
        if (victim_bindings[i].owner == owner && victim_bindings[i].victim == victim)
            return &victim_bindings[i].serial;
    return NULL;
}
static void remember_item(const Item* ip)
{
    bool reused = false;
    for (unsigned i = 0; i < observed_item_count; ++i) {
        if (observed_items[i].pointer == ip) {
            if (observed_items[i].serial == ip->x1C) return;
            if (!native_integrated_course)
                native_fail("observed Item pointer reused beyond bounded route");
            if (observed_items[i].serial >= ip->x1C)
                native_fail("nonmonotonic observed Item creation generation");
            reused = true;
        }
    }
    if (reused) {
        bool live = false;
        for (HSD_GObj* g = HSD_GObjPLinkHead[HSD_GOBJ_PLINK_ITEM]; g; g = g->next)
            if (g->user_data == ip) live = true;
        if (!live) native_fail("rebound Item observation is not live");
        HSD_GObj* g = Player_GetEntity(0);
        Fighter* fp = g ? GET_FIGHTER(g) : NULL;
        if (!fp) native_fail("Item rebind observation has no primary fighter");
        /* Raw victim pointers carry no creation generation. Do not silently
         * reinterpret a still-active primary victim when its address returns
         * unless its hit bound the generation. */
        for (unsigned i = 0; i < 4; ++i) {
            HitCapsule* h = &fp->x914[i];
            if (h->state == HitCapsule_Disabled) continue;
            for (unsigned j = 0; j < 12; ++j)
                if ((h->victims_1[j].victim == ip || h->victims_2[j].victim == ip) &&
                    !bound_victim_serial(fp, ip))
                    native_fail("ambiguous active primary Item victim generation");
        }
    }
    /* The retained399 route creates13 generations. Original447 Thunder adds
     * exactly four linked segments. Earlier modes retain their16-entry cap;
     * course and DTM runs observe every item a full recording creates. */
    unsigned limit = native_caps.item_observation_limit;
    if (observed_item_count == limit)
        native_fail("bounded Item identity observation overflow");
    observed_items[observed_item_count].pointer = ip;
    observed_items[observed_item_count++].serial = ip->x1C;
}
void native_projectile_collision_record(int kind,void* source,
                                        HitCapsule* hit,Item* target,
                                        HurtCapsule* hurt)
{
    if(!native_integrated_course || (kind!=2 && kind!=1))return;
    if(kind==1 && !native_integrated_course)return;
    /* Targets, common items (definitions.COMMON_ITEMS) and stage-object items
     * (definitions.STAGE_ITEMS) take damage; only targets have a semantic slot. */
    if(!source||!target||(target->kind!=It_Kind_Mato&&!native_common_item(target->kind)&&
                          !native_stage_item(target->kind)&&!native_article_for_item(target->kind)))
        native_fail("unsupported target item damage observation");
    /* Articles observed by state only have no captured hit/contact payload.
     * The original Mato callback independently observes identity and count
     * changes, and the original Item-item damage path supports them. Do not
     * read their capsule geometry merely to produce diagnostics. */
    const NativeArticle* article=kind==2?native_article_for_item(((Item*)source)->kind):NULL;
    if(article&&article->observe!=NATIVE_OBSERVE_FULL&&article->observe!=NATIVE_OBSERVE_NONE)return;
    int hit_index=-1,hurt_index=-1,slot=-1;
    for(unsigned i=0;i<target->xAC8_hurtboxNum;++i)if(hurt==&target->xACC_itemHurtbox[i])hurt_index=i;
    for(unsigned i=199;i<209;++i)if(target->xDD4_itemVar.mato.x0==stage_info.x280[i])slot=i;
    if(native_integrated_course){remember_item(target);bind_victim(source,target);}
    if(kind==1){
        Fighter* fp=source;
        if(fp->gobj!=Player_GetEntity(0)||fp->kind!=native_setup.fighter)
            native_fail("unsupported primary fighter damage observation");
        for(unsigned i=0;i<4;++i)if(hit==&fp->x914[i])hit_index=i;
        if(hit_index<0||hurt_index<0||(slot<0&&target->kind==It_Kind_Mato))native_fail("native fighter collision observation identity missing");
        if(fighter_collision_count==ARRAY_SIZE(fighter_collisions))native_fail("native fighter collision observation overflow");
        fighter_collisions[fighter_collision_count++]=(NativeProjectileCollision){fp->motion_id,target->x1C,slot,hit_index,hurt_index,target->xCA0,hit->damage,true,hit->x4C,hit->x58,hit->hurt_coll_pos,hit->coll_distance};
    }else{
        Item* ip=source;
        if(!article||article->observe!=NATIVE_OBSERVE_FULL)native_fail("unsupported target item damage observation");
        for(unsigned i=0;i<4;++i)if(hit==&ip->x5D4_hitboxes[i].hit)hit_index=i;
        if(hit_index<0||hurt_index<0||(slot<0&&target->kind==It_Kind_Mato))native_fail("native collision observation identity missing");
        if(collision_count==ARRAY_SIZE(collisions))native_fail("native collision observation overflow");
        collisions[collision_count++]=(NativeProjectileCollision){ip->x1C,target->x1C,slot,hit_index,hurt_index,target->xCA0,hit->damage,ip->owner==Player_GetEntity(0),hit->x4C,hit->x58,hit->hurt_coll_pos,hit->coll_distance};
    }
}
void native_original_it_8026F9AC(s32,void*,HitCapsule*,Item*,HurtCapsule*);
void it_8026F9AC(s32 kind,void* source,HitCapsule* hit,Item* target,HurtCapsule* hurt)
{
    native_projectile_collision_record(kind,source,hit,target,hurt);
    native_original_it_8026F9AC(kind,source,hit,target,hurt);
}
static void emit_vec(const Vec3* value)
{printf("[%.9g,%.9g,%.9g]",value->x,value->y,value->z);}
static int live_item_serial(const void* pointer)
{
    for(HSD_GObj* g=HSD_GObjPLinkHead[HSD_GOBJ_PLINK_ITEM];g;g=g->next)
        if(g->user_data==pointer){
            Item* ip=g->user_data;
            if(native_integrated_course)remember_item(ip);
            return ip->x1C;
        }
    if(native_integrated_course){
        /* Route399 prefers the most recently observed live generation after
         * retirement. This later attribution is a native diagnostic, with no
         * retained guest Item/victim inventory beyond tick180. */
        if(native_integrated_course){
            for(unsigned i=observed_item_count;i-- > 0;)
                if(observed_items[i].pointer==pointer)return observed_items[i].serial;
        }
        for(unsigned i=0;i<observed_item_count;++i)
            if(observed_items[i].pointer==pointer)return observed_items[i].serial;
        native_fail("unbound retired Item victim identity");
    }
    return -1;
}
/* emit_victims' identity check alone. */
static void check_victims(const void* owner,const HitVictim* victims)
{
    uintptr_t any=0;
    for(unsigned i=0;i<12;++i)any|=(uintptr_t)victims[i].victim;
    if(!any)return;
    const HSD_GObj* primary=Player_GetEntity(0);
    for(unsigned i=0;i<12;++i){
        const void* victim=victims[i].victim;
        if(victim&&!(primary&&victim==primary->user_data)&&!bound_victim_serial(owner,victim))live_item_serial(victim);
    }
}
static void emit_victims(const void* owner,const HitVictim* victims)
{
    /* Item hitboxes also record the primary fighter (course items hit it). */
    HSD_GObj* primary=Player_GetEntity(0);
    printf("[");
    for(unsigned i=0;i<12;++i){printf("%s",i?",":"");if(!victims[i].victim)printf("null");
        else if(primary&&victims[i].victim==primary->user_data)printf("{\"fighter\":0,\"timer\":%u}",victims[i].x4);
        else{const int* bound=bound_victim_serial(owner,victims[i].victim);
            printf("{\"creation_serial\":%d,\"timer\":%u}",bound?*bound:live_item_serial(victims[i].victim),victims[i].x4);}}
    printf("]");
}
static u32 primary_hit_flags(const HitCapsule* h)
{
    /* ftAction_8007121C initializes F00FEDE0. The excluded fields remain
     * allocator bytes even in active capsules; do not inspect them. */
    return (u32)h->x40_b0<<31 | (u32)h->x40_b1<<30 |
        (u32)h->x40_b2<<29 | (u32)h->x40_b3<<28 |
        (u32)h->x41_b4<<19 |
        (u32)h->x41_b5<<18 | (u32)h->x41_b6<<17 | (u32)h->x41_b7<<16 |
        (u32)h->x42_b0<<15 | (u32)h->x42_b1<<14 | (u32)h->x42_b2<<13 |
        (u32)h->x42_b4<<11 | (u32)h->x42_b5<<10 | (u32)h->x42_b7<<8 |
        (u32)h->x43_b0<<7 | (u32)h->x43_b1<<6 | (u32)h->x43_b2<<5;
}
static void emit_primary_fighter(void)
{
    HSD_GObj* g=Player_GetEntity(0);
    Fighter* fp=g?GET_FIGHTER(g):NULL;
    if(!fp||fp->kind!=native_setup.fighter||!fp->parts)
        native_fail("primary fighter observation identity missing");
    printf(",\"fighter_state\":{\"facing\":[%.9g,%.9g],\"scale\":",fp->facing_dir,fp->facing_dir1);
    emit_vec(&fp->x34_scale);
    printf(",\"damage_percent\":%.9g,\"hitlag_frames\":%.9g",fp->dmg.x1830_percent,fp->dmg.x195c_hitlag_frames);
    if(native_integrated_course)
        printf(",\"l_cancel_timer\":%u,\"anim_rate\":%.9g",fp->x67F,fp->frame_speed_mul);
    printf("},\"fighter_hitboxes\":[");
    for(unsigned i=0;i<4;++i){
        HitCapsule* h=&fp->x914[i];
        printf("%s{\"index\":%u,\"state\":%d",i?",":"",i,h->state);
        /* Original disabled capsules retain allocator payload. State is the
         * sole initialized value, so do not inspect their other fields. */
        if(h->state==HitCapsule_Disabled){printf("}");continue;}
        int bone=-1;
        /* Articles bind slots past the skeleton (the Grapple Beam's parts[0x8B]). */
        for(unsigned j=0;j<MAX_FT_PARTS;++j)if(fp->parts[j].joint==h->jobj)bone=j;
        /* ftColl_8007B8A8 places a hitbox in world space with no bone
         * (Donkey Kong's Hand Slap); its bone index is reported as -1. */
        if((bone<0&&h->jobj)||h->x44>12||h->x45>12)
            native_fail("invalid active primary hit observation");
        printf(",\"group\":%u,\"damage_unstaled\":%u,\"damage\":%.9g,\"b_offset\":",h->x4,h->unk_count,h->damage);
        emit_vec(&h->b_offset);
        printf(",\"scale\":%.9g,\"kb_angle\":%d,\"kbg\":%u,\"wsk\":%u,\"bkb\":%u,\"element\":%u,\"shield_damage\":%d,\"sfx_severity\":%d,\"sfx_kind\":%d,\"flags\":\"%08x\",\"bone_index\":%d,\"hit_grabbed_victim_only\":%s,\"position\":",h->scale,h->kb_angle,h->x24,h->x28,h->x2C,h->element,h->x34,h->sfx_severity,h->sfx_kind,primary_hit_flags(h),bone,h->x134.hit_grabbed_victim_only?"true":"false");
        emit_vec(&h->x4C);printf(",\"previous_position\":");emit_vec(&h->x58);
        printf(",\"hurt_coll_position\":");emit_vec(&h->hurt_coll_pos);
        printf(",\"collision_distance\":%.9g,\"victim_counts\":[%u,%u],\"victims_1\":",h->coll_distance,h->x44,h->x45);
        emit_victims(fp,h->victims_1);printf(",\"victims_2\":");emit_victims(fp,h->victims_2);printf("}");
    }
    printf("],\"fighter_collisions\":[");
    for(unsigned i=0;i<fighter_collision_count;++i){
        NativeProjectileCollision* c=&fighter_collisions[i];
        printf("%s{\"source_motion_id\":%d,\"target_serial\":%d,\"target_slot\":%d,\"hit_index\":%d,\"hurt_index\":%d,\"damage\":%.9g,\"pending\":%d,\"owner_player0\":%s,\"position\":",i?",":"",c->source_serial,c->target_serial,c->target_slot,c->hit_index,c->hurt_index,c->damage,c->pending,c->owner_player0?"true":"false");
        emit_vec(&c->position);printf(",\"previous_position\":");emit_vec(&c->previous_position);
        printf(",\"hurt_coll_position\":");emit_vec(&c->hurt_coll_position);
        printf(",\"collision_distance\":%.9g}",c->collision_distance);
    }
    printf("]");fighter_collision_count=0;
}
void native_projectile_emit(void)
{
    printf(",\"items\":[");unsigned item_count=0;
    for(HSD_GObj* g=HSD_GObjPLinkHead[HSD_GOBJ_PLINK_ITEM];g;g=g->next){
        Item* ip=g->user_data;
        const NativeArticle* article=ip?native_article_for_item(ip->kind):NULL;
        if(!ip||(ip->kind!=It_Kind_Mato&&!(article&&article->observe!=NATIVE_OBSERVE_NONE)))native_fail("unsupported observed gameplay item");
        int observe=article?article->observe:NATIVE_OBSERVE_FULL;
        if(native_integrated_course)remember_item(ip);
        printf("%s{\"creation_serial\":%d,\"kind\":%d,\"motion\":%d,\"position\":",item_count++?",":"",ip->x1C,ip->kind,ip->msid);emit_vec(&ip->pos);
        if(native_integrated_course)printf(",\"facing\":%.9g,\"scale\":%.9g",ip->facing_dir,ip->scl);
        printf(",\"self_velocity\":");emit_vec(&ip->x40_vel);
        printf(",\"life\":%.9g,\"owner_player0\":%s,\"damage_total\":%d,\"damage_pending\":%d,\"hitboxes\":[",ip->xD44_lifeTimer,ip->owner==Player_GetEntity(0)?"true":"false",ip->xC9C,ip->xCA0);
        for(unsigned i=0;i<4;++i){HitCapsule* h=&ip->x5D4_hitboxes[i].hit;
            /* Some articles create active capsules before all geometry/contact
             * payload is initialized. Their later capsule fields have no
             * retained oracle; observe only original state. */
            if(observe!=NATIVE_OBSERVE_FULL){
                printf("%s{\"index\":%u,\"state\":%d}",i?",":"",i,h->state);
                continue;
            }
            unsigned flags0=(h->x40_b0<<15)|(h->x40_b1<<14)|(h->x40_b2<<13)|(h->x40_b3<<12)|(h->x40_b4<<4)|(h->x41_b4<<3)|(h->x41_b5<<2)|(h->x41_b6<<1)|h->x41_b7;
            unsigned flags2=(h->x42_b0<<7)|(h->x42_b1<<6)|(h->x42_b2<<5)|(h->x42_b3<<4)|(h->x42_b4<<3)|(h->x42_b5<<2)|(h->x42_b6<<1)|h->x42_b7;
            unsigned flags3=(h->x43_b0<<7)|(h->x43_b1<<6)|(h->x43_b2<<5)|(h->x43_b3<<4)|(h->x43_b4<<3)|(h->x43_b5<<2)|(h->x43_b6<<1)|h->x43_b7;
            if(h->x44>12||h->x45>12)native_fail("invalid observed hit victim count");
            printf("%s{\"index\":%u,\"state\":%d,\"damage\":%.9g,\"scale\":%.9g,\"flags\":\"%04x%02x%02x\",\"position\":",i?",":"",i,h->state,h->damage,h->scale,flags0,flags2,flags3);emit_vec(&h->x4C);
            printf(",\"previous_position\":");emit_vec(&h->x58);printf(",\"hurt_coll_position\":");emit_vec(&h->hurt_coll_pos);
            printf(",\"collision_distance\":%.9g,\"victim_counts\":[%u,%u],\"victims_1\":",h->coll_distance,h->x44,h->x45);emit_victims(ip,h->victims_1);printf(",\"victims_2\":");emit_victims(ip,h->victims_2);printf("}");
        }
        printf("],\"hurtboxes\":[");
        /* Hurt payloads of state-only articles without hurt observation have
         * no captured initialization oracle. */
        for(unsigned i=0;i<ip->xAC8_hurtboxNum && observe!=NATIVE_OBSERVE_STATES_NO_HURT;++i){HurtCapsule* h=&ip->xACC_itemHurtbox[i];
            printf("%s{\"index\":%u,\"state\":%d,\"scale\":%.9g,\"bone_index\":%d,\"root_alias\":%s,\"skip_update_pos\":%s,\"a_offset\":",i?",":"",i,h->state,h->scale,h->bone_idx,h->bone==g->hsd_obj?"true":"false",h->skip_update_pos?"true":"false");emit_vec(&h->a_offset);printf(",\"b_offset\":");emit_vec(&h->b_offset);printf(",\"a_position\":");emit_vec(&h->a_pos);printf(",\"b_position\":");emit_vec(&h->b_pos);printf("}");
        }printf("]}");
    }
    printf("],\"collisions\":[");
    for(unsigned i=0;i<collision_count;++i){NativeProjectileCollision* c=&collisions[i];printf("%s{\"projectile_serial\":%d,\"target_serial\":%d,\"target_slot\":%d,\"hit_index\":%d,\"hurt_index\":%d,\"damage\":%.9g,\"pending\":%d,\"owner_player0\":%s,\"position\":",i?",":"",c->source_serial,c->target_serial,c->target_slot,c->hit_index,c->hurt_index,c->damage,c->pending,c->owner_player0?"true":"false");emit_vec(&c->position);printf(",\"previous_position\":");emit_vec(&c->previous_position);printf(",\"hurt_coll_position\":");emit_vec(&c->hurt_coll_position);printf(",\"collision_distance\":%.9g}",c->collision_distance);}
    printf("]");collision_count=0;
    if(native_integrated_course)emit_primary_fighter();
    if(native_integrated_course){
        printf(",\"target_damage_callbacks\":[");
        for(unsigned i=0;i<target_callback_count;++i){
            NativeTargetCallback* c=&target_callbacks[i];
            printf("%s{\"target_slot\":%d,\"remaining_before\":%u,\"remaining_after\":%u,\"damage_total\":%d,\"damage_pending\":%d,\"item\":{\"creation_serial\":%d,\"kind\":%d,\"motion\":%d,\"facing\":%.9g,\"scale\":%.9g,\"position\":",i?",":"",c->target_slot,c->remaining_before,c->remaining_after,c->damage_total,c->damage_pending,c->creation_serial,c->kind,c->motion,c->facing,c->scale);
            emit_vec(&c->position);printf(",\"self_velocity\":");emit_vec(&c->self_velocity);
            printf(",\"hurtboxes\":[");
            for(unsigned j=0;j<c->hurt_count;++j){
                NativeTargetHurt* h=&c->hurt[j];
                printf("%s{\"index\":%u,\"state\":%d,\"scale\":%.9g,\"root_alias\":%s,\"skip_update_pos\":%s,\"a_offset\":",j?",":"",j,h->state,h->scale,h->root_alias?"true":"false",h->skip_update_pos?"true":"false");
                emit_vec(&h->a_offset);printf(",\"b_offset\":");emit_vec(&h->b_offset);
                if(h->skip_update_pos){printf(",\"a_position\":");emit_vec(&h->a_position);printf(",\"b_position\":");emit_vec(&h->b_position);}
                printf("}");
            }
            printf("]}}");
        }
        printf("]");target_callback_count=0;
    }
}
/* A quiet tick's observation: native_projectile_emit without its text. What it keeps is every check
 * that can stop a run, in the same order, the item generations later observations are bound by, and
 * the emptying of the tick's collision and callback records. A check added to an emitter above
 * belongs here too. */
void native_projectile_check(void)
{
    for(HSD_GObj* g=HSD_GObjPLinkHead[HSD_GOBJ_PLINK_ITEM];g;g=g->next){
        Item* ip=g->user_data;
        const NativeArticle* article=ip?native_article_for_item(ip->kind):NULL;
        if(!ip||(ip->kind!=It_Kind_Mato&&!(article&&article->observe!=NATIVE_OBSERVE_NONE)))native_fail("unsupported observed gameplay item");
        if(native_integrated_course)remember_item(ip);
        if(article&&article->observe!=NATIVE_OBSERVE_FULL)continue;
        for(unsigned i=0;i<4;++i){const HitCapsule* h=&ip->x5D4_hitboxes[i].hit;
            if(h->x44>12||h->x45>12)native_fail("invalid observed hit victim count");
            check_victims(ip,h->victims_1);check_victims(ip,h->victims_2);
        }
    }
    collision_count=0;
    if(!native_integrated_course)return;
    HSD_GObj* g=Player_GetEntity(0);
    const Fighter* fp=g?GET_FIGHTER(g):NULL;
    if(!fp||fp->kind!=native_setup.fighter||!fp->parts)
        native_fail("primary fighter observation identity missing");
    for(unsigned i=0;i<4;++i){
        const HitCapsule* h=&fp->x914[i];
        if(h->state==HitCapsule_Disabled)continue;
        bool bound=!h->jobj;
        for(unsigned j=0;j<MAX_FT_PARTS&&!bound;++j)bound=fp->parts[j].joint==h->jobj;
        if(!bound||h->x44>12||h->x45>12)native_fail("invalid active primary hit observation");
        check_victims(fp,h->victims_1);check_victims(fp,h->victims_2);
    }
    fighter_collision_count=0;target_callback_count=0;
}
