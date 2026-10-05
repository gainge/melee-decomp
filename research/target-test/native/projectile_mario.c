/* Mario fireball's typed Article feeds the shared original item runtime. */
#include "host.h"
#include "projectile_native.h"
#include <string.h>
#include <melee/ft/fighter.h>
#include <melee/ft/ftlib.h>
#include <melee/it/it_3F2F.h>
#include <melee/it/item.h>
#include <melee/it/kinds/itmariofireball.h>
#include <sysdolphin/baselib/jobj.h>
#include <sysdolphin/baselib/aobj.h>
#include <sysdolphin/baselib/fobj.h>
static Article article;
static ItemAttr attrs;
static float special[5];
static ItemModelDesc model;
static ItemStateArray states;
static HSD_Joint root;
static HSD_AnimJoint animation;
static HSD_AObjDesc aobj;
static HSD_FObjDesc track;
static CmdUnion commands[7];
static bool ready;
static u32 be32(const u8* p){return (u32)p[0]<<24|(u32)p[1]<<16|(u32)p[2]<<8|p[3];}
static const u8* span(const u8* body,u32 size,u32 offset,u32 length){if(offset>size||length>size-offset)native_fail("Mario article pointer outside archive");return body+offset;}
static float scalar(const u8* p){u32 word=be32(p);float f;memcpy(&f,&word,4);if(!isfinite(f))native_fail("nonfinite Mario article scalar");return f;}
Article* native_mario_article(const u8* body,u32 size,u32 offset)
{
    const u8* raw=span(body,size,offset,24);
    u32 at=be32(raw),sp=be32(raw+4),st=be32(raw+12),md=be32(raw+16);
    if(!at||!sp||!st||!md||be32(raw+8)||be32(raw+20))native_fail("unsupported fireball Article layout");
    raw=span(body,size,at,sizeof(attrs));
    if(raw[0]!=1||raw[1]||raw[2]||raw[3])native_fail("unsupported fireball attribute flags");
    memset(&attrs,0,sizeof(attrs));attrs.x0_hold_kind=1;
    for(unsigned i=4;i<sizeof(attrs);i+=4){u32 word=be32(raw+i);memcpy((u8*)&attrs+i,&word,4);}
    raw=span(body,size,sp,sizeof(special));for(unsigned i=0;i<5;++i)special[i]=scalar(raw+4*i);
    raw=span(body,size,md,16);u32 joint=be32(raw);
    if(!joint||be32(raw+4)||be32(raw+8)||be32(raw+12))native_fail("unsupported fireball model layout");
    raw=span(body,size,joint,64);
    if(be32(raw)||be32(raw+8)||be32(raw+12)||be32(raw+56)||be32(raw+60))native_fail("unsupported fireball joint topology");
    root.flags=be32(raw+4);
    if(root.flags&(JOBJ_PTCL|JOBJ_SPLINE|JOBJ_INSTANCE))native_fail("unsupported fireball joint type");
    for(unsigned i=0;i<9;++i){float f=scalar(raw+20+4*i);memcpy((u8*)&root.rotation+4*i,&f,4);}
    model.x0_joint=&root; /* DObj and material animation are drawing output. */
    raw=span(body,size,st,16);u32 anim=be32(raw),script=be32(raw+12);
    if(!anim||!script||be32(raw+8))native_fail("unsupported fireball state graph");
    native_decode_item_hitbox(span(body,size,script,28),commands);
    states.x0_itemStateDesc[0].xC_script=commands;
    raw=span(body,size,anim,20);
    if(be32(raw)||be32(raw+4)||be32(raw+12)||be32(raw+16))native_fail("unsupported fireball animation topology");
    u32 ao=be32(raw+8);raw=span(body,size,ao,16);
    if(!ao||be32(raw+12))native_fail("unsupported fireball animation object binding");
    aobj.flags=be32(raw);aobj.end_frame=scalar(raw+4);
    u32 fo=be32(raw+8);raw=span(body,size,fo,20);
    if(!fo||be32(raw)||raw[12]!=40||raw[15])native_fail("unsupported fireball animation event track");
    track.length=be32(raw+4);track.startframe=scalar(raw+8);track.type=raw[12];track.frac_value=raw[13];track.frac_slope=raw[14];
    track.ad=(u8*)span(body,size,be32(raw+16),track.length);
    aobj.fobjdesc=&track;animation.aobjdesc=&aobj;states.x0_itemStateDesc[0].x0_anim_joint=&animation;
    article=(Article){&attrs,special,NULL,&states,&model,NULL};ready=true;return &article;
}
bool native_mario_article_owns(const Article* value){return ready&&value==&article;}
HSD_GObj* native_original_Item_8026862C(SpawnItem*);
HSD_GObj* native_mario_spawn(SpawnItem* spawn)
{
    HSD_GObj* owner=spawn?spawn->x0_parent_gobj:NULL;
    Fighter* fp=owner&&ftLib_IsFighter(owner)?GET_FIGHTER(owner):NULL;
    if(!native_integrated_course||!ready||!fp||fp->kind!=Ft_Kind_Mario||fp->player_idx||spawn->kind!=It_Kind_Mario_Fire||spawn->hold_kind!=8||spawn->x4_parent_gobj2!=owner||spawn->x10||spawn->x48_ground_or_air!=GA_Air||spawn->x3C_damage||spawn->x40||!spawn->x44_flag.x0.b0||spawn->vel.x||spawn->vel.y||spawn->vel.z)native_fail("unsupported Mario fireball spawn state");
    HSD_GObj* result=native_original_Item_8026862C(spawn);if(!result)return NULL;
    Item* ip=result->user_data;
    if(!ip||ip->owner!=owner||ip->xC4_article_data!=&article||ip->xBC_itemStateContainer!=it_803F6788||ip->xAC8_hurtboxNum||ip->x374_dynamicBonesNum)native_fail("original Mario fireball constructor state changed");
    return result;
}

/* The fireball's single animated state; Item_80268E5C runs unchanged. */
void native_mario_animation(HSD_GObj* object,s32 state,Item_StateChangeFlags flags)
{
    Item* ip=object->user_data;
    if(state||flags!=ITEM_ANIM_UPDATE||!native_mario_article_owns(ip->xC4_article_data)||ip->xBC_itemStateContainer!=it_803F6788)native_fail("unsupported fireball animation state");
    native_original_Item_80268E5C(object,state,flags);
}
