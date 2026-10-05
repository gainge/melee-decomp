/* Typed real PlPc projectile data. Original item bodies create and step it. */
#include "host.h"
#include "projectile_native.h"
#include "native_fighter.h"
#include <string.h>
#include <stdio.h>
#include <melee/ft/fighter.h>
#include <melee/ft/ftlib.h>
#include <melee/it/item.h>
#include <melee/it/it_3F2F.h>
#include <melee/it/kinds/itpikachutjoltground.h>
#include <melee/lb/types.h>
#include <melee/gr/types.h>
#include <melee/gr/ground.h>
#include <melee/gr/stage.h>
#include <melee/pl/player.h>
#include <sysdolphin/baselib/gobj.h>
#include <sysdolphin/baselib/gobjplink.h>
#include <sysdolphin/baselib/jobj.h>

static ItemAttr jolt_attr;
static itPikachutJoltGroundAttributes jolt_special;
static ItemModelDesc jolt_model;
static ItemStateArray jolt_states;
static CmdUnion jolt_commands[2][7];
static Article jolt_article;
static bool jolt_ready;

static u32 be32(const u8* p)
{
    return (u32) p[0] << 24 | (u32) p[1] << 16 | (u32) p[2] << 8 | p[3];
}

/* Original scripts contain one six-word CreateHitbox followed by END.
 * Host CmdUnion cells include pointers and are wider than guest words; fill
 * their declared fields instead of casting DAT bytes to native structs. */
void native_decode_item_hitbox(const u8* raw, CmdUnion cells[7])
{
    u32 words[7];
    for (unsigned i = 0; i < 7; ++i) words[i] = be32(raw + 4 * i);
    if (words[0] >> 26 != 11 || ((words[0] >> 23) & 7) >= 4 ||
        ((words[0] >> 13) & 127) || words[6])
        native_fail("unsupported PlPc projectile hitbox command graph");
    memset(cells, 0, 7 * sizeof(*cells));
    cells[0].it_create_hitbox_0.opcode = words[0] >> 26;
    cells[0].it_create_hitbox_0.id = (words[0] >> 23) & 7;
    cells[0].it_create_hitbox_0.hit_group = (words[0] >> 20) & 7;
    cells[0].it_create_hitbox_0.bone = (words[0] >> 13) & 127;
    cells[0].it_create_hitbox_0.damage = words[0] & 8191;
    cells[1].create_hitbox_1.size = words[1] >> 16;
    cells[1].create_hitbox_1.z_offset = (s16) words[1];
    cells[2].create_hitbox_2.y_offset = (s16) (words[2] >> 16);
    cells[2].create_hitbox_2.x_offset = (s16) words[2];
    cells[3].create_hitbox_3.angle = words[3] >> 23;
    cells[3].create_hitbox_3.knockback_growth = (words[3] >> 14) & 511;
    cells[3].create_hitbox_3.weight_set_knockback = (words[3] >> 5) & 511;
    cells[3].create_hitbox_3.item_hit_interaction = (words[3] >> 4) & 1;
    cells[3].create_hitbox_3.ignore_thrown_fighters = (words[3] >> 3) & 1;
    cells[3].create_hitbox_3.ignore_fighter_scale = (words[3] >> 2) & 1;
    cells[3].create_hitbox_3.clank = (words[3] >> 1) & 1;
    cells[3].create_hitbox_3.rebound = words[3] & 1;
    cells[4].it_create_hitbox_4.base_knockback = words[4] >> 23;
    cells[4].it_create_hitbox_4.element = (words[4] >> 18) & 31;
    cells[4].it_create_hitbox_4.x40_b0 = (words[4] >> 17) & 1;
    cells[4].it_create_hitbox_4.shield_damage = (s8) (words[4] >> 9);
    cells[4].it_create_hitbox_4.sfx_severity = (words[4] >> 6) & 7;
    cells[4].it_create_hitbox_4.sfx_kind = (words[4] >> 2) & 15;
    cells[4].it_create_hitbox_4.x40_b3 = (words[4] >> 1) & 1;
    cells[4].it_create_hitbox_4.x40_b2 = words[4] & 1;
    cells[5].create_hitbox_5.x0 = words[5] >> 24;
    cells[5].create_hitbox_5.x1_b0 = (words[5] >> 23) & 1;
    cells[5].create_hitbox_5.x1_b1 = (words[5] >> 22) & 1;
    cells[5].create_hitbox_5.x1_b2 = (words[5] >> 21) & 1;
    cells[5].create_hitbox_5.x1_b3 = (words[5] >> 20) & 1;
    cells[5].create_hitbox_5.x1_b4 = (words[5] >> 19) & 1;
    cells[5].create_hitbox_5.x1_b5 = (words[5] >> 18) & 1;
    cells[5].create_hitbox_5.x1_b6 = (words[5] >> 17) & 1;
    cells[5].create_hitbox_5.x1_b7 = (words[5] >> 16) & 1;
    /* it_802790C0 reads the remaining hit flags from byte2 explicitly.
     * Preserve that byte in addition to the declared bitfield operands. */
    ((u8*) &cells[5])[2] = (u8) (words[5] >> 8);
    cells[6].Command_00.code = 0;
}

Article* native_projectile_article(const u8* body, u32 size, u32 raw_article)
{
    if (!body || size != 232960 || raw_article != 38308)
        native_fail("invalid PlPc ground projectile Article bounds");
    const u32 pointers[6] = {15024, 15156, 0, 38276, 38260, 0};
    for (unsigned i = 0; i < 6; ++i)
        if (be32(body + raw_article + 4 * i) != pointers[i])
            native_fail("PlPc ground projectile Article identity changed");
    for (unsigned off = 0; off < 16; off += 4)
        if (be32(body + 38260 + off))
            native_fail("unsupported PlPc ground projectile model graph");
    /* The zero model descriptor is real asset data. Item_802680CC naturally
     * allocates the identity root; there is no fabricated projectile model. */
    memset(&jolt_model, 0, sizeof(jolt_model));
    memset(&jolt_attr, 0, sizeof(jolt_attr));
    _Static_assert(sizeof(ItemAttr) == 0x84, "ItemAttr scalar ABI changed");
    for (unsigned off = 4; off < sizeof(jolt_attr); off += 4) {
        u32 bits = be32(body + 15024 + off);
        memcpy((u8*) &jolt_attr + off, &bits, 4);
    }
    const u8* flags = body + 15024;
    jolt_attr.x0_is_heavy = flags[0] >> 7;
    jolt_attr.x0_78 = (flags[0] >> 3) & 15;
    jolt_attr.x0_hold_kind = flags[0] & 7;
    jolt_attr.x1_1 = flags[1] >> 6;
    jolt_attr.x1_3 = (flags[1] >> 5) & 1;
    jolt_attr.x1_4 = (flags[1] >> 4) & 1;
    jolt_attr.x1_5 = (flags[1] >> 3) & 1;
    jolt_attr.x1_67_cam_kind = (flags[1] >> 1) & 3;
    jolt_attr.x1_8 = flags[1] & 1;
    jolt_attr.x3 = flags[2];
    if (flags[0] != 1 || flags[1] || flags[2] || flags[3] ||
        jolt_attr.x60_scale != 1.f)
        native_fail("PlPc ground projectile flags/scale changed");
    for (unsigned off = 0xC; off <= 0x60; off += 4) {
        float value;
        memcpy(&value, (u8*) &jolt_attr + off, 4);
        if (!isfinite(value)) native_fail("nonfinite projectile physics attribute");
    }
    _Static_assert(sizeof(jolt_special) == 16, "ground jolt special ABI changed");
    for (unsigned off = 0; off < sizeof(jolt_special); off += 4) {
        u32 bits = be32(body + 15156 + off);
        memcpy((u8*) &jolt_special + off, &bits, 4);
    }
    if (jolt_special.x0 != 100.f || !isfinite(jolt_special.x4) ||
        jolt_special.x8 != 1.5f || jolt_special.xC != 0.f)
        native_fail("unsupported ground projectile lifetime/physics domain");
    memset(&jolt_states, 0, sizeof(jolt_states));
    for (unsigned i = 0; i < 2; ++i) {
        u32 script = i ? 15200 : 15172;
        for (unsigned field = 0; field < 4; ++field)
            if (be32(body + 38276 + i * 16 + field * 4) !=
                (field == 3 ? script : 0))
                native_fail("unsupported ground projectile state graph");
        native_decode_item_hitbox(body + script, jolt_commands[i]);
        jolt_states.x0_itemStateDesc[i].xC_script = jolt_commands[i];
    }
    jolt_article = (Article) {&jolt_attr, &jolt_special, NULL,
                              &jolt_states, &jolt_model, NULL};
    jolt_ready = true;
    return &jolt_article;
}

bool native_projectile_article_owns(const Article* article)
{
    return jolt_ready && article == &jolt_article;
}

HSD_GObj* native_original_Item_8026862C(SpawnItem*);
extern Article** it_804D6D38;
HSD_GObj* native_projectile_spawn(SpawnItem* spawn)
{
    HSD_GObj* owner = spawn ? spawn->x0_parent_gobj : NULL;
    Fighter* fp = owner && ftLib_IsFighter(owner) ? GET_FIGHTER(owner) : NULL;
    if (!native_integrated_course || !jolt_ready || !spawn || !fp ||
        fp->kind != Ft_Kind_Pichu || spawn->kind != It_Kind_Pichu_TJolt_Ground ||
        spawn->hold_kind != 8 || spawn->x4_parent_gobj2 != owner ||
        spawn->x10 || spawn->x48_ground_or_air != GA_Air ||
        spawn->x3C_damage || spawn->x40 || !spawn->x44_flag.x0.b0 ||
        spawn->vel.x || spawn->vel.y || spawn->vel.z ||
        (spawn->facing_dir != 1.f && spawn->facing_dir != -1.f) ||
        !it_804D6D38 ||
        it_804D6D38[It_Kind_Pichu_TJolt_Ground - It_Kind_Kuriboh] != &jolt_article)
        native_fail("unsupported native projectile spawn state");
    HSD_GObj* result = native_original_Item_8026862C(spawn);
    if (!result) return NULL; /* Preserve original allocation/capacity failure. */
    Item* ip = result->user_data;
    HSD_JObj* root = result->hsd_obj;
    if (!ip || !root || ip->entity != result ||
        ip->kind != It_Kind_Pichu_TJolt_Ground || ip->hold_kind != 8 ||
        ip->owner != owner || ip->xC4_article_data != &jolt_article ||
        ip->xCC_item_attr != &jolt_attr ||
        ip->xB8_itemLogicTable !=
            &it_803F3100[It_Kind_Pichu_TJolt_Ground - It_Kind_Kuriboh] ||
        ip->xBC_itemStateContainer != it_803F7190 || ip->xC8_joint ||
        ip->xAC8_hurtboxNum || ip->x374_dynamicBonesNum ||
        ip->xBBC_dynamicBoneTable || root->aobj || root->child || root->next ||
        memcmp(&ip->pos, &spawn->prev_pos, sizeof(Vec3)))
        native_fail("original ground projectile constructor state changed");
    return result;
}

/* plbonuslib.c: pl_8003EB30 updates cumulative bonus damage, victim tables,
 * and a bonus no-hit counter. This bounded target victim (slot6) has no
 * gameplay, timing, or shared RNG dependency on those output statistics. */
void pl_8003EB30(float damage, int player, int sub, int victim,
                 int victim_sub, int attack)
{
    (void) attack;
    if (!native_integrated_course || !isfinite(damage) || damage < 0.f ||
        player != 0 || sub != 0 || victim != 6 || victim_sub != 0)
        native_fail("unsupported projectile bonus output callback");
}

/* Read-only target/item/fighter observations share this source-owned include. */
#include "course_target.inc"

void native_projectile_animation(HSD_GObj* object, s32 state, Item_StateChangeFlags flags)
{
    Item* ip = object->user_data;
    if((state!=0&&state!=1) || flags!=ITEM_ANIM_UPDATE ||
       !native_projectile_article_owns(ip->xC4_article_data) ||
       ip->xBC_itemStateContainer!=it_803F7190 || it_803F7190[state].anim_id!=state)
        native_fail("unsupported projectile state/animation graph");
    native_original_Item_80268E5C(object,state,flags);
}
