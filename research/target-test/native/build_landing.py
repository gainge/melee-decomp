"""Retain bounded landing effect RNG and lifetime through original SDK bodies."""
import re
from sdk_math import definition

def generate_landing(root,out,append,fall):
    sources=['src/sysdolphin/baselib/psappsrt.c'];ledger=['src/sysdolphin/baselib/psappsrt.c','src/sysdolphin/baselib/psappsrt.h']
    append(fall,'src/melee/pl/pl_040D.c',('pl_80041280',))
    append(fall,'src/melee/gr/ground.c',('Ground_801C5700',))
    append(fall,'src/melee/ft/ftcommon.c',('ftCommon_8007EFC0',))
    append(fall,'src/melee/ft/kinds/ftCommon/ftCo_SquatWait.c',('ftCo_SquatWait_CheckInput',),'void fn_800D62C4(Fighter_GObj*);\n')
    # mplib.c compiles whole; its course diagnostics are registered in whole_units.py.
    ledger.append("research/target-test/native/platform_numeric.py")
    for name in ('particle','generator'):
        source='src/sysdolphin/baselib/'+name+'.c'
        text=(root/source).read_text()
        text='#include <melee/ft/forward.h>\n'+text
        text=re.sub(r'#include "([^"]+)"',r'#include <sysdolphin/baselib/\1>',text)
        if name=='particle':
            texture_body,texture_line=definition(text,'psEnableTexture')
            text=text.replace(texture_body,'static inline void psEnableTexture(HSD_Particle* pp,u8* const* textures){(void)pp;(void)textures;/* Texture pointer lookup sets only the drawing DispTexture bit; output omitted. */}')
            body,line=definition(text,'psReadFloat')
            replacement='static inline void psReadFloat(u8** stream){u8* p=*stream;u32 word=0;for(unsigned i=0;i<4;++i)word=(word<<8)|*p++;hsd_804D78D0=word;*stream=p;}'
            text=text.replace(body,replacement)
        if name=='generator':
            # The effects diagnostic profile brackets the generator update pass.
            original='void hsd_8039EE24(u32 mask)\n{'
            if text.count(original)!=1:raise ValueError('original generator update changed')
            text=text.replace(original,'void native_original_hsd_8039EE24(u32 mask)\n{')
            text+=('\nvoid hsd_8039EE24(u32 mask){native_diagnostic_context("hsd_8039EE24",false);'
                   'native_original_hsd_8039EE24(mask);native_diagnostic_context("hsd_8039EE24",true);}\n')
            # The generators diagnostic family reports the static insertion cursor.
            text+='HSD_Generator* native_generator_cursor(void){return hsd_804D78F8;}\n'
        path=out/('startup_'+name+'.c');path.write_text('#line 1 "'+source+'"\n'+text)
        sources.append(str(path));ledger.append(source)
    # The original renders the particle links after each frame's procs: pass 0
    # advances psFrameNum (psDispParticles) and the first draw pass of a link
    # sorts it into display groups (particleSort), relinking hsd_804D0908 and so
    # the order the next frame's effect passes draw shared RNG in. GX link 7
    # draws links 0 and 2, link 8 draws link 1. The sort is stable, so one per
    # frame stands for every camera pass; the drawing itself is display output.
    append(fall,'src/sysdolphin/baselib/psdisp.c',('psdisp_ParticleSortBucket','HSD_PSDisp_8040C360','psFrameNum',
                                                  'particle_list','particleSort'),
           'extern HSD_Particle* hsd_804D0908[16];\n')
    with fall.open('a') as f:
        f.write('void native_particle_display_order(void){HSD_Particle *sorted,*non_edge;'
                'if(psFrameNum<0xFFU)psFrameNum+=1;else psFrameNum=1;'
                'for(int link=0;link<3;++link)particleSort(link,psFrameNum,&sorted,&non_edge);}\n')
    ledger.append('src/sysdolphin/baselib/psdisp.c')
    source='src/melee/ef/efasync.c';text='#include <melee/ft/forward.h>\n'+(root/source).read_text()
    text=re.sub(r'#include "([^"]+)"',r'#include <melee/ef/\1>',text)
    text=text.replace('void efAsync_QueueFlush(', 'void native_original_landing_effect_flush(').replace('void efAsync_LoadSync(', 'void native_unused_efAsync_LoadSync(').replace('void efAsync_QueueClear(', 'void native_unused_efAsync_QueueClear(')
    # Original PPC80063A10 is fmadds. Its clamped scale is inherited by
    # the normal-impact particle generators through their AppSRT.
    original_scale='f32_1 = (0.04f * (*va_arg(vlist, f32*))) + 0.3f;'
    if text.count(original_scale)!=1:
        raise ValueError('normal-impact scale source changed')
    text=text.replace(original_scale,'f32_1 = fmaf(0.04f, *va_arg(vlist, f32*), 0.3f);')
    # The effects diagnostic profile brackets the deferred effect queue.
    original='void efAsync_QueueProcessDeferred(HSD_GObj* gobj,\n                                  EF_QueuedEffect* queued_effect)\n{'
    if text.count(original)!=1:raise ValueError('original deferred effect queue changed')
    text=text.replace(original,original.replace('efAsync_QueueProcessDeferred','native_original_efAsync_QueueProcessDeferred'))
    text+=('\nvoid efAsync_QueueProcessDeferred(HSD_GObj* gobj,EF_QueuedEffect* queued_effect){'
           'native_diagnostic_context("efAsync_QueueProcessDeferred",false);'
           'native_original_efAsync_QueueProcessDeferred(gobj,queued_effect);'
           'native_diagnostic_context("efAsync_QueueProcessDeferred",true);}\n')
    path=out/'startup_async.c';path.write_text('#line 1 "'+source+'"\n'+text);sources.append(str(path));ledger.append(source)
    source='src/melee/ef/efsync.c';text='#include <melee/ft/forward.h>\n'+(root/source).read_text()
    text=re.sub(r'#include "([^"]+)"',r'#include <melee/ef/\1>',text)
    path=out/'startup_sync.c';path.write_text('#line 1 "'+source+'"\n'+text);sources.append(str(path));ledger.append(source)
    source='src/melee/ef/eflib.c';text=(root/source).read_text()
    data='''#define PTCL_SKIP_LINKNO_0 0x10000
#include <melee/ef/types.h>
extern EF_DAT_Entry efAsync_DatEntries[51];
#define PTCL_SKIP_LINKNO_1 0x20000
#define PTCL_SKIP_LINKNO_2 0x40000
void efLib_Cb_ParticleRender(HSD_Particle*);
void (*lbl_803BF810[3])(HSD_Particle*)={efLib_Cb_ParticleRender,NULL,NULL};
'''
    append(fall,source,('efLib_CreateGenerator_Translate_FacingDir','efLib_Cb_PtclAppSRTHook','efLib_CreateGenerator','efLib_CreateGenerator_AddAppSRT','efLib_particles_proc_main','efLib_particles_proc_aux'),data)
    with fall.open('a') as f:
        f.write('s32 efLib_AnimCount;u32 efLib_LoadKind,efLib_EffectCount;HSD_ObjAllocData efLib_AllocData;EF_ParamEntry efLib_AnimQueue[16],efLib_ParamTable[8];\n')
    append(fall,'src/melee/lb/lb_00B0.c',('lb_8000C1C0','lb_8000C228','lb_8000C290'))
    append(fall,source,('efLib_Create','efLib_Create_Attach','efLib_Create_Attach_Pos','efLib_Update','efLib_SetFlags','efLib_remove_user_data','efLib_Destroy','efLib_DestroyAll','efLib_RemoveLast','eflib_create_generator_add_appsrt','eflib_generator_add_appsrt','efLib_SpawnParticleEffect','efLib_Cb_DPtcl','eflib_create_effect_and_attach','efLib_Create_Attach_Scale','efLib_SetParamAlpha','efLib_SetParamGfxId','efLib_Cb_ftMr_SpecialLw',
        # The remaining create variants and effect callbacks position effect
        # joints and generators only; extracted together so every fighter's
        # effects run their original code.
        'efLib_Create_AttachChild','efLib_Create_AttachChild_Scale','efLib_Create_Attach_Scale_FacingDir',
        'efLib_CreateGenerator_Attach','efLib_CreateGenerator_Attach_AddAppSRT','efLib_CreateGenerator_Attach_Scale',
        'efLib_CreateGenerator_AppSRT_SetScale','efLib_CreateGenerator_AppSRT_SetFacingDir',
        'efLib_CreateGenerator_AppSRT_SetFacingDirScale','efLib_CreateGenerator_AppSRT_SetPos',
        'efLib_Cb_SetOffsetY_FromParamY','efLib_Cb_SetScale_FromParamX','efLib_Cb_SetRotYAndTransition',
        'efLib_Cb_SetJObjOffsetZ','efLib_Cb_SetRotY_FromFighterDir','efLib_Cb_SetRotYZ_FromFighter',
        'efLib_Cb_Fall_FromParamY','efLib_Cb_SetOffset_FromParams','efLib_Cb_LifetimeEndSpawn',
        'efLib_Cb_SetScaleRotY_FromFighter','efLib_Cb_SetRotYZ_FromParamZ_FighterDir','efLib_Cb_ftLg_SpecialLw',
        'efLib_Cb_ftKp_SpecialHi','efLib_Cb_ftCo_Bury','efLib_Cb_AccumOffset_FromParams',
        # Pausing a fighter's effects (hitlag) changes when they advance and draw particle RNG.
        'efLib_PauseAll','efLib_ResumeAll'))
    # Stage particle generator and sound Mario's course raises on a fall.
    append(fall,'src/melee/gr/grlib.c',('grLib_801C96F8',))
    append(fall,'src/melee/gr/ground.c',('Ground_801C53EC',))
    text=fall.read_text()
    text=text.replace('    desc = &((EF_EffectDesc*) efAsync_DatEntries[gfx_id / 1000]', '    native_effect_model_ensure(gfx_id);\n    desc = &((EF_EffectDesc*) efAsync_DatEntries[gfx_id / 1000]')
    # efLib_SetParamAlpha/GfxId index efLib_AnimQueue[16 + i]; the DOL places
    # efLib_ParamTable (0x458F60) directly after efLib_AnimQueue[16]
    # (0x458EE0), so those entries are efLib_ParamTable's.
    for old,new,count in (('EF_ParamEntry* base = efLib_AnimQueue + 0x10;','EF_ParamEntry* base = efLib_ParamTable;',2),
                          ('efLib_AnimQueue[idx + 0x10]','efLib_ParamTable[idx]',4)):
        if text.count(old)!=count:raise ValueError(f'eflib parameter queue source changed: {old}')
        text=text.replace(old,new)
    fall.write_text('void native_effect_model_ensure(int);\n'+text+'\nvoid efLib_SetTevKonstColor(HSD_JObj* jobj,s32 count,u32 konst,u32 tev0){(void)jobj;(void)count;(void)konst;(void)tev0;/* Original writes only TEV drawing colors. */}\n'
                    +'void efLib_Cb_ApplyStoredAlpha(EF_Effect* effect){(void)effect;/* Original writes only material TEV alpha (shield transparency); native effect models carry no materials. */}\n')
    # Original alternative dispatcher; model1000 has no gameplay/event tracks.
    # The typed bank loader checks that boundary before particle creation.
    append(fall,'src/melee/ef/efalt.c',('efAlt_Spawn',),'#define EFALT_VA_ARG(t) va_arg(vlist_arg,t)\n')
    sources.append('research/target-test/native/effect_native.c')
    ledger+=['src/melee/if/ifstock.c','src/melee/ef/efdata.c','research/target-test/native/build_landing.py','research/target-test/native/effect_native.c','research/target-test/native/prepare_effect.py','research/target-test/native/effect_generic.inc']
    return sources,ledger
