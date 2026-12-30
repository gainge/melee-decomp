"""Original source closure for the integrated startup/tick probe."""
from sdk_math import definition
import re
import whole_units
from pathlib import Path


def generate_tick(root, out, scene, mode, ground, stage):
    ledger=[]
    def append(path, source, names, prefix=''):
        # Extractions from units never compiled whole carry the unit's host
        # patches (whole_units.PATCHES); a whole unit's extracted copies are
        # removed in favor of the patched unit.
        text=(root/source).read_text()
        if source not in whole_units.UNITS:text=whole_units.apply_patches(source,text)
        with path.open('a') as f:
            f.write(prefix)
            for include in re.findall(r'^#include .+$',text,re.M):
                if '"' in include:
                    include=re.sub(r'#include "([^"]+)"',lambda m:'#include <'+str((Path(source).parent/m[1]).relative_to("src"))+'>',include)
                f.write(include+'\n')
            bodies=[definition(text,name) for name in names]
            # The unit's own prototypes for functions defined elsewhere that the
            # bodies call and no included header declares (ftnana.c's
            # ftNn_Init_801232A4). Static helpers are ordered before their
            # callers in the extraction list instead.
            for match in re.finditer(r'^(?:/\*[^*\n]*\*/\s*)?([A-Za-z_][\w \t*]*?\b(\w+)\s*\([^;{}]*\)\s*;)',text,re.M):
                prototype,name=match[1],match[2]
                if prototype.startswith(('return','typedef','extern','static')) or name in names:continue
                if any(re.search(rf'\b{name}\s*\(',body) for body,_ in bodies):f.write(prototype+'\n')
            # Strings the unit defines that extracted data names; the shared
            # build emits a fighter unit's strings (build_skeleton's scene_ftdata).
            for name in re.findall(r'^char (\w+)\[\] =',text,re.M):
                if name not in names and any(re.search(rf'\b{name}\b',body) for body,_ in bodies):
                    f.write(f'extern char {name}[];\n')
            for body,line in bodies:
                f.write(f'#line {line} "{source}"\n{body}\n')
        ledger.append(source)
    status=out/'startup_status.c'
    source='src/melee/if/if_2F6E.c';text=(root/source).read_text()
    status.write_text(re.sub(r'#include "([^"]+)"',r'#include <melee/if/\1>',text[:text.index('void ifStatus_802F6EA4')]))
    append(status,source,('ifStatus_802F6EA4','ifStatus_802F7034'))
    append(status,'src/melee/if/if_2F72.c',('fn_802F7288','FindEntry','if_802F73C4','if_802F74D0'))
    # Unconverted entries are never allowed to dereference an opaque model.
    text=status.read_text().replace('e = &ifStatus_803F9628[arg0];','if(arg0!=3&&arg0!=4&&!(native_integrated_course&&(arg0==6||arg0==7)))native_fail("unsupported startup status entry");\n        e = &ifStatus_803F9628[arg0];')
    # Entry7's original first callback hides HUD at completed447 before its
    # presentation animation. Retain GObj/proc/state/callback ordering, omit
    # only model/GX/animation output; its later lifetime is out of this bound.
    text=text.replace('        jobj = HSD_JObjLoadJoint(e->x14->joint);',
        '        if(!(native_integrated_course&&arg0==7)){\n        jobj = HSD_JObjLoadJoint(e->x14->joint);',1)
    text=text.replace('        GObj_SetupGXLink(gobj, HSD_GObj_JObjCallback, 0xB, 0);',
        '        GObj_SetupGXLink(gobj, HSD_GObj_JObjCallback, 0xB, 0);\n        }',1)
    text=text.replace('        lb_8000C0E8(jobj, 0, e->x14);',
        '        if(!(native_integrated_course&&arg0==7)){\n        lb_8000C0E8(jobj, 0, e->x14);',1)
    text=text.replace('        HSD_JObjAnimAll(jobj);',
        '        HSD_JObjAnimAll(jobj);\n        }',1)
    terminal='''
    if(native_integrated_course&&entry==&ifStatus_803F9628[7]){
        if(!entry->x12.x2||entry->x1C||gobj->hsd_obj||
           gmVs_GetSceneController()->state.match_result!=OUTCOME_UNK_1P_BONUS_STAGE_END)
            native_fail("unsupported target completion status output");
        /* Original start callback above already ran. The remaining block
         * animates/sounds only this results element and its null end callback. */
        return;
    }
'''
    begin=text.index('void if_802F74D0(')
    marker='    if (entry != NULL) {\n        if (fn_802F7288(gobj, entry) == 0) {'
    point=text.index(marker,begin)
    text=text[:point]+terminal+text[point:]
    status.write_text(text)
    # Shared RNG from damage-digit shake is required before the first target
    # hit. Keep original percent-change and shake bodies; typed output joints
    # replace only material/animation/spacing output in the render callback.
    hud=out/'startup_hud_rng.c'
    hud.write_text('#include <melee/if/types.h>\nextern HudIndex ifStatus_HudInfo;\nstatic u8 ifStatus_804D6D61;\n')
    append(hud,'src/melee/if/ifstatus.c',('ifStatus_GetHUDInfo',
        'ifStatus_ClampShakeMagnitude','offset_rand','ifStatus_802F4B84',
        'find_player_by_entity','ifStatus_802F5B48','foo',
        'ifStatus_PercentOnDeathAnimationThink'))
    append(out/'transition_player.c','src/melee/pl/player.c',('Player_GetRemainingHP',))
    lb=out/'startup_lb.c'
    source='src/melee/lb/lb_00B0.c';text=(root/source).read_text()
    lb.write_text(re.sub(r'#include "([^"]+)"',r'#include <melee/lb/\1>',text[:text.index('/* 00B9D8 */')]))
    append(status,'src/melee/lb/lbaudio_ax.c',('fn_80023750','lbAudioAx_800237A8'),'#include <sysdolphin/baselib/axdriver.h>\n#define PAN_MID 64\nint HSD_AudioSFXStartParam(int id,u8 vol,u8 pan,int track,int channel){(void)id;(void)vol;(void)pan;(void)track;(void)channel;return -1;}\n')
    append(status,'src/melee/if/ifnametag.c',('un_802FD404','un_802FD428'),'static u8 un_804D6D70[6];\n')
    append(lb,source,('lb_8000B09C','lb_8000C07C','lb_8000C0E8'))
    overlay=out/'startup_overlay.c'
    source='src/melee/lb/lb_013B.c';text=(root/source).read_text()
    prefix=text[:text.index('bool lb_80014258(')]
    prefix=re.sub(r'#include "([^"]+)"',r'#include <melee/lb/\1>',prefix)
    # The guest overlay shares an integer timer and 32-bit script stack with
    # CommandInfo. Host pointers require an explicit cursor/stack transport.
    prefix=prefix.replace('++arg0->x8_ptr1;', 'arg0->x8_ptr1=(union ColorOverlay_x8_t*)((CmdUnion*)arg0->x8_ptr1+1);')
    prefix=prefix.replace('arg0->x8_ptr1++->unk.timer', 'native_overlay_take(arg0)->unk.timer')
    body,line=definition(text,'lb_80014258')
    body=body.replace('lb_80014258(', 'native_original_empty_overlay(')
    body=body.replace('Command_Execute((CommandInfo*) co, opcode)', 'native_overlay_common(co, opcode)')
    body=body.replace('cmd(gobj, (CommandInfo*) co, (int) opcode);', 'native_overlay_callback(gobj,co,cmd,opcode);')
    transport=(root/'research/target-test/native/overlay_native.inc').read_text()
    overlay.write_text(transport+prefix+f'#line {line} "{source}"\n'+body+'\n')
    append(overlay,source,('lb_800144C8',))
    ledger += [source,'research/target-test/native/overlay_native.inc']
    # Null DObjs: keep recursive original traversal, avoid only display flags.
    lb.write_text(lb.read_text()+'void lb_80011C18(HSD_JObj* j,u32 flags){if(j->u.dobj)native_fail("unsupported startup display object flags");if(j->child)lb_80011C18(j->child,flags);if(j->next)lb_80011C18(j->next,flags);}\n')
    append(scene,'src/melee/gm/gmvs.c',('gmVs_GetSceneState','gm_GetFrameCount','gm_8016B0B4','gm_8016B1C4','gm_8016B168','gm_8016B0D4','gm_GetFFAOutcome','gm_GetMatchOutcome','fn_8016B918_inline','fn_8016B918','gm_GetSlotByPlayerId','gm_GetPlayerPressingUnpause','gm_DoPauseChecksAndRoutine','gm_DefaultVSGetPauser','fn_8016CD98','fn_8016CF4C_dontinline','fn_8016CFE0_inline','fn_8016CFE0','gm_Scene_Vs_OnFrame','fn_8016B784','fn_8016B7B4','fn_8016B7F8'), '#include <stdio.h>\n#include <melee/ef/efasync.h>\n#include <sysdolphin/baselib/random.h>\n#include <melee/if/if_2F6E.h>\n#include <melee/ft/fighter.h>\n#include <melee/ft/inlines.h>\n#include <sysdolphin/baselib/gobjproc.h>\n')
    append(scene,'src/melee/gm/gm_1601.c',('fn_8016758C',))
    append(out/'transition_player.c','src/melee/pl/player.c',('Player_GetP1Stock',))
    with scene.open('a') as f:
        f.write('void native_integrated_tick_prepare(void){native_diagnostic_bind((void*)Fighter_procAnim,(void*)Fighter_procCollPos,(void*)Fighter_procCollResolve);if(native_integrated_course)efAsync_QueueInit();if(controller.start.x1_2||controller.start.x1_3)native_fail("unsupported startup timing rule"); ifStatus_802F6EA4(3,-1,-1,0,fn_8016B7B4,fn_8016B7F8);if(native_integrated_course){extern void native_hud_rng_prepare(void);native_hud_rng_prepare();}}\n')
        # The tick's own emitters, quiet as course.c's are.
        f.write(f'#include "{root}/research/target-test/native/quiet_calls.h"\n')
        f.write(r'''#include <melee/lb/lbanim.h>
extern bool native_scene_frame_begin(void);
extern void native_scene_frame_end(void),native_scene_mask_step(void),native_scene_tick_emit(void);
extern void native_status_emit(void),native_course_tick_emit(void),native_landing_effect_emit(void);
extern void native_platform_numeric_emit(unsigned);
extern bool native_course_terminal_emit(unsigned);
/* One completed scene tick; true at the original terminal outcome. `last` marks
 * the requested horizon for the validation stream. */
bool native_integrated_tick_step(unsigned tick,bool last){
    {   unsigned i=tick-1;
        native_stream_begin(i+1);
        if(native_integrated_course){extern void native_controller_step(unsigned);native_controller_step(i+1);}
        if(native_scene_frame_begin())gm_Scene_Vs_OnFrame();
        native_scene_mask_step();HSD_GObj_RunProcs();native_scene_frame_end();
        if(native_integrated_course){extern void native_particle_display_order(void);native_particle_display_order();}
        Fighter* fp=GET_FIGHTER(Player_GetEntity(0));
        printf("{\"integrated_tick\":%u,\"motion_id\":%d,\"kind\":%d,\"stage\":%d,\"anim_frame\":%.9g,\"position\":[%.9g,%.9g,%.9g],\"self_velocity\":[%.9g,%.9g,%.9g],\"floor_index\":%d,\"environment_flags\":%u,\"ground_or_air\":%d,\"input_disabled\":%s,\"hud_enabled\":%s,\"scene_frames\":%u,\"timer_seconds\":%u,\"timer_subframes\":%u,\"scene_phase\":%u,\"match_outcome\":%u,\"rng_seed\":%u}\n",
            i+1,fp->motion_id,fp->kind,stage_info.grkind,fp->cur_anim_frame,fp->cur_pos.x,fp->cur_pos.y,fp->cur_pos.z,fp->self_vel.x,fp->self_vel.y,fp->self_vel.z,fp->coll_data.floor.index,fp->coll_data.env_flags,fp->ground_or_air,fp->input_disabled?"true":"false",controller.state.hud_enabled?"true":"false",controller.state.frame_count,controller.state.timer_seconds,controller.state.unk_2C,controller.state.unk_0,controller.state.match_result,*HSD_RandSeedPtr);
        native_platform_numeric_emit(i+1);if(native_integrated_course){extern void native_intro_emit(Fighter*);native_intro_emit(fp);}native_scene_tick_emit();native_status_emit();native_course_tick_emit();native_proc_trace_emit();if(native_integrated_course){
            printf("{\"motion_state\":true,\"anim_id\":%d,\"duration\":",fp->anim_id);
            if(fp->anim_id==-1)printf("null");else if(fp->x590)printf("%.9g",fp->x590->frames);else native_fail("missing active motion graph");
            printf(",\"cached_landing_duration\":%.9g,\"blend\":%.9g,\"ground_velocity\":%.9g,\"facing\":%.9g,\"floor_flags\":%u,\"floor_normal\":[%.9g,%.9g,%.9g],\"ik_flags\":%u,\"command_timer\":%.9g,\"command_frame\":%.9g,\"command_live\":%s,\"frame_speed\":%.9g,\"percent\":%.9g,\"hitlag_frames\":%.9g,\"jumps_used\":[%u,%u],\"command_vars\":[%u,%u,%u,%u],\"damage_protection\":[%u,%d,%d],\"hitlag_fall_flags\":%u}\n",fp->x2EC,fp->x8A4_animBlendFrames,fp->gr_vel,fp->facing_dir,fp->coll_data.floor.flags,fp->coll_data.floor.normal.x,fp->coll_data.floor.normal.y,fp->coll_data.floor.normal.z,fp->x221C_u16_y,fp->x3E4_fighterCmdScript.timer,fp->x3E4_fighterCmdScript.frame_count,fp->x3E4_fighterCmdScript.x8.u?"true":"false",
                fp->frame_speed_mul,fp->dmg.x1830_percent,fp->dmg.x195c_hitlag_frames,fp->x1968_jumpsUsed,fp->x1969_walljumpUsed,fp->cmd_vars[0],fp->cmd_vars[1],fp->cmd_vars[2],fp->cmd_vars[3],
                (fp->x2221_b0<<1)|fp->x2221_b1,fp->x198C,fp->x1990,
                /* fp+221A big-endian bits b1..b4: post-hitlag callback, SDI, hitlag knockback, fast fall. */
                (fp->x221A_b1<<6)|(fp->allow_sdi<<5)|(fp->x221A_b3<<4)|(fp->fall_fast<<3));native_landing_effect_emit();}
        bool terminal=native_course_terminal_emit(i+1);
        native_stream_end(i+1,terminal,terminal||last);
        return terminal;
    }
}
void native_integrated_tick_run(unsigned samples){
    for(unsigned i=0;i<samples;++i)
        if(native_integrated_tick_step(i+1,i+1==samples))break;
}
''')
    source='src/melee/gm/gm_16A2.c';text=(root/source).read_text()
    spawns=out/'startup_spawns.c'
    spawns.write_text(re.sub(r'#include "([^"]+)"',r'#include <melee/gm/\1>',text[:text.index('struct gm_8016A22C_header')])+'\nstruct lbl_8046B488_event_player_init_cb_t { char pad_0[0x1BC];void (*event_player_init_cb)(s32,u8); };\nstatic int getSpawnPointIndex(int slot){native_fail("unsupported active event spawn index");return 0;}\nstatic int hasDuplicateCostume(int slot,int costume){native_fail("unsupported active event costume");return 0;}\nstatic int roll_cpu_type(void){native_fail("unsupported active event CPU roll");return 0;}\nstatic float fn_8016A4C8_attack_ratio(void){native_fail("unsupported active event attack ratio");return 0;}\n')
    append(spawns,source,('gm_1601_GetUnkData','fn_8016A4C8','gm_8016A1F8'))
    append(mode,'src/melee/gm/gmscene.c',('gm_801A4624','gm_SetDbPauseFlag','gm_ClearDbPauseFlag','gm_801A46B8','gm_801A48A4','gm_801A4BA8','gm_801A4BB8'), 'static u64 gm_803DA888[8]={0,0x82FFFA,0,0x8EFFFA,0x800FFA,0x808FFA,0x800FFA,0};\n')
    with mode.open('a') as f:
        f.write('u64* native_scene_proc_mask(void){return &gm_80479D58.unk_10.unk_28;}\n'
                'bool native_scene_frame_begin(void){gm_80479D58.unk_10.unk_38_0=gm_801A46B8(0)||!gm_GetDbPauseFlag(0);return gm_80479D58.unk_10.unk_38_0;}\nvoid native_scene_frame_end(void){if(gm_80479D58.unk_0!=(u32)-2)++gm_80479D58.unk_0;if(gm_80479D58.unk_10.unk_38_0&&gm_80479D58.unk_8!=(u32)-2)++gm_80479D58.unk_8;}\nvoid native_scene_mask_step(void){struct gm_801677C0_s* p=&gm_80479D58.unk_10; if(p->x0!=p->x1||p->x2!=p->x3){p->unk_20=gm_801A48A4(p->x0);p->x1=p->x0;p->x3=p->x2;p->x2=0;}p->unk_28=p->unk_20;if(p->pre_gobj_proc)p->pre_gobj_proc();}\n')
    with mode.open('a') as f:
        f.write('#include <stdio.h>\nvoid native_scene_tick_emit(void){printf("{\\\"scene_counters\\\":[%u,%u,%u],\\\"proc_mask\\\":%llu,\\\"period0_due\\\":true,\\\"period1_due\\\":true,\\\"on_frame_due\\\":%s}\\n",gm_801A4BA8(),gm_80479D58.unk_4,gm_801A4BB8(),(unsigned long long)gm_80479D58.unk_10.unk_28,gm_80479D58.unk_10.unk_38_0?"true":"false");}\n')
    append(ground,'src/melee/gr/ground.c' ,('Ground_801C0A70','Ground_801C1154','Ground_801C1D84','Ground_801C0C2C','Ground_801C0FB8'), '#include <melee/pl/player.h>\n')
    # Ground0C2C owns these original BobOmb descriptors (unreached rules branch).
    text=ground.read_text().replace('void Ground_801C0C2C(', 'static BobOmbRain const Ground_803B7DEC={0,0,0,0,0,6};\nvoid Ground_801C0C2C(',1)
    # The original opaque callback record stores a GObj pointer, not an s32.
    ground.write_text(text.replace('    s32 unk4;\n    void (*unk8)(s32);',
                                   '    HSD_GObj* unk4;\n    HSD_GObjEvent unk8;'))
    append(ground,'src/melee/gr/grmaterial.c',('grMaterial_801C9698',),'void fn_801C9664(Item_GObj*,CommandInfo*,int);\n')
    append(ground,'src/melee/gr/grpstadium.c',('grStadium_801D4040','grStadium_801D4084','grStadium_801D410C','grStadium_801D4150'),'#include <melee/gr/grpstadium.h>\n')
    append(stage,'src/melee/gr/stage.c',('Stage_802252E4','Stage_GetCamBoundsBottomOffset','Stage_GetCamBoundsLeftOffset','Stage_GetCamBoundsRightOffset','Stage_GetCamBoundsTopOffset'))
    fall=out/'startup_fall.c';source='src/melee/ft/kinds/ftCommon/ftCo_Fall.c';text=(root/source).read_text()
    fall.write_text(text[:text.index('static inline bool ftCo_Fall_inline')]+'#include <melee/ft/ft_0877.h>\n#include <melee/ft/ftdata.h>\n')
    append(fall,source,('ftCo_800CC988','ftCo_Fall_Anim','ftCo_Fall_Anim_Inner','ftCo_Fall_IASA_Inner','ftCo_Fall_IASA','ftCo_Fall_Phys','ftCo_Fall_Coll'))
    append(fall,'src/melee/ft/ft_081B.c',('ft_80084DB0',))
    append(fall,'src/melee/ft/ftcommon.c',('ftCommon_CheckFallFast','ftCommon_FallFast','ftCommon_Fall','ftCommon_CalcSelfAccel_Drift','ftCommon_CalcSelfAccel_DriftFrom','ftCommon_CalcSelfAccel_AccelToVelClampedFrom'))
    append(fall,'src/melee/ft/kinds/ftCommon/ftCo_ItemThrow.c',('ftCo_80095328',))
    append(fall,'src/melee/ft/kinds/ftCommon/ftCo_Attack100.c',('ftCo_800D7100','ftCo_800D705C'))
    append(fall,'src/melee/ft/kinds/ftCommon/ftCo_AirCatch.c',('ftCo_800C3B10',))
    append(fall,'src/melee/ft/kinds/ftCommon/ftCo_EscapeAir.c',('ftCo_80099A58',))
    append(fall,'src/melee/ft/kinds/ftCommon/ftCo_SpecialAir.c',('ftCo_SpecialAir_CheckInput',))
    ftdata=(root/'src/melee/ft/ftdata.c').read_text()
    with fall.open('a') as f:
        for include in re.findall(r'^#include .+$',ftdata,re.M):
            f.write(re.sub(r'#include "([^"]+)"',r'#include <melee/ft/\1>',include)+'\n')
    ledger.append('src/melee/ft/ftdata.c')

    attack_air=(root/'src/melee/ft/kinds/ftCommon/ftCo_AttackAir.c').read_text()
    attack_iasa_macro=attack_air[attack_air.index('#define DO_IASA'):attack_air.index('void ftCo_AttackAirN_IASA')]
    append(fall,'src/melee/ft/kinds/ftCommon/ftCo_AttackAir.c',
           ('decideFighter','ftCo_AttackAir_CheckItemThrowInput','checkItemThrowInput',
            'ftCo_AttackAir_GetMsidFromCStick','ftCo_AttackAir_EnterFromCStick',
            'ftCo_AttackAir_EnterFromMsid','ftCo_AttackAir_Anim','ftCo_AttackAirF_IASA','ftCo_AttackAirB_IASA','ftCo_AttackAirHi_IASA',
            'ftCo_AttackAir_Phys','ftCo_AttackAir_Coll'),attack_iasa_macro)
    append(fall,'src/melee/ft/ftcommon.c',('ftCo_GetLStickAngle','ftCo_GetCStickAngle'))
    append(out/'stage_wait_collision.c','src/melee/ft/ft_081B.c',('ft_80082C74',))
    append(fall,'src/melee/ft/ft_0DF1.c',('ftCo_800DF478',))
    append(fall,'src/melee/ft/kinds/ftCommon/ftCo_ItemParasolOpen.c',('ftCo_800CEE70',))
    append(fall,'src/melee/ft/kinds/ftPeach/ftpeachfloat.c',('checkStartFloatInput','ftPe_8011BA54','ftPe_8011BAD8'))
    append(fall,'src/melee/ft/kinds/ftCommon/ftCo_JumpAerial.c',
           ('ft_SetVec','ft_JumpAerial_Sound','ft_did_jump','ftCo_JumpAerial_CheckInput',
            'ftCo_800CB870','ftCo_800CBAC4','ftCo_JumpAerial_Enter_Basic',
            'ftCo_JumpAerial_Anim','ftCo_JumpAerial_IASA','ftCo_JumpAerial_Phys',
            'ftCo_JumpAerial_Coll'))
    append(fall,'src/melee/ft/ftcommon.c',('ftCommon_CalcSelfAccel_Deaccel','ftCommon_UnlockECB'))
    append(fall,'src/melee/ft/kinds/ftCommon/ftCo_0C35.c',('ftCo_800C37A0',),'#include <melee/ft/ftparts.h>\n')
    append(out/'scene_item_helpers.c','src/melee/it/it_26B1.c',('itIsHeavy','it_8026BB88','it_8026BBCC','it_8026C368','it_8026BC68'))
    append(fall,'src/melee/ft/ft_081B.c',('ft_80084A80','ft_80084BFC','ft_80084C38'))
    append(fall,'src/melee/ft/kinds/ftCommon/ftCo_09F7.c',('ftCo_8009F834',))
    append(fall,'src/melee/ft/ft_0877.c',('ft_PlaySFX',))
    append(fall,'src/melee/ft/ft_0881.c',('ft_800881D8','ft_80088328'))
    append(fall,'src/melee/ft/kinds/ftCommon/ftCo_StopCeil.c',('ftCo_8009EF68',),'void ftCo_8009EFA4(Fighter_GObj*);\n')
    # Pitch only reaches the audio output API; the caller retains its RNG draw.
    with fall.open('a') as f:
        f.write('int lbAudioAx_80024B94(int id,int rate){if(id!=-1)native_fail("unsupported audio output pitch");return 0;}\n')
    append(fall,'src/melee/ft/ft_0877.c',('ft_80087C70','ft_80087D0C'))
    audio_text=(root/'src/melee/lb/lbaudio_ax.c').read_text()
    audio_data='int fn_80026E58(int bank){if(bank!=33)native_fail("unsupported alternate audio bank query");return 0;}\n'
    for table in ('s32_arr_803BB8D4','s32_arr_803BB5D0','offsets_arr_803BC6A4'):
        audio_data+=re.search(r'static (?:int|s8) '+table+r'\[.*?\n\};',audio_text,re.S).group()+'\n'
    append(fall,'src/melee/lb/lbaudio_ax.c',('lbAudioAx_800230C8','lbAudioAx_80023130','lbAudioAx_80023220','lbAudioAx_800233EC'),audio_data)
    ledger+=['src/melee/lb/lbaudio_ax.c']
    append(out/'stage_wait_collision.c','src/melee/ft/kinds/ftKirby/ftkirby.c',('ftKb_SpecialN_800F1D24','ftKb_SpecialN_800F1F1C'))
    append(fall,'src/melee/ft/ft_0899.c',('fn_8008998C','ft_80089B08'),'int db_804D4AF8=1;\n')
    ledger.append('src/melee/db/dbsound.c')
    fall.write_text(fall.read_text().replace('((volatile f32*) &sp1C)[-1]', 'line_len_sqrt'))
    append(fall,'src/melee/lb/lbvector.c',('lbVector_Normalize','lbVector_Mirror','lbVector_Add_xy','lbVector_NormalizeXY',
                                           'lbVector_Len_xy_accurate','lbVector_AngleXY'))
    # Original DOL lbVector_AngleXY fuses x*x onto the rounded y*y with fmadds.
    angle_xy='float cosine = (a->x * b->x + a->y * b->y) / lena_lenb;'
    if fall.read_text().count(angle_xy)!=1:raise ValueError('original lbVector_AngleXY dot product changed')
    fall.write_text(fall.read_text().replace(angle_xy,'float cosine = fmaf(a->x, b->x, a->y * b->y) / lena_lenb;'))
    append(fall,'src/melee/lb/lb_020A.c',('fn_80020AEC','lbBgFlash_80020E38','fn_8002113C','calc_acos','sqrtf_store','lbBgFlash_80021410'))
    # fn_8002113C's Euler branch copies the 16-byte rotate quaternion through a
    # 12-byte Vec3 local. In the original frame (DOL 8002113C) rot is sp+0x70
    # and result is sp+0x7C, so the write-back takes w from result[0][0].
    euler=('        HSD_JObjGetRotation(jobj, (Quaternion*) &rot);\n',
           '        HSD_JObjSetRotation(jobj, (Quaternion*) &rot);\n')
    text=fall.read_text()
    if any(text.count(line)!=1 for line in euler):raise ValueError('original fn_8002113C Euler rotation copy changed')
    text=text.replace(euler[0],'        rot = (Vec3) {jobj->rotate.x, jobj->rotate.y, jobj->rotate.z};\n')
    text=text.replace(euler[1],'        HSD_JObjSetRotation(jobj, &(Quaternion) {rot.x, rot.y, rot.z, result[0][0]});\n')
    fall.write_text(text)
    append(out/'stage_wind.c','src/melee/lb/lb_00F9.c',('lb_800115F4',),'static struct lb_80011A50_t* lb_804D63B0;\nstatic struct lb_80011A50_t* lb_804D63AC;\nstatic int lb_804D63B4;\n')
    append(out/'stage_wait_collision.c','src/melee/ft/ft_0819.c',('ft_800819A8','inlineA0','ft_80081A00'))
    append(out/'stage_wait_collision.c','src/melee/ft/ft_081B.c',('ft_80083090_inline','ft_800831CC'))
    append(fall,'src/melee/ft/ft_081B.c',('ft_80084A18','ft_80082B1C'))
    # ftCo_800D0CBC scales a multi-jump fighter's (Kirby's) jump impulses; the
    # original inlines ftCo_CalcYScaledKnockback into it.
    append(fall,'src/melee/ft/ftchangeparam.c',('ftCo_CalcYScaledKnockback','ftCo_800D0EC8','ftCo_800D0CBC'))
    append(fall,'src/melee/ft/ftcommon.c',('ftCommon_ClampGroundVel','ftCommon_8007D7FC','ftCommon_8007EBAC'))
    append(fall,'src/melee/sfx/crowdsfx_1.c',('un_80322258','un_80322298','un_803224DC'))
    append(fall,'src/melee/sfx/crowdsfx.c',('un_8032201C',))
    fall.write_text(fall.read_text().replace('bool un_8032201C(u32 arg0, s32 cat)\n{','bool un_8032201C(u32 arg0, s32 cat)\n{\n    if(cat!=0)native_fail("unsupported active crowd bookkeeping");'))
    append(fall,'src/melee/ft/kinds/ftCommon/ftCo_Landing.c',('ftCo_Landing_Enter','ftCo_Landing_Enter_Basic','ftCo_Landing_Anim','ftCo_Landing_IASA','ftCo_Landing_Phys','ftCo_Landing_Coll'))
    append(fall,'src/melee/ft/ft_08A1.c',('ft_8008A1FC','ft_8008A244_inline','ft_8008A244','ft_8008A2BC','ft_8008A348'))
    append(out/'stage_wait_collision.c','src/melee/ft/kinds/ftCommon/ftCo_FallSpecial.c',('ftCo_80096CC8',))
    append(out/'stage_wait_collision.c','src/melee/ft/ftwalljump.c',('ftWallJump_8008169C',),'static const int max_input_frames=254;\n')
    append(out/'stage_wait_collision.c','src/melee/ft/ftcliffcommon.c',('ftCliffCommon_80081298',))
    append(fall,'src/melee/ft/ftcoll.c',('ftColl_8007AD18','ftColl_8007AE80','ftColl_8007AF60'))
    append(fall,'src/melee/ft/ft_07C6.c',('ft_8007C6DC',))
    append(out/'scene_item_helpers.c','src/melee/lb/lbvector.c',('lbvector_sin','lbvector_cos','lbVector_RotateAboutUnitAxis'))
    append(fall,'src/melee/ft/ftcoll.c',('ftColl_8007BA0C','ftColl_GetHitStatus','ftColl_8007BAC0'), '#include <melee/ft/ftdevice.h>\n')
    append(fall,'src/melee/ft/ft_07C1.c',('ft_8007C4BC',))
    append(fall,'src/melee/ft/ft_07C6.c',('ft_8007C77C',))
    append(fall,'src/melee/ft/kinds/ftCommon/ftCo_DownAttack.c',('ftCo_80098634',), 'static itECB ecb_offset={14.0f,0.0f,-3.0f,+3.0f};\n')
    append(fall,'src/melee/ft/kinds/ftCommon/ftCo_Bury.c',('ftCo_800C0A28','ftCo_800C0B20'))
    # ftcoll.c compiles whole, including its damage logs and hit tables.
    append(out/'scene_item_helpers.c','src/melee/lb/lbcollision.c',('lbColl_80008A5C',))
    append(fall,'src/melee/ft/ftdynamics.c',('ftCo_8009E614','ftCo_8009DD94','ftCo_8009E0A8'),'void ftCo_8009CB40(Fighter*,ssize_t,bool,FigaTree*);\nvoid ftCo_8009E4A8(Fighter*);\n')
    append(fall,'src/melee/ft/ftcommon.c',('ftCommon_8008021C',))
    append(fall,'src/melee/ft/ft_0DF0.c',('ftCo_800DEEE8',))
    append(out/'transition_player.c','src/melee/pl/player.c',('Player_80032828','Player_SetFacingDirectionConditional','Player_GetEntity'))
    with fall.open('a') as f:
        f.write('void ftCamera_UpdateCameraBox(HSD_GObj* g){Fighter* f=GET_FIGHTER(g);if(!native_integrated_course||f->kind!=native_setup.fighter||!f->x890_cameraBox||stage_info.grkind!=native_setup.stage)native_fail("unsupported camera subject output scope");}\n')
        f.write('void pl_8003EC9C(int player,int sub,float percent,float damage){(void)player;(void)sub;(void)percent;(void)damage;/* Source writes bonus-only cumulative/max damage and no-hit streak; no gameplay/timing/RNG readers. */}\n')
        f.write('void pl_8003FAA8(int player,int sub,Vec3* pos,Vec3* prev){(void)player;(void)sub;(void)pos;(void)prev;/* Per-frame bonus statistics only; no gameplay/timing/RNG writes. */}\n')
        f.write('void pl_8003E114(int player,int sub,float shield){(void)player;(void)sub;(void)shield;/* Source sets the low-shield bonus flag (pl_80038788); no gameplay/timing/RNG readers. */}\n')
        f.write('void pl_8003EC30(int player,int sub,int kind,float damage){(void)player;(void)sub;(void)kind;(void)damage;/* Source accumulates the stage-hazard damage bonus statistic (xC98, read only by plbonus.c); no gameplay/timing/RNG readers. */}\n')
        # Taking a hit: bonus counters in the stale-move extension table and
        # bonus flags (pl_80038824), read only by plbonus.c.
        f.write('void pl_8003E058(int a,int b,int c,int d){(void)a;(void)b;(void)c;(void)d;/* Shield-break bonus flags. */}\n')
        f.write('void pl_80038824(int player,int kind){(void)player;(void)kind;/* Bonus point counter (x904), read only by plbonus.c. */}\n')
        f.write('void pl_80038788(int player,int kind,int value){(void)player;(void)kind;(void)value;/* Bonus point value, read only by plbonus.c. */}\n')
        f.write('void pl_8003E150(int slot,int sub){(void)slot;(void)sub;/* xCD8 bonus counter. */}\n')
        f.write('void pl_8003E17C(int slot,int sub,Item_GObj* item){(void)slot;(void)sub;(void)item;/* x674/x710 item-hit bonus counters. */}\n')
        f.write('void pl_8003FE1C(int slot,int sub){(void)slot;(void)sub;/* Bonus flag 0xA. */}\n')
        f.write('void pl_800401F0(int slot,int sub,float a,float b){(void)slot;(void)sub;(void)a;(void)b;/* xCDC/xCE0 bonus totals. */}\n')
        f.write('void pl_80040270(int slot,int sub,float kb){(void)slot;(void)sub;(void)kb;/* xCE4 bonus counter. */}\n')
        f.write('void pl_80040B8C(int slot,int sub,int n){(void)slot;(void)sub;(void)n;/* xC68 bonus counter. */}\n')
        # A fighter's attack hitting a fighter (pl_80038144; a solo run's own
        # thrown article): stale-move extension bonus fields and bonus flags,
        # read only by plbonuslib.c and plbonus.c.
        f.write('void pl_8003FE40(int slot,int sub){(void)slot;(void)sub;/* Bonus flag 0x4B. */}\n')
        f.write('void pl_8003FE64(int slot,int sub){(void)slot;(void)sub;/* Bonus flag 0x1A. */}\n')
        f.write('void pl_8003DFF4(int slot,int sub,int id){(void)slot;(void)sub;(void)id;/* xC90 combo, xDD1 and xCA8 bonus state. */}\n')
        f.write('void pl_8003ED0C(int a,int b,int c,int d,float percent){(void)a;(void)b;(void)c;(void)d;(void)percent;/* xCA0/xCA4 average-percent bonus. */}\n')
        f.write('void pl_8003EA40(int a,int b,int c,int d,int e){(void)a;(void)b;(void)c;(void)d;(void)e;/* Bonus flag 0x9B. */}\n')
        f.write('void pl_800403FC(int a,int b,int slot,int d,int e){(void)a;(void)b;(void)slot;(void)d;(void)e;/* xCAC bonus attacker. */}\n')
        f.write('void pl_80040D8C(int slot,int sub){(void)slot;(void)sub;/* xCB0 team-hit bonus counter. */}\n')
        # Catching a ledge after knockback (ftcliffcommon.c).
        f.write('void pl_80040048(int slot,int sub){(void)slot;(void)sub;/* xCE8 bonus counter and bonus flag 0x48. */}\n')
    ledger+=['src/melee/pl/plbonus.c','src/melee/pl/plbonuslib.c','src/melee/ft/ftcamera.c']
    # A pure query whose result selects the caller's branch.
    append(fall,'src/melee/pl/plbonuslib.c',('pl_8003D60C',))
    # Throwing an item copies the player's pending stale-move id into the
    # thrower's x207C, which the thrown item's attack carries (it_279C.c).
    append(fall,'src/melee/pl/plbonuslib.c',('fn_8003E998','pl_8003E978','pl_8003EA08'))
    # Catching an item: bonus flags, and the stale-move id of another
    # fighter's item (xD6C, which pl_8003E978 hands to the next throw).
    append(fall,'src/melee/pl/plbonuslib.c',('pl_8003E854',))
    # Dying while holding an item clears the pending stale-move id (xD44),
    # and a credited last hit (the fighter's own bomb) sets bonus flag 0x78.
    append(fall,'src/melee/pl/plbonuslib.c',('pl_8003EA74','pl_8004065C'))
    append(fall,'src/melee/ft/ftlib.c',('ftLib_IsSamePlayer','ftLib_EnableInput','ftLib_EnableAllInput','ftLib_GetPos','ftLib_GetPrevPos'))
    append(fall,'src/melee/ft/ft_0C8C.c',('fn_800C8_inline','ftCo_800C8D00','ftCo_800C8C84'))
    append(fall,'src/melee/ft/kinds/ftCommon/ftCo_0A01.c',('ftCo_800A0DA4',))
    append(out/'scene_item_helpers.c','src/melee/lb/lbcollision.c',('lbColl_800083C4',))
    append(fall,'src/melee/ft/ftafterimage.c',('ftCo_800C2FD8',),'#define AFTERIMAGE_ANGLE_STEP 0.0872664600610733f\n')
    # Trail samples feed only the afterimage drawing. A held Beam Sword's trail
    # (x2101_bits_8) reads the sword's own attributes, and the fighter-weapon
    # path the kind's sword attributes (Link's, Marth's); for a kind without a
    # sword it reads an uninitialized pointer, so those cases trap.
    text=fall.read_text()
    undefined=('            /// @bug Undefined behavior if the fighter doesn\'t have a sword!\n            break;\n',
               '        default:\n            break;\n        }\n        axis = 0;\n')
    if any(text.count(case)!=1 for case in undefined):raise ValueError('original afterimage sword cases changed')
    text=text.replace(undefined[0],'            native_fail("unsupported afterimage without sword attributes");\n            break;\n')
    text=text.replace(undefined[1],'        default:\n            native_fail("unsupported afterimage without sword attributes");\n            break;\n        }\n        axis = 0;\n')
    fall.write_text(text)
    generator=out/'startup_zako.c'
    source='src/melee/gr/grzakogenerator.c';text=(root/source).read_text()
    text=re.sub(r'#include "([^\"]+)"',r'#include <melee/gr/\1>',text)
    text=text.replace('static struct lbl_8049F030_t {','static unsigned native_zako_updates,native_zako_iterations;\nstatic HSD_GObj* native_zako_gobj;\nstatic struct lbl_8049F030_t {',1)
    text=text.replace('        for (max_iter = 0xFF; max_iter > 0; max_iter--) {','        for (max_iter = 0xFF; max_iter > 0; max_iter--) {\n            ++native_zako_iterations;',1)
    text=text.replace('    grZakoGenerator_801CA8B4(0);','    ++native_zako_updates;\n    grZakoGenerator_801CA8B4(0);',1)
    text=text.replace('    grZakoGenerator_Data* data = grZakoGenerator_801CA67C();','    if(arg0)native_fail("unsupported nonnull fighter OnStart enemy descriptor");\n    grZakoGenerator_Data* data = grZakoGenerator_801CA67C();',1)
    text=text.replace('    lbl_8049F030.x4 = data;\n    return gobj;','    lbl_8049F030.x4 = data;\n    native_zako_gobj=gobj;\n    return gobj;',1)
    text+=r"""
#include <stdio.h>
#include <melee/ft/fighter.h>
#include "@NATIVE@/quiet_calls.h"
void native_intro_emit(Fighter* fp){
    _Static_assert(sizeof(fp->input)==80,"GameCube fighter input scalar layout");
    printf("{\"intro_control\":true,\"input_bytes\":\"");
    const unsigned char* input=(const unsigned char*)&fp->input;
    for(unsigned i=0;i<20;++i){u32 word;memcpy(&word,input+4*i,4);printf("%08x",word);}
    printf("\",\"texture_dirty\":%s,\"zako_live\":%s,\"zako_updates\":%u,\"zako_iterations\":%u",fp->x221E_b7?"true":"false",native_zako_gobj?"true":"false",native_zako_updates,native_zako_iterations);
    if(native_zako_gobj){
        grZakoGenerator_Data* d=lbl_8049F030.x4;
        if(!d||lbl_8049F030.x0||!lbl_8049F030.xA_b0||lbl_8049F030.x8||native_zako_gobj->classifier!=2||native_zako_gobj->p_link!=4||native_zako_iterations!=native_zako_updates*81)native_fail("fighter OnStart generator state changed");
        for(unsigned i=0;i<81;++i)if(d->entries[i].x0!=(i<80?i+32:-1)||d->entries[i].x2||d->entries[i].x4)native_fail("fighter OnStart generator entry changed");
        printf(",\"zako_entry_count\":81,\"zako_first_id\":%d,\"zako_last_id\":%d,\"zako_sentinel\":%d,\"zako_empty_descriptor\":true,\"zako_enabled\":true,\"zako_cursor\":%d",d->entries[0].x0,d->entries[79].x0,d->entries[80].x0,lbl_8049F030.x8);
    }
    if(native_integrated_course){extern void native_controller_emit(void);native_controller_emit();}
    printf("}\n");
}
""".replace('@NATIVE@', f'{root}/research/target-test/native')
    generator.write_text('#line 1 "'+source+'"\n'+text)
    append(fall,'src/melee/ft/kinds/ftCommon/ftCo_KneeBend.c',('ftCo_KneeBend_Enter','ftCo_KneeBend_Anim','ftCo_KneeBend_Check_ShortHop','ftCo_KneeBend_IASA','ftCo_KneeBend_Phys','ftCo_KneeBend_Coll'))
    append(fall,'src/melee/ft/ft_0D27.c',('ft_800D2D0C',))
    append(fall,'src/melee/ft/ftcommon.c',('ftCommon_800804A0',))
    append(fall,'src/melee/ft/kinds/ftCommon/ftCo_AttackDash.c',('ftCo_AttackDash_CheckInput',))
    append(out/'stage_wait_collision.c','src/melee/ft/kinds/ftCommon/ftCo_StopWall.c',('ftCo_8009EDA4',),'void ftCo_8009EE30(Fighter_GObj*);\n')
    append(fall,'src/melee/ft/kinds/ftCommon/ftCo_Jump.c',('ftCo_800CB110','ftCo_Jump_Enter','ftCo_Jump_Anim','ftCo_Jump_IASA','ftCo_Jump_Phys_Inner','ftCo_Jump_Phys','ftCo_Jump_Coll'))
    append(fall,'src/melee/ft/kinds/ftCommon/ftCo_Run.c',('fn_800CA5F0','fn_800CA644','fn_800CA698','ftCo_Run_Enter','ftCo_Run_Enter_Full','ftCo_Run_Anim','ftCo_Run_IASA','ftCo_Run_Phys','ftCo_Run_Coll'))
    append(fall,'src/melee/ft/kinds/ftCommon/ftCo_RunBrake.c',('ftCo_RunBrake_CheckInput',))
    append(fall,'src/melee/ft/kinds/ftCommon/ftCo_TurnRun.c',('fn_800C9D40',))
    special_n=out/'startup_special_n.c'
    special_n.write_text('')
    from definitions import FIGHTER_RUNTIME
    # Family members list the shared callbacks they reach (Ganondorf names
    # Captain Falcon's), so each function is extracted once.
    # A unit a registered article compiles whole as its item unit
    # (build_projectile.py) supplies its helpers itself: Link's hookshot unit
    # holds the chain helpers Ness's, the Ice Climbers' and Samus's articles extract.
    from build_projectile import _compiled_items
    item_units={article.item_source for article in _compiled_items()}
    extractions={}
    for runtime in FIGHTER_RUNTIME.values():
        for source,names in runtime.extractions:
            if source not in item_units:extractions.setdefault(source,{}).update(dict.fromkeys(names))
    for source,names in extractions.items():append(special_n,source,tuple(names))
    append(out/'stage_wait_collision.c','src/melee/ft/ft_081B.c',('ft_800835B0','ft_80083F88','ft_80082708','ft_800844EC','ft_80081D0C'))
    append(out/'transition_player.c','src/melee/pl/player.c',('Player_UpdateJoystickCountByIndex','Player_SetHPByIndex'))
    controller=out/'startup_controller.c';controller.write_text('#include <sysdolphin/baselib/controller.h>\n#include <math.h>\n')
    append(controller,'src/sysdolphin/baselib/controller.c',('sq','vec2DSqDist','vec2Dlen','HSD_PadADConvertCheck1','HSD_PadADConvert','HSD_PadScale','HSD_PadRawQueueShift','HSD_PadClampCheck1','HSD_PadClampCheck3','HSD_PadClamp','HSD_PadCrossDir','HSD_PadCopyStatusFields','HSD_PadClearStatusFields'))
    with controller.open('a') as f:f.write('void native_controller_condition(HSD_PadStatus* status){HSD_PadScale(status);HSD_PadADConvert(status); }\n')
    with controller.open('a') as f:f.write('HSD_PadStatus HSD_PadMasterStatus[4];\n#define OSDisableInterrupts() 0\n#define OSRestoreInterrupts(x) ((void)(x))\n')
    append(controller,'src/sysdolphin/baselib/controller.c',('HSD_PadRenewMasterStatus','HSD_PadRenewCopyStatus','HSD_PadRenewGameStatus'))
    from build_landing import generate_landing
    landing_sources,landing_ledger=generate_landing(root,out,append,fall)
    ledger+=landing_ledger
    from build_projectile import generate_projectile
    projectile_sources,projectile_ledger=generate_projectile(root,out,append)
    ledger+=projectile_ledger
    # Registered fighters' own source-closure builders (FIGHTER_RUNTIME);
    # family members (Pikachu/Pichu) share theirs.
    import importlib
    fighter_builder_sources=[]
    for builder in dict.fromkeys(b for runtime in FIGHTER_RUNTIME.values() for b in runtime.builders):
        module,name=builder.split(':')
        builder_sources,builder_ledger=getattr(importlib.import_module(module),name)(root,out,append)
        fighter_builder_sources+=builder_sources;ledger+=builder_ledger
    from build_outcome import generate_outcome
    outcome_sources,outcome_ledger=generate_outcome(root,out,append,scene,ground)
    ledger+=outcome_ledger
    from build_fighter_hit import generate_fighter_hit
    fighter_sources,fighter_ledger=generate_fighter_hit(root,out,append,fall)
    ledger+=fighter_ledger
    from build_walk import generate_walk
    generate_walk(root, out)
    return fighter_sources+fighter_builder_sources+outcome_sources+projectile_sources+landing_sources+[str(hud),str(special_n),str(controller),str(status),str(lb),str(overlay),str(spawns),str(fall),str(generator),'research/target-test/native/controller_native.c','research/target-test/native/controller_raw.c','research/target-test/native/route_server.c','research/target-test/native/route_arena.c','research/target-test/native/quiet_output.c','research/target-test/native/heap.c','research/target-test/native/status_native.c','research/target-test/native/hud_rng.c'],ledger+['src/melee/gr/grzakogenerator.c','src/melee/lb/lbspdisplay.c','research/target-test/native/status_native.c','research/target-test/native/build_tick.py','research/target-test/native/prepare_status.py','research/target-test/native/controller_native.c','research/target-test/native/controller_raw.c','research/target-test/native/route_server.c','research/target-test/native/route_arena.c','research/target-test/native/quiet_output.c','research/target-test/native/heap.c','research/target-test/native/route_arena_linux.inc','research/target-test/native/route_arena_apple.inc','research/target-test/native/hud_rng.c']
