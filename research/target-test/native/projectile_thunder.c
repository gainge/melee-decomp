/* Real Pichu Thunder Article: identity gameplay root and typed hit command.
 * Its DObj/material tracks are display-only and omitted. Original callbacks
 * own segment delay, position, lifetime, scale and owner/link cleanup. */
#include "host.h"
#include "projectile_native.h"
#include <stdint.h>
#include <string.h>
#include <melee/ft/fighter.h>
#include <melee/ft/ftlib.h>
#include <melee/it/item.h>
#include <melee/it/types.h>
#include <melee/it/it_3F2F.h>
#include <melee/it/kinds/itpikachuthunder.h>
#include <sysdolphin/baselib/jobj.h>
static ItemAttr thunder_attr;
static itPikachuthunderAttributes thunder_special;
static ItemModelDesc thunder_model;
static ItemStateArray thunder_states;
static HSD_Joint thunder_root;
static CmdUnion thunder_commands[7];
static Article thunder_article;
static bool thunder_ready;
static u32 be32(const u8* p){return (u32)p[0]<<24|(u32)p[1]<<16|(u32)p[2]<<8|p[3];}
static void decode_thunder_hitbox(const u8* raw, CmdUnion cells[7])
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

Article* native_thunder_article(const u8* body,u32 size,u32 article)
{
    if(!native_integrated_course||!body||size!=232960||article!=38236)
        native_fail("unsupported Pichu Thunder Article root");
    static const struct{unsigned off,length;uint64_t hash;} pins[]={
        {38236,24,UINT64_C(0x5b14beb0d194a049)},
        {15416,132,UINT64_C(0x00e95829ad99c04c)},
        {15548,12,UINT64_C(0xe08b66d73b8c105f)},
        {38204,16,UINT64_C(0xf45f085fb481ef5d)},
        {49192,64,UINT64_C(0x19d856866b73a556)},
        {38220,16,UINT64_C(0x333a3f5c131ef848)},
        {15560,28,UINT64_C(0x77482940822c6116)},
    };
    for(unsigned i=0;i<ARRAY_SIZE(pins);++i){
        if(pins[i].off>size||pins[i].length>size-pins[i].off)native_fail("Thunder pinned extent outside archive");
        uint64_t hash=UINT64_C(14695981039346656037);
        for(unsigned j=0;j<pins[i].length;++j)hash=(hash^body[pins[i].off+j])*UINT64_C(1099511628211);
        if(hash!=pins[i].hash)native_fail("unsupported Thunder descriptor/script extent");
    }
    memset(&thunder_attr,0,sizeof(thunder_attr));
    _Static_assert(sizeof(ItemAttr)==132,"Thunder ItemAttr scalar ABI changed");
    for(unsigned i=4;i<sizeof(thunder_attr);i+=4){u32 word=be32(body+15416+i);memcpy((u8*)&thunder_attr+i,&word,4);}
    const u8* flags=body+15416;
    thunder_attr.x0_is_heavy=flags[0]>>7;thunder_attr.x0_78=(flags[0]>>3)&15;thunder_attr.x0_hold_kind=flags[0]&7;
    thunder_attr.x1_1=flags[1]>>6;thunder_attr.x1_3=(flags[1]>>5)&1;thunder_attr.x1_4=(flags[1]>>4)&1;
    thunder_attr.x1_5=(flags[1]>>3)&1;thunder_attr.x1_67_cam_kind=(flags[1]>>1)&3;
    thunder_attr.x1_8=flags[1]&1;thunder_attr.x3=flags[2];
    for(unsigned i=0;i<sizeof(thunder_special);i+=4){u32 word=be32(body+15548+i);memcpy((u8*)&thunder_special+i,&word,4);}
    memset(&thunder_root,0,sizeof(thunder_root));thunder_root.flags=be32(body+49196);
    for(unsigned i=0;i<9;++i){u32 word=be32(body+49192+20+4*i);memcpy((u8*)&thunder_root.rotation+4*i,&word,4);}
    /* Raw root references one DObj, and state0 one MatAnimJoint. Neither
     * contributes gameplay position, particle events or shared RNG. */
    thunder_model=(ItemModelDesc){.x0_joint=&thunder_root};
    memset(&thunder_states,0,sizeof(thunder_states));decode_thunder_hitbox(body+15560,thunder_commands);
    thunder_states.x0_itemStateDesc[0].xC_script=thunder_commands;
    thunder_article=(Article){&thunder_attr,&thunder_special,NULL,&thunder_states,&thunder_model,NULL};
    thunder_ready=true;return &thunder_article;
}
bool native_thunder_article_owns(const Article* article)
{return native_integrated_course&&thunder_ready&&article==&thunder_article;}
HSD_GObj* native_original_Item_8026862C(SpawnItem*);
extern Article** it_804D6D38;
HSD_GObj* native_thunder_spawn(SpawnItem* spawn)
{
    HSD_GObj* owner=spawn?spawn->x0_parent_gobj:NULL;
    Fighter* fp=owner&&ftLib_IsFighter(owner)?GET_FIGHTER(owner):NULL;
    if(!native_integrated_course||!thunder_ready||!spawn||!fp||fp->kind!=Ft_Kind_Pichu||fp->player_idx||
       spawn->kind!=It_Kind_Pichu_Thunder||spawn->hold_kind!=8||spawn->x4_parent_gobj2!=owner||
       spawn->x10||spawn->x48_ground_or_air!=GA_Air||spawn->x3C_damage||!spawn->x40||!spawn->x44_flag.x0.b0||
       spawn->vel.x||spawn->vel.y||spawn->vel.z||spawn->facing_dir!=-1.f||
       !it_804D6D38||it_804D6D38[It_Kind_Pichu_Thunder-It_Kind_Kuriboh]!=&thunder_article)
        native_fail("unsupported Pichu Thunder spawn scope");
    HSD_GObj* result=native_original_Item_8026862C(spawn);if(!result)return NULL;
    Item* ip=result->user_data;
    if(!ip||!result->hsd_obj||ip->entity!=result||ip->kind!=It_Kind_Pichu_Thunder||ip->hold_kind!=8||
       ip->owner!=owner||ip->xC4_article_data!=&thunder_article||ip->xCC_item_attr!=&thunder_attr||
       ip->xB8_itemLogicTable!=&it_803F3100[It_Kind_Pichu_Thunder-It_Kind_Kuriboh]||
       ip->xBC_itemStateContainer!=it_803F70C8||ip->xC8_joint!=&thunder_root||ip->xAC8_hurtboxNum||
       ip->x374_dynamicBonesNum||ip->xBBC_dynamicBoneTable||
       memcmp(&ip->pos,&ip->x378_itemColl.cur_pos,sizeof(Vec3)))
        native_fail("original Pichu Thunder constructor state changed");
    return result;
}

void native_thunder_animation(HSD_GObj* object,s32 state,Item_StateChangeFlags flags)
{
    Item* ip=object->user_data;
    if(state<0||state>2||!native_thunder_article_owns(ip->xC4_article_data)||
       ip->xBC_itemStateContainer!=it_803F70C8||it_803F70C8[state].anim_id!=(state?0:-1)||
       flags!=(state==2?(ITEM_UNK_0x1|ITEM_HIT_PRESERVE):ITEM_ANIM_UPDATE))
        native_fail("unsupported Thunder state/animation graph");
    native_original_Item_80268E5C(object,state,flags);
}
