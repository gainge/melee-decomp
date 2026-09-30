/* Typed startup timing graphs: JObj/AObj/FObj only, no display objects. */
#include "host.h"
#include "package.h"
#include <stdio.h>
#include <stdlib.h>
#include <sysdolphin/baselib/memory.h>
#include <string.h>
#include <melee/if/types.h>
#include <melee/if/if_2F6E.h>
#include <melee/sc/types.h>
#include <sysdolphin/baselib/aobj.h>
#include <sysdolphin/baselib/fobj.h>
#include <sysdolphin/baselib/jobj.h>
#include <sysdolphin/baselib/gobj.h>
#include <melee/lb/lb_00B0.h>
static HSD_Joint joints[3][4];
static HSD_AnimJoint anims[3][4];
static HSD_AObjDesc aobjs[3][4];
static HSD_FObjDesc tracks[3][4];
static HSD_AnimJoint* anim_tables[3][1];
static DynamicModelDesc models[3];
static const unsigned entries[]={3,4,6},counts[]={4,2,3},track_counts[]={1,3,3};
static const float durations[]={85.f,40.f,45.f};
static const unsigned failure_tracks[][4]={{5,136,136,5},{6,42,44,31},{5,39,80,13}};
static unsigned char* bytes;
static float scalar(const unsigned char** p,const unsigned char* end){unsigned bits=read_u32(p,end);float f;memcpy(&f,&bits,4);if(!isfinite(f))native_fail("nonfinite status scalar");return f;}
static unsigned index_(const unsigned char** p,const unsigned char* end,unsigned count){unsigned i=read_u32(p,end);if(i!=UINT32_MAX&&i>=count)native_fail("invalid status topology index");return i;}
static void rooted(unsigned i,unsigned count,const unsigned* child,const unsigned* next,unsigned* seen){if(i==UINT32_MAX)return;if(i>=count||(*seen&(1u<<i)))native_fail("shared/cyclic status topology");*seen|=1u<<i;rooted(child[i],count,child,next,seen);rooted(next[i],count,child,next,seen);}
void native_status_prepare(const char* path)
{
    FILE* file=fopen(path,"rb");if(!file)native_fail("status package open failed");
    if(fseek(file,0,SEEK_END))native_fail("status package seek failed");long size=ftell(file);
    if(size<12||size>65536)native_fail("invalid status package size");rewind(file);
    bytes=HSD_MemAlloc(size);if(fread(bytes,1,size,file)!=(size_t)size)native_fail("status package read failed");fclose(file);
    const unsigned char* p=bytes;const unsigned char* end=bytes+size;
    if(memcmp(p,"BTTSTA1\0",8))native_fail("invalid status package magic");p+=8;
    unsigned model_count=native_integrated_failure?3:2;
    if(read_u32(&p,end)!=model_count)native_fail("invalid status model count");
    for(unsigned m=0;m<model_count;++m){
        unsigned entry=read_u32(&p,end),count=read_u32(&p,end);
        if(entry!=entries[m]||count!=counts[m])native_fail("invalid status entry/count");
        unsigned children[4],siblings[4];
        for(unsigned i=0;i<count;++i){HSD_Joint* j=&joints[m][i];j->flags=read_u32(&p,end);children[i]=index_(&p,end,count);siblings[i]=index_(&p,end,count);
            if(j->flags&(JOBJ_INSTANCE|JOBJ_SPLINE))native_fail("unsupported status joint flags");
            j->rotation=(Vec3){scalar(&p,end),scalar(&p,end),scalar(&p,end)};j->scale=(Vec3){scalar(&p,end),scalar(&p,end),scalar(&p,end)};j->position=(Vec3){scalar(&p,end),scalar(&p,end),scalar(&p,end)};
            if(!j->scale.x||!j->scale.y||!j->scale.z)native_fail("zero status joint scale");
            j->child=children[i]==UINT32_MAX?NULL:&joints[m][children[i]];j->next=siblings[i]==UINT32_MAX?NULL:&joints[m][siblings[i]];
            if((children[i]!=UINT32_MAX&&children[i]<=i)||(siblings[i]!=UINT32_MAX&&siblings[i]<=i))native_fail("cyclic status topology");
        }
        unsigned seen=0;rooted(0,count,children,siblings,&seen);if(seen!=(1u<<count)-1)native_fail("disconnected status topology");
        unsigned track_count=0;
        for(unsigned i=0;i<count;++i){HSD_AnimJoint* a=&anims[m][i];unsigned c=index_(&p,end,count),n=index_(&p,end,count);
            if(c!=children[i]||n!=siblings[i])native_fail("status model/animation topology mismatch");
            a->child=c==UINT32_MAX?NULL:&anims[m][c];a->next=n==UINT32_MAX?NULL:&anims[m][n];
            a->flags=read_u32(&p,end);HSD_AObjDesc* d=&aobjs[m][i];d->flags=read_u32(&p,end);unsigned tc=read_u32(&p,end);d->end_frame=scalar(&p,end);
            if(a->flags!=1||d->flags||tc>track_counts[m]||(tc&&d->end_frame!=durations[m])||(!tc&&d->end_frame))native_fail("unsupported status AObj timing");
            if(track_count+tc>track_counts[m])native_fail("excessive cumulative status tracks");
            if(tc){a->aobjdesc=d;HSD_FObjDesc** tail=&d->fobjdesc;for(unsigned t=0;t<tc;++t){HSD_FObjDesc* f=&tracks[m][track_count++];*tail=f;tail=&f->next;
                unsigned type=read_u32(&p,end),value=read_u32(&p,end),slope=read_u32(&p,end);if(type>255||value>255||slope>255)native_fail("invalid status track byte field");f->type=type;f->frac_value=value;f->frac_slope=slope;f->length=read_u32(&p,end);f->startframe=scalar(&p,end);
                if(m==2&&(type!=failure_tracks[track_count-1][0]||value!=failure_tracks[track_count-1][1]||slope!=failure_tracks[track_count-1][2]||f->length!=failure_tracks[track_count-1][3]||f->startframe))native_fail("unsupported failure status track identity");
                if(f->type<1||f->type>10||!f->length||f->length>4096||f->startframe<0||(size_t)(end-p)<f->length)native_fail("unsupported status track descriptor");
                validate_stream(p,f->length,f->frac_value,f->frac_slope);f->ad=(u8*)p;p+=f->length;}
            }
        }
        if(track_count!=track_counts[m])native_fail("invalid status timing track count");
        anim_tables[m][0]=&anims[m][0];models[m].joint=&joints[m][0];models[m].anims=anim_tables[m];
    }
    if(p!=end)native_fail("status package trailing data");
    /* Same assignments made by ifStatus_802F7134 after its symbol lookup;
     * only reached entries 3/4 and the bounded failure entry6 are typed. */
    ifStatus_803F9628[3].x14=&models[0];ifStatus_803F9628[4].x14=&models[1];
    if(native_integrated_failure)ifStatus_803F9628[6].x14=&models[2];
}
void native_status_emit(void)
{
    printf("{\"startup_status\":[");for(unsigned m=0;m<(native_integrated_failure?3:2);++m){unsigned i=entries[m];Element_803F9628* e=&ifStatus_803F9628[i];HSD_JObj* j=e->x0?e->x0->hsd_obj:NULL;
        printf("%s{\"entry\":%u,\"live\":%s,\"frame\":%.9g,\"active_animation\":%s,\"start_callback_run\":%s}",i==3?"":",",i,j?"true":"false",j?lbGetJObjCurrFrame(j):0.f,j&&lb_8000B09C(j)?"true":"false",e->x12.x2?"true":"false");}
    printf("]}\n");
}
