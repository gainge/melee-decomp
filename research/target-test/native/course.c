/* Typed 64-bit GrTPc archive adapter for original target-stage initialization.
 * The archive body remains provenance/stream storage, never a host pointer tree. */
#include "host.h"
#include "runtime_setup.h"
#include <sysdolphin/baselib/spline.h>
#include "projectile_native.h"
#include "native_fighter.h"
#include "package.h"
#include <stdio.h>
#include <string.h>
#include <stdarg.h>
#include <melee/gr/ground.h>
#include <melee/lb/lb_00F9.h>
#include <melee/gr/stage.h>
#include <melee/gm/gmvs.h>
#include <melee/pl/player.h>
#include <melee/ft/ftdevice.h>
#include <melee/gm/gmscene.h>
#include <melee/mp/mpcoll.h>
#include <sysdolphin/baselib/archive.h>
#include <melee/gr/grdatfiles.h>
#include <melee/gr/granime.h>
#include <melee/it/it_3F14.h>
#include <melee/it/it_26B1.h>
#include <melee/it/item.h>
#include <melee/it/types.h>
#include <melee/it/kinds/itmato.h>
#include <melee/it/it_3F2F.h>
#include <melee/mp/types.h>
#include <melee/mp/mplib.h>
#include <sysdolphin/baselib/aobj.h>
#include <sysdolphin/baselib/fobj.h>
#include <sysdolphin/baselib/mobj.h>
#include <sysdolphin/baselib/jobj.h>
#include <sysdolphin/baselib/id.h>
#include <sysdolphin/baselib/gobjproc.h>
#include <sysdolphin/baselib/gobjplink.h>
#include <sysdolphin/baselib/random.h>
#include <melee/lb/lb_00B0.h>

extern StageData grTPc_StageData;
extern CollJoint* groundCollJoint;
void native_course_source_prepare(void);
void native_item_common_package(const unsigned char**,const unsigned char*);
void native_course_rules_prepare(void);
void native_item_startup(void);
Article** native_item_character_registry(void);
HSD_GObj* native_original_Item_8026862C(SpawnItem*);
UnkArchiveStruct* native_original_grDatFiles_GetArchive(void);
UnkArchiveStruct* native_original_grDatFiles_801C6330(int);
void native_course_callback_prepare(void);
void native_scene_stage_scalar_prepare(void);
void mpLib_800587FC(HSD_GObj*);
u64 native_startup_tick_period_value(void);
static const unsigned char *body, *relocs;
static unsigned body_size, reloc_count, map_head;
enum { COURSE_MODELS=3, COURSE_TREE_LIMIT=256, COURSE_REF_MODEL=3 };
/* At most one track per joint animation type on each joint of a map object
 * (Ganondorf's course animates the most); the bound also stops a cyclic list. */
enum { COURSE_TRACK_LIMIT=COURSE_TREE_LIMIT*HSD_A_J_BRANCH };
/* A map object's joint and material animation tables are NULL-terminated
 * lists of trees; a course picks one by index (grAnime_801C7C1C's arg4: the
 * Ice Climbers' course binds material set 1 to one joint). */
enum { COURSE_ANIM_SETS=4 };
static HSD_Joint models[4][COURSE_TREE_LIMIT];
static unsigned model_count[4], model_offsets[4][COURSE_TREE_LIMIT];
static HSD_AnimJoint animations[3][COURSE_ANIM_SETS][COURSE_TREE_LIMIT];
static HSD_AObjDesc aobjs[3][COURSE_ANIM_SETS][COURSE_TREE_LIMIT];
static HSD_FObjDesc tracks[3][COURSE_ANIM_SETS][COURSE_TRACK_LIMIT];
static unsigned anim_count[3][COURSE_ANIM_SETS], anim_offsets[3][COURSE_ANIM_SETS][COURSE_TREE_LIMIT],
    track_count[3][COURSE_ANIM_SETS], display_count;
static HSD_AnimJoint* animation_tables[3][COURSE_ANIM_SETS+1];
static HSD_MatAnimJoint matanims[COURSE_ANIM_SETS*COURSE_TREE_LIMIT];
static HSD_MatAnimJoint* matanim_table[COURSE_ANIM_SETS+1];
static unsigned matanim_count;
static unsigned matanim_offsets[COURSE_ANIM_SETS*COURSE_TREE_LIMIT];
static unsigned char loop_flags[3][COURSE_ANIM_SETS];
static unsigned anim_sets[3], material_sets[3];
static GrJoint bindings[3][256];
static s16 render_joints[3][16];
static unsigned mapping_models[2], yaku_offset;
static HSD_Spline splines[16];
static Vec3 spline_points[16][256];
static float spline_lengths[16][256];
static unsigned spline_count;
static struct { void* joint; s16* pairs; s32 pair_count; } mappings[2];
static s16 semantic_pairs[2][42];
static struct UnkStageDat_x8_t objects[3];
static UnkStageDat map_data;
static UnkArchiveStruct archive;
static GroundParam param;
static StageParam source_stage_param;
static MapCollData* integrated_collision;
static HSD_Archive course_archive_identity;
static void* source_ald_yaku[3];
/* yakumono_param of courses with damaging surfaces: hit records by collision
 * line kind, which the course's on_touch_line callback hands to
 * ftCo_800C0B20. Falco's has four (floor, ceiling, right wall, left wall),
 * Ganondorf's three (no floor), Mewtwo's four for each of two collision
 * joints (grTMewtwo_802224B4); the archive stores no count, so the record
 * pointers run until the first unrelocated word. Pointers are host-width here. */
enum { YAKU_HIT_COUNT = 8 };
/* ftColl_8007A06C reads kb_angle through a HitCapsule* for every log entry,
 * including these records (offset 0x20 is the record's sfx_kind on both the
 * GameCube and the host); each record is aligned as a HitCapsule. */
static struct { lbColl_80008D30_arg1 hit; } __attribute__((aligned(_Alignof(HitCapsule))))
    yaku_hits[YAKU_HIT_COUNT];
_Static_assert(offsetof(HitCapsule, kb_angle) == offsetof(lbColl_80008D30_arg1, sfx_kind),
               "stage hit record pun on HitCapsule.kb_angle changed");
static void* yaku_param[YAKU_HIT_COUNT];
static struct GroundItemData item;
static Article mato_article;
static ItemAttr mato_attr;
static ItemModelDesc mato_model;
static HSD_Joint mato_joint;
static HSD_GObj* targets[10];
static float target_facings[10];
/* Creation serials: course objects created before the targets (the Ice
 * Climbers' blocks) take the first ones. */
static int target_serials[10];
static unsigned targets_created;
static ItHurtBoneList mato_hurtlist;
static ItHurtBoneDesc mato_hurt;
static ItemStateArray mato_states;
static const unsigned char* mato_special;
static struct GroundItemData* items[2];
Article* it_804A0F60[30];
static unsigned initial_seed;
static bool ready, active;
/* Virtual stage (virtual_stage.py): the host's semantic joints named here take
 * these world positions; checked against the live tree once it exists. */
static bool virtual_course;
static unsigned virtual_count, virtual_slot[16];
static Vec3 virtual_position[16];

static unsigned be32(const unsigned char* p)
{
    return (unsigned)p[0] << 24 | (unsigned)p[1] << 16 |
           (unsigned)p[2] << 8 | p[3];
}
static unsigned be16(const unsigned char* p) { return p[0] << 8 | p[1]; }
static const unsigned char* span(unsigned offset, unsigned bytes)
{
    if (offset > body_size || bytes > body_size - offset)
        native_fail("course archive span outside body");
    return body + offset;
}
static unsigned word(unsigned slot) { return be32(span(slot, 4)); }
static bool relocated(unsigned slot)
{
    for (unsigned i = 0; i < reloc_count; ++i)
        if (be32(relocs + i * 4) == slot) return true;
    return false;
}
static unsigned ptr(unsigned slot, bool required)
{
    unsigned value = word(slot);
    if (!relocated(slot)) {
        if (required || value) native_fail("course pointer missing relocation");
        return UINT32_MAX;
    }
    if (value >= body_size) native_fail("course relocated pointer outside body");
    return value;
}
static float scalar(unsigned slot)
{
    unsigned bits = word(slot); float value;
    memcpy(&value, &bits, 4);
    if (!isfinite(value)) native_fail("nonfinite course descriptor scalar");
    return value;
}
static HSD_Joint* model(unsigned id, unsigned offset)
{
    if (offset == UINT32_MAX) return NULL;
    if (model_count[id] >= COURSE_TREE_LIMIT) native_fail("course model exceeds joint bound");
    for (unsigned i = 0; i < model_count[id]; ++i)
        if (model_offsets[id][i] == offset)
            native_fail("cyclic course model descriptor");
    span(offset, 64);
    unsigned i = model_count[id]++;
    model_offsets[id][i] = offset;
    HSD_Joint* joint = &models[id][i];
    if (word(offset) || ptr(offset + 56, false) != UINT32_MAX ||
        ptr(offset + 60, false) != UINT32_MAX)
        native_fail("unsupported course joint class/RObj/bind descriptor");
    joint->flags = word(offset + 4);
    if (joint->flags & (JOBJ_INSTANCE | JOBJ_PTCL))
        native_fail("unsupported course instance/particle joint");
    if(joint->flags & JOBJ_SPLINE){
        unsigned at=ptr(offset+16,true),n=spline_count++;
        if(n>=16)native_fail("excessive course spline references");
        span(at,24);
        HSD_Spline* spline=&splines[n];
        spline->type=span(at,1)[0];spline->numcv=(s16)be16(span(at+2,2));
        if(spline->type!=0 || spline->numcv<2 || spline->numcv>256 ||
           ptr(at+20,false)!=UINT32_MAX)native_fail("unsupported course spline representation");
        spline->tension=scalar(at+4);spline->totalLength=scalar(at+12);
        if(spline->totalLength<=0.f)native_fail("invalid course spline length");
        unsigned cv=ptr(at+8,true),lengths=ptr(at+16,true);
        spline->cv=spline_points[n];spline->segLength=spline_lengths[n];
        for(unsigned k=0;k<spline->numcv;++k){
            spline->cv[k]=(Vec3){scalar(cv+12*k),scalar(cv+12*k+4),scalar(cv+12*k+8)};
            spline->segLength[k]=scalar(lengths+4*k);
            if(spline->segLength[k]<0.f || spline->segLength[k]>1.f ||
               (k&&spline->segLength[k]<spline->segLength[k-1]))native_fail("invalid course spline parameter table");
        }
        if(spline->segLength[0]!=0.f||spline->segLength[spline->numcv-1]!=1.f)
            native_fail("invalid course spline endpoints");
        joint->u.spline=spline;
    }else if (ptr(offset + 16, false) != UINT32_MAX) ++display_count;
    joint->rotation = (Vec3){scalar(offset+20),scalar(offset+24),scalar(offset+28)};
    joint->scale = (Vec3){scalar(offset+32),scalar(offset+36),scalar(offset+40)};
    joint->position = (Vec3){scalar(offset+44),scalar(offset+48),scalar(offset+52)};
    if (!joint->scale.x || !joint->scale.y || !joint->scale.z)
        native_fail("zero course joint scale");
    joint->child = model(id, ptr(offset + 8, false));
    joint->next = model(id, ptr(offset + 12, false));
    return joint;
}
static HSD_AnimJoint* animation(unsigned id, unsigned set, unsigned offset)
{
    if (offset == UINT32_MAX) return NULL;
    if (anim_count[id][set] >= model_count[id]) native_fail("course animation exceeds model tree");
    unsigned i = anim_count[id][set]++;
    anim_offsets[id][set][i]=offset;
    span(offset, 20);
    HSD_AnimJoint* anim = &animations[id][set][i];
    if (ptr(offset + 12, false) != UINT32_MAX)
        native_fail("unsupported course RObj animation descriptor");
    anim->flags = word(offset + 16);
    unsigned a = ptr(offset + 8, false);
    if (a != UINT32_MAX) {
        span(a, 16);
        HSD_AObjDesc* desc = &aobjs[id][set][i];
        anim->aobjdesc = desc;
        desc->flags = word(a);
        desc->end_frame = scalar(a + 4);
        if (desc->end_frame <= 0 || desc->end_frame > 10000)
            native_fail("unsupported course AObj duration/ID");
        unsigned reference=ptr(a+12,false);
        if(reference!=UINT32_MAX){
            for(unsigned owner=0;owner<4;++owner)for(unsigned j=0;j<model_count[owner];++j)
                if(model_offsets[owner][j]==reference)desc->obj_id=&models[owner][j];
            if(!desc->obj_id)desc->obj_id=model(COURSE_REF_MODEL,reference);
        }
        unsigned f = ptr(a + 8, false);
        HSD_FObjDesc** tail = &desc->fobjdesc;
        while (f != UINT32_MAX) {
            if (track_count[id][set] >= COURSE_TRACK_LIMIT) native_fail("cyclic/excessive course tracks");
            span(f, 20);
            HSD_FObjDesc* track = &tracks[id][set][track_count[id][set]++];
            *tail = track; tail = &track->next;
            track->length = word(f + 4);
            track->startframe = scalar(f + 8);
            const unsigned char* formats = span(f + 12, 4);
            track->type=formats[0];track->frac_value=formats[1];
            track->frac_slope=formats[2];track->dummy0=formats[3];
            unsigned stream = ptr(f + 16, true);
            if (!track->length || track->length > 4096 ||
                track->startframe < -32768 || track->startframe > 32767 ||
                track->dummy0 || track->type < HSD_A_J_ROTX || track->type > HSD_A_J_BRANCH)
                native_fail("unsupported course track descriptor");
            /* The start frame is the FObj's s16 offset; the Ice Climbers' course
             * starts tracks before frame 0. NODE/BRANCH tracks (Falco's course)
             * hide joints; mpLib disables a hidden collision joint's lines, so
             * they are gameplay. */
            track->ad = (u8*) span(stream, track->length);
            validate_stream(track->ad, track->length, track->frac_value, track->frac_slope);
            f = ptr(f, false);
        }
    }
    anim->child = animation(id, set, ptr(offset, false));
    anim->next = animation(id, set, ptr(offset + 4, false));
    return anim;
}
static HSD_MatAnimJoint* material(unsigned offset)
{
    if (offset == UINT32_MAX) return NULL;
    if (matanim_count >= COURSE_ANIM_SETS*COURSE_TREE_LIMIT) native_fail("excessive course material topology");
    for (unsigned j=0;j<matanim_count;++j)
        if(matanim_offsets[j]==offset) native_fail("cyclic course material topology");
    unsigned i=matanim_count++;matanim_offsets[i]=offset;span(offset,12);
    HSD_MatAnimJoint* mat=&matanims[i];
    /* Preserve typed topology. Material animation is omitted with absent DObjs;
     * original HSD_DObjAddAnimAll returns on NULL before reading its descriptor. */
    (void)ptr(offset+8,false);
    mat->child=material(ptr(offset,false));mat->next=material(ptr(offset+4,false));
    return mat;
}
void native_course_package(const unsigned char** cursor, const unsigned char* end)
{
    const unsigned char* p=*cursor;
    bool extended=(size_t)(end-p)>=8&&!memcmp(p,"BTTCOR2\0",8);
    if ((size_t)(end-p)<28 || (!extended&&memcmp(p,"BTTCOR1\0",8)))
        native_fail("invalid course archive footer");
    p+=8;map_head=read_u32(&p,end);body_size=read_u32(&p,end);
    reloc_count=read_u32(&p,end);
    unsigned param_offset=read_u32(&p,end),items_offset=read_u32(&p,end);
    unsigned ald_offset=extended?read_u32(&p,end):67944;
    yaku_offset=extended?read_u32(&p,end):67912;
    if ((!extended&&(map_head!=416||body_size!=198080)) ||
        body_size<16 || body_size>4*1024*1024 || map_head>body_size-16 || reloc_count>8192 ||
        (size_t)(end-p)<body_size+4*reloc_count)
        native_fail("unsupported course archive layout");
    /* Package relocation words are LE; normalize a bounded BE lookup copy. */
    static unsigned char reloc_storage[8192*4];
    relocs=reloc_storage;
    for(unsigned i=0;i<reloc_count;++i) {
        unsigned slot=read_u32(&p,end);
        if(slot>body_size-4 || (slot&3)) native_fail("invalid course relocation slot");
        for(unsigned j=0;j<i;++j)
            if(be32(relocs+4*j)==slot) native_fail("duplicate course relocation slot");
        reloc_storage[4*i]=slot>>24;reloc_storage[4*i+1]=slot>>16;
        reloc_storage[4*i+2]=slot>>8;reloc_storage[4*i+3]=slot;
    }
    body=p;p+=body_size;*cursor=p;
    unsigned mapping_offset=ptr(map_head,true),object_offset=ptr(map_head+8,true);
    if(word(map_head+4)!=2 || word(map_head+12)!=3)
        native_fail("course mapping/object counts changed");
    for(unsigned id=0;id<3;++id)objects[id].joint=model(id,ptr(object_offset+52*id,true));
    for(unsigned id=0;id<3;++id) {
        unsigned row=object_offset+52*id;
        span(row,52);
        unsigned table=ptr(row+4,false);
        if(table!=UINT32_MAX) {
            objects[id].anims=animation_tables[id];
            unsigned set=0;
            for(;relocated(table+4*set);++set) {
                if(set==COURSE_ANIM_SETS)native_fail("excessive course animation sets");
                animation_tables[id][set]=animation(id,set,ptr(table+4*set,true));
                if(anim_count[id][set]!=model_count[id])
                    native_fail("course animation topology count changed");
                for(unsigned j=0;j<model_count[id];++j) {
                    HSD_Joint* model_node=&models[id][j];
                    HSD_AnimJoint* anim_node=&animations[id][set][j];
                    int mc=model_node->child?model_node->child-models[id]:-1;
                    int mn=model_node->next?model_node->next-models[id]:-1;
                    int ac=anim_node->child?anim_node->child-animations[id][set]:-1;
                    int an=anim_node->next?anim_node->next-animations[id][set]:-1;
                    if(mc!=ac || mn!=an)
                        native_fail("course animation/model topology mismatch");
                }
            }
            if(!set || word(table+4*set))native_fail("unterminated course animation table");
            anim_sets[id]=set;
        }
        table=ptr(row+8,false);
        if(table!=UINT32_MAX) {
            if(id!=2) native_fail("unexpected course material animation map");
            objects[id].matanims=matanim_table;
            unsigned set=0;
            for(;relocated(table+4*set);++set) {
                if(set==COURSE_ANIM_SETS)native_fail("excessive course material animation sets");
                matanim_table[set]=material(ptr(table+4*set,true));
            }
            if(!set || word(table+4*set))native_fail("unterminated course material animation table");
            material_sets[id]=set;
        }
        /* x14 has no reader in the original (GrTPe.dat's object 2 sets it);
         * it stays unset like the presentation descriptors below. */
        if(ptr(row+12,false)!=UINT32_MAX)
            native_fail("unsupported course shape animation data");
        /* x2C/x30 list joint depths whose DObj materials Ground_GetStageGObj marks
         * (lb_8000F9F8, a render-mode bit; GrTNs.dat object 2). Display only,
         * but decoded so the original loop runs over the same joint walk. */
        unsigned depths=ptr(row+44,false),depth_count=word(row+48);
        if(depth_count>16 || (depth_count&&depths==UINT32_MAX) || (!depth_count&&depths!=UINT32_MAX))
            native_fail("unsupported course render joint list");
        for(unsigned j=0;j<depth_count;++j) {
            render_joints[id][j]=(s16)be16(span(depths+2*j,2));
            if(render_joints[id][j]<0 || render_joints[id][j]>=model_count[id])
                native_fail("invalid course render joint depth");
        }
        objects[id].x2C=depth_count?render_joints[id]:NULL;objects[id].x30=(int)depth_count;
        /* x10/x18/x1C are presentation descriptors; original callback flags
         * take no camera branch. Keep their raw provenance in body, not pointers. */
        unsigned list=ptr(row+32,false),count=word(row+36);
        if(count>256 || (count&&list==UINT32_MAX)) native_fail("invalid course collision binding count");
        objects[id].unk24=count;
        if(count) {
            objects[id].unk20=bindings[id];
            for(unsigned j=0;j<count;++j) {
                const unsigned char* entry=span(list+6*j,6);
                bindings[id][j]=(GrJoint){(s16)be16(entry),(s16)be16(entry+2),(s16)be16(entry+4)};
                if(bindings[id][j].x<0 || bindings[id][j].x>=256 || bindings[id][j].y!=-1 || bindings[id][j].z<0 || bindings[id][j].z>=model_count[id])
                    native_fail("invalid course collision joint mapping");
            }
        }
        unsigned loop=ptr(row+40,false);
        if(loop!=UINT32_MAX) {
            /* One loop flag per animation set (grAnime_801C7C1C reads x28[set]). */
            unsigned sets=anim_sets[id]>material_sets[id]?anim_sets[id]:material_sets[id];
            if(!sets)native_fail("course loop flags without animation sets");
            const unsigned char* flags=span(loop,sets);
            for(unsigned set=0;set<sets;++set) {
                loop_flags[id][set]=flags[set];
                if(flags[set]>1 || (!set && flags[set]!=1)) native_fail("course animation loop flag changed");
            }
            objects[id].x28=loop_flags[id];
        }
    }
    unsigned seen[261]={0};
    for(unsigned m=0;m<2;++m) {
        unsigned row=mapping_offset+12*m,root=ptr(row,true),pairs=ptr(row+4,true);
        unsigned count=word(row+8),id=0;
        while(id<3&&root!=model_offsets[id][0])++id;
        if(id==3 || !count || count>21 ||
           (!extended&&(id!=(m?0u:2u)||count!=(m?7u:10u))))
            native_fail("course semantic mapping root/count changed");
        mapping_models[m]=id;
        mappings[m].joint=&models[id][0];mappings[m].pairs=semantic_pairs[m];
        mappings[m].pair_count=count;
        for(unsigned j=0;j<count;++j) {
            const unsigned char* pair=span(pairs+4*j,4);
            unsigned index=be16(pair),slot=be16(pair+2);
            if(index>=model_count[id] || slot>=261 || seen[slot]++)
                native_fail("invalid course semantic joint mapping");
            semantic_pairs[m][2*j]=index;semantic_pairs[m][2*j+1]=slot;
        }
    }
    if(scalar(param_offset)<=0.f)
        native_fail("course parameter/itemdata identity changed");
    param.y=scalar(param_offset);
    /* Prefix scalar offsets stay unchanged on 64-bit hosts; the pointer,
     * count and trailing colors require named-field assignment. */
    for(unsigned off=0;off<0xB0;off+=4) {
        unsigned bits=word(param_offset+off);memcpy((unsigned char*)&param+off,&bits,4);
    }
    param.x4=(s16)be16(span(param_offset+4,2));
    param.x8=(s16)be16(span(param_offset+8,2));param.xA=(s16)be16(span(param_offset+10,2));
    param.x2E=(s16)be16(span(param_offset+0x2E,2));param.x68=(s16)be16(span(param_offset+0x68,2));
    for(unsigned i=0;i<35;++i)param.x6A[i]=(s16)be16(span(param_offset+0x6A+2*i,2));
    if(word(param_offset+0x4C)>1)native_fail("invalid GroundParam fixed-camera flag");
    param.x4C_fixed_cam=word(param_offset+0x4C)!=0;
    unsigned stage_param=ptr(param_offset+0xB0,true);
    if(word(param_offset+0xB4)!=1 || word(stage_param)!=native_course_assets()->external_kind)
        native_fail("invalid GrTPc StageParam identity/count");
    for(unsigned off=0;off<0x14;off+=4) {
        unsigned bits=word(stage_param+off);memcpy((unsigned char*)&source_stage_param+off,&bits,4);
    }
    for(unsigned off=0x14;off<0x64;off+=2) {
        s16 value=be16(span(stage_param+off,2));memcpy((unsigned char*)&source_stage_param+off,&value,2);
    }
    param.stage_params=&source_stage_param;param.stage_param_count=1;
    memcpy(&param.xB8,span(param_offset+0xB8,36),36);
    for(unsigned i=0;i<sizeof((unsigned[]){0,0x18,0x1C,0x20,0x24,0x28,0x3C,0x40,0x44,0x48,0x50,0x54,0x58,0x5C,0x60,0x64})/4;++i)
        (void)scalar(param_offset+(unsigned[]){0,0x18,0x1C,0x20,0x24,0x28,0x3C,0x40,0x44,0x48,0x50,0x54,0x58,0x5C,0x60,0x64}[i]);
    unsigned record=ptr(items_offset,true);
    if(word(record)!=It_Kind_Mato || ptr(items_offset+4,false)!=UINT32_MAX ||
       (!extended&&(record!=70688||ptr(record+4,true)!=70664)))
        native_fail("course Mato article identity changed");
    item.unk0=word(record);items[0]=&item;
    unsigned article=ptr(record+4,true);
    unsigned attr=ptr(article,true),special=ptr(article+4,true),hurtlist=ptr(article+8,true);
    unsigned states=ptr(article+12,true),desc=ptr(article+16,true);
    if(ptr(article+20,false)!=UINT32_MAX)
        native_fail("unsupported Mato Article descriptor pointers");
    _Static_assert(sizeof(ItemAttr)==0x84,"ItemAttr scalar layout changed");
    for(unsigned i=4;i<sizeof(mato_attr);i+=4) {
        unsigned value=word(attr+i);memcpy((unsigned char*)&mato_attr+i,&value,4);
    }
    const unsigned char* flags=span(attr,4);
    mato_attr.x0_is_heavy=flags[0]>>7;mato_attr.x0_78=(flags[0]>>3)&15;
    mato_attr.x0_hold_kind=flags[0]&7;mato_attr.x1_1=flags[1]>>6;
    mato_attr.x1_3=(flags[1]>>5)&1;mato_attr.x1_4=(flags[1]>>4)&1;
    mato_attr.x1_5=(flags[1]>>3)&1;mato_attr.x1_67_cam_kind=(flags[1]>>1)&3;
    mato_attr.x1_8=flags[1]&1;mato_attr.x3=flags[2];
    if(flags[0]!=0xb1 || flags[1]!=0x58 || flags[2] || flags[3] ||
       !isfinite(mato_attr.x60_scale) || mato_attr.x60_scale<=0.f)
        native_fail("invalid Mato attribute flags/scale");
    if(!isfinite(mato_attr.xC_spin_speed))native_fail("nonfinite Mato spin speed");
    for(unsigned off=0x10;off<=0x60;off+=4)
        if(!isfinite(scalar(attr+off)))native_fail("nonfinite Mato physics attribute");
    /* Source right/left values are signed facing extents, not ordered X
     * coordinates. Mato's real x20 has right=-1 and left=+1. */
    if(mato_attr.x20.bottom>mato_attr.x20.top ||
       mato_attr.x40.bottom>mato_attr.x40.top)
        native_fail("invalid Mato ECB extents");
    unsigned joint=ptr(desc,true);
    if(word(desc+4) || word(desc+8) || word(desc+12) ||
       ptr(joint+8,false)!=UINT32_MAX || ptr(joint+12,false)!=UINT32_MAX ||
       ptr(joint+56,false)!=UINT32_MAX || ptr(joint+60,false)!=UINT32_MAX || word(joint))
        native_fail("unsupported Mato model/bone descriptor");
    mato_joint.flags=word(joint+4);
    if(mato_joint.flags&(JOBJ_INSTANCE|JOBJ_SPLINE))
        native_fail("unsupported Mato joint flags");
    (void)ptr(joint+16,true); /* one presentation DObj, explicitly omitted */
    mato_joint.rotation=(Vec3){scalar(joint+20),scalar(joint+24),scalar(joint+28)};
    mato_joint.scale=(Vec3){scalar(joint+32),scalar(joint+36),scalar(joint+40)};
    mato_joint.position=(Vec3){scalar(joint+44),scalar(joint+48),scalar(joint+52)};
    if(!mato_joint.scale.x || !mato_joint.scale.y || !mato_joint.scale.z)
        native_fail("zero Mato joint scale");
    mato_model.x0_joint=&mato_joint;
    if(word(hurtlist)!=1)native_fail("invalid Mato hurt capsule count");
    unsigned hurt=ptr(hurtlist+4,true);
    if(word(hurt))native_fail("invalid Mato hurt capsule bone");
    mato_hurt.bone_id=word(hurt);
    mato_hurt.a_offset=(Vec3){scalar(hurt+4),scalar(hurt+8),scalar(hurt+12)};
    mato_hurt.b_offset=(Vec3){scalar(hurt+16),scalar(hurt+20),scalar(hurt+24)};
    mato_hurt.scale=scalar(hurt+28);
    if(mato_hurt.scale<=0.f)native_fail("invalid Mato hurt capsule scale");
    mato_hurtlist.count=1;mato_hurtlist.descs=&mato_hurt;
    for(unsigned off=0;off<16;off+=4)
        if(ptr(states+off,false)!=UINT32_MAX)native_fail("unsupported Mato state asset graph/script");
    /* Initial source motion id -1 never indexes this one real NULL state row. */
    mato_special=span(special,4);(void)ptr(special,true);
    mato_article=(Article){&mato_attr,(void*)mato_special,&mato_hurtlist,
        &mato_states,&mato_model,NULL};
    item.unk4=&mato_article;
    native_item_common_package(cursor,end);
    map_data.unk0=mappings;map_data.unk4=2;map_data.unk8=objects;map_data.unkC=3;
    archive.unk4=&map_data;ready=true;
    if(ptr(ald_offset,false)!=UINT32_MAX || ptr(ald_offset+8,false)!=UINT32_MAX)
        native_fail("unsupported course ALDYakuAll metadata");
    if(word(yaku_offset)) {
        for(unsigned i=0;i<YAKU_HIT_COUNT && relocated(yaku_offset+4*i);++i) {
            unsigned record=ptr(yaku_offset+4*i,true);
            span(record,sizeof(lbColl_80008D30_arg1));
            lbColl_80008D30_arg1* hit=&yaku_hits[i].hit;
            hit->state=word(record);hit->damage=word(record+4);hit->kb_angle=(int)word(record+8);
            hit->unkC=word(record+12);hit->unk10=word(record+16);hit->unk14=word(record+20);
            hit->element=word(record+24);hit->sfx_severity=(int)word(record+28);
            hit->sfx_kind=(enum_t)word(record+32);
            if(hit->damage>999 || hit->kb_angle<0 || hit->kb_angle>361)
                native_fail("invalid course yakumono hit record");
            yaku_param[i]=hit;
        }
        if(relocated(yaku_offset+4*YAKU_HIT_COUNT))
            native_fail("course yakumono hit records exceed native capacity");
    }
    source_ald_yaku[1]=(void*)span(ptr(ald_offset+4,true),28);
}
/* Descriptor flags that leave HSD_JObjMakeMatrix's translation alone: classical
 * scaling (unit along these chains) and the render-only root bits. */
enum { COURSE_TRANSLATION_SAFE_FLAGS = JOBJ_CLASSICAL_SCALE | JOBJ_ROOT_MASK };
void native_course_virtual_prepare(unsigned count, const unsigned* slots, const Vec3* positions)
{
    if(!native_integrated_course || !ready || active || !count || count>16)
        native_fail("virtual stage override outside package load");
    /* Ground_801C34AC binds semantic slots to the loaded tree's joints in
     * preorder, the order models[id][] holds them; under ancestors with identity
     * rotation and unit scale a joint's world origin is the chain's summed
     * translations (prepare_stage.py's reasoning), so the own translation
     * becomes the requested position less its ancestors'. */
    int parent[COURSE_MODELS][COURSE_TREE_LIMIT];
    for(unsigned id=0;id<COURSE_MODELS;++id){
        parent[id][0]=-1;
        for(unsigned i=0;i<model_count[id];++i){
            HSD_Joint* joint=&models[id][i];
            if(joint->child)parent[id][joint->child-models[id]]=(int)i;
            if(joint->next)parent[id][joint->next-models[id]]=parent[id][i];
        }
    }
    for(unsigned n=0;n<count;++n){
        unsigned id=COURSE_MODELS,index=0;
        for(unsigned m=0;m<2&&id==COURSE_MODELS;++m)for(unsigned j=0;j<(unsigned)mappings[m].pair_count;++j)
            if((unsigned)semantic_pairs[m][2*j+1]==slots[n]){id=mapping_models[m];index=semantic_pairs[m][2*j];break;}
        if(id==COURSE_MODELS)native_fail("virtual stage slot without a host semantic joint");
        Vec3 ancestors={0,0,0};
        for(int a=parent[id][index];a>=0;a=parent[id][a]){
            HSD_Joint* anc=&models[id][a];
            if(anc->flags&~COURSE_TRANSLATION_SAFE_FLAGS || anc->rotation.x||anc->rotation.y||anc->rotation.z ||
               anc->scale.x!=1.f||anc->scale.y!=1.f||anc->scale.z!=1.f)
                native_fail("virtual stage semantic joint under a transforming ancestor");
            ancestors.x+=anc->position.x;ancestors.y+=anc->position.y;ancestors.z+=anc->position.z;
        }
        HSD_Joint* own=&models[id][index];
        if(own->flags&~COURSE_TRANSLATION_SAFE_FLAGS)native_fail("virtual stage semantic joint has transform flags");
        own->position=(Vec3){positions[n].x-ancestors.x,positions[n].y-ancestors.y,positions[n].z-ancestors.z};
        /* Relaxation, virtual courses only: the host's joint animation on an
         * overridden joint would replace this translation from its frame-zero
         * keys on (Fox's course moves targets 199 and 204), and moving
         * targets are out of scope. The joint keeps no animation, so the
         * live track count the target constructor checks drops by its tracks. */
        for(unsigned set=0;set<anim_sets[id];++set){
            HSD_AnimJoint* anim=&animations[id][set][index];
            if(!anim->aobjdesc)continue;
            for(HSD_FObjDesc* track=anim->aobjdesc->fobjdesc;track;track=track->next)--track_count[id][set];
            anim->aobjdesc=NULL;
        }
        virtual_slot[n]=slots[n];virtual_position[n]=positions[n];
    }
    /* Relaxation, virtual courses only: the host's collision joint bindings
     * name the host's own joints and would attach the one virtual joint to a
     * host model joint (mpLib_800552B0), moving it with the host's animation.
     * With no bindings the original load leaves the joint unbound and static,
     * and Item_8026862C's binding check has nothing to compare. */
    for(unsigned id=0;id<COURSE_MODELS;++id){objects[id].unk20=NULL;objects[id].unk24=0;}
    virtual_count=count;virtual_course=true;
}
/* After the original startup built the tree, loaded the map and spawned the
 * targets: every override holds exactly, no binding from any source reaches a
 * collision joint, and the host's hazard callback answers no virtual line. */
static void native_course_virtual_verify(void)
{
    for(unsigned n=0;n<virtual_count;++n){
        Vec3 world;
        if(!stage_info.x280[virtual_slot[n]])native_fail("virtual stage semantic joint missing from the live tree");
        lb_8000B1CC(stage_info.x280[virtual_slot[n]],NULL,&world);
        if(memcmp(&world,&virtual_position[n],sizeof world))
            native_fail("virtual stage semantic joint world position not representable");
    }
    /* Ground_801C33C0 answers from both the archive bindings (now none) and the
     * host's static StageData joint table, which Ground_InitMapColl also applies. */
    for(int map=0;map<COURSE_MODELS;++map)for(int joint=0;joint<256;++joint)
        if(Ground_801C33C0(map,joint)!=-1)native_fail("virtual stage inherits a host collision joint binding");
    if(stage_info.on_touch_line)for(int line=0;line<integrated_collision->line_count;++line)
        if(stage_info.on_touch_line(line))native_fail("virtual stage line inherits a host hazard");
}
/* The integrated course's collision line count (route-server geometry). */
int native_course_line_count(void){return integrated_collision?integrated_collision->line_count:0;}
UnkArchiveStruct* grDatFiles_GetArchive(void)
{
    if(native_integrated_course)return native_original_grDatFiles_GetArchive();
    if(!active || !ready) native_fail("course archive used outside supported init");
    return &archive;
}
UnkArchiveStruct* grDatFiles_801C6330(int id)
{
    if(native_integrated_course)return native_original_grDatFiles_801C6330(id);
    if(id<0 || id>=3) native_fail("course map archive ID outside support");
    return grDatFiles_GetArchive();
}
bool native_course_archive_owns(HSD_Archive* archive) {return archive==&course_archive_identity;}
void* native_course_archive_public(HSD_Archive* archive,const char* name)
{
    if(!native_course_archive_owns(archive))return NULL;
    if(!strcmp(name,"map_head"))return &map_data;
    if(!strcmp(name,"coll_data"))return integrated_collision;
    if(!strcmp(name,"grGroundParam"))return &param;
    if(!strcmp(name,"itemdata"))return items;
    if(!strcmp(name,"ALDYakuAll"))return source_ald_yaku;
    if(!strcmp(name,"yakumono_param"))return word(yaku_offset)?(void*)yaku_param:(void*)span(yaku_offset,4);
    if(!strcmp(name,"map_ptcl") || !strcmp(name,"map_texg") || !strcmp(name,"map_plit") || !strcmp(name,"quake_model_set"))return NULL;
    native_fail("unsupported course public symbol");
}
bool lbArchive_800171CC(HSD_Archive** output,const char* filename,void* symbols,...)
{
    if(!native_integrated_course || !ready || !output || strcmp(filename,native_course_assets()->archive))
        native_fail("unsupported course archive load");
    va_list args;va_start(args,symbols);void** map=symbols;
    const char* symbol=va_arg(args,const char*);int end=va_arg(args,int);va_end(args);
    if(!map || strcmp(symbol,"map_head") || end)native_fail("invalid course archive symbol request");
    *map=&map_data;*output=&course_archive_identity;return 1;
}
unsigned native_course_external_kind(void){if(!ready)native_fail("course identity before package");return source_stage_param.stkind;}
void native_course_complete(void);
void native_startup_aux_verify(void);
void native_course_begin(void)
{
    if(!ready || HSD_GObjPLinkHead[HSD_GOBJ_PLINK_FIGHTER])
        native_fail("course init requires real asset and no fighters");
    /* Bounded pre-Stage_Init adapter: source reset semantics for fields read
     * here. Full Stage_802251E8/8022524C and scene scheduling have not executed. */
    memset(stage_info.map_gobjs,0,sizeof(stage_info.map_gobjs));
    memset(stage_info.x280,0,sizeof(stage_info.x280));
    stage_info.x6D2=stage_info.x6D4=0;
    stage_info.grkind=native_setup.stage;stage_info.param=&param;stage_info.itemdata=items;
    if(item.unk0-It_Kind_Old_Kuri<0 || item.unk0-It_Kind_Old_Kuri>=30)
        native_fail("course item registration outside table");
    native_course_rules_prepare();
    native_item_startup();
    it_8026B40C(item.unk4,item.unk0);
    native_course_source_prepare();active=true;initial_seed=*HSD_RandSeedPtr;
    grTPc_StageData.on_init();
    native_course_complete();
}
void native_course_complete(void)
{
    if(targets_created!=10 || stage_info.x6D2!=10 || stage_info.x6D4!=10 ||
       Item_804A0C64.x3C!=10)
        native_fail("original target creation/count completion changed");
    printf("{\"course_init_complete\":true,\"pre_fighter\":true,\"targets_created\":%u,"
           "\"target_count_fields\":[%u,%u],\"item_count\":%u,\"seed_before\":%u,\"seed_after\":%u,\"targets\":[",
           targets_created,stage_info.x6D2,stage_info.x6D4,Item_804A0C64.x3C,initial_seed,*HSD_RandSeedPtr);
    for(unsigned i=0;i<10;++i) {
        HSD_GObj* object=targets[i];Item* ip=object->user_data;
        if(ip->xDD4_itemVar.zako.jobj!=stage_info.x280[199+i] ||
           ip->xDD4_itemVar.zako.idx!=-1 || ip->xDD4_itemVar.zako.x14.z ||
           ip->x378_itemColl.x34_flags.b1234!=3)
            native_fail("original target parent/collision binding changed");
        printf("%s{\"slot\":%u,\"position\":[%.9g,%.9g,%.9g],\"initial_facing\":%.9g,"
               "\"facing\":%.9g,\"motion\":%d,\"animation\":%d,\"floor\":%d,\"scale\":%.9g,"
               "\"hurt_scale\":%.9g,\"damage_multipliers\":[%.9g,%.9g,%.9g],\"parent_bound\":true,\"proc_priorities\":[0,1,4,5,9,11,12,13,14,16]}",
               i?",":"",199+i,ip->pos.x,ip->pos.y,ip->pos.z,target_facings[i],ip->facing_dir,
               ip->msid,ip->anim_id,ip->x378_itemColl.floor.index,ip->scl,
               ip->xACC_itemHurtbox[0].scale,ip->xC3C,ip->xC40,ip->xC44);
    }
    puts("]}");
}
HSD_GObj* Item_8026862C(SpawnItem* spawn)
{
    const NativeArticle* article=native_integrated_course&&spawn?native_article_for_item(spawn->kind):NULL;
    if(article&&article->spawn)return article->spawn(spawn);
    if(targets_created>=10)native_fail("target constructor count outside real course mapping");
    if(it_804A0F60[It_Kind_Mato-It_Kind_Old_Kuri]!=item.unk4)
        native_fail("course article registration identity changed");
    if(!active || !spawn || spawn->kind!=It_Kind_Mato || spawn->hold_kind!=4 ||
       spawn->x0_parent_gobj || spawn->x4_parent_gobj2 || spawn->x10 ||
       spawn->x48_ground_or_air!=GA_Ground || spawn->x3C_damage || spawn->x40 ||
       !spawn->x44_flag.x0.b0 || spawn->vel.x || spawn->vel.y || spawn->vel.z ||
       HSD_GObjPLinkHead[HSD_GOBJ_PLINK_FIGHTER])
        native_fail("invalid original course target spawn state");
    unsigned candidate_count=0,live_tracks[3]={0},procs[3]={0};
    for(unsigned id=0;id<3;++id) {
        HSD_GObj* object=stage_info.map_gobjs[id];
        if(!object || !object->hsd_obj || !object->user_data)
            native_fail("course map GObj missing");
        Ground* gp=object->user_data;
        if(gp->map_id!=id || gp->gobj!=object || !gp->x10_flags.b4)
            native_fail("course Ground identity/overlay reset changed");
        unsigned priorities[5]={0};
        for(HSD_GObjProc* proc=object->proc;proc;proc=proc->child) {
            if(proc->gobj!=object || !proc->on_invoke || proc->s_link>=5)
                native_fail("invalid course scheduler proc identity");
            ++priorities[proc->s_link];++procs[id];
        }
        if(priorities[1]!=1 || priorities[4]!=2)
            native_fail("course proc scheduling priorities changed");
        for(unsigned j=0;j<model_count[id];++j) {
            HSD_JObj* joint=HSD_IDGetData((HSD_IDKey)&models[id][j],NULL);
            if(!joint)native_fail("course JObj descriptor identity missing");
            if(joint->aobj) {
                if(!(joint->aobj->flags&AOBJ_LOOP))native_fail("course live AObj loop missing");
                for(HSD_FObj* f=joint->aobj->fobj;f;f=f->next)++live_tracks[id];
            }
        }
        /* The target-stage OnInit binds each object's first animation set. */
        if(live_tracks[id]!=track_count[id][0] || procs[id]!=3)
            native_fail("course live tracks/scheduler registrations changed");
    }
    /* Target joints belong to whichever map object the course's semantic
     * mapping names (object 2 on most courses); the exact binding is checked
     * against the source mapping below. */
    for(unsigned slot=199;slot<220;++slot)if(stage_info.x280[slot]) {
        ++candidate_count;
        HSD_JObj* current=stage_info.x280[slot];
        while(HSD_JObjGetParent(current))current=HSD_JObjGetParent(current);
        bool attached=false;
        for(unsigned id=0;id<3;++id)attached|=current==stage_info.map_gobjs[id]->hsd_obj;
        if(!attached)native_fail("target semantic detached from course maps");
    }
    for(unsigned m=0;m<2;++m)for(unsigned j=0;j<mappings[m].pair_count;++j) {
        unsigned id=mapping_models[m],index=semantic_pairs[m][2*j],slot=semantic_pairs[m][2*j+1];
        HSD_JObj* expected=HSD_IDGetData((HSD_IDKey)&models[id][index],NULL);
        if(!expected || stage_info.x280[slot]!=expected)
            native_fail("original semantic binding disagrees with source mapping");
    }
    Vec3 spawn_position;
    if(!Ground_801C2D24(0,&spawn_position))
        native_fail("original course spawn lookup disagrees with source");
    Vec3 position;lb_8000B1CC(stage_info.x280[199+targets_created],NULL,&position);
    if(candidate_count!=10 || memcmp(&position,&spawn->pos,sizeof(position)) ||
       memcmp(&spawn->pos,&spawn->prev_pos,sizeof(position)) ||
       stage_info.x6D2 || stage_info.x6D4)
        native_fail("course target candidate position/count changed");
    /* Ground_InitTargetStage creates map objects 0..2 in order and each
     * Ground_InitMapColl rebinds its collision joints, so a joint bound by
     * several objects (Luigi's course binds joint 0 from objects 1 and 2)
     * keeps the last binding. */
    bool bound[256]={0};
    for(int id=2;id>=0;--id)for(int j=(int)objects[id].unk24-1;j>=0;--j){
        int x=bindings[id][j].x;
        if(bound[x])continue;
        bound[x]=true;
        if(groundCollJoint[x].x20!=HSD_IDGetData((HSD_IDKey)&models[id][bindings[id][j].z],NULL))
            native_fail("original course collision joint not bound");
    }
    if(!targets_created)printf("{\"course_init_boundary\":\"Item_8026862C\",\"pre_fighter\":true,"
           "\"maps\":3,\"joint_counts\":[%u,%u,%u],\"tracks\":[%u,%u,%u],"
           "\"procs_per_map\":[%u,%u,%u],\"target_candidates\":%u,"
           "\"targets_created\":0,\"target_count_field\":%u,\"first_target_slot\":199,"
           "\"first_target_position\":[%.9g,%.9g,%.9g],\"facing\":%.9g,"
           "\"seed_before\":%u,\"seed_after\":%u,\"stage_flags\":[%u,%u],"
           "\"spawn_position\":[%.9g,%.9g,%.9g],\"camera_offset\":[%.9g,%.9g],\"blast_zone\":[%.9g,%.9g,%.9g,%.9g],"
           "\"collision_bindings\":%u,\"display_refs_omitted\":%u}\n",
           model_count[0],model_count[1],model_count[2],live_tracks[0],live_tracks[1],live_tracks[2],
           procs[0],procs[1],procs[2],candidate_count,stage_info.x6D4,
           position.x,position.y,position.z,spawn->facing_dir,initial_seed,*HSD_RandSeedPtr,
           stage_info.unk8C.b4,stage_info.unk8C.b5,
           spawn_position.x,spawn_position.y,spawn_position.z,
           stage_info.cam_info.cam_x_offset,stage_info.cam_info.cam_y_offset,
           stage_info.blast_zone.left,stage_info.blast_zone.right,
           stage_info.blast_zone.bottom,stage_info.blast_zone.top,
           objects[0].unk24+objects[1].unk24+objects[2].unk24,display_count);
    fflush(stdout);
    HSD_GObj* result=native_original_Item_8026862C(spawn);
    Item* ip=result?result->user_data:NULL;
    HSD_JObj* root=result?result->hsd_obj:NULL;
    if(!ip || !root || ip->entity!=result || ip->kind!=It_Kind_Mato ||
       ip->hold_kind!=4 || ip->xC4_article_data!=&mato_article ||
       ip->xCC_item_attr!=&mato_attr || ip->xB8_itemLogicTable!=&it_803F4D20[1] ||
       ip->xBC_itemStateContainer!=it_803F83E0 || ip->msid || ip->anim_id!=-1 ||
       ip->animated!=itMato_UnkMotion0_Anim || ip->physics_updated!=itMato_UnkMotion0_Phys ||
       ip->collided!=itMato_UnkMotion0_Coll || ip->x524_cmd.x8.u || root->aobj ||
       ip->xAC8_hurtboxNum!=1 || ip->x374_dynamicBonesNum || ip->xBBC_dynamicBoneTable ||
       ip->xACC_itemHurtbox[0].bone!=root ||
       memcmp(&ip->xACC_itemHurtbox[0].a_offset,&mato_hurt.a_offset,sizeof(Vec3)) ||
       memcmp(&ip->xACC_itemHurtbox[0].b_offset,&mato_hurt.b_offset,sizeof(Vec3)) ||
       ip->xACC_itemHurtbox[0].scale!=mato_hurt.scale ||
       ip->xACC_itemHurtbox[0].state!=HurtCapsule_Enabled ||
       ip->xC3C!=1.f || ip->xC40!=1.f || ip->xC44!=1.f ||
       root->translate.x!=ip->pos.x || root->translate.y!=ip->pos.y || root->translate.z!=ip->pos.z)
        native_fail("original Mato constructor state changed");
    unsigned priorities[17]={0},count=0;
    for(HSD_GObjProc* proc=result->proc;proc;proc=proc->child) {
        if(proc->gobj!=result || !proc->on_invoke || proc->s_link>16)
            native_fail("invalid target procedure identity");
        ++priorities[proc->s_link];++count;
    }
    unsigned expected[17]={[0]=1,[1]=1,[4]=1,[5]=1,[9]=1,[11]=1,[12]=1,[13]=1,[14]=1,[16]=1};
    if(count!=10 || memcmp(priorities,expected,sizeof(priorities)))
        native_fail("original target procedure priorities changed");
    targets[targets_created]=result;target_serials[targets_created]=((Item*)result->user_data)->x1C;
    target_facings[targets_created++]=spawn->facing_dir;
    return result;
}

/* Retained gameplay order from gmvs fn_8016E730. Rule/player setup and camera
 * subject pool are prepared once by native_target_scene_prepare; this driver
 * deliberately does not claim to execute the whole presentation scene body. */
void native_course_integrated_prepare(MapCollData* data)
{
    if(!native_integrated_course || !ready || !data || !data->vert_count || !data->line_count || !data->joint_count ||
       gm_GetStartMeleeRules()->stkind!=source_stage_param.stkind || HSD_GObjPLinkHead[HSD_GOBJ_PLINK_FIGHTER])
        native_fail("invalid integrated course startup state");
    integrated_collision=data;
    unsigned seed=*HSD_RandSeedPtr;
    /* Bone dynamics data pool (fighters with ftData dynamics chains). */
    lb_8000FCDC();
    Player_80036DD8();
    ftCo_800C06C0();mpColl_80041C78();Ground_801C0378(64);
    native_course_callback_prepare();
    Stage_802251E8(gm_GetStartMeleeRules()->stkind,NULL);
    native_startup_aux_verify();
    if(stage_info.grkind!=native_setup.stage || stage_info.param!=&param ||
       stage_info.coll_data!=data || stage_info.x6E4[0]!=-1 || *HSD_RandSeedPtr!=seed)
        native_fail("original stage asset/Toy startup state changed");
    native_scene_stage_scalar_prepare();
    native_item_startup();
    active=true;initial_seed=*HSD_RandSeedPtr;
    Stage_8022524C();
    Article* random=native_item_character_registry()[It_PKind_Random-It_Kind_Kuriboh];
    if(!random || !random->xC_itemStates)native_fail("typed RandomPokemon state array missing");
    for(unsigned i=0;i<8;++i) {
        ItemStateDesc* state=&random->xC_itemStates->x0_itemStateDesc[i];
        if(state->x0_anim_joint || state->x4_matanim_joint || state->x8_parameters ||
           state->xC_script!=(i==1?source_ald_yaku[1]:NULL))
            native_fail("original ALDYakuAll typed state assignment changed");
    }
    native_course_complete();
    if(virtual_course)native_course_virtual_verify();
    printf("{\"integrated_course_ready\":true,\"stage_external\":%u,\"stage_internal\":%u,"
           "\"toy_display_id\":%d,\"toy_runtime_category_flags\":4,\"typed_character_registry_count\":118,\"ALDYakuAll_assignment_checked\":true,"
           "\"seed_before_stage\":%u,\"seed_after_targets\":%u,\"input_tick_period\":%llu}\n",source_stage_param.stkind,native_setup.stage,stage_info.x6E4[0],seed,*HSD_RandSeedPtr,(unsigned long long)native_startup_tick_period_value());
}
void native_course_integrated_finish(void)
{
    if(!native_integrated_course || targets_created!=10 || !HSD_GObjPLinkHead[HSD_GOBJ_PLINK_FIGHTER])
        native_fail("integrated OnLoad before target/fighter completion");
    for(unsigned i=0;i<10;++i) {
        Item* ip=targets[i]?targets[i]->user_data:NULL;
        if(!ip || ip->xDD4_itemVar.zako.jobj!=stage_info.x280[199+i] ||
           ip->msid!=0 || ip->anim_id!=-1)
            native_fail("target state changed during fighter creation");
    }
    /* The selected fighter and, beside it, any sleeping sub-fighter. */
    unsigned fighters=0;
    for(HSD_GObj* f=HSD_GObjPLinkHead[HSD_GOBJ_PLINK_FIGHTER];f;f=f->next)++fighters;
    if(fighters!=1u+(Player_GetEntityAtIndex(0,1)!=NULL))native_fail("integrated active fighter count changed");
    unsigned collision_proc=0;
    for(HSD_GObj* o=HSD_GObjPLinkHead[6];o;o=o->next)for(HSD_GObjProc* proc=o->proc;proc;proc=proc->child)
        if(proc->on_invoke==mpLib_800587FC && proc->s_link==4)++collision_proc;
    if(collision_proc!=1)native_fail("original collision refresh procedure missing");
    for(unsigned i=0;i<integrated_collision->joint_count;++i)if(groundCollJoint[i].inner!=&integrated_collision->joints[i] ||
        groundCollJoint[i].next!=(i+1<integrated_collision->joint_count?&groundCollJoint[i+1]:NULL) ||
        !(groundCollJoint[i].flags&CollJoint_Enabled))native_fail("original runtime collision joint setup changed");
    unsigned before=*HSD_RandSeedPtr;Stage_80225298();
    if(*HSD_RandSeedPtr!=before || stage_info.x6D2!=10 || stage_info.x6D4!=10)
        native_fail("course stage OnLoad gameplay state changed");
    if(native_rng_draw_count()!=12+native_scene_fighter_spawn_rng_draws())native_fail("integrated startup RNG order changed");
    printf("{\"integrated_rng_trace\":[");
    for(unsigned i=0;i<12;++i)printf("%s{\"kind\":%u,\"seed\":%u}",i?",":"",native_rng_draw_kind(i),native_rng_draw_seed(i));
    puts("]}");
    printf("{\"integrated_stage_onload_complete\":true,\"scheduler_stepped\":false,\"input_enable_callback_run\":false,\"runtime_collision_joints\":%u,\"collision_refresh_proc_priority\":4}\n",integrated_collision->joint_count);
}

void native_course_tick_emit(void)
{
    printf("{\"course_tick\":true,\"maps\":[");
    for(unsigned i=0;i<3;++i){HSD_GObj* g=stage_info.map_gobjs[i];if(!g)native_fail("scheduled map missing");printf("%s{\"id\":%u,\"frame\":%.9g}",i?",":"",i,lbGetJObjCurrFrame(g->hsd_obj));}
    printf("],\"target_count\":%u,\"remaining_target_count\":%u,\"targets\":[",stage_info.x6D2,stage_info.x6D4);
    unsigned live_targets=0;
    for(unsigned i=0;i<10;++i){
        /* Original Item deletion frees its GObj; only dereference a currently
         * linked object with the original creation serial and Mato identity. */
        Item* ip=NULL;
        for(HSD_GObj* g=HSD_GObjPLinkHead[HSD_GOBJ_PLINK_ITEM];g;g=g->next)
            if(g==targets[i]){Item* candidate=g->user_data;if(candidate&&candidate->kind==It_Kind_Mato&&candidate->x1C==target_serials[i])ip=candidate;break;}
        if(!ip)continue;
        Vec3 parent;lb_8000B1CC(stage_info.x280[199+i],NULL,&parent);
        /* itMato_UnkMotion0_Phys samples the parent during item physics; an
         * animated parent (Luigi's course) has moved on by this point, and the
         * reference checks the sampled position. */
        if(ip->xDD4_itemVar.mato.x0!=stage_info.x280[199+i])native_fail("scheduled Mato parent disagrees");
        printf("%s{\"slot\":%u,\"position\":[%.9g,%.9g,%.9g],\"parent_position\":[%.9g,%.9g,%.9g],\"floor\":%d,\"environment_flags\":%u,\"motion\":%d,\"hurt_state\":%d,\"hurt_scale\":%.9g,\"hurt_skip_update\":%s}",live_targets++?",":"",199+i,ip->pos.x,ip->pos.y,ip->pos.z,parent.x,parent.y,parent.z,ip->x378_itemColl.floor.index,ip->x378_itemColl.env_flags,ip->msid,ip->xACC_itemHurtbox[0].state,ip->xACC_itemHurtbox[0].scale,ip->xACC_itemHurtbox[0].skip_update_pos?"true":"false");
    }
    printf("]");if(native_integrated_course)native_projectile_emit();printf("}\n");
}
