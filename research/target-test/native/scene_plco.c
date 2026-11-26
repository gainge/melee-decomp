/* Host pointer-width boundary for the real PlCo.dat ftLoadCommonData table. */
#include "host.h"
#include "runtime_setup.h"
#include "native_fighter.h"
#include "package.h"

#include <stdarg.h>
#include <stdio.h>
#include <stddef.h>
#include <stdint.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>

#include <melee/ft/types.h>
#include <melee/cm/camera.h>
#include <melee/cm/types.h>
#include <melee/ft/fighter.h>
#include <melee/ef/efasync.h>
#include <melee/ft/ftdata.h>
#include <melee/ft/ftparts.h>
#include <melee/ft/ftcommon.h>
#include <melee/ft/ftaction.h>
#include <melee/ft/ftanim.h>
#include <melee/sfx/crowdsfx.h>
#include <melee/ft/kinds/ftCommon/ftCo_Fall.h>
#include <sysdolphin/baselib/random.h>
#include <melee/ft/kinds/ftCommon/types.h>
#include <melee/ft/kinds/ftCommon/forward.h>
#include <melee/it/it_3F14.h>
#include <melee/it/types.h>
#include <melee/gr/ground.h>
#include <melee/lb/lbarchive.h>
#include <melee/lb/types.h>
#include <melee/lb/lbanim.h>
#include <melee/lb/lb_00B0.h>
#include <melee/lb/lbfile.h>
#include <melee/lb/lbshadow.h>
#include <melee/pl/player.h>
#include <sysdolphin/baselib/archive.h>
#include <sysdolphin/baselib/class.h>
#include <sysdolphin/baselib/gobj.h>
#include <sysdolphin/baselib/gobjproc.h>
#include <sysdolphin/baselib/jobj.h>
#include <sysdolphin/baselib/aobj.h>
#include <sysdolphin/baselib/fobj.h>
#include <sysdolphin/baselib/id.h>
#include <sysdolphin/baselib/mobj.h>
#include <sysdolphin/baselib/memory.h>

_Static_assert(sizeof(ftCommonData) == 0x818,
               "PlCo common fighter scalar layout changed");
_Static_assert(offsetof(ftCommonData, x814) == 0x814,
               "PlCo common fighter tail offset changed");
_Static_assert(offsetof(ftCommonData, sub_colors) == 0x6DC,
               "PlCo subcolor offset changed");
_Static_assert(offsetof(ftCommonData, x7D8) == 0x7D8,
               "PlCo color offset changed");
_Static_assert(sizeof(ftCo_DatAttrs) == 0x184,
               "PlPc fighter attribute scalar layout changed");
_Static_assert(sizeof(ftData) == 24 * sizeof(void*),
               "PlPc fighter pointer table layout changed");
_Static_assert(sizeof(ftHurtboxInit) == 40,
               "PlPc hurtbox record layout changed");

static ftCommonData common_data;
static struct Fighter_804D6524_t common_scale_data;
static CrowdConfig common_crowd_data;
/* ftLoadCommonData x4 (Fighter_804D6550): one f32 row per item throw state,
 * LightThrowF through HeavyThrowLw4 (ftCo_ItemThrow.c indexes by motion). */
static ftCo_ItemThrowAttrs common_item_throw[ftCo_MS_HeavyThrowLw4 - ftCo_MS_LightThrowF + 1];
/* ftLoadCommonData x8 (Fighter_804D654C): swing speed per swing type (sword,
 * bat, parasol, fan, star rod, lipstick) and swing motion (ftswing.c). */
static float common_swing_speed[6][5];
/* Fighter_804D6530 (ftLoadCommonData x24): per-kind damage shake graphs as
 * guest (Vec2* graph, count) word pairs, indexed air/ground/electric by
 * ftCo_80090594. The host keeps the pair shape with pointer-width slots. */
static Vec2 common_damage_shake[3][8];
static void* common_damage_shake_table[6];
/* ftLoadCommonData x28/x2C: grab-mash and smash-charge shake graphs, guest
 * (Vec2* graph, int count) records read through Fighter_ShakeTable_t. */
static Vec2 common_shake_graphs[2][8];
static struct Fighter_ShakeTable_t common_shake_tables[2];
static void* common_pointers[23];
static FighterPartsTable* typed_parts_table[Ft_Kind_Max];
static Fighter_804D6540_t* typed_reserved_parts[Ft_Kind_Max];
static HSD_Archive common_archive;
static bool common_ready;
static void decode_reserved_parts(const uint8_t* body, uint32_t size, uint32_t descriptor);
static void decode_fighter_parts(const uint8_t* body, uint32_t size);
/* PlCo ftLoadCommonData's per-kind parts and reserved-parts table offsets. */
static uint32_t common_parts_table, common_reserved_parts_table, common_size;
/* ftParts_8007487C asserts at most 11 models (Fighter::x5F4_arr holds 12). */
enum { NATIVE_VIS_MODEL_MAX = 11 };
/* A model's lookup holds x0 contiguous variants; ftParts_80074B6C shows the
 * selected one and hides the rest (Bowser's shell, Link's sheathed sword). */
enum { NATIVE_VIS_VARIANT_MAX = 8 };
/* Each variant lists DObj indices into the fighter's DObj list (124 slots,
 * ftParts_80074194) or, for lookup 2, the metal list x203C (32 slots); a list
 * is at most one entry per slot (Ganondorf's body variant names 67). */
enum { NATIVE_VIS_DOBJ_MAX = 124, NATIVE_VIS_METAL_DOBJ_MAX = 32 };
/* Original it_804D6D38 range: monster and character items before the Pokemon. */
static Article* fighter_item_registry[It_PKind_Start - It_Kind_Kuriboh];
Article** native_item_character_registry(void);
static Article** active_fighter_registry(void){return native_integrated_course?native_item_character_registry():fighter_item_registry;}
Article** it_804D6D38;
/* Bounded by Ft_Dynamics_NumMax (ftCo_8009CF84's assertion), by the eleven
 * dynamics hit records ftColl_8007B320 accepts, and by a per-chain bone count
 * far below the 0x140-entry DynamicsData pool (lb_8000FA94). */
enum { NATIVE_DYNAMICS_CHAIN_MAX = 16, NATIVE_DYNAMICS_HIT_MAX = 11 };
_Static_assert(sizeof(struct lb_00F9_UnkDesc1Inner) == 0x3C,
               "archive dynamics parameter layout changed");
_Static_assert(sizeof(ftData_x34) == 8 && sizeof(AbsorbDesc) == 20,
               "PlPc thrown/point descriptor layout changed");
_Static_assert(sizeof(ftData_x44_t) == 28 &&
               offsetof(ftData_x44_t, unkC) == 12,
               "PlPc ECB descriptor layout changed");
static CmSubject fighter_camera_subjects[70];
CmSubject* cm_804D6458;
CmSubject* cm_804D645C;
CmSubject* cm_804D6460;
CmSubject* cm_804D6468;
static const int startup_motion_ids[5] = { 0x23, 7, 8, 9, 0x25 };
/* FtSFX's three random voice tables: ft_800889F4 draws HSD_Randi(num) from
 * the shared RNG, so num and the id list are decoded into host records. */
enum { NATIVE_SFX_CHOICES_MAX = 16 };
static unsigned landing_wait_transitions;
/* One fighter entity's decoded archive data and its source-backed spawn
 * progress. Player_80031AD0 creates the selected fighter and, for a selection
 * whose ftMapping_list row names a second kind (Zelda's Sheik), a sleeping
 * sub-fighter after it. F is the fighter being decoded or created; outside
 * creation it is the selected fighter, the only one that acts. */
struct scene_fighter {
    unsigned kind;
    bool sub;
    FighterPartsTable fighter_parts_table;
    ftData fighter_data;
    unsigned fighter_part_count, character_body_size;
    const uint8_t* character_body;
    /* PlCo reserves parts for accessory joints (Fighter_804D6540: Kirby's
     * copy hats, Link's and Young Link's equipment). The costume tree has a
     * joint for every other part, and a motion animates exactly those while no
     * accessory is attached; ftParts_80074110 leaves the reserved parts
     * unbound. */
    Fighter_804D6540_x0_t fighter_reserved_entries[32];
    Fighter_804D6540_t fighter_reserved_desc;
    bool fighter_reserved_part[140];
    unsigned fighter_costume_joint_count;
    unsigned fighter_motion_count;
    struct ftData_x8 fighter_parts_desc;
    void* fighter_vis_table[4][4];
    FtPartsVisLookup fighter_vis_lookup[16][NATIVE_VIS_MODEL_MAX];
    struct TempS fighter_vis_temps[16][NATIVE_VIS_MODEL_MAX][NATIVE_VIS_VARIANT_MAX];
    int fighter_vis_variants[NATIVE_VIS_MODEL_MAX];
    u16 fighter_texture_indices[4][ARRAY_SIZE(((CostumeTObjList*) 0)->costume_tobjs)];
    u16* fighter_texture_index_table[4];
    ftCo_DatAttrs fighter_attrs;
    /* Special attributes are host-endian copies of the archive's 32-bit
     * words; each fighter's original code reads them through its own struct
     * type. */
    _Alignas(16) uint8_t fighter_ext_attrs[NATIVE_ATTRIBUTES_MAX];
    void* fighter_articles[NATIVE_ARTICLE_SLOTS_MAX];
    ftDynamics fighter_dynamics;
    /* ftData x20: the shield pose, an HSD_Joint tree Guard applies to the
     * fighter's parts (ftAnim_8006FA58/80070010/80070108), and its x8 scalar. */
    ftData_x20 fighter_shield;
    HSD_Joint fighter_shield_joints[140];
    BoneDynamicsTemplate fighter_dynamic_bones[Ft_Dynamics_NumMax];
    /* ftData x2C x10, indexed by a motion's blend slot (ftData x10 byte 1):
     * per chain, how many leading joints stay animated (ftCo_8009CB40), or
     * null. */
    s32* fighter_dynamic_motion_slots[256];
    s32 fighter_dynamic_motion_counts[256][Ft_Dynamics_NumMax];
    struct lb_00F9_UnkDesc1Inner fighter_dynamic_params[Ft_Dynamics_NumMax][NATIVE_DYNAMICS_CHAIN_MAX];
    AbsorbDesc fighter_dynamic_hits[NATIVE_DYNAMICS_HIT_MAX];
    ftData_x30 fighter_hurtbox_desc;
    ftData_x44_t fighter_ecb;
    ftData_x58_t fighter_ik;
    ftData_x34 fighter_thrown_hitbox;
    AbsorbDesc fighter_collision_points[2];
    /* Sized to the original Fighter hurt capsule array (Bowser has 15). */
    ftHurtboxInit fighter_hurtbox_inits[ARRAY_SIZE(((Fighter*) 0)->hurt_capsules)];
    itPickup fighter_pickup;
    Vec2 fighter_vec2;
    int fighter_effect_bones[5];
    /* The Wait choice table of a sub-fighter, which has no Wait package
     * (skeleton.c decodes the selected fighter's). Bounded like that table
     * (skeleton.c WAIT_CHOICE_ROWS_MAX). */
    WaitStruct fighter_wait_choices[16];
    WaitStruct fighter_squat_choices[16];
    HSD_Archive fighter_archive;
    bool fighter_ready;
    CmSubject* fighter_camera_subject;
    unsigned fighter_spawn_pose_reads;
    unsigned fighter_special_attr_callbacks;
    unsigned fighter_audio_stop_count;
    unsigned fighter_audio_release_count;
    unsigned fighter_spawn_floor_queries;
    /* Whether the spawn floor query found floor within its 10 units, so
     * Fighter_Spawn grounded the fighter (Game & Watch's course), and the
     * position the query started from. */
    bool fighter_spawn_grounded;
    /* x34_scale.z as the kind's OnLoad leaves it: Fighter_80068E64's 1 off
     * Flat Zone, or Game & Watch's own width attribute. */
    float fighter_scale_z;
    Vec3 fighter_spawn_query_position;
    unsigned fighter_spawn_camera_outputs;
    Mtx fighter_spawn_pre_transform_mtx;
    unsigned fighter_spawn_ondeath_calls;
    /* Shared-RNG draws the fighter's own OnDeath makes at spawn (Kirby's
     * ftKb_Init_OnDeath draws his copy-hat roll). */
    unsigned fighter_spawn_ondeath_rng_draws;
    unsigned fighter_spawn_cpu_inits;
    unsigned fighter_spawn_empty_queue_clears;
    unsigned fighter_spawn_thrown_setups;
    unsigned fighter_spawn_collision_point_setups;
    unsigned fighter_initial_Fall_requests;
    unsigned fighter_initial_Fall_dynamics;
    /* A sub-fighter's ftCo_800BFD04 Sleep entry, its only motion. */
    unsigned sub_sleep_entries;
    uint32_t fighter_spawn_cpu_seed_before, fighter_spawn_cpu_seed_after;
    bool fighter_spawn_cpu_floor_hit;
    int fighter_spawn_cpu_floor_index;
    Vec3 fighter_spawn_cpu_floor_position;
    uint32_t fighter_metal_offsets[140];
    Fighter_WaitAnimData fighter_motion_rows[512];
    const uint8_t* motion_archive_body;
    uint32_t motion_archive_size;
    bool motion_archive_ready;
    FigaTree startup_motion_trees[5];
    unsigned startup_motion_lookup_count;
    unsigned startup_motion_parse_count;
    FigaTree* motion_trees[512];
    s8* motion_nodes[512];
    FigaTrack* motion_tracks[512];
    FtSFX fighter_sfx;
    FtSFXArr fighter_sfx_arrays[3];
    s32 fighter_sfx_ids[3][NATIVE_SFX_CHOICES_MAX];
    FigaTree initial_Fall_tree;
    s8 initial_Fall_nodes[141];
    FigaTrack initial_Fall_tracks[512];
    CmdUnion* initial_Fall_command;
    unsigned initial_Fall_parse_count;
    unsigned initial_Fall_load_count;
    unsigned initial_Fall_command_count;
    unsigned initial_Fall_transition_count;
    unsigned initial_Fall_entry_count;
    /* A grounded spawn's initial action: Fighter_Spawn's ftCommon_8007D92C
     * enters Wait (ft_8008A348) instead of Fall. */
    bool initial_Wait;
    int startup_motion_active_msid;
    HSD_Joint* costume_joint;
    HSD_MatAnimJoint costume_matanim_joints[140];
    HSD_MatAnimJoint* costume_matanim_opaque;
    HSD_Archive costume_archive;
    bool costume_ready;
    /* ftData x1C: one part-animation record per Fighter::x8B0 slot. */
    ftData_x1C fighter_part_anims[5];
    ftData_x1C* fighter_part_anim_table[5];
    uint8_t fighter_part_anim_parts[5][64];
    HSD_AnimJoint* fighter_part_anim_lists[5][16];
};
static struct scene_fighter scene_fighters[2] = {
    { .startup_motion_active_msid = -1 }, { .startup_motion_active_msid = -1, .sub = true } };
static struct scene_fighter* F = &scene_fighters[0];
static struct scene_fighter* const selected_fighter = &scene_fighters[0];
static struct scene_fighter* const sub_fighter = &scene_fighters[1];
unsigned native_scene_fighter_part_count(void){return selected_fighter->fighter_part_count;}
/* F's fighter object once Fighter_Create has allocated it (a sub-fighter's
 * follows the selected fighter's in the fighter plink). */
static Fighter* scene_fighter_of_kind(void)
{
    for (HSD_GObj* gobj = HSD_GObjPLinkHead[HSD_GOBJ_PLINK_FIGHTER]; gobj; gobj = gobj->next)
        if (GET_FIGHTER(gobj)->kind == F->kind) return GET_FIGHTER(gobj);
    return NULL;
}
/* The initial action has started: the fighter entered Fall from the air, or
 * Wait from a grounded spawn. Later motions take the general paths. */
static bool initial_action_started(void)
{
    return F->initial_Fall_transition_count || F->initial_Wait;
}
static void require_motion_row(int id)
{
    if(id<0||(unsigned)id>=F->fighter_motion_count||!F->fighter_motion_rows[id].x0){
        static char message[96];
        snprintf(message,sizeof message,"unsupported integrated motion graph ID %d (of %u)",id,F->fighter_motion_count);
        native_fail(message);
    }
}
/* Rows naming the same animation segment share one parsed tree, as the
 * original keeps x590 when ftData_80085CD8 finds the segment cached. */
static int motion_segment(int id)
{
    require_motion_row(id);
    for(int i=0;i<id;++i)
        if(F->fighter_motion_rows[i].x0&&F->fighter_motion_rows[i].x4==F->fighter_motion_rows[id].x4&&
           F->fighter_motion_rows[i].x8==F->fighter_motion_rows[id].x8)return i;
    return id;
}
static FigaTree* motion_tree(int id)
{
    id=motion_segment(id);
    if(id==ftCo_SM_Fall)return &F->initial_Fall_tree;
    if(!F->motion_trees[id]&&!(F->motion_trees[id]=calloc(1,sizeof(FigaTree))))
        native_fail("motion tree allocation failed");
    return F->motion_trees[id];
}
/* HSD_GObj_80391260 registers camera, light, JObj, fog in that order after
 * an empty GObj function list. Full HSD library initialization is pending. */
u8 HSD_GObj_CameraKind = 0;
u8 HSD_GObj_JObjKind = 2;
/* gm_18A1.c: All-Star mode state (zero-initialized). Target Test reads none
 * of it; fn_8017DF28 returns its address only in All-Star mode. */
#include <melee/gm/types.h>
UnkAllstarData gm_80473A18;
extern HSD_JObjInfo ftJObj;
extern StaticPlayer player_slots[Gm_Player_NumMax];
extern unsigned native_scene_spawn_pose_index;

/* gmvs fn_8016E730 calls Camera_Init(70) before fighter creation. Preserve
 * only its subject-pool/free-list segment for this bounded scene path. */
void native_scene_camera_pool_prepare(unsigned count)
{
    if (count != 70 || cm_804D6458 || cm_804D645C ||
        cm_804D6460 || cm_804D6468)
        native_fail("fighter camera subject pool count or init order changed");
    memset(fighter_camera_subjects, 0, sizeof(fighter_camera_subjects));
    cm_804D6458 = cm_804D645C = fighter_camera_subjects;
    for (unsigned i = 0; i + 1 < count; ++i)
        fighter_camera_subjects[i].prev = &fighter_camera_subjects[i + 1];
    fighter_camera_subjects[count - 1].prev = NULL;
    cm_804D6460 = cm_804D6468 = NULL;
}

CmSubject* native_scene_original_Camera_80029020(void);

/* Each created fighter takes the next pool subject, appended to the active
 * list: the selected fighter the first, a sub-fighter the second. */
CmSubject* Camera_80029020(void)
{
    unsigned index = F->sub;
    CmSubject* previous = index ? selected_fighter->fighter_camera_subject : NULL;
    if (F->fighter_camera_subject || (index && !previous) ||
        cm_804D6458 != &fighter_camera_subjects[index] ||
        cm_804D645C != fighter_camera_subjects ||
        cm_804D6460 != previous || cm_804D6468 != previous)
        native_fail("fighter camera subject free list changed before allocation");
    CmSubject* subject = native_scene_original_Camera_80029020();
    if (subject != &fighter_camera_subjects[index] ||
        cm_804D6458 != &fighter_camera_subjects[index + 1] ||
        cm_804D6460 != (previous ? previous : subject) || cm_804D6468 != subject ||
        subject->next || subject->prev != previous || (previous && previous->next != subject) ||
        subject->state != CmSubjectState_Active ||
        subject->pos.x || subject->pos.y || subject->pos.z ||
        subject->bone_pos.x || subject->bone_pos.y || subject->bone_pos.z ||
        subject->state_timer || subject->force_inactive ||
        subject->ext.h.x != -1.f || subject->ext.h.y != 1.f ||
        subject->ext.v.x != 1.f || subject->ext.v.y != -1.f ||
        subject->ext.v.z != 1.f ||
        memcmp(&subject->target_ext, &subject->ext,
               sizeof(subject->ext)))
        native_fail("fighter original camera subject allocation changed");
    F->fighter_camera_subject = subject;
    return subject;
}

void native_scene_original_Player_LoadPlayerCoords(s32, Vec3*);

void Player_LoadPlayerCoords(s32 slot, Vec3* position)
{
    /* Probe fault injection, disabled in the source-backed scene run. */
    if (slot == 0 && native_scene_spawn_pose_index != UINT32_MAX)
        player_slots[0].transformed[0] = native_scene_spawn_pose_index;
    if (slot != 0 || !position || F->fighter_spawn_pose_reads ||
        player_slots[0].transformed[0] != 0 ||
        player_slots[0].transformed[1] != 1 ||
        player_slots[0].facing_direction != 1.f ||
        !stage_info.x280[0])
        native_fail("fighter source player pose index or facing changed");
    Vec3 source_spawn;
    lb_8000B1CC(stage_info.x280[0], NULL, &source_spawn);
    if (memcmp(&player_slots[0].player_poses.byIndex[0], &source_spawn,
               sizeof(Vec3)) ||
        memcmp(&player_slots[0].player_poses.byIndex[1], &source_spawn,
               sizeof(Vec3)))
        native_fail("fighter source player spawn pose changed");
    native_scene_original_Player_LoadPlayerCoords(slot, position);
    if (memcmp(position, &source_spawn, sizeof(Vec3)))
        native_fail("fighter original player pose read changed");
    ++F->fighter_spawn_pose_reads;
}

void native_scene_original_ftCo_800D105C(Fighter_GObj*);
/* ftKindCalcIndiviParamTable entry for every registered kind (fighter_runtime.c). */
void native_calc_indivi_param(HSD_GObj* gobj)
{
    Fighter* fp = gobj ? GET_FIGHTER(gobj) : NULL;
    if (!fp || fp->kind != F->kind ||
        fp->ft_data != &F->fighter_data || F->fighter_special_attr_callbacks ||
        fp->dat_attrs != fp->dat_attrs_backup)
        native_fail("fighter source special attribute dispatch changed");
    ++F->fighter_special_attr_callbacks;
    native_original_CalcIndiviParam[F->kind](gobj);
}

/* The original full spawn reset completed before this attribute setup. */
void ftCo_800D105C(Fighter_GObj* gobj)
{
    Fighter* fp = gobj ? GET_FIGHTER(gobj) : NULL;
    if (!fp || fp->kind != F->kind || F->fighter_spawn_pose_reads != 1)
        native_fail("fighter spawn reset did not consume its source player pose");
    Vec3 expected = player_slots[0].player_poses.byIndex[
        player_slots[0].transformed[0]];
    expected.x += fp->facing_dir * fp->x40 * fp->x34_scale.x;
    /* Fighter_NewSpawn_80068E40 numbers spawns in creation order. */
    u32 spawn_number = F->sub ? GET_FIGHTER(player_slots[0].player_entity[0])->x8_spawnNum + 1 : 1;
    if (fp->x8_spawnNum != spawn_number ||
        memcmp(&fp->cur_pos, &expected, sizeof(Vec3)) ||
        memcmp(&fp->prev_pos, &expected, sizeof(Vec3)) ||
        fp->facing_dir != player_slots[0].facing_direction ||
        fp->facing_dir1 != fp->facing_dir ||
        fp->x34_scale.y != fp->x34_scale.x ||
        fp->pos_delta.x || fp->pos_delta.y || fp->pos_delta.z ||
        fp->cur_anim_frame || fp->frame_speed_mul != 1.f ||
        fp->dmg.x1830_percent != Player_GetDamage(0) ||
        fp->shield_health != p_ftCommonData->x260_startShieldHealth ||
        fp->fall_fast || fp->item_gobj || fp->cmd_timer ||
        fp->wall_jump_input_timer != 254 || fp->x2180 != 6 ||
        !fp->x2229_b4)
        native_fail("fighter original spawn reset state changed");
    /* x2222_b0 (Donkey Kong's cargo carry) only rescales its attributes at a
     * scale other than 1. A multi-jump fighter's OnLoad points x2D0 at its
     * attributes (Kirby's), whose jump impulses ftCo_800D0CBC scales by 1. */
    if (fp->x34_scale.y != 1.f || fp->x197C || fp->is_metal ||
        fp->x2229_b1 || (fp->x2D0 && (void*) fp->x2D0 != fp->dat_attrs))
        native_fail("unsupported fighter startup attribute modifier branch");
    if (ftKindCalcIndiviParamTable[F->kind] != native_calc_indivi_param ||
        !native_original_CalcIndiviParam[F->kind])
        native_fail("fighter source individual attribute callback is missing");
    native_scene_original_ftCo_800D105C(gobj);
    if (F->fighter_special_attr_callbacks != 1 ||
        memcmp(&fp->co_attrs, &F->fighter_attrs, sizeof(F->fighter_attrs)) ||
        memcmp(&fp->x294_itPickup, &F->fighter_pickup, sizeof(F->fighter_pickup)) ||
        memcmp(&fp->x2C4, &F->fighter_vec2, sizeof(F->fighter_vec2)) ||
        memcmp(fp->dat_attrs, F->fighter_data.ext_attr, native_fighter_kind(F->kind)->attributes_size))
        native_fail("fighter original attribute setup copy changed");
}

void native_scene_audio_stop_channel(int id, int volume, int pan, int track)
{
    static const int channels[] = { 0x36, 0x37, 0x1e, 0x1f, 0x2a, 0x2b,
        0x42, 0x43, 0x4e, 0x4f, 0x5a, 0x5b, 0x72, 0x73 };
    if (id != 0x83d61 || volume != 0 || pan != 0x40 ||
        F->fighter_audio_stop_count >= 14 ||
        track != channels[F->fighter_audio_stop_count])
        native_fail("unsupported fighter startup audio output command");
    ++F->fighter_audio_stop_count;
}

void native_scene_audio_release_handle(int handle)
{
    if (handle != 0 || F->fighter_audio_release_count >= 2)
        native_fail("unsupported fighter startup audio output handle");
    ++F->fighter_audio_release_count;
}

/* Subaction command 9 and the heavy-hit damage states request a background
 * flash (lb_0219.c): a colour overlay on a display GObj that no gameplay path
 * reads and that draws no RNG. The flash GObj does not exist here, and the
 * narrowest equivalent of the output is nothing. Search reached it through
 * Fox's smash scripts (test_bg_flash.py). */
void lbBgFlash_80021C48(unsigned kind, unsigned priority)
{
    (void)kind;
    (void)priority;
}

/* Scene-only guard around the original, asset-backed ECB setup body. */
void __real_ft_80081B38(Fighter_GObj*);
void __wrap_ft_80081B38(Fighter_GObj* gobj)
{
    Fighter* fp = gobj ? GET_FIGHTER(gobj) : NULL;
    if (!fp || fp->kind != F->kind ||
        F->fighter_special_attr_callbacks != 1 ||
        F->fighter_audio_stop_count != 14 || F->fighter_audio_release_count != 2 ||
        fp->bury_grkind != native_setup.stage || fp->bury_timer_1 ||
        fp->xE4_ground_accel_1 || fp->xE8_ground_accel_2 ||
        fp->self_vel.x || fp->self_vel.y || fp->self_vel.z ||
        fp->x74_self_accel.x || fp->x74_self_accel.y || fp->x74_self_accel.z ||
        fp->gr_vel || fp->xD4_unk_vel.x || fp->xD4_unk_vel.y ||
        fp->xD4_unk_vel.z ||
        fp->x2068_attackID != 1 || fp->x206C_attack_instance ||
        fp->dmg.x18d4.x2070_int || fp->x2070.x2070_int ||
        fp->x2074.x207C.y != 6 || fp->dmg.x18d8.xC != 6 ||
        fp->x2144 != -1 || fp->x2148 != -1 || fp->x214C != -1 ||
        fp->x2150 != -1 || fp->x2154 != -1 || fp->x2158 != -1 ||
        fp->x215C != -1 || fp->x2160 != -1 || fp->x2164 || fp->x2168)
        native_fail("fighter original post-attribute reset state changed");
    if (fp->ft_data->x44 != &F->fighter_ecb || !fp->parts ||
        fp->x34_scale.y != 1.f)
        native_fail("fighter typed spawn ECB source changed");
    const s16 bones[] = { F->fighter_ecb.unk0, F->fighter_ecb.unk2, F->fighter_ecb.unk4,
        F->fighter_ecb.unk6, F->fighter_ecb.unk8, F->fighter_ecb.unkA };
    for (unsigned i = 0; i < 6; ++i)
        if (bones[i] < 0 || bones[i] >= F->fighter_part_count || !fp->parts[bones[i]].joint)
            native_fail("fighter spawn ECB bone is not a live joint");
    __real_ft_80081B38(gobj);
    CollData* c = &fp->coll_data;
    if (fp->ecb_lock || c->x0_gobj != gobj ||
        memcmp(&c->cur_pos, &fp->cur_pos, sizeof(Vec3)) ||
        memcmp(&c->last_pos, &fp->cur_pos, sizeof(Vec3)) ||
        c->ecb_source.kind != ECBSource_JObj ||
        c->ecb_source.x4.x0.x108_joint != fp->parts[0].joint ||
        c->ecb_source.x124 != F->fighter_ecb.unkC ||
        c->ecb_source.x128 != 10.f || c->ecb_source.x12C != 10.f ||
        c->ledge_snap_x != F->fighter_ecb.ledge_snap_x ||
        c->ledge_snap_y != F->fighter_ecb.ledge_snap_y ||
        c->ledge_snap_height != F->fighter_ecb.ledge_snap_height ||
        c->x50 != fp->co_attrs.weight || c->floor.index != -1 ||
        c->floor.flags || c->floor.normal.x ||
        c->floor.normal.y != 1.f || c->floor.normal.z ||
        c->floor_skip != -1 || c->joint_id_skip != -1 ||
        c->joint_id_only != -1 || c->ledge_id_left != -1 ||
        c->ledge_id_right != -1 || c->x130_flags ||
        c->env_flags || c->prev_env_flags ||
        c->left_facing_wall.index != -1 ||
        c->right_facing_wall.index != -1 || c->ceiling.index != -1 ||
        c->x34_flags.b1234 != 1 || c->facing_dir != -1 ||
        c->ecb.top.x || c->ecb.top.y != 8.f ||
        c->ecb.bottom.x || c->ecb.bottom.y ||
        c->ecb.right.x != 4.f || c->ecb.right.y != 4.f ||
        c->ecb.left.x != -4.f || c->ecb.left.y != 4.f ||
        memcmp(&c->ecb, &c->prev_ecb, sizeof(ftECB)) ||
        memcmp(&c->ecb, &c->desired_ecb, sizeof(ftECB)) ||
        memcmp(&c->ecb, &c->x64_ecb, sizeof(ftECB)) ||
        memcmp(&c->ecb, &c->xE4_ecb, sizeof(ftECB)))
        native_fail("fighter original spawn ECB setup changed");
    for (unsigned i = 0; i < 6; ++i)
        if (c->ecb_source.x4.x0.x10C_joint[i] != fp->parts[bones[i]].joint)
            native_fail("fighter original spawn ECB joint binding changed");
}

bool __real_ft_80082A68(Fighter_GObj*);

bool __wrap_ft_80082A68(Fighter_GObj* gobj)
{
    Fighter* fp = gobj ? GET_FIGHTER(gobj) : NULL;
    if (!fp || fp->kind != F->kind || F->fighter_spawn_floor_queries ||
        fp->smash_attrs.x2135 != -1 || fp->x2229_b6 ||
        fp->coll_data.ecb_source.kind != ECBSource_JObj)
        native_fail("fighter natural spawn floor-query branch changed");
    Vec3 position = fp->cur_pos;
    bool hit = __real_ft_80082A68(gobj);
    /* A hit moves the fighter onto the floor it found; only y changes. A miss
     * leaves the fighter in place; its collision box can still touch a wall
     * (env_flags), as a large fighter does at another fighter's spawn. */
    if (hit ? fp->coll_data.floor.index == -1 || fp->cur_pos.x != position.x ||
              fp->cur_pos.z != position.z ||
              memcmp(&fp->cur_pos, &fp->coll_data.cur_pos, sizeof(Vec3))
            : fp->coll_data.floor.index != -1 ||
              memcmp(&position, &fp->cur_pos, sizeof(position)))
    {
        fprintf(stderr, "native: spawn floor query hit=%d floor=%d env=%#x position=(%.9g,%.9g)->(%.9g,%.9g)\n",
                hit, fp->coll_data.floor.index, fp->coll_data.env_flags,
                position.x, position.y, fp->cur_pos.x, fp->cur_pos.y);
        native_fail("fighter original spawn floor-query result changed");
    }
    ++F->fighter_spawn_floor_queries;
    F->fighter_spawn_grounded = hit;
    F->fighter_spawn_query_position = position;
    return hit;
}

/* Output-only camera subject update is omitted for GrTPc; no fighter,
 * scheduling or RNG writes, and no course gameplay consumer of the subject.
 * Retain the source-allocated pointer and its initialized active state. */
void ftCamera_80076064(Fighter* fp)
{
    /* Fighter_Spawn grounds the fighter after a spawn floor-query hit
     * (ftCommon_8007D6A4) and otherwise puts it in the air (ftCommon_8007D5D4).
     * The rectangle is set from the position before the query. */
    if (!fp) native_fail("fighter original spawn air/rectangle state changed");
    const Vec3* query = &F->fighter_spawn_query_position;
    bool branch = F->fighter_spawn_grounded
        ? fp->ground_or_air == GA_Ground && !fp->ecb_lock &&
          !(fp->coll_data.x130_flags & CollData_X130_Locked) && !fp->x1968_jumpsUsed &&
          !fp->x1969_walljumpUsed && fp->gr_vel == fp->self_vel.x && !fp->self_vel.x
        : fp->ground_or_air == GA_Air && fp->ecb_lock == 10 &&
          (fp->coll_data.x130_flags & CollData_X130_Locked) && fp->x1968_jumpsUsed == 1 &&
          !fp->gr_vel && !fp->x98_atk_shield_kb.z;
    if (fp->kind != F->kind || F->fighter_spawn_floor_queries != 1 || !branch ||
        fp->cur_pos.z || fp->x74_self_accel.y ||
        fp->x890_cameraBox != F->fighter_camera_subject ||
        fp->dmg.x1930.xC.x != query->x - 4.f ||
        fp->dmg.x1930.xC.y != query->x + 4.f ||
        fp->dmg.x1930.xC.z != query->y + fp->co_attrs.x17C ||
        memcmp(&fp->dmg.x1930.x0, &fp->dmg.x1930.xC, sizeof(Vec3)))
        native_fail("fighter original spawn air/rectangle state changed");
    if (stage_info.grkind != native_setup.stage || F->fighter_spawn_camera_outputs ||
        fp->x890_cameraBox->state != CmSubjectState_Active)
        native_fail("unsupported fighter spawn camera output branch");
    if (fp->x34_scale.z != F->fighter_scale_z)
        native_fail("unsupported fighter spawn transformation branch");
    memcpy(F->fighter_spawn_pre_transform_mtx, fp->x44_mtx, sizeof(Mtx));
    ++F->fighter_spawn_camera_outputs;
}

/* Fighter_Spawn calls its same-source transformation/scale bodies directly.
 * Verify their resulting state at the following original OnDeath callback. */
static void verify_fighter_spawn_model(Fighter* fp)
{
    /* A z scale other than 1 makes Fighter_UnkApplyTransformation_8006C0F0
     * store the flattening matrix in x44_mtx, and Fighter_UpdateModelScale
     * puts the z scale on the root's x axis. */
    bool flat = fp->x34_scale.z != 1.f;
    bool matrix = !flat ? !memcmp(F->fighter_spawn_pre_transform_mtx, fp->x44_mtx, sizeof(Mtx)) : true;
    for (unsigned row = 0; flat && row < 3; ++row)
        for (unsigned col = 0; col < 4; ++col)
            matrix &= isfinite(fp->x44_mtx[row][col]);
    if (F->fighter_spawn_camera_outputs != 1 || fp->x34_scale.z != F->fighter_scale_z || !matrix)
        native_fail("fighter original default transformation changed matrix");
    HSD_JObj* root = GET_JOBJ(fp->gobj);
    Vec3 scale, translation;
    HSD_JObjGetScale(root, &scale);
    HSD_JObjGetTranslation(root, &translation);
    float expected = ftCommon_GetModelScale(fp);
    float expected_x = flat ? fp->x34_scale.z : expected;
    if (!isfinite(expected) || expected <= 0.f ||
        scale.x != expected_x || scale.y != expected || scale.z != expected ||
        memcmp(&translation, &fp->cur_pos, sizeof(Vec3)))
        native_fail("fighter original spawn model scale or position changed");
    HSD_JObjSetupMatrix(root);
    const float position[] = { fp->cur_pos.x, fp->cur_pos.y, fp->cur_pos.z };
    for (unsigned row = 0; row < 3; ++row)
        for (unsigned col = 0; col < 4; ++col) {
            float value = col == 3 ? position[row] :
                          col == row ? (row ? expected : expected_x) : 0.f;
            if (!isfinite(root->mtx[row][col]) ||
                fabsf(root->mtx[row][col] - value) > 0.00001f)
                native_fail("fighter scaled spawn joint matrix changed");
        }
}

/* lbShadow_8000ED54 allocates an HSD_Shadow and configures its camera and
 * display object. Preserve its fighter-owned flags; keep rendering absent. */
void lbShadow_8000ED54(LbShadow* lbshadow, HSD_JObj* jobj)
{
    if (!lbshadow)
        native_fail("fighter shadow state pointer is null");
    Fighter* fp = (Fighter*) ((uint8_t*) lbshadow -
                             offsetof(Fighter, x20A4));
    if (fp->kind != F->kind ||
        fp->x890_cameraBox != F->fighter_camera_subject ||
        cm_804D6460 != selected_fighter->fighter_camera_subject ||
        cm_804D6468 != fp->x890_cameraBox ||
        jobj != fp->parts[0].joint)
        native_fail("fighter camera subject was not stored before shadow setup");
    lbshadow->x0_b0 = false;
    lbshadow->x0_b1 = false;
    lbshadow->x0_b3 = false;
    lbshadow->x0_b4 = false;
    lbshadow->x0_b5 = false;
    lbshadow->shadow = NULL;
}

/* Every float word of a converted attribute block must be finite; which words
 * are floats comes from the block's C struct (attribute_layout.py). */
static void require_finite_words(const void* block, const uint16_t* offsets,
                                 unsigned count, const char* message)
{
    for (unsigned i = 0; i < count; ++i) {
        float value;
        memcpy(&value, (const uint8_t*) block + offsets[i], sizeof(value));
        if (!isfinite(value)) native_fail(message);
    }
}

static uint32_t read_be32(const uint8_t* p)
{
    return ((uint32_t) p[0] << 24) | ((uint32_t) p[1] << 16) |
           ((uint32_t) p[2] << 8) | p[3];
}

static uint16_t read_be16(const uint8_t* p)
{
    return ((uint16_t) p[0] << 8) | p[1];
}

/* Runs the kind's original ftData_OnLoad entry and checks its gameplay
 * writes: attribute backup and the article registrations. Capability flags
 * such as can_walljump are per-kind original writes (Pikachu sets none). */
/* Set while the kind's OnLoad runs: Peach's reads two motion lengths
 * (ftData_80085E50) before the startup lookups, which then take the typed
 * any-motion path the integrated course uses after the initial Fall. */
static bool fighter_onload_lookups;
static void native_scene_fighter_onload_boundary(HSD_GObj* gobj)
{
    const NativeFighter* row = native_fighter_kind(F->kind);
    Fighter* fp = gobj ? GET_FIGHTER(gobj) : NULL;
    if (!fp || fp->kind != F->kind || fp->ft_data != &F->fighter_data ||
        !fp->dat_attrs_backup || it_804D6D38 != active_fighter_registry())
        native_fail("fighter OnLoad dispatch state changed");
    for (unsigned i = 0; i < row->article_count; ++i)
        if (active_fighter_registry()[row->articles[i].item_kind - It_Kind_Kuriboh])
            native_fail("fighter OnLoad dispatch state changed");
    fighter_onload_lookups = native_integrated_course;
    native_original_OnLoad[F->kind](gobj);
    fighter_onload_lookups = false;
    F->fighter_scale_z = fp->x34_scale.z;
    if (!isfinite(F->fighter_scale_z) || F->fighter_scale_z <= 0.f)
        native_fail("fighter OnLoad z scale changed");
    if (fp->dat_attrs != fp->dat_attrs_backup ||
        memcmp(fp->dat_attrs_backup, F->fighter_ext_attrs, row->attributes_size))
        native_fail("fighter OnLoad attrs or article registry changed");
    for (unsigned i = 0; i < row->article_count; ++i)
        if (active_fighter_registry()[row->articles[i].item_kind - It_Kind_Kuriboh] !=
            F->fighter_articles[row->articles[i].slot])
            native_fail("fighter OnLoad attrs or article registry changed");
}

/* Shared-RNG draws fighter creation makes besides the selected fighter's
 * two CPU-timer draws (ftCo_800A101C): each fighter's OnDeath draws, and a
 * sub-fighter's own two CPU-timer draws. */
unsigned native_scene_fighter_spawn_rng_draws(void)
{
    return selected_fighter->fighter_spawn_ondeath_rng_draws +
           (sub_fighter->kind ? 2 + sub_fighter->fighter_spawn_ondeath_rng_draws : 0);
}

static void native_scene_fighter_ondeath_callback(HSD_GObj* gobj)
{
    Fighter* fp = gobj ? GET_FIGHTER(gobj) : NULL;
    if (!fp || fp->kind != F->kind || fp->ft_data != &F->fighter_data)
        native_fail("fighter OnDeath dispatch state changed");
    verify_fighter_spawn_model(fp);
    if (F->fighter_spawn_ondeath_calls ||
        fp->costume_id != 0 || fp->is_always_metal || fp->is_metal ||
        fp->metal_timer || fp->metal_health || fp->x2226_b3 ||
        fp->x2226_b4 || fp->x2226_b5 || fp->x2226_b7 ||
        fp->smash_attrs.x2134_vibrateFrame || fp->x2030 ||
        Player_GetMoreFlagsBit0(fp->player_idx) || fp->hurt_capsules_len != F->fighter_hurtbox_desc.count ||
        fp->x2219_b3 || fp->x221A_b5 || fp->x221D_b2)
        native_fail("fighter original spawn modifier/collision resets changed");
    ColorOverlay* overlays[] = { &fp->x408, &fp->x488, &fp->x508 };
    for (unsigned i = 0; i < 3; ++i)
        if (overlays[i]->x8_ptr1 || overlays[i]->x4_pri ||
            overlays[i]->x28_colanim.ptr || overlays[i]->x7C_color_enable ||
            overlays[i]->x7C_flag2)
            native_fail("fighter original spawn color resets changed");
    for (unsigned i = 0; i < ARRAY_SIZE(fp->x914); ++i)
        if (fp->x914[i].state != HitCapsule_Disabled)
            native_fail("fighter original spawn hitbox reset changed");
    for (unsigned i = 0; i < fp->hurt_capsules_len; ++i)
        if (fp->hurt_capsules[i].capsule.state != HurtCapsule_Enabled ||
            fp->hurt_capsules[i].capsule.skip_update_pos)
            native_fail("fighter original spawn hurtbox enable changed");
    unsigned draws = native_rng_draw_count();
    native_original_OnDeath[F->kind](gobj);
    F->fighter_spawn_ondeath_rng_draws = native_rng_draw_count() - draws;
    if (fp->x5AC.model_num != F->fighter_parts_desc.x0.model_num || !fp->x221D_b2)
        native_fail("fighter original OnDeath visibility state changed");
    /* OnDeath selects each model's variant per kind. Pikachu selects 0 for
     * model 1, which has no variant in any lookup, so the display update
     * shows nothing for it. */
    for (unsigned i = 0; i < F->fighter_parts_desc.x0.model_num; ++i)
        if (fp->x5F4_arr[i].prev < -1 ||
            (fp->x5F4_arr[i].prev > 0 && fp->x5F4_arr[i].prev >= F->fighter_vis_variants[i]) ||
            fp->x5F4_arr[i].idx != -1)
            native_fail("fighter original OnDeath visibility index changed");
    ++F->fighter_spawn_ondeath_calls;
}

void native_scene_original_ftCo_800A101C(Fighter*, int, int, int);
void native_scene_original_efAsync_QueueClear(EF_QueuedEffect**);

void ftCo_800A101C(Fighter* fp, int kind, int level, int flags)
{
    if (!fp || fp->kind != F->kind || F->fighter_spawn_ondeath_calls != 1 ||
        F->fighter_spawn_cpu_inits || flags != 0 ||
        kind != Player_GetCpuType(fp->player_idx) ||
        level != Player_GetCpuLevel(fp->player_idx))
        native_fail("fighter source spawn CPU setup arguments changed");
    F->fighter_spawn_cpu_seed_before = *HSD_RandSeedPtr;
    uint32_t expected_seed = F->fighter_spawn_cpu_seed_before;
    expected_seed = expected_seed * 214013u + 2531011u;
    int first_random = 10.0 * (float) (expected_seed >> 16) / (1 << 16);
    expected_seed = expected_seed * 214013u + 2531011u;
    float second_random = (float) (expected_seed >> 16) / (1 << 16);
    float vertical_jump = fp->co_attrs.jump_v_initial_velocity *
                          fp->co_attrs.air_jump_v_multiplier;
    float expected_jump_height = vertical_jump * vertical_jump /
                                 (2.0 * fp->co_attrs.gravity);
    native_scene_original_ftCo_800A101C(fp, kind, level, flags);
    F->fighter_spawn_cpu_seed_after = *HSD_RandSeedPtr;
    if (*HSD_RandSeedPtr != expected_seed)
        native_fail("fighter original spawn CPU RNG progression changed");
    if (fp->cpu.kind != kind || fp->cpu.level != level || fp->cpu.x14 != 0)
        native_fail("fighter original spawn CPU config changed");
    if (fp->cpu.x7C != first_random || fp->cpu.x80 != first_random)
        native_fail("fighter original spawn CPU random timer changed");
    int expected_delay = (10 - level) *
        (second_random * 15.f + 15.f) + 10.f;
    if (kind == 7) expected_delay /= 2;
    if (fp->cpu.x34 != expected_delay)
        native_fail("fighter original spawn CPU random delay changed");
    if (fp->cpu.write_pos != fp->cpu.buffer || fp->cpu.csP ||
        fp->cpu.command_duration)
        native_fail("fighter original spawn CPU command reset changed");
    if (fp->cpu.x558 != expected_jump_height)
        native_fail("fighter original spawn CPU jump height changed");
    ++F->fighter_spawn_cpu_inits;
}

bool native_scene_original_ftCo_800A0FB0(Vec3*, int*, u32*, Vec3*,
    int, int, int, float, float, float, float, float);

bool ftCo_800A0FB0(Vec3* pos, int* line, u32* flags, Vec3* normal,
    int skip_floor, int skip_joint, int only_joint, float x0, float y0,
    float x1, float y1, float threshold)
{
    if (F->fighter_spawn_ondeath_calls != 1 || F->fighter_spawn_cpu_inits ||
        !pos || !line || !flags || !normal || skip_floor != -1 ||
        skip_joint != -1 || only_joint != -1 || x0 != x1 || threshold != 0.f)
        native_fail("unsupported fighter spawn CPU floor-ray branch");
    bool hit = native_scene_original_ftCo_800A0FB0(pos, line, flags, normal,
        skip_floor, skip_joint, only_joint, x0, y0, x1, y1, threshold);
    if (hit && (*line < 0 || *line >= 87 ||
        !isfinite(pos->x) || !isfinite(pos->y) || !isfinite(pos->z)))
        native_fail("fighter original spawn CPU floor-ray result invalid");
    F->fighter_spawn_cpu_floor_hit = hit;
    F->fighter_spawn_cpu_floor_index = *line;
    if (hit) F->fighter_spawn_cpu_floor_position = *pos;
    return hit;
}

void efAsync_QueueClear(EF_QueuedEffect** head)
{
    if (native_integrated_course && F->fighter_spawn_empty_queue_clears == 1) {
        if (!head)
            native_fail("null retiring item effects queue");
        for (HSD_GObj* gobj = HSD_GObjPLinkHead[HSD_GOBJ_PLINK_ITEM];
             gobj; gobj = gobj->next) {
            Item* item = gobj->user_data;
            if (!item || head != &item->xBC0) continue;
            const NativeArticle* article = native_article_for_item(item->kind);
            if (item->kind != It_Kind_Mato && !(article && article->spawn))
                native_fail("unsupported retiring item effects queue owner");
            /* Item_8026A8EC cancels pending effects before freeing the item.
             * A supported article can retire before its priority-9 flush (for
             * example Mario's cape on death with effect 1150 queued). Keep the
             * original clear: it frees requests without dispatching effects or
             * consuming shared RNG. Flushing here would change that ordering. */
            native_scene_original_efAsync_QueueClear(head);
            if (*head) native_fail("original retiring item effects queue changed");
            return;
        }
        native_fail("unsupported retiring item effects queue identity");
    }
    if (!head || *head || F->fighter_spawn_cpu_inits != 1 ||
        F->fighter_spawn_empty_queue_clears)
        native_fail("unsupported fighter nonempty spawn effects queue");
    native_scene_original_efAsync_QueueClear(head);
    if (*head)
        native_fail("fighter original empty spawn effects queue changed");
    ++F->fighter_spawn_empty_queue_clears;
}

void native_scene_original_ft_8007C17C(Fighter_GObj*);
void native_scene_original_ft_8007C630(Fighter_GObj*);

void ft_8007C17C(Fighter_GObj* gobj)
{
    Fighter* fp = gobj ? GET_FIGHTER(gobj) : NULL;
    if (!fp || fp->kind != F->kind || F->fighter_spawn_cpu_inits != 1 ||
        F->fighter_spawn_empty_queue_clears != 1 || F->fighter_spawn_thrown_setups ||
        fp->ft_data->x34 != &F->fighter_thrown_hitbox)
        native_fail("fighter thrown-hitbox setup source state changed");
    native_scene_original_ft_8007C17C(gobj);
    HitCapsule* hit = &fp->x1064_thrownHitbox;
    HSD_JObj* bone = fp->parts[F->fighter_thrown_hitbox.x0].joint;
    Vec3 expected = { bone->mtx[0][3], bone->mtx[1][3], bone->mtx[2][3] };
    if (hit->state != HitCapsule_Unk2 || hit->x4 || hit->jobj != bone ||
        hit->scale != F->fighter_thrown_hitbox.scale ||
        hit->b_offset.x || hit->b_offset.y || hit->b_offset.z ||
        hit->x43_b1 || hit->x43_b2 || fp->x2227_b2 || hit->x44 || hit->x45 ||
        memcmp(&hit->x4C, &expected, sizeof(Vec3)) ||
        memcmp(&hit->x58, &expected, sizeof(Vec3)))
        native_fail("fighter original transformed thrown-hitbox setup changed");
    for (unsigned i = 0; i < ARRAY_SIZE(hit->victims_1); ++i)
        if (hit->victims_1[i].victim || hit->victims_2[i].victim)
            native_fail("fighter original thrown-hitbox victim reset changed");
    ++F->fighter_spawn_thrown_setups;
}

void ft_8007C630(Fighter_GObj* gobj)
{
    Fighter* fp = gobj ? GET_FIGHTER(gobj) : NULL;
    if (!fp || fp->kind != F->kind || F->fighter_spawn_thrown_setups != 1 ||
        F->fighter_spawn_collision_point_setups ||
        fp->ft_data->x38 != F->fighter_collision_points)
        native_fail("fighter collision-point setup source state changed");
    native_scene_original_ft_8007C630(gobj);
    for (unsigned i = 0; i < ARRAY_SIZE(fp->x1614); ++i) {
        AbsorbDesc* source = &F->fighter_collision_points[i];
        HSD_JObj* bone = fp->parts[source->x0_bone_id].joint;
        /* Original PSMTXMultVec: rounded pair multiply, pair FMA, pair sum. */
        Vec3 expected = {
            fmaf(bone->mtx[0][2],source->x4_offset.z,bone->mtx[0][0]*source->x4_offset.x)+
                fmaf(bone->mtx[0][3],1.f,bone->mtx[0][1]*source->x4_offset.y),
            fmaf(bone->mtx[1][2],source->x4_offset.z,bone->mtx[1][0]*source->x4_offset.x)+
                fmaf(bone->mtx[1][3],1.f,bone->mtx[1][1]*source->x4_offset.y),0.f };
        if (fp->x1614[i].x4 != bone || fp->x1614[i].x0 != source->x10_size ||
            memcmp(&fp->x1614[i].x8, &expected, sizeof(Vec3)) ||
            memcmp(&fp->x1614[i].x14, &expected, sizeof(Vec3)))
            native_fail("fighter original transformed collision-point setup changed");
    }
    ++F->fighter_spawn_collision_point_setups;
}

static void emit_fighter_spawn_state(Fighter_GObj* gobj)
{
    Fighter* fp = GET_FIGHTER(gobj);
    HSD_JObj* root = GET_JOBJ(gobj);
    /* The initial action's tree: Fall from the air, Wait's submotion on a
     * grounded spawn. The checkpoint keeps the Fall field names. */
    FigaTree* tree = motion_tree(fp->anim_id);
    unsigned tracks=0;for(unsigned i=0;i<F->fighter_costume_joint_count;++i)tracks+=tree->nodes[i];
    printf("{\"checkpoint\":\"%s\","
           "\"position\":[%.9g,%.9g,%.9g],"
           "\"model_scale\":[%.9g,%.9g,%.9g],"
           "\"floor_index\":%d,\"ground_or_air\":%d,"
           "\"cpu_kind\":%d,\"cpu_level\":%d,"
           "\"cpu_floor_ray_hit\":%s,\"cpu_floor_ray_index\":%d,"
           "\"cpu_floor_ray_position\":[%.9g,%.9g,%.9g],"
           "\"rng_seed_before_CPU\":%u,\"rng_seed_after_CPU\":%u,"
           "\"rng_seed_final\":%u,\"self_velocity\":[%.9g,%.9g,%.9g],"
           "\"OnDeath_calls\":%u,\"initial_action_requested\":%d,"
           "\"motion_id\":%d,\"anim_id\":%d,"
           "\"anim_frame\":%.9g,\"anim_duration\":%.9g,"
           "\"Fall_transition_completed\":true,\"Fighter_Create_completed\":true,"
           "\"action_callbacks_installed\":true,\"action_callbacks_executed\":false,"
           "\"Fall_nodes\":%u,\"Fall_tracks_bound\":%u,"
           "\"Fall_entry_completed\":true,\"player_state\":%d,"
           "\"input_disabled\":true,\"command_END_executed\":true,"
           "\"command_timer\":%.9g,\"command_frame_count\":%.9g,"
           "\"node2_translation\":[%.9g,%.9g,%.9g],"
           "\"thrown_bone\":%d,\"thrown_scale\":%.9g,"
           "\"thrown_state\":%d,\"thrown_position\":[%.9g,%.9g,%.9g],"
           "\"collision_points\":[[%.9g,%.9g,%.9g],[%.9g,%.9g,%.9g]]}\n",
           F->initial_Wait ? "initial-wait" : "initial-fall",
           fp->cur_pos.x, fp->cur_pos.y, fp->cur_pos.z,
           root->scale.x, root->scale.y, root->scale.z,
           fp->coll_data.floor.index, fp->ground_or_air,
           fp->cpu.kind, fp->cpu.level,
           F->fighter_spawn_cpu_floor_hit ? "true" : "false",
           F->fighter_spawn_cpu_floor_index, F->fighter_spawn_cpu_floor_position.x,
           F->fighter_spawn_cpu_floor_position.y, F->fighter_spawn_cpu_floor_position.z,
           F->fighter_spawn_cpu_seed_before, F->fighter_spawn_cpu_seed_after,
           *HSD_RandSeedPtr, fp->self_vel.x, fp->self_vel.y, fp->self_vel.z,
           F->fighter_spawn_ondeath_calls, F->initial_Wait ? ftCo_MS_Wait : ftCo_MS_Fall,
           fp->motion_id, fp->anim_id, fp->cur_anim_frame, tree->frames, F->fighter_costume_joint_count, tracks,
           player_slots[0].player_state, fp->x3E4_fighterCmdScript.timer,
           fp->x3E4_fighterCmdScript.frame_count, fp->parts[2].joint->translate.x,
           fp->parts[2].joint->translate.y, fp->parts[2].joint->translate.z,
           F->fighter_thrown_hitbox.x0, fp->x1064_thrownHitbox.scale,
           fp->x1064_thrownHitbox.state,
           fp->x1064_thrownHitbox.x4C.x, fp->x1064_thrownHitbox.x4C.y,
           fp->x1064_thrownHitbox.x4C.z,
           fp->x1614[0].x8.x, fp->x1614[0].x8.y, fp->x1614[0].x8.z,
           fp->x1614[1].x8.x, fp->x1614[1].x8.y, fp->x1614[1].x8.z);
}

void __real_Fighter_ChangeMotionState(Fighter_GObj*, FtMotionId, MotionFlags,
    float, float, float, Fighter_GObj*);

extern MotionState* ftData_CharacterStateTables[Ft_Kind_Max];

/* GameCube flag-word fields read by the fighter/animation code. Host
 * positions are measured like the command layouts (command_native.c). */
static u32 host_motion_flags_for(u32 word, bool entered)
{
    static struct { unsigned char shift,width; } fields[16];
    static unsigned count;
    if(!count){
        union Fighter_x594 u;
#define NATIVE_FLAG(expr) do{memset(&u,0,sizeof u);expr=-1;u32 m=(u32)u.x594_s32; \
        fields[count].shift=(unsigned char)__builtin_ctz(m);fields[count++].width=(unsigned char)__builtin_popcount(m);}while(0)
        NATIVE_FLAG(u.x0.x594_b0);NATIVE_FLAG(u.x0.x594_b1_loop);NATIVE_FLAG(u.x0.x594_b2);
        NATIVE_FLAG(u.x0.x594_b3);NATIVE_FLAG(u.x0.x594_b4);NATIVE_FLAG(u.x0.x594_b5);
        NATIVE_FLAG(u.x0.x594_b6);NATIVE_FLAG(u.x0.x594_b7);NATIVE_FLAG(u.x0.x596_bits.x7);
        NATIVE_FLAG(u.x0_1.x594_bits);NATIVE_FLAG(u.x0_1.x597_bits);
#undef NATIVE_FLAG
    }
    u32 host=0,covered=0;
    for(unsigned i=0;i<count;++i){
        u32 mask=(1u<<fields[i].width)-1u;unsigned be=32u-fields[i].shift-fields[i].width;
        host|=((word>>be)&mask)<<fields[i].shift;covered|=mask<<be;
    }
    /* Some rows carry another kind in the original data (Pichu's and Mario's
     * 262..288 carry 0x21), so the kind must match only for an entered motion. */
    if((word&~covered)||(entered&&(word&0x3f)!=(u32)F->kind))
        native_fail("unsupported integrated motion flags/dynamics");
    return host;
}
static u32 host_motion_flags(u32 word){return host_motion_flags_for(word,true);}
/* The last host-layout flag word installed per fighter. The Wait idle selector
 * (ftwaitanim.c) calls ftCo_8009E7B4 before storing the new row's flags, so the
 * original reads the previous motion's flags; natively those are already host. */
static Fighter* host_flags_fighter;
static s32 host_flags_word;
static void set_host_motion_flags(Fighter* fp,u32 word)
{
    fp->x594.x594_s32=(s32)host_motion_flags(word);
    host_flags_fighter=fp;host_flags_word=fp->x594.x594_s32;
}

void __wrap_Fighter_ChangeMotionState(Fighter_GObj* gobj, FtMotionId msid,
    MotionFlags flags, float start, float speed, float blend, Fighter_GObj* other)
{
    Fighter* fp = gobj ? GET_FIGHTER(gobj) : NULL;
    if (F->sub) {
        /* Fighter_Create puts a sub-fighter to sleep (ftCo_800BFD04); it
         * enters no other motion, since transformation is out of scope. */
        if (!fp || fp->kind != F->kind || !fp->is_sub_fighter || msid != ftCo_MS_Sleep ||
            flags != Ft_MF_None || start || speed != 1.f || blend || other ||
            F->fighter_spawn_collision_point_setups != 1 || F->sub_sleep_entries)
            native_fail("unsupported sub-fighter motion");
        __real_Fighter_ChangeMotionState(gobj, msid, flags, start, speed, blend, other);
        MotionState* state = &ftData_MotionStateList[msid];
        if (fp->motion_id != msid || fp->anim_id != -1 || fp->x3E4_fighterCmdScript.x8.u ||
            fp->anim_cb != state->anim_cb || fp->input_cb != state->input_cb ||
            fp->phys_cb != state->phys_cb || fp->coll_cb != state->coll_cb ||
            fp->cam_cb != state->cam_cb)
            native_fail("original sub-fighter Sleep entry changed");
        ++F->sub_sleep_entries;
        return;
    }
    if (native_integrated_course && initial_action_started() &&
        msid == ftCo_MS_DeadDown) {
        /* The original blast-zone check is positional, even while grounded
         * on a floor below the boundary (including moving course geometry).
         * Preserve that state through the original death entry. */
        if (!fp || fp->kind != F->kind || fp->player_idx != 0 ||
            (fp->ground_or_air != GA_Air && fp->ground_or_air != GA_Ground) ||
            flags != Ft_MF_None ||
            start || speed != 1.f || blend || other || fp->x2219_b1)
            native_fail("unsupported original bottom-death transition");
        __real_Fighter_ChangeMotionState(gobj, msid, flags, start, speed, blend, other);
        MotionState* state = &ftData_MotionStateList[msid];
        if (fp->motion_id != msid || fp->anim_id != -1 ||
            fp->x3E4_fighterCmdScript.x8.u || fp->x8A4_animBlendFrames ||
            fp->anim_cb != state->anim_cb || fp->input_cb != state->input_cb ||
            fp->phys_cb != state->phys_cb || fp->coll_cb != state->coll_cb ||
            fp->cam_cb != state->cam_cb)
            native_fail("original no-asset DeadDown callbacks changed");
        ++landing_wait_transitions;
        printf("{\"motion_transition\":%u,\"action\":%d,\"submotion\":-1,\"floor\":%d,\"position\":[%.9g,%.9g,%.9g],\"blend\":%.9g,\"callbacks_installed\":true,\"rng_seed\":%u}\n",landing_wait_transitions,fp->motion_id,fp->coll_data.floor.index,fp->cur_pos.x,fp->cur_pos.y,fp->cur_pos.z,fp->x8A4_animBlendFrames,*HSD_RandSeedPtr);
        return;
    }
    if (native_integrated_course && F->fighter_spawn_grounded && !F->initial_Wait) {
        if (!fp || fp->kind != F->kind || F->fighter_spawn_thrown_setups != 1 ||
            F->fighter_spawn_collision_point_setups != 1 ||
            fp->ground_or_air != GA_Ground || fp->coll_data.floor.index == -1 ||
            msid != ftCo_MS_Wait || flags != Ft_MF_None ||
            start != 0.f || speed != 1.f || blend != 0.f || other)
            native_fail("unsupported fighter source initial-action branch");
        F->initial_Wait = true;
    }
    if(native_integrated_course && initial_action_started()) {
        /* The original state machine chooses transitions; check only what
         * the host representation needs and verify the installed result. */
        if(!fp||fp->kind!=F->kind||other||(int)msid<0||
           (unsigned)msid>=ftCo_MS_Count+128u||
           (msid>=ftCo_MS_Count && !ftData_CharacterStateTables[F->kind])||!isfinite(start)||!isfinite(speed)||!isfinite(blend))
            native_fail("unsupported integrated landing action branch");
        __real_Fighter_ChangeMotionState(gobj,msid,flags,start,speed,blend,other);
        MotionState* state=msid<ftCo_MS_Count?&ftData_MotionStateList[msid]:&ftData_CharacterStateTables[F->kind][msid-ftCo_MS_Count];
        int id=fp->anim_id;
        if(fp->motion_id!=msid||(id!=-1&&fp->x590!=motion_tree(id))||
           fp->anim_cb!=state->anim_cb||fp->input_cb!=state->input_cb||
           fp->phys_cb!=state->phys_cb||fp->coll_cb!=state->coll_cb||
           fp->cam_cb!=state->cam_cb)native_fail("integrated landing callbacks changed");
        ++landing_wait_transitions;
        printf("{\"motion_transition\":%u,\"action\":%d,\"submotion\":%d,\"floor\":%d,\"position\":[%.9g,%.9g,%.9g],\"blend\":%.9g,\"callbacks_installed\":true,\"rng_seed\":%u}\n",landing_wait_transitions,fp->motion_id,fp->anim_id,fp->coll_data.floor.index,fp->cur_pos.x,fp->cur_pos.y,fp->cur_pos.z,fp->x8A4_animBlendFrames,*HSD_RandSeedPtr);
        return;
    }
    if (!fp || fp->kind != F->kind || F->fighter_spawn_thrown_setups != 1 ||
        F->fighter_spawn_collision_point_setups != 1 ||
        fp->ground_or_air != GA_Air || fp->coll_data.floor.index != -1 ||
        msid != ftCo_MS_Fall || flags != Ft_MF_KeepFastFall ||
        start != 0.f || speed != 1.f || blend != 0.f || other)
        native_fail("unsupported fighter source initial-action branch");
    if (F->fighter_initial_Fall_requests)
        native_fail("fighter initial Fall requested more than once");
    ++F->fighter_initial_Fall_requests;
    __real_Fighter_ChangeMotionState(gobj, msid, flags, start, speed, blend, other);
    MotionState* state = &ftData_MotionStateList[ftCo_MS_Fall];
    if (F->initial_Fall_load_count != 1 || F->initial_Fall_command_count != 1 ||
        fp->x590 != &F->initial_Fall_tree || fp->cur_anim_frame != 0.f ||
        fp->anim_cb != state->anim_cb || fp->input_cb != state->input_cb ||
        fp->phys_cb != state->phys_cb || fp->coll_cb != state->coll_cb ||
        fp->cam_cb != state->cam_cb || !fp->anim_cb || !fp->input_cb ||
        !fp->phys_cb || !fp->coll_cb || !fp->cam_cb ||
        fp->x3E4_fighterCmdScript.x8.u ||
        /* A zero blend argument selects the row's blend frames (Peach's: 10). */
        fp->x8A4_animBlendFrames != fp->x28[ftCo_SM_Fall][0])
        native_fail("fighter original Fall transition completion changed");
    ++F->initial_Fall_transition_count;
}

void native_scene_original_ftCo_8009E7B4(Fighter*, u8 (*)[2]);

void __wrap_ftCo_8009E7B4(Fighter* fp, u8 (*blend)[2])
{
    if(native_integrated_course&&initial_action_started()){
        int id=fp->anim_id;require_motion_row(id);
        u32 word=(u32)fp->x594.x594_s32;
        bool stale_host=fp==host_flags_fighter&&fp->x594.x594_s32==host_flags_word&&
                        word!=(u32)F->fighter_motion_rows[id].x10_animCurrFlags;
        if(fp->ft_data!=&F->fighter_data||(!stale_host&&word!=(u32)F->fighter_motion_rows[id].x10_animCurrFlags)||
           blend!=&fp->x28[id])
            native_fail("unsupported integrated motion flags/dynamics");
        if(!stale_host)set_host_motion_flags(fp,word);
        native_scene_original_ftCo_8009E7B4(fp,blend);return;
    }
    /* The source row holds GameCube-numbered flags: the loop bit and kind,
     * plus the bone-dynamics bits b3/b4 where a fighter sets them. Convert them
     * to the host compiler's Fighter bitfields. */
    u32 fall_flags = (u32) F->fighter_motion_rows[ftCo_SM_Fall].x10_animCurrFlags;
    if (!fp || fp->kind != F->kind || fp->ft_data != &F->fighter_data ||
        F->fighter_initial_Fall_requests != 1 || F->fighter_initial_Fall_dynamics ||
        fp->anim_id != ftCo_SM_Fall || fp->motion_id != ftCo_MS_Fall ||
        (u32) fp->x594.x594_s32 != fall_flags ||
        (fall_flags & ~0x18000000u) != (0x40000000u|F->kind) ||
        blend != &fp->x28[ftCo_SM_Fall] || fp->x2227_b6)
        native_fail("unsupported fighter initial Fall flags or dynamics branch");
    set_host_motion_flags(fp, fall_flags);
    s32 host_flags = fp->x594.x594_s32;
    native_scene_original_ftCo_8009E7B4(fp, blend);
    if (fp->x594.x594_s32 != host_flags)
        native_fail("fighter typed Fall motion flags changed");
    ++F->fighter_initial_Fall_dynamics;
}

void native_scene_original_ftData_80085CD8(Fighter*, Fighter*, int);

void __wrap_ftData_80085CD8(Fighter* fp, Fighter* source, int anim_id)
{
    if(native_integrated_course&&initial_action_started()){
        require_motion_row(anim_id);
        Fighter_WaitAnimData* row=&F->fighter_motion_rows[anim_id];
        /* The Wait idle selector loads a row before recording it in anim_id. */
        if(fp!=source||fp->ft_data!=&F->fighter_data||
           row->x14!=(uintptr_t)(F->motion_archive_body+row->x4)||
           row->x4<0||row->x8<64||(uint32_t)row->x4>F->motion_archive_size-row->x8)
            native_fail("invalid integrated motion archive state");
        native_scene_original_ftData_80085CD8(fp,source,anim_id);
        if(fp->x590!=motion_tree(anim_id)||fp->x5A4!=row->x14||
           memcmp(fp->x59C,F->motion_archive_body+row->x4,row->x8))native_fail("integrated motion copy/cache changed");
        return;
    }
    Fighter_WaitAnimData* row = &F->fighter_motion_rows[ftCo_SM_Fall];
    if (!fp || fp != source || fp->ft_data != &F->fighter_data ||
        F->fighter_initial_Fall_dynamics != 1 || anim_id != ftCo_SM_Fall ||
        fp->anim_id != anim_id || fp->motion_id != ftCo_MS_Fall ||
        !row->x14 || row->x8 <= 32 ||
        row->x14 != (uintptr_t) (F->motion_archive_body + row->x4) ||
        row->x4 > F->motion_archive_size ||
        row->x8 > F->motion_archive_size - row->x4 ||
        fp->anim_cb || fp->input_cb || fp->phys_cb || fp->coll_cb || fp->cam_cb)
        native_fail("fighter initial Fall archive boundary state changed");
    if (F->initial_Fall_load_count || fp->x5A4 == row->x14)
        native_fail("unsupported fighter initial Fall cache branch");
    native_scene_original_ftData_80085CD8(fp, source, anim_id);
    if (F->initial_Fall_parse_count != 1 || fp->x590 != &F->initial_Fall_tree ||
        fp->x5A4 != row->x14 ||
        memcmp(fp->x59C, F->motion_archive_body + row->x4, row->x8))
        native_fail("fighter original Fall copy and cache state changed");
    ++F->initial_Fall_load_count;
}

void __real_ftAction_80073240(Fighter_GObj*);

void __wrap_ftAction_80073240(Fighter_GObj* gobj)
{
    Fighter* fp = gobj ? GET_FIGHTER(gobj) : NULL;
    if(native_integrated_course&&(F->initial_Fall_command_count||F->initial_Wait)&&(fp->anim_id!=20||native_integrated_course)){
        if(fp->anim_id!=-1)require_motion_row(fp->anim_id);
        __real_ftAction_80073240(gobj);return;
    }
    if(native_integrated_course && F->initial_Fall_command_count) {
        if(!fp || F->initial_Fall_load_count!=1 || fp->motion_id!=ftCo_MS_Fall ||
           fp->anim_id!=ftCo_SM_Fall || fp->x3E4_fighterCmdScript.x8.u ||
           fp->x3E4_fighterCmdScript.loop_count)
            native_fail("unsupported scene action command after initial Fall");
        __real_ftAction_80073240(gobj);
        return;
    }
    if (!fp || F->initial_Fall_load_count != 1 || F->initial_Fall_command_count ||
        fp->motion_id != ftCo_MS_Fall || fp->anim_id != ftCo_SM_Fall ||
        fp->x3E4_fighterCmdScript.x8.u != F->initial_Fall_command ||
        F->initial_Fall_command->Command_00.code != 0 ||
        fp->x3E4_fighterCmdScript.timer || fp->x3E4_fighterCmdScript.loop_count)
        native_fail("fighter typed initial Fall command state changed");
    __real_ftAction_80073240(gobj);
    if (fp->x3E4_fighterCmdScript.x8.u || fp->x3E4_fighterCmdScript.loop_count ||
        fp->x3E4_fighterCmdScript.timer != -1.f ||
        fp->x3E4_fighterCmdScript.frame_count != 0.f)
        native_fail("fighter original Fall END command changed");
    ++F->initial_Fall_command_count;
}

void native_scene_original_ftCo_Fall_Enter(Fighter_GObj*);

void ftCo_Fall_Enter(Fighter_GObj* gobj)
{
    Fighter* fp = gobj ? GET_FIGHTER(gobj) : NULL;
    if(native_integrated_course&&fp&&(F->initial_Fall_entry_count||F->initial_Wait)){
        /* Original Fall_Enter grounds-to-air itself (walking off a ledge). */
        if(fp->kind!=F->kind)
            native_fail("unsupported repeated fighter Fall entry state");
        native_scene_original_ftCo_Fall_Enter(gobj);
        if(fp->motion_id!=ftCo_MS_Fall||fp->mv.co.fall.smid!=ftCo_SM_Fall||fp->mv.co.fall.x4)
            native_fail("fighter repeated original Fall entry changed");
        return;
    }
    if (!fp || F->initial_Fall_entry_count)
        native_fail("unsupported repeated fighter initial Fall entry");
    native_scene_original_ftCo_Fall_Enter(gobj);
    if (F->initial_Fall_transition_count != 1 ||
        fp->mv.co.fall.smid != ftCo_SM_Fall || fp->mv.co.fall.x4 ||
        fp->ground_or_air != GA_Air || fp->self_vel.x || fp->self_vel.y)
        native_fail("fighter original Fall entry completion changed");
    ++F->initial_Fall_entry_count;
}

void native_scene_startup_finish(void)
{
    Fighter_GObj* gobj = player_slots[0].player_entity[0];
    Fighter* fp = gobj ? GET_FIGHTER(gobj) : NULL;
    struct scene_fighter* last = sub_fighter->kind ? sub_fighter : selected_fighter;
    bool initial = !fp ? false : F->initial_Wait
        ? !F->initial_Fall_entry_count && !F->initial_Fall_transition_count &&
          fp->motion_id == ftCo_MS_Wait && fp->ground_or_air == GA_Ground &&
          fp->coll_data.floor.index != -1
        : F->initial_Fall_entry_count == 1 && F->initial_Fall_transition_count == 1 &&
          fp->ground_or_air == GA_Air && fp->coll_data.floor.index == -1;
    if (!initial || F != selected_fighter || fp->kind != F->kind || !fp->input_disabled ||
        player_slots[0].player_state != 2 ||
        *HSD_RandSeedPtr != last->fighter_spawn_cpu_seed_after)
        native_fail("fighter source scene creation completion changed");
    Fighter_GObj* sub_gobj = player_slots[0].player_entity[1];
    Fighter* sub = sub_gobj ? GET_FIGHTER(sub_gobj) : NULL;
    if (!sub_fighter->kind ? sub_gobj != NULL :
        !sub || sub->kind != sub_fighter->kind || !sub->is_sub_fighter || fp->is_sub_fighter ||
        sub_fighter->sub_sleep_entries != 1 || sub->motion_id != ftCo_MS_Sleep ||
        !sub->is_sleeping || !sub->invisible || !sub->input_disabled ||
        sub->x890_cameraBox->state != CmSubjectState_Inactive || gobj->next != sub_gobj)
        native_fail("fighter source sub-fighter creation changed");
    /* Bones a dynamics chain drives (flags_b0, Peach's Fall) or that are
     * excluded (flags_b5) take no motion track. */
    FigaTree* tree = motion_tree(fp->anim_id);
    unsigned first = 0, bound = 0, unbound = 0, node = 0;
    for (unsigned i = 0; i < F->fighter_part_count; ++i) {
        HSD_JObj* joint = fp->parts[i].joint;
        /* ftAnim_8006EDD0 skips an unbound part (!flags_b1), a reserved one,
         * and an accessory part (flags_b2): ftParts_800753D4 binds OnLoad's
         * accessory joint to a reserved part (Link's equipment), and it takes
         * no motion track. */
        if (F->fighter_reserved_part[i]) {
            bool unbound = !joint && !fp->parts[i].x4_jobj2 && !fp->parts[i].x8.x0.flags_b1;
            bool attached = joint && fp->parts[i].x4_jobj2 && fp->parts[i].x8.x0.flags_b2 &&
                            !joint->aobj && !fp->parts[i].x4_jobj2->aobj;
            if (!unbound && !attached)
                native_fail("unsupported fighter Fall joint traversal branch");
            continue;
        }
        unsigned count = tree->nodes[node++];
        if (!joint || !fp->parts[i].x8.x0.flags_b1 || fp->parts[i].x8.x0.flags_b2)
            native_fail("unsupported fighter Fall joint traversal branch");
        bool skipped = fp->parts[i].x8.x0.flags_b0 || fp->parts[i].x8.x0.flags_b5;
        /* A blended entry (nonzero row blend frames, Peach's Fall) binds the
         * motion to the animation skeleton (ftAnim get_part_joint). */
        HSD_JObj* animated = fp->x8A4_animBlendFrames ? fp->parts[i].x4_jobj2 : joint;
        if (!animated)
            native_fail("unsupported fighter Fall joint traversal branch");
        if (!skipped && count) {
            HSD_AObj* aobj = animated->aobj;
            /* ftAnim loops the AObjs of a motion whose row sets the loop bit
             * (Fall's); Wait's rows do not. */
            if (!aobj || !(aobj->flags & AOBJ_LOOP) != !fp->x594.x0.x594_b1_loop ||
                aobj->end_frame != tree->frames ||
                aobj->framerate != 1.f)
                native_fail("fighter original Fall AObj state changed");
            unsigned actual = 0;
            for (HSD_FObj* fobj = aobj->fobj; fobj; fobj = fobj->next) {
                if (++actual > count)
                    native_fail("fighter Fall FObj list exceeds source count");
                unsigned matches = 0;
                for (unsigned t = first; t < first + count; ++t) {
                    FigaTrack* track = &tree->tracks[t];
                    matches += fobj->obj_type == track->obj_type &&
                               fobj->ad_head == track->ad_head &&
                               fobj->length == track->length &&
                               fobj->startframe == track->startframe &&
                               fobj->frac_value == track->frac_value &&
                               fobj->frac_slope == track->frac_slope;
                }
                if (matches != 1)
                    native_fail("fighter Fall FObj differs from typed source track");
            }
            if (actual != count)
                native_fail("fighter Fall FObj count differs from source");
            bound += actual;
        } else if (animated->aobj) {
            native_fail("fighter Fall unexpected AObj on empty source node");
        } else {
            unbound += count;
        }
        first += count;
    }
    if (!bound || bound + unbound != first)
        native_fail("fighter Fall source tracks were not all bound");
    emit_fighter_spawn_state(gobj);
}

/* HSD_Joint is a 56-byte GameCube descriptor. The metal tree supplies ID
 * aliases to the live costume joints before its DObjs are constructed. */
static void collect_metal_joints(const uint8_t* body, uint32_t size,
                                 uint32_t offset, unsigned* count)
{
    while (offset) {
        uint32_t child, next, dobj;
        if (offset > size - 56 || (offset & 3) || *count >= F->fighter_costume_joint_count)
            native_fail("fighter metal joint descriptor outside fighter archive");
        for (unsigned i = 0; i < *count; ++i)
            if (F->fighter_metal_offsets[i] == offset)
                native_fail("fighter metal joint tree cycles");
        dobj = read_be32(body + offset + 16);
        if (dobj && ((dobj & 3) || dobj > size - 16))
            native_fail("fighter metal display-reference pattern changed");
        F->fighter_metal_offsets[(*count)++] = offset;
        child = read_be32(body + offset + 8);
        next = read_be32(body + offset + 12);
        if (child)
            collect_metal_joints(body, size, child, count);
        offset = next;
    }
}

static Fighter_804D653C_t native_colour_rows[128];
void native_colour_image_init(const uint8_t*, uint32_t);
CmdUnion* native_colour_decode(const uint8_t*, uint32_t);
/* Every common colour animation is decoded generically (command_native.c);
 * an overlay applied with any row runs its original script. */
static void native_colour_prepare(const uint8_t* body,unsigned size,unsigned table)
{
    if(table>size-128*8)native_fail("unsupported common colour table");
    native_colour_image_init(body,size);
    for(unsigned i=0;i<128;++i){
        native_colour_rows[i].unk4=body[table+i*8+4];native_colour_rows[i].unk5=body[table+i*8+5];
        unsigned start=read_be32(body+table+i*8);
        if(start)native_colour_rows[i].unk=(void*)native_colour_decode(body,start);
    }
}

void native_scene_plco_prepare(const uint8_t* body, uint32_t size,
                               uint32_t public_offset,
                               const uint32_t targets[23])
{
    if (!body || !targets || size < sizeof(common_data) ||
        size < 23 * 4 || size > 0x40000 ||
        public_offset > size - 23 * 4 || targets[0] > size - sizeof(common_data))
        native_fail("invalid PlCo common pointer table bounds");
    for (unsigned i = 0; i < 23; ++i) {
        if (targets[i] >= size || targets[i] % 4 ||
            read_be32(body + public_offset + i * 4) != targets[i])
            native_fail("PlCo common pointer slot disagrees with source body");
        common_pointers[i] = (void*) (body + targets[i]);
    }
    for (unsigned i = 0; i < sizeof(common_data) / 4; ++i) {
        uint32_t word = read_be32(body + targets[0] + i * 4);
        memcpy((uint8_t*) &common_data + i * 4, &word, sizeof(word));
    }
    memcpy(common_data.sub_colors, body + targets[0] + 0x6DC,
           sizeof(common_data.sub_colors));
    memcpy(&common_data.x7D8, body + targets[0] + 0x7D8,
           sizeof(common_data.x7D8));
    common_pointers[0] = &common_data;
    if(native_integrated_course){native_colour_prepare(body,size,targets[6]);common_pointers[6]=native_colour_rows;}
    /* Both source records are pointer-free f32 scalars. Landing reads the
     * scale gravity field and cold crowd category thresholds. */
    if(targets[12]>size-sizeof(common_scale_data)||targets[21]>size-sizeof(common_crowd_data))
        native_fail("PlCo landing scalar records outside archive");
    for(unsigned i=0;i<sizeof(common_scale_data)/4;++i){
        uint32_t word=read_be32(body+targets[12]+i*4);
        memcpy((uint8_t*)&common_scale_data+i*4,&word,4);
        if(!isfinite(((float*)&common_scale_data)[i]))native_fail("invalid PlCo scale scalar");
    }
    for(unsigned i=0;i<sizeof(common_crowd_data)/4;++i){
        uint32_t word=read_be32(body+targets[21]+i*4);
        memcpy((uint8_t*)&common_crowd_data+i*4,&word,4);
    }
    common_pointers[12]=&common_scale_data;
    common_pointers[21]=&common_crowd_data;
    if(targets[1]>size-sizeof(common_item_throw))native_fail("PlCo item throw table outside archive");
    for(unsigned i=0;i<sizeof(common_item_throw)/4;++i){
        uint32_t word=read_be32(body+targets[1]+i*4);
        memcpy((uint8_t*)common_item_throw+i*4,&word,4);
        if(!isfinite(((float*)common_item_throw)[i]))native_fail("invalid PlCo item throw scalar");
    }
    common_pointers[1]=common_item_throw;
    if(targets[2]>size-sizeof(common_swing_speed))native_fail("PlCo swing speed table outside archive");
    for(unsigned i=0;i<sizeof(common_swing_speed)/4;++i){
        uint32_t word=read_be32(body+targets[2]+i*4);
        memcpy((uint8_t*)common_swing_speed+i*4,&word,4);
        if(!isfinite(((float*)common_swing_speed)[i]))native_fail("invalid PlCo swing speed scalar");
    }
    common_pointers[2]=common_swing_speed;
    if(targets[9]>size-24)native_fail("PlCo damage shake table outside archive");
    for(unsigned k=0;k<3;++k){
        uint32_t graph=read_be32(body+targets[9]+8*k),count=read_be32(body+targets[9]+8*k+4);
        if(!count||count>8||graph%4||graph>size||count*8>size-graph)
            native_fail("invalid PlCo damage shake graph");
        for(unsigned j=0;j<count*2;++j){
            uint32_t word=read_be32(body+graph+4*j);
            memcpy((float*)common_damage_shake[k]+j,&word,4);
            if(!isfinite(((float*)common_damage_shake[k])[j]))native_fail("nonfinite PlCo damage shake value");
        }
        common_damage_shake_table[2*k]=common_damage_shake[k];
        common_damage_shake_table[2*k+1]=(void*)(uintptr_t)count;
    }
    common_pointers[9]=common_damage_shake_table;
    for(unsigned k=0;k<2;++k){
        uint32_t record=targets[10+k];
        if(record>size-8)native_fail("PlCo shake table outside archive");
        uint32_t graph=read_be32(body+record),count=read_be32(body+record+4);
        if(!count||count>8||graph%4||graph>size||count*8>size-graph)
            native_fail("invalid PlCo shake graph");
        for(unsigned j=0;j<count*2;++j){
            uint32_t word=read_be32(body+graph+4*j);
            memcpy((float*)common_shake_graphs[k]+j,&word,4);
            if(!isfinite(((float*)common_shake_graphs[k])[j]))native_fail("nonfinite PlCo shake value");
        }
        common_shake_tables[k].x0=common_shake_graphs[k];
        common_shake_tables[k].x4=(int)count;
        common_pointers[10+k]=&common_shake_tables[k];
    }
    if (targets[4] > size - Ft_Kind_Max * 4 || targets[5] > size - Ft_Kind_Max * 4)
        native_fail("fighter parts pointer table outside PlCo");
    common_parts_table = targets[4];
    common_reserved_parts_table = targets[5];
    selected_fighter->kind = native_setup.fighter;
    decode_fighter_parts(body, size);
    common_pointers[4] = typed_parts_table;
    common_pointers[5] = typed_reserved_parts;
    if (!common_pointers[1] || !common_pointers[22] ||
        common_data.horizontal_stick_deadzone <= 0 ||
        common_data.x260_startShieldHealth <= 0 ||
        common_data.x7E4_scaleZ <= 0)
        native_fail("invalid typed PlCo common fighter data");
    common_size = size;
    common_archive.data = (uint8_t*) body;
    common_archive.name = "PlCo.dat";
    common_ready = true;
}

/* The selection's original player mapping (player.c): its second kind is
 * the sub-fighter Player_80031AD0 creates. */
extern struct _ftMapping { s8 internal_id, extra_internal_id, has_transformation; } ftMapping_list[];

/* The package's sub-fighter section (prepare_wait.sub_fighter_section): the
 * fighter decoders fill the sub-fighter's assets between begin and end. */
void native_scene_sub_fighter_begin(unsigned kind)
{
    if (!common_ready || F != selected_fighter || !selected_fighter->fighter_ready ||
        sub_fighter->kind || ftMapping_list[native_setup.selection].extra_internal_id != (s8) kind ||
        !ftMapping_list[native_setup.selection].has_transformation)
        native_fail("sub-fighter package disagrees with the selection's player mapping");
    sub_fighter->kind = kind;
    F = sub_fighter;
    decode_fighter_parts(common_archive.data, common_size);
}

void native_scene_sub_fighter_end(void)
{
    if (F != sub_fighter || !F->fighter_ready || !F->costume_ready || !F->motion_archive_ready)
        native_fail("incomplete sub-fighter package");
    F = selected_fighter;
}

/* Fighter_Create runs once for the selected fighter and once for a
 * sub-fighter; the scene boundaries inside it check F's assets and progress. */
Fighter_GObj* __real_Fighter_Create(struct plAllocInfo*);
Fighter_GObj* __wrap_Fighter_Create(struct plAllocInfo* info)
{
    struct scene_fighter* fighter =
        !info || F != selected_fighter ? NULL :
        !info->x6.b0 && info->internal_id == selected_fighter->kind &&
            !selected_fighter->fighter_spawn_cpu_inits ? selected_fighter :
        info->x6.b0 && info->x6.has_transformation && sub_fighter->fighter_ready &&
            info->internal_id == sub_fighter->kind &&
            (selected_fighter->initial_Fall_entry_count || selected_fighter->initial_Wait) &&
            !sub_fighter->fighter_spawn_cpu_inits ? sub_fighter : NULL;
    if (!fighter)
        native_fail("unsupported fighter creation request");
    F = fighter;
    Fighter_GObj* gobj = __real_Fighter_Create(info);
    F = selected_fighter;
    return gobj;
}

/* F's rows of PlCo's per-kind parts and reserved-parts tables. */
static void decode_fighter_parts(const uint8_t* body, uint32_t size)
{
    uint32_t fighter_part_desc = read_be32(body + common_parts_table + F->kind * 4);
    if (fighter_part_desc > size - 12)
        native_fail("fighter parts descriptor outside PlCo");
    uint32_t joint_map = read_be32(body + fighter_part_desc);
    uint32_t part_map = read_be32(body + fighter_part_desc + 4);
    uint32_t part_count = read_be32(body + fighter_part_desc + 8);
    F->fighter_part_count=part_count;
    if (!part_count || part_count>140 || joint_map > size - part_count ||
        part_map > size - 0x36)
        native_fail("fighter parts map bounds changed");
    F->fighter_parts_table.joint_to_part = (u8*) (body + joint_map);
    F->fighter_parts_table.part_to_joint = (u8*) (body + part_map);
    F->fighter_parts_table.parts_num = part_count;
    typed_parts_table[F->kind] = &F->fighter_parts_table;
    decode_reserved_parts(body, size, read_be32(body + common_reserved_parts_table + F->kind * 4));
}

/* ftParts_8007506C returns 1 << slot, so at most 32 reserved parts. */
static void decode_reserved_parts(const uint8_t* body, uint32_t size, uint32_t descriptor)
{
    memset(F->fighter_reserved_part, 0, sizeof(F->fighter_reserved_part));
    typed_reserved_parts[F->kind] = NULL;
    F->fighter_costume_joint_count = F->fighter_part_count;
    if (!descriptor)
        return;
    if (descriptor > size - 8)
        native_fail("fighter reserved parts mapping changed");
    uint32_t entries = read_be32(body + descriptor);
    uint32_t count = read_be32(body + descriptor + 4);
    if (!count || count > ARRAY_SIZE(F->fighter_reserved_entries) || count >= F->fighter_part_count ||
        entries > size - 4 * count)
        native_fail("fighter reserved parts mapping changed");
    for (unsigned i = 0; i < count; ++i) {
        memcpy(&F->fighter_reserved_entries[i], body + entries + 4 * i, 4);
        unsigned part = F->fighter_reserved_entries[i].x0;
        if (part >= F->fighter_part_count || F->fighter_reserved_part[part])
            native_fail("fighter reserved part outside its parts");
        F->fighter_reserved_part[part] = true;
    }
    F->fighter_reserved_desc.x0 = F->fighter_reserved_entries;
    F->fighter_reserved_desc.x4 = (int) count;
    typed_reserved_parts[F->kind] = &F->fighter_reserved_desc;
    F->fighter_costume_joint_count = F->fighter_part_count - count;
}

void native_scene_part_maps_check(const uint8_t* joint_to_part,
                                  uint32_t joint_count,
                                  const uint8_t* part_to_joint,
                                  uint32_t part_count)
{
    const int required[] = { FtPart_TransN, FtPart_XRotN, FtPart_YRotN,
                             FtPart_HipN, FtPart_TransN2, 0x35 };
    if (!common_ready || !joint_to_part || !part_to_joint ||
        joint_count != F->fighter_part_count || part_count != 0x36 ||
        memcmp(joint_to_part, F->fighter_parts_table.joint_to_part, F->fighter_part_count) ||
        memcmp(part_to_joint, F->fighter_parts_table.part_to_joint, 0x36))
        native_fail("fighter typed parts maps disagree with PlCo");
    for (unsigned i = 0; i < F->fighter_part_count; ++i)
        if (joint_to_part[i] != 0xff && joint_to_part[i] >= 0x36)
            native_fail("fighter joint-to-part map outside bounds");
    for (unsigned i = 0; i < 0x36; ++i)
        if (part_to_joint[i] != 0xff && part_to_joint[i] >= F->fighter_part_count)
            native_fail("fighter part-to-joint map outside costume tree");
    for (unsigned i = 0; i < sizeof(required) / sizeof(required[0]); ++i)
        if (part_to_joint[required[i]] == 0xff ||
            part_to_joint[required[i]] >= F->fighter_part_count)
            native_fail("fighter required gameplay bone is unmapped");
}

HSD_Archive* native_startup_aux_archive(const char*,void*,va_list);
HSD_Archive* lbArchive_LoadSymbols(const char* filename, void* symbols, ...)
{
    va_list args;
    const char* public_name;
    int terminator;
    if(filename && (!strcmp(filename,"TyDatai.usd") || !strcmp(filename,"PdPm.dat"))) {va_start(args,symbols);HSD_Archive* archive=native_startup_aux_archive(filename,symbols,args);va_end(args);return archive;}
    if (!common_ready || !filename || strcmp(filename, "PlCo.dat") || !symbols)
        native_fail("unsupported scene archive request");
    va_start(args, symbols);
    public_name = va_arg(args, const char*);
    terminator = va_arg(args, int); /* Fighter_LoadCommonData passes literal 0. */
    va_end(args);
    if (!public_name || strcmp(public_name, "ftLoadCommonData") || terminator)
        native_fail("unsupported PlCo public symbol request");
    *(void**) symbols = common_pointers;
    return &common_archive;
}

/* Keep the original light GObj classifier/plink/priority and proc scheduling
 * footprint. Its light callback animates an LObj only; the host callback
 * deliberately has no renderer output or gameplay/RNG writes. */
static void native_light_proc(HSD_GObj* gobj) { (void) gobj; }
void ftCo_8009F4A4(void)
{
    HSD_GObj* light = GObj_Create(12, 3, 0);
    if (!light) native_fail("light GObj allocation failed");
    HSD_GObj_SetupProc(light, native_light_proc, 1);
}
/* These two original bodies store MObj pointers and a diffuse color for
 * ftmaterial.c rendering. Neither touches fighter state, timing, or RNG. */
void ftCo_800C8064(void) {}
void ftCo_800C8F6C(void) {}

void native_script_image_init(const uint8_t*, uint32_t);
CmdUnion* native_script_decode(uint32_t);

/* Retain every relocated ftData pointer as an asset-backed address. Convert
 * the scalar blocks consumed next by ftCo_800D0FA0 into native word order.
 * Opaque records remain inaccessible until their own typed conversion. */
static unsigned shield_joint_count;
static HSD_Joint* decode_shield_joint(const uint8_t* body, uint32_t size, uint32_t offset)
{
    HSD_Joint* first = NULL;
    HSD_Joint** link = &first;
    while (offset) {
        if (shield_joint_count >= F->fighter_part_count || offset > size - 0x40 || offset % 4)
            native_fail("invalid fighter shield pose joint tree");
        HSD_Joint* joint = &F->fighter_shield_joints[shield_joint_count++];
        const uint8_t* source = body + offset;
        memset(joint, 0, sizeof(*joint));
        /* Class name, display list, envelope and RObj would change what the
         * pose means; PlPc/PlMr/PlPk/PlDr carry none. */
        if (read_be32(source) || read_be32(source + 0x10) ||
            read_be32(source + 0x38) || read_be32(source + 0x3C))
            native_fail("unsupported fighter shield pose joint references");
        joint->flags = read_be32(source + 4);
        for (unsigned word = 0; word < 9; ++word) {
            uint32_t value = read_be32(source + 0x14 + 4 * word);
            float f;
            memcpy(&f, &value, 4);
            if (!isfinite(f)) native_fail("nonfinite fighter shield pose transform");
            memcpy((uint8_t*) &joint->rotation + 4 * word, &value, 4);
        }
        uint32_t child = read_be32(source + 8);
        *link = joint;
        joint->child = child ? decode_shield_joint(body, size, child) : NULL;
        link = &joint->next;
        offset = read_be32(source + 12);
    }
    return first;
}

static void decode_fighter_shield(const uint8_t* body, uint32_t size, uint32_t record)
{
    _Static_assert(offsetof(HSD_Joint, scale) == offsetof(HSD_Joint, rotation) + 12 &&
                   offsetof(HSD_Joint, position) == offsetof(HSD_Joint, rotation) + 24,
                   "HSD_Joint transform layout changed");
    if (record > size - 8)
        native_fail("fighter shield pose record outside fighter archive");
    uint32_t root = read_be32(body + record), scalar = read_be32(body + record + 4);
    memset(&F->fighter_shield, 0, sizeof(F->fighter_shield));
    shield_joint_count = 0;
    /* Yoshi's record has no joint: his own guard states never read it. */
    F->fighter_shield.x0 = root ? decode_shield_joint(body, size, root) : NULL;
    memcpy(&F->fighter_shield.x8, &scalar, 4);
    if (!isfinite(F->fighter_shield.x8))
        native_fail("nonfinite fighter shield pose scalar");
}

/* ftData x2C: bone dynamics chains (lb_80011710 copies each chain's
 * parameters) and dynamics hit records (ftColl_8007B320); its per-motion
 * table is decoded with the motion rows (decode_fighter_dynamic_motions).
 * Archive pointers are body offsets; zero is the archive's null. */
static void decode_fighter_dynamics(const uint8_t* body, uint32_t size, uint32_t record)
{
    memset(&F->fighter_dynamics, 0, sizeof(F->fighter_dynamics));
    memset(F->fighter_dynamic_bones, 0, sizeof(F->fighter_dynamic_bones));
    if (record > size - 20)
        native_fail("fighter dynamics record outside fighter archive");
    uint32_t count = read_be32(body + record), bones = read_be32(body + record + 4);
    uint32_t hits = read_be32(body + record + 8), hit_records = read_be32(body + record + 12);
    if (count >= Ft_Dynamics_NumMax || !count != !bones ||
        (bones && bones > size - 24u * count))
        native_fail("invalid fighter dynamics chain table");
    /* ftColl_8007B320 reads x4 records; with none, x8 is unread (Peach's
     * points at data anyway). */
    if (hits > NATIVE_DYNAMICS_HIT_MAX || (hits && (!hit_records || hit_records > size - 20u * hits)))
        native_fail("invalid fighter dynamics hit table");
    for (uint32_t i = 0; i < count; ++i) {
        const uint8_t* source = body + bones + 24u * i;
        BoneDynamicsTemplate* bone = &F->fighter_dynamic_bones[i];
        uint32_t params = read_be32(source + 4), chain = read_be32(source + 8);
        bone->bone_id = (enum_t) read_be32(source);
        bone->dyn_desc.count = chain;
        if ((uint32_t) bone->bone_id >= F->fighter_part_count || !chain ||
            chain > NATIVE_DYNAMICS_CHAIN_MAX ||
            chain > F->fighter_part_count - (uint32_t) bone->bone_id ||
            !params || params > size - 0x3Cu * chain)
            native_fail("invalid fighter dynamics chain");
        for (unsigned word = 0; word < 3; ++word) {
            uint32_t value = read_be32(source + 12 + 4 * word);
            memcpy((uint8_t*) &bone->dyn_desc.pos + 4 * word, &value, 4);
        }
        for (uint32_t j = 0; j < chain; ++j)
            for (unsigned word = 0; word < 0x3C / 4; ++word) {
                uint32_t value = read_be32(body + params + 0x3Cu * j + 4 * word);
                memcpy((uint8_t*) &F->fighter_dynamic_params[i][j] + 4 * word, &value, 4);
            }
        bone->dyn_desc.params = F->fighter_dynamic_params[i];
        for (unsigned word = 0; word < 0x3Cu * chain / 4; ++word) {
            float value;
            memcpy(&value, (uint8_t*) F->fighter_dynamic_params[i] + 4 * word, 4);
            if (!isfinite(value)) native_fail("nonfinite fighter dynamics parameter");
        }
        if (!isfinite(bone->dyn_desc.pos.x) || !isfinite(bone->dyn_desc.pos.y) ||
            !isfinite(bone->dyn_desc.pos.z))
            native_fail("nonfinite fighter dynamics chain position");
    }
    for (uint32_t i = 0; i < hits; ++i) {
        AbsorbDesc* hit = &F->fighter_dynamic_hits[i];
        for (unsigned word = 0; word < 5; ++word) {
            uint32_t value = read_be32(body + hit_records + 20u * i + 4 * word);
            memcpy((uint8_t*) hit + 4 * word, &value, 4);
        }
        if ((uint32_t) hit->x0_bone_id >= F->fighter_part_count || !isfinite(hit->x4_offset.x) ||
            !isfinite(hit->x4_offset.y) || !isfinite(hit->x4_offset.z) ||
            !isfinite(hit->x10_size) || hit->x10_size <= 0.f)
            native_fail("invalid fighter dynamics hit record");
    }
    F->fighter_dynamics.x0.dynamicsNum = (int) count;
    F->fighter_dynamics.x0.ftDynamicBones = count ? F->fighter_dynamic_bones : NULL;
    F->fighter_dynamics.x4 = (int) hits;
    F->fighter_dynamics.x8 = hits ? F->fighter_dynamic_hits : NULL;
}

/* ftData x2C x10. ftCo_8009E7B4 and ftCo_8009E4A8 index it by the entered
 * motion's blend slot, and only for motions with flag b4 (guest bit 27); the
 * table stores no length, so exactly the slots those motions name are decoded.
 * Runs after the motion rows. */
static void decode_fighter_dynamic_motions(const uint8_t* body, uint32_t size,
                                           uint32_t record, uint32_t blends)
{
    memset(F->fighter_dynamic_motion_slots, 0, sizeof(F->fighter_dynamic_motion_slots));
    uint32_t table = read_be32(body + record + 16);
    F->fighter_dynamics.x10 = NULL;
    if (!table) return;
    if (!F->fighter_dynamics.x0.dynamicsNum || table & 3 || table > size - 4 ||
        blends > size - 2u * F->fighter_motion_count)
        native_fail("invalid per-motion fighter dynamics table");
    for (unsigned id = 0; id < F->fighter_motion_count; ++id) {
        if (!((u32) F->fighter_motion_rows[id].x10_animCurrFlags & 0x08000000u))
            continue;
        unsigned slot = body[blends + 2 * id + 1];
        if (table > size - 4u * (slot + 1))
            native_fail("per-motion fighter dynamics slot outside fighter archive");
        uint32_t counts = read_be32(body + table + 4 * slot);
        if (!counts || F->fighter_dynamic_motion_slots[slot]) continue;
        unsigned chains = (unsigned) F->fighter_dynamics.x0.dynamicsNum;
        if (counts & 3 || counts > size - 4 * chains)
            native_fail("per-motion fighter dynamics counts outside fighter archive");
        for (unsigned i = 0; i < chains; ++i) {
            s32 count = (s32) read_be32(body + counts + 4 * i);
            if (count < 0 || count > 0x100)
                native_fail("invalid per-motion fighter dynamics count");
            F->fighter_dynamic_motion_counts[slot][i] = count;
        }
        F->fighter_dynamic_motion_slots[slot] = F->fighter_dynamic_motion_counts[slot];
    }
    F->fighter_dynamics.x10 = F->fighter_dynamic_motion_slots;
}

/* ftData x1C: one part-animation record per Fighter::x8B0 slot, each a part
 * index list and the AnimJoint list ftAnim_ApplyPartAnim indexes. The list
 * lengths come from the archive relocations (prepare_wait.part_anim_counts). */
HSD_AnimJoint* native_generic_anim_joint(const uint8_t*, uint32_t, uint32_t);
void native_scene_part_anims_prepare(const uint32_t counts[5])
{
    _Static_assert(ARRAY_SIZE(((Fighter*) 0)->x8B0) == 5, "part-animation slot count changed");
    const uint8_t* body = F->character_body;
    uint32_t size = F->character_body_size;
    if (!body) native_fail("fighter part animations before fighter data");
    memset(F->fighter_part_anim_table, 0, sizeof(F->fighter_part_anim_table));
    uint32_t table = (uint32_t) ((const uint8_t*) F->fighter_data.x1C - body);
    bool any = false;
    for (unsigned i = 0; i < 5; ++i) any |= counts[i] != 0;
    if (!F->fighter_data.x1C) {
        if (any) native_fail("fighter part-animation counts without a table");
        return;
    }
    for (unsigned i = 0; i < 5; ++i) {
        /* Slots past the table's extent hold other archive data. */
        if (!counts[i]) continue;
        if (table > size - 4 * (i + 1))
            native_fail("fighter part-animation table outside fighter archive");
        uint32_t record = read_be32(body + table + 4 * i);
        if (counts[i] > ARRAY_SIZE(F->fighter_part_anim_lists[i]) || record > size - 12)
            native_fail("invalid fighter part-animation record");
        ftData_x1C* row = &F->fighter_part_anims[i];
        row->x0 = (u16) (body[record] << 8 | body[record + 1]);
        row->x2 = (u16) (body[record + 2] << 8 | body[record + 3]);
        uint32_t parts = read_be32(body + record + 4), anims = read_be32(body + record + 8);
        if (row->x0 >= F->fighter_part_count || !row->x2 ||
            row->x2 > ARRAY_SIZE(F->fighter_part_anim_parts[i]) ||
            parts > size - row->x2 || anims > size - 4 * counts[i])
            native_fail("invalid fighter part-animation record");
        memcpy(F->fighter_part_anim_parts[i], body + parts, row->x2);
        for (unsigned j = 0; j < row->x2; ++j)
            if (F->fighter_part_anim_parts[i][j] >= F->fighter_part_count)
                native_fail("fighter part-animation part outside skeleton");
        row->x4 = F->fighter_part_anim_parts[i];
        for (unsigned k = 0; k < counts[i]; ++k) {
            uint32_t entry = read_be32(body + anims + 4 * k);
            /* The archive's unrelocated -1 entry (prepare_wait.part_anim_counts). */
            F->fighter_part_anim_lists[i][k] = entry == UINT32_MAX ? NULL :
                native_generic_anim_joint(body, size, entry);
        }
        row->x8 = F->fighter_part_anim_lists[i];
        F->fighter_part_anim_table[i] = row;
    }
    F->fighter_data.x1C = F->fighter_part_anim_table;
}

/* Article slots whose model joint word the archive leaves unrelocated
 * (prepare_wait.unrelocated_article_models). */
static uint32_t unrelocated_article_models;
extern bool native_generic_unrelocated_model; /* article_generic.c */
void native_scene_article_models(uint32_t mask) { unrelocated_article_models = mask; }

/* A sub-fighter's Wait choice rows (the selected fighter's come from its Wait
 * package): consecutive idle motions from Wait1 and a -1 terminator. */
static WaitStruct* decode_sub_wait_choices(const uint8_t* body, uint32_t size,
                                           uint32_t relocation_mask, uint32_t table)
{
    if (!(relocation_mask & (1u << 9))) return NULL;
    unsigned total = 0;
    for (unsigned i = 0; i < ARRAY_SIZE(F->fighter_wait_choices); ++i) {
        if (table > size - (i + 1) * 8) break;
        s32 id = (s32) read_be32(body + table + i * 8), weight = (s32) read_be32(body + table + i * 8 + 4);
        F->fighter_wait_choices[i].u.i.x = id;
        F->fighter_wait_choices[i].u.i.y = weight;
        if (id == -1) {
            if (weight != -1 || i < 2 || total != 100) break;
            return F->fighter_wait_choices;
        }
        if (id != (s32) i + 2 || weight <= 0 || weight > 100) break;
        total += (unsigned) weight;
    }
    native_fail("invalid sub-fighter Wait choice table");
}

void native_scene_character_prepare(const uint8_t* body, uint32_t size,
                                    uint32_t public_offset,
                                    uint32_t relocation_mask,
                                    const uint32_t targets[24])
{
    if (!body || !targets || size<96 || size>NATIVE_FIGHTER_ARCHIVE_MAX || public_offset>size-96 ||
        (relocation_mask | (1u << 9) | (1u << 10) | (1u << 18)) != ((1u << 24) - 1u))
        native_fail("invalid fighter root bounds");
    /* Slots 9 (Wait choices), 10 (SquatWait choices) and 18 (articles) may be
     * null; each is checked against its typed counterpart below. */
    F->character_body_size=size;
    F->character_body=body;
    for (unsigned i = 0; i < 24; ++i) {
        uint32_t source = read_be32(body + public_offset + i * 4);
        void* pointer = NULL;
        if (source != targets[i] ||
            (!(relocation_mask & (1u << i)) && source != 0) ||
            ((relocation_mask & (1u << i)) && source >= size))
            native_fail("fighter pointer slot disagrees with source body");
        if (relocation_mask & (1u << i)) pointer = (void*) (body + source);
        memcpy((uint8_t*) &F->fighter_data + i * sizeof(void*), &pointer,
               sizeof(pointer));
    }
    if (targets[0] > size - sizeof(F->fighter_attrs) ||
        targets[16] > size - sizeof(F->fighter_pickup) ||
        targets[20] > size - sizeof(F->fighter_vec2))
        native_fail("PlPc typed fighter field outside archive body");
    for (unsigned i = 0; i < (sizeof(F->fighter_attrs) - 4) / 4; ++i) {
        uint32_t word = read_be32(body + targets[0] + i * 4);
        memcpy((uint8_t*) &F->fighter_attrs + i * 4, &word, 4);
    }
    memcpy((uint8_t*) &F->fighter_attrs + 0x180,
           body + targets[0] + 0x180, 4);
    for (unsigned i = 0; i < sizeof(F->fighter_pickup) / 4; ++i) {
        uint32_t word = read_be32(body + targets[16] + i * 4);
        memcpy((uint8_t*) &F->fighter_pickup + i * 4, &word, 4);
    }
    for (unsigned i = 0; i < sizeof(F->fighter_vec2) / 4; ++i) {
        uint32_t word = read_be32(body + targets[20] + i * 4);
        memcpy((uint8_t*) &F->fighter_vec2 + i * 4, &word, 4);
    }
    require_finite_words(&F->fighter_attrs, native_common_attribute_floats,
                         native_common_attribute_float_count, "nonfinite fighter common attribute");
    require_finite_words(&F->fighter_pickup, native_pickup_attribute_floats,
                         native_pickup_attribute_float_count, "nonfinite fighter pickup attribute");
    require_finite_words(&F->fighter_vec2, native_vec2_attribute_floats,
                         native_vec2_attribute_float_count, "nonfinite fighter attribute vector");
    if (!(F->fighter_attrs.model_scaling > 0.f) ||
        !(F->fighter_attrs.ground_friction > 0.f))
        native_fail("invalid typed fighter attributes");
    F->fighter_data.x0 = &F->fighter_attrs;
    /* The archive holds 8-byte PPC rows, while host WaitStruct contains a
     * pointer union. Reuse the already decoded package table after checking
     * the original bytes; never dereference relocated archive bytes as host
     * WaitStructs when the first idle variation becomes due. */
    {
        extern WaitStruct* native_wait_choice_table(void);
        extern unsigned native_wait_choice_rows(void);
        WaitStruct* choices = F->sub ? decode_sub_wait_choices(body, size, relocation_mask, targets[9])
                                     : native_wait_choice_table();
        /* A null archive table (Pikachu) must match a null typed table. */
        if (!choices != !(relocation_mask & (1u << 9)))
            native_fail("fighter Wait choices disagree with typed package");
        for (unsigned i = 0; choices; ++i) {
            if(i>=(F->sub?ARRAY_SIZE(F->fighter_wait_choices):native_wait_choice_rows()) ||
               targets[9]>size-(i+1)*8)native_fail("invalid Wait table terminator");
            if ((u32) choices[i].u.i.x != read_be32(body + targets[9] + i * 8) ||
                (u32) choices[i].u.i.y != read_be32(body + targets[9] + i * 8 + 4))
                native_fail("fighter Wait choices disagree with typed package");
            if(choices[i].u.i.x==-1)break;
        }
        F->fighter_data.x24 = choices;
    }
    /* SquatWait's choice table (ftCo_SquatWait_Anim -> ftCo_8008A7A8, Ness,
     * Kirby, Jigglypuff) has the Wait table's row shape; null repeats the
     * current motion. The weights feed an HSD_Randi(100) draw. */
    F->fighter_data.x28 = NULL;
    if (relocation_mask & (1u << 10)) {
        unsigned total = 0, rows = 0;
        for (;; ++rows) {
            if (rows >= sizeof(F->fighter_squat_choices) / sizeof(*F->fighter_squat_choices) ||
                targets[10] > size - (rows + 1) * 8)
                native_fail("invalid SquatWait choice terminator");
            s32 id = (s32) read_be32(body + targets[10] + rows * 8);
            s32 weight = (s32) read_be32(body + targets[10] + rows * 8 + 4);
            F->fighter_squat_choices[rows].u.i.x = id;
            F->fighter_squat_choices[rows].u.i.y = weight;
            if (id == -1) break;
            if (id < 0 || id >= (s32) ftData_Table_Unk0[F->kind].count ||
                weight <= 0 || weight > 100)
                native_fail("invalid SquatWait choice entry");
            total += (unsigned) weight;
        }
        if (rows < 1 || total != 100) native_fail("invalid SquatWait choice weights");
        F->fighter_data.x28 = F->fighter_squat_choices;
    }
    F->fighter_data.x40 = &F->fighter_pickup;
    F->fighter_data.x50 = &F->fighter_vec2;
    if(native_integrated_course){
        if(!(relocation_mask&(1u<<21))||targets[21]>size-sizeof(F->fighter_effect_bones))
            native_fail("fighter effect bone table outside archive");
        for(unsigned i=0;i<5;++i){
            F->fighter_effect_bones[i]=(int)read_be32(body+targets[21]+4*i);
            if(F->fighter_effect_bones[i]<0||F->fighter_effect_bones[i]>=F->fighter_part_count)
                native_fail("invalid fighter effect bone index");
        }
        F->fighter_data.x54=F->fighter_effect_bones;
    }
    if (!(relocation_mask & (1u << 17)) ||
        targets[17] > size - sizeof(F->fighter_ecb))
        native_fail("fighter ECB descriptor outside fighter archive");
    for (unsigned i = 0; i < 6; ++i) {
        uint16_t bone = read_be16(body + targets[17] + i * 2);
        if (bone >= F->fighter_part_count)
            native_fail("invalid typed fighter ECB bone index");
        memcpy((uint8_t*) &F->fighter_ecb + i * 2, &bone, 2);
    }
    for (unsigned i = 0; i < 4; ++i) {
        uint32_t word = read_be32(body + targets[17] + 12 + i * 4);
        float value;
        memcpy(&value, &word, 4);
        if (!isfinite(value) || (i == 0 ? value < 0.f : value <= 0.f))
            native_fail("invalid typed fighter ECB or ledge extent");
        memcpy((uint8_t*) &F->fighter_ecb + 12 + i * 4, &value, 4);
    }
    F->fighter_data.x44 = &F->fighter_ecb;
    if(targets[19]>size-56)native_fail("invalid fighter SFX descriptor");
    memset(&F->fighter_sfx,0,sizeof(F->fighter_sfx));
    const unsigned fields[]={4,8,12,16,20,24,36,40,44,48,52};
    int* typed[]={&F->fighter_sfx.x4,&F->fighter_sfx.x8,&F->fighter_sfx.xC,&F->fighter_sfx.x10,&F->fighter_sfx.x14,&F->fighter_sfx.x18,&F->fighter_sfx.x24,&F->fighter_sfx.x28,&F->fighter_sfx.x2C,&F->fighter_sfx.x30,&F->fighter_sfx.x34};
    for(unsigned i=0;i<11;++i)*typed[i]=(int)read_be32(body+targets[19]+fields[i]);
    FtSFXArr** choices[]={&F->fighter_sfx.smash,&F->fighter_sfx.x1C,&F->fighter_sfx.x20};
    const unsigned choice_fields[]={0,28,32};
    for(unsigned i=0;i<3;++i){
        uint32_t table=read_be32(body+targets[19]+choice_fields[i]);
        *choices[i]=NULL;
        if(!table)continue;
        if(table>size-8)native_fail("fighter SFX choice table outside fighter archive");
        uint32_t count=read_be32(body+table),ids=read_be32(body+table+4);
        if(!count||count>NATIVE_SFX_CHOICES_MAX||!ids||ids>size-4*count)
            native_fail("invalid fighter SFX choice table");
        for(uint32_t j=0;j<count;++j)F->fighter_sfx_ids[i][j]=(s32)read_be32(body+ids+4*j);
        F->fighter_sfx_arrays[i].num=(int)count;
        F->fighter_sfx_arrays[i].sfx_ids=F->fighter_sfx_ids[i];
        *choices[i]=&F->fighter_sfx_arrays[i];
    }

    F->fighter_data.x4C_sfx=&F->fighter_sfx;
    if (!(relocation_mask & (1u << 13)) ||
        !(relocation_mask & (1u << 14)) ||
        targets[13] > size - sizeof(F->fighter_thrown_hitbox) ||
        targets[14] > size - sizeof(F->fighter_collision_points))
        native_fail("fighter thrown/point descriptor outside fighter archive");
    uint32_t thrown_bone = read_be32(body + targets[13]);
    uint32_t thrown_scale = read_be32(body + targets[13] + 4);
    memcpy(&F->fighter_thrown_hitbox.x0, &thrown_bone, 4);
    memcpy(&F->fighter_thrown_hitbox.scale, &thrown_scale, 4);
    if (thrown_bone >= F->fighter_part_count || !isfinite(F->fighter_thrown_hitbox.scale) ||
        F->fighter_thrown_hitbox.scale <= 0.f)
        native_fail("invalid typed fighter thrown-hitbox bone or scale");
    for (unsigned i = 0; i < 2; ++i) {
        AbsorbDesc* point = &F->fighter_collision_points[i];
        for (unsigned word = 0; word < 5; ++word) {
            uint32_t value = read_be32(body + targets[14] + i * 20 + word * 4);
            memcpy((uint8_t*) point + word * 4, &value, 4);
        }
        if (point->x0_bone_id < 0 || point->x0_bone_id >= F->fighter_part_count ||
            !isfinite(point->x4_offset.x) || !isfinite(point->x4_offset.y) ||
            /* A zero radius is a point (Kirby's second point). */
            !isfinite(point->x4_offset.z) || !isfinite(point->x10_size) || point->x10_size < 0.f)
            native_fail("invalid typed fighter collision-point bone or extent");
    }
    F->fighter_data.x34 = &F->fighter_thrown_hitbox;
    F->fighter_data.x38 = F->fighter_collision_points;
    const NativeFighter* row = native_fighter_kind(F->kind);
    if (row->attributes_size > sizeof(F->fighter_ext_attrs) || row->attributes_size % 4 ||
        row->article_slots > ARRAY_SIZE(F->fighter_articles) || !targets[18] != !row->article_slots ||
        targets[1] > size - row->attributes_size || targets[18] > size - 4 * row->article_slots)
        native_fail("fighter extended attribute or article table outside fighter archive");
    for (unsigned i = 0; i < row->attributes_size / 4; ++i) {
        uint32_t word = read_be32(body + targets[1] + i * 4);
        memcpy(F->fighter_ext_attrs + i * 4, &word, 4);
    }
    native_restore_subwords(F->fighter_ext_attrs, body + targets[1], row->attribute_subwords,
                            row->attribute_subword_count);
    require_finite_words(F->fighter_ext_attrs, row->attribute_floats, row->attribute_float_count,
                         "nonfinite fighter special attribute");
    if (unrelocated_article_models >> row->article_slots)
        native_fail("unrelocated article model outside the article table");
    memset(F->fighter_articles, 0, sizeof(F->fighter_articles));
    for (unsigned i = 0; i < row->article_slots; ++i) {
        uint32_t article = read_be32(body + targets[18] + i * 4);
        const NativeArticle* entry = NULL;
        for (unsigned k = 0; k < row->article_count; ++k)
            if (row->articles[k].slot == i) entry = &row->articles[k];
        if (row->joint_slot_mask >> i & 1) {
            if (!article || article >= size)
                native_fail("fighter joint slot outside fighter archive");
            F->fighter_articles[i] = native_generic_joint(body, size, article);
            continue;
        }
        if (!entry) {
            if (article) native_fail("unsupported fighter article table");
            continue;
        }
        if (!article || article >= size)
            native_fail("fighter article pointer outside fighter archive");
        native_generic_unrelocated_model = (unrelocated_article_models >> i) & 1;
        F->fighter_articles[i] = entry->converter && native_integrated_course
            ? entry->converter(body, size, article) : (void*) (body + article);
        native_generic_unrelocated_model = false;
    }
    F->fighter_data.ext_attr = F->fighter_ext_attrs;
    // A fighter without articles has a null table (Donkey Kong); keep it null
    // as the original does.
    F->fighter_data.x48_items = targets[18] ? (UNK_T*) F->fighter_articles : NULL;
    for (unsigned i = 0; i < row->article_count; ++i)
        if (row->articles[i].item_kind < It_Kind_Kuriboh ||
            row->articles[i].item_kind - It_Kind_Kuriboh >= (int) ARRAY_SIZE(fighter_item_registry))
            native_fail("fighter item registry kind bounds changed");
    if (!F->sub) {
        memset(fighter_item_registry, 0, sizeof(fighter_item_registry));
        if(!native_integrated_course)it_804D6D38 = fighter_item_registry;
    }
    decode_fighter_shield(body, size, targets[8]);
    F->fighter_data.x20 = &F->fighter_shield;
    decode_fighter_dynamics(body, size, targets[11]);
    F->fighter_data.x2C = &F->fighter_dynamics;
    if (targets[12] > size - 8)
        native_fail("fighter hurtbox descriptor outside fighter archive");
    uint32_t hurt_count = read_be32(body + targets[12]);
    uint32_t hurt_records = read_be32(body + targets[12] + 4);
    if (!hurt_count || hurt_count > ARRAY_SIZE(F->fighter_hurtbox_inits) ||
        hurt_records > size - hurt_count * 40)
        native_fail("fighter hurtbox source count or bounds changed");
    for (unsigned i = 0; i < hurt_count; ++i) {
        const uint8_t* record = body + hurt_records + i * 40;
        ftHurtboxInit* init = &F->fighter_hurtbox_inits[i];
        for (unsigned j = 0; j < 10; ++j) {
            uint32_t word = read_be32(record + j * 4);
            memcpy((uint8_t*) init + j * 4, &word, 4);
        }
        /* ftParts_SetupParts installs parts by live JObj traversal index;
         * hurtbox bone IDs use that index, not PlCo semantic part IDs. */
        if ((unsigned) init->bone_idx >= F->fighter_part_count ||
            (unsigned) init->height > 2 || init->is_grabbable > 1 ||
            !isfinite(init->a_offset.x) || !isfinite(init->a_offset.y) ||
            !isfinite(init->a_offset.z) || !isfinite(init->b_offset.x) ||
            !isfinite(init->b_offset.y) || !isfinite(init->b_offset.z) ||
            !isfinite(init->scale) || init->scale <= 0.f)
            native_fail("invalid typed fighter hurtbox record");
    }
    F->fighter_hurtbox_desc.count = hurt_count;
    F->fighter_hurtbox_desc.inits = F->fighter_hurtbox_inits;
    F->fighter_data.x30 = &F->fighter_hurtbox_desc;
    uint32_t parts_desc = targets[2];
    if (parts_desc > size - 0x15 ||
        (read_be32(body + parts_desc)<1 || read_be32(body + parts_desc)>NATIVE_VIS_MODEL_MAX))
        native_fail("fighter texture part descriptor changed");
    uint32_t vis_offset = read_be32(body + parts_desc + 4);
    uint32_t texture_table = read_be32(body + parts_desc + 12);
    if (vis_offset > size - 64 || texture_table > size - 16)
        native_fail("fighter texture table outside fighter archive");
    F->fighter_parts_desc.x0.model_num = read_be32(body+parts_desc);
    for (unsigned slot = 0; slot < 4; ++slot) {
        uint32_t lookup = read_be32(body + vis_offset + slot * 4);
        if (!lookup) {
            F->fighter_vis_table[slot / 4][slot % 4] = NULL;
            continue;
        }
        if (lookup > size - F->fighter_parts_desc.x0.model_num * 8)
            native_fail("fighter visibility lookup outside fighter archive");
        unsigned alias = slot;
        for (unsigned earlier = 0; earlier < slot; ++earlier)
            if (read_be32(body + vis_offset + earlier * 4) == lookup) {
                alias = earlier;
                break;
            }
        if (alias != slot) {
            F->fighter_vis_table[slot / 4][slot % 4] =
                F->fighter_vis_table[alias / 4][alias % 4];
            continue;
        }
        for (unsigned model = 0; model < F->fighter_parts_desc.x0.model_num; ++model) {
            uint32_t record = lookup + model * 8;
            uint32_t group_count = read_be32(body + record);
            uint32_t temp = read_be32(body + record + 4);
            if (group_count > NATIVE_VIS_VARIANT_MAX || (!group_count && temp) ||
                (group_count && temp > size - 8 * group_count))
                native_fail("fighter visibility group layout changed");
            F->fighter_vis_lookup[slot][model].x0 = group_count;
            if ((int) group_count > F->fighter_vis_variants[model])
                F->fighter_vis_variants[model] = group_count;
            for (unsigned variant = 0; variant < group_count; ++variant) {
                uint32_t index_count = read_be32(body + temp + 8 * variant);
                uint32_t indices = read_be32(body + temp + 8 * variant + 4);
                unsigned capacity = slot % 4 == 2 ? NATIVE_VIS_METAL_DOBJ_MAX : NATIVE_VIS_DOBJ_MAX;
                /* An empty variant shows no DObjs (Kirby's low-poly lookup);
                 * its index list is null. */
                if (index_count > capacity || (!index_count && indices) ||
                    (index_count && indices > size - index_count))
                    native_fail("fighter visibility indices outside fighter archive");
                for (unsigned j = 0; j < index_count; ++j)
                    if (body[indices + j] >= capacity)
                        native_fail("fighter visibility DObj index outside allocation");
                F->fighter_vis_temps[slot][model][variant].x0 = index_count;
                F->fighter_vis_temps[slot][model][variant].x4 = index_count ? (u8*) body + indices : NULL;
            }
            if (group_count) {
                F->fighter_vis_lookup[slot][model].x4 = F->fighter_vis_temps[slot][model];
            } else {
                F->fighter_vis_lookup[slot][model].x4 = NULL;
            }
        }
        F->fighter_vis_table[slot / 4][slot % 4] = F->fighter_vis_lookup[slot];
    }
    F->fighter_parts_desc.x0.vis_table = F->fighter_vis_table;
    /* ftAnim_80070200 binds this many costume TObjs (Captain Falcon has
     * none); only the default costume's index row is read. */
    native_fighter_texture_count = read_be32(body + parts_desc + 8);
    if (native_fighter_texture_count > ARRAY_SIZE(F->fighter_texture_indices[0]))
        native_fail("fighter texture part count changed");
    F->fighter_parts_desc.x8.x8 = native_fighter_texture_count;
    for (unsigned i = 0; i < 1; ++i) {
        uint32_t indices = read_be32(body + texture_table + 4 * i);
        if (native_fighter_texture_count &&
            indices > size - 2 * native_fighter_texture_count)
            native_fail("fighter texture index outside fighter archive");
        for (unsigned j = 0; j < native_fighter_texture_count; ++j)
            F->fighter_texture_indices[i][j] = read_be16(body + indices + 2 * j);
        F->fighter_texture_index_table[i] = F->fighter_texture_indices[i];
    }
    F->fighter_parts_desc.x8.xC = F->fighter_texture_index_table;
    memcpy(&F->fighter_parts_desc.x10, body + parts_desc + 0x10, 5);
    F->fighter_data.x8 = &F->fighter_parts_desc;
    F->fighter_motion_count=ftData_Table_Unk0[F->kind].count;
    if (!F->fighter_motion_count || F->fighter_motion_count>512 ||
        targets[3] > size - F->fighter_motion_count * 24)
        native_fail("fighter motion table source count or bounds changed");
    for (unsigned i = 0; i < F->fighter_motion_count; ++i) {
        const uint8_t* record = body + targets[3] + i * 24;
        uint32_t symbol = read_be32(record);
        uint32_t command = read_be32(record + 12);
        Fighter_WaitAnimData* row = &F->fighter_motion_rows[i];
        if ((symbol && symbol >= size) || command >= size ||
            read_be32(record + 20) != 0)
            native_fail("fighter motion row pointer outside fighter archive");
        row->x0 = symbol ? (char*) (body + symbol) : NULL;
        row->x4 = (s32) read_be32(record + 4);
        row->x8 = (s32) read_be32(record + 8);
        row->xC = NULL;
        row->x10_animCurrFlags = (s32) read_be32(record + 16);
        row->x14 = 0;
        if (row->x8 < 0 || row->x8 > 0x8000 || row->x4 < 0)
            native_fail("invalid typed fighter figatree row");
    }
    F->fighter_data.xC = F->fighter_motion_rows;
    decode_fighter_dynamic_motions(body, size, targets[11], targets[4]);
    /* Decode every row's script up front; a null row runs no commands. The
     * command image holds one archive per process, the acting fighter's: a
     * sleeping sub-fighter enters no motion with a script. */
    if (!F->sub) native_script_image_init(body, size);
    for (unsigned i = 0; i < F->fighter_motion_count; ++i) {
        uint32_t command = read_be32(body + targets[3] + i * 24 + 12);
        if (command && !F->sub) F->fighter_motion_rows[i].xC = native_script_decode(command);
        /* Rows are validated when decoded, not when first entered. */
        (void) host_motion_flags_for((u32) F->fighter_motion_rows[i].x10_animCurrFlags, false);
    }
    F->initial_Fall_command = F->fighter_motion_rows[ftCo_SM_Fall].xC;
    if (!F->sub && (!F->initial_Fall_command || F->initial_Fall_command->Command_00.code))
        native_fail("unsupported typed fighter Fall command");
    unsigned metal_count = 0;
    collect_metal_joints(body, size, targets[23], &metal_count);
    if (metal_count != F->fighter_costume_joint_count)
        native_fail("fighter metal joint count changed");
    F->fighter_archive.data = (uint8_t*) body;
    F->fighter_archive.name = native_fighter_assets_kind(F->kind)->archive;
    if (ftData_OnLoad[F->kind] ||
        ftData_OnDeath[F->kind] ||
        ftData_OnAbsorb[F->kind] ||
        ftData_OnUserDataRemove[F->kind])
        native_fail("fighter callback table already initialized");
    ftData_OnLoad[F->kind] = native_scene_fighter_onload_boundary;
    ftData_OnDeath[F->kind] = native_scene_fighter_ondeath_callback;
    if(!targets[22]||targets[22]>size-sizeof(F->fighter_ik))native_fail("fighter IK descriptor outside archive or root changed");
    memcpy(&F->fighter_ik,body+targets[22],sizeof(F->fighter_ik));
    for(unsigned i=0;i<3;++i){unsigned offset=i==0?4:(i==1?12:24);uint32_t word=read_be32(body+targets[22]+offset);memcpy((uint8_t*)&F->fighter_ik+offset,&word,4);}
    if(F->fighter_ik.x0>=F->fighter_part_count||F->fighter_ik.x1>=F->fighter_part_count||F->fighter_ik.x8>=F->fighter_part_count||F->fighter_ik.x9>=F->fighter_part_count||F->fighter_ik.x10>=F->fighter_part_count||F->fighter_ik.x11>=F->fighter_part_count||
       !isfinite(F->fighter_ik.x4)||!isfinite(F->fighter_ik.xC)||!isfinite(F->fighter_ik.x18)||F->fighter_ik.x4<=0||F->fighter_ik.xC<=0||F->fighter_ik.x18<=0)
        native_fail("invalid fighter IK bone or length");
    F->fighter_data.x58=&F->fighter_ik;
    F->fighter_ready = true;
}

void native_scene_motion_prepare(const uint8_t* body, uint32_t size)
{
    unsigned nonzero = 0;
    if (!F->fighter_ready || !body || !size || size>8*1024*1024)
        native_fail("invalid fighter AJ motion archive size");
    for (unsigned i = 0; i < F->fighter_motion_count; ++i) {
        Fighter_WaitAnimData* row = &F->fighter_motion_rows[i];
        if (row->x8) {
            if ((uint32_t) row->x4 > size - (uint32_t) row->x8)
                native_fail("fighter figatree outside AJ archive");
            ++nonzero;
        }
    }
    if (!nonzero)
        native_fail("fighter nonzero figatree count changed");
    F->motion_archive_body = body;
    F->motion_archive_size = size;
    F->motion_archive_ready = true;
}

/* The source helper casts a 24-byte GameCube row to ftData_80085FD4_ret.
 * Those two C layouts diverge on x86-64. Return the already typed row for
 * startup motion IDs while original ftData_80085E50 runs unchanged
 * apart from this pointer-width access. */
Fighter_WaitAnimData* native_scene_motion_row(Fighter* fp, int msid)
{
    bool active_blend = (initial_action_started() || fighter_onload_lookups) &&
        native_integrated_course;
    if (active_blend) {
        require_motion_row(msid);
        if (F->startup_motion_parse_count != (fighter_onload_lookups ? 0 : 5))
            native_fail("unsupported active Fall blend lookup order");
    }
    if (!F->motion_archive_ready || !fp || fp->kind != F->kind ||
        fp->ft_data != &F->fighter_data || fp->x24 != F->fighter_motion_rows ||
        (!active_blend && (F->startup_motion_lookup_count >= 5 ||
        msid != startup_motion_ids[F->startup_motion_lookup_count])))
        native_fail("fighter startup motion row dispatch changed");
    Fighter_WaitAnimData* row = &F->fighter_motion_rows[msid];
    if (!row->x0 || !row->x8 || row->x4 < 0 ||
        (uint32_t) row->x4 > F->motion_archive_size - (uint32_t) row->x8 ||
        row->x14 != (uintptr_t) (F->motion_archive_body + row->x4) ||
        row->x14 < 0x80000000UL)
        native_fail("fighter startup motion source row changed");
    F->startup_motion_active_msid = msid;
    if (!active_blend) ++F->startup_motion_lookup_count;
    return row;
}

/* The original ftAnim blend tail reads only the row's two motion bits, and
 * other callers its size. Transport the typed pointer-width row into its
 * distinct return layout. */
struct ftData_80085FD4_ret* ftData_80085FD4(Fighter* fp, FtMotionId msid)
{
    static struct ftData_80085FD4_ret result;
    if (!native_integrated_course || !fp || fp->ft_data != &F->fighter_data)
        native_fail("unsupported original Fall blend flag lookup");
    if(msid<0||(unsigned)msid>=F->fighter_motion_count)
        native_fail("unsupported integrated motion graph ID");
    /* An empty row is an answer, not an entry: ftCo_AttackS4's angle choice asks
     * whether the fighter has the angled animation at all (x8), and Fox has none. */
    Fighter_WaitAnimData* row = &F->fighter_motion_rows[msid];
    host_motion_flags_for((u32)row->x10_animCurrFlags, row->x0 != NULL);
    result.x0 = row->x0;
    result.x4 = (void*)(intptr_t)row->x4;
    result.x8 = row->x8;
    result.xC = row->xC;
    result.x10_b0 = ((u32)row->x10_animCurrFlags >> 31) & 1;
    result.x10_b1 = ((u32)row->x10_animCurrFlags >> 30) & 1;
    result.x14 = row->x14;
    return &result;
}

Fighter_WaitAnimData* native_scene_transition_motion_row(Fighter* fp, int msid)
{
    if(native_integrated_course&&initial_action_started()){
        require_motion_row(msid);
        if(fp->ft_data!=&F->fighter_data||fp->x24!=F->fighter_motion_rows||F->startup_motion_parse_count!=5)
            native_fail("invalid integrated motion row lookup");
        F->startup_motion_active_msid=msid;return &F->fighter_motion_rows[msid];
    }
    if (!F->motion_archive_ready || !fp || fp->kind != F->kind ||
        fp->ft_data != &F->fighter_data || fp->x24 != F->fighter_motion_rows ||
        msid != ftCo_SM_Fall || F->startup_motion_parse_count != 5 ||
        F->initial_Fall_parse_count || F->fighter_initial_Fall_dynamics != 1)
        native_fail("unsupported fighter Fall transition motion lookup");
    F->startup_motion_active_msid = msid;
    return &F->fighter_motion_rows[msid];
}

static bool motion_relocation(const uint8_t* bytes, uint32_t data_size,
                              uint32_t count, uint32_t slot)
{
    for (uint32_t i = 0; i < count; ++i)
        if (read_be32(bytes + 32 + data_size + i * 4) == slot)
            return true;
    return false;
}

static void decode_initial_Fall_graph(const uint8_t* bytes, uint32_t data_size,
                                     uint32_t relocations, const uint8_t* tree)
{
    int id=F->startup_motion_active_msid,motion=id;
    s8* node_data=F->initial_Fall_nodes;
    FigaTrack* track_data=F->initial_Fall_tracks;
    int segment=motion_segment(id);
    if(segment!=ftCo_SM_Fall){
        id=segment;
        if(!F->motion_nodes[id]&&!(F->motion_nodes[id]=calloc(F->fighter_costume_joint_count+1,1)))native_fail("motion node allocation failed");
        if(!F->motion_tracks[id]&&!(F->motion_tracks[id]=calloc(512,sizeof(FigaTrack))))native_fail("motion track allocation failed");
        node_data=F->motion_nodes[id];track_data=F->motion_tracks[id];
    }
    const uint8_t* body = bytes + 32;
    uint32_t nodes = read_be32(tree + 12);
    uint32_t tracks = read_be32(tree + 16);
    unsigned total = 0;
    if (data_size < F->fighter_costume_joint_count+1 ||
        nodes > data_size - F->fighter_costume_joint_count-1)
        native_fail("invalid fighter Fall node graph bounds");
    for (unsigned i = 0; i < F->fighter_costume_joint_count; ++i) {
        if (body[nodes + i] > 127)
            native_fail("invalid fighter Fall node graph count");
        node_data[i] = body[nodes + i];
        total += body[nodes + i];
    }
    if (body[nodes + F->fighter_costume_joint_count] != 255 || total>512 ||
        data_size < total * 12 || tracks > data_size - total * 12)
        native_fail("invalid fighter Fall node graph or track total");
    node_data[F->fighter_costume_joint_count] = -1;
    for (unsigned i = 0; i < total; ++i) {
        uint32_t slot = tracks + i * 12;
        const uint8_t* entry = body + slot;
        unsigned length = (unsigned) entry[0] << 8 | entry[1];
        unsigned start = (unsigned) entry[2] << 8 | entry[3];
        unsigned channel = entry[4];
        uint32_t stream = read_be32(entry + 8);
        /* The original copies start into the s16 HSD_FObj.startframe
         * (lbanim.c), so 0x8000.. are negative starts (Donkey Kong's). */
        if (!motion_relocation(bytes, data_size, relocations, slot + 8) ||
            !length || !channel || channel > 12 || channel == 4 ||
            stream > data_size || length > data_size - stream)
            native_fail("invalid fighter Fall track descriptor");
        validate_stream(body + stream, length, entry[5], entry[6]);
        track_data[i] = (FigaTrack) {
            .length = length, .startframe = start, .obj_type = channel,
            .frac_value = entry[5], .frac_slope = entry[6],
            .ad_head = (u8*) body + stream
        };
    }
    motion_tree(id)->nodes=node_data;
    motion_tree(id)->tracks=track_data;
}

/* Decode the real copied PlPcAJ DAT header and selected public FigaTree.
 * Inline2's five duration lookups type only headers. Initial Fall additionally
 * types its complete node/track graph, retaining stream bytes in x59C. */
s32 HSD_ArchiveParse(HSD_Archive* archive, u8* bytes, size_t size)
{
    int slot = -1;
    bool is_Fall = F->startup_motion_active_msid == ftCo_SM_Fall;
    bool is_landing=native_integrated_course&&(initial_action_started()||fighter_onload_lookups);
    if(is_landing)require_motion_row(F->startup_motion_active_msid);
    if (!archive || !bytes || (!is_landing && (is_Fall ?
            (F->startup_motion_parse_count != 5 || F->initial_Fall_parse_count) :
            (F->startup_motion_parse_count >= 5 || F->startup_motion_active_msid !=
             startup_motion_ids[F->startup_motion_parse_count]))))
        native_fail("unsupported scene motion archive parse");
    for (unsigned i = 0; i < 5; ++i)
        if (startup_motion_ids[i] == F->startup_motion_active_msid)
            slot = (int) i;
    if (slot < 0 && !is_Fall && !is_landing)
        native_fail("fighter startup motion ID changed");
    Fighter_WaitAnimData* row =
        &F->fighter_motion_rows[F->startup_motion_active_msid];
    const uint8_t* source = F->motion_archive_body + row->x4;
    if (size != (size_t) row->x8 || size < 64 || size > 0x8000 ||
        memcmp(bytes, source, size) || read_be32(bytes) != size)
        native_fail("fighter copied AJ segment disagrees with source");
    uint32_t data_size = read_be32(bytes + 4);
    uint32_t relocation_count = read_be32(bytes + 8);
    uint32_t public_count = read_be32(bytes + 12);
    uint32_t extern_count = read_be32(bytes + 16);
    size_t public_slot = 32u + (size_t) data_size +
                         4u * (size_t) relocation_count;
    if (public_count != 1 || extern_count != 0 ||
        data_size < 20 || relocation_count > 4096 ||
        public_slot > size - 8 ||
        data_size > size - 32 ||
        read_be32(bytes + public_slot) > data_size - 20)
        native_fail("fighter AJ archive header changed");
    uint32_t tree_offset = read_be32(bytes + public_slot);
    uint32_t name_offset = read_be32(bytes + public_slot + 4);
    size_t string_slot = public_slot + 8u + name_offset;
    if (string_slot >= size ||
        !memchr(bytes + string_slot, 0, size - string_slot) ||
        strcmp((char*) bytes + string_slot, row->x0))
        native_fail("fighter AJ public symbol changed");
    const uint8_t* tree = bytes + 32 + tree_offset;
    bool node_reloc = false, track_reloc = false;
    for (uint32_t i = 0; i < relocation_count; ++i) {
        uint32_t offset = read_be32(bytes + 32 + data_size + i * 4);
        if (offset > data_size - 4)
            native_fail("fighter AJ relocation slot outside body");
        node_reloc |= offset == tree_offset + 12;
        track_reloc |= offset == tree_offset + 16;
    }
    uint32_t frames_bits = read_be32(tree + 8);
    float frames;
    memcpy(&frames, &frames_bits, 4);
    /* The tree type's bit 0 selects JOBJ_CLASSICAL_SCALE for the animated
     * joints (lbAnim_8001E6D8): a type-0 tree clears it on the joints it
     * animates, and only a later type-1 tree that animates the same joint
     * sets it back, so the flag carries between motions. Yoshi's aerials and
     * their landings are type 0; with a scaled joint (LandingAirHi squashes
     * joint 3) the flag decides how that scale reaches the ECB bones. */
    if (!node_reloc || !track_reloc ||
        read_be32(tree) > 1 || read_be32(tree + 4) != 0 ||
        !isfinite(frames) || frames <= 0.f || frames > 1000.f ||
        read_be32(tree + 12) >= data_size ||
        read_be32(tree + 16) >= data_size)
        native_fail("fighter AJ FigaTree header changed");
    FigaTree* typed = (is_Fall||is_landing) ? motion_tree(F->startup_motion_active_msid) : &F->startup_motion_trees[slot];
    typed->type = (int) read_be32(tree);
    typed->flags = 0;
    typed->frames = frames;
    typed->nodes = NULL;
    typed->tracks = NULL;
    if (is_Fall||is_landing) {
        decode_initial_Fall_graph(bytes, data_size, relocation_count, tree);
    }
    memset(archive, 0, sizeof(*archive));
    archive->header.file_size = size;
    archive->header.data_size = data_size;
    archive->header.nb_reloc = relocation_count;
    archive->header.nb_public = public_count;
    archive->data = bytes + 32;
    archive->name = row->x0;
    archive->top_ptr = typed;
    if (is_Fall) ++F->initial_Fall_parse_count;
    else if(!is_landing) ++F->startup_motion_parse_count;
    return 0;
}

void* native_course_archive_public(HSD_Archive*,const char*);
bool native_course_archive_owns(HSD_Archive*);
void* HSD_ArchiveGetPublicAddress(HSD_Archive* archive, const char* name)
{
    if(native_course_archive_owns(archive))return native_course_archive_public(archive,name);
    bool any_motion = native_integrated_course && (initial_action_started() || fighter_onload_lookups);
    if (!archive || !name || !archive->top_ptr || !archive->name ||
        (!F->startup_motion_parse_count && !fighter_onload_lookups) ||
        strcmp(name, archive->name) ||
        !any_motion && (F->startup_motion_active_msid == ftCo_SM_Fall ?
            (F->initial_Fall_parse_count != 1 || archive->top_ptr != &F->initial_Fall_tree) :
            F->startup_motion_active_msid !=
             startup_motion_ids[F->startup_motion_parse_count - 1]))
        native_fail("fighter AJ public address lookup changed");
    return archive->top_ptr;
}

bool lbFile_800168A0(int heap, const char* filename, void** dst, size_t* size)
{
    if (!F->motion_archive_ready || heap != 1 || !filename ||
        strcmp(filename, native_fighter_assets_kind(F->kind)->motion_archive) || !dst || !size)
        native_fail("unsupported scene motion file request");
    *dst = (void*) F->motion_archive_body;
    *size = F->motion_archive_size;
    return true;
}

/* Source ftAnim_80070200 writes this count/pointer before enumerating DObj
 * TObjs and setting their AObj rates. The typed costume has no DObjs, and
 * texture playback is output-only. */
void native_scene_texture_init(Fighter* fp, struct ftData_x8_x8* desc,
                               CostumeTObjList* tobj_list, DObjList* dobj_list)
{
    if (!fp || !desc || !tobj_list || !dobj_list ||
        desc != &F->fighter_parts_desc.x8 || desc->x8 != native_fighter_texture_count ||
        dobj_list->count != 0 || fp->costume_id != 0 ||
        desc->xC[0] != F->fighter_texture_indices[0])
        native_fail("fighter texture output boundary changed");
    tobj_list->n_costume_tobjs = desc->x8;
    tobj_list->x5D0 = desc->xC[0];
    for (unsigned i = 0; i < desc->x8; ++i)
        tobj_list->costume_tobjs[i] = NULL;
}

void native_scene_costume_prepare(const uint8_t* body, uint32_t size,
                                 uint32_t joint_root,
                                 uint32_t matanim_root,
                                 const uint32_t* offsets, HSD_Joint* joints,
                                 uint32_t count)
{
    if (!body || !offsets || !joints || size<64 || count != F->fighter_costume_joint_count ||
        offsets[0] != joint_root ||
        (matanim_root != NATIVE_COSTUME_NO_MATANIM && matanim_root > size - 12))
        native_fail("invalid fighter default costume archive roots");
    for (uint32_t i = 0; i < count; ++i) {
        uint32_t offset = offsets[i];
        HSD_Joint* joint = &joints[i];
        float values[9] = {
            joint->rotation.x, joint->rotation.y, joint->rotation.z,
            joint->scale.x, joint->scale.y, joint->scale.z,
            joint->position.x, joint->position.y, joint->position.z,
        };
        if (offset > size - 56 || joint->u.dobjdesc != NULL ||
            read_be32(body + offset) != 0 ||
            read_be32(body + offset + 4) != joint->flags)
            native_fail("fighter costume joint descriptor disagrees with archive");
        uint32_t display=read_be32(body+offset+16);
        if (display && ((display & 3) || display > size - 16))
            native_fail("fighter costume display-reference pattern changed");
        uint32_t child = joint->child ? offsets[joint->child - joints] : 0;
        uint32_t next = joint->next ? offsets[joint->next - joints] : 0;
        if (read_be32(body + offset + 8) != child ||
            read_be32(body + offset + 12) != next)
            native_fail("fighter costume joint topology disagrees with archive");
        for (unsigned k = 0; k < 9; ++k) {
            uint32_t host_bits;
            memcpy(&host_bits, &values[k], 4);
            if (read_be32(body + offset + 20 + k * 4) != host_bits)
                native_fail("fighter costume joint transform disagrees with archive");
        }
    }
    F->costume_joint = joints;
    F->costume_archive.data = (uint8_t*) body;
    F->costume_archive.name = native_fighter_assets_kind(F->kind)->costume_archive;
    F->costume_ready = true;
    /* A costume without material animations (Captain Falcon's) has no
     * matanim symbol and a NULL name in the original costume row. */
    if ((matanim_root == NATIVE_COSTUME_NO_MATANIM) !=
        !native_fighter_assets_kind(F->kind)->material_symbol)
        native_fail("fighter material animation symbol disagrees with source");
    if (matanim_root == NATIVE_COSTUME_NO_MATANIM) {
        F->costume_matanim_opaque = NULL;
        return;
    }
    if (read_be32(body + matanim_root) >= size ||
        read_be32(body + matanim_root + 4) != 0 ||
        read_be32(body + matanim_root + 8) >= size)
        native_fail("invalid fighter material animation symbol");
    if (matanim_root > size - F->fighter_costume_joint_count * 12)
        native_fail("fighter material animation tree outside costume archive");
    for (uint32_t i = 0; i < count; ++i) {
        HSD_Joint* joint = &joints[i];
        uint32_t slot = matanim_root + i * 12;
        uint32_t child = joint->child ?
            matanim_root + (joint->child - joints) * 12 : 0;
        uint32_t next = joint->next ?
            matanim_root + (joint->next - joints) * 12 : 0;
        if (read_be32(body + slot) != child ||
            read_be32(body + slot + 4) != next ||
            read_be32(body + slot + 8) >= size)
            native_fail("fighter material animation topology changed");
        F->costume_matanim_joints[i].child = joint->child ?
            &F->costume_matanim_joints[joint->child - joints] : NULL;
        F->costume_matanim_joints[i].next = joint->next ?
            &F->costume_matanim_joints[joint->next - joints] : NULL;
        u32 material=read_be32(body+slot+8);
        F->costume_matanim_joints[i].matanim = material?(HSD_MatAnim*)(body+material):NULL;
    }
    F->costume_matanim_opaque = F->costume_matanim_joints;
}

/* The typed costume descriptors deliberately omit every DObj display tree.
 * PObj default-class selection only affects display object construction. */
void ftPartsPObjSetDefaultClass(void) {}
void ftPartsPObjClearDefaultClass(void) {}

static void verify_loaded_costume_joint(HSD_JObj* runtime, HSD_Joint* source,
                                        unsigned* count)
{
    if (!runtime || !source || ++*count > F->fighter_costume_joint_count || runtime->u.dobj ||
        runtime->flags != (source->flags | JOBJ_MTX_DIRTY) ||
        runtime->rotate.x != source->rotation.x ||
        runtime->rotate.y != source->rotation.y ||
        runtime->rotate.z != source->rotation.z ||
        runtime->translate.x != source->position.x ||
        runtime->translate.y != source->position.y ||
        runtime->translate.z != source->position.z ||
        runtime->scale.x != source->scale.x ||
        runtime->scale.y != source->scale.y ||
        runtime->scale.z != source->scale.z ||
        (runtime->child != NULL) != (source->child != NULL) ||
        (runtime->next != NULL) != (source->next != NULL))
        native_fail("loaded fighter costume JObj disagrees with its archive");
    if (source->child)
        verify_loaded_costume_joint(runtime->child, source->child, count);
    if (source->next)
        verify_loaded_costume_joint(runtime->next, source->next, count);
}

/* Finds the loaded JObj for `target` by walking the loaded and source trees
 * together, recording the source ancestors from the root down. */
static HSD_JObj* find_costume_joint(HSD_JObj* runtime, HSD_Joint* source,
                                    HSD_Joint* target, HSD_Joint** path,
                                    unsigned depth, unsigned* length)
{
    for (; runtime && source; runtime = runtime->next, source = source->next) {
        if (depth >= 8)
            native_fail("fighter translated costume joint is too deep");
        path[depth] = source;
        if (source == target) {
            *length = depth + 1;
            return runtime;
        }
        HSD_JObj* found = find_costume_joint(runtime->child, source->child, target,
                                             path, depth + 1, length);
        if (found)
            return found;
    }
    return NULL;
}

static void verify_bound_part_tree(Fighter* fp, HSD_JObj* runtime,
                                   HSD_Joint* source, unsigned depth,
                                   unsigned* index)
{
    while (runtime || source) {
        /* ftParts_80074110 leaves a reserved part unbound and binds the
         * joint to the next part. */
        while (*index < F->fighter_part_count && F->fighter_reserved_part[*index]) {
            if (fp->parts[*index].joint)
                native_fail("fighter reserved part is bound to a costume joint");
            ++*index;
        }
        unsigned i = *index;
        struct FighterBone* bone;
        struct FighterBone expected_flags = { 0 };
        if (!runtime || !source || i >= F->fighter_part_count || depth >= F->fighter_part_count ||
            (runtime->flags & JOBJ_INSTANCE) ||
            runtime->id != (HSD_IDKey) source)
            native_fail("fighter bound part tree disagrees with costume source");
        bone = &fp->parts[i];
        expected_flags.x8.x0.flags_b1 = true;
        expected_flags.x8.x0.flags_b3 = i == 0 ||
            i == ftParts_GetBoneIndex(fp, FtPart_TransN) ||
            i == ftParts_GetBoneIndex(fp, FtPart_XRotN) ||
            i == ftParts_GetBoneIndex(fp, FtPart_YRotN) ||
            i == ftParts_GetBoneIndex(fp, FtPart_HipN) ||
            i == ftParts_GetBoneIndex(fp, FtPart_TransN2);
        expected_flags.x8.x0.flags_b4 =
            i == ftParts_GetBoneIndex(fp, FtPart_TransN) ||
            i == ftParts_GetBoneIndex(fp, 0x35);
        expected_flags.x8.x0.flags_b7 = !!(runtime->flags & JOBJ_LIGHTING);
        expected_flags.x8.x0.flags2_b0 = !!(runtime->flags & JOBJ_TEXGEN);
        expected_flags.x8.x0.flags2_b1 = !!(runtime->flags & JOBJ_SPECULAR);
        expected_flags.x8.x0.flags2_b2 = !!(runtime->flags & JOBJ_UNK_B18);
        expected_flags.x8.x0.flags2_b3 = !!(runtime->flags & JOBJ_UNK_B20);
        expected_flags.x8.x0.flags2_b4 = !!(runtime->flags & JOBJ_UNK_B19);
        expected_flags.xC_u.x0.xC = depth;
        if (bone->joint != runtime ||
            bone->x8.flags8 != expected_flags.x8.flags8 ||
            bone->xC_u.flagsC != expected_flags.xC_u.flagsC || runtime->u.dobj)
            native_fail("fighter bound part flags or depth changed");
        ++*index;
        if (runtime->child || source->child)
            verify_bound_part_tree(fp, runtime->child, source->child,
                                   depth + 1, index);
        runtime = runtime->next;
        source = source->next;
    }
}

void native_scene_original_ftAnim_80070308(Fighter_GObj*);

/* The source-extracted ftAnim body executes with typed material-joint
 * topology and output-only TObj enumeration omitted at a narrow boundary. */
void __wrap_ftAnim_80070308(Fighter_GObj* gobj)
{
    unsigned count = 0;
    Fighter* fp = gobj ? GET_FIGHTER(gobj) : NULL;
    HSD_JObj* jobj = fp && fp->gobj ? fp->gobj->hsd_obj : NULL;
    HSD_JObj* translated;
    Mtx view, position;
    HSD_GObj* saved_current;
    float saved_scale_z;
    if (!F->costume_ready || !jobj || !F->costume_joint ||
        fp->gobj->obj_kind != HSD_GObj_JObjKind)
        native_fail("fighter costume JObj load preconditions changed");
    verify_loaded_costume_joint(jobj, F->costume_joint, &count);
    if (count != F->fighter_costume_joint_count)
        native_fail("fighter costume JObj traversal count changed");
    if (jobj->object.parent.class_info != HSD_CLASS_INFO(&ftJObj) ||
        HSD_JOBJ_METHOD(jobj)->make_pmtx != ftParts_JObjMakePositionMtx)
        native_fail("fighter root did not acquire original ftJObj class");
    /* Costume joint 2 is a grandchild of the root (Mario's chain) or a
     * sibling of the first child (Mewtwo's leaf TransN). */
    HSD_Joint* path[8];
    unsigned path_length = 0;
    translated = find_costume_joint(jobj, F->costume_joint, &F->costume_joint[2], path, 0,
                                    &path_length);
    if (!translated || translated->id != (HSD_IDKey) &F->costume_joint[2])
        native_fail("fighter translated costume joint identity changed");
    HSD_JObjSetupMatrix(translated);
    /* Under unrotated, unscaled ancestors each world translation is the
     * child's plus the parent's (PSMTXConcat order); Peach's chain carries a
     * 1e-6 z offset. */
    for (unsigned i = 0; i < path_length; ++i)
        if (path[i]->rotation.x != 0.f || path[i]->rotation.y != 0.f ||
            path[i]->rotation.z != 0.f || path[i]->scale.x != 1.f ||
            path[i]->scale.y != 1.f || path[i]->scale.z != 1.f)
            native_fail("fighter translated costume joint ancestors changed");
    float expected[3];
    for (unsigned axis = 0; axis < 3; ++axis) {
        expected[axis] = (&path[0]->position.x)[axis];
        for (unsigned i = 1; i < path_length; ++i)
            expected[axis] = (&path[i]->position.x)[axis] + expected[axis];
    }
    if (translated->mtx[0][3] != expected[0] || translated->mtx[1][3] != expected[1] ||
        translated->mtx[2][3] != expected[2])
        native_fail("fighter translated costume joint matrix changed");
    /* Fighter_80068E64 has not run yet. Exercise the installed method under
     * the Target Test's eventual z scale of 1 without persisting that state. */
    saved_current = HSD_GObj_804D7814;
    saved_scale_z = fp->x34_scale.z;
    if (saved_scale_z != 0.f)
        native_fail("fighter pre-scale host allocation changed");
    HSD_GObj_804D7814 = fp->gobj;
    fp->x34_scale.z = 1.f;
    PSMTXIdentity(view);
    view[0][3] = 3.f;
    view[1][3] = -2.f;
    HSD_JObjSetupMatrix(jobj);
    HSD_JOBJ_METHOD(jobj)->make_pmtx(jobj, view, position);
    fp->x34_scale.z = saved_scale_z;
    HSD_GObj_804D7814 = saved_current;
    if (position[0][3] != 3.f || position[1][3] != -2.f ||
        position[2][3] != 0.f)
        native_fail("fighter ftJObj position matrix changed");
    if (!fp->x59C || !fp->x5A0 || fp->x59C == fp->x5A0 ||
        fighter_x59C_alloc_data.size != 0x8000 || fp->x58C != F->fighter_motion_count ||
        ftData_Table_Unk0[F->kind].data != F->motion_archive_body ||
        F->fighter_data.xC != F->fighter_motion_rows)
        native_fail("fighter motion allocation or archive binding changed");
    for (unsigned i = 0; i < F->fighter_motion_count; ++i) {
        Fighter_WaitAnimData* row = &F->fighter_motion_rows[i];
        uintptr_t expected = row->x8 ?
            (uintptr_t) (F->motion_archive_body + row->x4) : 0;
        if (row->x14 != expected)
            native_fail("fighter figatree pointer repair changed");
    }
    if (!fp->parts || !fp->dobj_list.data ||
        fp->parts == (void*) fp->dobj_list.data ||
        fighter_parts_alloc_data.size !=
            MAX_FT_PARTS * sizeof(struct FighterBone) ||
        fighter_dobj_list_alloc_data.size !=
            (0x1f0 / 4) * sizeof(HSD_DObj*) ||
        ftPartsTable[F->kind] != &F->fighter_parts_table)
        native_fail("fighter part allocation or table binding changed");
    count = 0;
    verify_bound_part_tree(fp, jobj, F->costume_joint, 0, &count);
    if (count != F->fighter_part_count || fp->dobj_list.count != 0)
        native_fail("fighter typed part traversal or display omission changed");
    native_scene_original_ftAnim_80070308(gobj);
    if (fp->tobj_list.n_costume_tobjs != native_fighter_texture_count ||
        fp->tobj_list.x5D0 != F->fighter_texture_indices[0])
        native_fail("fighter texture metadata state changed");
    for (unsigned i = 0; i < F->fighter_part_count; ++i)
        if (!F->fighter_reserved_part[i] && (!fp->parts[i].joint || fp->parts[i].joint->aobj))
            native_fail("fighter startup unexpectedly installed joint animation");
    return;
}

/* ft_800C85B8's first source loop registers overlay descriptor IDs against
 * the already bound gameplay JObjs. Keep those aliases. Its second loop only
 * loads overlay DObjs/MObjs and sets display flags; typed costume/metal
 * display descriptors are deliberately omitted (display-only). */
void ft_800C85B8(Fighter_GObj* gobj)
{
    Fighter* fp = gobj ? GET_FIGHTER(gobj) : NULL;
    if (!F->fighter_ready || !fp || fp->kind != F->kind ||
        fp->ft_data != &F->fighter_data || !fp->parts || !fp->x203C.data ||
        fighter_x2040_alloc_data.size != 32 * sizeof(HSD_DObj*) ||
        fp->ft_data->x5C !=
            (HSD_Joint*) (F->fighter_archive.data + F->fighter_metal_offsets[0]))
        native_fail("fighter metal overlay allocation or source changed");
    /* The metal tree walks like the costume tree; reserved parts take no
     * metal joint. */
    for (unsigned i = 0, k = 0; i < F->fighter_part_count; ++i) {
        if (ftParts_8007506C(fp->kind, i)) {
            if (!F->fighter_reserved_part[i] || fp->parts[i].joint)
                native_fail("fighter metal overlay part mapping changed");
            continue;
        }
        HSD_IDKey id =
            (HSD_IDKey) (F->fighter_archive.data + F->fighter_metal_offsets[k++]);
        if (F->fighter_reserved_part[i] || !fp->parts[i].joint)
            native_fail("fighter metal overlay part mapping changed");
        HSD_IDInsertToTable(NULL, id, fp->parts[i].joint);
        if (HSD_IDGetData(id, NULL) != fp->parts[i].joint)
            native_fail("fighter metal overlay ID registration changed");
    }
    /* Original second loop would load the one root metal DObj and set
     * flags2_b5/b6. Only metal display code (ftmetal.c, ftparts.c) reads
     * x203C; no registered fighter's gameplay code does. */
    fp->x203C.count = 0;
}

static Fighter* visibility_fighter;
static unsigned visibility_calls;

/* The original helper walks raw DObj indices solely to set render flags,
 * then clears this fighter visibility dirty bit. The typed display lists
 * have count zero, so retain the state transition and validate every typed
 * lookup/index against the allocated list capacity. Besides the parts setup
 * (ftParts_800749CC), a motion's visibility command reaches it through
 * ftParts_80074B0C (ftAction_80071D40). */
void ftParts_80074D7C(FtPartsVis* vis, int idx, DObjList* list)
{
    Fighter* fp = vis ? (Fighter*) ((char*) vis - offsetof(Fighter, x5AC)) : NULL;
    if (!fp || (visibility_fighter && fp != visibility_fighter) ||
        fp->kind != F->kind || idx < 0 || idx >= 5 ||
        list != (idx == 2 ? &fp->x203C : &fp->dobj_list) ||
        list->count != 0 || !list->data || vis->model_num != F->fighter_parts_desc.x0.model_num)
        native_fail("fighter visibility output boundary changed");
    visibility_calls |= 1u << idx;
    if (vis->xC[idx] && vis->cleared[idx]) {
        for (unsigned model = 0; model < F->fighter_parts_desc.x0.model_num; ++model) {
            FtPartsVisLookup* row = &vis->xC[idx][model];
            if (row->x0 < 0 || row->x0 > NATIVE_VIS_VARIANT_MAX || (row->x0 && !row->x4))
                native_fail("fighter visibility typed lookup changed");
            for (int group = 0; group < row->x0; ++group)
                if (row->x4[group].x0 < 0 || (row->x4[group].x0 && !row->x4[group].x4) ||
                    row->x4[group].x0 > (idx == 2 ? NATIVE_VIS_METAL_DOBJ_MAX : NATIVE_VIS_DOBJ_MAX))
                    native_fail("fighter visibility typed lookup changed");
            for (int group = 0; group < row->x0; ++group)
                for (int j = 0; j < row->x4[group].x0; ++j)
                    if (row->x4[group].x4[j] >= (idx == 2 ? NATIVE_VIS_METAL_DOBJ_MAX : NATIVE_VIS_DOBJ_MAX))
                        native_fail("fighter visibility DObj index changed");
        }
        vis->cleared[idx] = false;
    }
}

void native_scene_original_ftParts_800749CC(Fighter_GObj*);

/* Execute the original visibility initialization with its real PlPc lookup
 * topology and check all fighter bookkeeping before the next source call. */
void ftParts_800749CC(Fighter_GObj* gobj)
{
    Fighter* fp = gobj ? GET_FIGHTER(gobj) : NULL;
    if (!fp || fp->x34_scale.z != 1.f ||
        stage_info.grkind != native_setup.stage ||
        !fp->x203C.data || fp->x203C.count != 0 ||
        fp->tobj_list.n_costume_tobjs != native_fighter_texture_count)
        native_fail("fighter post-animation fighter state changed");
    for (unsigned i = 0, k = 0; i < F->fighter_part_count; ++i) {
        if (F->fighter_reserved_part[i])
            continue;
        HSD_IDKey id =
            (HSD_IDKey) (F->fighter_archive.data + F->fighter_metal_offsets[k++]);
        if (HSD_IDGetData(id, NULL) != fp->parts[i].joint)
            native_fail("fighter metal overlay ID alias lost");
    }
    visibility_fighter = fp;
    visibility_calls = 0;
    native_scene_original_ftParts_800749CC(gobj);
    visibility_fighter = NULL;
    if (visibility_calls != 0x1f || fp->x5AC.model_num != F->fighter_parts_desc.x0.model_num ||
        fp->x221D_b2)
        native_fail("fighter visibility source calls or model count changed");
    for (unsigned idx = 0; idx < 5; ++idx) {
        if (fp->x5AC.xC[idx] != (idx < 4 ?
             F->fighter_vis_table[0][idx] : NULL) ||
            /* ftParts_80074D7C clears the bit of each present lookup. */
            !!fp->x5AC.cleared[idx] != !fp->x5AC.xC[idx])
            native_fail("fighter visibility lookup or dirty bit changed");
    }
    for (unsigned i = 0; i < F->fighter_parts_desc.x0.model_num; ++i)
        if (fp->x5F4_arr[i].prev != -1 || fp->x5F4_arr[i].idx != -1)
            native_fail("fighter model visibility selections changed");
}

void native_scene_original_ftCo_8009CF84(Fighter*);

static bool dynamic_chain_joint(unsigned joint)
{
    for (int i = 0; i < F->fighter_dynamics.x0.dynamicsNum; ++i) {
        unsigned first = (unsigned) F->fighter_dynamic_bones[i].bone_id;
        if (joint >= first && joint - first < F->fighter_dynamic_bones[i].dyn_desc.count)
            return true;
    }
    return false;
}

/* Run the original setup over the decoded chains and check that it changed
 * live joint and part state only on those chains (ftCo_8009CB40 walks each
 * chain's bones by consecutive part index and first child). Setting up a
 * chain's world matrices also cleans its ancestors' and dirties its
 * descendants' matrix caches, so JOBJ_MTX_DIRTY may change anywhere. */
void ftCo_8009CF84(Fighter* fp)
{
    unsigned flags[140], part_flags8[140], part_flagsC[140];
    Vec3 translate[140], scale[140];
    Quaternion rotate[140];
    if (!F->fighter_ready || !fp || fp->ft_data != &F->fighter_data ||
        fp->ft_data->x2C != &F->fighter_dynamics ||
        (F->fighter_dynamics.x10 && F->fighter_dynamics.x10 != F->fighter_dynamic_motion_slots))
        native_fail("fighter typed dynamics source changed");
    for (unsigned i = 0; i < F->fighter_part_count; ++i) {
        HSD_JObj* joint = fp->parts[i].joint;
        if (F->fighter_reserved_part[i])
            continue;
        if (!joint)
            native_fail("fighter dynamics live part missing");
        flags[i] = joint->flags;
        part_flags8[i] = fp->parts[i].x8.flags8;
        part_flagsC[i] = fp->parts[i].xC_u.flagsC;
        translate[i] = joint->translate;
        rotate[i] = joint->rotate;
        scale[i] = joint->scale;
    }
    native_scene_original_ftCo_8009CF84(fp);
    if (fp->dynamics_num != F->fighter_dynamics.x0.dynamicsNum)
        native_fail("fighter original dynamics count changed");
    for (int i = 0; i < fp->dynamics_num; ++i)
        if (fp->dynamic_bone_sets[i].dyn_desc.count != F->fighter_dynamic_bones[i].dyn_desc.count)
            native_fail("fighter dynamics data pool exhausted");
    for (unsigned i = 0; i < F->fighter_part_count; ++i) {
        HSD_JObj* joint = fp->parts[i].joint;
        if (F->fighter_reserved_part[i] || dynamic_chain_joint(i))
            continue;
        if ((flags[i] ^ joint->flags) & ~JOBJ_MTX_DIRTY ||
            part_flags8[i] != fp->parts[i].x8.flags8 ||
            part_flagsC[i] != fp->parts[i].xC_u.flagsC ||
            memcmp(&translate[i], &joint->translate, sizeof(Vec3)) ||
            memcmp(&rotate[i], &joint->rotate, sizeof(Quaternion)) ||
            memcmp(&scale[i], &joint->scale, sizeof(Vec3)))
            native_fail("fighter dynamics changed joint state outside its chains");
    }
}

/* ftCo_8009F578 only loads one local LObj from the static node2 light list
 * and stores x588; source x588 consumers are light drawing and teardown.
 * Keep the output-only light absent at this bounded scene boundary. */
void ftCo_8009F578(Fighter* fp)
{
    if (!fp || fp->kind != F->kind || fp->ft_data != &F->fighter_data ||
        fp->x588 != NULL)
        native_fail("fighter light output boundary changed");
    fp->x588 = NULL;
}

void native_scene_original_ftColl_8007B320(Fighter_GObj*);

/* Check the source-backed motion state, then execute original hurtbox setup. */
void ftColl_8007B320(Fighter_GObj* gobj)
{
    Fighter* fp = gobj ? GET_FIGHTER(gobj) : NULL;
    if (!fp || fp->kind != F->kind ||
        F->startup_motion_lookup_count != 5 ||
        F->startup_motion_parse_count != 5 ||
        fp->x2EC != F->startup_motion_trees[0].frames || fp->x2DC != F->startup_motion_trees[1].frames ||
        fp->x2E0 != F->startup_motion_trees[2].frames || fp->x2E4 != F->startup_motion_trees[3].frames ||
        fp->x2E8 != F->startup_motion_trees[4].frames ||
        fp->x598 != &F->startup_motion_trees[4] ||
        fp->x5A8 != F->fighter_motion_rows[0x25].x14)
        native_fail("fighter startup motion lookup state changed");
    for (unsigned i = 0; i < 5; ++i)
        if ((unsigned) F->startup_motion_trees[i].type > 1 ||
            F->startup_motion_trees[i].flags != 0 ||
            !isfinite(F->startup_motion_trees[i].frames) || F->startup_motion_trees[i].frames <= 0.f ||
            F->startup_motion_trees[i].nodes || F->startup_motion_trees[i].tracks)
            native_fail("fighter typed startup motion header changed");
    if (fp->ft_data->x30 != &F->fighter_hurtbox_desc ||
        fp->ft_data->x2C != &F->fighter_dynamics ||
        F->fighter_hurtbox_desc.count <= 0)
        native_fail("fighter hurtbox source binding changed");
    for (unsigned i = 0; i < F->fighter_hurtbox_desc.count; ++i)
        if (fp->parts[F->fighter_hurtbox_inits[i].bone_idx].joint == NULL)
            native_fail("fighter hurtbox gameplay bone is unbound");
    native_scene_original_ftColl_8007B320(gobj);
    if (fp->hurt_capsules_len != F->fighter_hurtbox_desc.count ||
        fp->x166C != (u32) F->fighter_dynamics.x4)
        native_fail("fighter original hurtbox counts changed");
    /* Dynamics colliders (Donkey Kong's tie avoids his body) bind to bones. */
    for (int i = 0; i < F->fighter_dynamics.x4; ++i)
        if (fp->x1670[i].jobj == NULL ||
            fp->x1670[i].jobj != fp->parts[F->fighter_dynamic_hits[i].x0_bone_id].joint)
            native_fail("fighter dynamics collider is unbound");
    for (unsigned i = 0; i < F->fighter_hurtbox_desc.count; ++i) {
        const ftHurtboxInit* init = &F->fighter_hurtbox_inits[i];
        const FighterHurtCapsule* hurt = &fp->hurt_capsules[i];
        if (hurt->capsule.bone_idx != init->bone_idx ||
            hurt->height != init->height ||
            hurt->is_grabbable != init->is_grabbable ||
            hurt->capsule.state != HurtCapsule_Enabled ||
            hurt->capsule.bone != fp->parts[init->bone_idx].joint ||
            memcmp(&hurt->capsule.a_offset, &init->a_offset, sizeof(Vec3)) ||
            memcmp(&hurt->capsule.b_offset, &init->b_offset, sizeof(Vec3)) ||
            hurt->capsule.scale != init->scale)
            native_fail("fighter original hurtbox copy changed");
    }
}

bool lbArchive_80017040(HSD_Archive** dst, const char* filename,
                        void* symbols, ...)
{
    va_list args;
    const char* public_name;
    int terminator;
    Vec3 expected;
    StaticPlayer* player = &player_slots[0];
    if (!filename || !symbols)
        native_fail("unsupported scene character archive request");
    if (!strcmp(filename,"ItCo.usd")) {
        bool native_item_archive(const char*,void*,const char*);
        va_start(args,symbols);public_name=va_arg(args,const char*);
        terminator=va_arg(args,int);va_end(args);
        if(dst || terminator || !native_item_archive(filename,symbols,public_name))
            native_fail("unsupported ItCo archive load request");
        return true;
    }
    if (!strcmp(filename, native_fighter_assets_kind(F->kind)->costume_archive)) {
        void* material_output;
        const char* material_name;
        UnkCostumeStruct* selected =
            &CostumeListsForeachCharacter[F->kind].costume_list[0];
        Fighter* fp = scene_fighter_of_kind();
        const char* material_symbol = native_fighter_assets_kind(F->kind)->material_symbol;
        /* ftData_80085820 requests the material animation tree only when the
         * costume row names one; otherwise the request ends after the joint
         * (its trailing argument is the row's NULL name). */
        va_start(args, symbols);
        public_name = va_arg(args, const char*);
        material_output = va_arg(args, void*);
        material_name = va_arg(args, const char*);
        terminator = material_output ? va_arg(args, int) : 0;
        va_end(args);
        if (!F->costume_ready || symbols != selected || !fp ||
            fp->kind != F->kind || fp->costume_id != 0 ||
            player->costume_id != 0 ||
            !public_name || strcmp(public_name, native_fighter_assets_kind(F->kind)->joint_symbol) ||
            (material_symbol ?
                 material_output != &selected->x4 || !material_name ||
                 strcmp(material_name, material_symbol) :
                 material_output != NULL || material_name != NULL) ||
            terminator || selected->joint || selected->x4)
            native_fail("fighter costume archive request disagrees with source");
        selected->joint = F->costume_joint;
        selected->x4 = F->costume_matanim_opaque;
        if (dst) *dst = &F->costume_archive;
        return true;
    }
    if (!F->fighter_ready || strcmp(filename, native_fighter_assets_kind(F->kind)->archive))
        native_fail("unsupported scene character archive request");
    va_start(args, symbols);
    public_name = va_arg(args, const char*);
    terminator = va_arg(args, int);
    va_end(args);
    if (!public_name || strcmp(public_name, native_fighter_assets_kind(F->kind)->symbol) || terminator ||
        !stage_info.x280[0] || player->pkind != Gm_PKind_Human ||
        player->ckind != native_setup.selection)
        native_fail("fighter character load preconditions changed");
    if(!Ground_801C2D24(0,&expected))native_fail("missing selected course spawn");
    for (unsigned i = 0; i < PL_MAX_SUB_FIGHTERS; ++i) {
        Vec3* pos = &player->player_poses.byIndex[i];
        if (pos->x != expected.x || pos->y != expected.y || pos->z != expected.z)
            native_fail("original player spawn storage disagrees with GrTPc");
    }
    *(ftData**) symbols = &F->fighter_data;
    if (dst) *dst = &F->fighter_archive;
    return true;
}

/* efAsync_LoadSync only installs the fighter's particle data bank. The original
 * body has no fighter, player, course, scheduler, timing, or RNG writes; keep
 * the source-derived index check while omitting this presentation output. */
void efAsync_LoadSync(int index)
{
    Fighter* fp = scene_fighter_of_kind();
    if (index != ftData_UnkBytePerCharacter[F->kind])
        native_fail("unsupported scene effect bank index");
    if (!fp || fp->kind != F->kind || fp->x2CC != 0 ||
        fp->x2D0 != 0 || fp->x18 != 0x155 ||
        fp->x1C_actionStateList != ftData_MotionStateList ||
        fp->x20_actionStateList != ftData_CharacterStateTables[F->kind] ||
        fp->x24 != F->fighter_data.xC || fp->x28 != F->fighter_data.x10 ||
        fp->x1C_actionStateList[14].anim_id != 2 ||
        !fp->x1C_actionStateList[14].anim_cb ||
        fp->activity_timer.trigger != 254 || fp->x594.x594_s32 != 0 ||
        fp->x21FC_flag.byte != 1 || fp->no_normal_motion)
        native_fail("fighter action tables or initialization changed");
}

/* The idle selector (ftwaitanim.c: ftCo_8008A7A8 picks an idle choice,
 * ftCo_8008A6D8 repeats a submotion) shares the original animation/blend path
 * with actions. Wait, SquatWait (its item-holding submotion too) and other
 * looping states call it. Its source assignment happens after the dynamics
 * callback, so translate the guest flag word here before the host bitfields
 * are consumed again. */
void native_scene_wait_animation_request(HSD_GObj* gobj,float start,float rate,float blend)
{
    Fighter* fp=GET_FIGHTER(gobj);
    if(fp->anim_id<0)native_fail("unsupported integrated Wait selector animation");
    require_motion_row(fp->anim_id);
    if(fp->ft_data!=&F->fighter_data||fp->x590!=motion_tree(fp->anim_id)||
       start||rate!=1.f||blend!=fp->x28[fp->anim_id][0])
        native_fail("unsupported integrated Wait selector animation");
    set_host_motion_flags(fp,(u32)fp->x594.x594_s32);
    ftAnim_8006EBE8(gobj,start,rate,blend);
}
void native_scene_wait_animation_handoff(HSD_GObj* gobj)
{
    Fighter* fp=GET_FIGHTER(gobj);
    if(fp->ft_data!=&F->fighter_data)
        native_fail("unsupported integrated Wait selector handoff");
    ftAnim_8006EBA4(gobj);
}
