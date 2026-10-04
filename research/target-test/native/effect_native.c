/* Typed common generator data; original generator/particle bodies step it. */
#include "host.h"
#include "runtime_setup.h"
#include <melee/ft/forward.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sysdolphin/baselib/generator.h>
#include <sysdolphin/baselib/memory.h>
#include <sysdolphin/baselib/particle.h>
#include <sysdolphin/baselib/psstructs.h>
#include <sysdolphin/baselib/psappsrt.h>
#include <sysdolphin/baselib/gobj.h>
#include <sysdolphin/baselib/gobjproc.h>
#include <melee/ef/eflib.h>
#include <melee/ef/types.h>

static HSD_PSCmdList* commands[592];
static HSD_PSTexGroup* textures[256];
static unsigned char* effect_body;
_Static_assert(offsetof(HSD_PSCmdList,cmdList)==60,"source inline particle script offset");
extern HSD_Particle* hsd_804D0908[16];
static uint32_t be32(const void* ptr){const uint8_t* p=ptr;return (uint32_t)p[0]<<24|(uint32_t)p[1]<<16|(uint32_t)p[2]<<8|p[3];}
static unsigned be16(const void* ptr){const uint8_t* p=ptr;return (unsigned)p[0]<<8|p[1];}
#include "effect_target.inc"
#include "effect_mario.inc"
#include "effect_generic.inc"

void native_landing_effect_prepare(const char* path)
{
    FILE* f=fopen(path,"rb");unsigned char header[12];
    if(!f||fread(header,1,12,f)!=12||memcmp(header,"BTTFX01\0",8)||
       header[8]!=0xa0||header[9]!=0x17||header[10]!=0x14||header[11])native_fail("invalid effect package header");
    effect_body=HSD_MemAlloc(1316768);
    if(fread(effect_body,1,1316768,f)!=1316768)native_fail("invalid effect package size");
    hsd_8039D354(0);hsd_80398A08(0);
    native_diagnostic_bind_context((void*)efLib_particles_proc_main,(void*)efLib_particles_proc_aux);
    if(native_integrated_target)psInitAppSRT(0,sizeof(HSD_psAppSRT));
    if(native_integrated_course){
        /* Course and DTM runs type whole effect banks (effect_generic.inc). */
        native_effect_bank(0,effect_body,1316768);
        if(native_setup.fighter==Ft_Kind_Pichu)native_effect_section(f,"BTTFXPK1",7);
        else if(native_setup.fighter==Ft_Kind_Mario)native_effect_section(f,"BTTFXMR1",1);
        if(fgetc(f)!=EOF)native_fail("invalid effect package size");fclose(f);
        HSD_ObjAllocInit(&efLib_AllocData,sizeof(EF_Effect),4);
        HSD_JObjSetDPtclCallback(efLib_Cb_DPtcl);
        hsd_804D7900=efLib_Cb_PtclAppSRTHook;
        HSD_GObj_SetupProc(GObj_Create(8,11,1),efLib_particles_proc_main,15);
        HSD_GObj_SetupProc(GObj_Create(8,12,1),efLib_particles_proc_aux,15);
        return;
    }
    if(native_integrated_target && native_setup.fighter==23)native_projectile_effect_prepare(f);
    if(native_integrated_target&&native_setup.fighter==Ft_Kind_Mario)native_mario_effect_prepare(f);
    if(fgetc(f)!=EOF)native_fail("invalid effect package size");fclose(f);
    if(be32(effect_body)!=1024||be32(effect_body+4)!=72704||be32(effect_body+8)||
       be32(effect_body+1024)!=0x420000||be32(effect_body+1028)||be32(effect_body+1032)!=592)
        native_fail("invalid common effect roots/bank");
    static const unsigned indices[]={60,89,150,151,152,539};
    static const unsigned offsets[]={9624,12840,19488,19680,19872,64664};
    for(unsigned i=0;i<6;++i){
        unsigned index=indices[i];uint32_t relative=be32(effect_body+1036+index*4);
        if(relative!=offsets[i])native_fail("unsupported effect hook identity");
        if(relative>1316768-1024-104)native_fail("effect descriptor outside archive");
        const uint8_t* raw=effect_body+1024+relative;
        /* Hook-only records retain distinct real cmdList identity; 60 and89
         * are executable. All six source headers are pointer-free. */
        unsigned char* memory=HSD_MemAlloc(104);memcpy(memory,raw,104);
        HSD_PSCmdList* desc=(HSD_PSCmdList*)memory;
        desc->type=be16(raw);desc->texGroup=be16(raw+2);desc->genLife=be16(raw+4);desc->life=be16(raw+6);
        desc->kind=be32(raw+8)|0x08000000;
        for(unsigned offset=12;offset<60;offset+=4){uint32_t word=be32(raw+offset);memcpy(memory+offset,&word,4);}
        commands[index]=desc;
    }
    if(native_integrated_target)native_target_effect_prepare();
    HSD_PSCmdList* c=commands[60];
    const unsigned char script[]={0xa0,0,0x40,0x40,0,0,0xa0,15,0x40,0xa0,0,0,0xcf,0,255,255,255,255,0xad,0xdf,0,255,255,255,0,0x40,0,3,0x40,1,3,0x40,2,3,0xcf,6,255,255,255,0,0x40,3,6,255};
    if(be32(effect_body+1276)!=9624||c->type||c->texGroup!=11||c->genLife!=4||c->life!=15||
       c->kind!=0x08000003||c->grav!=-0.05f||c->fric!=0.9f||c->vx||c->vy!=2||c->vz||
       c->radius!=-1||c->angle!=1.4835298f||c->random!=-3||c->size||c->param1||c->param2||c->param3||
       memcmp(c->cmdList,script,sizeof(script)))native_fail("unsupported landing generator/script");
    HSD_PSCmdList* j=commands[89];
    const unsigned char jump_script[]={0xac,0,0x3f,0xc0,0,0,0x40,0x40,0,0,0xcf,0,0x9c,0x9c,0x9c,0x5a,0xad,0xdf,0,0x2e,0x2e,0x2e,0,0xcf,0x15,0x7d,0x7d,0x7d,0,0x40,5,10,0xa2,0x3a,0x83,0x12,0x6f,0x40,5,10,0xff,0x85,0x6c,0x60};
    if(j->type||j->texGroup!=11||j->genLife!=6||j->life!=20||j->kind!=0x08000001||j->grav!=0.04f||j->fric||j->vx||j->vy!=-0.1f||j->vz||j->radius!=2||j->angle!=0.7853981256484985f||j->random!=-0.7f||j->size!=6||j->param1||j->param2||j->param3||memcmp(j->cmdList,jump_script,sizeof(jump_script)))native_fail("unsupported jump generator/script");
    const uint8_t* tex=effect_body+655168;
    if(be32(effect_body+72752)!=582464||be32(tex)!=6||be32(tex+4)||be32(tex+8)||
       be32(tex+12)!=32||be32(tex+16)!=32||be32(tex+20))native_fail("unsupported effect texture metadata");
    psCmdListArray[0]=592;ptclref_804D0E5C[0]=commands;psTexGroupArray[0]=textures;
    hsd_804D7900=efLib_Cb_PtclAppSRTHook;
    HSD_GObj_SetupProc(GObj_Create(8,11,1),efLib_particles_proc_main,15);
    HSD_GObj_SetupProc(GObj_Create(8,12,1),efLib_particles_proc_aux,15);
}

void native_landing_effect_emit(void)
{
    unsigned generators=0,particles=0,children=0;float random=0;unsigned life=0;
    for(HSD_Generator* g=hsd_804D78FC;g;g=g->next){++generators;children+=g->numChild;random=g->random;life=g->genLife;}
    for(HSD_Particle* p=hsd_804D0908[0];p;p=p->next)++particles;
    printf("{\"landing_effect\":true,\"generators\":%u,\"particles\":%u,\"children\":%u,\"generator_life\":%u,\"random\":%.9g,\"rng_draws\":%u}\n",generators,particles,children,life,random,native_rng_draw_count());
}
