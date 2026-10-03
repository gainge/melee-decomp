/* Host pointer-width boundary for the real PlCo.dat ftLoadCommonData table. */
#include "host.h"
#include "runtime_setup.h"
#include <melee/ft/kinds/ftMario/ftmario.h>
#include <melee/ft/kinds/ftMario/types.h>
#include "projectile_native.h"
#include "package.h"

#include <stdarg.h>
#include <stdio.h>
#include <stddef.h>
#include <stdint.h>
#include <math.h>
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
#include <melee/ft/kinds/ftPichu/ftpichu.h>
#include <melee/ft/kinds/ftPichu/types.h>
#include <melee/ft/kinds/ftPikachu/types.h>
#include <melee/ft/kinds/ftPikachu/forward.h>
#include <melee/ft/kinds/ftCommon/types.h>
#include <melee/ft/kinds/ftCommon/forward.h>
#include <melee/it/it_3F14.h>
#include <melee/it/types.h>
#include <melee/gr/ground.h>
#include <melee/lb/lbarchive.h>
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
_Static_assert(sizeof(ftPikachuAttributes) == 0xf8,
               "Pichu extended attribute scalar layout changed");
_Static_assert(sizeof(ftHurtboxInit) == 40,
               "PlPc hurtbox record layout changed");

static ftCommonData common_data;
static struct Fighter_804D6524_t common_scale_data;
static CrowdConfig common_crowd_data;
static void* common_pointers[23];
static FighterPartsTable pichu_parts_table;
static FighterPartsTable* typed_parts_table[Ft_Kind_Max];
static Fighter_804D6540_t* typed_reserved_parts[Ft_Kind_Max];
static HSD_Archive common_archive;
static bool common_ready;
static ftData pichu_data;
static unsigned fighter_joint_count, character_body_size;
unsigned native_scene_fighter_joint_count(void){return fighter_joint_count;}
static unsigned fighter_motion_count;
static ftMario_DatAttrs mario_ext_attrs;
static size_t special_attribute_size;
static struct ftData_x8 pichu_parts_desc;
static void* pichu_vis_table[4][4];
static FtPartsVisLookup pichu_vis_lookup[16][4];
static struct TempS pichu_vis_temps[16][4];
static u16 pichu_texture_indices[4][2];
static u16* pichu_texture_index_table[4];
static ftCo_DatAttrs pichu_attrs;
static ftPikachuAttributes pichu_ext_attrs;
static void* pichu_articles[4];
static Article* pichu_item_registry[50];
Article** native_item_character_registry(void);
static Article** active_pichu_registry(void){return native_integrated_start?native_item_character_registry():pichu_item_registry;}
Article** it_804D6D38;
HSD_GObjEvent ftKindCalcIndiviParamTable[Ft_Kind_Max] = {
    [Ft_Kind_Pichu] = ftPc_Init_LoadSpecialAttrs,
    [Ft_Kind_Mario] = ftMr_Init_LoadSpecialAttrs,
};
static ftDynamics pichu_dynamics;
static ftData_x30 pichu_hurtbox_desc;
static ftData_x44_t pichu_ecb;
static ftData_x58_t pichu_ik;
static ftData_x34 pichu_thrown_hitbox;
static AbsorbDesc pichu_collision_points[2];
_Static_assert(sizeof(ftData_x34) == 8 && sizeof(AbsorbDesc) == 20,
               "PlPc thrown/point descriptor layout changed");
_Static_assert(sizeof(ftData_x44_t) == 28 &&
               offsetof(ftData_x44_t, unkC) == 12,
               "PlPc ECB descriptor layout changed");
static ftHurtboxInit pichu_hurtbox_inits[14];
static CmSubject pichu_camera_subjects[70];
CmSubject* cm_804D6458;
CmSubject* cm_804D645C;
CmSubject* cm_804D6460;
CmSubject* cm_804D6468;
static itPickup pichu_pickup;
static Vec2 pichu_vec2;
static int pichu_effect_bones[5];
static HSD_Archive pichu_archive;
static bool pichu_ready;
static unsigned pichu_spawn_pose_reads;
static unsigned pichu_special_attr_callbacks;
static unsigned pichu_audio_stop_count;
static unsigned pichu_audio_release_count;
static unsigned pichu_spawn_floor_queries;
static unsigned pichu_spawn_camera_outputs;
static Mtx pichu_spawn_pre_transform_mtx;
static unsigned pichu_spawn_ondeath_calls;
static unsigned pichu_spawn_cpu_inits;
static unsigned pichu_spawn_empty_queue_clears;
static unsigned pichu_spawn_thrown_setups;
static unsigned pichu_spawn_collision_point_setups;
static unsigned pichu_initial_Fall_requests;
static unsigned pichu_initial_Fall_dynamics;
static uint32_t pichu_spawn_cpu_seed_before, pichu_spawn_cpu_seed_after;
static bool pichu_spawn_cpu_floor_hit;
static int pichu_spawn_cpu_floor_index;
static Vec3 pichu_spawn_cpu_floor_position;
static uint32_t pichu_metal_offsets[140];
static Fighter_WaitAnimData pichu_motion_rows[512];
static CmdUnion* failure_typed_commands[512];
static const uint8_t* motion_archive_body;
static uint32_t motion_archive_size;
static bool motion_archive_ready;
static const int startup_motion_ids[5] = { 0x23, 7, 8, 9, 0x25 };
static FigaTree startup_motion_trees[5];
static unsigned startup_motion_lookup_count;
static unsigned startup_motion_parse_count;
static FigaTree landing_wait_trees[23];
static s8 landing_wait_nodes[23][141];
static FigaTrack landing_wait_tracks[23][512];
static CmdUnion landing_command[4];
static CmdUnion jump_end_commands[2];
static CmdUnion jump_commands[10];
static CmdUnion turn_commands[2];
static FtSFX pichu_sfx;
static unsigned landing_wait_transitions;
static int supported_motion_slot(int id){if(native_integrated_target&&id==13)return 22;if(native_caps.walking&&id>=7&&id<=9)return id+12;if(id==35)return 0;if(id>=2&&id<=4)return id-1;if(native_integrated_input&&(id==15||id==16))return id-11;if(native_integrated_target&&id==10)return 6;if(native_integrated_target&&id==12)return 7;if(native_integrated_target&&id==296)return 8;if(native_integrated_target&&id==19)return 9;if(native_integrated_target&&id==69)return 10;if(native_integrated_target&&id==20)return 11;if(native_integrated_target&&id==21)return 11;if(native_integrated_target&&id==18)return 12;if(native_integrated_target&&id==70)return 13;if(native_caps.aerial_landing&&id==74)return 14;if(native_caps.upair&&id==71)return 15;if(native_caps.grounded_jolt&&id==295)return 16;if(native_caps.thunder&&id==316)return 17;if(native_caps.thunder&&id==317)return 18;native_fail("unsupported integrated motion graph ID");}
static FigaTree initial_Fall_tree;
static FigaTree* supported_motion_tree(int id){return id==20?&initial_Fall_tree:&landing_wait_trees[supported_motion_slot(id)];}
static s8 initial_Fall_nodes[141];
static FigaTrack initial_Fall_tracks[512];
static CmdUnion initial_Fall_command;
static unsigned initial_Fall_parse_count;
static unsigned initial_Fall_load_count;
static unsigned initial_Fall_command_count;
static unsigned initial_Fall_transition_count;
static unsigned initial_Fall_entry_count;
static int startup_motion_active_msid = -1;
static HSD_Joint* costume_joint;
static HSD_MatAnimJoint costume_matanim_joints[140];
static HSD_MatAnimJoint* costume_matanim_opaque;
static HSD_Archive costume_archive;
static bool costume_ready;
/* HSD_GObj_80391260 registers camera, light, JObj, fog in that order after
 * an empty GObj function list. Full HSD library initialization is pending. */
u8 HSD_GObj_JObjKind = 2;
extern HSD_JObjInfo ftJObj;
extern StaticPlayer player_slots[Gm_Player_NumMax];
extern unsigned native_scene_spawn_pose_index;

/* gmvs fn_8016E730 calls Camera_Init(70) before fighter creation. Preserve
 * only its subject-pool/free-list segment for this bounded scene path. */
void native_scene_camera_pool_prepare(unsigned count)
{
    if (count != 70 || cm_804D6458 || cm_804D645C ||
        cm_804D6460 || cm_804D6468)
        native_fail("Pichu camera subject pool count or init order changed");
    memset(pichu_camera_subjects, 0, sizeof(pichu_camera_subjects));
    cm_804D6458 = cm_804D645C = pichu_camera_subjects;
    for (unsigned i = 0; i + 1 < count; ++i)
        pichu_camera_subjects[i].prev = &pichu_camera_subjects[i + 1];
    pichu_camera_subjects[count - 1].prev = NULL;
    cm_804D6460 = cm_804D6468 = NULL;
}

CmSubject* native_scene_original_Camera_80029020(void);

CmSubject* Camera_80029020(void)
{
    if (cm_804D6458 != pichu_camera_subjects ||
        cm_804D645C != pichu_camera_subjects ||
        cm_804D6460 || cm_804D6468)
        native_fail("Pichu camera subject free list changed before allocation");
    CmSubject* subject = native_scene_original_Camera_80029020();
    if (subject != pichu_camera_subjects ||
        cm_804D6458 != &pichu_camera_subjects[1] ||
        cm_804D6460 != subject || cm_804D6468 != subject ||
        subject->next || subject->prev ||
        subject->state != CmSubjectState_Active ||
        subject->pos.x || subject->pos.y || subject->pos.z ||
        subject->bone_pos.x || subject->bone_pos.y || subject->bone_pos.z ||
        subject->state_timer || subject->force_inactive ||
        subject->ext.h.x != -1.f || subject->ext.h.y != 1.f ||
        subject->ext.v.x != 1.f || subject->ext.v.y != -1.f ||
        subject->ext.v.z != 1.f ||
        memcmp(&subject->target_ext, &subject->ext,
               sizeof(subject->ext)))
        native_fail("Pichu original camera subject allocation changed");
    return subject;
}

void native_scene_original_Player_LoadPlayerCoords(s32, Vec3*);

void Player_LoadPlayerCoords(s32 slot, Vec3* position)
{
    /* Probe fault injection, disabled in the source-backed scene run. */
    if (slot == 0 && native_scene_spawn_pose_index != UINT32_MAX)
        player_slots[0].transformed[0] = native_scene_spawn_pose_index;
    if (slot != 0 || !position || pichu_spawn_pose_reads ||
        player_slots[0].transformed[0] != 0 ||
        player_slots[0].transformed[1] != 1 ||
        player_slots[0].facing_direction != 1.f ||
        !stage_info.x280[0])
        native_fail("Pichu source player pose index or facing changed");
    Vec3 source_spawn;
    lb_8000B1CC(stage_info.x280[0], NULL, &source_spawn);
    if (memcmp(&player_slots[0].player_poses.byIndex[0], &source_spawn,
               sizeof(Vec3)) ||
        memcmp(&player_slots[0].player_poses.byIndex[1], &source_spawn,
               sizeof(Vec3)))
        native_fail("Pichu source player spawn pose changed");
    native_scene_original_Player_LoadPlayerCoords(slot, position);
    if (memcmp(position, &source_spawn, sizeof(Vec3)))
        native_fail("Pichu original player pose read changed");
    ++pichu_spawn_pose_reads;
}

void native_scene_original_ftCo_800D105C(Fighter_GObj*);
void native_scene_original_ftPc_Init_LoadSpecialAttrs(HSD_GObj*);
void native_scene_original_ftMr_Init_LoadSpecialAttrs(HSD_GObj*);
void ftMr_Init_LoadSpecialAttrs(HSD_GObj* gobj){
    Fighter* fp=GET_FIGHTER(gobj);
    if(fp->kind!=Ft_Kind_Mario||fp->ft_data!=&pichu_data||pichu_special_attr_callbacks)native_fail("invalid Mario attribute dispatch");
    ++pichu_special_attr_callbacks;native_scene_original_ftMr_Init_LoadSpecialAttrs(gobj);
}

void ftPc_Init_LoadSpecialAttrs(HSD_GObj* gobj)
{
    Fighter* fp = gobj ? GET_FIGHTER(gobj) : NULL;
    if (!fp || fp->kind != native_setup.fighter ||
        fp->ft_data != &pichu_data || pichu_special_attr_callbacks ||
        fp->dat_attrs != fp->dat_attrs_backup)
        native_fail("Pichu source special attribute dispatch changed");
    ++pichu_special_attr_callbacks;
    native_scene_original_ftPc_Init_LoadSpecialAttrs(gobj);
}

static void verify_pichu_scaled_special_attrs(void)
{
    /* Isolated callback test; it does not change the scene fighter. */
    ftPikachuAttributes result, expected = pichu_ext_attrs;
    Fighter sample = { 0 };
    HSD_GObj sample_object = { 0 };
    memset(&result, 0xa5, sizeof(result));
    sample.ft_data = &pichu_data;
    sample.dat_attrs = &result;
    sample.x34_scale.y = 2.f;
    sample_object.user_data = &sample;
    native_scene_original_ftPc_Init_LoadSpecialAttrs(&sample_object);
    expected.height_attributes.top *= 2.f;
    expected.height_attributes.bottom *= 2.f;
    expected.height_attributes.left.x *= 2.f;
    expected.height_attributes.left.y *= 2.f;
    expected.height_attributes.right.x *= 2.f;
    expected.height_attributes.right.y *= 2.f;
    if (memcmp(&result, &expected, sizeof(result)))
        native_fail("Pichu original special attribute scale changed");
}

/* The original full spawn reset completed before this attribute setup. */
void ftCo_800D105C(Fighter_GObj* gobj)
{
    Fighter* fp = gobj ? GET_FIGHTER(gobj) : NULL;
    if (!fp || fp->kind != native_setup.fighter || pichu_spawn_pose_reads != 1)
        native_fail("Pichu spawn reset did not consume its source player pose");
    Vec3 expected = player_slots[0].player_poses.byIndex[
        player_slots[0].transformed[0]];
    expected.x += fp->facing_dir * fp->x40 * fp->x34_scale.x;
    if (fp->x8_spawnNum != 1 || fp->x40 != 0.f ||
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
        native_fail("Pichu original spawn reset state changed");
    if (fp->x34_scale.y != 1.f || fp->x197C || fp->is_metal ||
        fp->x2229_b1 || fp->x2D0 || fp->x2222_b0)
        native_fail("unsupported Pichu startup attribute modifier branch");
    if (ftKindCalcIndiviParamTable[native_setup.fighter] !=
            (native_setup.fighter==Ft_Kind_Mario?ftMr_Init_LoadSpecialAttrs:ftPc_Init_LoadSpecialAttrs))
        native_fail("Pichu source individual attribute callback is missing");
    native_scene_original_ftCo_800D105C(gobj);
    if (pichu_special_attr_callbacks != 1 ||
        memcmp(&fp->co_attrs, &pichu_attrs, sizeof(pichu_attrs)) ||
        memcmp(&fp->x294_itPickup, &pichu_pickup, sizeof(pichu_pickup)) ||
        memcmp(&fp->x2C4, &pichu_vec2, sizeof(pichu_vec2)) ||
        memcmp(fp->dat_attrs, pichu_data.ext_attr, special_attribute_size))
        native_fail("Pichu original attribute setup copy changed");
    if(native_setup.fighter==Ft_Kind_Pichu)verify_pichu_scaled_special_attrs();
}

void native_scene_audio_stop_channel(int id, int volume, int pan, int track)
{
    static const int channels[] = { 0x36, 0x37, 0x1e, 0x1f, 0x2a, 0x2b,
        0x42, 0x43, 0x4e, 0x4f, 0x5a, 0x5b, 0x72, 0x73 };
    if (id != 0x83d61 || volume != 0 || pan != 0x40 ||
        pichu_audio_stop_count >= 14 ||
        track != channels[pichu_audio_stop_count])
        native_fail("unsupported Pichu startup audio output command");
    ++pichu_audio_stop_count;
}

void native_scene_audio_release_handle(int handle)
{
    if (handle != 0 || pichu_audio_release_count >= 2)
        native_fail("unsupported Pichu startup audio output handle");
    ++pichu_audio_release_count;
}

/* Scene-only guard around the original, asset-backed ECB setup body. */
void __real_ft_80081B38(Fighter_GObj*);
void __wrap_ft_80081B38(Fighter_GObj* gobj)
{
    Fighter* fp = gobj ? GET_FIGHTER(gobj) : NULL;
    if (!fp || fp->kind != native_setup.fighter ||
        pichu_special_attr_callbacks != 1 ||
        pichu_audio_stop_count != 14 || pichu_audio_release_count != 2 ||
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
        native_fail("Pichu original post-attribute reset state changed");
    if (fp->ft_data->x44 != &pichu_ecb || !fp->parts ||
        fp->x34_scale.y != 1.f)
        native_fail("Pichu typed spawn ECB source changed");
    const s16 bones[] = { pichu_ecb.unk0, pichu_ecb.unk2, pichu_ecb.unk4,
        pichu_ecb.unk6, pichu_ecb.unk8, pichu_ecb.unkA };
    for (unsigned i = 0; i < 6; ++i)
        if (bones[i] < 0 || bones[i] >= fighter_joint_count || !fp->parts[bones[i]].joint)
            native_fail("Pichu spawn ECB bone is not a live joint");
    __real_ft_80081B38(gobj);
    CollData* c = &fp->coll_data;
    if (fp->ecb_lock || c->x0_gobj != gobj ||
        memcmp(&c->cur_pos, &fp->cur_pos, sizeof(Vec3)) ||
        memcmp(&c->last_pos, &fp->cur_pos, sizeof(Vec3)) ||
        c->ecb_source.kind != ECBSource_JObj ||
        c->ecb_source.x4.x0.x108_joint != fp->parts[0].joint ||
        c->ecb_source.x124 != pichu_ecb.unkC ||
        c->ecb_source.x128 != 10.f || c->ecb_source.x12C != 10.f ||
        c->ledge_snap_x != pichu_ecb.ledge_snap_x ||
        c->ledge_snap_y != pichu_ecb.ledge_snap_y ||
        c->ledge_snap_height != pichu_ecb.ledge_snap_height ||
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
        native_fail("Pichu original spawn ECB setup changed");
    for (unsigned i = 0; i < 6; ++i)
        if (c->ecb_source.x4.x0.x10C_joint[i] != fp->parts[bones[i]].joint)
            native_fail("Pichu original spawn ECB joint binding changed");
}

bool __real_ft_80082A68(Fighter_GObj*);

bool __wrap_ft_80082A68(Fighter_GObj* gobj)
{
    Fighter* fp = gobj ? GET_FIGHTER(gobj) : NULL;
    if (!fp || fp->kind != native_setup.fighter || pichu_spawn_floor_queries ||
        fp->smash_attrs.x2135 != -1 || fp->x2229_b6 ||
        fp->coll_data.ecb_source.kind != ECBSource_JObj)
        native_fail("Pichu natural spawn floor-query branch changed");
    Vec3 position = fp->cur_pos;
    bool hit = __real_ft_80082A68(gobj);
    if (hit || fp->coll_data.floor.index != -1 ||
        fp->coll_data.env_flags ||
        memcmp(&position, &fp->cur_pos, sizeof(position)))
        native_fail("Pichu original spawn floor-query result changed");
    ++pichu_spawn_floor_queries;
    return hit;
}

/* Output-only camera subject update is omitted for GrTPc; no fighter,
 * scheduling or RNG writes, and no course gameplay consumer of the subject.
 * Retain the source-allocated pointer and its initialized active state. */
void ftCamera_80076064(Fighter* fp)
{
    if (!fp || fp->kind != native_setup.fighter || pichu_spawn_floor_queries != 1 ||
        fp->ground_or_air != GA_Air || fp->ecb_lock != 10 ||
        !(fp->coll_data.x130_flags & CollData_X130_Locked) ||
        fp->x1968_jumpsUsed != 1 || fp->gr_vel ||
        fp->x98_atk_shield_kb.z || fp->cur_pos.z || fp->x74_self_accel.y ||
        fp->x890_cameraBox != pichu_camera_subjects ||
        fp->dmg.x1930.xC.x != fp->cur_pos.x - 4.f ||
        fp->dmg.x1930.xC.y != fp->cur_pos.x + 4.f ||
        fp->dmg.x1930.xC.z != fp->cur_pos.y + fp->co_attrs.x17C ||
        memcmp(&fp->dmg.x1930.x0, &fp->dmg.x1930.xC, sizeof(Vec3)))
        native_fail("Pichu original spawn air/rectangle state changed");
    if (stage_info.grkind != native_setup.stage || pichu_spawn_camera_outputs ||
        fp->x890_cameraBox->state != CmSubjectState_Active)
        native_fail("unsupported Pichu spawn camera output branch");
    if (fp->x34_scale.z != 1.f)
        native_fail("unsupported Pichu spawn transformation branch");
    memcpy(pichu_spawn_pre_transform_mtx, fp->x44_mtx, sizeof(Mtx));
    ++pichu_spawn_camera_outputs;
}

/* Fighter_Spawn calls its same-source transformation/scale bodies directly.
 * Verify their resulting state at the following original OnDeath callback. */
static void verify_pichu_spawn_model(Fighter* fp)
{
    if (pichu_spawn_camera_outputs != 1 || fp->x34_scale.z != 1.f ||
        memcmp(pichu_spawn_pre_transform_mtx, fp->x44_mtx, sizeof(Mtx)))
        native_fail("Pichu original default transformation changed matrix");
    HSD_JObj* root = GET_JOBJ(fp->gobj);
    Vec3 scale, translation;
    HSD_JObjGetScale(root, &scale);
    HSD_JObjGetTranslation(root, &translation);
    float expected = ftCommon_GetModelScale(fp);
    if (!isfinite(expected) || expected <= 0.f ||
        scale.x != expected || scale.y != expected || scale.z != expected ||
        memcmp(&translation, &fp->cur_pos, sizeof(Vec3)))
        native_fail("Pichu original spawn model scale or position changed");
    HSD_JObjSetupMatrix(root);
    const float position[] = { fp->cur_pos.x, fp->cur_pos.y, fp->cur_pos.z };
    for (unsigned row = 0; row < 3; ++row)
        for (unsigned col = 0; col < 4; ++col) {
            float value = col == 3 ? position[row] :
                          col == row ? expected : 0.f;
            if (!isfinite(root->mtx[row][col]) ||
                fabsf(root->mtx[row][col] - value) > 0.00001f)
                native_fail("Pichu scaled spawn joint matrix changed");
        }
}

/* lbShadow_8000ED54 allocates an HSD_Shadow and configures its camera and
 * display object. Preserve its fighter-owned flags; keep rendering absent. */
void lbShadow_8000ED54(LbShadow* lbshadow, HSD_JObj* jobj)
{
    if (!lbshadow)
        native_fail("Pichu shadow state pointer is null");
    Fighter* fp = (Fighter*) ((uint8_t*) lbshadow -
                             offsetof(Fighter, x20A4));
    if (fp->kind != native_setup.fighter ||
        fp->x890_cameraBox != pichu_camera_subjects ||
        cm_804D6460 != fp->x890_cameraBox ||
        cm_804D6468 != fp->x890_cameraBox ||
        jobj != fp->parts[0].joint)
        native_fail("Pichu camera subject was not stored before shadow setup");
    lbshadow->x0_b0 = false;
    lbshadow->x0_b1 = false;
    lbshadow->x0_b3 = false;
    lbshadow->x0_b4 = false;
    lbshadow->x0_b5 = false;
    lbshadow->shadow = NULL;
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

/* ftdata.c maps kind 23 to ftPc_Init_OnLoad. Run that source body through a
 * typed PlPc attribute/article boundary and verify its gameplay writes. */
static void native_scene_pichu_onload_boundary(HSD_GObj* gobj)
{
    Fighter* fp = gobj ? GET_FIGHTER(gobj) : NULL;
    if(native_setup.fighter==Ft_Kind_Mario){
        if(!fp||fp->kind!=Ft_Kind_Mario||fp->ft_data!=&pichu_data||!fp->dat_attrs_backup)
            native_fail("invalid Mario OnLoad state");
        ftMr_Init_OnLoad(gobj);
        if(!fp->can_walljump||fp->dat_attrs!=fp->dat_attrs_backup||
           memcmp(fp->dat_attrs,pichu_data.ext_attr,special_attribute_size)||
           active_pichu_registry()[It_Kind_Mario_Fire-It_Kind_Kuriboh]!=pichu_articles[0]||
           active_pichu_registry()[mario_ext_attrs.specials.cape_kind-It_Kind_Kuriboh]!=pichu_articles[2])
            native_fail("Mario OnLoad state disagrees with source attributes/articles");
        return;
    }
    if (!fp || fp->kind != native_setup.fighter || fp->ft_data != &pichu_data ||
        fp->dynamics_num != 0 || !fp->dat_attrs_backup ||
        it_804D6D38 != active_pichu_registry() ||
        active_pichu_registry()[82 - It_Kind_Kuriboh] ||
        active_pichu_registry()[91 - It_Kind_Kuriboh] ||
        active_pichu_registry()[92 - It_Kind_Kuriboh])
        native_fail("Pichu OnLoad dispatch state changed");
    ftPc_Init_OnLoad(gobj);
    if (!fp->can_walljump || fp->dat_attrs != fp->dat_attrs_backup ||
        memcmp(fp->dat_attrs_backup, &pichu_ext_attrs,
               sizeof(pichu_ext_attrs)) ||
        active_pichu_registry()[82 - It_Kind_Kuriboh] != pichu_articles[0] ||
        active_pichu_registry()[91 - It_Kind_Kuriboh] != pichu_articles[1] ||
        active_pichu_registry()[92 - It_Kind_Kuriboh] != pichu_articles[2])
        native_fail("Pichu OnLoad capability, attrs or article registry changed");
}

static void native_scene_pichu_ondeath_callback(HSD_GObj* gobj)
{
    Fighter* fp = gobj ? GET_FIGHTER(gobj) : NULL;
    if (!fp || fp->kind != native_setup.fighter || fp->ft_data != &pichu_data)
        native_fail("Pichu OnDeath dispatch state changed");
    verify_pichu_spawn_model(fp);
    if (pichu_spawn_ondeath_calls ||
        fp->costume_id != 0 || fp->is_always_metal || fp->is_metal ||
        fp->metal_timer || fp->metal_health || fp->x2226_b3 ||
        fp->x2226_b4 || fp->x2226_b5 || fp->x2226_b7 ||
        fp->smash_attrs.x2134_vibrateFrame || fp->x2030 ||
        Player_GetMoreFlagsBit0(fp->player_idx) || fp->hurt_capsules_len != pichu_hurtbox_desc.count ||
        fp->x2219_b3 || fp->x221A_b5 || fp->x221D_b2)
        native_fail("Pichu original spawn modifier/collision resets changed");
    ColorOverlay* overlays[] = { &fp->x408, &fp->x488, &fp->x508 };
    for (unsigned i = 0; i < 3; ++i)
        if (overlays[i]->x8_ptr1 || overlays[i]->x4_pri ||
            overlays[i]->x28_colanim.ptr || overlays[i]->x7C_color_enable ||
            overlays[i]->x7C_flag2)
            native_fail("Pichu original spawn color resets changed");
    for (unsigned i = 0; i < ARRAY_SIZE(fp->x914); ++i)
        if (fp->x914[i].state != HitCapsule_Disabled)
            native_fail("Pichu original spawn hitbox reset changed");
    for (unsigned i = 0; i < fp->hurt_capsules_len; ++i)
        if (fp->hurt_capsules[i].capsule.state != HurtCapsule_Enabled ||
            fp->hurt_capsules[i].capsule.skip_update_pos)
            native_fail("Pichu original spawn hurtbox enable changed");
    if(native_setup.fighter==Ft_Kind_Mario)ftMr_Init_OnDeath(gobj);else ftPc_Init_OnDeath(gobj);
    if (fp->x5AC.model_num != pichu_parts_desc.x0.model_num || !fp->x221D_b2)
        native_fail("Pichu original OnDeath visibility state changed");
    for (unsigned i = 0; i < pichu_parts_desc.x0.model_num; ++i)
        if (fp->x5F4_arr[i].prev != (i == 0 ? 0 : -1) ||
            fp->x5F4_arr[i].idx != -1)
            native_fail("Pichu original OnDeath visibility index changed");
    ++pichu_spawn_ondeath_calls;
}

void native_scene_original_ftCo_800A101C(Fighter*, int, int, int);
void native_scene_original_efAsync_QueueClear(EF_QueuedEffect**);

void ftCo_800A101C(Fighter* fp, int kind, int level, int flags)
{
    if (!fp || fp->kind != native_setup.fighter || pichu_spawn_ondeath_calls != 1 ||
        pichu_spawn_cpu_inits || flags != 0 ||
        kind != Player_GetCpuType(fp->player_idx) ||
        level != Player_GetCpuLevel(fp->player_idx))
        native_fail("Pichu source spawn CPU setup arguments changed");
    pichu_spawn_cpu_seed_before = *HSD_RandSeedPtr;
    uint32_t expected_seed = pichu_spawn_cpu_seed_before;
    expected_seed = expected_seed * 214013u + 2531011u;
    int first_random = 10.0 * (float) (expected_seed >> 16) / (1 << 16);
    expected_seed = expected_seed * 214013u + 2531011u;
    float second_random = (float) (expected_seed >> 16) / (1 << 16);
    float vertical_jump = fp->co_attrs.jump_v_initial_velocity *
                          fp->co_attrs.air_jump_v_multiplier;
    float expected_jump_height = vertical_jump * vertical_jump /
                                 (2.0 * fp->co_attrs.gravity);
    native_scene_original_ftCo_800A101C(fp, kind, level, flags);
    pichu_spawn_cpu_seed_after = *HSD_RandSeedPtr;
    if (*HSD_RandSeedPtr != expected_seed)
        native_fail("Pichu original spawn CPU RNG progression changed");
    if (fp->cpu.kind != kind || fp->cpu.level != level || fp->cpu.x14 != 0)
        native_fail("Pichu original spawn CPU config changed");
    if (fp->cpu.x7C != first_random || fp->cpu.x80 != first_random)
        native_fail("Pichu original spawn CPU random timer changed");
    int expected_delay = (10 - level) *
        (second_random * 15.f + 15.f) + 10.f;
    if (kind == 7) expected_delay /= 2;
    if (fp->cpu.x34 != expected_delay)
        native_fail("Pichu original spawn CPU random delay changed");
    if (fp->cpu.write_pos != fp->cpu.buffer || fp->cpu.csP ||
        fp->cpu.command_duration)
        native_fail("Pichu original spawn CPU command reset changed");
    if (fp->cpu.x558 != expected_jump_height)
        native_fail("Pichu original spawn CPU jump height changed");
    ++pichu_spawn_cpu_inits;
}

bool native_scene_original_ftCo_800A0FB0(Vec3*, int*, u32*, Vec3*,
    int, int, int, float, float, float, float, float);

bool ftCo_800A0FB0(Vec3* pos, int* line, u32* flags, Vec3* normal,
    int skip_floor, int skip_joint, int only_joint, float x0, float y0,
    float x1, float y1, float threshold)
{
    if (pichu_spawn_ondeath_calls != 1 || pichu_spawn_cpu_inits ||
        !pos || !line || !flags || !normal || skip_floor != -1 ||
        skip_joint != -1 || only_joint != -1 || x0 != x1 || threshold != 0.f)
        native_fail("unsupported Pichu spawn CPU floor-ray branch");
    bool hit = native_scene_original_ftCo_800A0FB0(pos, line, flags, normal,
        skip_floor, skip_joint, only_joint, x0, y0, x1, y1, threshold);
    if (hit && (*line < 0 || *line >= 87 ||
        !isfinite(pos->x) || !isfinite(pos->y) || !isfinite(pos->z)))
        native_fail("Pichu original spawn CPU floor-ray result invalid");
    pichu_spawn_cpu_floor_hit = hit;
    pichu_spawn_cpu_floor_index = *line;
    if (hit) pichu_spawn_cpu_floor_position = *pos;
    return hit;
}

void efAsync_QueueClear(EF_QueuedEffect** head)
{
    if (native_integrated_target && pichu_spawn_empty_queue_clears == 1) {
        if (!head || *head)
            native_fail("unsupported nonempty retiring item effects queue");
        for (HSD_GObj* gobj = HSD_GObjPLinkHead[HSD_GOBJ_PLINK_ITEM];
             gobj; gobj = gobj->next) {
            Item* item = gobj->user_data;
            if (!item || head != &item->xBC0) continue;
            if (item->kind != It_Kind_Mato && item->kind != It_Kind_Mario_Fire &&
                item->kind != It_Kind_Pichu_TJolt_Ground &&
                !(native_caps.thunder &&
                  item->kind == It_Kind_Pichu_TJolt_Air))
                native_fail("unsupported retiring item effects queue owner");
            native_scene_original_efAsync_QueueClear(head);
            if (*head) native_fail("original retiring item effects queue changed");
            return;
        }
        native_fail("unsupported retiring item effects queue identity");
    }
    if (!head || *head || pichu_spawn_cpu_inits != 1 ||
        pichu_spawn_empty_queue_clears)
        native_fail("unsupported Pichu nonempty spawn effects queue");
    native_scene_original_efAsync_QueueClear(head);
    if (*head)
        native_fail("Pichu original empty spawn effects queue changed");
    ++pichu_spawn_empty_queue_clears;
}

void native_scene_original_ft_8007C17C(Fighter_GObj*);
void native_scene_original_ft_8007C630(Fighter_GObj*);

void ft_8007C17C(Fighter_GObj* gobj)
{
    Fighter* fp = gobj ? GET_FIGHTER(gobj) : NULL;
    if (!fp || fp->kind != native_setup.fighter || pichu_spawn_cpu_inits != 1 ||
        pichu_spawn_empty_queue_clears != 1 || pichu_spawn_thrown_setups ||
        fp->ft_data->x34 != &pichu_thrown_hitbox)
        native_fail("Pichu thrown-hitbox setup source state changed");
    native_scene_original_ft_8007C17C(gobj);
    HitCapsule* hit = &fp->x1064_thrownHitbox;
    HSD_JObj* bone = fp->parts[pichu_thrown_hitbox.x0].joint;
    Vec3 expected = { bone->mtx[0][3], bone->mtx[1][3], bone->mtx[2][3] };
    if (hit->state != HitCapsule_Unk2 || hit->x4 || hit->jobj != bone ||
        hit->scale != pichu_thrown_hitbox.scale ||
        hit->b_offset.x || hit->b_offset.y || hit->b_offset.z ||
        hit->x43_b1 || hit->x43_b2 || fp->x2227_b2 || hit->x44 || hit->x45 ||
        memcmp(&hit->x4C, &expected, sizeof(Vec3)) ||
        memcmp(&hit->x58, &expected, sizeof(Vec3)))
        native_fail("Pichu original transformed thrown-hitbox setup changed");
    for (unsigned i = 0; i < ARRAY_SIZE(hit->victims_1); ++i)
        if (hit->victims_1[i].victim || hit->victims_2[i].victim)
            native_fail("Pichu original thrown-hitbox victim reset changed");
    ++pichu_spawn_thrown_setups;
}

void ft_8007C630(Fighter_GObj* gobj)
{
    Fighter* fp = gobj ? GET_FIGHTER(gobj) : NULL;
    if (!fp || fp->kind != native_setup.fighter || pichu_spawn_thrown_setups != 1 ||
        pichu_spawn_collision_point_setups ||
        fp->ft_data->x38 != pichu_collision_points)
        native_fail("Pichu collision-point setup source state changed");
    native_scene_original_ft_8007C630(gobj);
    for (unsigned i = 0; i < ARRAY_SIZE(fp->x1614); ++i) {
        AbsorbDesc* source = &pichu_collision_points[i];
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
            native_fail("Pichu original transformed collision-point setup changed");
    }
    ++pichu_spawn_collision_point_setups;
}

static void emit_pichu_spawn_state(Fighter_GObj* gobj)
{
    Fighter* fp = GET_FIGHTER(gobj);
    HSD_JObj* root = GET_JOBJ(gobj);
    unsigned tracks=0;for(unsigned i=0;i<fighter_joint_count;++i)tracks+=initial_Fall_nodes[i];
    printf("{\"checkpoint\":\"initial-fall\","
           "\"position\":[%.9g,%.9g,%.9g],"
           "\"model_scale\":[%.9g,%.9g,%.9g],"
           "\"floor_index\":%d,\"ground_or_air\":%d,"
           "\"cpu_kind\":%d,\"cpu_level\":%d,"
           "\"cpu_floor_ray_hit\":%s,\"cpu_floor_ray_index\":%d,"
           "\"cpu_floor_ray_position\":[%.9g,%.9g,%.9g],"
           "\"rng_seed_before_CPU\":%u,\"rng_seed_after_CPU\":%u,"
           "\"rng_seed_final\":%u,\"self_velocity\":[%.9g,%.9g,%.9g],"
           "\"OnDeath_calls\":%u,\"initial_action_requested\":29,"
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
           fp->cur_pos.x, fp->cur_pos.y, fp->cur_pos.z,
           root->scale.x, root->scale.y, root->scale.z,
           fp->coll_data.floor.index, fp->ground_or_air,
           fp->cpu.kind, fp->cpu.level,
           pichu_spawn_cpu_floor_hit ? "true" : "false",
           pichu_spawn_cpu_floor_index, pichu_spawn_cpu_floor_position.x,
           pichu_spawn_cpu_floor_position.y, pichu_spawn_cpu_floor_position.z,
           pichu_spawn_cpu_seed_before, pichu_spawn_cpu_seed_after,
           *HSD_RandSeedPtr, fp->self_vel.x, fp->self_vel.y, fp->self_vel.z,
           pichu_spawn_ondeath_calls, fp->motion_id, fp->anim_id,
           fp->cur_anim_frame, initial_Fall_tree.frames, fighter_joint_count, tracks,
           player_slots[0].player_state, fp->x3E4_fighterCmdScript.timer,
           fp->x3E4_fighterCmdScript.frame_count, fp->parts[2].joint->translate.x,
           fp->parts[2].joint->translate.y, fp->parts[2].joint->translate.z,
           pichu_thrown_hitbox.x0, fp->x1064_thrownHitbox.scale,
           fp->x1064_thrownHitbox.state,
           fp->x1064_thrownHitbox.x4C.x, fp->x1064_thrownHitbox.x4C.y,
           fp->x1064_thrownHitbox.x4C.z,
           fp->x1614[0].x8.x, fp->x1614[0].x8.y, fp->x1614[0].x8.z,
           fp->x1614[1].x8.x, fp->x1614[1].x8.y, fp->x1614[1].x8.z);
}

void __real_Fighter_ChangeMotionState(Fighter_GObj*, FtMotionId, MotionFlags,
    float, float, float, Fighter_GObj*);

extern MotionState* ftData_CharacterStateTables[Ft_Kind_Max];

static CmdUnion* fighter_hit_cells[2];
static const u8* fighter_hit_words[2];
static unsigned fighter_hit_extent[2];
static CmdUnion* walking_goto[3];
static CmdUnion* walking_begin[3];
static CmdUnion* running_goto;
static CmdUnion* running_begin;
static CmdUnion* thunder_start_cell;
static CmdUnion* thunder_shared_cells;
void native_validate_thunder_goto(const CommandInfo* cmd) {
    Fighter_GObj* g=Player_GetEntity(0);Fighter* fp=g?GET_FIGHTER(g):NULL;
    if(native_integrated_target && fp && fp->anim_id==13 &&
       cmd==&fp->x3E4_fighterCmdScript && cmd->x8.u==running_goto &&
       cmd->x8.u[1].Command_07.ptr==running_begin)return;
    if(native_caps.walking && fp && fp->anim_id>=7 && fp->anim_id<=9 &&
       cmd==&fp->x3E4_fighterCmdScript && cmd->x8.u==walking_goto[fp->anim_id-7] &&
       cmd->x8.u[1].Command_07.ptr==walking_begin[fp->anim_id-7])return;
    if(!native_caps.thunder||!fp||fp->kind!=native_setup.fighter||fp->player_idx||
       fp->anim_id!=316||cmd!=&fp->x3E4_fighterCmdScript||cmd->x8.u!=thunder_start_cell||
       cmd->x8.u[1].Command_07.ptr!=thunder_shared_cells)
        native_fail("unsupported aerial Thunder script jump");
}
static CmdUnion* specialn_ground_cells;
static unsigned specialn_ground_extent;

/* Original command seeking advances one typed cell per guest word. */
void native_validate_specialn_seek(const CmdUnion* cell,unsigned words)
{
    if(!native_caps.grounded_jolt||!specialn_ground_cells||!words||
       (uintptr_t)cell<(uintptr_t)specialn_ground_cells||
       (uintptr_t)cell>=(uintptr_t)(specialn_ground_cells+specialn_ground_extent)||
       ((uintptr_t)cell-(uintptr_t)specialn_ground_cells)%sizeof(*cell)||
       words>specialn_ground_extent-(cell-specialn_ground_cells))
        native_fail("unsupported ground SpecialN command seek extent");
}

/* Original byte aliases refer to guest words, not widened host union cells. */
u32 native_fighter_script_word(const CmdUnion* cell)
{
    Fighter_GObj* primary=Player_GetEntity(0);
    Fighter* fp=primary?GET_FIGHTER(primary):NULL;
    int slot=fp&&fp->anim_id==69?0:(native_caps.upair&&fp&&fp->anim_id==71?1:-1);
    if(!native_integrated_fighter_hit||slot<0||!fighter_hit_cells[slot]||
       (uintptr_t)cell<(uintptr_t)fighter_hit_cells[slot]||
       (uintptr_t)cell>=(uintptr_t)(fighter_hit_cells[slot]+fighter_hit_extent[slot])||
       ((uintptr_t)cell-(uintptr_t)fighter_hit_cells[slot])%sizeof(*cell))
        native_fail("unsupported fighter hit script word binding");
    return read_be32(fighter_hit_words[slot]+4*(cell-fighter_hit_cells[slot]));
}

static CmdUnion* decode_target_commands(int id)
{
    static CmdUnion* cache[512];
    if(cache[id])return cache[id];
    const u8* raw=(const u8*)pichu_motion_rows[id].xC;
    if(raw<pichu_archive.data||raw>pichu_archive.data+character_body_size-4)
        native_fail("target motion command outside archive");
    if(id==312||id==317){
        static const u32 shared[]={0x28000000,0x04070000,0,0,0,0xac002000,0xd0000003,0x44080000,0x0003829b,0x00007f40,0};
        static const u32 loop[]={0x44000000,0x000382b9,0x00007f40,0x04000002,0x60000000,0x0800003c,0x4c000001,0};
        const u32* expected=id==312?shared:loop;unsigned words=id==312?11:8;
        if(!native_caps.thunder||raw>pichu_archive.data+character_body_size-4*words)
            native_fail("unsupported Thunder command package");
        for(unsigned i=0;i<words;++i)if(read_be32(raw+4*i)!=expected[i])
            native_fail("unsupported Thunder command package");
    }
    if(id==295){
        static const u32 expected[]={0x44080000,0x00038283,0x00007f40,0xac010011,
            0x08000012,0xcc000001,0xb9100000,0x28000000,0x03ff0000,0,
            0x00c80800,0x00000800,0x283c0000,0x04120000,0,0,0,
            0xac018000,0x4c000001,0};
        if(!native_caps.grounded_jolt||raw>pichu_archive.data+character_body_size-sizeof(expected))
            native_fail("unsupported ground SpecialN command package");
        for(unsigned i=0;i<20;++i)if(read_be32(raw+4*i)!=expected[i])
            native_fail("unsupported ground SpecialN command package");
    }
    CmdUnion* cells=HSD_MemAlloc(256*sizeof(*cells));
    memset(cells,0,256*sizeof(*cells));
    unsigned cursor=0;
    int fighter_slot=id==69?0:(native_caps.upair&&id==71?1:-1);
    if(id==295){
        if(!native_caps.grounded_jolt)native_fail("unsupported ground SpecialN command mode");
        specialn_ground_cells=cells;
    }
    if(fighter_slot>=0){fighter_hit_cells[fighter_slot]=cells;fighter_hit_words[fighter_slot]=raw;}
    while(cursor<256){
        if(raw>pichu_archive.data+character_body_size-4)native_fail("target motion command truncated");
        u32 word=read_be32(raw),op=word>>26;
        unsigned needed=(op==17||op==54||op==55)?3:(op==10||op==11)?5:op==7?2:1;
        if(needed>256-cursor)native_fail("target motion command cell overflow");
        if(raw>pichu_archive.data+character_body_size-4*needed)native_fail("target motion command truncated");
        CmdUnion* c=&cells[cursor];unsigned length=1;
        switch(op){
        case 0:c->Command_00.code=0;cache[id]=cells;if(fighter_slot>=0)fighter_hit_extent[fighter_slot]=cursor+1;if(id==295){if(cursor!=19)native_fail("unsupported ground SpecialN command extent");specialn_ground_extent=cursor+1;}return cells;
        case 7:
            if((native_caps.walking && id>=7 && id<=9)||id==13){
                if(read_be32(raw+4)!=(u32)((u8*)pichu_motion_rows[id].xC-pichu_archive.data))
                    native_fail("walking script loop target differs from start");
                c->Command_00.code=7;c[1].Command_07.ptr=cells;
                if(id==13){running_goto=c;running_begin=cells;}else{walking_goto[id-7]=c;walking_begin[id-7]=cells;}cache[id]=cells;return cells;
            }
            if(!native_caps.thunder||id!=316||cursor||word!=0x1c000000||read_be32(raw+4)!=14664)native_fail("unsupported aerial Thunder script jump package");
            length=2;c->Command_00.code=7;c[1].Command_07.ptr=decode_target_commands(312);thunder_start_cell=c;thunder_shared_cells=c[1].Command_07.ptr;cache[id]=cells;return cells;
        case 24:
            if(word!=0x60000000 || !((native_caps.thunder&&id==317)||(native_setup.fighter==Ft_Kind_Mario&&id==296)))native_fail("unsupported Thunder throw flag command");
            c->Command_00.code=24;break;
        case 52:
            if(word!=0xd0000003 || !((native_caps.thunder&&id==312)||(native_setup.fighter==Ft_Kind_Mario&&id==35)))native_fail("unsupported Thunder rotation flag command");
            c->unk19.unk0=52;c->unk19.unk1=word&0x3ffffff;break;
        case 1:case 2:case 3:case 4:c->Command_00.code=op;c->Command_00.value=word&0x3ffffff;break;
        case 8:
            if(!((native_caps.walking&&id>=7&&id<=9)||(native_integrated_target&&id==13))||word!=0x20000000)native_fail("unsupported animation timer command");
            c->Command_00.code=8;break;
        case 54:
            if(!((native_caps.walking&&id>=7&&id<=9)||id==13))native_fail("unsupported footstep command");
            length=3;c->footstep_fx_0.opcode=op;c->footstep_fx_0.boneId=(word>>18)&255;
            c->footstep_fx_0.use_alt_bone=(word>>17)&1;c->footstep_fx_0.x1_b7=(word>>16)&1;
            c->footstep_fx_0.x2_b0_7=(word>>8)&255;c->footstep_fx_0.x3_b0_7=word&255;
            c[1].sound_effect_1.sfx_id=read_be32(raw+4);
            c[2].sound_effect_2.volume=(read_be32(raw+8)>>8)&255;c[2].sound_effect_2.panning=read_be32(raw+8)&255;
            break;
        case 17:
            length=3;
            if(raw>pichu_archive.data+character_body_size-12)native_fail("target SFX command truncated");
            c->sound_effect_0.opcode=op;c->sound_effect_0.behavior=(word>>18)&255;c->sound_effect_0.unknown=word&0x3ffff;
            c[1].sound_effect_1.sfx_id=read_be32(raw+4);
            c[2].sound_effect_2.volume=(read_be32(raw+8)>>8)&255;c[2].sound_effect_2.panning=read_be32(raw+8)&255;
            break;
        case 55:
            length=3;
            if(!((native_caps.aerial_landing&&id==74&&word==0xdc000407&&read_be32(raw+4)==0x46)||(native_setup.fighter==Ft_Kind_Mario&&id==35&&word==0xdc000404&&read_be32(raw+4)==0x1bb)) || read_be32(raw+8)!=0x7f40)
                native_fail("unsupported Pichu LandingAirF material effect command");
            c->unk_fx_0.opcode=op;c->unk_fx_0.x0_b6_7=(word>>24)&3;
            c->unk_fx_0.x1_b0_7=(word>>16)&255;c->unk_fx_0.x2_b0_7=(word>>8)&255;c->unk_fx_0.x3_b0_7=word&255;
            c[1].sound_effect_1.sfx_id=read_be32(raw+4);
            c[2].sound_effect_2.volume=(read_be32(raw+8)>>8)&255;c[2].sound_effect_2.panning=read_be32(raw+8)&255;
            break;
        case 46:c->unk13.unk0=op;c->unk13.unk1=(word>>18)&255;c->unk13.unk2=word&0x3ffff;break;
        case 51:c->unk18.unk0=op;c->unk18.damage_amount=word&0x3ffffff;break;
        case 19:c->set_cmd_var.opcode=op;c->set_cmd_var.idx=(word>>24)&3;c->set_cmd_var.value=word&0xffffff;break;
        case 16:c->Command_00.code=op;break;
        case 23:c->Command_00.code=op;c->Command_00.value=word&0x3ffffff;break;
        case 11:
            length=5;
            if(((word>>23)&7)>=4||((word>>11)&255)>=fighter_joint_count)
                native_fail("unsupported target fighter hitbox index/bone");
            c->create_hitbox_0.opcode=op;c->create_hitbox_0.id=(word>>23)&7;
            c->create_hitbox_0.hit_group=(word>>20)&7;c->create_hitbox_0.only_hit_grabbed=(word>>19)&1;
            c->create_hitbox_0.bone=(word>>11)&255;c->create_hitbox_0.use_common_bone_ids=(word>>10)&1;
            c->create_hitbox_0.damage=word&1023;
            u32 w1=read_be32(raw+4),w2=read_be32(raw+8),w3=read_be32(raw+12),w4=read_be32(raw+16);
            c[1].create_hitbox_1.size=w1>>16;c[1].create_hitbox_1.z_offset=(s16)w1;
            c[2].create_hitbox_2.y_offset=(s16)(w2>>16);c[2].create_hitbox_2.x_offset=(s16)w2;
            c[3].create_hitbox_3.angle=w3>>23;c[3].create_hitbox_3.knockback_growth=(w3>>14)&511;
            c[3].create_hitbox_3.weight_set_knockback=(w3>>5)&511;c[3].create_hitbox_3.item_hit_interaction=(w3>>4)&1;
            c[3].create_hitbox_3.ignore_thrown_fighters=(w3>>3)&1;c[3].create_hitbox_3.ignore_fighter_scale=(w3>>2)&1;
            c[3].create_hitbox_3.clank=(w3>>1)&1;c[3].create_hitbox_3.rebound=w3&1;
            c[4].create_hitbox_4.base_knockback=w4>>23;c[4].create_hitbox_4.element=(w4>>18)&31;
            c[4].create_hitbox_4.shield_damage=(s8)(w4>>10);c[4].create_hitbox_4.hit_sfx_severity=(w4>>7)&7;
            c[4].create_hitbox_4.hit_sfx_kind=(w4>>2)&31;c[4].create_hitbox_4.hit_grounded=(w4>>1)&1;
            c[4].create_hitbox_4.hit_aerial=w4&1;
            break;
        case 43:
            c->unk10.unk0=op;c->unk10.unk1=(word>>25)&1;c->unk10.unk2=(word>>13)&0xfff;c->unk10.unk3=word&0x1fff;break;
        case 10:
            length=5;
            if(raw>pichu_archive.data+character_body_size-20)native_fail("target GFX command truncated");
            if(id==74&&(word!=0x28000000||read_be32(raw+4)!=0x04070000||
               read_be32(raw+8)||read_be32(raw+12)||read_be32(raw+16)))
                native_fail("unsupported Pichu LandingAirF explicit effect command");
            c->spawn_gfx_0.opcode=op;c->spawn_gfx_0.boneId=(word>>18)&255;
            c->spawn_gfx_0.useCommonBoneIDs=(word>>17)&1;c->spawn_gfx_0.destroyOnStateChange=(word>>16)&1;c->spawn_gfx_0.useUnkBone=(word>>15)&1;c->spawn_gfx_0.unk1=word&0x7fff;
            c[1].spawn_gfx_1.gfxID=read_be32(raw+4)>>16;c[1].spawn_gfx_1.unkFloat=read_be32(raw+4)&0xffff;
            c[2].spawn_gfx_2.offsetZ=read_be32(raw+8)>>16;c[2].spawn_gfx_2.offsetY=read_be32(raw+8)&0xffff;
            c[3].spawn_gfx_3.offsetX=read_be32(raw+12)>>16;c[3].spawn_gfx_3.rangeZ=read_be32(raw+12)&0xffff;
            c[4].spawn_gfx_4.rangeY=read_be32(raw+16)>>16;c[4].spawn_gfx_4.rangeX=read_be32(raw+16)&0xffff;
            break;
        default:native_fail("unsupported target motion command opcode");
        }
        cursor+=length;raw+=4*length;
    }
    native_fail("target motion command exceeds bounded cells");
}

void __wrap_Fighter_ChangeMotionState(Fighter_GObj* gobj, FtMotionId msid,
    MotionFlags flags, float start, float speed, float blend, Fighter_GObj* other)
{
    Fighter* fp = gobj ? GET_FIGHTER(gobj) : NULL;
    if (native_integrated_failure && initial_Fall_transition_count &&
        msid == ftCo_MS_DeadDown) {
        if (!fp || fp->kind != native_setup.fighter || fp->player_idx != 0 ||
            fp->ground_or_air != GA_Air || flags != Ft_MF_None ||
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
    if(native_integrated_landing && initial_Fall_transition_count) {
        bool running=native_integrated_target&&msid==ftCo_MS_Run;
        bool walking=native_caps.walking&&msid>=ftCo_MS_WalkSlow&&msid<=ftCo_MS_WalkFast;
        bool target_air=native_integrated_target&&(msid==ftCo_MS_JumpAerialF||msid==ftCo_MS_JumpAerialB||msid==ftCo_MS_AttackAirF||msid==ftCo_MS_AttackAirB||msid==ftCo_MS_Fall||(native_caps.upair&&msid==ftCo_MS_AttackAirHi));
        bool target_landing=native_caps.aerial_landing&&msid==ftCo_MS_LandingAirF;
        bool thunder=native_caps.thunder&&(msid==363||msid==364);
        bool special_ground=native_caps.grounded_jolt&&msid==ftPk_MS_SpecialN;
        MotionFlags expected_flags=(msid==ftCo_MS_JumpAerialF||msid==ftCo_MS_JumpAerialB)?Ft_MF_SkipNametagVis:(msid==ftCo_MS_AttackAirF||msid==ftCo_MS_AttackAirB||msid==ftCo_MS_AttackAirHi||msid==ftCo_MS_Fall)?Ft_MF_KeepFastFall:0;
        if(special_ground)expected_flags=ftPk_MF_SpecialN_Coll;
        if(thunder)expected_flags=msid==364?Ft_MF_SkipRumble:Ft_MF_None;
        bool valid_start=special_ground&&fp&&fp->motion_id==ftPk_MS_SpecialAirN&&
            fp->anim_id==296&&isfinite(start)&&start>0.f&&start<58.f&&
            start==fp->cur_anim_frame&&!fp->cmd_vars[ftPk_SpecialN_Cmd0]&&
            fp->cmd_vars[ftPk_SpecialN_Cmd1]==1;
        if(!fp || fp->kind!=native_setup.fighter || fp->ground_or_air!=((target_air||thunder||msid==ftCo_MS_JumpF||msid==342||(native_setup.fighter==Ft_Kind_Mario&&msid==344))?GA_Air:GA_Ground) ||
           fp->coll_data.floor.index<0 || (msid!=ftCo_MS_Landing&&msid!=ftCo_MS_Wait&&!walking&&!running&&!target_air&&!target_landing&&!special_ground&&!thunder&&!(native_integrated_input&&(msid==ftCo_MS_KneeBend||msid==ftCo_MS_JumpF||(native_integrated_target&&(msid==ftCo_MS_Turn||msid==ftCo_MS_Dash||msid==342||(native_setup.fighter==Ft_Kind_Mario&&msid==344)))))) ||
           flags!=expected_flags || (special_ground?!valid_start:walking?(!isfinite(start)||start<0.f||start>=30.f):start!=0.f) || speed!=1.f || blend || other){
            fprintf(stderr,"native: action boundary action=%d kind=%d air=%d floor=%d flags=%x expected_flags=%x start=%.9g speed=%.9g blend=%.9g other=%s\n",
                msid,fp?fp->kind:-1,fp?fp->ground_or_air:-1,fp?fp->coll_data.floor.index:-1,
                (unsigned)flags,(unsigned)expected_flags,start,speed,blend,other?"yes":"no");
            native_fail("unsupported integrated landing action branch");
        }
        extern CmdUnion* native_scene_wait_command(int,const unsigned char*,unsigned,unsigned);
        int id=running?13:walking?7+msid-ftCo_MS_WalkSlow:msid==ftCo_MS_LandingAirF?74:msid==ftCo_MS_Landing?35:msid==ftCo_MS_KneeBend?15:msid==ftCo_MS_JumpF?16:msid==ftCo_MS_Turn?10:msid==ftCo_MS_Dash?12:msid==363?316:msid==364?317:msid==341?295:(msid==342||(native_setup.fighter==Ft_Kind_Mario&&msid==344))?296:msid==ftCo_MS_JumpAerialF?18:msid==ftCo_MS_JumpAerialB?19:msid==ftCo_MS_AttackAirF?69:msid==ftCo_MS_AttackAirB?70:msid==ftCo_MS_AttackAirHi?71:msid==ftCo_MS_Fall?20:2;
        if ((native_integrated_failure || native_caps.cached_commands) && failure_typed_commands[id]) {
            if (pichu_motion_rows[id].xC != failure_typed_commands[id])
                native_fail("original repeated motion command identity changed");
        } else if(id==20){
            if(pichu_motion_rows[id].xC!=&initial_Fall_command||initial_Fall_command.Command_00.code)
                native_fail("unsupported repeated Fall command graph");
        } else if(id==35&&native_setup.fighter==Ft_Kind_Mario){
            pichu_motion_rows[id].xC=decode_target_commands(id);
        } else if(id==35){
            const uint8_t* raw=(uint8_t*)pichu_motion_rows[id].xC;
            if(!raw||raw<pichu_archive.data||raw>pichu_archive.data+character_body_size-16||read_be32(raw)!=0xdc000407||read_be32(raw+4)!=0x46||
               read_be32(raw+8)!=0x7f40||read_be32(raw+12))native_fail("invalid Pichu Landing command");
            memset(landing_command,0,sizeof(landing_command));
            landing_command[0].unk_fx_0.opcode=55;
            landing_command[0].unk_fx_0.x2_b0_7=4;
            landing_command[0].unk_fx_0.x3_b0_7=7;
            landing_command[1].sound_effect_1.sfx_id=0x46;
            landing_command[2].sound_effect_2.volume=127;
            landing_command[2].sound_effect_2.panning=64;
            pichu_motion_rows[id].xC=landing_command;
        } else if(id==10){
            const uint8_t* raw=(const uint8_t*)pichu_motion_rows[id].xC;
            if(!raw||read_be32(raw)!=0x08000005||read_be32(raw+4))native_fail("unsupported Pichu Turn command");
            turn_commands[0].Command_02.code=2;turn_commands[0].Command_02.value=5;
            pichu_motion_rows[id].xC=turn_commands;
        } else if((native_caps.walking&&id>=7&&id<=9)||id==13||id==12||id==296||id==295||id==316||id==317||id==18||id==19||id==69||id==70||id==71||id==74){
            pichu_motion_rows[id].xC=decode_target_commands(id);
        } else if(id==15||id==16){
            const uint8_t* raw=(const uint8_t*)pichu_motion_rows[id].xC;
            if(!raw||raw<pichu_archive.data||raw>pichu_archive.data+character_body_size-40)native_fail("Pichu jump command outside archive");
            if(id==15){if(read_be32(raw))native_fail("invalid Pichu KneeBend END command");pichu_motion_rows[id].xC=&jump_end_commands[0];}
            else{
                static const u32 expected[]={0x44000000,0x4a,0x7f40,0x08000002,0x28000000,0x04020000,0,0,0,0};
                for(unsigned i=0;i<10;++i)if(read_be32(raw+4*i)!=expected[i])native_fail("unsupported Pichu JumpF command graph");
                memset(jump_commands,0,sizeof(jump_commands));
                jump_commands[0].sound_effect_0.opcode=17;
                jump_commands[1].sound_effect_1.sfx_id=74;
                jump_commands[2].sound_effect_2.volume=127;jump_commands[2].sound_effect_2.panning=64;
                jump_commands[3].Command_02.code=2;jump_commands[3].Command_02.value=2;
                jump_commands[4].spawn_gfx_0.opcode=10;
                jump_commands[5].spawn_gfx_1.gfxID=0x402;
                pichu_motion_rows[id].xC=jump_commands;
            }
        } else {
            const uint8_t* raw=(const uint8_t*)pichu_motion_rows[id].xC;
            if(!raw||raw<pichu_archive.data||raw>=pichu_archive.data+character_body_size)native_fail("scene Wait raw script outside archive");
            pichu_motion_rows[id].xC=native_scene_wait_command(id,pichu_archive.data,character_body_size,(unsigned)(raw-pichu_archive.data));
        }
        if (native_integrated_failure || native_caps.cached_commands) failure_typed_commands[id] = pichu_motion_rows[id].xC;
        __real_Fighter_ChangeMotionState(gobj,msid,flags,start,speed,blend,other);
        MotionState* state=msid<ftCo_MS_Count?&ftData_MotionStateList[msid]:&ftData_CharacterStateTables[native_setup.fighter][msid-ftCo_MS_Count];
        if(fp->anim_id!=id||fp->x590!=supported_motion_tree(id)||
           fp->anim_cb!=state->anim_cb||fp->input_cb!=state->input_cb||
           fp->phys_cb!=state->phys_cb||fp->coll_cb!=state->coll_cb||
           fp->cam_cb!=state->cam_cb)native_fail("integrated landing callbacks changed");
        ++landing_wait_transitions;
        printf("{\"motion_transition\":%u,\"action\":%d,\"submotion\":%d,\"floor\":%d,\"position\":[%.9g,%.9g,%.9g],\"blend\":%.9g,\"callbacks_installed\":true,\"rng_seed\":%u}\n",landing_wait_transitions,fp->motion_id,fp->anim_id,fp->coll_data.floor.index,fp->cur_pos.x,fp->cur_pos.y,fp->cur_pos.z,fp->x8A4_animBlendFrames,*HSD_RandSeedPtr);
        return;
    }
    if (!fp || fp->kind != native_setup.fighter || pichu_spawn_thrown_setups != 1 ||
        pichu_spawn_collision_point_setups != 1 ||
        fp->ground_or_air != GA_Air || fp->coll_data.floor.index != -1 ||
        msid != ftCo_MS_Fall || flags != Ft_MF_KeepFastFall ||
        start != 0.f || speed != 1.f || blend != 0.f || other)
        native_fail("unsupported Pichu source initial-action branch");
    if (pichu_initial_Fall_requests)
        native_fail("Pichu initial Fall requested more than once");
    ++pichu_initial_Fall_requests;
    __real_Fighter_ChangeMotionState(gobj, msid, flags, start, speed, blend, other);
    MotionState* state = &ftData_MotionStateList[ftCo_MS_Fall];
    if (initial_Fall_load_count != 1 || initial_Fall_command_count != 1 ||
        fp->x590 != &initial_Fall_tree || fp->cur_anim_frame != 0.f ||
        fp->anim_cb != state->anim_cb || fp->input_cb != state->input_cb ||
        fp->phys_cb != state->phys_cb || fp->coll_cb != state->coll_cb ||
        fp->cam_cb != state->cam_cb || !fp->anim_cb || !fp->input_cb ||
        !fp->phys_cb || !fp->coll_cb || !fp->cam_cb ||
        fp->x3E4_fighterCmdScript.x8.u || fp->x8A4_animBlendFrames)
        native_fail("Pichu original Fall transition completion changed");
    ++initial_Fall_transition_count;
}

void native_scene_original_ftCo_8009E7B4(Fighter*, u8 (*)[2]);

int lb_80011ABC(void)
{
    native_fail("unsupported scene service: lb_80011ABC dynamics branch");
}

void __wrap_ftCo_8009E7B4(Fighter* fp, u8 (*blend)[2])
{
    if(native_integrated_landing&&initial_Fall_transition_count){
        int id=fp->anim_id;supported_motion_slot(id);
        u32 expected=(native_caps.thunder&&id==317)?0x60000017:((id>=7&&id<=9)||id==13||id==20||id==21)?0x40000017:id==10?0xd7:id==12?0x80000017:0x17;
        expected=(expected & ~0x1fu)|native_setup.fighter;
        if(fp->ft_data!=&pichu_data||(u32)fp->x594.x594_s32!=expected||
           pichu_motion_rows[id].x10_animCurrFlags!=expected||blend!=&fp->x28[id]||fp->dynamics_num)
            native_fail("unsupported integrated motion flags/dynamics");
        fp->x594.x594_s32=0;fp->x594.x0_1.x597_bits=native_setup.fighter;
        fp->x594.x0.x596_bits.x7=(expected>>6)&7;
        fp->x594.x0.x594_b0=expected>>31;
        fp->x594.x0.x594_b1_loop=(expected>>30)&1;
        fp->x594.x0.x594_b2=(expected>>29)&1;
        native_scene_original_ftCo_8009E7B4(fp,blend);return;
    }
    /* This source row has only loop and FighterKind bits. Convert its
     * GameCube bit numbering to the host compiler's Fighter bitfields. */
    if (!fp || fp->kind != native_setup.fighter || fp->ft_data != &pichu_data ||
        pichu_initial_Fall_requests != 1 || pichu_initial_Fall_dynamics ||
        fp->anim_id != ftCo_SM_Fall || fp->motion_id != ftCo_MS_Fall ||
        fp->x594.x594_s32 != (0x40000000u|native_setup.fighter) ||
        pichu_motion_rows[ftCo_SM_Fall].x10_animCurrFlags != (0x40000000u|native_setup.fighter) ||
        blend != &fp->x28[ftCo_SM_Fall] || (*blend)[0] || (*blend)[1] ||
        fp->dynamics_num || fp->x2227_b6)
        native_fail("unsupported Pichu initial Fall flags or dynamics branch");
    fp->x594.x594_s32 = 0;
    fp->x594.x0.x594_b1_loop = true;
    fp->x594.x0_1.x597_bits = native_setup.fighter;
    native_scene_original_ftCo_8009E7B4(fp, blend);
    if (!fp->x594.x0.x594_b1_loop || fp->x594.x0.x594_b0 || fp->x594.x0.x594_b2 || fp->x594.x0.x594_b3 ||
        fp->x594.x0.x594_b4 || fp->x594.x0.x594_b5 || fp->x594.x0.x594_b6 || fp->x594.x0.x594_b7 ||
        fp->x594.x0.x596_bits.x7 || fp->x594.x0_1.x597_bits != native_setup.fighter)
        native_fail("Pichu typed Fall motion flags changed");
    ++pichu_initial_Fall_dynamics;
}

void native_scene_original_ftData_80085CD8(Fighter*, Fighter*, int);

void __wrap_ftData_80085CD8(Fighter* fp, Fighter* source, int anim_id)
{
    if(native_integrated_landing&&initial_Fall_transition_count){
        supported_motion_slot(anim_id);
        Fighter_WaitAnimData* row=&pichu_motion_rows[anim_id];
        if(fp!=source||fp->ft_data!=&pichu_data||fp->anim_id!=anim_id||
           row->x14!=(uintptr_t)(motion_archive_body+row->x4)||
           row->x4<0||row->x8<64||(uint32_t)row->x4>motion_archive_size-row->x8)
            native_fail("invalid integrated motion archive state");
        native_scene_original_ftData_80085CD8(fp,source,anim_id);
        if(fp->x590!=supported_motion_tree(anim_id)||fp->x5A4!=row->x14||
           memcmp(fp->x59C,motion_archive_body+row->x4,row->x8))native_fail("integrated motion copy/cache changed");
        return;
    }
    Fighter_WaitAnimData* row = &pichu_motion_rows[ftCo_SM_Fall];
    if (!fp || fp != source || fp->ft_data != &pichu_data ||
        pichu_initial_Fall_dynamics != 1 || anim_id != ftCo_SM_Fall ||
        fp->anim_id != anim_id || fp->motion_id != ftCo_MS_Fall ||
        !row->x14 || row->x8 <= 32 ||
        row->x14 != (uintptr_t) (motion_archive_body + row->x4) ||
        row->x4 > motion_archive_size ||
        row->x8 > motion_archive_size - row->x4 ||
        fp->anim_cb || fp->input_cb || fp->phys_cb || fp->coll_cb || fp->cam_cb)
        native_fail("Pichu initial Fall archive boundary state changed");
    if (initial_Fall_load_count || fp->x5A4 == row->x14)
        native_fail("unsupported Pichu initial Fall cache branch");
    native_scene_original_ftData_80085CD8(fp, source, anim_id);
    if (initial_Fall_parse_count != 1 || fp->x590 != &initial_Fall_tree ||
        fp->x5A4 != row->x14 ||
        memcmp(fp->x59C, motion_archive_body + row->x4, row->x8))
        native_fail("Pichu original Fall copy and cache state changed");
    ++initial_Fall_load_count;
}

void __real_ftAction_80073240(Fighter_GObj*);

void __wrap_ftAction_80073240(Fighter_GObj* gobj)
{
    Fighter* fp = gobj ? GET_FIGHTER(gobj) : NULL;
    if(native_integrated_landing&&initial_Fall_command_count&&(fp->anim_id!=20||native_integrated_target)){
        supported_motion_slot(fp->anim_id);
        __real_ftAction_80073240(gobj);return;
    }
    if(native_integrated_tick && initial_Fall_command_count) {
        if(!fp || initial_Fall_load_count!=1 || fp->motion_id!=ftCo_MS_Fall ||
           fp->anim_id!=ftCo_SM_Fall || fp->x3E4_fighterCmdScript.x8.u ||
           fp->x3E4_fighterCmdScript.loop_count)
            native_fail("unsupported scene action command after initial Fall");
        __real_ftAction_80073240(gobj);
        return;
    }
    if (!fp || initial_Fall_load_count != 1 || initial_Fall_command_count ||
        fp->motion_id != ftCo_MS_Fall || fp->anim_id != ftCo_SM_Fall ||
        fp->x3E4_fighterCmdScript.x8.u != &initial_Fall_command ||
        initial_Fall_command.Command_00.code != 0 ||
        fp->x3E4_fighterCmdScript.timer || fp->x3E4_fighterCmdScript.loop_count)
        native_fail("Pichu typed initial Fall command state changed");
    __real_ftAction_80073240(gobj);
    if (fp->x3E4_fighterCmdScript.x8.u || fp->x3E4_fighterCmdScript.loop_count ||
        fp->x3E4_fighterCmdScript.timer != -1.f ||
        fp->x3E4_fighterCmdScript.frame_count != 0.f)
        native_fail("Pichu original Fall END command changed");
    ++initial_Fall_command_count;
}

void native_scene_original_ftCo_Fall_Enter(Fighter_GObj*);

void ftCo_Fall_Enter(Fighter_GObj* gobj)
{
    Fighter* fp = gobj ? GET_FIGHTER(gobj) : NULL;
    if(native_integrated_target&&fp&&initial_Fall_entry_count){
        if(fp->kind!=native_setup.fighter||fp->ground_or_air!=GA_Air)
            native_fail("unsupported repeated Pichu Fall entry state");
        native_scene_original_ftCo_Fall_Enter(gobj);
        if(fp->motion_id!=ftCo_MS_Fall||fp->mv.co.fall.smid!=ftCo_SM_Fall||fp->mv.co.fall.x4)
            native_fail("Pichu repeated original Fall entry changed");
        return;
    }
    if (!fp || initial_Fall_entry_count)
        native_fail("unsupported repeated Pichu initial Fall entry");
    native_scene_original_ftCo_Fall_Enter(gobj);
    if (initial_Fall_transition_count != 1 ||
        fp->mv.co.fall.smid != ftCo_SM_Fall || fp->mv.co.fall.x4 ||
        fp->ground_or_air != GA_Air || fp->self_vel.x || fp->self_vel.y)
        native_fail("Pichu original Fall entry completion changed");
    ++initial_Fall_entry_count;
}

void native_scene_startup_finish(void)
{
    Fighter_GObj* gobj = player_slots[0].player_entity[0];
    Fighter* fp = gobj ? GET_FIGHTER(gobj) : NULL;
    if (!fp || fp->kind != native_setup.fighter || initial_Fall_entry_count != 1 ||
        initial_Fall_transition_count != 1 || !fp->input_disabled ||
        player_slots[0].player_state != 2 || player_slots[0].player_entity[1] ||
        fp->ground_or_air != GA_Air || fp->coll_data.floor.index != -1 ||
        *HSD_RandSeedPtr != pichu_spawn_cpu_seed_after)
        native_fail("Pichu source scene creation completion changed");
    unsigned first = 0, bound = 0;
    for (unsigned i = 0; i < fighter_joint_count; ++i) {
        HSD_JObj* joint = fp->parts[i].joint;
        unsigned count = initial_Fall_nodes[i];
        if (!joint || !fp->parts[i].x8.x0.flags_b1 || fp->parts[i].x8.x0.flags_b2)
            native_fail("unsupported Pichu Fall joint traversal branch");
        bool skipped = fp->parts[i].x8.x0.flags_b0 || fp->parts[i].x8.x0.flags_b5;
        if (!skipped && count) {
            HSD_AObj* aobj = joint->aobj;
            if (!aobj || !(aobj->flags & AOBJ_LOOP) || aobj->end_frame != initial_Fall_tree.frames ||
                aobj->framerate != 1.f)
                native_fail("Pichu original Fall AObj state changed");
            unsigned actual = 0;
            for (HSD_FObj* fobj = aobj->fobj; fobj; fobj = fobj->next) {
                if (++actual > count)
                    native_fail("Pichu Fall FObj list exceeds source count");
                unsigned matches = 0;
                for (unsigned t = first; t < first + count; ++t) {
                    FigaTrack* track = &initial_Fall_tracks[t];
                    matches += fobj->obj_type == track->obj_type &&
                               fobj->ad_head == track->ad_head &&
                               fobj->length == track->length &&
                               fobj->startframe == track->startframe &&
                               fobj->frac_value == track->frac_value &&
                               fobj->frac_slope == track->frac_slope;
                }
                if (matches != 1)
                    native_fail("Pichu Fall FObj differs from typed source track");
            }
            if (actual != count)
                native_fail("Pichu Fall FObj count differs from source");
            bound += actual;
        } else if (joint->aobj) {
            native_fail("Pichu Fall unexpected AObj on empty source node");
        }
        first += count;
    }
    if (!first || bound != first || (native_setup.fighter==Ft_Kind_Pichu && first != 113))
        native_fail("Pichu Fall source tracks were not all bound");
    /* The first three source tracks are constant translation channels for
     * live traversal node 2, encoded as U8/7, U16/12, S16/13. Check their
     * decoded pose independently of the original FObj interpreter. */
    if(native_setup.fighter==Ft_Kind_Pichu){
    FigaTrack* tracks = initial_Fall_tracks;
    if (tracks[0].obj_type != 5 || tracks[0].frac_value != 135 ||
        tracks[1].obj_type != 6 || tracks[1].frac_value != 76 ||
        tracks[2].obj_type != 7 || tracks[2].frac_value != 45 ||
        tracks[0].ad_head[0] != 0x11 || tracks[1].ad_head[0] != 0x11 ||
        tracks[2].ad_head[0] != 0x11)
        native_fail("unsupported Pichu Fall source constant pose branch");
    Vec3 expected = {
        tracks[0].ad_head[1] / 128.f,
        (tracks[1].ad_head[1] | (unsigned) tracks[1].ad_head[2] << 8) / 4096.f,
        (s16) (tracks[2].ad_head[1] | (unsigned) tracks[2].ad_head[2] << 8) / 8192.f
    };
    if (memcmp(&fp->parts[2].joint->translate, &expected, sizeof(expected)))
        native_fail("Pichu original Fall constant joint pose changed");
    }
    emit_pichu_spawn_state(gobj);
}

/* HSD_Joint is a 56-byte GameCube descriptor. The metal tree supplies ID
 * aliases to the live costume joints before its DObjs are constructed. */
static void collect_metal_joints(const uint8_t* body, uint32_t size,
                                 uint32_t offset, unsigned* count)
{
    while (offset) {
        uint32_t child, next, dobj;
        if (offset > size - 56 || (offset & 3) || *count >= fighter_joint_count)
            native_fail("Pichu metal joint descriptor outside PlPc");
        for (unsigned i = 0; i < *count; ++i)
            if (pichu_metal_offsets[i] == offset)
                native_fail("Pichu metal joint tree cycles");
        dobj = read_be32(body + offset + 16);
        if ((dobj && ((dobj & 3) || dobj > size - 16)) ||
            (native_setup.fighter==Ft_Kind_Pichu && dobj!=(*count==0?0x2a860u:0u)))
            native_fail("Pichu metal display-reference pattern changed");
        pichu_metal_offsets[(*count)++] = offset;
        child = read_be32(body + offset + 8);
        next = read_be32(body + offset + 12);
        if (child)
            collect_metal_joints(body, size, child, count);
        offset = next;
    }
}

static Fighter_804D653C_t native_colour_rows[128];
static CmdUnion* native_colour_script(const uint8_t* body,unsigned size,unsigned start)
{
    CmdUnion* cells=HSD_MemAlloc(128*sizeof(*cells));
    memset(cells,0,128*sizeof(*cells));
    unsigned offset=start,cursor=0;
    while(cursor<127){
        if(offset>size-4)native_fail("colour script outside common archive");
        u32 word=read_be32(body+offset),op=word>>26;
        unsigned length=op==7||op==18||op==19?2:op==21?5:1;
        if(length>128-cursor||offset>size-4*length)native_fail("truncated colour command");
        CmdUnion* c=&cells[cursor];
        union ColorOverlay_x8_t* color=(void*)c;
        color->unk.unk=op;color->unk.timer=word&0x3ffffff;
        if(op==0)return cells;
        if(op==7){
            if(read_be32(body+offset+4)!=start)native_fail("unsupported colour branch destination");
            c[1].Command_07.ptr=cells;return cells;
        }
        if(op==18||op==19){
            u32 rgba=read_be32(body+offset+4);
            union ColorOverlay_x8_t* next=(void*)&c[1];
            next->light_color=(GXColor){rgba>>24,rgba>>16,rgba>>8,rgba};
        }else if(op==21){
            c->spawn_gfx_0.opcode=op;c->spawn_gfx_0.boneId=(word>>18)&255;
            c->spawn_gfx_0.useCommonBoneIDs=(word>>17)&1;c->spawn_gfx_0.destroyOnStateChange=(word>>16)&1;c->spawn_gfx_0.useUnkBone=(word>>15)&1;c->spawn_gfx_0.unk1=word&0x7fff;
            c[1].spawn_gfx_1.gfxID=read_be32(body+offset+4)>>16;c[1].spawn_gfx_1.unkFloat=read_be32(body+offset+4)&0xffff;
            c[2].spawn_gfx_2.offsetZ=read_be32(body+offset+8)>>16;c[2].spawn_gfx_2.offsetY=read_be32(body+offset+8)&0xffff;
            c[3].spawn_gfx_3.offsetX=read_be32(body+offset+12)>>16;c[3].spawn_gfx_3.rangeZ=read_be32(body+offset+12)&0xffff;
            c[4].spawn_gfx_4.rangeY=read_be32(body+offset+16)>>16;c[4].spawn_gfx_4.rangeX=read_be32(body+offset+16)&0xffff;
        }else if(op!=3&&op!=4&&op!=11&&op!=12)native_fail("unsupported colour script opcode");
        cursor+=length;offset+=4*length;
    }
    native_fail("colour script exceeds bounded cells");
}
static void native_colour_prepare(const uint8_t* body,unsigned size,unsigned table)
{
    if(table!=51652||table>size-128*8)native_fail("unsupported common colour table");
    for(unsigned i=0;i<128;++i){
        native_colour_rows[i].unk4=body[table+i*8+4];native_colour_rows[i].unk5=body[table+i*8+5];
        if(i==65||i==68){
            unsigned start=read_be32(body+table+i*8);
            if(start!=(i==65?47836:47964)||native_colour_rows[i].unk4!=60||native_colour_rows[i].unk5!=1)native_fail("unsupported fighter colour graph");
            native_colour_rows[i].unk=native_colour_script(body,size,start);
        }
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
    if(native_integrated_target){native_colour_prepare(body,size,targets[6]);common_pointers[6]=native_colour_rows;}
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
    if (targets[4] > size - Ft_Kind_Max * 4)
        native_fail("Pichu parts pointer table outside PlCo");
    uint32_t pichu_part_desc = read_be32(body + targets[4] + native_setup.fighter * 4);
    if (pichu_part_desc > size - 12)
        native_fail("Pichu parts descriptor outside PlCo");
    uint32_t joint_map = read_be32(body + pichu_part_desc);
    uint32_t part_map = read_be32(body + pichu_part_desc + 4);
    uint32_t part_count = read_be32(body + pichu_part_desc + 8);
    fighter_joint_count=part_count;
    if (!part_count || part_count>140 || joint_map > size - part_count ||
        part_map > size - 0x36)
        native_fail("Pichu parts map bounds changed");
    pichu_parts_table.joint_to_part = (u8*) (body + joint_map);
    pichu_parts_table.part_to_joint = (u8*) (body + part_map);
    pichu_parts_table.parts_num = part_count;
    typed_parts_table[native_setup.fighter] = &pichu_parts_table;
    common_pointers[4] = typed_parts_table;
    if (targets[5] > size - Ft_Kind_Max * 4 ||
        read_be32(body + targets[5] + native_setup.fighter * 4) != 0)
        native_fail("Pichu reserved parts mapping changed");
    common_pointers[5] = typed_reserved_parts;
    if (!common_pointers[1] || !common_pointers[22] ||
        common_data.horizontal_stick_deadzone <= 0 ||
        common_data.x260_startShieldHealth <= 0 ||
        common_data.x7E4_scaleZ <= 0)
        native_fail("invalid typed PlCo common fighter data");
    common_archive.data = (uint8_t*) body;
    common_archive.name = "PlCo.dat";
    common_ready = true;
}

void native_scene_part_maps_check(const uint8_t* joint_to_part,
                                  uint32_t joint_count,
                                  const uint8_t* part_to_joint,
                                  uint32_t part_count)
{
    const int required[] = { FtPart_TransN, FtPart_XRotN, FtPart_YRotN,
                             FtPart_HipN, FtPart_TransN2, 0x35 };
    if (!common_ready || !joint_to_part || !part_to_joint ||
        joint_count != fighter_joint_count || part_count != 0x36 ||
        memcmp(joint_to_part, pichu_parts_table.joint_to_part, fighter_joint_count) ||
        memcmp(part_to_joint, pichu_parts_table.part_to_joint, 0x36))
        native_fail("Pichu typed parts maps disagree with PlCo");
    for (unsigned i = 0; i < fighter_joint_count; ++i)
        if (joint_to_part[i] != 0xff && joint_to_part[i] >= 0x36)
            native_fail("Pichu joint-to-part map outside bounds");
    for (unsigned i = 0; i < 0x36; ++i)
        if (part_to_joint[i] != 0xff && part_to_joint[i] >= fighter_joint_count)
            native_fail("Pichu part-to-joint map outside costume tree");
    for (unsigned i = 0; i < sizeof(required) / sizeof(required[0]); ++i)
        if (part_to_joint[required[i]] == 0xff ||
            part_to_joint[required[i]] >= fighter_joint_count)
            native_fail("Pichu required gameplay bone is unmapped");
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

/* Retain every relocated ftData pointer as an asset-backed address. Convert
 * the scalar blocks consumed next by ftCo_800D0FA0 into native word order.
 * Opaque records remain inaccessible until their own typed conversion. */
void native_scene_character_prepare(const uint8_t* body, uint32_t size,
                                    uint32_t public_offset,
                                    uint32_t relocation_mask,
                                    const uint32_t targets[24])
{
    if (!body || !targets || size<96 || size>0x40000 || public_offset>size-96 ||
        relocation_mask != (((1u << 24) - 1u) ^ (1u << 10)))
        native_fail("invalid PlPc fighter root bounds");
    character_body_size=size;
    for (unsigned i = 0; i < 24; ++i) {
        uint32_t source = read_be32(body + public_offset + i * 4);
        void* pointer = NULL;
        if (source != targets[i] ||
            (!(relocation_mask & (1u << i)) && source != 0) ||
            ((relocation_mask & (1u << i)) && source >= size))
            native_fail("PlPc fighter pointer slot disagrees with source body");
        if (relocation_mask & (1u << i)) pointer = (void*) (body + source);
        memcpy((uint8_t*) &pichu_data + i * sizeof(void*), &pointer,
               sizeof(pointer));
    }
    if (targets[0] > size - sizeof(pichu_attrs) ||
        targets[16] > size - sizeof(pichu_pickup) ||
        targets[20] > size - sizeof(pichu_vec2))
        native_fail("PlPc typed fighter field outside archive body");
    for (unsigned i = 0; i < (sizeof(pichu_attrs) - 4) / 4; ++i) {
        uint32_t word = read_be32(body + targets[0] + i * 4);
        memcpy((uint8_t*) &pichu_attrs + i * 4, &word, 4);
    }
    memcpy((uint8_t*) &pichu_attrs + 0x180,
           body + targets[0] + 0x180, 4);
    for (unsigned i = 0; i < sizeof(pichu_pickup) / 4; ++i) {
        uint32_t word = read_be32(body + targets[16] + i * 4);
        memcpy((uint8_t*) &pichu_pickup + i * 4, &word, 4);
    }
    for (unsigned i = 0; i < sizeof(pichu_vec2) / 4; ++i) {
        uint32_t word = read_be32(body + targets[20] + i * 4);
        memcpy((uint8_t*) &pichu_vec2 + i * 4, &word, 4);
    }
    if (!isfinite(pichu_attrs.model_scaling) ||
        !(pichu_attrs.model_scaling > 0.f) ||
        !(pichu_attrs.ground_friction > 0.f))
        native_fail("invalid typed PlPc fighter attributes");
    pichu_data.x0 = &pichu_attrs;
    /* The archive holds 8-byte PPC rows, while host WaitStruct contains a
     * pointer union. Reuse the already decoded package table after checking
     * the original bytes; never dereference relocated archive bytes as host
     * WaitStructs when the first idle variation becomes due. */
    {
        extern WaitStruct* native_wait_choice_table(void);
        WaitStruct* choices = native_wait_choice_table();
        if (!(relocation_mask & (1u << 9)) || targets[9] > size - 32)
            native_fail("Pichu Wait choices outside archive");
        for (unsigned i = 0; ; ++i) {
            if(i>=4 || targets[9]>size-(i+1)*8)native_fail("invalid Wait table terminator");
            if ((u32) choices[i].u.i.x != read_be32(body + targets[9] + i * 8) ||
                (u32) choices[i].u.i.y != read_be32(body + targets[9] + i * 8 + 4))
                native_fail("Pichu Wait choices disagree with typed package");
            if(choices[i].u.i.x==-1)break;
        }
        pichu_data.x24 = choices;
    }
    pichu_data.x40 = &pichu_pickup;
    pichu_data.x50 = &pichu_vec2;
    if(native_integrated_target){
        if(!(relocation_mask&(1u<<21))||targets[21]>size-sizeof(pichu_effect_bones))
            native_fail("Pichu effect bone table outside archive");
        for(unsigned i=0;i<5;++i){
            pichu_effect_bones[i]=(int)read_be32(body+targets[21]+4*i);
            if(pichu_effect_bones[i]<0||pichu_effect_bones[i]>=fighter_joint_count)
                native_fail("invalid Pichu effect bone index");
        }
        pichu_data.x54=pichu_effect_bones;
    }
    if (!(relocation_mask & (1u << 17)) ||
        targets[17] > size - sizeof(pichu_ecb))
        native_fail("Pichu ECB descriptor outside PlPc archive");
    for (unsigned i = 0; i < 6; ++i) {
        uint16_t bone = read_be16(body + targets[17] + i * 2);
        if (bone >= fighter_joint_count)
            native_fail("invalid typed Pichu ECB bone index");
        memcpy((uint8_t*) &pichu_ecb + i * 2, &bone, 2);
    }
    for (unsigned i = 0; i < 4; ++i) {
        uint32_t word = read_be32(body + targets[17] + 12 + i * 4);
        float value;
        memcpy(&value, &word, 4);
        if (!isfinite(value) || (i == 0 ? value < 0.f : value <= 0.f))
            native_fail("invalid typed Pichu ECB or ledge extent");
        memcpy((uint8_t*) &pichu_ecb + 12 + i * 4, &value, 4);
    }
    pichu_data.x44 = &pichu_ecb;
    if(targets[19]>size-56)native_fail("invalid Pichu SFX descriptor");
    memset(&pichu_sfx,0,sizeof(pichu_sfx));
    const unsigned fields[]={4,8,12,16,20,24,36,40,44,48,52};
    int* typed[]={&pichu_sfx.x4,&pichu_sfx.x8,&pichu_sfx.xC,&pichu_sfx.x10,&pichu_sfx.x14,&pichu_sfx.x18,&pichu_sfx.x24,&pichu_sfx.x28,&pichu_sfx.x2C,&pichu_sfx.x30,&pichu_sfx.x34};
    for(unsigned i=0;i<11;++i)*typed[i]=(int)read_be32(body+targets[19]+fields[i]);
    pichu_sfx.smash=(FtSFXArr*)(body+read_be32(body+targets[19]));
    pichu_sfx.x1C=(FtSFXArr*)(body+read_be32(body+targets[19]+28));
    pichu_sfx.x20=(FtSFXArr*)(body+read_be32(body+targets[19]+32));

    pichu_data.x4C_sfx=&pichu_sfx;
    if (!(relocation_mask & (1u << 13)) ||
        !(relocation_mask & (1u << 14)) ||
        targets[13] > size - sizeof(pichu_thrown_hitbox) ||
        targets[14] > size - sizeof(pichu_collision_points))
        native_fail("Pichu thrown/point descriptor outside PlPc archive");
    uint32_t thrown_bone = read_be32(body + targets[13]);
    uint32_t thrown_scale = read_be32(body + targets[13] + 4);
    memcpy(&pichu_thrown_hitbox.x0, &thrown_bone, 4);
    memcpy(&pichu_thrown_hitbox.scale, &thrown_scale, 4);
    if (thrown_bone >= fighter_joint_count || !isfinite(pichu_thrown_hitbox.scale) ||
        pichu_thrown_hitbox.scale <= 0.f)
        native_fail("invalid typed Pichu thrown-hitbox bone or scale");
    for (unsigned i = 0; i < 2; ++i) {
        AbsorbDesc* point = &pichu_collision_points[i];
        for (unsigned word = 0; word < 5; ++word) {
            uint32_t value = read_be32(body + targets[14] + i * 20 + word * 4);
            memcpy((uint8_t*) point + word * 4, &value, 4);
        }
        if (point->x0_bone_id < 0 || point->x0_bone_id >= fighter_joint_count ||
            !isfinite(point->x4_offset.x) || !isfinite(point->x4_offset.y) ||
            !isfinite(point->x4_offset.z) || !isfinite(point->x10_size) || point->x10_size <= 0.f)
            native_fail("invalid typed Pichu collision-point bone or extent");
    }
    pichu_data.x34 = &pichu_thrown_hitbox;
    pichu_data.x38 = pichu_collision_points;
    if(native_setup.fighter==Ft_Kind_Pichu){
    if (targets[1] > size - sizeof(pichu_ext_attrs) ||
        targets[18] > size - 12 || targets[18] + 12 != public_offset)
        native_fail("Pichu extended attribute or article table outside PlPc");
    for (unsigned i = 0; i < sizeof(pichu_ext_attrs) / 4; ++i) {
        uint32_t word = read_be32(body + targets[1] + i * 4);
        memcpy((uint8_t*) &pichu_ext_attrs + i * 4, &word, 4);
    }
    if (pichu_ext_attrs.xDC != 82 ||
        pichu_ext_attrs.specialn_itkind != 91 ||
        pichu_ext_attrs.specialairn_itkind != 92)
        native_fail("Pichu source article kinds changed");
    const ftCollisionBox* height = &pichu_ext_attrs.height_attributes;
    if (!isfinite(height->top) || !isfinite(height->bottom) ||
        !isfinite(height->left.x) || !isfinite(height->left.y) ||
        !isfinite(height->right.x) || !isfinite(height->right.y) ||
        height->top < height->bottom || height->left.x > height->right.x)
        native_fail("invalid typed Pichu height attributes");
    for (unsigned i = 0; i < 3; ++i) {
        uint32_t article = read_be32(body + targets[18] + i * 4);
        if (!article || article >= size)
            native_fail("Pichu article pointer outside PlPc");
        pichu_articles[i] = (void*) (body + article);
        if(i==0&&native_caps.thunder)pichu_articles[i]=native_thunder_article(body,size,article);
        if(i==1&&native_integrated_target)pichu_articles[i]=native_projectile_article(body,size,article);
        if(i==2&&native_caps.grounded_jolt)pichu_articles[i]=native_projectile_linked_article(body,size,article);
    }
    pichu_data.ext_attr = &pichu_ext_attrs;
    special_attribute_size=sizeof(pichu_ext_attrs);
    pichu_data.x48_items = (UNK_T*) pichu_articles;
    }else if(native_setup.fighter==Ft_Kind_Mario){
        if(targets[1]>size-sizeof(mario_ext_attrs)||targets[18]>size-16)
            native_fail("Mario attributes/articles outside archive");
        for(unsigned i=0;i<sizeof(mario_ext_attrs)/4;++i){
            u32 word=read_be32(body+targets[1]+4*i);memcpy((u8*)&mario_ext_attrs+4*i,&word,4);
        }
        pichu_data.ext_attr=&mario_ext_attrs;special_attribute_size=sizeof(mario_ext_attrs);
        for(unsigned i=0;i<4;++i){
            u32 off=read_be32(body+targets[18]+4*i);
            if((i==0||i==2)?(!off||off>=size):off!=0)native_fail("unsupported Mario article table");
            pichu_articles[i]=off?(void*)(body+off):NULL;
        }
        pichu_articles[0]=native_mario_article(body,size,read_be32(body+targets[18]));
        pichu_data.x48_items=(UNK_T*)pichu_articles;
    }else native_fail("unsupported fighter special attribute type");
    if (It_Kind_Kuriboh != 43 ||
        82 - It_Kind_Kuriboh >= 50 ||
        92 - It_Kind_Kuriboh >= 50)
        native_fail("Pichu item registry kind bounds changed");
    memset(pichu_item_registry, 0, sizeof(pichu_item_registry));
    if(!native_integrated_start)it_804D6D38 = pichu_item_registry;
    if (targets[11] > size - 20)
        native_fail("Pichu dynamics record outside PlPc");
    for (unsigned i = 0; i < 20; ++i)
        if (body[targets[11] + i] != 0)
            native_fail("Pichu dynamics source record changed");
    memset(&pichu_dynamics, 0, sizeof(pichu_dynamics));
    pichu_data.x2C = &pichu_dynamics;
    if (targets[12] > size - 8)
        native_fail("Pichu hurtbox descriptor outside PlPc");
    uint32_t hurt_count = read_be32(body + targets[12]);
    uint32_t hurt_records = read_be32(body + targets[12] + 4);
    if (!hurt_count || hurt_count > 14 ||
        hurt_records > size - hurt_count * 40)
        native_fail("Pichu hurtbox source count or bounds changed");
    for (unsigned i = 0; i < hurt_count; ++i) {
        const uint8_t* record = body + hurt_records + i * 40;
        ftHurtboxInit* init = &pichu_hurtbox_inits[i];
        for (unsigned j = 0; j < 10; ++j) {
            uint32_t word = read_be32(record + j * 4);
            memcpy((uint8_t*) init + j * 4, &word, 4);
        }
        /* ftParts_SetupParts installs parts by live JObj traversal index;
         * hurtbox bone IDs use that index, not PlCo semantic part IDs. */
        if ((unsigned) init->bone_idx >= fighter_joint_count ||
            (unsigned) init->height > 2 || init->is_grabbable > 1 ||
            !isfinite(init->a_offset.x) || !isfinite(init->a_offset.y) ||
            !isfinite(init->a_offset.z) || !isfinite(init->b_offset.x) ||
            !isfinite(init->b_offset.y) || !isfinite(init->b_offset.z) ||
            !isfinite(init->scale) || init->scale <= 0.f)
            native_fail("invalid typed Pichu hurtbox record");
    }
    pichu_hurtbox_desc.count = hurt_count;
    pichu_hurtbox_desc.inits = pichu_hurtbox_inits;
    pichu_data.x30 = &pichu_hurtbox_desc;
    uint32_t parts_desc = targets[2];
    if (parts_desc > size - 0x15 ||
        (read_be32(body + parts_desc)<1 || read_be32(body + parts_desc)>4) ||
        read_be32(body + parts_desc + 8) != 2)
        native_fail("Pichu texture part descriptor changed");
    uint32_t vis_offset = read_be32(body + parts_desc + 4);
    uint32_t texture_table = read_be32(body + parts_desc + 12);
    if (vis_offset > size - 64 || texture_table > size - 16)
        native_fail("Pichu texture table outside PlPc");
    pichu_parts_desc.x0.model_num = read_be32(body+parts_desc);
    for (unsigned slot = 0; slot < 4; ++slot) {
        uint32_t lookup = read_be32(body + vis_offset + slot * 4);
        if (!lookup) {
            pichu_vis_table[slot / 4][slot % 4] = NULL;
            continue;
        }
        if (lookup > size - pichu_parts_desc.x0.model_num * 8)
            native_fail("Pichu visibility lookup outside PlPc");
        unsigned alias = slot;
        for (unsigned earlier = 0; earlier < slot; ++earlier)
            if (read_be32(body + vis_offset + earlier * 4) == lookup) {
                alias = earlier;
                break;
            }
        if (alias != slot) {
            pichu_vis_table[slot / 4][slot % 4] =
                pichu_vis_table[alias / 4][alias % 4];
            continue;
        }
        for (unsigned model = 0; model < pichu_parts_desc.x0.model_num; ++model) {
            uint32_t record = lookup + model * 8;
            uint32_t group_count = read_be32(body + record);
            uint32_t temp = read_be32(body + record + 4);
            if (group_count > 1 || (!group_count && temp) ||
                (group_count && temp > size - 8))
                native_fail("Pichu visibility group layout changed");
            pichu_vis_lookup[slot][model].x0 = group_count;
            if (group_count) {
                uint32_t index_count = read_be32(body + temp);
                uint32_t indices = read_be32(body + temp + 4);
                if (!index_count || index_count > 55 ||
                    indices > size - index_count)
                    native_fail("Pichu visibility indices outside PlPc");
                for (unsigned j = 0; j < index_count; ++j)
                    if (body[indices + j] >= (slot % 4 == 2 ? 32 : 124))
                        native_fail("Pichu visibility DObj index outside allocation");
                pichu_vis_temps[slot][model].x0 = index_count;
                pichu_vis_temps[slot][model].x4 = (u8*) body + indices;
                pichu_vis_lookup[slot][model].x4 =
                    &pichu_vis_temps[slot][model];
            } else {
                pichu_vis_lookup[slot][model].x4 = NULL;
            }
        }
        pichu_vis_table[slot / 4][slot % 4] = pichu_vis_lookup[slot];
    }
    pichu_parts_desc.x0.vis_table = pichu_vis_table;
    pichu_parts_desc.x8.x8 = 2;
    for (unsigned i = 0; i < 1; ++i) {
        uint32_t indices = read_be32(body + texture_table + 4 * i);
        if (indices > size - 4)
            native_fail("Pichu texture index outside PlPc");
        pichu_texture_indices[i][0] = read_be16(body + indices);
        pichu_texture_indices[i][1] = read_be16(body + indices + 2);
        pichu_texture_index_table[i] = pichu_texture_indices[i];
    }
    pichu_parts_desc.x8.xC = pichu_texture_index_table;
    memcpy(&pichu_parts_desc.x10, body + parts_desc + 0x10, 5);
    pichu_data.x8 = &pichu_parts_desc;
    fighter_motion_count=ftData_Table_Unk0[native_setup.fighter].count;
    if (!fighter_motion_count || fighter_motion_count>512 ||
        targets[3] > size - fighter_motion_count * 24)
        native_fail("Pichu motion table source count or bounds changed");
    for (unsigned i = 0; i < fighter_motion_count; ++i) {
        const uint8_t* record = body + targets[3] + i * 24;
        uint32_t symbol = read_be32(record);
        uint32_t command = read_be32(record + 12);
        Fighter_WaitAnimData* row = &pichu_motion_rows[i];
        if ((symbol && symbol >= size) || !command || command >= size ||
            read_be32(record + 20) != 0)
            native_fail("Pichu motion row pointer outside PlPc");
        row->x0 = symbol ? (char*) (body + symbol) : NULL;
        row->x4 = (s32) read_be32(record + 4);
        row->x8 = (s32) read_be32(record + 8);
        row->xC = (CmdUnion*) (body + command);
        row->x10_animCurrFlags = (s32) read_be32(record + 16);
        row->x14 = 0;
        if (row->x8 < 0 || row->x8 > 0x8000 || row->x4 < 0)
            native_fail("invalid typed Pichu figatree row");
    }
    pichu_data.xC = pichu_motion_rows;
    uint32_t fall_command_offset = read_be32(body + targets[3] + 20 * 24 + 12);
    if (fall_command_offset > size - 4 || read_be32(body + fall_command_offset))
        native_fail("unsupported typed Pichu Fall command");
    memset(&initial_Fall_command, 0, sizeof(initial_Fall_command));
    initial_Fall_command.Command_00.code = 0;
    pichu_motion_rows[ftCo_SM_Fall].xC = &initial_Fall_command;
    unsigned metal_count = 0;
    collect_metal_joints(body, size, targets[23], &metal_count);
    if (metal_count != fighter_joint_count)
        native_fail("Pichu metal joint count changed");
    pichu_archive.data = (uint8_t*) body;
    pichu_archive.name = native_fighter_assets()->archive;
    if (ftData_OnLoad[native_setup.fighter] ||
        ftData_OnDeath[native_setup.fighter] ||
        ftData_OnAbsorb[native_setup.fighter] ||
        ftData_OnUserDataRemove[native_setup.fighter])
        native_fail("Pichu callback table already initialized");
    ftData_OnLoad[native_setup.fighter] = native_scene_pichu_onload_boundary;
    ftData_OnDeath[native_setup.fighter] = native_scene_pichu_ondeath_callback;
    if(!targets[22]||targets[22]>size-sizeof(pichu_ik))native_fail("Pichu IK descriptor outside archive or root changed");
    memcpy(&pichu_ik,body+targets[22],sizeof(pichu_ik));
    for(unsigned i=0;i<3;++i){unsigned offset=i==0?4:(i==1?12:24);uint32_t word=read_be32(body+targets[22]+offset);memcpy((uint8_t*)&pichu_ik+offset,&word,4);}
    if(pichu_ik.x0>=fighter_joint_count||pichu_ik.x1>=fighter_joint_count||pichu_ik.x8>=fighter_joint_count||pichu_ik.x9>=fighter_joint_count||pichu_ik.x10>=fighter_joint_count||pichu_ik.x11>=fighter_joint_count||
       !isfinite(pichu_ik.x4)||!isfinite(pichu_ik.xC)||!isfinite(pichu_ik.x18)||pichu_ik.x4<=0||pichu_ik.xC<=0||pichu_ik.x18<=0)
        native_fail("invalid Pichu IK bone or length");
    pichu_data.x58=&pichu_ik;
    pichu_ready = true;
}

void native_scene_motion_prepare(const uint8_t* body, uint32_t size)
{
    unsigned nonzero = 0;
    if (!pichu_ready || !body || !size || size>8*1024*1024)
        native_fail("invalid Pichu AJ motion archive size");
    for (unsigned i = 0; i < fighter_motion_count; ++i) {
        Fighter_WaitAnimData* row = &pichu_motion_rows[i];
        if (row->x8) {
            if ((uint32_t) row->x4 > size - (uint32_t) row->x8)
                native_fail("Pichu figatree outside AJ archive");
            ++nonzero;
        }
    }
    if (!nonzero)
        native_fail("Pichu nonzero figatree count changed");
    motion_archive_body = body;
    motion_archive_size = size;
    motion_archive_ready = true;
}

/* The source helper casts a 24-byte GameCube row to ftData_80085FD4_ret.
 * Those two C layouts diverge on x86-64. Return the already typed row for
 * Pichu's five startup IDs while original ftData_80085E50 runs unchanged
 * apart from this pointer-width access. */
Fighter_WaitAnimData* native_scene_motion_row(Fighter* fp, int msid)
{
    bool active_blend = initial_Fall_transition_count &&
        (native_integrated_failure || (native_integrated_target && msid == ftCo_SM_FallF));
    if (active_blend) {
        supported_motion_slot(msid);
        if (startup_motion_parse_count != 5)
            native_fail("unsupported active Fall blend lookup order");
    }
    if (!motion_archive_ready || !fp || fp->kind != native_setup.fighter ||
        fp->ft_data != &pichu_data || fp->x24 != pichu_motion_rows ||
        (!active_blend && (startup_motion_lookup_count >= 5 ||
        msid != startup_motion_ids[startup_motion_lookup_count])))
        native_fail("Pichu startup motion row dispatch changed");
    Fighter_WaitAnimData* row = &pichu_motion_rows[msid];
    if (!row->x0 || !row->x8 || row->x4 < 0 ||
        (uint32_t) row->x4 > motion_archive_size - (uint32_t) row->x8 ||
        row->x14 != (uintptr_t) (motion_archive_body + row->x4) ||
        row->x14 < 0x80000000UL)
        native_fail("Pichu startup motion source row changed");
    startup_motion_active_msid = msid;
    if (!active_blend) ++startup_motion_lookup_count;
    return row;
}

/* The original ftAnim blend tail reads only the row's two motion bits.
 * Transport the typed pointer-width row into its distinct return layout. */
struct ftData_80085FD4_ret* ftData_80085FD4(Fighter* fp, FtMotionId msid)
{
    static struct ftData_80085FD4_ret result;
    if (!native_integrated_target || msid != ftCo_SM_FallF ||
        !fp || fp->motion_id != ftCo_MS_Fall || fp->ft_data != &pichu_data)
        native_fail("unsupported original Fall blend flag lookup");
    Fighter_WaitAnimData* row = &pichu_motion_rows[msid];
    if ((u32)row->x10_animCurrFlags != (0x40000000u|native_setup.fighter))
        native_fail("unsupported original FallF flags");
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
    if(native_integrated_landing&&initial_Fall_transition_count){
        supported_motion_slot(msid);
        if(fp->ft_data!=&pichu_data||fp->x24!=pichu_motion_rows||startup_motion_parse_count!=5)
            native_fail("invalid integrated motion row lookup");
        startup_motion_active_msid=msid;return &pichu_motion_rows[msid];
    }
    if (!motion_archive_ready || !fp || fp->kind != native_setup.fighter ||
        fp->ft_data != &pichu_data || fp->x24 != pichu_motion_rows ||
        msid != ftCo_SM_Fall || startup_motion_parse_count != 5 ||
        initial_Fall_parse_count || pichu_initial_Fall_dynamics != 1)
        native_fail("unsupported Pichu Fall transition motion lookup");
    startup_motion_active_msid = msid;
    return &pichu_motion_rows[msid];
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
    int id=startup_motion_active_msid;
    s8* node_data=id==20?initial_Fall_nodes:landing_wait_nodes[supported_motion_slot(id)];
    FigaTrack* track_data=id==20?initial_Fall_tracks:landing_wait_tracks[supported_motion_slot(id)];
    unsigned expected=(id>=7&&id<=9)?100:(id==316||id==317)?127:(id==69||id==70||id==71||id==74)?122:(id==296||id==295)?123:(id==10||id==12)?119:(id==35||id==15)?210:((id==16||id==18||id==19)?117:((id==20||id==21)?113:107));
    const uint8_t* body = bytes + 32;
    uint32_t nodes = read_be32(tree + 12);
    uint32_t tracks = read_be32(tree + 16);
    unsigned total = 0;
    if (data_size < fighter_joint_count+1 ||
        nodes > data_size - fighter_joint_count-1)
        native_fail("invalid Pichu Fall node graph bounds");
    for (unsigned i = 0; i < fighter_joint_count; ++i) {
        if (body[nodes + i] > 127)
            native_fail("invalid Pichu Fall node graph count");
        node_data[i] = body[nodes + i];
        total += body[nodes + i];
    }
    if (body[nodes + fighter_joint_count] != 255 || (native_setup.fighter==Ft_Kind_Pichu&&total != expected) || total>512 ||
        data_size < total * 12 || tracks > data_size - total * 12)
        native_fail("invalid Pichu Fall node graph or track total");
    node_data[fighter_joint_count] = -1;
    for (unsigned i = 0; i < total; ++i) {
        uint32_t slot = tracks + i * 12;
        const uint8_t* entry = body + slot;
        unsigned length = (unsigned) entry[0] << 8 | entry[1];
        unsigned start = (unsigned) entry[2] << 8 | entry[3];
        unsigned channel = entry[4];
        uint32_t stream = read_be32(entry + 8);
        if (!motion_relocation(bytes, data_size, relocations, slot + 8) ||
            !length || start > 32767 || !channel || channel > 12 || channel == 4 ||
            stream > data_size || length > data_size - stream)
            native_fail("invalid Pichu Fall track descriptor");
        validate_stream(body + stream, length, entry[5], entry[6]);
        track_data[i] = (FigaTrack) {
            .length = length, .startframe = start, .obj_type = channel,
            .frac_value = entry[5], .frac_slope = entry[6],
            .ad_head = (u8*) body + stream
        };
    }
    supported_motion_tree(id)->nodes=node_data;
    supported_motion_tree(id)->tracks=track_data;
}

/* Decode the real copied PlPcAJ DAT header and selected public FigaTree.
 * Inline2's five duration lookups type only headers. Initial Fall additionally
 * types its complete node/track graph, retaining stream bytes in x59C. */
s32 HSD_ArchiveParse(HSD_Archive* archive, u8* bytes, size_t size)
{
    int slot = -1;
    bool is_Fall = startup_motion_active_msid == ftCo_SM_Fall;
    bool is_landing=native_integrated_landing&&initial_Fall_transition_count;
    if(is_landing)supported_motion_slot(startup_motion_active_msid);
    if (!archive || !bytes || (!is_landing && (is_Fall ?
            (startup_motion_parse_count != 5 || initial_Fall_parse_count) :
            (startup_motion_parse_count >= 5 || startup_motion_active_msid !=
             startup_motion_ids[startup_motion_parse_count]))))
        native_fail("unsupported scene motion archive parse");
    for (unsigned i = 0; i < 5; ++i)
        if (startup_motion_ids[i] == startup_motion_active_msid)
            slot = (int) i;
    if (slot < 0 && !is_Fall && !is_landing)
        native_fail("Pichu startup motion ID changed");
    Fighter_WaitAnimData* row =
        &pichu_motion_rows[startup_motion_active_msid];
    const uint8_t* source = motion_archive_body + row->x4;
    if (size != (size_t) row->x8 || size < 64 || size > 0x8000 ||
        memcmp(bytes, source, size) || read_be32(bytes) != size)
        native_fail("Pichu copied AJ segment disagrees with source");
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
        native_fail("Pichu AJ archive header changed");
    uint32_t tree_offset = read_be32(bytes + public_slot);
    uint32_t name_offset = read_be32(bytes + public_slot + 4);
    size_t string_slot = public_slot + 8u + name_offset;
    if (string_slot >= size ||
        !memchr(bytes + string_slot, 0, size - string_slot) ||
        strcmp((char*) bytes + string_slot, row->x0))
        native_fail("Pichu AJ public symbol changed");
    const uint8_t* tree = bytes + 32 + tree_offset;
    bool node_reloc = false, track_reloc = false;
    for (uint32_t i = 0; i < relocation_count; ++i) {
        uint32_t offset = read_be32(bytes + 32 + data_size + i * 4);
        if (offset > data_size - 4)
            native_fail("Pichu AJ relocation slot outside body");
        node_reloc |= offset == tree_offset + 12;
        track_reloc |= offset == tree_offset + 16;
    }
    uint32_t frames_bits = read_be32(tree + 8);
    float frames;
    memcpy(&frames, &frames_bits, 4);
    if (!node_reloc || !track_reloc ||
        read_be32(tree) != 1 || read_be32(tree + 4) != 0 ||
        !isfinite(frames) || frames <= 0.f || frames > 1000.f ||
        read_be32(tree + 12) >= data_size ||
        read_be32(tree + 16) >= data_size)
        native_fail("Pichu AJ FigaTree header changed");
    FigaTree* typed = (is_Fall||is_landing) ? supported_motion_tree(startup_motion_active_msid) : &startup_motion_trees[slot];
    typed->type = 1;
    typed->flags = 0;
    typed->frames = frames;
    typed->nodes = NULL;
    typed->tracks = NULL;
    if (is_Fall||is_landing) {
        float expected_frames=(startup_motion_active_msid>=7&&startup_motion_active_msid<=9)?30.f:startup_motion_active_msid==316?18.f:startup_motion_active_msid==317?10.f:startup_motion_active_msid==71?28.f:startup_motion_active_msid==69?40.f:(startup_motion_active_msid==18||startup_motion_active_msid==70)?60.f:startup_motion_active_msid==19?70.f:(startup_motion_active_msid==296||startup_motion_active_msid==295)?58.f:startup_motion_active_msid==12?23.f:startup_motion_active_msid==10?12.f:(is_Fall||startup_motion_active_msid==21)?8.f:((startup_motion_active_msid==35||startup_motion_active_msid==15||startup_motion_active_msid==74)?30.f:(startup_motion_active_msid==16?45.f:(startup_motion_active_msid==2?180.f:(startup_motion_active_msid==3?160.f:220.f))));
        if (native_setup.fighter==Ft_Kind_Pichu && frames != expected_frames)
            native_fail("Pichu Fall animation duration changed");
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
    if (is_Fall) ++initial_Fall_parse_count;
    else if(!is_landing) ++startup_motion_parse_count;
    return 0;
}

void* native_course_archive_public(HSD_Archive*,const char*);
bool native_course_archive_owns(HSD_Archive*);
void* HSD_ArchiveGetPublicAddress(HSD_Archive* archive, const char* name)
{
    if(native_course_archive_owns(archive))return native_course_archive_public(archive,name);
    if (!archive || !name || !archive->top_ptr || !archive->name ||
        !startup_motion_parse_count ||
        strcmp(name, archive->name) ||
        (!native_integrated_landing || !initial_Fall_transition_count) && (startup_motion_active_msid == ftCo_SM_Fall ?
            (initial_Fall_parse_count != 1 || archive->top_ptr != &initial_Fall_tree) :
            startup_motion_active_msid !=
             startup_motion_ids[startup_motion_parse_count - 1]))
        native_fail("Pichu AJ public address lookup changed");
    return archive->top_ptr;
}

bool lbFile_800168A0(int heap, const char* filename, void** dst, size_t* size)
{
    if (!motion_archive_ready || heap != 1 || !filename ||
        strcmp(filename, native_fighter_assets()->motion_archive) || !dst || !size)
        native_fail("unsupported scene motion file request");
    *dst = (void*) motion_archive_body;
    *size = motion_archive_size;
    return true;
}

/* Source ftAnim_80070200 writes this count/pointer before enumerating DObj
 * TObjs and setting their AObj rates. The typed costume has no DObjs, and
 * texture playback is output-only for this Pichu startup slice. */
void native_scene_texture_init(Fighter* fp, struct ftData_x8_x8* desc,
                               CostumeTObjList* tobj_list, DObjList* dobj_list)
{
    if (!fp || !desc || !tobj_list || !dobj_list ||
        desc != &pichu_parts_desc.x8 || desc->x8 != 2 ||
        dobj_list->count != 0 || fp->costume_id != 0 ||
        desc->xC[0] != pichu_texture_indices[0])
        native_fail("Pichu texture output boundary changed");
    tobj_list->n_costume_tobjs = desc->x8;
    tobj_list->x5D0 = desc->xC[0];
    tobj_list->costume_tobjs[0] = NULL;
    tobj_list->costume_tobjs[1] = NULL;
}

void native_scene_costume_prepare(const uint8_t* body, uint32_t size,
                                 uint32_t joint_root,
                                 uint32_t matanim_root,
                                 const uint32_t* offsets, HSD_Joint* joints,
                                 uint32_t count)
{
    if (!body || !offsets || !joints || size<64 || count != fighter_joint_count ||
        offsets[0] != joint_root || matanim_root > size - 12)
        native_fail("invalid Pichu default costume archive roots");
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
            native_fail("Pichu costume joint descriptor disagrees with archive");
        uint32_t display=read_be32(body+offset+16);
        if((display&&((display&3)||display>size-16)) ||
           (native_setup.fighter==Ft_Kind_Pichu && display!=(i==0?0x8b4c:0)))
            native_fail("Pichu costume display-reference pattern changed");
        uint32_t child = joint->child ? offsets[joint->child - joints] : 0;
        uint32_t next = joint->next ? offsets[joint->next - joints] : 0;
        if (read_be32(body + offset + 8) != child ||
            read_be32(body + offset + 12) != next)
            native_fail("Pichu costume joint topology disagrees with archive");
        for (unsigned k = 0; k < 9; ++k) {
            uint32_t host_bits;
            memcpy(&host_bits, &values[k], 4);
            if (read_be32(body + offset + 20 + k * 4) != host_bits)
                native_fail("Pichu costume joint transform disagrees with archive");
        }
    }
    if (read_be32(body + matanim_root) >= size ||
        read_be32(body + matanim_root + 4) != 0 ||
        read_be32(body + matanim_root + 8) >= size)
        native_fail("invalid Pichu material animation symbol");
    costume_joint = joints;
    if (matanim_root > size - fighter_joint_count * 12)
        native_fail("Pichu material animation tree outside costume archive");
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
            native_fail("Pichu material animation topology changed");
        costume_matanim_joints[i].child = joint->child ?
            &costume_matanim_joints[joint->child - joints] : NULL;
        costume_matanim_joints[i].next = joint->next ?
            &costume_matanim_joints[joint->next - joints] : NULL;
        u32 material=read_be32(body+slot+8);
        costume_matanim_joints[i].matanim = material?(HSD_MatAnim*)(body+material):NULL;
    }
    costume_matanim_opaque = costume_matanim_joints;
    costume_archive.data = (uint8_t*) body;
    costume_archive.name = native_fighter_assets()->costume_archive;
    costume_ready = true;
}

/* The typed costume descriptors deliberately omit every DObj display tree.
 * PObj default-class selection only affects display object construction. */
void ftPartsPObjSetDefaultClass(void) {}
void ftPartsPObjClearDefaultClass(void) {}

static void verify_loaded_costume_joint(HSD_JObj* runtime, HSD_Joint* source,
                                        unsigned* count)
{
    if (!runtime || !source || ++*count > fighter_joint_count || runtime->u.dobj ||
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
        native_fail("loaded Pichu costume JObj disagrees with PlPcNr");
    if (source->child)
        verify_loaded_costume_joint(runtime->child, source->child, count);
    if (source->next)
        verify_loaded_costume_joint(runtime->next, source->next, count);
}

static void verify_bound_part_tree(Fighter* fp, HSD_JObj* runtime,
                                   HSD_Joint* source, unsigned depth,
                                   unsigned* index)
{
    while (runtime || source) {
        unsigned i = *index;
        struct FighterBone* bone;
        struct FighterBone expected_flags = { 0 };
        if (!runtime || !source || i >= fighter_joint_count || depth >= fighter_joint_count ||
            (runtime->flags & JOBJ_INSTANCE) ||
            runtime->id != (HSD_IDKey) source)
            native_fail("Pichu bound part tree disagrees with costume source");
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
            native_fail("Pichu bound part flags or depth changed");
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
    if (!costume_ready || !jobj || !costume_joint ||
        fp->gobj->obj_kind != HSD_GObj_JObjKind)
        native_fail("Pichu costume JObj load preconditions changed");
    verify_loaded_costume_joint(jobj, costume_joint, &count);
    if (count != fighter_joint_count)
        native_fail("Pichu costume JObj traversal count changed");
    if (jobj->object.parent.class_info != HSD_CLASS_INFO(&ftJObj) ||
        HSD_JOBJ_METHOD(jobj)->make_pmtx != ftParts_JObjMakePositionMtx)
        native_fail("Pichu root did not acquire original ftJObj class");
    translated = jobj->child && jobj->child->child ?
        jobj->child->child : NULL;
    if (!translated || translated->id != (HSD_IDKey) &costume_joint[2])
        native_fail("Pichu translated costume joint identity changed");
    HSD_JObjSetupMatrix(translated);
    if (translated->mtx[0][3] != 0.f ||
        translated->mtx[1][3] != costume_joint[2].position.y ||
        translated->mtx[2][3] != 0.f)
        native_fail("Pichu translated costume joint matrix changed");
    /* Fighter_80068E64 has not run yet. Exercise the installed method under
     * the Target Test's eventual z scale of 1 without persisting that state. */
    saved_current = HSD_GObj_804D7814;
    saved_scale_z = fp->x34_scale.z;
    if (saved_scale_z != 0.f)
        native_fail("Pichu pre-scale host allocation changed");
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
        native_fail("Pichu ftJObj position matrix changed");
    if (!fp->x59C || !fp->x5A0 || fp->x59C == fp->x5A0 ||
        fighter_x59C_alloc_data.size != 0x8000 || fp->x58C != fighter_motion_count ||
        ftData_Table_Unk0[native_setup.fighter].data != motion_archive_body ||
        pichu_data.xC != pichu_motion_rows)
        native_fail("Pichu motion allocation or archive binding changed");
    for (unsigned i = 0; i < fighter_motion_count; ++i) {
        Fighter_WaitAnimData* row = &pichu_motion_rows[i];
        uintptr_t expected = row->x8 ?
            (uintptr_t) (motion_archive_body + row->x4) : 0;
        if (row->x14 != expected)
            native_fail("Pichu figatree pointer repair changed");
    }
    if (!fp->parts || !fp->dobj_list.data ||
        fp->parts == (void*) fp->dobj_list.data ||
        fighter_parts_alloc_data.size !=
            MAX_FT_PARTS * sizeof(struct FighterBone) ||
        fighter_dobj_list_alloc_data.size !=
            (0x1f0 / 4) * sizeof(HSD_DObj*) ||
        ftPartsTable[native_setup.fighter] != &pichu_parts_table)
        native_fail("Pichu part allocation or table binding changed");
    count = 0;
    verify_bound_part_tree(fp, jobj, costume_joint, 0, &count);
    if (count != fighter_joint_count || fp->dobj_list.count != 0)
        native_fail("Pichu typed part traversal or display omission changed");
    native_scene_original_ftAnim_80070308(gobj);
    if (fp->tobj_list.n_costume_tobjs != 2 ||
        fp->tobj_list.x5D0 != pichu_texture_indices[0])
        native_fail("Pichu texture metadata state changed");
    for (unsigned i = 0; i < fighter_joint_count; ++i)
        if (!fp->parts[i].joint || fp->parts[i].joint->aobj)
            native_fail("Pichu startup unexpectedly installed joint animation");
    return;
}

/* ft_800C85B8's first source loop registers overlay descriptor IDs against
 * the already bound gameplay JObjs. Keep those aliases. Its second loop only
 * loads overlay DObjs/MObjs and sets display flags; typed costume/metal
 * display descriptors are deliberately omitted for this Pichu slice. */
void ft_800C85B8(Fighter_GObj* gobj)
{
    Fighter* fp = gobj ? GET_FIGHTER(gobj) : NULL;
    if (!pichu_ready || !fp || fp->kind != native_setup.fighter ||
        fp->ft_data != &pichu_data || !fp->parts || !fp->x203C.data ||
        fighter_x2040_alloc_data.size != 32 * sizeof(HSD_DObj*) ||
        fp->ft_data->x5C !=
            (HSD_Joint*) (pichu_archive.data + pichu_metal_offsets[0]))
        native_fail("Pichu metal overlay allocation or source changed");
    for (unsigned i = 0; i < fighter_joint_count; ++i) {
        HSD_IDKey id =
            (HSD_IDKey) (pichu_archive.data + pichu_metal_offsets[i]);
        if (ftParts_8007506C(fp->kind, i) || !fp->parts[i].joint)
            native_fail("Pichu metal overlay part mapping changed");
        HSD_IDInsertToTable(NULL, id, fp->parts[i].joint);
        if (HSD_IDGetData(id, NULL) != fp->parts[i].joint)
            native_fail("Pichu metal overlay ID registration changed");
    }
    /* Original second loop would load the one root metal DObj and set
     * flags2_b5/b6. No Pichu gameplay reader of x203C or those flags is
     * present in the linked startup/neutral slice. */
    fp->x203C.count = 0;
}

static Fighter* visibility_fighter;
static unsigned visibility_calls;

/* The original helper walks raw DObj indices solely to set render flags,
 * then clears this fighter visibility dirty bit. The typed display lists
 * have count zero, so retain the state transition and validate every typed
 * lookup/index against the allocated list capacity. */
void ftParts_80074D7C(FtPartsVis* vis, int idx, DObjList* list)
{
    Fighter* fp = visibility_fighter;
    if (!fp || vis != &fp->x5AC || idx < 0 || idx >= 5 ||
        list != (idx == 2 ? &fp->x203C : &fp->dobj_list) ||
        list->count != 0 || !list->data || vis->model_num != pichu_parts_desc.x0.model_num)
        native_fail("Pichu visibility output boundary changed");
    visibility_calls |= 1u << idx;
    if (vis->xC[idx] && vis->cleared[idx]) {
        for (unsigned model = 0; model < pichu_parts_desc.x0.model_num; ++model) {
            FtPartsVisLookup* row = &vis->xC[idx][model];
            if (row->x0 < 0 || row->x0 > 1 ||
                (row->x0 && (!row->x4 || row->x4->x0 <= 0 ||
                             row->x4->x0 > 55 || !row->x4->x4)))
                native_fail("Pichu visibility typed lookup changed");
            for (int group = 0; group < row->x0; ++group)
                for (int j = 0; j < row->x4[group].x0; ++j)
                    if (row->x4[group].x4[j] >= (idx == 2 ? 32 : 124))
                        native_fail("Pichu visibility DObj index changed");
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
        fp->tobj_list.n_costume_tobjs != 2)
        native_fail("Pichu post-animation fighter state changed");
    for (unsigned i = 0; i < fighter_joint_count; ++i) {
        HSD_IDKey id =
            (HSD_IDKey) (pichu_archive.data + pichu_metal_offsets[i]);
        if (HSD_IDGetData(id, NULL) != fp->parts[i].joint)
            native_fail("Pichu metal overlay ID alias lost");
    }
    visibility_fighter = fp;
    visibility_calls = 0;
    native_scene_original_ftParts_800749CC(gobj);
    visibility_fighter = NULL;
    if (visibility_calls != 0x1f || fp->x5AC.model_num != pichu_parts_desc.x0.model_num ||
        fp->x221D_b2)
        native_fail("Pichu visibility source calls or model count changed");
    for (unsigned idx = 0; idx < 5; ++idx) {
        if (fp->x5AC.xC[idx] != (idx < 4 ?
             pichu_vis_table[0][idx] : NULL) ||
            !!fp->x5AC.cleared[idx] != (idx >= 3))
            native_fail("Pichu visibility lookup or dirty bit changed");
    }
    for (unsigned i = 0; i < pichu_parts_desc.x0.model_num; ++i)
        if (fp->x5F4_arr[i].prev != -1 || fp->x5F4_arr[i].idx != -1)
            native_fail("Pichu model visibility selections changed");
}

void native_scene_original_ftCo_8009CF84(Fighter*);

/* PlPc's relocated x2C record is 20 zero bytes, with no nested pointer
 * relocations. Execute the original zero-loop branch and check that no live
 * gameplay joint or part state was changed by a nonexistent bone chain. */
void ftCo_8009CF84(Fighter* fp)
{
    unsigned flags[140], part_flags8[140], part_flagsC[140];
    Vec3 translate[140], scale[140];
    Quaternion rotate[140];
    if (!pichu_ready || !fp || fp->ft_data != &pichu_data ||
        fp->ft_data->x2C != &pichu_dynamics ||
        pichu_dynamics.x0.dynamicsNum != 0 ||
        pichu_dynamics.x0.ftDynamicBones != NULL ||
        pichu_dynamics.x4 != 0 || pichu_dynamics.x8 != NULL ||
        pichu_dynamics.x10 != NULL)
        native_fail("Pichu typed dynamics source changed");
    for (unsigned i = 0; i < fighter_joint_count; ++i) {
        HSD_JObj* joint = fp->parts[i].joint;
        if (!joint)
            native_fail("Pichu dynamics live part missing");
        flags[i] = joint->flags;
        part_flags8[i] = fp->parts[i].x8.flags8;
        part_flagsC[i] = fp->parts[i].xC_u.flagsC;
        translate[i] = joint->translate;
        rotate[i] = joint->rotate;
        scale[i] = joint->scale;
    }
    native_scene_original_ftCo_8009CF84(fp);
    if (fp->dynamics_num != 0)
        native_fail("Pichu original zero-dynamics branch changed");
    for (unsigned i = 0; i < fighter_joint_count; ++i) {
        HSD_JObj* joint = fp->parts[i].joint;
        if (flags[i] != joint->flags ||
            part_flags8[i] != fp->parts[i].x8.flags8 ||
            part_flagsC[i] != fp->parts[i].xC_u.flagsC ||
            memcmp(&translate[i], &joint->translate, sizeof(Vec3)) ||
            memcmp(&rotate[i], &joint->rotate, sizeof(Quaternion)) ||
            memcmp(&scale[i], &joint->scale, sizeof(Vec3)))
            native_fail("Pichu zero dynamics changed live joint state");
    }
}

/* ftCo_8009F578 only loads one local LObj from the static node2 light list
 * and stores x588; source x588 consumers are light drawing and teardown.
 * Keep the output-only light absent at this bounded scene boundary. */
void ftCo_8009F578(Fighter* fp)
{
    if (!fp || fp->kind != native_setup.fighter || fp->ft_data != &pichu_data ||
        fp->dynamics_num != 0 || fp->x588 != NULL)
        native_fail("Pichu light output boundary changed");
    fp->x588 = NULL;
}

void native_scene_original_ftColl_8007B320(Fighter_GObj*);

/* Check the source-backed motion state, then execute original hurtbox setup. */
void ftColl_8007B320(Fighter_GObj* gobj)
{
    Fighter* fp = gobj ? GET_FIGHTER(gobj) : NULL;
    if (!fp || fp->kind != native_setup.fighter ||
        startup_motion_lookup_count != 5 ||
        startup_motion_parse_count != 5 ||
        fp->x2EC != startup_motion_trees[0].frames || fp->x2DC != startup_motion_trees[1].frames ||
        fp->x2E0 != startup_motion_trees[2].frames || fp->x2E4 != startup_motion_trees[3].frames ||
        fp->x2E8 != startup_motion_trees[4].frames ||
        fp->x598 != &startup_motion_trees[4] ||
        fp->x5A8 != pichu_motion_rows[0x25].x14)
        native_fail("Pichu startup motion lookup state changed");
    for (unsigned i = 0; i < 5; ++i)
        if (startup_motion_trees[i].type != 1 ||
            startup_motion_trees[i].flags != 0 ||
            !isfinite(startup_motion_trees[i].frames) || startup_motion_trees[i].frames <= 0.f ||
            startup_motion_trees[i].nodes || startup_motion_trees[i].tracks)
            native_fail("Pichu typed startup motion header changed");
    if (fp->ft_data->x30 != &pichu_hurtbox_desc ||
        fp->ft_data->x2C != &pichu_dynamics ||
        pichu_hurtbox_desc.count <= 0 || pichu_dynamics.x4 != 0)
        native_fail("Pichu hurtbox source binding changed");
    for (unsigned i = 0; i < pichu_hurtbox_desc.count; ++i)
        if (fp->parts[pichu_hurtbox_inits[i].bone_idx].joint == NULL)
            native_fail("Pichu hurtbox gameplay bone is unbound");
    native_scene_original_ftColl_8007B320(gobj);
    if (fp->hurt_capsules_len != pichu_hurtbox_desc.count || fp->x166C != 0)
        native_fail("Pichu original hurtbox counts changed");
    for (unsigned i = 0; i < pichu_hurtbox_desc.count; ++i) {
        const ftHurtboxInit* init = &pichu_hurtbox_inits[i];
        const FighterHurtCapsule* hurt = &fp->hurt_capsules[i];
        if (hurt->capsule.bone_idx != init->bone_idx ||
            hurt->height != init->height ||
            hurt->is_grabbable != init->is_grabbable ||
            hurt->capsule.state != HurtCapsule_Enabled ||
            hurt->capsule.bone != fp->parts[init->bone_idx].joint ||
            memcmp(&hurt->capsule.a_offset, &init->a_offset, sizeof(Vec3)) ||
            memcmp(&hurt->capsule.b_offset, &init->b_offset, sizeof(Vec3)) ||
            hurt->capsule.scale != init->scale)
            native_fail("Pichu original hurtbox copy changed");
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
    if (!strcmp(filename, native_fighter_assets()->costume_archive)) {
        void* material_output;
        const char* material_name;
        UnkCostumeStruct* selected =
            &CostumeListsForeachCharacter[native_setup.fighter].costume_list[0];
        HSD_GObj* gobj = HSD_GObjPLinkHead[HSD_GOBJ_PLINK_FIGHTER];
        Fighter* fp = gobj ? GET_FIGHTER(gobj) : NULL;
        va_start(args, symbols);
        public_name = va_arg(args, const char*);
        material_output = va_arg(args, void*);
        material_name = va_arg(args, const char*);
        terminator = va_arg(args, int);
        va_end(args);
        if (!costume_ready || symbols != selected || !fp ||
            fp->kind != native_setup.fighter || fp->costume_id != 0 ||
            player->costume_id != 0 ||
            !public_name || strcmp(public_name, native_fighter_assets()->joint_symbol) ||
            material_output != &selected->x4 || !material_name ||
            strcmp(material_name, native_fighter_assets()->material_symbol) ||
            terminator || selected->joint || selected->x4)
            native_fail("Pichu costume archive request disagrees with source");
        selected->joint = costume_joint;
        selected->x4 = costume_matanim_opaque;
        if (dst) *dst = &costume_archive;
        return true;
    }
    if (!pichu_ready || strcmp(filename, native_fighter_assets()->archive))
        native_fail("unsupported scene character archive request");
    va_start(args, symbols);
    public_name = va_arg(args, const char*);
    terminator = va_arg(args, int);
    va_end(args);
    if (!public_name || strcmp(public_name, native_fighter_assets()->symbol) || terminator ||
        !stage_info.x280[0] || player->pkind != Gm_PKind_Human ||
        player->ckind != native_setup.selection)
        native_fail("Pichu character load preconditions changed");
    if(!Ground_801C2D24(0,&expected))native_fail("missing selected course spawn");
    for (unsigned i = 0; i < PL_MAX_SUB_FIGHTERS; ++i) {
        Vec3* pos = &player->player_poses.byIndex[i];
        if (pos->x != expected.x || pos->y != expected.y || pos->z != expected.z)
            native_fail("original player spawn storage disagrees with GrTPc");
    }
    *(ftData**) symbols = &pichu_data;
    if (dst) *dst = &pichu_archive;
    return true;
}

/* efAsync_LoadSync(7) only installs Pichu's particle data bank. The original
 * body has no fighter, player, course, scheduler, timing, or RNG writes; keep
 * the source-derived index check while omitting this presentation output. */
void efAsync_LoadSync(int index)
{
    HSD_GObj* gobj = HSD_GObjPLinkHead[HSD_GOBJ_PLINK_FIGHTER];
    Fighter* fp = gobj ? GET_FIGHTER(gobj) : NULL;
    if (index != ftData_UnkBytePerCharacter[native_setup.fighter])
        native_fail("unsupported scene effect bank index");
    if (!fp || fp->kind != native_setup.fighter || fp->x2CC != 0 ||
        fp->x2D0 != 0 || fp->x18 != 0x155 ||
        fp->x1C_actionStateList != ftData_MotionStateList ||
        fp->x20_actionStateList != ftData_CharacterStateTables[native_setup.fighter] ||
        fp->x24 != pichu_data.xC || fp->x28 != pichu_data.x10 ||
        fp->x1C_actionStateList[14].anim_id != 2 ||
        !fp->x1C_actionStateList[14].anim_cb ||
        fp->activity_timer.trigger != 254 || fp->x594.x594_s32 != 0 ||
        fp->x21FC_flag.byte != 1 || fp->no_normal_motion)
        native_fail("Pichu fighter action tables or initialization changed");
}

/* The Wait selector shares the original animation/blend path with actions.
 * Its source assignment happens after the dynamics callback, so translate the
 * guest flag word here before the host bitfields are consumed again. */
void native_scene_wait_animation_request(HSD_GObj* gobj,float start,float rate,float blend)
{
    Fighter* fp=GET_FIGHTER(gobj);
    if(fp->motion_id!=ftCo_MS_Wait||fp->anim_id<2||fp->anim_id>4||
       fp->ft_data!=&pichu_data||fp->x590!=supported_motion_tree(fp->anim_id)||
       start||rate!=1.f||blend!=fp->x28[fp->anim_id][0])
        native_fail("unsupported integrated Wait selector animation");
    u32 word=fp->x594.x594_s32;
    if(word!=native_setup.fighter)native_fail("unsupported Wait selector flags");
    fp->x594.x594_s32=0;fp->x594.x0_1.x597_bits=native_setup.fighter;
    ftAnim_8006EBE8(gobj,start,rate,blend);
}
void native_scene_wait_animation_handoff(HSD_GObj* gobj)
{
    Fighter* fp=GET_FIGHTER(gobj);
    if(fp->motion_id!=ftCo_MS_Wait||fp->ft_data!=&pichu_data)
        native_fail("unsupported integrated Wait selector handoff");
    ftAnim_8006EBA4(gobj);
}
