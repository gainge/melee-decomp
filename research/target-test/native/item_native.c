/* Reached ItCo.usd fields and original Mato table identities on 64-bit host. */
#include "host.h"
#include "package.h"
#include "projectile_native.h"
#include "native_fighter.h"
#include <string.h>
#include <stdio.h>
#include <melee/it/item.h>
#include <melee/it/itdraw.h>
#include <melee/it/itCommonItems.h>
#include <melee/it/it_3F14.h>
#include <melee/it/it_3F2F.h>
#include <melee/it/itspawn.h>
#include <melee/it/kinds/itmato.h>
#include <melee/it/itzako.h>
#include <melee/it/it_2725.h>
#include <melee/it/iteffect.h>
#include <melee/it/kinds/types.h>
#include <melee/gm/gmvs.h>
#include <melee/gm/gmmain_lib.h>
#include <melee/gm/types.h>
#include <melee/lb/lblanguage.h>
#include <melee/lb/types.h>
#include <melee/ef/efasync.h>
#include <sysdolphin/baselib/gobjplink.h>
#include <sysdolphin/baselib/random.h>

char it_803F1ED8[]="ItCo.dat";
char it_803F1EE4[]="ItCo.usd";
char it_803F1EF0[]="itPublicData";
it_804D6D40_t* it_804D6D40;
Article** it_804D6D30;
ItemCommonData* it_804D6D28;
Article** it_804D6D24;
it_804D6D20_t* it_804D6D20;
u8 it_804D6D1C[4];u32 it_804D6D18,it_804D6D14,it_804D6D10;
/* Original bounded item damage log, src/melee/it/it_3F14.c:843. */
DamageLogEntry it_804A0E70[15];
s32 it_804D6D0C,it_804D6D08;
Fighter_804D653C_t* it_804D6D04;
s8 it_804D6D00;
static struct gmm_x0 language_storage={.language=LANG_US,.thing={.save_data={.x1CB0={.saved_language=LANG_US}}}};
struct gmm_x0* gmMainLib_804D3EE0=&language_storage;
static ItemCommonData common;
static it_804D6D40_t common_extra;
static Fighter_804D653C_t colanim_zero;
/* Integrated courses decode the whole item colour table (row 0 is null; the
 * table ends at the first later row without a relocated script pointer);
 * course items apply its rows on spawn (Item_8026862C, row 3). */
static Fighter_804D653C_t colour_rows[16];
void native_colour_image_init(const uint8_t*, uint32_t);
CmdUnion* native_colour_decode(const uint8_t*, uint32_t);
static it_804D6D20_t public_data;
static Article* character_articles[It_PKind_Start-It_Kind_Kuriboh];
/* Common items (It_Kind_Item_End starts the monsters): only course items are
 * converted; item.c reaches no other common kind. */
static Article* common_articles[It_Kind_Kuriboh];
static Article random_pokemon_article;
static ItemStateArray random_pokemon_states;
static ItemModelDesc random_pokemon_model;
static ItHurtBoneList random_pokemon_hurt;
static ItHurtBoneDesc random_pokemon_hurt_desc;
static bool ready;
void native_startup_aux_package(const unsigned char**,const unsigned char*);

_Static_assert(It_Kind_Mato-It_Kind_Old_Kuri==1,"Mato stage table index changed");
struct sdata_ItemGXLink it_803F4CA8[30]={[1]={it_8026EECC}};
struct ItemLogicTable it_803F4D20[30]={[1]={
    it_803F83E0,it_802D84F8,it_2725_Logic9_Destroyed,
    NULL,NULL,NULL,NULL,it_802D85F4,NULL,NULL,NULL,NULL,NULL,NULL,NULL,
}};

static unsigned be32(const unsigned char* p)
{return (unsigned)p[0]<<24|(unsigned)p[1]<<16|(unsigned)p[2]<<8|p[3];}
void native_item_common_package(const unsigned char** cursor,const unsigned char* end)
{
    const unsigned char* p=*cursor;
    if((size_t)(end-p)<24 || memcmp(p,"BTTITC1\0",8))native_fail("invalid item common footer");
    p+=8;unsigned full=read_u32(&p,end),size=read_u32(&p,end),count=read_u32(&p,end);
    unsigned root=read_u32(&p,end);
    /* prepare_stage.py: the legacy prefix, or the whole body for integrated
     * courses. Course items convert only from the whole body. */
    bool whole=size==full;
    if(full!=2796232 || size!=(whole?full:48144) || count!=(whole?44204:1234) || root!=16688 ||
       (size_t)(end-p)<size+4*count)native_fail("invalid ItCo common package bounds");
    const unsigned char* reloc=p; p+=4*count;
    const unsigned char* body=p;p+=size;*cursor=p;
    unsigned expected[6]={764,16044,20168,47928,48116,1424};
    for(unsigned i=0;i<count;++i) {
        const unsigned char* entry=reloc+4*i;unsigned slot=(unsigned)entry[0]|(unsigned)entry[1]<<8|(unsigned)entry[2]<<16|(unsigned)entry[3]<<24;
        unsigned previous=0;
        if(i) {const unsigned char* q=reloc+4*(i-1);previous=(unsigned)q[0]|(unsigned)q[1]<<8|(unsigned)q[2]<<16|(unsigned)q[3]<<24;}
        if(slot>size-4 || (slot&3) || (i && slot<=previous) || be32(body+slot)>=full)
            native_fail("invalid ItCo relocation");
        if(slot>=764 && slot<764+0x160)native_fail("unexpected pointer in ItemCommonData");
    }
    for(unsigned i=0;i<6;++i) {
        bool found=false;
        for(unsigned j=0;j<count;++j) {
            const unsigned char* r=reloc+4*j;unsigned slot=(unsigned)r[0]|(unsigned)r[1]<<8|(unsigned)r[2]<<16|(unsigned)r[3]<<24;
            if(slot==root+4*i)found=true;
        }
        if(!found || be32(body+root+4*i)!=expected[i])
            native_fail("ItCo public pointer table identity changed");
    }
    _Static_assert(sizeof(ItemCommonData)==0x160,"item common scalar layout changed");
    for(unsigned i=0;i<sizeof(common);i+=4) {
        unsigned bits=be32(body+764+i);memcpy((unsigned char*)&common+i,&bits,4);
    }
    common.x48_byte=body[764+0x48];
    if(common.x30_lifetime!=1400 || !isfinite(common.x4C_float) ||
       common.x4C_float<=0.f || !isfinite(common.x6C_float) ||
       !isfinite(common.xF4) || common.xF4<0.f)
        native_fail("invalid ItCo lifetime/physics values");
    for(unsigned i=0;i<sizeof(common_extra);i+=4) {
        unsigned bits=be32(body+48116+i);memcpy((unsigned char*)&common_extra+i,&bits,4);
        float value;memcpy(&value,&bits,4);
        if(!isfinite(value))native_fail("nonfinite ItCo extra common field");
    }
    if(be32(body+1424) || be32(body+1428))native_fail("unsupported ItCo colanim zero row");
    /* Only row0 is reached by source Mato state -1; all other color command
     * graphs and non-Mato Article arrays remain opaque and guarded. */
    for(unsigned i=0;i<ARRAY_SIZE(character_articles);++i) {
        unsigned slot=20168+4*i,value=be32(body+slot);bool found=false;
        for(unsigned j=0;j<count;++j) {const unsigned char* q=reloc+4*j;
            unsigned entry=(unsigned)q[0]|(unsigned)q[1]<<8|(unsigned)q[2]<<16|(unsigned)q[3]<<24;
            if(entry==slot)found=true;
        }
        if((value && !found) || (found && value>=size))
            native_fail("invalid ItCo character Article pointer");
        character_articles[i]=found?(Article*)(body+value):NULL;
    }
    if(character_articles[82-It_Kind_Kuriboh] || character_articles[91-It_Kind_Kuriboh] ||
       character_articles[92-It_Kind_Kuriboh] ||
       character_articles[0]!=(Article*)(body+19040) ||
       character_articles[It_PKind_Random-It_Kind_Kuriboh]!=(Article*)(body+19936))
        native_fail("ItCo initial character registry identities changed");
    unsigned required_relocs[4]={19944,19948,19952,19932};
    for(unsigned i=0;i<4;++i) {
        bool found=false;
        for(unsigned j=0;j<count;++j) {const unsigned char* q=reloc+4*j;
            unsigned entry=(unsigned)q[0]|(unsigned)q[1]<<8|(unsigned)q[2]<<16|(unsigned)q[3]<<24;
            if(entry==required_relocs[i])found=true;
        }
        if(!found)native_fail("RandomPokemon descriptor missing relocation");
    }
    for(unsigned j=0;j<count;++j) {const unsigned char* q=reloc+4*j;
        unsigned entry=(unsigned)q[0]|(unsigned)q[1]<<8|(unsigned)q[2]<<16|(unsigned)q[3]<<24;
        if(((entry>=19560 && entry<19704) || (entry>=19896 && entry<19960)) &&
           entry!=19932 && entry!=19944 && entry!=19948 && entry!=19952)
            native_fail("unexpected RandomPokemon graph relocation");
    }
    unsigned random_offsets[6]={0,0,19928,19576,19560,0};
    for(unsigned i=0;i<6;++i)if(be32(body+19936+4*i)!=random_offsets[i])
        native_fail("unsupported RandomPokemon Article descriptor");
    for(unsigned i=0;i<128;i+=4)if(be32(body+19576+i))
        native_fail("unsupported initial RandomPokemon state graph");
    if(be32(body+19928)!=1 || be32(body+19932)!=19896 ||
       be32(body+19560) || be32(body+19564)!=1 || be32(body+19568) || be32(body+19572))
        native_fail("unsupported initial RandomPokemon model/hurt graph");
    for(unsigned off=0;off<32;off+=4) {
        unsigned bits=be32(body+19896+off);
        if(bits!=(off==28?0x3f800000u:0))native_fail("unsupported RandomPokemon hurt capsule");
        memcpy((unsigned char*)&random_pokemon_hurt_desc+off,&bits,4);
    }
    random_pokemon_hurt=(ItHurtBoneList){1,&random_pokemon_hurt_desc};
    random_pokemon_model.x4_bone_count=1;
    random_pokemon_article=(Article){NULL,NULL,&random_pokemon_hurt,&random_pokemon_states,&random_pokemon_model,NULL};
    character_articles[It_PKind_Random-It_Kind_Kuriboh]=&random_pokemon_article;
    for(int kind=0;kind<(int)ARRAY_SIZE(common_articles);++kind) {
        if(!whole || !native_integrated_course || !native_course_item(kind))continue;
        const NativeArticle* item=native_article_for_item(kind);
        unsigned slot=16044+4*kind,value=be32(body+slot);bool found=false;
        for(unsigned j=0;j<count;++j) {const unsigned char* q=reloc+4*j;
            unsigned entry=(unsigned)q[0]|(unsigned)q[1]<<8|(unsigned)q[2]<<16|(unsigned)q[3]<<24;
            if(entry==slot)found=true;
        }
        if(!item || !item->converter || !found || value>=size)
            native_fail("invalid ItCo course item Article");
        common_articles[kind]=item->converter(body,size,value);
    }
    Fighter_804D653C_t* colour_table=&colanim_zero;
    if(whole && native_integrated_course) {
        native_colour_image_init(body,size);
        unsigned rows=1;
        for(;rows<ARRAY_SIZE(colour_rows);++rows) {
            unsigned slot=1424+8*rows;bool found=false;
            for(unsigned j=0;j<count;++j) {const unsigned char* q=reloc+4*j;
                unsigned entry=(unsigned)q[0]|(unsigned)q[1]<<8|(unsigned)q[2]<<16|(unsigned)q[3]<<24;
                if(entry==slot)found=true;
            }
            if(!found)break;
            colour_rows[rows].unk=native_colour_decode(body,be32(body+slot));
            colour_rows[rows].unk4=body[slot+4];colour_rows[rows].unk5=body[slot+5];
        }
        if(rows==ARRAY_SIZE(colour_rows))native_fail("unbounded ItCo colour table");
        colour_table=colour_rows;
    }
    public_data=(it_804D6D20_t){&common,common_articles,
        character_articles,(Article**)(body+47928),&common_extra,colour_table};
    ready=true;
    native_startup_aux_package(cursor,end);
}
Article** native_item_character_registry(void)
{
    if(!ready)native_fail("character registry before real ItCo decode");
    return character_articles;
}
void native_original_Item_80268E5C(HSD_GObj*,s32,Item_StateChangeFlags);
void Item_80268E5C(HSD_GObj* object,s32 state,Item_StateChangeFlags flags)
{
    Item* ip=object?object->user_data:NULL;
    const NativeArticle* article=ip&&native_integrated_course?native_article_for_item(ip->kind):NULL;
    if(article&&article->animation){article->animation(object,state,flags);return;}
    if(!ip || ip->kind!=It_Kind_Mato || state!=0 || flags!=ITEM_ANIM_UPDATE ||
       ip->xBC_itemStateContainer!=it_803F83E0 || it_803F83E0[0].anim_id!=-1)
        native_fail("unsupported item state/animation graph");
    native_original_Item_80268E5C(object,state,flags);
}
bool native_item_archive(const char* filename,void* output,const char* symbol)
{
    if(!ready || strcmp(filename,"ItCo.usd") || !symbol || strcmp(symbol,"itPublicData") ||
       output!=&it_804D6D20 || it_804D6D20)
        native_fail("unsupported ItCo typed archive request");
    *(it_804D6D20_t**)output=&public_data;return true;
}
void native_item_startup(void)
{
    if(!ready || gm_GetStartMeleeRules()->item_freq!=-1 ||
       HSD_GObjPLinkHead[HSD_GOBJ_PLINK_FIGHTER])native_fail("invalid pre-fighter item startup order");
    unsigned before=*HSD_RandSeedPtr;
    Item_80266F70();Item_80266FCC();it_8026D018();
    if(it_804D6D28!=&common || it_804D6D04!=public_data.x14 ||
       *HSD_RandSeedPtr!=before || HSD_GObjPLinkHead[7] ||
       Item_804A0C64.x3C || it_804D6D10 || it_804D6D14!=1)
        native_fail("original item startup state/RNG changed");
}
