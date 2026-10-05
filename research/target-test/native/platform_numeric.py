"""Read-only bit snapshots of moving-platform and target animation math."""
def source():
    return r'''
#include <sysdolphin/baselib/aobj.h>
#include <sysdolphin/baselib/fobj.h>
extern bool native_platform_numeric;
static void native_numeric_hex(const void* data,unsigned words){
    const unsigned char* bytes=data;
    for(unsigned k=0;k<words;++k){u32 value;memcpy(&value,bytes+4*k,4);printf("%08x",value);}
}
void native_platform_numeric_emit(unsigned tick){
    if(!native_platform_numeric)return;
    HSD_JObj* joint;
    if(native_integrated_course&&tick>=146&&tick<=150){
        joint=stage_info.x280[208];
        if(!joint)native_fail("numeric target208 joint missing");
        printf("{\"target_numeric\":true,\"tick\":%u,\"slot\":208,\"chain\":[",tick);
    }else{
    if(tick<24||tick>90)return;
    if(!groundCollJoint||!groundCollLine||!groundCollVtx)native_fail("numeric runtime geometry missing");
    MapLine* line=groundCollLine[3].x0;
    if(!line||line->v0_idx>=88||line->v1_idx>=88)native_fail("numeric floor3 vertices out of range");
    printf("{\"ground_numeric\":true,\"tick\":%u,\"vertices\":[\"",tick);
    native_numeric_hex(&groundCollVtx[line->v0_idx],6);printf("\",\"");native_numeric_hex(&groundCollVtx[line->v1_idx],6);
    printf("\"]}\n");
    if(tick>27)return;
    joint=groundCollJoint[2].x20;
    printf("{\"platform_numeric\":true,\"tick\":%u,\"vertices\":[\"",tick);
    native_numeric_hex(&groundCollVtx[line->v0_idx],6);printf("\",\"");native_numeric_hex(&groundCollVtx[line->v1_idx],6);
    printf("\"],\"chain\":[");
    }
    unsigned depth=0;
    while(joint){
        if(depth>=8)native_fail("numeric joint parent depth");
        printf("%s{\"flags\":%u,\"rotation\":\"",depth?",":"",joint->flags);native_numeric_hex(&joint->rotate,4);
        printf("\",\"scale\":\"");native_numeric_hex(&joint->scale,3);printf("\",\"translation\":\"");native_numeric_hex(&joint->translate,3);
        printf("\",\"matrix\":\"");native_numeric_hex(joint->mtx,12);printf("\",\"aobj\":");
        HSD_AObj* a=joint->aobj;
        if(!a)printf("null");else {
            printf("{\"state\":\"");native_numeric_hex(a,5);printf("\",\"fobjs\":[");unsigned n=0;
            for(HSD_FObj* f=a->fobj;f;f=f->next){
                if(n>=16)native_fail("numeric FObj list depth");
                printf("%s{\"length\":%u,\"ad_offset\":%ld,\"flags\":%u,\"op\":%u,\"op_intrp\":%u,\"obj_type\":%u,\"frac_value\":%u,\"frac_slope\":%u,\"nb_pack\":%u,\"startframe\":%d,\"fterm\":%u,\"interpolation\":\"",n?",":"",f->length,(long)(f->ad-f->ad_head),f->flags,f->op,f->op_intrp,f->obj_type,f->frac_value,f->frac_slope,f->nb_pack,f->startframe,f->fterm);
                native_numeric_hex(&f->time,5);printf("\",\"stream\":\"");for(unsigned k=0;k<f->length;++k)printf("%02x",f->ad_head[k]);printf("\"}");++n;
            }
            printf("]}");
        }
        printf("}");joint=joint->parent;++depth;
    }
    printf("]}\n");
}
'''
