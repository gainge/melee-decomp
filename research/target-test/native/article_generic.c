/* Fighter articles converted from the original Article structs (it/types.h).
 *
 * The archive holds relocated big-endian 32-bit records; this builds the
 * typed 64-bit host records the original item runtime reads. Every pointer is
 * bounds-checked and every reached record is decoded generically: common
 * attributes, hurt bones, per-state animation joints and item scripts, and
 * the model's joint tree with its bind matrices. DObj, material and shape
 * animation descriptors are display output and are dropped. Fields no
 * supported article has exercised (dynamics, joint particles/splines/
 * instances, reference-object chains) fail explicitly.
 *
 * Special attributes take the one struct type the item unit reads them
 * through; build_projectile.py derives its size and float words from the C
 * definition. A unit that never reads them keeps the raw archive pointer, as
 * an unconverted article does. */
#include "host.h"
#include "package.h"
#include "native_fighter.h"
#include "projectile_native.h"
#include "runtime_setup.h"
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <melee/ft/fighter.h>
#include <melee/ft/ftlib.h>
#include <melee/it/item.h>
#include <melee/it/types.h>
#include <melee/it/kinds/types.h>
#include <sysdolphin/baselib/aobj.h>
#include <sysdolphin/baselib/fobj.h>
#include <sysdolphin/baselib/gobjplink.h>
#include <sysdolphin/baselib/jobj.h>

CmdUnion* native_item_script_decode(const uint8_t*, uint32_t, uint32_t, unsigned*);

enum { ARTICLE_LIMIT = 16, JOINT_LIMIT = 128, TRACK_LIMIT = 1024 };

typedef struct {
    const u8* body;
    u32 size;
    unsigned joints, anims, aobjs, tracks;
} Reader;

static u32 be32(const u8* p) { return (u32) p[0] << 24 | (u32) p[1] << 16 | (u32) p[2] << 8 | p[3]; }

static const u8* span(Reader* r, u32 offset, u32 length)
{
    if (offset % 4 || offset > r->size || length > r->size - offset)
        native_fail("generic article record outside archive");
    return r->body + offset;
}

static u32 word(Reader* r, u32 offset) { return be32(span(r, offset, 4)); }

static float scalar(Reader* r, u32 offset)
{
    u32 bits = word(r, offset);
    float value;
    memcpy(&value, &bits, 4);
    if (!isfinite(value)) native_fail("nonfinite generic article scalar");
    return value;
}

static void* host_alloc(size_t count, size_t size)
{
    void* p = calloc(count, size);
    if (!p) native_fail("generic article allocation failed");
    return p;
}

/* Float words of ItemAttr from x4 through x60_scale; x8 is an integer. */
static ItemAttr* convert_attr(Reader* r, u32 offset)
{
    const u8* raw = span(r, offset, sizeof(ItemAttr));
    _Static_assert(sizeof(ItemAttr) == 0x84, "ItemAttr layout changed");
    ItemAttr* attr = host_alloc(1, sizeof(*attr));
    for (unsigned i = 4; i < sizeof(*attr); i += 4) {
        u32 bits = be32(raw + i);
        memcpy((u8*) attr + i, &bits, 4);
        if (i != 8 && i <= 0x60) scalar(r, offset + i);
    }
    attr->x0_is_heavy = raw[0] >> 7;
    attr->x0_78 = (raw[0] >> 3) & 15;
    attr->x0_hold_kind = raw[0] & 7;
    attr->x1_1 = raw[1] >> 6;
    attr->x1_3 = (raw[1] >> 5) & 1;
    attr->x1_4 = (raw[1] >> 4) & 1;
    attr->x1_5 = (raw[1] >> 3) & 1;
    attr->x1_67_cam_kind = (raw[1] >> 1) & 3;
    attr->x1_8 = raw[1] & 1;
    attr->x3 = raw[2];
    if (raw[3]) native_fail("generic article attribute padding changed");
    return attr;
}

static ItHurtBoneList* convert_hurtbones(Reader* r, u32 offset)
{
    if (!offset) return NULL;
    s32 count = (s32) word(r, offset);
    u32 descs = word(r, offset + 4);
    if (count <= 0 || count > 4 || !descs) native_fail("unsupported generic article hurt-bone list");
    ItHurtBoneList* list = host_alloc(1, sizeof(*list));
    list->count = count;
    list->descs = host_alloc(count, sizeof(*list->descs));
    for (s32 i = 0; i < count; ++i) {
        u32 at = descs + 32 * i;
        ItHurtBoneDesc* d = &list->descs[i];
        span(r, at, 32);
        d->bone_id = (s32) word(r, at);
        d->a_offset = (Vec3) {scalar(r, at + 4), scalar(r, at + 8), scalar(r, at + 12)};
        d->b_offset = (Vec3) {scalar(r, at + 16), scalar(r, at + 20), scalar(r, at + 24)};
        d->scale = scalar(r, at + 28);
    }
    return list;
}

static HSD_FObjDesc* convert_tracks(Reader* r, u32 offset)
{
    HSD_FObjDesc *head = NULL, **tail = &head;
    while (offset) {
        if (++r->tracks > TRACK_LIMIT) native_fail("generic article track count overflow");
        const u8* raw = span(r, offset, 20);
        HSD_FObjDesc* f = host_alloc(1, sizeof(*f));
        f->length = be32(raw + 4);
        f->startframe = scalar(r, offset + 8);
        f->type = raw[12];
        f->frac_value = raw[13];
        f->frac_slope = raw[14];
        u32 stream = be32(raw + 16);
        if (!f->length || !stream || stream > r->size || f->length > r->size - stream)
            native_fail("generic article animation track outside archive");
        validate_stream(r->body + stream, f->length, f->frac_value, f->frac_slope);
        f->ad = (u8*) r->body + stream;
        *tail = f;
        tail = &f->next;
        offset = be32(raw);
    }
    return head;
}

static HSD_AnimJoint* convert_anim(Reader* r, u32 offset, unsigned depth)
{
    if (!offset) return NULL;
    if (depth > JOINT_LIMIT || ++r->anims > ARTICLE_LIMIT * JOINT_LIMIT)
        native_fail("generic article animation tree too large");
    const u8* raw = span(r, offset, 20);
    if (be32(raw + 12)) native_fail("unsupported generic article reference-object animation");
    HSD_AnimJoint* anim = host_alloc(1, sizeof(*anim));
    anim->flags = be32(raw + 16);
    u32 aobj = be32(raw + 8);
    if (aobj) {
        const u8* a = span(r, aobj, 16);
        if (be32(a + 12)) native_fail("unsupported generic article AObj object binding");
        HSD_AObjDesc* desc = host_alloc(1, sizeof(*desc));
        desc->flags = be32(a);
        desc->end_frame = scalar(r, aobj + 4);
        desc->fobjdesc = convert_tracks(r, be32(a + 8));
        anim->aobjdesc = desc;
    }
    anim->child = convert_anim(r, be32(raw), depth + 1);
    anim->next = convert_anim(r, be32(raw + 4), depth);
    return anim;
}

static HSD_Joint* convert_joint(Reader* r, u32 offset, unsigned depth)
{
    if (!offset) return NULL;
    if (depth > JOINT_LIMIT || ++r->joints > JOINT_LIMIT)
        native_fail("generic article joint tree too large");
    const u8* raw = span(r, offset, 64);
    HSD_Joint* joint = host_alloc(1, sizeof(*joint));
    joint->flags = be32(raw + 4);
    if (be32(raw) || be32(raw + 60) ||
        (joint->flags & (JOBJ_PTCL | JOBJ_SPLINE | JOBJ_INSTANCE)))
        native_fail("unsupported generic article joint descriptor");
    joint->rotation = (Vec3) {scalar(r, offset + 20), scalar(r, offset + 24), scalar(r, offset + 28)};
    joint->scale = (Vec3) {scalar(r, offset + 32), scalar(r, offset + 36), scalar(r, offset + 40)};
    joint->position = (Vec3) {scalar(r, offset + 44), scalar(r, offset + 48), scalar(r, offset + 52)};
    u32 bind = be32(raw + 56);
    if (bind) {
        Mtx* mtx = host_alloc(1, sizeof(Mtx));
        span(r, bind, sizeof(Mtx));
        for (unsigned row = 0; row < 3; ++row)
            for (unsigned col = 0; col < 4; ++col)
                (*mtx)[row][col] = scalar(r, bind + 16 * row + 4 * col);
        joint->mtx = *mtx;
    }
    joint->child = convert_joint(r, be32(raw + 8), depth + 1);
    joint->next = convert_joint(r, be32(raw + 12), depth);
    return joint;
}

HSD_Joint* native_generic_joint(const u8* body, u32 size, u32 offset)
{
    if (!offset) native_fail("missing fighter joint slot");
    Reader r = {body, size};
    return convert_joint(&r, offset, 0);
}

typedef struct {
    const u8* body;
    u32 offset;
    Article* article;
    bool unrelocated_model;
    /* State descriptors (by anim_id) whose animation joint word is an
     * unrelocated -1. */
    uint32_t unrelocated_state_anims;
} Converted;
static Converted converted[ARTICLE_LIMIT];
bool native_generic_unrelocated_model;
static unsigned converted_count;

static void* convert_special(Reader* r, u32 offset, const NativeGenericLayout* layout)
{
    if (!layout->special_size) return offset ? (void*) (r->body + offset) : NULL;
    if (!offset || layout->special_size % 4) native_fail("generic article special attributes missing");
    const u8* raw = span(r, offset, layout->special_size);
    for (unsigned i = 0; i < layout->float_count; ++i) scalar(r, offset + layout->floats[i]);
    if (layout->move_count) {
        if (layout->subword_count) native_fail("unsupported relocated article attribute layout");
        u8* special = host_alloc(1, layout->host_size);
        /* Joint trees hang off the attributes, not the model: a separate
         * reader keeps them out of the model's bone count. */
        Reader joints = {r->body, r->size};
        for (unsigned i = 0; i < layout->move_count; ++i) {
            const NativeAttributeMove* move = &layout->moves[i];
            if (move->guest_offset > layout->special_size - 4 ||
                move->host_offset > layout->host_size - (move->code ? sizeof(void*) : 4))
                native_fail("relocated article attribute outside its record");
            u32 bits = be32(raw + move->guest_offset);
            void* pointer = NULL;
            switch (move->code) {
            case 0: memcpy(special + move->host_offset, &bits, 4); continue;
            case 1:
                if (!bits) native_fail("missing article attribute joint");
                pointer = convert_joint(&joints, bits, 0);
                break;
            case 2:
                if (bits >= r->size) native_fail("article attribute pointer outside archive");
                break;
            case 3:
                if (!bits) break;
                pointer = host_alloc(1, sizeof(HSD_AnimJoint*));
                *(HSD_AnimJoint**) pointer = convert_anim(&joints, word(r, bits), 0);
                break;
            case 4: pointer = convert_anim(&joints, bits, 0); break;
            default: native_fail("unsupported article attribute move");
            }
            memcpy(special + move->host_offset, &pointer, sizeof pointer);
        }
        return special;
    }
    u8* special = host_alloc(1, layout->special_size);
    for (u32 i = 0; i < layout->special_size; i += 4) {
        u32 bits = be32(raw + i);
        memcpy(special + i, &bits, 4);
    }
    native_restore_subwords(special, raw, layout->subwords, layout->subword_count);
    return special;
}

void native_restore_subwords(void* host, const uint8_t* guest, const uint16_t* fields,
                             unsigned count)
{
    for (unsigned i = 0; i < count; ++i) {
        unsigned offset = fields[i] >> 1;
        if (fields[i] & 1) {
            u16 value = (u16) (guest[offset] << 8 | guest[offset + 1]);
            memcpy((u8*) host + offset, &value, 2);
        } else {
            ((u8*) host)[offset] = guest[offset];
        }
    }
}

Article* native_generic_article(const u8* body, u32 size, u32 offset, const NativeGenericLayout* layout)
{
    /* A state count of zero is real: every ItemStateTable row of the Yoshi
     * egg lay names anim_id -1, so no state descriptor is ever read. */
    if (!native_integrated_course || !body || !layout)
        native_fail("unsupported generic article request");
    unsigned state_count = layout->state_count;
    for (unsigned i = 0; i < converted_count; ++i)
        if (converted[i].body == body && converted[i].offset == offset) return converted[i].article;
    if (converted_count == ARTICLE_LIMIT) native_fail("generic article registry full");
    Reader r = {body, size};
    const u8* raw = span(&r, offset, 24);
    u32 attr = be32(raw), special = be32(raw + 4), hurt = be32(raw + 8);
    u32 states = be32(raw + 12), model = be32(raw + 16), dynamics = be32(raw + 20);
    if (!attr || (state_count && !states) || !model || dynamics)
        native_fail("unsupported generic article layout");
    Article* article = host_alloc(1, sizeof(*article));
    article->x0_common_attr = convert_attr(&r, attr);
    if (special && special >= size) native_fail("generic article special attributes outside archive");
    article->x4_specialAttributes = convert_special(&r, special, layout);
    article->x8_hurtbones = convert_hurtbones(&r, hurt);
    /* The array's extent is the item kind's largest ItemStateTable anim_id
     * (DAT_EXTENT), which can exceed the header's 8 (Falco's blaster has 9). */
    size_t extent = state_count * sizeof(ItemStateDesc);
    ItemStateArray* array = host_alloc(1, extent > sizeof(*array) ? extent : sizeof(*array));
    unsigned max_bone = 0;
    uint32_t unrelocated_state_anims = 0;
    if (state_count > 32) native_fail("generic article state table too large");
    for (unsigned i = 0; i < state_count; ++i) {
        const u8* s = span(&r, states + 16 * i, 16);
        /* The material (x4) and shape (x8) animation slots are dropped with
         * every DObj: shape animations morph DObj/PObj geometry, so nothing
         * could attach them (Pikachu's aerial Thunder Jolt). They are not
         * read, and not always pointers: the Beam Sword's ItCo descriptors
         * hold unrelocated 0x34F4, 0x34F8 and -1 there. */
        /* Game & Watch's up-air Sparky (the Breath article) holds an
         * unrelocated -1 for state 1, which it enters only if it is alive in
         * LandingAirN (ftGw_AttackAirN_ItemSparkyOnLand). The original would
         * bind the word as an animation joint, so entering that state with an
         * animation update stops (native_generic_animation). */
        if (be32(s) == UINT32_MAX) unrelocated_state_anims |= 1u << i;
        else array->x0_itemStateDesc[i].x0_anim_joint = convert_anim(&r, be32(s), 0);
        u32 script = be32(s + 12);
        unsigned bone = 0;
        array->x0_itemStateDesc[i].xC_script =
            script ? native_item_script_decode(body, size, script, &bone) : NULL;
        if (bone > max_bone) max_bone = bone;
    }
    article->xC_itemStates = array;
    const u8* m = span(&r, model, 16);
    ItemModelDesc* desc = host_alloc(1, sizeof(*desc));
    /* The Ice Climbers' belay string's model word is an unrelocated -1 (the
     * package marks it from the archive relocations): the original would
     * dereference it if the item were ever constructed (Item_802680CC), so
     * the article converts and its spawn stops. */
    bool unrelocated_model = native_generic_unrelocated_model;
    if (unrelocated_model && be32(m) != UINT32_MAX)
        native_fail("unrelocated article model word changed");
    desc->x0_joint = unrelocated_model ? NULL : convert_joint(&r, be32(m), 0);
    desc->x4_bone_count = be32(m + 4);
    desc->x8_bone_attach_id = (s32) be32(m + 8);
    desc->xC_bit_field = m[12];
    /* An empty model is real data: Item_802680CC then allocates a bare root.
     * A nonzero x4_bone_count makes Item_802682F0 record every joint of the
     * tree in a 100-entry table; single-joint projectiles leave it 0. */
    if ((desc->x4_bone_count && r.joints > 100) || m[13] || m[14] || m[15])
        native_fail("unsupported generic article model bone table");
    /* it_802790C0 indexes the dynamic bone table for a nonzero hitbox bone;
     * the table exists only for a nonzero bone count. */
    if (max_bone && (!desc->x4_bone_count || max_bone >= r.joints))
        native_fail("generic article hitbox bone outside its model");
    article->x10_modelDesc = desc;
    converted[converted_count++] = (Converted) {body, offset, article, unrelocated_model,
                                                unrelocated_state_anims};
    return article;
}

/* Fighter part animations (ftData x1C) are the same AnimJoint graph. */
HSD_AnimJoint* native_generic_anim_joint(const u8* body, u32 size, u32 offset)
{
    Reader r = {body, size};
    if (!offset) native_fail("missing fighter part animation");
    return convert_anim(&r, offset, 0);
}

bool native_generic_article_owns(const Article* article)
{
    for (unsigned i = 0; i < converted_count; ++i)
        if (converted[i].article == article) return true;
    return false;
}

/* The article survey (article_survey_main.c) links the converter alone. */
#ifndef NATIVE_ARTICLE_SURVEY
HSD_GObj* native_original_Item_8026862C(SpawnItem*);
extern Article** it_804D6D38;

/* The spawning fighter must be the registered primary fighter and own the
 * article kind; the original constructor then runs unchanged. */
HSD_GObj* native_generic_spawn(SpawnItem* spawn)
{
    HSD_GObj* owner = spawn ? spawn->x0_parent_gobj : NULL;
    Fighter* fp = owner && ftLib_IsFighter(owner) ? GET_FIGHTER(owner) : NULL;
    const NativeArticle* entry = spawn ? native_article_for_item(spawn->kind) : NULL;
    if (!native_integrated_course || !fp || fp->kind != native_setup.fighter || fp->player_idx ||
        !entry || entry->spawn != native_generic_spawn || !it_804D6D38 ||
        !native_generic_article_owns(it_804D6D38[spawn->kind - It_Kind_Kuriboh]))
        native_fail("unsupported generic article spawn scope");
    for (unsigned i = 0; i < converted_count; ++i)
        if (converted[i].article == it_804D6D38[spawn->kind - It_Kind_Kuriboh] && converted[i].unrelocated_model)
            native_fail("article model is an unrelocated archive word");
    HSD_GObj* result = native_original_Item_8026862C(spawn);
    if (!result) return NULL;
    Item* ip = result->user_data;
    if (!ip || ip->entity != result || ip->kind != spawn->kind || ip->owner != owner ||
        ip->xC4_article_data != it_804D6D38[spawn->kind - It_Kind_Kuriboh])
        native_fail("original generic article constructor state changed");
    native_projectile_created(ip);
    return result;
}

extern Article** it_804D6D24;

/* Stage-object items (definitions.STAGE_ITEMS) are spawned by the course's
 * map setup before any fighter, with no owner, from the item common data's
 * character-range Article; the original constructor then runs unchanged. */
HSD_GObj* native_stage_item_spawn(SpawnItem* spawn)
{
    const NativeArticle* entry = spawn ? native_article_for_item(spawn->kind) : NULL;
    Article* article = it_804D6D38 && spawn ? it_804D6D38[spawn->kind - It_Kind_Kuriboh] : NULL;
    if (!native_integrated_course || !entry || entry->spawn != native_stage_item_spawn ||
        spawn->x0_parent_gobj || spawn->x4_parent_gobj2 || HSD_GObjPLinkHead[HSD_GOBJ_PLINK_FIGHTER] ||
        !article || !article->x0_common_attr)
        native_fail("unsupported stage item spawn scope");
    HSD_GObj* result = native_original_Item_8026862C(spawn);
    if (!result) return NULL;
    Item* ip = result->user_data;
    if (!ip || ip->entity != result || ip->kind != spawn->kind || ip->owner || ip->xC4_article_data != article)
        native_fail("original stage item constructor state changed");
    return result;
}

/* Course items (definitions.COMMON_ITEMS) spawn during the target-stage
 * initialization, before any fighter, with no owner; the original
 * constructor then runs unchanged. */
HSD_GObj* native_course_item_spawn(SpawnItem* spawn)
{
    const NativeArticle* entry = spawn ? native_article_for_item(spawn->kind) : NULL;
    if (!native_integrated_course || !entry || entry->spawn != native_course_item_spawn ||
        !native_common_item(spawn->kind) || spawn->x0_parent_gobj || spawn->x4_parent_gobj2 ||
        HSD_GObjPLinkHead[HSD_GOBJ_PLINK_FIGHTER] || !it_804D6D24 ||
        !native_generic_article_owns(it_804D6D24[spawn->kind]))
        native_fail("unsupported course item spawn scope");
    HSD_GObj* result = native_original_Item_8026862C(spawn);
    if (!result) return NULL;
    Item* ip = result->user_data;
    if (!ip || ip->entity != result || ip->kind != spawn->kind || ip->owner ||
        ip->xC4_article_data != it_804D6D24[spawn->kind])
        native_fail("original course item constructor state changed");
    return result;
}

/* Pulled items (definitions.COMMON_ITEMS) are general items the registered
 * primary fighter's article spawn produces (it_802BD4AC), parented to that
 * fighter; the original constructor then runs unchanged. */
HSD_GObj* native_pulled_item_spawn(SpawnItem* spawn)
{
    HSD_GObj* owner = spawn ? spawn->x0_parent_gobj : NULL;
    Fighter* fp = owner && ftLib_IsFighter(owner) ? GET_FIGHTER(owner) : NULL;
    const NativeArticle* entry = spawn ? native_article_for_item(spawn->kind) : NULL;
    if (!native_integrated_course || !fp || fp->kind != native_setup.fighter || fp->player_idx ||
        !entry || entry->spawn != native_pulled_item_spawn || !native_common_item(spawn->kind) ||
        !it_804D6D24 || !native_generic_article_owns(it_804D6D24[spawn->kind]))
        native_fail("unsupported pulled item spawn scope");
    HSD_GObj* result = native_original_Item_8026862C(spawn);
    if (!result) return NULL;
    Item* ip = result->user_data;
    /* The owner is the item's own business here: Mr. Saturn's spawn clears
     * it, and it_802BD4AC's hand-off to the fighter sets it afterwards. */
    if (!ip || ip->entity != result || ip->kind != spawn->kind ||
        ip->xC4_article_data != it_804D6D24[spawn->kind])
        native_fail("original pulled item constructor state changed");
    native_projectile_created(ip);
    return result;
}

void native_generic_animation(HSD_GObj* object, s32 state, Item_StateChangeFlags flags)
{
    Item* ip = object ? object->user_data : NULL;
    if (!ip || !native_generic_article_owns(ip->xC4_article_data) || state < 0 ||
        !ip->xBC_itemStateContainer)
        native_fail("unsupported generic article state/animation graph");
    s32 anim = ip->xBC_itemStateContainer[state].anim_id;
    if (anim >= 0 && (flags & ITEM_ANIM_UPDATE))
        for (unsigned i = 0; i < converted_count; ++i)
            if (converted[i].article == ip->xC4_article_data &&
                anim < 32 && (converted[i].unrelocated_state_anims >> anim & 1))
                native_fail("article state animation is an unrelocated archive word");
    native_original_Item_80268E5C(object, state, flags);
}

/* A stage-object item's states come from the item common data, not from a
 * converted article. */
void native_stage_item_animation(HSD_GObj* object, s32 state, Item_StateChangeFlags flags)
{
    Item* ip = object ? object->user_data : NULL;
    if (!ip || !it_804D6D38 || ip->xC4_article_data != it_804D6D38[ip->kind - It_Kind_Kuriboh] ||
        state < 0 || !ip->xBC_itemStateContainer)
        native_fail("unsupported stage item state/animation graph");
    native_original_Item_80268E5C(object, state, flags);
}
#endif
