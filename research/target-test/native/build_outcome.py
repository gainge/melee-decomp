"""Original source closure for bounded Pichu failure and target completion."""
from pathlib import Path
import re
from sdk_math import definition


def generate_outcome(root, out, append, scene, ground):
    ledger = []
    death = out / 'failure_death.c'
    death.write_text('')
    source = 'src/melee/ft/ft_0D31.c'
    append(death, source, ('ftCo_800D331C', 'ftCo_800D34E0',
        'ftCo_800D35FC', 'setDeadFlags', 'setDeadInvisible', 'playDeadSfx',
        'processDeath', 'enterDead', 'clampDeadPos', 'spawnDeadEffect',
        'ftCo_800D38B8', 'ftCo_800D3BC8', 'ftCo_DeadDown_Anim',
        'ftCo_DeadDown_Cam'))
    text = death.read_text()
    # Keep the reached original cleanup, callbacks, HP/stat/stock and effect
    # ordering. These guards reject unsupported grabs, pickups and modifiers.
    text = text.replace('void ftCo_800D331C(Fighter_GObj* gobj)\n{',
        'void ftCo_800D331C(Fighter_GObj* gobj)\n{\n'
        '    Fighter* scoped = GET_FIGHTER(gobj);\n'
        '    if (!native_integrated_failure || scoped->kind != Ft_Kind_Pichu || '
        'scoped->player_idx || scoped->is_sub_fighter || scoped->victim_gobj || '
        'scoped->item_gobj || scoped->x197C || scoped->x1980 || '
        'scoped->is_metal || scoped->x2226_b4 || scoped->x2180 != 6 || '
        'scoped->dmg.x18c4_source_ply != 6)\n'
        '        native_fail("unsupported original failure cleanup state");')
    death.write_text(text)
    append(death, 'src/melee/ft/kinds/ftCommon/ftCo_Throw.c', ('ftCo_800DD100',))
    append(death, 'src/melee/ft/ftcommon.c', ('ftCommon_8007DB24',
        'ftCommon_CalcGroundAccel_DashRun'))
    append(death, 'src/melee/ft/ft_0D4D.c', ('ftCo_800D4E50',))
    append(death, 'src/melee/ft/ft_0881.c', ('ft_80088C5C',))
    append(death, 'src/melee/ft/ft_0877.c', ('ft_8008805C',))
    append(death, 'src/melee/pl/plbonuslib.c', ('pl_8003FC44',))
    append(out / 'transition_player.c', 'src/melee/pl/player.c', ('Player_LoseStock', 'Player_GetStocks',
        'Player_GetFallsByIndex', 'Player_SetFallsByIndex',
        'Player_UpdateMatchFrameCount', 'Player_IncSelfDestructs',
        'Player_GetUnk45', 'Player_GetSelfDestructs', 'Player_GetFlagsBit1',
        'Player_GetNametagSlotID'))
    append(scene, 'src/melee/gm/gmvs.c', ('gm_8016B094', 'gm_8016B0E8',
        'gm_8016B8D4', 'fn_8016B88C', 'fn_8016C7F0', 'fn_8016D634'),
        'void fn_8016C46C_dontinline(int);\n')
    append(ground, 'src/melee/gr/ground.c', ('Ground_801C1158', 'Ground_801C1DE4'))
    append(ground, 'src/melee/gr/grpstadium.c', ('grStadium_801D3B4C',
        'grStadium_801D40C8'))
    append(out / 'startup_spawns.c', 'src/melee/gm/gm_16A2.c', ('gm_801693BC',))
    # Failure preserves its original message writes. Completion retains the
    # original zero-count outcome/status path; record-message/profile output
    # is excluded. Both finite episodes preserve gameplay callbacks/timing.
    text = scene.read_text()
    start = text.index('    if (gm_GetCurrentGameMode() == GM_TARGET_TEST ||',
                       text.index('void fn_8016C7F0(void)'))
    end = text.index('    if (gm_GetCurrentGameMode() == GM_EVENT &&', start)
    text = text[:start] + '''    if (native_caps.target_completion && gm_GetCurrentGameMode() == GM_TARGET_TEST &&
        controller.state.match_result == OUTCOME_UNK_1P_BONUS_STAGE_END) {
        Ground_801C1DE4(&sp24, &sp20);
        if (sp24 || sp20 != 10) native_fail("unsupported original target completion counts");
        /* Original menu/profile reads choose record-message IDs and rumble.
         * Those outputs have no supported gameplay, timing or shared RNG
         * dependency. Keep the original match-end callbacks and later status
         * outcome selection, without profile persistence/results display. */
    } else {
        if (!native_integrated_failure ||
            gm_GetCurrentGameMode() != GM_TARGET_TEST ||
            controller.state.match_result != OUTCOME_1P_GAME_OVER)
            native_fail("unsupported match-end result scope");
        Ground_801C1DE4(&sp24, &sp20);
        if (sp24 <= 0) native_fail("failure episode reached target completion");
        controller.state.unk_14 = 0x149;
        controller.state.unk_18 = 0x28;
    }
''' + text[end:]
    # Preserve the source's phase1 delay preincrement and early return. Scene
    # exit/results persistence is beyond this finite episode, so fail before
    # its first state mutation if a longer run reaches that boundary.
    text = text.replace('    if (gm_8016B3D8()) {\n        pl_80040688',
        '    native_fail("failure episode exceeded phase1 boundary");\n'
        '    if (gm_8016B3D8()) {\n        pl_80040688', 1)
    scene.write_text(text)
    # Original countdown deletion: none is created in the count-up Target Test.
    timer_source = 'src/melee/if/iftime.c'
    timer_text = (root / timer_source).read_text()
    struct_start = timer_text.index('static struct ifTime_data {')
    struct_end = timer_text.index('} ifTime_data;', struct_start) + len('} ifTime_data;')
    append(death, timer_source, ('ifTime_FreeCountdown',),
           timer_text[struct_start:struct_end] + '\n')
    # Output-only feedback and bonus records have no supported state or RNG
    # readers. Audio mapping and fighter handles remain in original helpers.
    death.write_text(death.read_text() + r'''
#include <stdio.h>
#include <string.h>
#include <melee/gm/gmvs.h>
#include <melee/gm/types.h>
#include <melee/cm/types.h>
void HSD_PadRumbleRemoveAll(void) {}
void HSD_PadRumbleOn(u8 port) {(void)port;}
int lbAudioAx_800236DC(void) {return -1;}
int lbAudioAx_80023694(void) {return -1;}
void lbAudioAx_80024C84(void) {}
void lbAudioAx_80024D50(void) {}
void lbAudioAx_8002500C(int amount) {
    if (!native_integrated_failure || amount)
        native_fail("unsupported active failure audio release");
    /* Original helper returns without writes for zero. */
}
void lbAudioAx_80025038(int amount) {
    if (!native_integrated_failure || amount)
        native_fail("unsupported active failure audio release");
}
void Camera_RequestQuake(CmQuakeKind kind, Vec3* pos) {
    if (!native_integrated_course && (!native_integrated_failure || kind != QuakeKind_Large ||
        (pos && pos != &GET_FIGHTER(Player_GetEntity(0))->cur_pos)))
        native_fail("unsupported failure camera output");
    /* Original quake request animates a camera-shake model (grLib_801C9CEC)
     * with translation channels only and no RNG; camera display and its dead
     * snapshot bookkeeping are excluded. */
    (void) kind; (void) pos;
}
void gm_80167858(int port, int nametag, int kind, int duration) {
    if (!native_integrated_failure || port || nametag != 120 ||
        kind != 0xD || duration)
        native_fail("unsupported failure rumble output");
    /* Original helper consults the output-only profile rumble setting and
     * dispatches lb_80014574(port,3,kind,duration); neither branch draws RNG. */
}
void pl_8003D644(int player,int sub,int motion,int attack) {
    (void)motion;(void)attack;
    if (!native_integrated_failure || player || sub)
        native_fail("unsupported failure bonus statistics");
    /* Original function updates bonus-only cumulative death records. */
}
void pl_8003DF44(int player,int sub) {
    if (!native_integrated_failure || player || sub ||
        GET_FIGHTER(Player_GetEntity(0))->dmg.x18c4_source_ply != 6)
        native_fail("unsupported death bonus attacker");
    /* Original early return for no last attacker. */
}

bool native_failure_tick_emit(unsigned tick, unsigned horizon) {
    static unsigned first_stock_loss_tick, first_failure_detected_tick;
    if (!native_integrated_failure) return false;
    Fighter* fp = GET_FIGHTER(Player_GetEntity(0));
    int stock = Player_GetP1Stock();
    float bottom = Stage_GetBlastZoneBottomOffset();
    unsigned bottom_bits; memcpy(&bottom_bits, &bottom, sizeof(bottom_bits));
    if (!stock && !first_stock_loss_tick) first_stock_loss_tick = tick;
    VsSceneController* controller = gmVs_GetSceneController();
    bool failed = controller->state.match_result == OUTCOME_1P_GAME_OVER &&
                  controller->state.unk_0 == 1;
    if (failed && !first_failure_detected_tick) first_failure_detected_tick = tick;
    bool stable = failed && tick > first_failure_detected_tick;
    if (first_failure_detected_tick && !failed)
        native_fail("original failure phase changed before stable boundary");
    printf("{\"failure_state\":true,\"tick\":%u,\"stock\":%d,\"falls\":%d,\"self_destructs\":%u,\"bottom_world\":%.9g,\"bottom_world_bits\":\"%08x\",\"action\":%d,\"anim_id\":%d,\"ground_or_air\":%d,\"dead_flag\":%s,\"invisible\":%s,\"death_timer\":",
        tick, stock, Player_GetFallsByIndex(0,0), Player_GetSelfDestructs(0),
        bottom,bottom_bits,fp->motion_id,fp->anim_id,fp->ground_or_air,
        fp->x2219_b1?"true":"false",fp->invisible?"true":"false");
    if (fp->motion_id == ftCo_MS_DeadDown) printf("%d",fp->mv.co.unk_deadleft.x40);
    else printf("null");
    printf(",\"first_stock_loss_tick\":%u,\"first_failure_detected_tick\":%u,\"stable_phase1_boundary\":%s,\"completed_ticks\":%u,\"stop_reason\":\"%s\"}\n",
        first_stock_loss_tick,first_failure_detected_tick,stable?"true":"false",
        tick,stable?"failure_phase1_stable":"running");
    if (!stable && tick == horizon) native_fail("failure episode exhausted bounded horizon");
    return stable;
}

#include <melee/gr/ground.h>
bool native_course_terminal_emit(unsigned tick) {
    if (!native_integrated_course || !native_integrated_failure ||
        !native_caps.target_completion)
        native_fail("unsupported cold course terminal mode");
    VsSceneController* controller = gmVs_GetSceneController();
    unsigned outcome = controller->state.match_result;
    if (!outcome) return false;
    if (controller->state.unk_0 != 1 ||
        (outcome != OUTCOME_1P_GAME_OVER &&
         outcome != OUTCOME_UNK_1P_BONUS_STAGE_END))
        native_fail("unsupported cold course terminal state");
    int remaining, total;
    Ground_801C1DE4(&remaining, &total);
    int stock = Player_GetP1Stock();
    if (total != 10 || remaining < 0 || remaining > total || stock < 0 || stock > 1 ||
        (outcome == OUTCOME_UNK_1P_BONUS_STAGE_END ? remaining != 0 :
         stock != 0 || remaining == 0))
        native_fail("unsupported original cold course terminal counts");
    /* Original scene/status/death/target callbacks already ran. These reads
     * stop the cold episode at its real completed terminal tick, without
     * replaying a stable tick or padding to an external requested horizon. */
    printf("{\"course_terminal\":true,\"completed_ticks\":%u,\"outcome\":%u,\"remaining_targets\":%d,\"match_frames\":%u,\"timer_seconds\":%u,\"timer_subframes\":%u,\"stock\":%d,\"rng_seed\":%u,\"stop_reason\":\"%s\"}\n",
        tick,outcome,remaining,controller->state.frame_count,
        controller->state.timer_seconds,controller->state.unk_2C,stock,
        *HSD_RandSeedPtr,outcome==OUTCOME_UNK_1P_BONUS_STAGE_END?"completed":"failed");
    return true;
}

''')
    ledger += ['src/melee/ft/ft_0D31.c', 'src/melee/ft/ftcommon.c',
        'src/melee/ft/ft_0877.c', 'src/melee/ft/ft_0881.c',
        'src/melee/ft/ft_0D4D.c', 'src/melee/ft/kinds/ftCommon/ftCo_Throw.c',
        'src/melee/pl/player.c', 'src/melee/pl/plbonuslib.c',
        'src/melee/cm/camera.c', 'src/melee/gr/grlib.c',
        'src/melee/gm/gmvs.c', 'src/melee/gm/gm_1601.c', 'src/melee/if/iftime.c',
        'research/target-test/native/build_outcome.py']
    return [str(death)], ledger
