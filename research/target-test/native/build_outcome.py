"""Original source closure for bounded fighter failure and target completion."""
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
        '    if (!native_integrated_course || scoped->kind != native_setup.fighter || '
        'scoped->player_idx || scoped->is_sub_fighter || scoped->victim_gobj || '
        'scoped->x197C || scoped->x1980 || '
        'scoped->is_metal || scoped->x2226_b4 || '
'(scoped->x2180 != 6 && scoped->x2180 != scoped->player_idx) || '
        '(scoped->dmg.x18c4_source_ply != 6 && scoped->dmg.x18c4_source_ply != scoped->player_idx))\n'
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
    text = text[:start] + '''    if (native_integrated_course && gm_GetCurrentGameMode() == GM_TARGET_TEST &&
        controller.state.match_result == OUTCOME_UNK_1P_BONUS_STAGE_END) {
        Ground_801C1DE4(&sp24, &sp20);
        if (sp24 || sp20 != 10) native_fail("unsupported original target completion counts");
        /* Original menu/profile reads choose record-message IDs and rumble.
         * Those outputs have no supported gameplay, timing or shared RNG
         * dependency. Keep the original match-end callbacks and later status
         * outcome selection, without profile persistence/results display. */
    } else {
        if (!native_integrated_course ||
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
#include <stdlib.h>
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
    if (!native_integrated_course || amount)
        native_fail("unsupported active failure audio release");
    /* Original helper returns without writes for zero. */
}
void lbAudioAx_80025038(int amount) {
    if (!native_integrated_course || amount)
        native_fail("unsupported active failure audio release");
}
void Camera_RequestQuake(CmQuakeKind kind, Vec3* pos) {
    /* Original quake request animates a camera-shake model (grLib_801C9CEC)
     * with translation channels only and no RNG; camera display and its dead
     * snapshot bookkeeping are excluded. */
    (void) kind; (void) pos;
}
void gm_80167858(int port, int nametag, int kind, int duration) {
    if (!native_integrated_course || port || nametag != 120 ||
        kind != 0xD || duration)
        native_fail("unsupported failure rumble output");
    /* Original helper consults the output-only profile rumble setting and
     * dispatches lb_80014574(port,3,kind,duration); neither branch draws RNG. */
}
void pl_8003D644(int player,int sub,int motion,int attack) {
    (void)motion;(void)attack;
    if (!native_integrated_course || player || sub)
        native_fail("unsupported failure bonus statistics");
    /* Original function updates bonus-only cumulative death records. */
}
void pl_8003DF44(int player,int sub) {
    int source = GET_FIGHTER(Player_GetEntity(0))->dmg.x18c4_source_ply;
    if (!native_integrated_course || player || sub || (source != 6 && source != 0))
        native_fail("unsupported death bonus attacker");
    /* Original early return for no last attacker or the fighter itself (its
     * own bomb); only another player's credit would write bonus records. */
}

#include <melee/gr/ground.h>
bool native_course_terminal_emit(unsigned tick) {
    if (!native_integrated_course)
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
/* The route server's reply after each command: how far the run is and what a
 * search scores and bins it by, without the per-tick observation stream. */
#include <melee/it/inlines.h>
#include <melee/it/types.h>
#include <melee/mp/mpcoll.h>
#include <melee/mp/mplib.h>
#include <sysdolphin/baselib/gobj.h>
extern unsigned native_broken_targets;
extern unsigned long long native_break_order;
/* A word at a time, in four independent chains: the fighter and a dozen items are fifty
 * kilobytes, and one chain waits on each multiply before the next, which made the hash a
 * tenth of a search's time. Hashes compare only within one process tree (they include
 * heap addresses), so its values are free to differ from any other build's. */
#define ROUTE_HASH_STEP(lane, word) (lane = (lane ^ (word)) * 0x9E3779B97F4A7C15ull, lane ^= lane >> 32)
static unsigned long long route_hash(unsigned long long h,const void* data,size_t size) {
    const unsigned char* p = data;
    unsigned long long a = h, b = h ^ 0x243F6A8885A308D3ull, c = h ^ 0x13198A2E03707344ull, d = h ^ 0xA4093822299F31D0ull;
    size_t i = 0;
    for (; i + 32 <= size; i += 32) {
        unsigned long long w[4];
        memcpy(w, p + i, 32);
        ROUTE_HASH_STEP(a, w[0]); ROUTE_HASH_STEP(b, w[1]); ROUTE_HASH_STEP(c, w[2]); ROUTE_HASH_STEP(d, w[3]);
    }
    for (; i + 8 <= size; i += 8) {
        unsigned long long word;
        memcpy(&word, p + i, 8);
        ROUTE_HASH_STEP(a, word);
    }
    for (; i < size; ++i) a = (a ^ p[i]) * 0x100000001B3ull;
    ROUTE_HASH_STEP(a, b); ROUTE_HASH_STEP(a, c); ROUTE_HASH_STEP(a, d);
    return a;
}
/* Every collision line where it is now (moving joints included): endpoints,
 * kind, pass-through and enabled (a hidden joint's lines, disabled by
 * mpJointHide, count as not enabled), for search guidance around walls. */
int native_course_line_count(void);
int native_route_geometry(char* out,size_t size,unsigned tick) {
    CollLine* lines = mpGetGroundCollLine();
    int count = native_course_line_count();
    size_t used = (size_t) snprintf(out,size,"{\"route_server\":\"geometry\",\"tick\":%u,\"lines\":[",tick);
    for (int i = 0; i < count && used < size; ++i) {
        Vec3 a, b;
        mpLineGetV0Pos(i,&a);
        mpLineGetV1Pos(i,&b);
        used += (size_t) snprintf(out+used,size-used,"%s[%.9g,%.9g,%.9g,%.9g,%u,%d,%d]",i?",":"",
            a.x,a.y,b.x,b.y,(unsigned)(lines[i].flags&LINE_FLAG_KIND),
            (mpLineGetFlags(i)&LINE_FLAG_PLATFORM)!=0,(lines[i].flags&(LINE_FLAG_ENABLED|LINE_FLAG_HIDDEN))==LINE_FLAG_ENABLED);
    }
    if (used < size) used += (size_t) snprintf(out+used,size-used,"]}\n");
    return (int) used;
}
/* Every live item where it is now (targets, articles, pulled items): kind,
 * serial, position, velocity, facing, whether the primary fighter owns it,
 * ground or air, item state and how many of its hitboxes are enabled (an
 * article with none, such as a dash's trail, cannot break anything).
 * Read-only; for projectile reach probes. */
int native_route_items(char* out,size_t size,unsigned tick) {
    HSD_GObj* fighter = Player_GetEntity(0);
    size_t used = (size_t) snprintf(out,size,"{\"route_server\":\"items\",\"tick\":%u,\"items\":[",tick);
    int i = 0;
    for (HSD_GObj* g = HSD_GObjPLinkHead[HSD_GOBJ_PLINK_ITEM]; g && used < size; g = g->next, ++i) {
        Item* ip = GET_ITEM(g);
        int hits = 0;
        for (int h = 0; h < 4; ++h) hits += ip->x5D4_hitboxes[h].hit.state != HitCapsule_Disabled;
        used += (size_t) snprintf(out+used,size-used,"%s[%d,%d,%.9g,%.9g,%.9g,%.9g,%.9g,%d,%d,%d,%d]",i?",":"",
            (int) ip->kind,(int) ip->x1C,ip->pos.x,ip->pos.y,ip->x40_vel.x,ip->x40_vel.y,ip->facing_dir,
            ip->owner == fighter,ip->ground_or_air != GA_Ground,(int) ip->msid,hits);
    }
    if (used < size) used += (size_t) snprintf(out+used,size-used,"]}\n");
    return (int) used;
}
/* The fighter's silhouette where it is now, for drawing a run (route_server.c
 * 'F'): the ECB relative to its position, every hurt capsule's segment and
 * radius (its bone transform applied here, as the collision pass applies it on
 * demand, since the game refreshes hurt positions only when a hitbox is
 * near), and every hit capsule's state, this tick's and the last tick's
 * centre and radius. Read-only; never for search. */
#include <melee/lb/lb_00B0.h>
int native_route_fighter(char* out,size_t size,unsigned tick) {
    Fighter* fp = GET_FIGHTER(Player_GetEntity(0));
    CollData* cd = &fp->coll_data;
    size_t used = (size_t) snprintf(out,size,"{\"route_server\":\"fighter\",\"tick\":%u,\"position\":[%.9g,%.9g],\"facing\":%.9g,\"anim_id\":%d,\"ecb\":[%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g],\"hurt\":[",
        tick,fp->cur_pos.x,fp->cur_pos.y,fp->facing_dir,(int) fp->anim_id,
        cd->ecb.top.x,cd->ecb.top.y,cd->ecb.bottom.x,cd->ecb.bottom.y,cd->ecb.right.x,cd->ecb.right.y,cd->ecb.left.x,cd->ecb.left.y);
    for (unsigned i = 0; i < fp->hurt_capsules_len && used < size; ++i) {
        HurtCapsule* h = &fp->hurt_capsules[i].capsule;
        Vec3 a = {0, 0, 0}, b = {0, 0, 0};
        if (h->bone) {
            lb_8000B1CC(h->bone,&h->a_offset,&a);
            lb_8000B1CC(h->bone,&h->b_offset,&b);
        }
        used += (size_t) snprintf(out+used,size-used,"%s[%.9g,%.9g,%.9g,%.9g,%.9g,%d]",i?",":"",
            a.x,a.y,b.x,b.y,h->scale,(int) h->state);
    }
    if (used < size) used += (size_t) snprintf(out+used,size-used,"],\"hit\":[");
    for (int i = 0; i < 4 && used < size; ++i) {
        HitCapsule* h = &fp->x914[i];
        used += (size_t) snprintf(out+used,size-used,"%s[%.9g,%.9g,%.9g,%.9g,%.9g,%d]",i?",":"",
            h->x4C.x,h->x4C.y,h->x58.x,h->x58.y,h->scale,(int) h->state);
    }
    if (used < size) used += (size_t) snprintf(out+used,size-used,"]}\n");
    return (int) used;
}
/* The fighter's and the scene's fields a capture row records that the state
 * reply leaves out (route_server.c 'D'). A paring keeps every later tick of
 * these too, so that a pared route's capture compares equal to the original's
 * row for row, not only at the finish: an L-cancel lost under hitlag shows only
 * in the frame speed. Read-only. */
int native_route_detail(char* out,size_t size,unsigned tick) {
    VsSceneController* controller = gmVs_GetSceneController();
    Fighter* fp = GET_FIGHTER(Player_GetEntity(0));
    return snprintf(out,size,"{\"route_server\":\"detail\",\"tick\":%u,\"position_z\":%.9g,\"velocity_z\":%.9g,\"ground_accel\":[%.9g,%.9g],\"ground_velocity\":%.9g,\"frame_speed\":%.9g,\"hitlag_frames\":%.9g,\"command_vars\":[%u,%u,%u,%u],\"damage_protection\":[%d,%d],\"hud\":%d,\"phase\":%u}\n",
        tick,fp->cur_pos.z,fp->self_vel.z,fp->xE4_ground_accel_1,fp->xE8_ground_accel_2,fp->gr_vel,
        fp->frame_speed_mul,fp->dmg.x195c_hitlag_frames,fp->cmd_vars[0],fp->cmd_vars[1],fp->cmd_vars[2],fp->cmd_vars[3],
        fp->x198C,fp->x1990,(int) controller->state.hud_enabled,(unsigned) controller->state.unk_0);
}
/* Conditions a route program's step waits for (route_server.c 'M'). Each reads
 * state the game keeps and writes nothing, so evaluating one cannot change the
 * run: the floor scan reads line endpoints rather than calling mpCheckFloor,
 * whose bounding check writes joint flags the game's collision reads. */
enum { ROUTE_NONE, ROUTE_GROUNDED, ROUTE_AIRBORNE, ROUTE_WALL, ROUTE_FALLING,
       ROUTE_ACTIONABLE, ROUTE_MOTION_CHANGED, ROUTE_TARGET_BROKE, ROUTE_NEAR_FLOOR,
       ROUTE_FREE, ROUTE_CONDITIONS };
typedef struct { int motion; unsigned broken; int airborne; unsigned walls; } NativeRouteMark;
void native_route_mark(NativeRouteMark* mark) {
    Fighter* fp = GET_FIGHTER(Player_GetEntity(0));
    mark->motion = fp->motion_id;
    mark->broken = native_broken_targets;
    mark->airborne = fp->ground_or_air != GA_Ground;
    mark->walls = fp->coll_data.env_flags & (Collide_RightWallHug | Collide_LeftWallHug);
}
/* Height above the nearest enabled floor line (platforms included) straight
 * below (x, y), or a negative value when none is below. */
static float route_floor_below(float x, float y) {
    CollLine* lines = mpGetGroundCollLine();
    int count = native_course_line_count();
    float best = -1.0f;
    for (int i = 0; i < count; ++i) {
        if ((lines[i].flags & LINE_FLAG_KIND) != CollLine_Floor || !(lines[i].flags & LINE_FLAG_ENABLED))
            continue;
        Vec3 a, b;
        mpLineGetV0Pos(i,&a);
        mpLineGetV1Pos(i,&b);
        float lo = a.x < b.x ? a.x : b.x, hi = a.x < b.x ? b.x : a.x;
        if (x < lo || x > hi || hi == lo) continue;
        float ly = a.y + (b.y - a.y) * (x - a.x) / (b.x - a.x);
        float height = y - ly;
        if (height >= -0.5f && (best < 0 || height < best)) best = height < 0 ? 0 : height;
    }
    return best;
}
bool native_route_condition(int condition, float param, const NativeRouteMark* mark) {
    Fighter* fp = GET_FIGHTER(Player_GetEntity(0));
    bool airborne = fp->ground_or_air != GA_Ground;
    int m = fp->motion_id;
    switch (condition) {
    case ROUTE_NONE: return false;
    case ROUTE_GROUNDED: return !airborne;
    case ROUTE_AIRBORNE: return airborne;
    case ROUTE_WALL: return (fp->coll_data.env_flags & (Collide_RightWallHug|Collide_LeftWallHug)) != 0;
    case ROUTE_FALLING: return airborne && fp->self_vel.y < 0;
    /* Free movement (ftCo_MS_Wait..FallAerialB, Squat..Landing) or an action's
     * interrupt window. */
    case ROUTE_ACTIONABLE:
        return !fp->input_disabled && ((m >= 14 && m <= 34) || (m >= 39 && m <= 42) || fp->allow_interrupt);
    case ROUTE_MOTION_CHANGED: return m != mark->motion;
    case ROUTE_TARGET_BROKE: return native_broken_targets != mark->broken;
    case ROUTE_NEAR_FLOOR: {
        if (!airborne || fp->self_vel.y >= 0) return false;
        float height = route_floor_below(fp->cur_pos.x, fp->cur_pos.y);
        return height >= 0 && height <= param;
    }
    /* Whether the fighter takes a new action from input on this tick: free
     * movement, or an attack's interrupt window. fp->allow_interrupt is the
     * attacks' own flag (ftCo_MS_Attack11..AttackAirLw clear it as they start
     * and their scripts set it); every other motion leaves it as the last
     * attack did, so after a jab's window an air dodge, a special, a helpless
     * fall and a landing's lag all pass ROUTE_ACTIONABLE. A fighter dropping
     * through a platform (ftCo_MS_Pass, 244) is in free movement: ftCo_Pass_IASA
     * takes every aerial action from the tick after it lets go of the floor. */
    case ROUTE_FREE:
        return !fp->input_disabled && ((m >= 14 && m <= 34) || (m >= 39 && m <= 42) || (m >= 244 && m <= 246) ||
                                       (m >= 44 && m <= 69 && fp->allow_interrupt));
    }
    native_fail("unknown route program condition");
    return false;
}

/* What every state reply carries: the fighter's and the run's summary, and the
 * hash that merges equal search states. Equal hashes at equal ticks merge. The
 * fighter and every live item are hashed whole (their pointers included, which
 * only splits states that could have merged); the stage's own motion is a
 * function of the tick, and targets are items. */
typedef struct {
    unsigned outcome, items, own, flying, jumps_used, wall_jumps_used, hand, taps;
    int remaining, stock, motion_id, allow_interrupt, ground_or_air, on_platform, input_disabled, wall, can_wall_jump;
    float anim_frame, facing, percent, jumpsquat, x, y, vx, vy;
    /* The two nearest of the fighter's own items that it could throw and does not hold: the kind from 1 (0 for none), where each is, how
     * fast, and how it falls. What a search meets one by, which is no good told only where. */
    unsigned loose[2];
    float loose_at[2][6], loose_far[2];
    unsigned long long hash;
} NativeRouteSummary;
void ftCommon_8007D5D4(Fighter*);
void ftCo_Fall_Enter(HSD_GObj*);
/* The fighter put in the air at a place, at rest, drifting or rising: a survey of what its projectiles break from where
 * (controller_raw.c's placing row). Nothing in the original does this, so what follows is
 * guidance for a search and never evidence. */
void native_place_fighter(float x, float y, int facing, float drift, float rising, unsigned hide) {
    HSD_GObj* fighter = Player_GetEntity(0);
    Fighter* fp = GET_FIGHTER(fighter);
    fp->cur_pos.x = x; fp->cur_pos.y = y;
    fp->facing_dir = facing < 0 ? -1.0f : 1.0f;
    fp->self_vel.x = fp->self_vel.y = fp->x8c_kb_vel.x = fp->x8c_kb_vel.y = fp->gr_vel = 0.0f;
    ftCommon_8007D5D4(fp);
    ftCo_Fall_Enter(fighter);
    /* As parts of the fighter's own: its drift in the air at its fastest, a jump from the ground as it leaves. */
    fp->self_vel.x = drift * fp->co_attrs.air_drift_max;
    fp->self_vel.y = rising * fp->co_attrs.jump_v_initial_velocity;
    fp->coll_data.cur_pos = fp->coll_data.last_pos = fp->cur_pos;
    /* A target of the mask is left with nothing to strike: what a projectile breaks behind it, or
     * of one target standing alone, is then the engine's to say. */
    for (HSD_GObj* g = hide ? HSD_GObjPLinkHead[HSD_GOBJ_PLINK_ITEM] : NULL; g; g = g->next) {
        Item* ip = GET_ITEM(g);
        if (ip->kind != It_Kind_Mato) continue;
        for (unsigned i = 0; i < 10; ++i)
            if (hide >> i & 1 && ip->xDD4_itemVar.mato.x0 == stage_info.x280[199 + i]) ip->xAC8_hurtboxNum = 0;
    }
}
static void route_summary(NativeRouteSummary* s) {
    VsSceneController* controller = gmVs_GetSceneController();
    int total;
    Ground_801C1DE4(&s->remaining, &total);
    HSD_GObj* fighter = Player_GetEntity(0);
    Fighter* fp = GET_FIGHTER(fighter);
    unsigned long long h = route_hash(0xCBF29CE484222325ull, fp, sizeof *fp);
    h = route_hash(h, HSD_RandSeedPtr, sizeof *HSD_RandSeedPtr);
    h = route_hash(h, &native_broken_targets, sizeof native_broken_targets);
    s->items = s->own = s->flying = 0;
    s->loose[0] = s->loose[1] = 0;
    memset(s->loose_at, 0, sizeof s->loose_at);
    for (HSD_GObj* g = HSD_GObjPLinkHead[HSD_GOBJ_PLINK_ITEM]; g; g = g->next) {
        Item* ip = GET_ITEM(g);
        h = route_hash(h, ip, sizeof *ip);
        s->items++;
        s->own += ip->owner == fighter;
        if (ip->owner == fighter && g != fp->item_gobj && (ip->kind == It_Kind_BombHei || ip->kind == It_Kind_Dosei || ip->kind == It_Kind_Sword || ip->kind == It_Kind_Peach_Turnip)) {
            float dx = ip->pos.x - fp->cur_pos.x, dy = ip->pos.y - fp->cur_pos.y, far = dx * dx + dy * dy;
            int at = !s->loose[0] || far < s->loose_far[0] ? 0 : !s->loose[1] || far < s->loose_far[1] ? 1 : 2;
            if (at == 0) { s->loose[1] = s->loose[0]; s->loose_far[1] = s->loose_far[0]; memcpy(s->loose_at[1], s->loose_at[0], sizeof s->loose_at[0]); }
            if (at < 2) {
                float falls[6] = {ip->pos.x, ip->pos.y, ip->x40_vel.x, ip->x40_vel.y, ip->xCC_item_attr->x10_fall_speed, ip->xCC_item_attr->x14_fall_speed_max};
                s->loose[at] = ip->kind + 1; s->loose_far[at] = far;
                memcpy(s->loose_at[at], falls, sizeof falls);
            }
        }
        /* An article that strikes with a hitbox of its own: one in flight, and not one the fighter
         * holds and strikes with its own (a cape). What it will break is no longer the fighter's doing. */
        for (unsigned i = 0; i < 4; ++i)
            if (ip->owner == fighter && ip->x5D4_hitboxes[i].hit.state != HitCapsule_Disabled) { s->flying++; break; }
    }
    s->hash = h;
    s->outcome = controller->state.match_result;
    s->stock = Player_GetP1Stock();
    s->motion_id = fp->motion_id;
    s->anim_frame = fp->cur_anim_frame;
    s->allow_interrupt = fp->allow_interrupt;
    s->ground_or_air = fp->ground_or_air;
    s->facing = fp->facing_dir;
    s->jumps_used = fp->x1968_jumpsUsed;
    s->percent = fp->dmg.x1830_percent;
    s->jumpsquat = fp->co_attrs.jump_startup_time;
    s->on_platform = fp->ground_or_air == GA_Ground && mpColl_IsOnPlatform(&fp->coll_data);
    s->input_disabled = fp->input_disabled;
    s->wall = (fp->coll_data.env_flags & Collide_RightWallHug) ? -1 : (fp->coll_data.env_flags & Collide_LeftWallHug) ? 1 : 0;
    s->wall_jumps_used = fp->x1969_walljumpUsed;
    s->can_wall_jump = (int) fp->can_walljump;
    s->x = fp->cur_pos.x; s->y = fp->cur_pos.y;
    s->vx = fp->self_vel.x; s->vy = fp->self_vel.y;
    /* The item in hand, its kind from 1. With one, whether a throw now would be strong: a direction the stick
     * came to fewer ticks ago than ftCo_80095328 asks (bit 0 across, bit 1 up or down). With none, whether the
     * fighter's one tether of this air is spent (bit 2): the same press then does nothing. With none and one of its
     * own in the air, how long until a press of A, or Z, could take it back (from bit 3, by eights of ticks): the game
     * refuses one within x1C ticks of the last such press (ftCo_800D705C), whatever that one did. Either way (bit 6),
     * whether the next tick is the last of the freeze of a hit taken, the one whose sticks say where it sends the fighter. */
    s->hand = fp->item_gobj ? 1 + GET_ITEM(fp->item_gobj)->kind : 0;
    s->taps = !s->hand ? fp->used_tether << 2 | (s->flying && fp->x67C < p_ftCommonData->x1C ? (p_ftCommonData->x1C - fp->x67C + 7) / 8 << 3 : 0) : (fp->active_sticky.lstick.x < p_ftCommonData->x3FC) | (fp->active_sticky.lstick.y < p_ftCommonData->x3FC) << 1;
    if (fp->allow_sdi && fp->dmg.x195c_hitlag_frames > 1.0f && fp->dmg.x195c_hitlag_frames <= 2.0f) s->taps |= 1 << 6;
}

int native_route_state(char* out,size_t size,unsigned tick,bool terminal) {
    VsSceneController* controller = gmVs_GetSceneController();
    NativeRouteSummary s;
    route_summary(&s);
    char loose[512] = "";
    for (int i = 0, n = 0; i < 2 && s.loose[i]; ++i)
        n += snprintf(loose + n, sizeof loose - n, "%s[%u,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g]", i ? "," : "", s.loose[i], s.loose_at[i][0], s.loose_at[i][1],
                      s.loose_at[i][2], s.loose_at[i][3], s.loose_at[i][4], s.loose_at[i][5]);
    return snprintf(out,size,"{\"route_server\":\"state\",\"tick\":%u,\"terminal\":%s,\"outcome\":%u,\"remaining_targets\":%d,\"broken_targets\":%u,\"break_order\":\"%llx\",\"match_frames\":%u,\"timer_seconds\":%u,\"timer_subframes\":%u,\"stock\":%d,\"rng_seed\":%u,\"motion_id\":%d,\"anim_frame\":%.9g,\"allow_interrupt\":%d,\"ground_or_air\":%d,\"facing\":%.9g,\"jumps_used\":%u,\"percent\":%.9g,\"jumpsquat\":%.9g,\"on_platform\":%d,\"input_disabled\":%d,\"wall\":%d,\"wall_jumps_used\":%u,\"can_wall_jump\":%d,\"items\":%u,\"own_items\":%u,\"flying\":%u,\"steer_draws\":%u,\"steer_site\":%u,\"steer_options\":%u,\"steer_drawn\":%u,\"hand\":%u,\"taps\":%u,\"loose\":[%s],\"position\":[%.9g,%.9g],\"velocity\":[%.9g,%.9g],\"hash\":\"%016llx\"}\n",
        tick,terminal?"true":"false",s.outcome,s.remaining,native_broken_targets,native_break_order,controller->state.frame_count,
        controller->state.timer_seconds,controller->state.unk_2C,s.stock,*HSD_RandSeedPtr,
        s.motion_id,s.anim_frame,s.allow_interrupt,s.ground_or_air,s.facing,s.jumps_used,s.percent,s.jumpsquat,s.on_platform,s.input_disabled,s.wall,s.wall_jumps_used,s.can_wall_jump,
        s.items,s.own,s.flying,native_steered.draws,native_steered.site,native_steered.options,native_steered.drawn,s.hand,s.taps,loose,s.x,s.y,s.vx,s.vy,s.hash);
}

/* The same state as one little-endian struct (route_server.c 'T'), for a
 * client that unpacks it in one call instead of parsing JSON. Its floats are
 * the JSON reply's values: each is printed with %.9g and read back, so the two
 * replies compare equal field for field (the exact float32 would differ from
 * the JSON value in its last bits once widened to a double). */
static double route_json_float(float value) {
    char text[32];
    snprintf(text, sizeof text, "%.9g", value);
    return strtod(text, 0);
}
typedef struct __attribute__((packed)) {
    unsigned int tick; unsigned char terminal; unsigned int outcome; int remaining; unsigned int broken;
    unsigned long long break_order; unsigned int match_frames, timer_seconds, timer_subframes; int stock;
    unsigned int rng_seed; int motion_id; double anim_frame; int allow_interrupt, ground_or_air; double facing;
    unsigned int jumps_used; double percent, jumpsquat; int on_platform, input_disabled, wall;
    unsigned int wall_jumps_used; int can_wall_jump; unsigned int items, own_items, flying;
    unsigned int steer_draws, steer_site, steer_options, steer_drawn, hand, taps;
    unsigned int loose[2]; double loose_at[2][6];
    double x, y, vx, vy; unsigned long long hash;
} NativeRouteStateRecord;
_Static_assert(sizeof(NativeRouteStateRecord) == NATIVE_ROUTE_RECORD, "route.STATE_RECORD is this record behind one status byte");
int native_route_state_binary(unsigned char* out,size_t size,unsigned tick,bool terminal) {
    if (size < sizeof(NativeRouteStateRecord)) return -1;
    VsSceneController* controller = gmVs_GetSceneController();
    NativeRouteSummary s;
    route_summary(&s);
    NativeRouteStateRecord r = {
        .tick = tick, .terminal = terminal, .outcome = s.outcome, .remaining = s.remaining,
        .broken = native_broken_targets, .break_order = native_break_order,
        .match_frames = controller->state.frame_count, .timer_seconds = controller->state.timer_seconds,
        .timer_subframes = controller->state.unk_2C, .stock = s.stock, .rng_seed = *HSD_RandSeedPtr,
        .motion_id = s.motion_id, .anim_frame = route_json_float(s.anim_frame),
        .allow_interrupt = s.allow_interrupt, .ground_or_air = s.ground_or_air,
        .facing = route_json_float(s.facing), .jumps_used = s.jumps_used,
        .percent = route_json_float(s.percent), .jumpsquat = route_json_float(s.jumpsquat),
        .on_platform = s.on_platform, .input_disabled = s.input_disabled, .wall = s.wall,
        .wall_jumps_used = s.wall_jumps_used, .can_wall_jump = s.can_wall_jump,
        .items = s.items, .own_items = s.own, .flying = s.flying,
        .steer_draws = native_steered.draws, .steer_site = native_steered.site,
        .steer_options = native_steered.options, .steer_drawn = native_steered.drawn,
        .hand = s.hand, .taps = s.taps,
        .x = route_json_float(s.x), .y = route_json_float(s.y),
        .vx = route_json_float(s.vx), .vy = route_json_float(s.vy), .hash = s.hash };
    for (int i = 0; i < 2; ++i) {
        r.loose[i] = s.loose[i];
        for (int k = 0; k < 6; ++k) r.loose_at[i][k] = route_json_float(s.loose_at[i][k]);
    }
    memcpy(out, &r, sizeof r);
    return (int) sizeof r;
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
