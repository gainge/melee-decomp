/* Typed source effect graphs preserve their channel40 particle events.
 * Display/material descriptors are omitted at this output boundary. */
#include "package.h"
#include <sysdolphin/baselib/aobj.h>
#include <sysdolphin/baselib/fobj.h>
#include <sysdolphin/baselib/objalloc.h>
#include <melee/ef/efdata.h>
static EF_EffectDesc native_target_effect_models[26];
static HSD_Joint native_effect_joints[6][8];
static HSD_AnimJoint native_effect_anims[6][8];
static HSD_AObjDesc native_effect_aobjs[6][8];
static HSD_FObjDesc native_effect_fobjs[6][32];
bool native_failure_particle_stream(const u8* stream,int link)
{
    static const unsigned ids[]={212,213,214,215,216,217,222,223,224};
    static const unsigned stock_ids[]={247,248,249,250,251};
    if(!native_integrated_failure)return false;
    if(link==2)for(unsigned i=0;i<ARRAY_SIZE(ids);++i)
        if(commands[ids[i]]&&stream==commands[ids[i]]->cmdList)return true;
    if(link==1)for(unsigned i=0;i<ARRAY_SIZE(stock_ids);++i)
        if(commands[stock_ids[i]]&&stream==commands[stock_ids[i]]->cmdList)return true;
    return false;
}
extern EF_DAT_Entry efAsync_DatEntries[51];
static HSD_PSCmdList* native_projectile_effect_commands[7010];
static HSD_PSTexGroup* native_projectile_effect_textures[3];
static void native_projectile_effect_prepare(FILE* file)
{
    unsigned char header[12];
    if(fread(header,1,12,file)!=12||memcmp(header,"BTTFXPK1",8)||
       header[8]!=0x84||header[9]!=0xab||header[10]!=1||header[11])
        native_fail("invalid projectile effect package header");
    unsigned char* body=HSD_MemAlloc(109444);
    if(fread(body,1,109444,file)!=109444)native_fail("invalid projectile effect package size");
    if(be32(body)!=128||be32(body+4)!=1216||be32(body+128)!=0x420007||
       be32(body+132)!=7000||be32(body+136)!=10||be32(body+1216)!=3)
        native_fail("unsupported projectile effect roots/bank");
    static const unsigned offsets[]={184,264,368,472,576};
    static const char* scripts[]={
        "\xef\x1b\x59\x08\xef\x1b\x5a\x08\xef\x1b\x5b\x08\xff",
        "\x40\x00\xcf\x00\xff\xff\xff\xc8\xad\xdf\x00\x66\x81\xfa\x00\xb1\xfc\xa0\x00\x40\x00\x00\x00\xa0\x04\x40\x40\x00\x00\xb6\x04\x40\x49\x0f\xda\x04\xfd\xff",
        "\x40\x01\xcf\x00\x0b\x0b\xe6\xc8\xad\xdf\x00\x07\x07\x8f\x00\xb1\xfc\xa0\x00\x41\xa0\x00\x00\xa0\x04\x41\xf0\x00\x00\xb6\x04\xc0\x49\x0f\xda\x04\xfd\xff",
        "\x40\x00\xcf\x00\x8f\xd6\xff\xc8\xad\xdf\x00\x0c\x0c\xff\x00\xb1\xfc\xa0\x00\x40\x80\x00\x00\xa0\x04\x41\x00\x00\x00\xb6\x04\xc0\x49\x0f\xda\x04\xfd\xff"};
    static const unsigned lengths[]={13,38,38,38};
    for(unsigned i=0;i<4;++i){
        unsigned offset=128+be32(body+140+4*i),size=offsets[i+1]-offsets[i];
        if(offset!=offsets[i]||128+be32(body+144+4*i)!=offsets[i+1]||
           memcmp(body+offset+60,scripts[i],lengths[i]))native_fail("unsupported projectile particle script");
        unsigned char* memory=HSD_MemAlloc(size);memcpy(memory,body+offset,size);
        HSD_PSCmdList* desc=(void*)memory;
        desc->type=be16(body+offset);desc->texGroup=be16(body+offset+2);
        desc->genLife=be16(body+offset+4);desc->life=be16(body+offset+6);desc->kind=be32(body+offset+8)|0x08000000;
        for(unsigned field=12;field<60;field+=4){u32 bits=be32(body+offset+field);memcpy(memory+field,&bits,4);if(!isfinite(*(float*)(memory+field)))native_fail("nonfinite projectile particle descriptor");}
        if(desc->type||desc->texGroup!=(i==3?1:0)||desc->genLife!=(i?0:1)||
           desc->life!=(i?4:1)||desc->kind!=(i==0?0x08020000:i==1?0x08020100:0x08420100))
            native_fail("unsupported projectile particle descriptor");
        native_projectile_effect_commands[7000+i]=desc;
    }
    for(unsigned i=0;i<2;++i){
        unsigned offset=1216+be32(body+1220+4*i);
        if(offset>109444-24)native_fail("projectile texture header outside archive");
        HSD_PSTexGroup* desc=HSD_MemAlloc(sizeof(*desc));memset(desc,0,sizeof(*desc));
        desc->num=be32(body+offset);desc->fmt=be32(body+offset+4);desc->tlutfmt=be32(body+offset+8);desc->width=be32(body+offset+12);desc->height=be32(body+offset+16);desc->palnum=be16(body+offset+20);desc->palflag=be16(body+offset+22);
        if(!desc->num||!desc->width||!desc->height||desc->palflag)native_fail("unsupported projectile texture palette");native_projectile_effect_textures[i]=desc;
    }
    psCmdListArray[7]=7010;ptclref_804D0E5C[7]=native_projectile_effect_commands;psTexGroupArray[7]=native_projectile_effect_textures;
}
static float native_effect_scalar(unsigned offset)
{
    if(offset>1316768-4)native_fail("effect scalar outside archive");
    unsigned word=be32(effect_body+offset);float f;memcpy(&f,&word,4);
    if(!isfinite(f))native_fail("nonfinite effect scalar");return f;
}
static int native_effect_node(unsigned offset,const unsigned* table,unsigned count)
{
    if(!offset)return -1;
    for(unsigned i=0;i<count;++i)if(table[i]==offset)return i;
    native_fail("unsupported effect topology reference");
}
static void native_effect_model(unsigned index,unsigned slot,unsigned count,
                                const unsigned* joint_offsets,
                                const unsigned* anim_offsets,unsigned mat,
                                unsigned shape,float lifetime,float duration,
                                unsigned expected_tracks)
{
    unsigned root=8+20*index;
    if(native_effect_scalar(root)!=lifetime||be32(effect_body+root+4)!=joint_offsets[0]||
       be32(effect_body+root+8)!=anim_offsets[0]||be32(effect_body+root+12)!=mat||
       be32(effect_body+root+16)!=shape)native_fail("unsupported target effect model root");
    unsigned tracks=0;
    for(unsigned i=0;i<count;++i){
        unsigned off=joint_offsets[i];HSD_Joint* joint=&native_effect_joints[slot][i];
        joint->flags=be32(effect_body+off+4);
        if(be32(effect_body+off)||be32(effect_body+off+56)||be32(effect_body+off+60)||joint->flags&(JOBJ_PTCL|JOBJ_SPLINE|JOBJ_INSTANCE))native_fail("unsupported target effect joint descriptor");
        int child=native_effect_node(be32(effect_body+off+8),joint_offsets,count),next=native_effect_node(be32(effect_body+off+12),joint_offsets,count);
        if((child>=0&&(unsigned)child<=i)||(next>=0&&(unsigned)next<=i))native_fail("cyclic target effect joint graph");
        joint->child=child<0?NULL:&native_effect_joints[slot][child];joint->next=next<0?NULL:&native_effect_joints[slot][next];
        joint->rotation=(Vec3){native_effect_scalar(off+20),native_effect_scalar(off+24),native_effect_scalar(off+28)};joint->scale=(Vec3){native_effect_scalar(off+32),native_effect_scalar(off+36),native_effect_scalar(off+40)};joint->position=(Vec3){native_effect_scalar(off+44),native_effect_scalar(off+48),native_effect_scalar(off+52)};
        off=anim_offsets[i];HSD_AnimJoint* anim=&native_effect_anims[slot][i];
        int achild=native_effect_node(be32(effect_body+off),anim_offsets,count),anext=native_effect_node(be32(effect_body+off+4),anim_offsets,count);
        if(achild!=child||anext!=next||be32(effect_body+off+12)||be32(effect_body+off+16)>1)native_fail("unsupported target effect animation graph");
        anim->flags=be32(effect_body+off+16);
        anim->child=child<0?NULL:&native_effect_anims[slot][child];anim->next=next<0?NULL:&native_effect_anims[slot][next];
        unsigned aoff=be32(effect_body+off+8);if(!aoff)continue;
        if(aoff>1316768-16||be32(effect_body+aoff)||native_effect_scalar(aoff+4)!=duration||be32(effect_body+aoff+12))native_fail("unsupported target effect AObj");
        HSD_AObjDesc* aobj=&native_effect_aobjs[slot][i];anim->aobjdesc=aobj;aobj->end_frame=duration;
        unsigned foff=be32(effect_body+aoff+8);HSD_FObjDesc** tail=&aobj->fobjdesc;
        while(foff){
            if(tracks==32||foff>1316768-20)native_fail("target effect track outside bounds");
            HSD_FObjDesc* f=&native_effect_fobjs[slot][tracks++];
            f->length=be32(effect_body+foff+4);f->startframe=native_effect_scalar(foff+8);f->type=effect_body[foff+12];f->frac_value=effect_body[foff+13];f->frac_slope=effect_body[foff+14];
            unsigned stream=be32(effect_body+foff+16);
            if(!f->length||f->length>512||stream>1316768-f->length||f->startframe||!f->type||(f->type>12&&f->type!=40))native_fail("unsupported target effect scalar track");
            validate_stream(effect_body+stream,f->length,f->frac_value,f->frac_slope);f->ad=effect_body+stream;
            /* Model9's child channel12 changes only JOBJ_HIDDEN. Keep its
             * bounded source validation, but omit the drawing-only track.
             * Model10 emits on its child channel40, which remains attached. */
            if(index!=9||f->type!=12){*tail=f;tail=&f->next;}
            foff=be32(effect_body+foff);
        }
        if(!aobj->fobjdesc)anim->aobjdesc=NULL;
    }
    if(tracks!=expected_tracks)native_fail("unsupported target effect track count");
    native_target_effect_models[index].lifetime=lifetime;
    native_target_effect_models[index].model_desc.joint=&native_effect_joints[slot][0];
    native_target_effect_models[index].model_desc.animjoint=&native_effect_anims[slot][0];
    /* Material/shape tracks update rendered descriptors only. Keep the source
     * effect lifetime, joint tracks, scheduler insertion and particle events. */
}
static void native_normal_effect_prepare(void)
{
    /* Original normal-impact model KEY channels request generators6/306 or
     * 2/306/307. Generators2/6 create children0/1 and4/5 respectively. Pin
     * every bounded header and inline script before the original parser. */
    static const unsigned ids[]={0,1,2,4,5,6,306,307};
    static const unsigned offsets[]={3408,3656,3752,3936,4032,4136,38672,38768};
    static const unsigned sizes[]={248,96,72,96,104,72,96,104};
    static const u64 headers[]={0xdfa2c14ebfbb7baaULL,0x69e6ab4aeeef0877ULL,0x71ac49c96df17c47ULL,0xbc8cf7a5bf1fe2c9ULL,0x92a06273f6fc28b6ULL,0x3e608a2364eb0cbeULL,0x11e94a9bbb2fc975ULL,0xc958d8fd91a2159aULL};
    static const u64 scripts[]={0x02aa423aeed09d1eULL,0xeeccb70b0a38e63cULL,0xf7518ad7a8b22ddfULL,0x6ebe7229f863ea1aULL,0x448d67cafd24b59aULL,0x902641313de62687ULL,0xf60607b0de630ea5ULL,0xe39f28239f6cf14aULL};
    for(unsigned i=0;i<ARRAY_SIZE(ids);++i){
        unsigned offset=1024+be32(effect_body+1036+4*ids[i]),size=sizes[i];
        if(offset!=offsets[i]||(ids[i]==591?be32(effect_body+4):1024+be32(effect_body+1040+4*ids[i]))!=offset+size)
            native_fail("unsupported normal hit particle descriptor extent");
        u64 header=14695981039346656037ULL,script=header;
        for(unsigned j=0;j<60;++j){header^=effect_body[offset+j];header*=1099511628211ULL;}
        for(unsigned j=60;j<size;++j){script^=effect_body[offset+j];script*=1099511628211ULL;}
        if(header!=headers[i])native_fail("unsupported normal hit particle descriptor header");
        if(script!=scripts[i])native_fail("unsupported normal hit particle script extent");
        unsigned char* memory=HSD_MemAlloc(size);memcpy(memory,effect_body+offset,size);
        HSD_PSCmdList* desc=(void*)memory;
        desc->type=be16(effect_body+offset);desc->texGroup=be16(effect_body+offset+2);
        desc->genLife=be16(effect_body+offset+4);desc->life=be16(effect_body+offset+6);
        desc->kind=be32(effect_body+offset+8)|0x08000000;
        if(desc->texGroup>=ARRAY_SIZE(textures))native_fail("unsupported normal hit particle descriptor header");
        for(unsigned field=12;field<60;field+=4){u32 bits=be32(effect_body+offset+field);memcpy(memory+field,&bits,4);}
        commands[ids[i]]=desc;
    }
    static const unsigned groups[]={2,3,5,24,32};
    static const unsigned texture_offsets[]={101632,298304,344512,744672,853152};
    static const unsigned texture_headers[][5]={{6,3,0,128,128},{2,9,2,128,128},{4,3,0,128,128},{1,1,0,64,64},{4,1,0,64,64}};
    for(unsigned i=0;i<ARRAY_SIZE(groups);++i){
        unsigned offset=72704+be32(effect_body+72708+4*groups[i]);
        if(offset!=texture_offsets[i])native_fail("unsupported normal hit texture metadata root");
        for(unsigned field=0;field<5;++field)if(be32(effect_body+offset+field*4)!=texture_headers[i][field])
            native_fail("unsupported normal hit texture metadata");
        if(be32(effect_body+offset+20))native_fail("unsupported normal hit texture palette");
        HSD_PSTexGroup* desc=HSD_MemAlloc(sizeof(*desc));memset(desc,0,sizeof(*desc));
        desc->num=texture_headers[i][0];desc->fmt=texture_headers[i][1];desc->tlutfmt=texture_headers[i][2];
        desc->width=texture_headers[i][3];desc->height=texture_headers[i][4];textures[groups[i]]=desc;
    }
    static const unsigned joints9[]={1139688,1139752},anims9[]={1139912,1139932};
    static const unsigned joints10[]={1140024,1140088},anims10[]={1140204,1140224};
    native_effect_model(9,2,2,joints9,anims9,1139968,1140000,10.f,10.f,2);
    native_effect_model(10,3,2,joints10,anims10,1140244,1140268,8.f,8.f,1);
}
bool native_thunder_particle_stream(const u8* stream)
{
    if(!native_caps.thunder)return false;
    for(unsigned i=588;i<=591;++i)if(commands[i]&&stream==commands[i]->cmdList)return true;
    return false;
}
static void native_thunder_effect_prepare(void)
{
    /* Original cloud1219 generator588 and three children. Full raw header
     * and bounded inline bytecode pins precede any SDK pointer/parser read. */
    static const unsigned ids[]={588,589,590,591};
    static const unsigned offsets[]={72216,72296,72416,72552};
    static const unsigned sizes[]={80,120,136,152};
    static const u64 headers[]={0x504852f33ebbbc93ULL,0x35edf7344bc0f33eULL,0x7f8213859bf8d6efULL,0x8e93935006a09a28ULL};
    static const u64 scripts[]={0xa22b8507010938d5ULL,0x5e8639e9f41e0689ULL,0x5bf5917e027b8e13ULL,0x721617dcd8761876ULL};
    for(unsigned i=0;i<ARRAY_SIZE(ids);++i){
        unsigned offset=1024+be32(effect_body+1036+4*ids[i]),size=sizes[i];
        if(offset!=offsets[i]||(ids[i]==591?be32(effect_body+4):1024+be32(effect_body+1040+4*ids[i]))!=offset+size)
            native_fail("unsupported Thunder cloud particle descriptor extent");
        u64 header=14695981039346656037ULL,script=header;
        for(unsigned j=0;j<60;++j){header^=effect_body[offset+j];header*=1099511628211ULL;}
        for(unsigned j=60;j<size;++j){script^=effect_body[offset+j];script*=1099511628211ULL;}
        if(header!=headers[i])native_fail("unsupported Thunder cloud particle descriptor header");
        if(script!=scripts[i])native_fail("unsupported Thunder cloud particle script extent");
        unsigned char* memory=HSD_MemAlloc(size);memcpy(memory,effect_body+offset,size);
        HSD_PSCmdList* desc=(void*)memory;
        desc->type=be16(effect_body+offset);desc->texGroup=be16(effect_body+offset+2);
        desc->genLife=be16(effect_body+offset+4);desc->life=be16(effect_body+offset+6);
        desc->kind=be32(effect_body+offset+8)|0x08000000;
        if(desc->texGroup>=ARRAY_SIZE(textures))native_fail("unsupported Thunder cloud particle descriptor header");
        for(unsigned field=12;field<60;field+=4){u32 bits=be32(effect_body+offset+field);memcpy(memory+field,&bits,4);}
        commands[ids[i]]=desc;
    }
    unsigned offset=72704+be32(effect_body+72708+4*25);
    static const unsigned header[]={3,3,0,64,64,0};
    if(offset!=748800)native_fail("unsupported Thunder cloud texture metadata root");
    for(unsigned i=0;i<6;++i)if(be32(effect_body+offset+4*i)!=header[i])native_fail("unsupported Thunder cloud texture metadata");
    HSD_PSTexGroup* desc=HSD_MemAlloc(sizeof(*desc));memset(desc,0,sizeof(*desc));
    desc->num=3;desc->fmt=3;desc->width=64;desc->height=64;textures[25]=desc;
}

static void native_failure_effect_prepare(void)
{
    /* Original model25 channel40 key13568 selects bank0 generator212. Its
     * inline script creates only these eight children, including the two
     * delayed children215/223. Pin the full header and bytecode extents. */
    /* Original stock-loss callback creates link1 generator247 after the
     * particle callback. Its four children248..251 start the following tick.
     * Retained rng-failure-01 proves these real headers and inline streams. */
    static const unsigned ids[]={212,213,214,215,216,217,222,223,224,247,248,249,250,251};
    static const unsigned offsets[]={27496,27584,27696,27824,27960,28072,28880,28992,29152,31856,31936,32096,32192,32280};
    static const unsigned sizes[]={88,112,128,136,112,112,112,160,136,80,160,96,88,120};
    static const u64 headers[]={0x5b42f6d59995ffaaULL,0x2270c99d91eded18ULL,0x49823e763f70cea9ULL,0xb10c8dcae09e48eeULL,0x0671bbc251f18ac6ULL,0x83865da55f8cbd2eULL,0xc67a322db96bf2c9ULL,0xa0ae1516e708501fULL,0x2ea01ba88f52670aULL,0x864c449d27b6ae72ULL,0x88eb88d0099b53efULL,0x928490e4b580b9b6ULL,0xd4b45d00dc224ccbULL,0xd29920735078c331ULL};
    static const u64 scripts[]={0xe063577bef35ba8cULL,0x28e21d993f632647ULL,0xd5ffe7d2ba864bb7ULL,0x401d644c092ff9b5ULL,0x6edff2171f0d13b9ULL,0x60d3b5a0621e0864ULL,0xa494af8847deadcbULL,0x289948baf857abceULL,0x13416941e4d10c4fULL,0x0041f94133367043ULL,0xb56e4f0faa8d51fdULL,0x261d1848ea0149e5ULL,0x1247b92be4116966ULL,0xef475afe4b0f5974ULL};
    for(unsigned i=0;i<ARRAY_SIZE(ids);++i){
        unsigned offset=1024+be32(effect_body+1036+4*ids[i]),size=sizes[i];
        if(offset!=offsets[i]||(ids[i]==591?be32(effect_body+4):1024+be32(effect_body+1040+4*ids[i]))!=offset+size)
            native_fail(ids[i]>=247?"unsupported stock-loss particle descriptor extent":"unsupported bottom-death particle descriptor extent");
        u64 header=14695981039346656037ULL,script=header;
        for(unsigned j=0;j<60;++j){header^=effect_body[offset+j];header*=1099511628211ULL;}
        for(unsigned j=60;j<size;++j){script^=effect_body[offset+j];script*=1099511628211ULL;}
        if(header!=headers[i]||script!=scripts[i])native_fail(ids[i]>=247?"unsupported stock-loss particle descriptor/script":"unsupported bottom-death particle descriptor/script");
        unsigned char* memory=HSD_MemAlloc(size);memcpy(memory,effect_body+offset,size);
        HSD_PSCmdList* desc=(void*)memory;
        desc->type=be16(effect_body+offset);desc->texGroup=be16(effect_body+offset+2);
        desc->genLife=be16(effect_body+offset+4);desc->life=be16(effect_body+offset+6);
        desc->kind=be32(effect_body+offset+8)|0x08000000;
        for(unsigned field=12;field<60;field+=4){u32 bits=be32(effect_body+offset+field);memcpy(memory+field,&bits,4);}
        commands[ids[i]]=desc;
    }
    static const unsigned groups[]={0,24,25},texture_offsets[]={72864,744672,748800};
    static const unsigned texture_headers[][5]={{3,3,2,64,64},{1,1,0,64,64},{3,3,0,64,64}};
    for(unsigned i=0;i<ARRAY_SIZE(groups);++i){
        unsigned offset=72704+be32(effect_body+72708+4*groups[i]);
        if(offset!=texture_offsets[i])native_fail("unsupported bottom-death texture metadata root");
        for(unsigned field=0;field<5;++field)if(be32(effect_body+offset+field*4)!=texture_headers[i][field])
            native_fail("unsupported bottom-death texture metadata");
        if(be32(effect_body+offset+20))native_fail("unsupported bottom-death texture palette");
        HSD_PSTexGroup* desc=HSD_MemAlloc(sizeof(*desc));memset(desc,0,sizeof(*desc));
        desc->num=texture_headers[i][0];desc->fmt=texture_headers[i][1];desc->tlutfmt=texture_headers[i][2];
        desc->width=texture_headers[i][3];desc->height=texture_headers[i][4];textures[groups[i]]=desc;
    }
    static const unsigned joint_offsets[]={1197320,1197384,1197448,1197512,1197576,1197640};
    static const unsigned anim_offsets[]={1198672,1198692,1198712,1198732,1198752,1198772};
    native_effect_model(25,1,6,joint_offsets,anim_offsets,1199332,0,50.099998474121094f,50.f,22);
}
/* Mario's common landing puff: retain channel40 generator10 and its RNG. */
static void native_mario_landing_effect_prepare(void)
{
    static const unsigned joints[]={1157256,1157320,1157384,1157448,1157512,1157576,1157640,1157704};
    static const unsigned anims[]={1158688,1158708,1158728,1158748,1158768,1158788,1158808,1158828};
    native_effect_model(24,4,8,joints,anims,1159464,0,12.f,12.f,24);
    static const unsigned cast_joints[]={1163272,1163336},cast_anims[]={1163600,1163620};
    native_effect_model(17,5,2,cast_joints,cast_anims,1163736,1163768,16.f,16.f,5);
    static const unsigned ids[]={10,20,21,22,23,24,63,64,263,264,265,272};
    for(unsigned i=0;i<ARRAY_SIZE(ids);++i){
        unsigned index=ids[i],offset=1024+be32(effect_body+1036+4*index);
        unsigned end=1024+be32(effect_body+1040+4*index);
        if(offset>1316768-60||end>1316768||end<offset+60)native_fail("invalid common movement particle bounds");
        u8* memory=HSD_MemAlloc(end-offset);memcpy(memory,effect_body+offset,end-offset);
        HSD_PSCmdList* desc=(void*)memory;
        desc->type=be16(effect_body+offset);desc->texGroup=be16(effect_body+offset+2);
        desc->genLife=be16(effect_body+offset+4);desc->life=be16(effect_body+offset+6);
        desc->kind=be32(effect_body+offset+8)|0x08000000;
        for(unsigned field=12;field<60;field+=4){u32 word=be32(effect_body+offset+field);memcpy(memory+field,&word,4);if(!isfinite(*(float*)(memory+field)))native_fail("nonfinite common particle attribute");}
        if((desc->type && !(index==24&&desc->type==5))||desc->texGroup>=ARRAY_SIZE(textures)||!textures[desc->texGroup])native_fail("unsupported movement particle texture/type");
        commands[index]=desc;
    }
}
static void native_target_effect_prepare(void)
{
    static const unsigned generators[]={7,8,9,12,13,14,15,16,17,18,19,94,332,476,477,478,479,480,481,482,483,484};
    static const unsigned descriptor_offsets[]={4208,4352,4480,4784,4864,5056,5152,5256,5368,5448,5536,14416,41336,58504,58600,58744,58872,58968,59072,59184,59304,59440};
    static const unsigned descriptor_sizes[]={144,128,72,80,192,96,104,112,80,88,104,96,104,96,144,128,96,104,112,120,136,128};
    for(unsigned i=0;i<ARRAY_SIZE(generators);++i){
        unsigned index=generators[i],offset=1024+be32(effect_body+1036+4*index),size=descriptor_sizes[i];
        if(offset!=descriptor_offsets[i]||1024+be32(effect_body+1036+4*(index+1))!=offset+size)native_fail("unsupported target effect descriptor extent");
        unsigned char* memory=HSD_MemAlloc(size);memcpy(memory,effect_body+offset,size);
        HSD_PSCmdList* desc=(void*)memory;
        desc->type=be16(effect_body+offset);desc->texGroup=be16(effect_body+offset+2);desc->genLife=be16(effect_body+offset+4);desc->life=be16(effect_body+offset+6);desc->kind=be32(effect_body+offset+8)|0x08000000;
        if(desc->texGroup>=ARRAY_SIZE(textures))native_fail(index==12?"unsupported electric hit effect descriptor":"unsupported target particle descriptor header");
        for(unsigned field=12;field<60;field+=4){u32 word=be32(effect_body+offset+field);memcpy(memory+field,&word,4);if(!isfinite(*(float*)(memory+field)))native_fail("nonfinite target effect descriptor");}
        commands[index]=desc;
    }
    static const unsigned char electric_script[]={0xa5,0,13,0xa5,0,14,0xa5,0,15,0xa5,0,16,0xa5,0,17,0xa5,0,18,0xff};
    HSD_PSCmdList* electric=commands[12];
    if(electric->type||electric->texGroup!=6||electric->genLife!=1||electric->life!=1||
       electric->kind!=0x08000000||electric->grav||electric->fric||electric->vx||electric->vy||electric->vz||
       electric->radius!=1.f||electric->angle||electric->random!=-1.f||electric->size!=1.f||
       electric->param1||electric->param2||electric->param3)
        native_fail("unsupported electric hit effect descriptor");
    if(memcmp(electric->cmdList,electric_script,sizeof(electric_script)))
        native_fail("unsupported electric hit particle script");
    static const unsigned char break_script[]={0xa5,1,0xdd,0xef,1,0xde,3,0xa5,1,0xdf,0xef,1,0xe0,3,0xef,1,0xe1,3,0xef,1,0xe2,3,0xef,1,0xe3,3,0xef,1,0xe4,3,0xff};
    HSD_PSCmdList* broken=commands[476];
    if(broken->type||broken->texGroup!=7||broken->genLife!=1||broken->life!=8||
       broken->kind!=0x08000000||broken->grav||broken->fric||broken->vx||broken->vy||broken->vz||
       broken->radius||broken->angle||broken->random!=-1.f||broken->size||
       broken->param1||broken->param2||broken->param3)
        native_fail("unsupported target break effect descriptor");
    if(memcmp(broken->cmdList,break_script,sizeof(break_script)))
        native_fail("unsupported target break particle script");
    /* Fingerprint each bounded inline bytecode extent before the original
     * interpreter reads it, including its terminator/alignment bytes. These
     * are fixed EfCo scripts, not a general particle-bytecode decoder. */
    static const u64 script_fingerprints[]={
        0x4fa15098f63e133bULL,0x6129c6650d37bf60ULL,0x27ddfe0fe76d2ea9ULL,
        0xb7fec4116b9d7a03ULL,0xbcc890ee285e5daeULL,0x98b95d60b0926df6ULL,
        0xfb52f84ce7f7bcefULL,0x32fb3f988d11a799ULL,0x9aa9c266948de88fULL,
        0xe90c8e699cfe9ad1ULL,0x0aa8b9ee2bdb62beULL,0x026ec69f58301251ULL,
        0x664d085e16956bbeULL,0xa0c8aac1738a71b8ULL,0xa3115b8ff9f2136cULL,
        0xba2d99b3e8b8107fULL,0xe149d606b01ce11aULL,0x20ea70b2997858f6ULL,
        0x59ed6eb47531dfaeULL,0x4a7a2026efd83a84ULL,0x6c6f1e9ea5ff2139ULL,
        0xe9cd59f4a2b09d73ULL};
    static const u64 header_fingerprints[]={
        0xda64a52593ee32c6ULL,0x6d2a9ba92a8c0db9ULL,0x71ac49c96df17c47ULL,
        0x89eb3f72512f0674ULL,0x88eb88d0099b53efULL,0xc97c44aeb0185697ULL,
        0xbc384589c47cf6f8ULL,0x8159363bfd9934a2ULL,0x158951fc78a75f4bULL,
        0x63bb8f45bc633844ULL,0x9fdc98ea96a3a014ULL,0xdb4bd61ebb98fc8fULL,
        0xa31deab742d52f1eULL,0xdfd09b34c772045cULL,0x003926e8fa9e5fe9ULL,
        0x707f13640d97cd3aULL,0x6234395fb2422b27ULL,0xc54df91afb903a5aULL,
        0xb7c7115f86195329ULL,0x6a7f1a203250e800ULL,0xaaea9c77f9bc35a9ULL,
        0xf32298705681cdaaULL};
    _Static_assert(ARRAY_SIZE(script_fingerprints)==ARRAY_SIZE(generators),"effect script pin count");
    _Static_assert(ARRAY_SIZE(header_fingerprints)==ARRAY_SIZE(generators),"effect header pin count");
    for(unsigned i=0;i<ARRAY_SIZE(generators);++i){
        u64 header_hash=14695981039346656037ULL;
        for(unsigned j=0;j<60;++j){header_hash^=effect_body[descriptor_offsets[i]+j];header_hash*=1099511628211ULL;}
        if(header_hash!=header_fingerprints[i])native_fail("unsupported target particle descriptor header");
        u64 hash=14695981039346656037ULL;
        for(unsigned j=60;j<descriptor_sizes[i];++j){hash^=effect_body[descriptor_offsets[i]+j];hash*=1099511628211ULL;}
        if(hash!=script_fingerprints[i])native_fail("unsupported target particle script extent");
    }
    if(be32(effect_body+72704)!=36)native_fail("unsupported common effect texture table");
    static const unsigned groups[]={2,4,5,6,7,8,11,12,13,15,22,23,32};
    for(unsigned i=0;i<ARRAY_SIZE(groups);++i){
        unsigned index=groups[i],offset=72704+be32(effect_body+72708+4*index);
        if(offset>1316768-24)native_fail("effect texture header outside archive");
        HSD_PSTexGroup* desc=HSD_MemAlloc(sizeof(*desc));memset(desc,0,sizeof(*desc));
        desc->num=be32(effect_body+offset);desc->fmt=be32(effect_body+offset+4);desc->tlutfmt=be32(effect_body+offset+8);desc->width=be32(effect_body+offset+12);desc->height=be32(effect_body+offset+16);desc->palnum=be16(effect_body+offset+20);desc->palflag=be16(effect_body+offset+22);
        if(!desc->num||!desc->width||!desc->height||desc->palflag)native_fail("unsupported effect texture palette");textures[index]=desc;
    }
    static const unsigned joint_offsets[]={1130632,1130696,1130760,1130824,1130888,1130952,1131016};
    static const unsigned anim_offsets[]={1131928,1131948,1131968,1131988,1132008,1132028,1132048};
    native_effect_model(5,0,7,joint_offsets,anim_offsets,1132952,0,20.f,60.f,23);
    if(native_integrated_failure)native_failure_effect_prepare();
    if(native_caps.normal_effect_rng)native_normal_effect_prepare();
    if(native_caps.thunder)native_thunder_effect_prepare();
    if(native_setup.fighter==Ft_Kind_Mario)native_mario_landing_effect_prepare();
    efAsync_DatEntries[0].data=native_target_effect_models;
    HSD_ObjAllocInit(&efLib_AllocData,sizeof(EF_Effect),4);
    HSD_JObjSetDPtclCallback(efLib_Cb_DPtcl);
}
