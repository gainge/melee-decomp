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
            text='extern bool native_failure_particle_stream(const u8*,int);\nextern bool native_thunder_particle_stream(const u8*);\n'+text
            texture_body,texture_line=definition(text,'psEnableTexture')
            text=text.replace(texture_body,'static inline void psEnableTexture(HSD_Particle* pp,u8* const* textures){(void)pp;(void)textures;/* Texture pointer lookup sets only the drawing DispTexture bit; output omitted. */}')
            body,line=definition(text,'psReadFloat')
            replacement='static inline void psReadFloat(u8** stream){u8* p=*stream;u32 word=0;for(unsigned i=0;i<4;++i)word=(word<<8)|*p++;hsd_804D78D0=word;*stream=p;}'
            text=text.replace(body,replacement)
            text=text.replace('    pp = HSD_ObjAlloc(&hsd_804D0F60.alloc_data);','    if(!native_integrated_course){if(native_integrated_target){if(!(native_setup.fighter==Ft_Kind_Mario&&bank==1&&!linkNo&&gp&&!gp->userfunc&&!palflag&&texGroup<6&&(life==4||life==8||life==12||life==15||life==16))&&!(native_caps.thunder&&!bank&&!linkNo&&gp&&!gp->userfunc&&!palflag&&native_thunder_particle_stream(list)&&((texGroup==11&&(life==0||life==30))||(texGroup==25&&life==60)))&&((linkNo&&(!native_integrated_failure||(linkNo!=1&&linkNo!=2)||bank||!native_failure_particle_stream(list,linkNo)))||!gp||gp->userfunc||palflag||(bank==7?(texGroup>1||(life!=1&&life!=4)):(bank||(((texGroup!=2&&(!native_caps.normal_effect_rng||(texGroup!=3&&texGroup!=24)))&&texGroup!=4&&texGroup!=5&&texGroup!=6&&texGroup!=7&&texGroup!=8&&texGroup!=11&&texGroup!=12&&texGroup!=13&&texGroup!=15&&texGroup!=22&&texGroup!=23&&(texGroup!=32&&(!native_integrated_failure||(texGroup!=0&&texGroup!=24&&texGroup!=25)))))||(life!=1&&life!=2&&life!=3&&life!=4&&life!=6&&life!=8&&life!=10&&life!=12&&life!=15&&life!=16&&life!=18&&life!=19&&life!=20&&(life!=32&&(!native_integrated_failure||(life!=7&&life!=25&&life!=30))))))))native_fail("unsupported target particle constructor");}else if(bank!=0||linkNo!=0||!gp||gp->userfunc||gp->appsrt||(kind!=0x08000003&&(!native_integrated_input||kind!=0x08000001))||texGroup!=11||(life!=15&&(!native_integrated_input||life!=20))||palflag)native_fail("unsupported landing particle constructor");}\n    pp = HSD_ObjAlloc(&hsd_804D0F60.alloc_data);')
        else:
            text='static int native_failure_generator_link(int idx){if(idx==212||idx==213||idx==214||idx==215||idx==216||idx==217||idx==222||idx==223||idx==224)return 2;if(idx>=247&&idx<=251)return 1;return 0;}\n'+text
            text=text.replace('    if (bank >= 0x41) {','    if(!native_integrated_course){if(!(native_setup.fighter==Ft_Kind_Mario&&!linkNo&&bank==1&&idx>=1001&&idx<=1007)&&!(native_setup.fighter==Ft_Kind_Mario&&!linkNo&&!bank&&((idx>=20&&idx<=24)||idx==63||idx==64||idx==10||idx==263||idx==264||idx==265||idx==272))&&!(native_caps.thunder&&!linkNo&&!bank&&idx>=588&&idx<=591)&&((linkNo!=0&&(!native_integrated_failure||bank||linkNo!=native_failure_generator_link(idx)))||(native_integrated_failure&&native_failure_generator_link(idx)&&linkNo!=native_failure_generator_link(idx))||(native_integrated_target&&bank==7?(idx<7000||idx>7003):(bank!=0||(idx!=60&&(!native_caps.normal_effect_rng||(idx!=0&&idx!=1&&idx!=2&&idx!=4&&idx!=5&&idx!=6&&idx!=306&&idx!=307))&&(!native_integrated_input||idx!=89)&&(!native_integrated_target||(idx!=7&&idx!=8&&idx!=9&&idx!=12&&idx!=13&&idx!=14&&idx!=15&&idx!=16&&idx!=17&&idx!=18&&idx!=19&&idx!=94&&idx!=332&&idx!=476&&idx!=477&&idx!=478&&idx!=479&&idx!=480&&idx!=481&&idx!=482&&idx!=483&&(idx!=484&&(!native_integrated_failure||(idx!=212&&idx!=213&&idx!=214&&idx!=215&&idx!=216&&idx!=217&&idx!=222&&idx!=223&&idx!=224&&idx!=247&&idx!=248&&idx!=249&&idx!=250&&idx!=251))))))))))native_fail("unsupported effect generator graph");}\n    if (bank >= 0x41) {',1)
        if name=='generator':
            # The effects diagnostic profile brackets the generator update pass.
            original='void hsd_8039EE24(u32 mask)\n{'
            if text.count(original)!=1:raise ValueError('original generator update changed')
            text=text.replace(original,'void native_original_hsd_8039EE24(u32 mask)\n{')
            text+=('\nvoid hsd_8039EE24(u32 mask){native_diagnostic_context("hsd_8039EE24",false);'
                   'native_original_hsd_8039EE24(mask);native_diagnostic_context("hsd_8039EE24",true);}\n')
        path=out/('startup_'+name+'.c');path.write_text('#line 1 "'+source+'"\n'+text)
        sources.append(str(path));ledger.append(source)
    source='src/melee/ef/efasync.c';text='#include <melee/ft/forward.h>\n'+(root/source).read_text()
    text=re.sub(r'#include "([^"]+)"',r'#include <melee/ef/\1>',text)
    text=text.replace('void efAsync_QueueFlush(', 'void native_original_landing_effect_flush(').replace('void efAsync_LoadSync(', 'void native_unused_efAsync_LoadSync(').replace('void efAsync_QueueClear(', 'void native_unused_efAsync_QueueClear(')
    text=text.replace('    va_start(vlist, jobj);','    if(!native_integrated_course){if(!(native_setup.fighter==Ft_Kind_Mario&&native_integrated_target&&((spawn_kind==5&&(gfx_id==0x404||gfx_id==0x3fe))||(spawn_kind==2&&gfx_id==0x3f6)||(spawn_kind==1&&gfx_id==0x47b))&&jobj)&&(!native_integrated_landing||((spawn_kind!=2||gfx_id!=0x407)&&(!native_integrated_input||spawn_kind!=0||gfx_id!=0x402)&&(!native_integrated_target||((spawn_kind!=6||gfx_id!=0x3ff)&&(spawn_kind!=0||(gfx_id!=0x412&&gfx_id!=0x403)))))||!jobj))native_fail("unsupported landing effect queue request");}\n    va_start(vlist, jobj);')
    text=text.replace('    void* ret_obj;', '    if(!native_integrated_course){if(gfx_id!=0x407&&(native_setup.fighter!=Ft_Kind_Mario||(gfx_id!=0x421&&gfx_id!=0x3ea&&gfx_id!=0x404&&gfx_id!=0x3fe&&gfx_id!=0x3f6&&(gfx_id!=0x47a&&gfx_id!=0x47b)))&&(!native_integrated_input||gfx_id!=0x402)&&(!native_integrated_target||(gfx_id!=0x3ff&&gfx_id!=0x412&&gfx_id!=0x403&&gfx_id!=0x3e9&&(!native_caps.normal_effect_rng||gfx_id!=0x3e8)&&(gfx_id!=0x442&&(!native_integrated_failure||(gfx_id!=0x42b&&gfx_id!=0x474))))))native_fail("unsupported effect dispatch graph");}\n    void* ret_obj;',1)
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
    text=text.replace('    va_list vlist;', '    if(!native_integrated_course){if(gfx_id!=0x407&&(native_setup.fighter!=Ft_Kind_Mario||(gfx_id!=0x421&&gfx_id!=0x3ea&&gfx_id!=0x404&&gfx_id!=0x3fe&&gfx_id!=0x3f6&&(gfx_id!=0x47a&&gfx_id!=0x47b)))&&(!native_integrated_input||gfx_id!=0x402)&&(!native_integrated_target||(gfx_id!=0x3ff&&gfx_id!=0x412&&gfx_id!=0x403&&gfx_id!=0x4bd&&(!native_caps.thunder||gfx_id!=0x4c3)&&gfx_id!=0x3e9&&(!native_caps.normal_effect_rng||gfx_id!=0x3e8)&&(gfx_id!=0x442&&(!native_integrated_failure||(gfx_id!=0x42b&&gfx_id!=0x474))))))native_fail("unsupported synchronous effect graph");}\n    va_list vlist;',1)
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
    append(fall,source,('efLib_Create','efLib_Create_Attach','efLib_Create_Attach_Pos','efLib_Update','efLib_remove_user_data','efLib_Destroy','efLib_DestroyAll','efLib_RemoveLast','eflib_create_generator_add_appsrt','eflib_generator_add_appsrt','efLib_SpawnParticleEffect','efLib_Cb_DPtcl'))
    text=fall.read_text()
    text=text.replace('    desc = &((EF_EffectDesc*) efAsync_DatEntries[gfx_id / 1000]', '    if(native_integrated_course)native_effect_model_ensure(gfx_id);\n    else if(!native_integrated_target||(gfx_id!=5&&(native_setup.fighter!=Ft_Kind_Mario||(gfx_id!=24&&gfx_id!=17))&&(!native_caps.normal_effect_rng||(gfx_id!=9&&gfx_id!=10))&&(!native_integrated_failure||gfx_id!=25))||!efAsync_DatEntries[0].data)native_fail("unsupported target effect model");\n    desc = &((EF_EffectDesc*) efAsync_DatEntries[gfx_id / 1000]')
    fall.write_text('void native_effect_model_ensure(int);\n'+text+'\nvoid efLib_SetTevKonstColor(HSD_JObj* jobj,s32 count,u32 konst,u32 tev0){if(!native_integrated_course&&(!native_integrated_failure||!jobj||count))native_fail("unsupported effect color output");(void)jobj;(void)count;(void)konst;(void)tev0;/* Original writes only TEV drawing colors. */}\n')
    # Original alternative dispatcher; model1000 has no gameplay/event tracks.
    # The typed bank loader checks that boundary before particle creation.
    append(fall,'src/melee/ef/efalt.c',('efAlt_Spawn',),'#define EFALT_VA_ARG(t) va_arg(vlist_arg,t)\n')
    text=fall.read_text()
    body,_=definition(text,'efAlt_Spawn')
    guarded=body.replace('    EF_Effect* effect;', '    if(!native_integrated_course&&(native_setup.fighter!=Ft_Kind_Mario||(gfx_id!=0x47a&&gfx_id!=0x47b)))native_fail("unsupported alternative effect dispatch");\n    EF_Effect* effect;')
    guarded=guarded.replace('ret_obj = efLib_Create_Attach(0x3E8U, gobj, jobj);','ret_obj = native_integrated_course ? efLib_Create_Attach(0x3E8U, gobj, jobj) : NULL; /* Retained probes omit the event-free hand flash. */')
    fall.write_text(text.replace(body,guarded))
    sources.append('research/target-test/native/effect_native.c')
    ledger+=['src/melee/if/ifstock.c','src/melee/ef/efdata.c','research/target-test/native/build_landing.py','research/target-test/native/effect_native.c','research/target-test/native/prepare_effect.py','research/target-test/native/effect_target.inc']
    return sources,ledger
