/* Typed common generator data; original generator/particle bodies step it. */
#include "host.h"
#include "package.h"
#include "runtime_setup.h"
#include "native_fighter.h"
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
#include <melee/ef/efdata.h>
#include <melee/ef/eflib.h>
#include <melee/ef/types.h>
#include <sysdolphin/baselib/aobj.h>
#include <sysdolphin/baselib/fobj.h>
#include <sysdolphin/baselib/objalloc.h>

static unsigned char* effect_body;
extern EF_DAT_Entry efAsync_DatEntries[51];
_Static_assert(offsetof(HSD_PSCmdList,cmdList)==60,"source inline particle script offset");
extern HSD_Particle* hsd_804D0908[16];
static uint32_t be32(const void* ptr){const uint8_t* p=ptr;return (uint32_t)p[0]<<24|(uint32_t)p[1]<<16|(uint32_t)p[2]<<8|p[3];}
static unsigned be16(const void* ptr){const uint8_t* p=ptr;return (unsigned)p[0]<<8|p[1];}
#include "effect_generic.inc"

void native_stage_particle_bank(const u8* archive, u32 size, u32 cmd, u32 tex)
{
    native_particle_bank(30, archive, size, cmd, tex);
}

void native_landing_effect_prepare(const char* path)
{
    FILE* f=fopen(path,"rb");unsigned char header[12];
    if(!f||fread(header,1,12,f)!=12||memcmp(header,"BTTFX01\0",8)||
       header[8]!=0xa0||header[9]!=0x17||header[10]!=0x14||header[11])native_fail("invalid effect package header");
    effect_body=HSD_MemAlloc(1316768);
    if(fread(effect_body,1,1316768,f)!=1316768)native_fail("invalid effect package size");
    hsd_8039D354(0);hsd_80398A08(0);
    native_diagnostic_bind_context((void*)efLib_particles_proc_main,(void*)efLib_particles_proc_aux);
    psInitAppSRT(0,sizeof(HSD_psAppSRT));
    /* Course and DTM runs type whole effect banks (effect_generic.inc). */
    native_effect_bank(0,effect_body,1316768);
    extern void native_course_prepare_particles(void);
    native_course_prepare_particles();
    /* A kind without a fighter bank (efAsync_LoadSync's index -1) packs none. */
    if(native_fighter()->effect_section)
        native_effect_section(f,native_fighter()->effect_section,native_fighter()->effect_bank);
    if(fgetc(f)!=EOF)native_fail("invalid effect package size");fclose(f);
    HSD_ObjAllocInit(&efLib_AllocData,sizeof(EF_Effect),4);
    HSD_JObjSetDPtclCallback(efLib_Cb_DPtcl);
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
