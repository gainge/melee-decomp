/* Real Pichu linked Thunder Jolt: eight gameplay joints and scalar animation.
 * Bone6 drives the original parent projectile position. Material/shape output
 * and channel12 visibility streams are validated but omitted; no renderer. */
#include "host.h"
#include "projectile_native.h"
#include "package.h"
#include <string.h>
#include <stdint.h>
#include <melee/ft/fighter.h>
#include <melee/ft/ftlib.h>
#include <melee/it/item.h>
#include <melee/it/it_3F2F.h>
#include <melee/it/kinds/itpikachutjoltair.h>
#include <sysdolphin/baselib/gobj.h>
#include <sysdolphin/baselib/jobj.h>
#include <sysdolphin/baselib/aobj.h>
#include <sysdolphin/baselib/fobj.h>
static ItemAttr linked_attr;
static float linked_special;
static ItemModelDesc linked_model;
static ItemStateArray linked_states;
static Article linked_article;
static HSD_Joint linked_joints[8];
static HSD_AnimJoint linked_anims[8];
static HSD_AObjDesc linked_aobjs[8];
static HSD_FObjDesc linked_fobjs[12];
static CmdUnion linked_commands[13];
static bool linked_ready;
static const u8* linked_body;
static u32 linked_word(unsigned off)
{
    if(off>232960-4)native_fail("linked projectile word outside archive");
    const u8* p=linked_body+off;
    return (u32)p[0]<<24|(u32)p[1]<<16|(u32)p[2]<<8|p[3];
}
static float linked_float(unsigned off)
{
    u32 word=linked_word(off);float value;memcpy(&value,&word,4);
    if(!isfinite(value))native_fail("nonfinite linked projectile scalar");return value;
}
static int linked_node(unsigned off,unsigned first,unsigned stride)
{
    if(!off)return -1;
    if(off<first||(off-first)%stride||(off-first)/stride>=8)
        native_fail("unsupported linked projectile topology");
    return (off-first)/stride;
}
static void linked_create(unsigned off,CmdUnion* c)
{
    u32 w[6];for(unsigned i=0;i<6;++i)w[i]=linked_word(off+4*i);
    if(w[0]>>26!=11||((w[0]>>23)&7)>=2||((w[0]>>13)&127)!=6)
        native_fail("unsupported linked projectile hitbox command");
    c->it_create_hitbox_0.opcode=11;c->it_create_hitbox_0.id=(w[0]>>23)&7;
    c->it_create_hitbox_0.hit_group=(w[0]>>20)&7;c->it_create_hitbox_0.bone=(w[0]>>13)&127;
    c->it_create_hitbox_0.damage=w[0]&8191;
    c[1].create_hitbox_1.size=w[1]>>16;c[1].create_hitbox_1.z_offset=(s16)w[1];
    c[2].create_hitbox_2.y_offset=(s16)(w[2]>>16);c[2].create_hitbox_2.x_offset=(s16)w[2];
    c[3].create_hitbox_3.angle=w[3]>>23;c[3].create_hitbox_3.knockback_growth=(w[3]>>14)&511;
    c[3].create_hitbox_3.weight_set_knockback=(w[3]>>5)&511;
    c[3].create_hitbox_3.item_hit_interaction=(w[3]>>4)&1;
    c[3].create_hitbox_3.ignore_thrown_fighters=(w[3]>>3)&1;
    c[3].create_hitbox_3.ignore_fighter_scale=(w[3]>>2)&1;
    c[3].create_hitbox_3.clank=(w[3]>>1)&1;c[3].create_hitbox_3.rebound=w[3]&1;
    c[4].it_create_hitbox_4.base_knockback=w[4]>>23;c[4].it_create_hitbox_4.element=(w[4]>>18)&31;
    c[4].it_create_hitbox_4.x40_b0=(w[4]>>17)&1;c[4].it_create_hitbox_4.shield_damage=(s8)(w[4]>>9);
    c[4].it_create_hitbox_4.sfx_severity=(w[4]>>6)&7;c[4].it_create_hitbox_4.sfx_kind=(w[4]>>2)&15;
    c[4].it_create_hitbox_4.x40_b3=(w[4]>>1)&1;c[4].it_create_hitbox_4.x40_b2=w[4]&1;
    c[5].create_hitbox_5.x0=w[5]>>24;c[5].create_hitbox_5.x1_b0=(w[5]>>23)&1;
    c[5].create_hitbox_5.x1_b1=(w[5]>>22)&1;c[5].create_hitbox_5.x1_b2=(w[5]>>21)&1;
    c[5].create_hitbox_5.x1_b3=(w[5]>>20)&1;c[5].create_hitbox_5.x1_b4=(w[5]>>19)&1;
    c[5].create_hitbox_5.x1_b5=(w[5]>>18)&1;c[5].create_hitbox_5.x1_b6=(w[5]>>17)&1;
    c[5].create_hitbox_5.x1_b7=(w[5]>>16)&1;((u8*)&c[5])[2]=(u8)(w[5]>>8);
}
Article* native_projectile_linked_article(const u8* body,u32 size,u32 article)
{
    if(!native_integrated_course||!body||size!=232960||article!=38364)
        native_fail("unsupported linked projectile Article root");
    linked_body=body;
    static const struct {unsigned off,length;uint64_t hash;} pins[]={
    {38364,24,UINT64_C(0xe7f1d32152f9ea5e)},
    {38332,16,UINT64_C(0xc904558af6b54137)},
    {38348,16,UINT64_C(0x09fcffa32cea8756)},
    {15228,132,UINT64_C(0x6e491785eba86b4a)},
    {15360,4,UINT64_C(0x4d25767f9dce13f5)},
    {15364,52,UINT64_C(0xee5ff2d308501ad2)},
    {87400,64,UINT64_C(0xee11a01b8c2d9488)},
    {87464,64,UINT64_C(0x78f4906d1e156ca9)},
    {87528,64,UINT64_C(0xc61dc00086582fb1)},
    {87592,64,UINT64_C(0xf71ceed878131147)},
    {87656,64,UINT64_C(0x878c8e072a1195dc)},
    {87720,64,UINT64_C(0xfe3f4fb2550416fd)},
    {87784,64,UINT64_C(0x46837471e3cecd16)},
    {87848,64,UINT64_C(0x9d2f56f9f6eefa11)},
    {119368,20,UINT64_C(0x08136617c4f8629f)},
    {119388,20,UINT64_C(0x6887f6ebdd526e0b)},
    {119408,20,UINT64_C(0x59e7821838a27e9c)},
    {119428,20,UINT64_C(0x7f66e724802ce798)},
    {119448,20,UINT64_C(0x4e75614381fb9675)},
    {119468,20,UINT64_C(0x9c86b1b6b1f7dd1b)},
    {119488,20,UINT64_C(0x247bcc7a622c5d01)},
    {119508,20,UINT64_C(0x21aa3010013c5993)},
    {118864,16,UINT64_C(0xada29b1f344b4ecf)},
    {118764,20,UINT64_C(0x30854171b1b5af88)},
    {118656,22,UINT64_C(0xe199bf21ad4b2216)},
    {118784,20,UINT64_C(0x3dea8042f75e811d)},
    {118680,22,UINT64_C(0x6346088ffa04433d)},
    {118804,20,UINT64_C(0xe07acfcadcdc24be)},
    {118704,22,UINT64_C(0xe199bf21ad4b2216)},
    {118824,20,UINT64_C(0xa2dc568ef6bce17d)},
    {118728,14,UINT64_C(0x73ab4909b11f6d04)},
    {118844,20,UINT64_C(0x58ffbfed3395631e)},
    {118744,20,UINT64_C(0x3d8a0a70ada9b29b)},
    {118976,16,UINT64_C(0x0afcf70e9d2a3658)},
    {118956,20,UINT64_C(0x331e35155a8642b3)},
    {118880,76,UINT64_C(0x4ce795d26dab8b68)},
    {119052,16,UINT64_C(0x79cd131b5ed44a80)},
    {119012,20,UINT64_C(0x0880857153cde8e1)},
    {118992,10,UINT64_C(0x23f17897b1770d87)},
    {119032,20,UINT64_C(0x24cd46a814c5c3d0)},
    {119004,7,UINT64_C(0x47c095ef9a3f779a)},
    {119096,16,UINT64_C(0x5663774e4cc610b9)},
    {119076,20,UINT64_C(0x24cfcca814c72a59)},
    {119068,7,UINT64_C(0x47c095ef9a3f779a)},
    {119352,16,UINT64_C(0x7416bdd85dda87e1)},
    {119292,20,UINT64_C(0xf8b69697b169b78d)},
    {119112,59,UINT64_C(0x6022da0173bac5af)},
    {119312,20,UINT64_C(0x9d274f42c09a2cf4)},
    {119172,59,UINT64_C(0x6022da0173bac5af)},
    {119332,20,UINT64_C(0x8526555e82dc0186)},
    {119232,59,UINT64_C(0x6022da0173bac5af)},
    };
    for(unsigned i=0;i<ARRAY_SIZE(pins);++i){
        if(pins[i].off>size||pins[i].length>size-pins[i].off)
            native_fail("linked projectile pinned extent outside archive");
        uint64_t hash=UINT64_C(14695981039346656037);
        for(unsigned j=0;j<pins[i].length;++j)hash=(hash^body[pins[i].off+j])*UINT64_C(1099511628211);
        if(hash!=pins[i].hash)native_fail("unsupported linked projectile descriptor/script extent");
    }
    memset(&linked_attr,0,sizeof(linked_attr));
    for(unsigned i=4;i<sizeof(linked_attr);i+=4){u32 word=linked_word(15228+i);memcpy((u8*)&linked_attr+i,&word,4);}
    const u8* flags=body+15228;
    linked_attr.x0_is_heavy=flags[0]>>7;linked_attr.x0_78=(flags[0]>>3)&15;linked_attr.x0_hold_kind=flags[0]&7;
    linked_attr.x1_1=flags[1]>>6;linked_attr.x1_3=(flags[1]>>5)&1;linked_attr.x1_4=(flags[1]>>4)&1;
    linked_attr.x1_5=(flags[1]>>3)&1;linked_attr.x1_67_cam_kind=(flags[1]>>1)&3;
    linked_attr.x1_8=flags[1]&1;linked_attr.x3=flags[2];linked_special=linked_float(15360);
    memset(linked_joints,0,sizeof(linked_joints));memset(linked_anims,0,sizeof(linked_anims));
    memset(linked_aobjs,0,sizeof(linked_aobjs));memset(linked_fobjs,0,sizeof(linked_fobjs));
    unsigned tracks=0;
    for(unsigned i=0;i<8;++i){
        unsigned off=87400+64*i;HSD_Joint* joint=&linked_joints[i];
        joint->flags=linked_word(off+4);
        if(linked_word(off)||linked_word(off+56)||linked_word(off+60)||
           joint->flags&(JOBJ_PTCL|JOBJ_SPLINE|JOBJ_INSTANCE))native_fail("unsupported linked projectile joint descriptor");
        int child=linked_node(linked_word(off+8),87400,64),next=linked_node(linked_word(off+12),87400,64);
        joint->child=child<0?NULL:&linked_joints[child];joint->next=next<0?NULL:&linked_joints[next];
        joint->rotation=(Vec3){linked_float(off+20),linked_float(off+24),linked_float(off+28)};
        joint->scale=(Vec3){linked_float(off+32),linked_float(off+36),linked_float(off+40)};
        joint->position=(Vec3){linked_float(off+44),linked_float(off+48),linked_float(off+52)};
        off=119368+20*i;HSD_AnimJoint* anim=&linked_anims[i];
        if(linked_node(linked_word(off),119368,20)!=child||linked_node(linked_word(off+4),119368,20)!=next||linked_word(off+12))
            native_fail("unsupported linked projectile animation topology");
        anim->child=child<0?NULL:&linked_anims[child];anim->next=next<0?NULL:&linked_anims[next];anim->flags=linked_word(off+16);
        unsigned aoff=linked_word(off+8);if(!aoff)continue;
        HSD_AObjDesc* aobj=&linked_aobjs[i];anim->aobjdesc=aobj;aobj->flags=linked_word(aoff);aobj->end_frame=linked_float(aoff+4);
        if(linked_word(aoff+12))native_fail("unsupported linked projectile AObj object");
        unsigned foff=linked_word(aoff+8);HSD_FObjDesc** tail=&aobj->fobjdesc;
        while(foff){
            if(tracks==12)native_fail("linked projectile track count overflow");
            HSD_FObjDesc* f=&linked_fobjs[tracks++];
            f->length=linked_word(foff+4);f->startframe=linked_float(foff+8);
            f->type=body[foff+12];f->frac_value=body[foff+13];f->frac_slope=body[foff+14];
            unsigned stream=linked_word(foff+16);
            if(!f->length||stream>size-f->length||f->startframe||!f->type||f->type>12)
                native_fail("unsupported linked projectile scalar track");
            validate_stream(body+stream,f->length,f->frac_value,f->frac_slope);f->ad=(u8*)body+stream;
            if(f->type!=12){*tail=f;tail=&f->next;}
            foff=linked_word(foff);
        }
        if(!aobj->fobjdesc)anim->aobjdesc=NULL;
    }
    if(tracks!=12)native_fail("unsupported linked projectile track count");
    memset(linked_commands,0,sizeof(linked_commands));linked_create(15364,linked_commands);linked_create(15388,linked_commands+6);
    linked_commands[12].Command_00.code=0;
    memset(&linked_states,0,sizeof(linked_states));
    linked_states.x0_itemStateDesc[0].x0_anim_joint=&linked_anims[0];
    linked_states.x0_itemStateDesc[0].xC_script=linked_commands;
    linked_model=(ItemModelDesc){.x0_joint=&linked_joints[0],.x4_bone_count=8};
    linked_article=(Article){&linked_attr,&linked_special,NULL,&linked_states,&linked_model,NULL};
    linked_ready=true;return &linked_article;
}
bool native_projectile_linked_article_owns(const Article* article)
{
    return native_integrated_course&&linked_ready&&article==&linked_article;
}
HSD_GObj* native_original_Item_8026862C(SpawnItem*);
extern Article** it_804D6D38;
HSD_GObj* native_projectile_linked_spawn(SpawnItem* spawn)
{
    HSD_GObj* owner=spawn?spawn->x0_parent_gobj:NULL;
    Fighter* fp=owner&&ftLib_IsFighter(owner)?GET_FIGHTER(owner):NULL;
    if(!native_integrated_course||!linked_ready||!spawn||!fp||fp->kind!=Ft_Kind_Pichu||fp->player_idx||
       spawn->kind!=It_Kind_Pichu_TJolt_Air||spawn->hold_kind!=8||spawn->x4_parent_gobj2!=owner||
       spawn->x10||spawn->x48_ground_or_air!=GA_Air||spawn->x3C_damage||spawn->x40||!spawn->x44_flag.x0.b0||
       spawn->vel.x||spawn->vel.y||spawn->vel.z||(spawn->facing_dir!=1.f&&spawn->facing_dir!=-1.f)||
       !it_804D6D38||it_804D6D38[It_Kind_Pichu_TJolt_Air-It_Kind_Kuriboh]!=&linked_article)
        native_fail("unsupported linked projectile spawn scope");
    HSD_GObj* result=native_original_Item_8026862C(spawn);if(!result)return NULL;
    Item* ip=result->user_data;
    if(!ip||!result->hsd_obj||ip->entity!=result||ip->kind!=It_Kind_Pichu_TJolt_Air||ip->hold_kind!=8||
       ip->owner!=owner||ip->xC4_article_data!=&linked_article||ip->xCC_item_attr!=&linked_attr||
       ip->xB8_itemLogicTable!=&it_803F3100[It_Kind_Pichu_TJolt_Air-It_Kind_Kuriboh]||
       ip->xBC_itemStateContainer!=it_803F71D8||ip->xC8_joint!=&linked_joints[0]||
       ip->xAC8_hurtboxNum||ip->x374_dynamicBonesNum||!ip->xBBC_dynamicBoneTable||
       /* Item_80267130 -> it_80275E98 -> it_80276100 preserves the
        * original spawn collision response before returning. */
       memcmp(&ip->pos,&ip->x378_itemColl.cur_pos,sizeof(Vec3)))
        native_fail("original linked projectile constructor state changed");
    return result;
}

void native_projectile_linked_animation(HSD_GObj* object,s32 state,Item_StateChangeFlags flags)
{
    Item* ip=object->user_data;
    if(state|| (flags!=ITEM_ANIM_UPDATE&&flags!=(ITEM_ANIM_UPDATE|ITEM_HIT_PRESERVE))||
       !native_projectile_linked_article_owns(ip->xC4_article_data)||
       ip->xBC_itemStateContainer!=it_803F71D8||it_803F71D8[0].anim_id)
        native_fail("unsupported linked projectile state/animation graph");
    native_original_Item_80268E5C(object,state,flags);
}
