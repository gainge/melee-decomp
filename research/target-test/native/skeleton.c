#include "runtime_setup.h"
#include <native_setup_rows.h>
NativeSetup native_setup;

const NativeFighterAssets* native_fighter_assets_kind(unsigned kind)
{
    for(unsigned i=0;i<sizeof(native_fighter_asset_rows)/sizeof(native_fighter_asset_rows[0]);++i)
        if(native_fighter_asset_rows[i].kind==kind)return &native_fighter_asset_rows[i];
    native_fail("unsupported fighter asset definition");
}
const NativeFighterAssets* native_fighter_assets(void){return native_fighter_assets_kind(native_setup.fighter);}
const NativeCourseAssets* native_course_assets(void)
{
    for(unsigned i=0;i<sizeof(native_course_asset_rows)/sizeof(native_course_asset_rows[0]);++i)
        if(native_course_asset_rows[i].stage==native_setup.stage)return &native_course_asset_rows[i];
    native_fail("unsupported course asset definition");
}
/* Costume-space skeleton component. No fighter or course initialization. */
#include "host.h"
#include "package.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <melee/ft/fighter.h>
#include <melee/ft/ftanim.h>
#include <melee/ft/ftaction.h>
#include <melee/ft/ftparts.h>
#include <melee/ft/ftwaitanim.h>
#include <melee/ft/kinds/ftCommon/ftCo_Wait.h>
#include <melee/ft/kinds/ftCommon/ftCo_Fall.h>
#include <melee/ft/ftcamera.h>
#include <melee/ft/ft_081B.h>
#include <melee/ft/types.h>
#include <melee/lb/lb_00B0.h>
#include <melee/lb/lbanim.h>
#include <melee/pl/player.h>
#include <melee/mp/mpcoll.h>
#include <melee/mp/mplib.h>
#include <melee/mp/mpisland.h>
#include <melee/mp/types.h>
#include <melee/gr/ground.h>
#include <melee/gr/stage.h>
#include <sysdolphin/baselib/robj.h>
#include <sysdolphin/baselib/aobj.h>
#include <sysdolphin/baselib/fobj.h>
#include <sysdolphin/baselib/gobjplink.h>
#include <sysdolphin/baselib/gobjproc.h>
#include <sysdolphin/baselib/id.h>
#include <sysdolphin/baselib/jobj.h>
#include <sysdolphin/baselib/memory.h>
#include <sysdolphin/baselib/mtx.h>
#include <sysdolphin/baselib/random.h>

enum { MAX_JOINTS = 140, MAX_TRACKS = 4096, NONE = UINT32_MAX };
static Fighter* binding;
static HSD_JObj* joints[MAX_JOINTS];
static unsigned joint_count, mapped, tick, matrix_count;
/* Fighter parts: the costume joints plus the parts PlCo reserves for
 * accessory joints (Fighter_804D6540), which have no costume joint. */
static unsigned part_count;
static uint64_t digest = UINT64_C(14695981039346656037);
static bool trace;
static bool fighter_package;
static bool wait_package;
static bool wait_motion_package;
static bool wait_action_package;
static bool wait_part_package;
static bool wait_typed_package;
static bool wait_neutral_package;
static bool wait_stage_package;
static bool animation_only;
static bool transition_probe;
static bool neutral_probe;
static bool scene_start_probe;
static bool route_server, route_server_observe, route_arena;
static bool course_init_probe;
unsigned native_scene_camera_pool_count = 70;
unsigned native_scene_spawn_pose_index = UINT32_MAX;
static bool transition_completed;
static unsigned command_frames, texture_output_commands;
static float player_scale = 1.f, facing = 1.f;
static float common_shield, common_deadzone, common_flatzone_scale;
static int common_magnify_timer, common_magnify_limit, common_magnify_damage;
static float common_nudge[5];
static float common_input[7];
static int common_input_x6fc;
static float common_activity[3];
static float common_tap_jump_threshold;
static int common_tap_jump_window;
static float common_dash_smash_threshold;
static int common_dash_smash_window;
static float common_vertical_smash[4];
static float common_walk_threshold, common_turn_threshold;
static float common_squat_threshold, common_escape_threshold;
static int common_escape_window;
static Vec3 stage_spawn;
static Vec3 stage_semantic[5];
enum { STAGE_MAX_VERTICES=4096, STAGE_MAX_LINES=4096, STAGE_MAX_JOINTS=256 };
static unsigned stage_vertex_count=88, stage_line_count=87, stage_collision_joint_count=12;
static Vec2 stage_vertices[STAGE_MAX_VERTICES];
static MapLine stage_lines[STAGE_MAX_LINES];
static MapJoint stage_joints[STAGE_MAX_JOINTS];
static struct MapLineRange stage_ranges[MapLineGroup_Count];
static int16_t stage_binding_joint[10], stage_binding_tree[10];
static CollVtx stage_runtime_vertices[88];
static CollLine stage_runtime_lines[87];
static CollJoint stage_runtime_joints[12];
static MapCollData stage_runtime_map;
/* A virtual stage (virtual_stage.py): synthetic geometry on a host course,
 * whose map object the BTTVST2 trailer replaces; course.c parses the trailer
 * once the host archive's tables exist. Training data, never evidence. */
static bool stage_virtual;
static const unsigned char *stage_virtual_trailer, *stage_virtual_trailer_end;
extern CollVtx* groundCollVtx;
extern CollLine* groundCollLine;
extern CollJoint* groundCollJoint;
extern CollJoint* jointListStart;
extern CollJoint* jointListEnd;
extern MapCollData* mpLib_804D64B4;
static HSD_Joint stage_desc[21];
static HSD_Joint stage_spawn_desc[2];
static HSD_JObj* stage_spawn_root;
static HSD_AnimJoint stage_anim[21];
static HSD_AObjDesc stage_aobj[21];
static HSD_FObjDesc stage_tracks[32];
static HSD_JObj* stage_model;
static HSD_JObj* stage_wrapper;
static unsigned stage_joint_count;
static ftCo_DatAttrs fighter_attrs;
static ftData_x44_t fighter_ecb_source;
static struct ftData_x8 character_parts;
static u8 joint_to_part[MAX_JOINTS], part_to_joint[0x36];
/* Idle motions are the consecutive ids 2..wait_idle_last named by the
 * fighter's Wait choice table; prepare_wait.py reads at most
 * WAIT_CHOICE_ROWS_MAX rows, so ids stay below WAIT_ID_LIMIT. */
enum { WAIT_CHOICE_ROWS_MAX = 16, WAIT_ID_LIMIT = WAIT_CHOICE_ROWS_MAX + 1 };
static const unsigned char* wait_script_raw[WAIT_ID_LIMIT];
static unsigned wait_script_length[WAIT_ID_LIMIT];
static struct {
    u32 source_offset;
    CmdUnion* typed;
} wait_subroutines[16];
/* wait_choice_count counts table rows including the terminator; zero is a
 * null table (Pikachu), whose only idle motion is Wait1 (id 2).
 * wait_idle_last is the last idle motion id. */
static unsigned wait_subroutine_count, wait_choice_count=4, wait_idle_last=4;
static WaitStruct wait_choices[WAIT_CHOICE_ROWS_MAX];
WaitStruct* native_wait_choice_table(void) { return wait_choice_count ? wait_choices : NULL; }
unsigned native_wait_choice_rows(void) { return wait_choice_count; }
static FigaTree wait_trees[WAIT_ID_LIMIT];
static Fighter_WaitAnimData wait_anim_data[WAIT_ID_LIMIT];
static u8 wait_blend[WAIT_ID_LIMIT][2];
static unsigned wait_callbacks;
static unsigned wait_selections, first_selection_id, last_selection_id;
static uint32_t initial_seed = 1;
static int topology[MAX_JOINTS][3];
extern StaticPlayer player_slots[Gm_Player_NumMax];
void native_target_scene_prepare(void);
void native_course_package(const unsigned char** p, const unsigned char* end);
void native_course_begin(void);
void native_course_integrated_prepare(MapCollData*);
void native_course_virtual_prepare(const unsigned char*, const unsigned char*, const MapCollData*);
void native_course_integrated_finish(void);
void native_target_scene_spawn(void);
#ifdef NATIVE_SCENE_PROBE
void native_scene_plco_prepare(const uint8_t*, uint32_t, uint32_t,
                               const uint32_t[23]);
void native_scene_part_maps_check(const uint8_t*, uint32_t,
                                  const uint8_t*, uint32_t);
void native_scene_part_anims_prepare(const uint32_t[5]);
void native_scene_article_models(uint32_t);
void native_scene_character_prepare(const uint8_t*, uint32_t, uint32_t,
                                    uint32_t, const uint32_t[24]);
void native_scene_costume_prepare(const uint8_t*, uint32_t, uint32_t,
                                  uint32_t, const uint32_t*, HSD_Joint*,
                                  uint32_t);
void native_scene_motion_prepare(const uint8_t*, uint32_t);
void native_scene_sub_fighter_begin(unsigned);
void native_scene_sub_fighter_end(void);
void native_scene_startup_finish(void);
void native_status_prepare(const char*);
void native_integrated_tick_prepare(void);
void native_integrated_tick_run(unsigned);
#endif
#ifndef NATIVE_SCENE_PROBE
void ftCo_Fall_Enter(Fighter_GObj* gobj)
{
    Fighter* fp = gobj->user_data;
    if (fp->coll_data.floor.index != -1 ||
        (fp->coll_data.env_flags & Collide_Edge))
        native_fail("Fall branch disagrees with unbound floor or edge state");
    native_fail("unsupported Fall transition after unbound floor in neutral probe");
}
#endif
extern struct ftData_UnkCallbackPairs0_t {
    HSD_GObjEvent x0;
    void (*x4)(HSD_GObj*, int, float);
} ftData_UnkCallbackPairs0[Ft_Kind_Max];
void __wrap_ftAnim_800704F0(Fighter_GObj* gobj, int index, float frame)
{
    Fighter* fp = GET_FIGHTER(gobj);
    if ((!native_integrated_course && fp != binding) || fp->kind != native_setup.fighter ||
        fp->tobj_list.n_costume_tobjs != (native_integrated_course?native_fighter_texture_count:0) ||
        index < 0 || (unsigned) index >= (native_integrated_course?native_fighter_texture_count:2) || !(frame >= 0.f) || !isfinite(frame))
        native_fail("unsupported Wait texture animation output");
    /* All omitted TObj playback writes are texture/AObj output, with no
     * gameplay or RNG effect; no display objects exist in this headless slice.
     * The kind's texture callback still runs (Kirby's animates a copy hat's
     * textures, and returns without one). Retain the state bit set by the
     * original function for the validated output-only command. */
    if (ftData_UnkCallbackPairs0[fp->kind].x4)
        ftData_UnkCallbackPairs0[fp->kind].x4(gobj, index, frame);
    fp->x221E_b7 = true;
    texture_output_commands++;
}
void __wrap_ftAnim_80070654(Fighter_GObj* gobj)
{
    Fighter* fp=GET_FIGHTER(gobj);
    if(!native_integrated_course||fp->kind!=native_setup.fighter||fp->tobj_list.n_costume_tobjs!=native_fighter_texture_count||fp->dobj_list.count)
        native_fail("unsupported fighter texture reset output");
    for(unsigned i=0;i<native_fighter_texture_count;++i)
        if(fp->tobj_list.costume_tobjs[i])native_fail("unsupported fighter texture reset output");
    /* Original705E0 only requests/animates output TObjs. The kind's reset
     * callback runs as in the original; Original70654 clears this dirty state. */
    if(ftData_UnkCallbackPairs0[fp->kind].x0)ftData_UnkCallbackPairs0[fp->kind].x0(gobj);
    fp->x221E_b7=false;
}
#ifdef NATIVE_TRANSITION_PROBE
extern HSD_JObjInfo ftIntpJObj;
/* The ftData_MotionStateList[14] entry from ftmotionstates.c. Other action
 * states are intentionally unavailable in this one-state probe. */
static MotionState wait_action_states[15] = {
    [14] = {ftCo_SM_Wait1_0, Ft_MF_None,
            (FtMoveId_Default << 24) | (1 << 22) | (1 << 23),
            ftCo_Wait_Anim, ftCo_Wait_IASA, ftCo_Wait_Phys,
            ftCo_Wait_Coll, ftCamera_UpdateCameraBox},
};
void __real_ftAnim_8006EBE8(HSD_GObj*, float, float, float);
void __wrap_ftAnim_8006EBE8(HSD_GObj* gobj, float start,
                              float speed, float blend)
{
    Fighter* fp = GET_FIGHTER(gobj);
    if (fp->x8AC_animSkeleton == NULL || fp->x108_costume_joint == NULL)
        native_fail("unsupported Wait transition blend skeleton");
    if (!fp->ft_data->x8)
        native_fail("unsupported missing fighter character part descriptor");
    __real_ftAnim_8006EBE8(gobj, start, speed, blend);
}
#endif

FigaTree* native_wait_motion(int anim_id)
{
    if (!wait_motion_package || anim_id < 2 || anim_id > (int) wait_idle_last)
        return NULL;
    return &wait_trees[anim_id];
}

void native_record_wait_selection(int anim_id)
{
    if (!wait_selections) first_selection_id = anim_id;
    last_selection_id = anim_id;
    wait_selections++;
}

void native_wait_animation_request(HSD_GObj* gobj, float start,
                                   float rate, float blend)
{
    extern void native_scene_wait_animation_request(HSD_GObj*,float,float,float) __attribute__((weak));
    if(native_integrated_course){
        if(!native_scene_wait_animation_request)native_fail("missing integrated Wait animation request");
        native_scene_wait_animation_request(gobj,start,rate,blend);return;
    }
    Fighter* fp = GET_FIGHTER(gobj);
    if (blend != 0.f)
        native_fail("unsupported blended Wait animation request");
    if (fp != binding || fp->x590 != native_wait_motion(fp->anim_id) ||
        start != 0.f || rate != 1.f)
        native_fail("unsupported Wait animation request");
}

/* The original selector reaches ftAnim_8006EBA4 after choosing a Wait motion.
 * This bounded adapter binds that real motion through the original Figa/JObj
 * routines; command scripts and gameplay callbacks are a later checkpoint. */
void native_wait_animation_handoff(Fighter_GObj* gobj)
{
    extern void native_scene_wait_animation_handoff(HSD_GObj*) __attribute__((weak));
    if(native_integrated_course){
        if(!native_scene_wait_animation_handoff)native_fail("missing integrated Wait animation handoff");
        native_scene_wait_animation_handoff(gobj);return;
    }
    Fighter* fp = GET_FIGHTER(gobj);
    if (fp != binding || fp->x590 != native_wait_motion(fp->anim_id) ||
        (fp->x3E4_fighterCmdScript.x8.u != NULL && !animation_only))
        native_fail("unsupported Wait animation handoff");
    HSD_JObj* root = GET_JOBJ(gobj);
    HSD_JObjRemoveAnimAll(root);
    ftAnim_8006F4C8(fp, false, fp->x590);
    HSD_JObjReqAnimAll(root, 0.f);
}

static int joint_index(HSD_JObj* joint)
{
    if (!joint) return -1;
    for (unsigned i = 0; i < joint_count; i++) if (joints[i] == joint) return i;
    native_fail("loaded joint links outside the skeleton");
    return -1;
}

static float read_float(const unsigned char** p, const unsigned char* end)
{
    uint32_t bits = read_u32(p, end);
    float value;
    memcpy(&value, &bits, 4);
    if (!isfinite(value)) native_fail("nonfinite skeleton value");
    return value;
}

static uint16_t read_u16(const unsigned char** p, const unsigned char* end)
{
    if ((size_t) (end - *p) < 2) native_fail("truncated stage geometry");
    uint16_t value = (uint16_t) (*p)[0] | (uint16_t) (*p)[1] << 8;
    *p += 2;
    return value;
}

static void hash_word(uint32_t word)
{
    for (unsigned b = 0; b < 4; b++) {
        digest ^= (word >> (b * 8)) & 255;
        digest *= UINT64_C(1099511628211);
    }
}

static void map_joint(HSD_JObj* joint, f32** args, s32 relation)
{
    if (mapped >= joint_count) native_fail("joint traversal exceeds descriptor count");
    joints[mapped] = joint;
    binding->parts[mapped].joint = joint;
    binding->parts[mapped].x8.x0.flags_b1 = true;
    mapped++;
}

static void map_stage_joint(HSD_JObj* joint, f32** args, s32 relation)
{
    if (stage_joint_count >= 21)
        native_fail("moving stage JObj traversal exceeds asset count");
    stage_joint_count++;
    if (joint->aobj)
        HSD_AObjSetFlags(joint->aobj, 0x20000000);
}

static void init_stage_collision_runtime(bool bind_moving)
{
    /* mpLibLoad's scale is one for this stage. Build its CollVtx/CollLine/
     * CollJoint records from the typed asset before binding the moving map. */
    groundCollVtx = stage_runtime_vertices;
    groundCollLine = stage_runtime_lines;
    groundCollJoint = stage_runtime_joints;
    unsigned covered[87] = {0};
    for (unsigned group = 0; group < MapLineGroup_Count; group++) {
        for (int i = stage_ranges[group].start;
             i < stage_ranges[group].start + stage_ranges[group].count; i++) {
            if (++covered[i] != 1) native_fail("overlapping stage line ranges");
            stage_runtime_lines[i].x0 = &stage_lines[i];
            stage_runtime_lines[i].flags = stage_lines[i].hi_flags | LINE_FLAG_ENABLED;
        }
    }
    for (unsigned i = 0; i < 87; i++)
        if (covered[i] != 1) native_fail("uncovered stage collision line");
    for (unsigned i = 0; i < 88; i++) {
        stage_runtime_vertices[i].x0 = stage_vertices[i].x;
        stage_runtime_vertices[i].x4 = stage_vertices[i].y;
        stage_runtime_vertices[i].pos = stage_vertices[i];
        stage_runtime_vertices[i].x10 = stage_vertices[i].x;
        stage_runtime_vertices[i].x14 = stage_vertices[i].y;
    }
    for (unsigned i = 0; i < 12; i++) {
        CollJoint* runtime = &stage_runtime_joints[i];
        MapJoint* source = &stage_joints[i];
        runtime->next = i + 1 < 12 ? &stage_runtime_joints[i + 1] : NULL;
        runtime->inner = source;
        runtime->flags = CollJoint_Enabled;
        runtime->xE = true;
        runtime->bounding_min = (Vec2) {source->left_bound, source->bottom_bound};
        runtime->bounding_max = (Vec2) {source->right_bound, source->top_bound};
    }
    stage_runtime_map.verts = stage_vertices;
    stage_runtime_map.vert_count = 88;
    stage_runtime_map.lines = stage_lines;
    stage_runtime_map.line_count = 87;
    for (unsigned group = 0; group < MapLineGroup_Count; group++)
        stage_runtime_map.ranges[group] = stage_ranges[group];
    stage_runtime_map.joints = stage_joints;
    stage_runtime_map.joint_count = 12;
    mpLib_804D64B4 = &stage_runtime_map;
    jointListStart = &stage_runtime_joints[0];
    jointListEnd = &stage_runtime_joints[11];
    mpIsland_8005A728();
    for (unsigned i = 0; bind_moving && i < 10; i++) {
        int joint_id = stage_binding_joint[i];
        mpLib_800552B0(joint_id, stage_wrapper, stage_binding_tree[i]);
        CollJoint* runtime = &stage_runtime_joints[joint_id];
        HSD_JObj* jobj = runtime->x20;
        MapJoint* source = runtime->inner;
        if (!jobj || source->vtx_start < 0 || source->vtx_count < 0 ||
            source->vtx_start + source->vtx_count > 88)
            native_fail("invalid moving stage runtime binding");
        mpLib_80055E9C(joint_id);
        mpLib_80057424(joint_id);
    }
    mpUncheckBounding();
}

static void advance(HSD_GObj* object)
{
    HSD_JObjAnimAll(joints[0]);
    if (wait_package) {
        if (!wait_motion_package && !ftAnim_IsFramesRemaining(object))
            native_fail("unsupported Wait animation selection after Wait1 completion");
        binding->anim_cb(object);
        wait_callbacks++;
    }
    for (unsigned i = 0; i < joint_count; i++) {
        HSD_JObjSetupMatrix(joints[i]);
        hash_word(tick);
        hash_word(i);
        if (trace) printf("{\"tick\":%u,\"joint\":%u,\"matrix_bits\":[", tick, i);
        for (unsigned row = 0; row < 3; row++) {
            for (unsigned col = 0; col < 4; col++) {
                float value = joints[i]->mtx[row][col];
                uint32_t bits;
                if (!isfinite(value)) native_fail("nonfinite joint matrix");
                memcpy(&bits, &value, 4);
                hash_word(bits);
                if (trace) printf("%s%u", row || col ? "," : "", bits);
            }
        }
        if (trace) puts("]}");
        matrix_count++;
    }
}

static void validate_tree(unsigned index, const unsigned* children,
                          const unsigned* siblings, unsigned count, unsigned* expected)
{
    if (index == NONE) return;
    if (index >= count || index != (*expected)++)
        native_fail("joint hierarchy is not a unique preorder tree");
    validate_tree(children[index], children, siblings, count, expected);
    validate_tree(siblings[index], children, siblings, count, expected);
}

static FigaTree decode_motion(const unsigned char* begin,
                              const unsigned char* end, unsigned tree_type, unsigned* track_total)
{
    const unsigned char* p = begin;
    if ((size_t) (end - p) < 20 || memcmp(p, "BTTANM1\0", 8))
        native_fail("invalid embedded animation");
    p += 8;
    unsigned node_count = read_u32(&p, end), track_count = read_u32(&p, end);
    float duration = read_float(&p, end);
    if (node_count != joint_count || !track_count || track_count > MAX_TRACKS ||
        duration <= 0 || duration > 10000)
        native_fail("animation and skeleton bounds disagree");
    FigaTrack* tracks = HSD_MemAlloc(track_count * sizeof(*tracks));
    s8* counts = HSD_MemAlloc(joint_count + 1);
    counts[joint_count] = -1;
    unsigned previous_node = 0;
    for (unsigned i = 0; i < track_count; i++) {
        unsigned node = read_u32(&p, end), formats = read_u32(&p, end);
        unsigned length = read_u32(&p, end), start = read_u32(&p, end);
        unsigned channel = formats & 255;
        if (node >= joint_count || node < previous_node || counts[node] == 127 ||
            formats >> 24 || !length || length > 65535 || start > 32767 ||
            (size_t) (end - p) < length || !channel || channel > 12 || channel == 4)
            native_fail("unsupported or invalid skeleton animation track");
        previous_node = node;
        counts[node]++;
        tracks[i] = (FigaTrack) {.length = length, .startframe = start,
                                .obj_type = channel,
                                .frac_value = (formats >> 8) & 255,
                                .frac_slope = (formats >> 16) & 255,
                                .ad_head = (u8*) p};
        validate_stream(p, length, tracks[i].frac_value, tracks[i].frac_slope);
        p += length;
    }
    if (p != end) native_fail("trailing skeleton animation data");
    if (track_total) *track_total = track_count;
    return (FigaTree) {tree_type, 0, duration, counts, tracks};
}

static u32 wait_command_word(const unsigned char* raw)
{
    return (u32) raw[0] << 24 | (u32) raw[1] << 16 |
           (u32) raw[2] << 8 | raw[3];
}

static CmdUnion* decode_wait_commands(const unsigned char* raw,
                                      unsigned bytes, bool subroutine)
{
    _Static_assert(sizeof(CmdUnion) == 8, "host command cell width");
    if (!raw || bytes == 0 || bytes & 3)
        native_fail("invalid typed Wait command length");
    unsigned count = bytes / 4;
    CmdUnion* typed = HSD_MemAlloc(count * sizeof(*typed));
    memset(typed, 0, count * sizeof(*typed));
    for (unsigned i = 0; i < count; i++) {
        u32 word = wait_command_word(raw + i * 4);
        u32 opcode = word >> 26;
        if (!subroutine && opcode == 2) {
            typed[i].Command_02.code = 2;
            typed[i].Command_02.value = word & 0x03ffffff;
        } else if (!subroutine && opcode == 52) {
            typed[i].unk19.unk0=52;typed[i].unk19.unk1=word&0x3ffffff;
        } else if (!subroutine && opcode == 5) {
            if (word & 0x03ffffff)
                native_fail("unsupported Wait subroutine opcode payload");
            if (++i >= count) native_fail("missing Wait subroutine target");
            typed[i - 1].Command_00.code = 5;
            u32 target = wait_command_word(raw + i * 4);
            bool found = false;
            for (unsigned j = 0; j < wait_subroutine_count; j++) {
                if (wait_subroutines[j].source_offset == target) {
                    typed[i].Command_05.ptr = wait_subroutines[j].typed;
                    found = true;
                    break;
                }
            }
            if (!found) native_fail("unmapped Wait subroutine target");
        } else if (!subroutine && i == count - 1 && word == 0) {
            typed[i].Command_00.code = 0;
        } else if (subroutine && opcode == 1) {
            typed[i].Command_00.code = 1;
            typed[i].Command_00.value = word & 0x03ffffff;
        } else if (opcode == 40) {
            typed[i].set_tex_anim.opcode = 40;
            typed[i].set_tex_anim.b = (word >> 25) & 1;
            typed[i].set_tex_anim.idx = (word >> 18) & 0x7f;
            typed[i].set_tex_anim.idx2 = (word >> 11) & 0x7f;
            typed[i].set_tex_anim.frame = word & 0x7ff;
        } else if (opcode == 41) {
            /* ftAction_800727C8: ftAnim_ApplyPartAnim(part, anim, frame). */
            typed[i].part_anim.opcode = 41;
            typed[i].part_anim.unk1 = (s32) (word << 6) >> 25;
            typed[i].part_anim.unk2 = (s32) (word << 13) >> 25;
            typed[i].part_anim.unk3 = word & 0xfff;
        } else if (!subroutine && opcode == 43) {
            /* ftAction_800728F8: rumble, output-only past its original guards. */
            typed[i].unk10.unk0 = 43;
            typed[i].unk10.unk1 = (word >> 25) & 1;
            typed[i].unk10.unk2 = (word >> 13) & 0xfff;
            typed[i].unk10.unk3 = word & 0x1fff;
        } else if (subroutine && i == count - 1 && opcode == 6 &&
                   (word & 0x03ffffff) == 0) {
            typed[i].Command_00.code = 6;
        } else {
            native_fail("unsupported Wait command opcode or layout");
        }
    }
    return typed;
}

CmdUnion* native_wait_command(int id){if(id<2||id>(int)wait_idle_last||!wait_anim_data[id].xC)native_fail("missing typed Wait command");return wait_anim_data[id].xC;}

/* A costume skeleton's joint rows (prepare_skeleton.convert_skeleton): a
 * unique preorder tree of typed HSD_Joint descriptors. */
static void parse_joint_rows(const unsigned char** pp, const unsigned char* end,
                             HSD_Joint* descs, Mtx* inverse_bind, unsigned count)
{
    const unsigned char* p = *pp;
    unsigned children[MAX_JOINTS], siblings[MAX_JOINTS];
    for (unsigned i = 0; i < count; i++) {
        HSD_Joint* desc = &descs[i];
        desc->flags = read_u32(&p, end);
        children[i] = read_u32(&p, end);
        siblings[i] = read_u32(&p, end);
        unsigned has_bind = read_u32(&p, end);
        if (desc->flags & ~0x701d018fu || has_bind > 1)
            native_fail("unsupported joint flags or bind matrix flag");
        if ((children[i] != NONE && (children[i] <= i || children[i] >= count)) ||
            (siblings[i] != NONE && (siblings[i] <= i || siblings[i] >= count)))
            native_fail("invalid skeleton link");
        desc->child = children[i] == NONE ? NULL : &descs[children[i]];
        desc->next = siblings[i] == NONE ? NULL : &descs[siblings[i]];
        float srt[9];
        for (unsigned k = 0; k < 9; k++) srt[k] = read_float(&p, end);
        desc->rotation = (Vec3) {srt[0], srt[1], srt[2]};
        desc->scale = (Vec3) {srt[3], srt[4], srt[5]};
        desc->position = (Vec3) {srt[6], srt[7], srt[8]};
        if (!desc->scale.x || !desc->scale.y || !desc->scale.z)
            native_fail("zero skeleton scale");
        for (unsigned row = 0; row < 3; row++)
            for (unsigned col = 0; col < 4; col++)
                inverse_bind[i][row][col] = read_float(&p, end);
        desc->mtx = has_bind ? inverse_bind[i] : NULL;
    }
    unsigned expected = 0;
    if (siblings[0] != NONE) native_fail("multiple skeleton roots");
    validate_tree(0, children, siblings, count, &expected);
    if (expected != count) native_fail("unreachable skeleton joints");
    *pp = p;
}

/* A loaded fighter's ftData root table, archive body, part animations,
 * default costume and motion archive (prepare_wait.character_sections), for
 * the selected fighter and for a sub-fighter. */
static void parse_character_sections(const unsigned char** pp, const unsigned char* end,
                                     HSD_Joint* descs, unsigned descs_count)
{
    const unsigned char* p = *pp;
    if ((size_t) (end - p) < 8 + 12 + 24 * 4 ||
        memcmp(p, "BTTPCD1\0", 8))
        native_fail("invalid fighter table footer");
    p += 8;
    uint32_t fighter_root_offset = read_u32(&p, end);
    uint32_t fighter_body_size = read_u32(&p, end);
    uint32_t fighter_relocations = read_u32(&p, end);
    uint32_t fighter_targets[24];
    for (unsigned i = 0; i < 24; ++i)
        fighter_targets[i] = read_u32(&p, end);
    if (fighter_body_size > NATIVE_FIGHTER_ARCHIVE_MAX ||
        (size_t) (end - p) < fighter_body_size)
        native_fail("invalid fighter table body size");
    /* The optional article model section follows the body; the
     * article conversion in the character prepare reads it. */
    uint32_t unrelocated_article_models = 0;
    {
        const uint8_t* q = p + fighter_body_size;
        if ((size_t) (end - q) >= 12 && !memcmp(q, "BTTAUM1\0", 8)) {
            q += 8;
            unrelocated_article_models = read_u32(&q, end);
            if (!unrelocated_article_models)
                native_fail("empty unrelocated article model section");
        }
    }
#ifdef NATIVE_SCENE_PROBE
    if (scene_start_probe)
        native_scene_article_models(unrelocated_article_models);
#else
    (void) unrelocated_article_models;
#endif
#ifdef NATIVE_SCENE_PROBE
    if (scene_start_probe)
        native_scene_character_prepare(p, fighter_body_size,
                                       fighter_root_offset,
                                       fighter_relocations,
                                       fighter_targets);
#endif
    p += fighter_body_size;
    if ((size_t) (end - p) >= 12 && !memcmp(p, "BTTAUM1\0", 8)) p += 12;
    if ((size_t) (end - p) < 8 + 5 * 4 ||
        memcmp(p, "BTTPAN1\0", 8))
        native_fail("invalid fighter part-animation footer");
    p += 8;
    uint32_t part_anim_counts[5];
    for (unsigned i = 0; i < 5; ++i)
        part_anim_counts[i] = read_u32(&p, end);
#ifdef NATIVE_SCENE_PROBE
    if (scene_start_probe)
        native_scene_part_anims_prepare(part_anim_counts);
#endif
    if ((size_t) (end - p) < 8 + 16 ||
        memcmp(p, "BTTPCM1\0", 8))
        native_fail("invalid fighter costume archive footer");
    p += 8;
    uint32_t costume_joint_root = read_u32(&p, end);
    uint32_t costume_matanim_root = read_u32(&p, end);
    uint32_t costume_body_size = read_u32(&p, end);
    uint32_t costume_joint_count = read_u32(&p, end);
    if (costume_joint_count != descs_count ||
        costume_joint_count > MAX_JOINTS ||
        (size_t) (end - p) < costume_joint_count * 4)
        native_fail("invalid fighter costume joint count");
    uint32_t costume_offsets[MAX_JOINTS];
    for (unsigned i = 0; i < costume_joint_count; ++i)
        costume_offsets[i] = read_u32(&p, end);
    if (costume_body_size > 0x100000 ||
        (size_t) (end - p) < costume_body_size)
        native_fail("invalid fighter costume archive body size");
#ifdef NATIVE_SCENE_PROBE
    if (scene_start_probe)
        native_scene_costume_prepare(p, costume_body_size,
                                     costume_joint_root,
                                     costume_matanim_root,
                                     costume_offsets, descs,
                                     costume_joint_count);
#endif
    p += costume_body_size;
    if ((size_t) (end - p) < 12 ||
        memcmp(p, "BTTMAJ1\0", 8))
        native_fail("invalid fighter motion archive footer");
    p += 8;
    uint32_t motion_archive_size = read_u32(&p, end);
    /* The largest shipped motion archive (PlZdAJ.dat) is 2182400 bytes. */
    if (motion_archive_size > 0x240000 ||
        (size_t) (end - p) < motion_archive_size)
        native_fail("invalid fighter motion archive size");
#ifdef NATIVE_SCENE_PROBE
    if (scene_start_probe)
        native_scene_motion_prepare(p, motion_archive_size);
#endif
    p += motion_archive_size;
    *pp = p;
}

int main(int argc, char** argv)
{
    if (argc < 3 || argc > 16)
        native_fail("usage: skeleton PACKAGE SAMPLES [--trace] [--face-left] [--seed=N] [--animation-only] [--transition-probe] [--command-frames=N] [--neutral-probe] [--scene-start-probe] [--ibg]");
    char* number_end;
    unsigned long samples = strtoul(argv[2], &number_end, 10);
    if (!*argv[2] || *number_end || !samples || samples > 10000)
        native_fail("samples must be in [1,10000]");
    bool seen_trace = false, seen_face = false, seen_seed = false;
    bool seen_camera_count = false;
    bool seen_pose_index = false;
    const char* status_package = NULL;
    const char* effect_package = NULL;
    const char* controller_timeline = NULL;
    for (int arg = 3; arg < argc; arg++) {
        if (!strcmp(argv[arg], "--trace") && !seen_trace) seen_trace = true;
        else if (!strcmp(argv[arg], "--face-left") && !seen_face) seen_face = true;
        else if (!strcmp(argv[arg], "--animation-only") && !animation_only)
            animation_only = true;
        else if (!strcmp(argv[arg], "--transition-probe") && !transition_probe)
            transition_probe = true;
        else if (!strcmp(argv[arg], "--neutral-probe") && !neutral_probe)
            neutral_probe = true;
        else if (!strcmp(argv[arg], "--course-init-probe") && !course_init_probe)
            course_init_probe = true;
        else if (!strcmp(argv[arg], "--scene-start-probe") && !scene_start_probe)
            scene_start_probe = true;
        else if ((!strcmp(argv[arg], "--route-server") ||
                  !strcmp(argv[arg], "--route-server-observe")) && !scene_start_probe) {
            scene_start_probe = true;
            native_integrated_course = true;
            route_server = true;
            route_server_observe = !strcmp(argv[arg], "--route-server-observe");
        }
        else if (!strcmp(argv[arg], "--route-arena") && !scene_start_probe) {
            scene_start_probe = true;
            native_integrated_course = true;
            route_server = route_arena = true;
        }
        else if ((!strcmp(argv[arg], "--integrated-course-probe") ||
                  !strcmp(argv[arg], "--dtm-course-probe")) && !scene_start_probe) {
            scene_start_probe = true;
            native_integrated_course = true;
            if (samples > 447 && !strcmp(argv[arg], "--integrated-course-probe"))
                native_fail("course probe supports at most 447 completed ticks");
        }
        else if (!strncmp(argv[arg], "--controller-timeline=", 22) && !controller_timeline)
            controller_timeline=argv[arg]+22;
        else if (!strcmp(argv[arg], "--ibg") && !native_ibg)
            native_ibg = true;
        else if (!strcmp(argv[arg], "--cstick") && !native_cstick)
            native_cstick = true;
        else if (!strcmp(argv[arg], "--rng-codes") && !native_steer)
            native_steer = true;
        else if (!strncmp(argv[arg], "--rng-rules=", 12) && !native_rule_landing && !native_rule_holding) {
            const char* keys = argv[arg] + 12;
            native_rule_landing = strstr(keys, "landing") != NULL;
            native_rule_holding = strstr(keys, "holding") != NULL;
        }
        else if (!strcmp(argv[arg], "--validation-stream") && !native_validation_stream)
            native_validation_stream=true;
        else if (!strcmp(argv[arg], "--numeric-diagnostics"))
            native_platform_numeric=true;
        else if (!strncmp(argv[arg], "--effect-package=", 17) && !effect_package)
            effect_package=argv[arg]+17;
        else if (!strncmp(argv[arg], "--status-package=", 17) && !status_package)
            status_package = argv[arg] + 17;
        else if (!strncmp(argv[arg], "--camera-pool-count=", 20) &&
                 !seen_camera_count) {
            char* count_end;
            unsigned long value = strtoul(argv[arg] + 20, &count_end, 10);
            if (!argv[arg][20] || *count_end || !value || value > 100)
                native_fail("invalid camera pool count option");
            native_scene_camera_pool_count = (unsigned) value;
            seen_camera_count = true;
        }
        else if (!strncmp(argv[arg], "--spawn-pose-index=", 19) &&
                 !seen_pose_index) {
            char* index_end;
            unsigned long value = strtoul(argv[arg] + 19, &index_end, 10);
            if (!argv[arg][19] || *index_end || value > 255)
                native_fail("invalid spawn pose index option");
            native_scene_spawn_pose_index = (unsigned) value;
            seen_pose_index = true;
        }
        else if (!strncmp(argv[arg], "--command-frames=", 17) && !command_frames) {
            char* frame_end;
            unsigned long value = strtoul(argv[arg] + 17, &frame_end, 10);
            if (!argv[arg][17] || *frame_end || !value || value > 1000)
                native_fail("invalid command replay frame count");
            command_frames = value;
        }
        else if (!strncmp(argv[arg], "--seed=", 7) && !seen_seed) {
            char* seed_end;
            unsigned long value = strtoul(argv[arg] + 7, &seed_end, 0);
            if (!argv[arg][7] || *seed_end || value > UINT32_MAX)
                native_fail("invalid Wait RNG seed");
            initial_seed = (uint32_t) value;
            seen_seed = true;
        } else native_fail("invalid or duplicate skeleton option");
    }
    native_caps.rng_observation_limit = native_integrated_course ? 1u<<20 : 4096;
    native_caps.item_observation_limit = native_integrated_course ? 1024 : 16;
    native_setup = native_registered_setups[0];
    trace = seen_trace;
    facing = seen_face ? -1.f : 1.f;
    FILE* file = fopen(argv[1], "rb");
    if (!file || fseek(file, 0, SEEK_END)) native_fail("cannot open skeleton package");
    long size = ftell(file);
    if (size < 24 || size > 16 * 1024 * 1024 || fseek(file, 0, SEEK_SET))
        native_fail("invalid skeleton package size");
    unsigned char* allocation = HSD_MemAlloc(size);
    unsigned char* data = allocation;
    if (fread(data, 1, size, file) != (size_t) size || fclose(file))
        native_fail("cannot read skeleton package");
    if (!memcmp(data, "BTTSET1\0", 8)) {
        if (size < 52) native_fail("truncated setup package");
        const unsigned char* setup_bytes=data+8;
        NativeSetup requested;
        requested.selection=read_u32(&setup_bytes,data+size);
        requested.fighter=read_u32(&setup_bytes,data+size);
        requested.stage=read_u32(&setup_bytes,data+size);
        requested.costume=read_u32(&setup_bytes,data+size);
        requested.port=read_u32(&setup_bytes,data+size);
        bool registered=false;
        for(unsigned i=0;i<sizeof(native_registered_setups)/sizeof(native_registered_setups[0]);++i)
            if(!memcmp(&requested,&native_registered_setups[i],sizeof(requested)))registered=true;
        if(!registered)native_fail("unsupported simulation setup");
        native_setup=requested;

        data+=28;size-=28;
    }
    wait_stage_package = !memcmp(data, "BTTJNT9\0", 8);
    bool stage_spawn_tree_packaged = false;
    wait_neutral_package = wait_stage_package || !memcmp(data, "BTTJNT8\0", 8);
    wait_typed_package = wait_neutral_package || !memcmp(data, "BTTJNT7\0", 8);
    wait_part_package = wait_typed_package || !memcmp(data, "BTTJNT6\0", 8);
    wait_action_package = wait_part_package || !memcmp(data, "BTTJNT5\0", 8);
    wait_motion_package = wait_action_package || !memcmp(data, "BTTJNT4\0", 8);
    wait_package = wait_motion_package || !memcmp(data, "BTTJNT3\0", 8);
    fighter_package = wait_package || !memcmp(data, "BTTJNT2\0", 8);
    if (!fighter_package && memcmp(data, "BTTJNT1\0", 8))
        native_fail("invalid skeleton package magic");
    if (wait_motion_package && !animation_only && !transition_probe &&
        !scene_start_probe && !course_init_probe)
        native_fail("unsupported Wait action scripts; use --animation-only for motion component");
    if (!wait_motion_package && animation_only)
        native_fail("--animation-only requires Wait motion package");
    if (transition_probe && !fighter_package)
        native_fail("transition probe requires fighter package");
    if (transition_probe && !wait_typed_package)
        native_fail("transition probe requires typed Wait commands");
    if (command_frames && !transition_probe)
        native_fail("command replay requires transition probe");
    if (neutral_probe && (!transition_probe || command_frames))
        native_fail("neutral probe requires transition without command replay");
    if (neutral_probe && !wait_stage_package)
        native_fail("neutral probe requires common gameplay fields");
    if (scene_start_probe && (!wait_stage_package || transition_probe ||
                              neutral_probe || animation_only))
        native_fail("scene startup requires course stage package alone");
    if (course_init_probe && (!wait_stage_package || scene_start_probe ||
                              transition_probe || neutral_probe || animation_only))
        native_fail("course init requires course stage package alone");
    if (seen_camera_count && !scene_start_probe)
        native_fail("camera pool count option requires scene startup");
    if (seen_pose_index && !scene_start_probe)
        native_fail("spawn pose index option requires scene startup");
#ifndef NATIVE_SCENE_PROBE
    if (scene_start_probe || course_init_probe) native_fail("scene startup requires scene executable");
#endif
    if (!fighter_package && facing < 0)
        native_fail("facing requires fighter package");
    const unsigned char *p = data + 8, *end = data + size;
    joint_count = read_u32(&p, end);
    part_count = joint_count;
    unsigned tree_type = read_u32(&p, end), tree_flags = read_u32(&p, end);
    unsigned motion_size = read_u32(&p, end);
    if (!joint_count || joint_count > MAX_JOINTS || tree_type > 1 || tree_flags)
        native_fail("unsupported skeleton count or animation tree mode");
    HSD_Joint* descs = HSD_MemAlloc(joint_count * sizeof(*descs));
    Mtx* inverse_bind = HSD_MemAlloc(joint_count * sizeof(Mtx));
    parse_joint_rows(&p, end, descs, inverse_bind, joint_count);
    enum { FIGHTER_FOOTER_SIZE = 8 + 12 + 0x184 };
    if(wait_package){
        if(motion_size>(size_t)(end-p) || (size_t)(end-p)-motion_size<FIGHTER_FOOTER_SIZE+12)
            native_fail("truncated startup Wait choices");
        const unsigned char* choices=p+motion_size+FIGHTER_FOOTER_SIZE;
        if(memcmp(choices,"BTTWAIT1",8))native_fail("invalid startup Wait choices");
        choices+=8;wait_choice_count=read_u32(&choices,end);
        if(wait_choice_count==1||wait_choice_count>WAIT_CHOICE_ROWS_MAX)native_fail("unsupported Wait choice count");
        wait_idle_last=wait_choice_count?wait_choice_count:2;
    }
    unsigned WAIT_FOOTER_SIZE=12+wait_choice_count*8;
    unsigned footer_size = fighter_package ? FIGHTER_FOOTER_SIZE +
                           (wait_package ? WAIT_FOOTER_SIZE : 0) : 0;
    unsigned extra_size = 0;
    if (wait_motion_package) {
        const unsigned char* trailer = end - 4;
        extra_size = read_u32(&trailer, end);
        if ((unsigned) size < 24 + footer_size + 4 || extra_size < 16 ||
            extra_size > (unsigned) size - 4 - footer_size)
            native_fail("invalid Wait motion extension size");
    }
    if (fighter_package && (size_t) size < 24 + footer_size)
        native_fail("truncated fighter package");
    const unsigned char* motion_end = fighter_package ? end - footer_size -
                                      extra_size - (wait_motion_package ? 4 : 0) : end;
    if (motion_end < p || motion_size < 20 ||
        (size_t) (motion_end - p) != motion_size || memcmp(p, "BTTANM1\0", 8))
        native_fail("invalid embedded animation");
    unsigned track_count;
    FigaTree tree = decode_motion(p, motion_end, tree_type, &track_count);
    if (!wait_motion_package && samples > tree.frames + 1)
        native_fail("animation and skeleton bounds disagree");
    p = motion_end;
    if (fighter_package) {
        if (memcmp(p, "BTTFTR1\0", 8)) native_fail("invalid fighter data footer");
        p += 8;
        common_shield = read_float(&p, end);
        common_deadzone = read_float(&p, end);
        common_flatzone_scale = read_float(&p, end);
        _Static_assert(sizeof(ftCo_DatAttrs) == 0x184, "fighter attribute size");
        _Static_assert(offsetof(ftCo_DatAttrs, model_scaling) == 0x8c,
                       "fighter model scaling offset");
        for (unsigned offset = 0; offset < 0x180; offset += 4) {
            uint32_t word = read_u32(&p, end);
            memcpy((unsigned char*) &fighter_attrs + offset, &word, 4);
        }
        memcpy((unsigned char*) &fighter_attrs + 0x180, p, 4);
        p += 4;
        if (common_shield <= 0 || common_deadzone < 0 ||
            common_deadzone > 1 || common_flatzone_scale <= 0 ||
            !isfinite(fighter_attrs.model_scaling) || fighter_attrs.model_scaling <= 0)
            native_fail("unsupported fighter attributes");
        if (wait_package) {
            if ((size_t) (end - p) != WAIT_FOOTER_SIZE + extra_size +
                                     (wait_motion_package ? 4 : 0) ||
                memcmp(p, "BTTWAIT1", 8))
                native_fail("invalid Wait table footer");
            p += 8;
            if (read_u32(&p, end) != wait_choice_count) native_fail("unsupported Wait choice count");
            unsigned total_weight = 0;
            for (unsigned i = 0; i < wait_choice_count; i++) {
                uint32_t id_bits = read_u32(&p, end), weight_bits = read_u32(&p, end);
                int32_t id, weight;
                memcpy(&id, &id_bits, 4);
                memcpy(&weight, &weight_bits, 4);
                wait_choices[i].u.i.x = id;
                wait_choices[i].u.i.y = weight;
                if (i + 1 < wait_choice_count) {
                    if (id != (int32_t) i + 2 || weight <= 0 || weight > 100)
                        native_fail("unsupported Wait choice entry");
                    total_weight += weight;
                } else if (id != -1 || weight != -1) {
                    native_fail("missing Wait choice terminator");
                }
            }
            if (wait_choice_count && total_weight != 100) native_fail("invalid Wait choice weights");
        }
        if (wait_motion_package) {
            const unsigned char* extension_end = end - 4;
            if ((size_t) (extension_end - p) != extra_size ||
                memcmp(p, wait_stage_package ? "BTTMOT7\0" :
                          wait_neutral_package ? "BTTMOT6\0" :
                          wait_typed_package ? "BTTMOT5\0" :
                          wait_part_package ? "BTTMOT4\0" :
                          wait_action_package ? "BTTMOT3\0" : "BTTMOT2\0", 8))
                native_fail("invalid Wait motion extension");
            p += 8;
            if (read_u32(&p, extension_end) != wait_idle_last-2)
                native_fail("unsupported Wait motion count");
            /* ftData x10 bytes: blend frames, then the per-motion dynamics
             * slot (Peach's Wait1 is 30, 44). */
            unsigned wait1_blend = read_u32(&p, extension_end);
            if (wait1_blend >> 16)
                native_fail("unsupported Wait1 blend metadata");
            wait_blend[2][0] = wait1_blend & 255;
            wait_blend[2][1] = (wait1_blend >> 8) & 255;
            wait_trees[2] = tree;
            for (unsigned id = 3; id < wait_idle_last+1; id++) {
                if (read_u32(&p, extension_end) != id)
                    native_fail("unsupported Wait motion id");
                unsigned flags = read_u32(&p, extension_end);
                unsigned blend = read_u32(&p, extension_end);
                unsigned length = read_u32(&p, extension_end);
                /* Low bits are the kind; b3 and b4 (guest bits 28 and 27)
                 * select the motion's bone dynamics in ftCo_8009E7B4: b4
                 * per-motion trees (Peach's idles), b3 none (Fox's Wait2). */
                if ((flags & ~0x18000000u) != native_setup.fighter || blend >> 16 || length < 20 ||
                    (size_t) (extension_end - p) < length)
                    native_fail("unsupported Wait motion attributes");
                wait_trees[id] = decode_motion(p, p + length, tree_type, NULL);
                wait_anim_data[id].x10_animCurrFlags = flags;
                wait_blend[id][0] = blend & 255;
                wait_blend[id][1] = (blend >> 8) & 255;
                p += length;
            }
            if (wait_action_package) {
                if ((size_t) (extension_end - p) < 12 ||
                    memcmp(p, "BTTSCPT1", 8))
                    native_fail("invalid Wait action script footer");
                p += 8;
                if (read_u32(&p, extension_end) != wait_idle_last-1)
                    native_fail("unsupported Wait action script count");
                for (unsigned id = 2; id < wait_idle_last+1; id++) {
                    if (read_u32(&p, extension_end) != id)
                        native_fail("unsupported Wait action script id");
                    unsigned length = read_u32(&p, extension_end);
                    if (length < 4 || length > 256 || length & 3 ||
                        (size_t) (extension_end - p) < length ||
                        memcmp(p + length - 4, "\0\0\0\0", 4))
                        native_fail("invalid Wait action script bytes");
                    if (wait_typed_package) {
                        wait_script_raw[id] = p;
                        wait_script_length[id] = length;
                    } else {
                        unsigned char* script = HSD_MemAlloc(length);
                        memcpy(script, p, length);
                        wait_anim_data[id].xC = (CmdUnion*) script;
                    }
                    p += length;
                }
            }
            if (wait_part_package) {
                if ((size_t) (extension_end - p) < 12 ||
                    memcmp(p, "BTTX8D1\0", 8))
                    native_fail("invalid fighter part descriptor footer");
                p += 8;
                unsigned part_index = read_u32(&p, extension_end);
                if ((size_t) (extension_end - p) < 16 ||
                    memcmp(p, "BTTMAP1\0", 8))
                    native_fail("invalid fighter common part map footer");
                p += 8;
                unsigned joint_map_count = read_u32(&p, extension_end);
                unsigned part_map_count = read_u32(&p, extension_end);
                if (joint_map_count < joint_count || joint_map_count > MAX_JOINTS ||
                    part_map_count != 0x36 ||
                    (size_t) (extension_end - p) < joint_map_count + part_map_count)
                    native_fail("invalid fighter common part map sizes");
                part_count = joint_map_count;
                if (part_index >= part_count)
                    native_fail("unsupported fighter character part index");
                character_parts.x10 = part_index;
                memcpy(joint_to_part, p, joint_map_count);
                p += joint_map_count;
                memcpy(part_to_joint, p, part_map_count);
                p += part_map_count;
                for (unsigned i = 0; i < joint_map_count; i++)
                    if (joint_to_part[i] != 0xff && joint_to_part[i] >= part_map_count)
                        native_fail("invalid fighter joint-to-part index");
                for (unsigned i = 0; i < part_map_count; i++)
                    if (part_to_joint[i] != 0xff && part_to_joint[i] >= joint_map_count)
                        native_fail("invalid fighter part-to-joint index");
            }
            if (wait_typed_package) {
                if ((size_t) (extension_end - p) < 12 ||
                    memcmp(p, "BTTSUB1\0", 8))
                    native_fail("invalid Wait subroutine footer");
                p += 8;
                wait_subroutine_count=read_u32(&p,extension_end);
                if (wait_subroutine_count>16)
                    native_fail("unsupported Wait subroutine count");
                for (unsigned i = 0; i < wait_subroutine_count; i++) {
                    u32 source_offset = read_u32(&p, extension_end);
                    u32 length = read_u32(&p, extension_end);
                    if (length < 8 || length > 128 || (size_t) (extension_end - p) < length)
                        native_fail("unsupported Wait subroutine record");
                    wait_subroutines[i].source_offset = source_offset;
                    wait_subroutines[i].typed =
                        decode_wait_commands(p, length, true);
                    p += length;
                }
                /* The course scene runs every Wait row through the generic
                 * decoder (scene_plco.c); only the standalone Wait probes
                 * execute these typed scripts, whose decoder takes the
                 * opcodes those probes support. */
                if (!native_integrated_course)
                    for (unsigned id = 2; id < wait_idle_last+1; id++)
                        wait_anim_data[id].xC = decode_wait_commands(
                            wait_script_raw[id], wait_script_length[id], false);
            }
            if (wait_neutral_package) {
                if ((size_t) (extension_end - p) < 136 ||
                    memcmp(p, "BTTNEU8\0", 8))
                    native_fail("invalid common gameplay field footer");
                p += 8;
                common_magnify_timer = (int32_t) read_u32(&p, extension_end);
                common_magnify_limit = (int32_t) read_u32(&p, extension_end);
                common_magnify_damage = (int32_t) read_u32(&p, extension_end);
                if (common_magnify_timer <= 0 || common_magnify_limit <= 0 ||
                    common_magnify_damage < 0)
                    native_fail("unsupported common magnify fields");
                for (unsigned i = 0; i < 5; i++) {
                    common_nudge[i] = read_float(&p, extension_end);
                    if (common_nudge[i] <= 0)
                        native_fail("unsupported common nudge fields");
                }
                for (unsigned i = 0; i < 7; i++) {
                    common_input[i] = read_float(&p, extension_end);
                    if (common_input[i] <= 0)
                        native_fail("unsupported common input threshold");
                }
                common_input_x6fc = (int32_t) read_u32(&p, extension_end);
                for (unsigned i = 0; i < 3; i++) {
                    common_activity[i] = read_float(&p, extension_end);
                    if (common_activity[i] <= 0)
                        native_fail("unsupported common activity threshold");
                }
                common_tap_jump_threshold = read_float(&p, extension_end);
                common_tap_jump_window = (int32_t) read_u32(&p, extension_end);
                if (common_tap_jump_threshold <= 0 || common_tap_jump_window <= 0)
                    native_fail("unsupported common tap-jump values");
                common_dash_smash_threshold = read_float(&p, extension_end);
                common_dash_smash_window = (int32_t) read_u32(&p, extension_end);
                if (common_dash_smash_threshold <= 0 || common_dash_smash_window <= 0)
                    native_fail("unsupported common dash-smash values");
                for (unsigned i = 0; i < 4; i++)
                    common_vertical_smash[i] = read_float(&p, extension_end);
                if (common_vertical_smash[0] <= 0 || common_vertical_smash[1] <= 0 ||
                    common_vertical_smash[2] >= 0 || common_vertical_smash[3] <= 0)
                    native_fail("unsupported common vertical-smash values");
                common_walk_threshold = read_float(&p, extension_end);
                common_turn_threshold = read_float(&p, extension_end);
                common_squat_threshold = read_float(&p, extension_end);
                common_escape_threshold = read_float(&p, extension_end);
                common_escape_window = (int32_t) read_u32(&p, extension_end);
                if (common_walk_threshold <= 0 || common_turn_threshold >= 0 ||
                    common_squat_threshold <= 0 || common_escape_threshold >= 0 ||
                    common_escape_window <= 0)
                    native_fail("unsupported common idle movement thresholds");
            }
            if (wait_stage_package) {
                bool geometry_only=(size_t)(extension_end-p)>=8&&!memcmp(p,"BTTSTG5\0",8);
                if ((size_t) (extension_end - p) < 112 ||
                    (!geometry_only && memcmp(p, "BTTSTG4\0", 8)))
                    native_fail("invalid stage footer");
                if(geometry_only&&!native_integrated_course)native_fail("integrated geometry requires scene startup");
                p += 8;
                stage_vertex_count=read_u32(&p,extension_end);
                stage_line_count=read_u32(&p,extension_end);
                stage_collision_joint_count=read_u32(&p,extension_end);
                if(!stage_vertex_count||stage_vertex_count>STAGE_MAX_VERTICES||
                   !stage_line_count||stage_line_count>STAGE_MAX_LINES||
                   !stage_collision_joint_count||stage_collision_joint_count>STAGE_MAX_JOINTS)
                    native_fail("unsupported stage geometry capacity");
                if(!geometry_only&&(stage_vertex_count!=88||stage_line_count!=87||stage_collision_joint_count!=12))
                    native_fail("unsupported legacy stage geometry");
                stage_spawn.x = read_float(&p, extension_end);
                stage_spawn.y = read_float(&p, extension_end);
                stage_spawn.z = read_float(&p, extension_end);
                for (unsigned i = 0; i < 5; i++) {
                    stage_semantic[i].x = read_float(&p, extension_end);
                    stage_semantic[i].y = read_float(&p, extension_end);
                    stage_semantic[i].z = read_float(&p, extension_end);
                }
                for (unsigned i = 0; i < MapLineGroup_Count; i++) {
                    stage_ranges[i].start = (int16_t) read_u16(&p, extension_end);
                    stage_ranges[i].count = (int16_t) read_u16(&p, extension_end);
                    if (stage_ranges[i].start < 0 || stage_ranges[i].count < 0 ||
                        stage_ranges[i].start + stage_ranges[i].count > stage_line_count)
                        native_fail("invalid stage global line range");
                }
                for (unsigned i = 0; i < stage_vertex_count; i++) {
                    stage_vertices[i].x = read_float(&p, extension_end);
                    stage_vertices[i].y = read_float(&p, extension_end);
                }
                for (unsigned i = 0; i < stage_line_count; i++) {
                    MapLine* line = &stage_lines[i];
                    line->v0_idx = read_u16(&p, extension_end);
                    line->v1_idx = read_u16(&p, extension_end);
                    line->prev_id0 = (int16_t) read_u16(&p, extension_end);
                    line->next_id0 = (int16_t) read_u16(&p, extension_end);
                    line->prev_id1 = (int16_t) read_u16(&p, extension_end);
                    line->next_id1 = (int16_t) read_u16(&p, extension_end);
                    line->hi_flags = read_u16(&p, extension_end);
                    line->lo_flags = read_u16(&p, extension_end);
                    if (line->v0_idx >= stage_vertex_count || line->v1_idx >= stage_vertex_count)
                        native_fail("stage line vertex outside geometry");
                }
                for (unsigned i = 0; i < stage_collision_joint_count; i++) {
                    MapJoint* joint = &stage_joints[i];
                    for (unsigned k = 0; k < 5; k++) {
                        joint->ranges[k].start = (int16_t) read_u16(&p, extension_end);
                        joint->ranges[k].count = (int16_t) read_u16(&p, extension_end);
                    }
                    joint->left_bound = read_float(&p, extension_end);
                    joint->bottom_bound = read_float(&p, extension_end);
                    joint->right_bound = read_float(&p, extension_end);
                    joint->top_bound = read_float(&p, extension_end);
                    joint->vtx_start = (int16_t) read_u16(&p, extension_end);
                    joint->vtx_count = (int16_t) read_u16(&p, extension_end);
                }
                if (geometry_only && (size_t) (extension_end - p) >= 8 && !memcmp(p, "BTTVST2\0", 8)) {
                    p += 8;
                    stage_virtual = true;
                    unsigned length = read_u32(&p, extension_end);
                    if ((size_t) (extension_end - p) < length) native_fail("truncated virtual stage trailer");
                    stage_virtual_trailer = p; stage_virtual_trailer_end = p + length;
                    p += length;
                    /* The collision joints partition the map: each joint's
                     * line ranges tile its group in joint order, its vertex
                     * range tiles the vertices in joint order, its lines use
                     * its own vertices (mpJointFromLine keys on v0, and
                     * mpLib_80055E9C moves a bound joint's vertex range as a
                     * whole) and its bounds enclose them, in the same frame. */
                    unsigned next_vertex = 0;
                    for (unsigned j = 0; j < stage_collision_joint_count; j++) {
                        MapJoint* joint = &stage_joints[j];
                        if (joint->vtx_count < 0 || joint->vtx_start != (int) next_vertex)
                            native_fail("virtual stage joint vertex ranges do not tile the vertices");
                        next_vertex += joint->vtx_count;
                        for (unsigned g = 0; g < MapLineGroup_Count; g++)
                            for (int i = 0; i < joint->ranges[g].count; i++) {
                                MapLine* line = &stage_lines[joint->ranges[g].start + i];
                                if (line->v0_idx < joint->vtx_start || line->v0_idx >= joint->vtx_start + joint->vtx_count ||
                                    line->v1_idx < joint->vtx_start || line->v1_idx >= joint->vtx_start + joint->vtx_count)
                                    native_fail("virtual stage line uses another joint's vertex");
                            }
                        for (int i = 0; i < joint->vtx_count; i++) {
                            Vec2* v = &stage_vertices[joint->vtx_start + i];
                            if (v->x < joint->left_bound || v->x > joint->right_bound ||
                                v->y < joint->bottom_bound || v->y > joint->top_bound)
                                native_fail("virtual stage joint bounds exclude a vertex");
                        }
                    }
                    if (next_vertex != stage_vertex_count) native_fail("virtual stage vertices outside every joint");
                    unsigned next_line = 0;
                    for (unsigned g = 0; g < MapLineGroup_Count; g++) {
                        if (stage_ranges[g].count && stage_ranges[g].start != (int) next_line)
                            native_fail("virtual stage global ranges out of order");
                        unsigned cursor = next_line;
                        for (unsigned j = 0; j < stage_collision_joint_count; j++) {
                            struct MapLineRange* range = &stage_joints[j].ranges[g];
                            if (range->count < 0 || (range->count && range->start != (int) cursor))
                                native_fail("virtual stage joint ranges do not tile the group");
                            cursor += range->count;
                        }
                        if (cursor != next_line + stage_ranges[g].count)
                            native_fail("virtual stage joint ranges do not cover the group");
                        next_line += stage_ranges[g].count;
                    }
                    if (next_line != stage_line_count || stage_ranges[MapLineGroup_Dynamic].count)
                        native_fail("virtual stage lines outside the static groups");
                }
                if(!geometry_only){
                if (read_u32(&p, extension_end) != 10)
                    native_fail("moving stage collision binding count changed");
                for (unsigned i = 0; i < 10; i++) {
                    stage_binding_joint[i] = (int16_t) read_u16(&p, extension_end);
                    int16_t map_id = (int16_t) read_u16(&p, extension_end);
                    stage_binding_tree[i] = (int16_t) read_u16(&p, extension_end);
                    if (stage_binding_joint[i] != (int) i || map_id != -1 ||
                        stage_binding_tree[i] != (int) i + 1)
                        native_fail("moving stage collision binding changed");
                }
                if (read_u32(&p, extension_end) != 21)
                    native_fail("unsupported moving stage JObj count");
                unsigned stage_children[21], stage_siblings[21];
                for (unsigned i = 0; i < 21; i++) {
                    HSD_Joint* desc = &stage_desc[i];
                    desc->flags = read_u32(&p, extension_end);
                    stage_children[i] = read_u32(&p, extension_end);
                    stage_siblings[i] = read_u32(&p, extension_end);
                    if ((stage_children[i] != NONE &&
                         (stage_children[i] <= i || stage_children[i] >= 21)) ||
                        (stage_siblings[i] != NONE &&
                         (stage_siblings[i] <= i || stage_siblings[i] >= 21)))
                        native_fail("invalid moving stage JObj topology");
                    desc->rotation.x = read_float(&p, extension_end);
                    desc->rotation.y = read_float(&p, extension_end);
                    desc->rotation.z = read_float(&p, extension_end);
                    desc->scale.x = read_float(&p, extension_end);
                    desc->scale.y = read_float(&p, extension_end);
                    desc->scale.z = read_float(&p, extension_end);
                    desc->position.x = read_float(&p, extension_end);
                    desc->position.y = read_float(&p, extension_end);
                    desc->position.z = read_float(&p, extension_end);
                    if (!desc->scale.x || !desc->scale.y || !desc->scale.z)
                        native_fail("zero moving stage JObj scale");
                }
                if (stage_siblings[0] != NONE ||
                    read_u32(&p, extension_end) != 1 ||
                    read_u32(&p, extension_end) != 21)
                    native_fail("unsupported moving stage animation table");
                unsigned stage_track_count = 0;
                for (unsigned i = 0; i < 21; i++) {
                    unsigned child = read_u32(&p, extension_end);
                    unsigned sibling = read_u32(&p, extension_end);
                    unsigned anim_flags = read_u32(&p, extension_end);
                    unsigned aobj_flags = read_u32(&p, extension_end);
                    unsigned track_count = read_u32(&p, extension_end);
                    float end_frame = read_float(&p, extension_end);
                    if (child != stage_children[i] || sibling != stage_siblings[i] ||
                        anim_flags || aobj_flags || track_count > 8 ||
                        stage_track_count + track_count > 32 ||
                        (track_count && end_frame != 799.f) ||
                        (!track_count && end_frame != 0.f))
                        native_fail("unsupported moving stage animation node");
                    stage_anim[i].flags = anim_flags;
                    if (track_count) {
                        stage_anim[i].aobjdesc = &stage_aobj[i];
                        stage_aobj[i].flags = aobj_flags;
                        stage_aobj[i].end_frame = end_frame;
                        stage_aobj[i].fobjdesc = &stage_tracks[stage_track_count];
                    }
                    for (unsigned k = 0; k < track_count; k++) {
                        HSD_FObjDesc* track = &stage_tracks[stage_track_count++];
                        unsigned channel = read_u32(&p, extension_end);
                        unsigned fraction = read_u32(&p, extension_end);
                        unsigned slope = read_u32(&p, extension_end);
                        unsigned length = read_u32(&p, extension_end);
                        float start = read_float(&p, extension_end);
                        if (channel > 255 || fraction > 255 || slope > 255 ||
                            length == 0 || length > 512 ||
                            (size_t) (extension_end - p) < length)
                            native_fail("invalid moving stage FObj track");
                        track->type = channel;
                        track->frac_value = fraction;
                        track->frac_slope = slope;
                        track->length = length;
                        track->startframe = start;
                        track->ad = (u8*) p;
                        track->next = k + 1 < track_count ?
                                      &stage_tracks[stage_track_count] : NULL;
                        p += length;
                    }
                }
                if (stage_track_count != 18)
                    native_fail("moving stage animation track count changed");
                for (unsigned i = 0; i < 21; i++) {
                    stage_desc[i].child = stage_children[i] == NONE ? NULL :
                                          &stage_desc[stage_children[i]];
                    stage_desc[i].next = stage_siblings[i] == NONE ? NULL :
                                         &stage_desc[stage_siblings[i]];
                    stage_anim[i].child = stage_children[i] == NONE ? NULL :
                                           &stage_anim[stage_children[i]];
                    stage_anim[i].next = stage_siblings[i] == NONE ? NULL :
                                          &stage_anim[stage_siblings[i]];
                }
                if (stage_spawn.x != 24.591602325439453f ||
                    stage_spawn.y != -16.066001892089844f || stage_spawn.z != 0.f)
                    native_fail("course stage spawn descriptor changed");
                }
                if ((size_t) (extension_end - p) >= 8 &&
                    !memcmp(p, "BTTSPN1\0", 8)) {
                    p += 8;
                    unsigned spawn_map_head=read_u32(&p,extension_end),spawn_index=read_u32(&p,extension_end);
                    if ((!geometry_only&&(spawn_map_head!=416||spawn_index!=6)) ||
                        read_u32(&p, extension_end) != 2)
                        native_fail("course stage semantic spawn mapping changed");
                    for (unsigned i = 0; i < 2; ++i) {
                        unsigned source = read_u32(&p, extension_end);
                        HSD_Joint* desc = &stage_spawn_desc[i];
                        desc->flags = read_u32(&p, extension_end);
                        /* The original HSD_JObjMakeMatrix honours classical
                         * scaling; with the unit scales required below it
                         * leaves the spawn translation unchanged. */
                        if ((!geometry_only&&source != (i ? 71484u : 71100u)) ||
                            desc->flags & ~JOBJ_CLASSICAL_SCALE)
                            native_fail("unsupported fighter spawn JObj ancestor");
                        desc->rotation.x = read_float(&p, extension_end);
                        desc->rotation.y = read_float(&p, extension_end);
                        desc->rotation.z = read_float(&p, extension_end);
                        desc->scale.x = read_float(&p, extension_end);
                        desc->scale.y = read_float(&p, extension_end);
                        desc->scale.z = read_float(&p, extension_end);
                        desc->position.x = read_float(&p, extension_end);
                        desc->position.y = read_float(&p, extension_end);
                        desc->position.z = read_float(&p, extension_end);
                        /* The spawn joint's own rotation and scale apply after
                         * its translation, so its world origin is unchanged
                         * (GrTPe.dat's has scale 10); only its ancestor must
                         * be identity. HSD_JObjMakeMatrix computes both. */
                        if (!isfinite(desc->rotation.x) || !isfinite(desc->rotation.y) ||
                            !isfinite(desc->rotation.z) || !isfinite(desc->scale.x) ||
                            !isfinite(desc->scale.y) || !isfinite(desc->scale.z) ||
                            !desc->scale.x || !desc->scale.y || !desc->scale.z ||
                            (i == 0 && (desc->rotation.x != 0.f || desc->rotation.y != 0.f ||
                                        desc->rotation.z != 0.f || desc->scale.x != 1.f ||
                                        desc->scale.y != 1.f || desc->scale.z != 1.f)))
                            native_fail("unsupported fighter spawn JObj transform");
                    }
                    stage_spawn_desc[0].child = &stage_spawn_desc[1];
                    stage_spawn_tree_packaged = true;
                }
                if ((size_t) (extension_end - p) >= 8 &&
                    (!memcmp(p, "BTTCOR1\0", 8) || !memcmp(p, "BTTCOR2\0", 8) ||
                     !memcmp(p, "BTTCOR3\0", 8))) {
#ifdef NATIVE_SCENE_PROBE
                    native_course_package(&p, extension_end);
#else
                    p += 8;
                    (void) read_u32(&p, extension_end);
                    unsigned course_bytes = read_u32(&p, extension_end);
                    unsigned course_relocs = read_u32(&p, extension_end);
                    (void) read_u32(&p, extension_end);
                    (void) read_u32(&p, extension_end);
                    if (course_relocs > 8192 || course_bytes > 256 * 1024 ||
                        (size_t) (extension_end - p) < course_bytes + 4 * course_relocs)
                        native_fail("invalid course archive package size");
                    p += course_bytes + 4 * course_relocs;
                    if ((size_t)(extension_end-p)<24 || memcmp(p,"BTTITC1\0",8))
                        native_fail("invalid item common footer");
                    p+=8;(void)read_u32(&p,extension_end);
                    unsigned item_prefix=read_u32(&p,extension_end);
                    unsigned item_relocs=read_u32(&p,extension_end);
                    (void)read_u32(&p,extension_end);
                    if(item_prefix>65536 || item_relocs>4096 ||
                       (size_t)(extension_end-p)<item_prefix+4*item_relocs)
                        native_fail("invalid item common package size");
                    p+=item_prefix+4*item_relocs;
                    if((size_t)(extension_end-p)<16 || memcmp(p,"BTTINI1\0",8))
                        native_fail("invalid startup auxiliary footer");
                    p+=8;unsigned toy_size=read_u32(&p,extension_end),player_size=read_u32(&p,extension_end);
                    if(toy_size!=19144 || player_size!=392 || (size_t)(extension_end-p)<toy_size+player_size)
                        native_fail("invalid startup auxiliary size");
                    p+=toy_size+player_size;
#endif
                }
                if ((size_t) (extension_end - p) < 36 ||
                    memcmp(p, "BTTFCB1\0", 8))
                    native_fail("invalid fighter ECB footer");
                p += 8;
                int16_t ecb_bones[6];
                for (unsigned i = 0; i < 6; i++) {
                    int16_t index = (int16_t) read_u16(&p, extension_end);
                    if (index < 0 || index >= (int) part_count)
                        native_fail("fighter ECB joint outside costume tree");
                    ecb_bones[i] = index;
                }
                fighter_ecb_source.unk0 = ecb_bones[0];
                fighter_ecb_source.unk2 = ecb_bones[1];
                fighter_ecb_source.unk4 = ecb_bones[2];
                fighter_ecb_source.unk6 = ecb_bones[3];
                fighter_ecb_source.unk8 = ecb_bones[4];
                fighter_ecb_source.unkA = ecb_bones[5];
                fighter_ecb_source.unkC = read_float(&p, extension_end);
                fighter_ecb_source.ledge_snap_x = read_float(&p, extension_end);
                fighter_ecb_source.ledge_snap_y = read_float(&p, extension_end);
                fighter_ecb_source.ledge_snap_height = read_float(&p, extension_end);
                if (fighter_ecb_source.unkC < 0.f ||
                    fighter_ecb_source.ledge_snap_x < 0.f ||
                    fighter_ecb_source.ledge_snap_y < 0.f ||
                    fighter_ecb_source.ledge_snap_height < 0.f)
                    native_fail("invalid fighter ECB geometry");
            }
            if (p < extension_end) {
                if ((size_t) (extension_end - p) < 8 + 8 + 23 * 4 ||
                    memcmp(p, "BTTPCO1\0", 8))
                    native_fail("invalid PlCo common table footer");
                p += 8;
                uint32_t public_offset = read_u32(&p, extension_end);
                uint32_t body_size = read_u32(&p, extension_end);
                uint32_t targets[23];
                for (unsigned i = 0; i < 23; ++i)
                    targets[i] = read_u32(&p, extension_end);
                if (body_size > 0x40000 ||
                    (size_t) (extension_end - p) < body_size)
                    native_fail("invalid PlCo common table body size");
#ifdef NATIVE_SCENE_PROBE
                if (scene_start_probe)
                    native_scene_plco_prepare(p, body_size, public_offset,
                                              targets);
                if (scene_start_probe)
                    native_scene_part_maps_check(joint_to_part, part_count,
                                                 part_to_joint, 0x36);
#endif
                p += body_size;
                parse_character_sections(&p, extension_end, descs, joint_count);
                if ((size_t) (extension_end - p) >= 8 && !memcmp(p, "BTTSFT1\0", 8)) {
                    p += 8;
                    unsigned sub_kind = read_u32(&p, extension_end);
                    unsigned sub_joint_count = read_u32(&p, extension_end);
                    if (!sub_joint_count || sub_joint_count > MAX_JOINTS)
                        native_fail("invalid sub-fighter skeleton count");
                    HSD_Joint* sub_descs = HSD_MemAlloc(sub_joint_count * sizeof(*sub_descs));
                    Mtx* sub_inverse_bind = HSD_MemAlloc(sub_joint_count * sizeof(Mtx));
                    parse_joint_rows(&p, extension_end, sub_descs, sub_inverse_bind, sub_joint_count);
#ifdef NATIVE_SCENE_PROBE
                    if (scene_start_probe) native_scene_sub_fighter_begin(sub_kind);
#endif
                    parse_character_sections(&p, extension_end, sub_descs, sub_joint_count);
#ifdef NATIVE_SCENE_PROBE
                    if (scene_start_probe) native_scene_sub_fighter_end();
#endif
                }
            } else if (scene_start_probe) {
                native_fail("scene startup requires PlCo common table");
            }
            if (p != extension_end) native_fail("trailing Wait motion data");
            p = end;
        }
        if (p != end) native_fail("trailing fighter data");
    }
    if (native_integrated_course) native_scheduler_init_integrated();
    else if (course_init_probe || native_integrated_course) native_scheduler_init_items();
    else native_scheduler_init();
    if (scene_start_probe && !stage_spawn_tree_packaged)
        native_fail("scene startup requires typed GrTPc spawn JObj");
    if (wait_stage_package) {
        /* Ground_801C39C0 and Ground_801C3BB4 derive these fields from
         * semantic joints 0x94..0x98. The converted source joints are
         * ordinary identity-parent transforms, so their world positions
         * are the packaged translations. */
        stage_info.grkind = native_setup.stage;
        stage_info.cam_info.cam_x_offset = stage_semantic[0].x;
        stage_info.cam_info.cam_y_offset = stage_semantic[0].y;
        stage_info.cam_info.cam_bounds.left =
            fminf(stage_semantic[1].x, stage_semantic[2].x) - stage_semantic[0].x;
        stage_info.cam_info.cam_bounds.right =
            fmaxf(stage_semantic[1].x, stage_semantic[2].x) - stage_semantic[0].x;
        stage_info.cam_info.cam_bounds.bottom =
            fminf(stage_semantic[1].y, stage_semantic[2].y) - stage_semantic[0].y;
        stage_info.cam_info.cam_bounds.top =
            fmaxf(stage_semantic[1].y, stage_semantic[2].y) - stage_semantic[0].y;
        stage_info.blast_zone.left =
            fminf(stage_semantic[3].x, stage_semantic[4].x) - stage_semantic[0].x;
        stage_info.blast_zone.right =
            fmaxf(stage_semantic[3].x, stage_semantic[4].x) - stage_semantic[0].x;
        stage_info.blast_zone.bottom =
            fminf(stage_semantic[3].y, stage_semantic[4].y) - stage_semantic[0].y;
        stage_info.blast_zone.top =
            fmaxf(stage_semantic[3].y, stage_semantic[4].y) - stage_semantic[0].y;
    }
    *HSD_RandSeedPtr = initial_seed;
    HSD_AObjInitAllocData();
    HSD_IDInitAllocData();
    HSD_IDSetup();
    HSD_VecInitAllocData();
    HSD_MtxInitAllocData();
    HSD_RObjInitAllocData(); /* initialize.c HSD_ObjInit: joint constraints */
#ifdef NATIVE_SCENE_PROBE
    if (course_init_probe) {
        init_stage_collision_runtime(false);
        native_course_begin();
        return 0;
    }
    if (scene_start_probe) native_target_scene_prepare();
    if(native_integrated_course) {
        stage_runtime_map.verts=stage_vertices;stage_runtime_map.vert_count=stage_vertex_count;
        stage_runtime_map.lines=stage_lines;stage_runtime_map.line_count=stage_line_count;
        stage_runtime_map.joints=stage_joints;stage_runtime_map.joint_count=stage_collision_joint_count;
        for(unsigned g=0;g<MapLineGroup_Count;++g)stage_runtime_map.ranges[g]=stage_ranges[g];
        if(stage_virtual)native_course_virtual_prepare(stage_virtual_trailer,stage_virtual_trailer_end,&stage_runtime_map);
        native_course_integrated_prepare(&stage_runtime_map);
        native_target_scene_spawn();
        native_course_integrated_finish();
        native_scene_startup_finish();
        if(native_integrated_course) {
            if(!status_package)native_fail("startup timing package required");
            native_status_prepare(status_package);
            native_integrated_tick_prepare();
            if(native_integrated_course){extern void native_landing_effect_prepare(const char*);if(!effect_package)native_fail("landing effect package required");native_landing_effect_prepare(effect_package);}
            if(!controller_timeline)native_fail("controller timeline required");
            if(route_server){
                extern void native_controller_prepare_server(const char*,unsigned);
                extern void native_route_serve(bool);
                native_controller_prepare_server(controller_timeline,samples);
                if(route_arena){extern void native_route_arena(void);native_route_arena();}
                native_route_serve(route_server_observe);
            }
            extern void native_controller_prepare(const char*,unsigned);
            native_controller_prepare(controller_timeline,samples);
            native_integrated_tick_run(samples);
        }
        free(allocation);return 0;
    }
#endif
    if (neutral_probe || scene_start_probe) {
        static HSD_Joint stage_wrapper_desc = {
            .scale = {1.f, 1.f, 1.f},
        };
        stage_model = HSD_JObjLoadJoint(&stage_desc[0]);
        stage_wrapper = HSD_JObjLoadJoint(&stage_wrapper_desc);
        HSD_JObjAddNext(stage_model, stage_wrapper);
        HSD_JObjAddAnimAll(stage_model, &stage_anim[0], NULL, NULL);
        HSD_JObjReqAnimAll(stage_model, 0.f);
        HSD_JObjWalkTree(stage_model, map_stage_joint, NULL);
        if (stage_joint_count != 21)
            native_fail("loaded moving stage joint count disagrees");
        HSD_JObjAnimAll(stage_model);
        init_stage_collision_runtime(true);
        if (scene_start_probe) {
            Vec3 resolved;
            stage_spawn_root = HSD_JObjLoadJoint(&stage_spawn_desc[0]);
            if (!stage_spawn_root || !HSD_JObjGetChild(stage_spawn_root))
                native_fail("fighter semantic spawn JObj did not load");
            stage_info.x280[0] = HSD_JObjGetChild(stage_spawn_root);
            lb_8000B1CC(stage_info.x280[0], NULL, &resolved);
            if (resolved.x != stage_spawn.x ||
                resolved.y != stage_spawn.y || resolved.z != stage_spawn.z)
                native_fail("live fighter spawn JObj disagrees with GrTPc source");
        }
    }
#ifdef NATIVE_SCENE_PROBE
    if (scene_start_probe) {
        native_target_scene_spawn();
        native_scene_startup_finish();
        free(allocation);
        return 0;
    }
#endif
    binding = HSD_MemAlloc(sizeof(*binding));
    /* One active headless player with rumble disabled. This is the original
     * Player_8003544C false branch, not a replacement for player spawn. */
    player_slots[0].player_state = 2;
    player_slots[0].flags.b0 = false;
    player_slots[0].pkind = Gm_PKind_Human;
    player_slots[0].ckind = native_setup.selection;
    binding->player_idx = 0;
    binding->pad_port = 0;
    for (unsigned i = 0; i < sizeof(binding->x8B0) / sizeof(binding->x8B0[0]); i++) {
        binding->x8B0[i].x10 = -1;
        binding->x8B0[i].x11 = -1;
    }
    binding->kind = native_setup.fighter; /* converter verifies absence of reserved parts */
    binding->parts = HSD_MemAlloc(MAX_JOINTS * sizeof(*binding->parts));
    if (neutral_probe) binding->cur_pos = stage_spawn;
    if (fighter_package) {
        ftData* character = HSD_MemAlloc(sizeof(*character));
        character->x0 = &fighter_attrs;
        if (wait_stage_package) character->x44 = &fighter_ecb_source;
        if (wait_part_package) character->x8 = &character_parts;
        if (wait_package) character->x24 = native_wait_choice_table();
        binding->ft_data = character;
        binding->x108_costume_joint = &descs[0];
        binding->co_attrs = fighter_attrs;
        ftCommonData* common = HSD_MemAlloc(sizeof(*common));
        common->x260_startShieldHealth = common_shield;
        common->horizontal_stick_deadzone = common_deadzone;
        common->x7E4_scaleZ = common_flatzone_scale;
        if (wait_neutral_package) {
            common->x7AC = common_magnify_timer;
            common->x7B0 = common_magnify_limit;
            common->x7B4_unkDamage = common_magnify_damage;
            common->x450 = common_nudge[0];
            common->x454 = common_nudge[1];
            common->x458 = common_nudge[2];
            common->x45C = common_nudge[3];
            common->x460 = common_nudge[4];
            common->horizontal_stick_deadzone = common_input[0];
            common->vertical_stick_deadzone = common_input[1];
            common->horizontal_stick_smash_deadzone = common_input[2];
            common->vertical_stick_smash_deadzone = common_input[3];
            common->analog_shoulder_deadzone = common_input[4];
            common->z_press_analog_value = common_input[5];
            common->shield_press_threshold = common_input[6];
            common->x6FC = common_input_x6fc;
            common->x7B8 = common_activity[0];
            common->x7BC = common_activity[1];
            common->x7C0 = common_activity[2];
            common->tap_jump_threshold = common_tap_jump_threshold;
            common->tap_jump_window = common_tap_jump_window;
            common->dash_smash_stick_threshold = common_dash_smash_threshold;
            common->dash_smash_window = common_dash_smash_window;
            common->xCC = common_vertical_smash[0];
            common->xD0 = common_vertical_smash[1];
            common->xD4 = common_vertical_smash[2];
            common->xD8 = common_vertical_smash[3];
            common->walk_stick_threshold = common_walk_threshold;
            common->x34 = common_turn_threshold;
            common->x90 = common_squat_threshold;
            common->x314 = common_escape_threshold;
            common->x318 = common_escape_window;
        }
        p_ftCommonData = common;
        binding->x34_scale = (Vec3) {player_scale, player_scale, 1.f};
        binding->facing_dir = binding->facing_dir1 = facing;
        binding->shield_health = common_shield;
        binding->motion_id = 14; /* ftCo_MS_Wait; full transition is pending. */
        binding->anim_id = 2; /* ftCo_SM_Wait1_0 from the original action table. */
        binding->ground_or_air = GA_Ground;
        binding->frame_speed_mul = 1.f;
#ifdef NATIVE_TRANSITION_PROBE
        binding->x18 = 0x155;
        binding->x1C_actionStateList = wait_action_states;
        binding->dmg.x18C8 = -1;
#endif
        if (wait_package) {
            static FighterPartsTable part_data;
            static FighterPartsTable* part_tables[Ft_Kind_Max];
            part_data.parts_num = joint_count;
            if (wait_part_package) {
                part_data.joint_to_part = joint_to_part;
                part_data.part_to_joint = part_to_joint;
            }
            part_tables[23] = &part_data;
            ftPartsTable = part_tables;
            binding->anim_cb = ftCo_Wait_Anim;
            if (wait_motion_package) {
                wait_anim_data[2].x10_animCurrFlags = 23;
                binding->x24 = wait_anim_data;
                binding->x28 = wait_blend;
                binding->x58C = 5;
            }
        }
    }
    static Fighter_804D6540_t* reserved[26];
    Fighter_804D6540 = reserved;
    HSD_JObj* root = HSD_JObjLoadJoint(&descs[0]);
    HSD_JObjWalkTree(root, map_joint, NULL);
    if (mapped != joint_count) native_fail("loaded joint count disagrees");
    unsigned bind_count = 0;
    for (unsigned i = 0; i < joint_count; i++) {
        topology[i][0] = joint_index(joints[i]->parent);
        topology[i][1] = joint_index(joints[i]->child);
        topology[i][2] = joint_index(joints[i]->next);
        bind_count += joints[i]->envelopemtx != NULL;
    }
    tree.type = tree_type;
    tree.flags = tree_flags;
    if (fighter_package) ftPartSetRotY(binding, 0, (float) M_PI_2 * facing);
    ftAnim_8006F4C8(binding, false, &tree);
    HSD_JObjReqAnimAll(root, 0.f);
    HSD_GObj* object = neutral_probe ?
        GObj_Create(HSD_GOBJ_CLASS_FIGHTER, HSD_GOBJ_PLINK_FIGHTER, 0) :
        GObj_Create(0, 0, 0);
    if (fighter_package) {
        object->user_data = binding;
        object->hsd_obj = root;
        binding->gobj = object;
        Fighter_UpdateModelScale(object);
        if (neutral_probe) {
            /* Original fighter ECB initializer; full Player/Fighter_Create
             * spawn and stage map startup are still outside this component. */
            ft_80081B38(object);
            if (binding->coll_data.floor.index != -1 ||
                binding->coll_data.floor.flags != 0 ||
                binding->coll_data.ecb_source.kind != ECBSource_JObj)
                native_fail("initial fighter ECB state disagrees");
        }
        if (transition_probe) {
#ifdef NATIVE_TRANSITION_PROBE
            ftAnim_8006FE48(object);
            if (HSD_CLASS_INFO(&ftIntpJObj)->head.nb_exist != joint_count)
                native_fail("interpolation JObj class count disagrees");
            for (unsigned i = 0; i < joint_count; i++) {
                if (!binding->parts[i].x4_jobj2 ||
                    binding->parts[i].x4_jobj2 == binding->parts[i].joint)
                    native_fail("interpolation part map disagrees");
            }
            Fighter_ChangeMotionState(object, 14, Ft_MF_None, 0.f, 1.f, 0.f, NULL);
            if (binding->motion_id != 14 || binding->anim_id != 2 ||
                binding->x8A4_animBlendFrames != 6.f ||
                binding->x3E4_fighterCmdScript.timer != 20.f ||
                binding->x3E4_fighterCmdScript.x8.u != wait_anim_data[2].xC + 1 ||
                binding->anim_cb != ftCo_Wait_Anim ||
                binding->input_cb != ftCo_Wait_IASA ||
                binding->phys_cb != ftCo_Wait_Phys ||
                binding->coll_cb != ftCo_Wait_Coll ||
                binding->cam_cb != ftCamera_UpdateCameraBox)
                native_fail("Wait transition state or callbacks disagree");
            transition_completed = true;
            for (unsigned frame = 1; frame <= command_frames; frame++) {
                binding->cur_anim_frame = (float) frame;
                ftAction_80073240(object);
            }
#else
            native_fail("transition probe executable unavailable");
#endif
        }
    }
    if (neutral_probe) {
#ifdef NATIVE_TRANSITION_PROBE
        HSD_GObj_SetupProc(object, Fighter_procAnim, 1);
        HSD_GObj_SetupProc(object, Fighter_procInput, 3);
        HSD_GObj_SetupProc(object, Fighter_procUpdate, 4);
        HSD_GObj_SetupProc(object, Fighter_procMap, 6);
#else
        native_fail("neutral probe executable unavailable");
#endif
    } else {
        HSD_GObj_SetupProc(object, advance, 0);
    }
    for (tick = 0; tick < samples; tick++) HSD_GObj_RunProcs();
    float final_model_scale = fighter_package ? root->scale.x : 0.f;
    HSD_GObjFree(object);
    if (binding->x8AC_animSkeleton)
        HSD_JObjRemoveAll(binding->x8AC_animSkeleton);
    HSD_JObjRemoveAll(root);
    if (stage_wrapper) HSD_JObjRemoveAll(stage_wrapper);
    if (HSD_CLASS_INFO(&hsdJObj)->head.nb_exist || HSD_IDGetAllocData()->used ||
        HSD_AObjGetAllocData()->used || HSD_FObjGetAllocData()->used ||
        HSD_VecGetAllocData()->used || HSD_MtxGetAllocData()->used ||
        gobj_alloc_data.used || gobjproc_alloc_data.used)
        native_fail("live engine objects remain after skeleton teardown");
    printf("{\"scope\":\"%s\",\"samples\":%lu,\"joints\":%u,"
           "\"tracks\":%u,\"matrices\":%u,\"digest\":\"%016llx\","
           "\"live_objects_after_teardown\":0,\"inverse_bind_matrices\":%u,\"topology\":[",
           transition_probe ? "native_wait_transition_probe" :
           wait_motion_package ? "native_wait_animation_only" :
           wait_package ? "native_wait1_callback" :
           fighter_package ? "native_fighter_idle_pose" : "native_costume_skeleton",
           samples, joint_count, track_count,
           matrix_count, (unsigned long long) digest, bind_count);
    for (unsigned i = 0; i < joint_count; i++)
        printf("%s[%d,%d,%d]", i ? "," : "", topology[i][0], topology[i][1], topology[i][2]);
    if (fighter_package)
        printf("],\"motion_id\":%d,\"anim_id\":%d,\"ground_or_air\":%d,"
               "\"facing\":%.0f,\"model_scale\":%.9g,\"shield_health\":%.9g,"
               "\"wait_callbacks\":%u,\"wait_selections\":%u,"
               "\"first_selection_id\":%u,\"last_selection_id\":%u,"
               "\"initial_seed\":%u,\"seed_after\":%u,"
               "\"transition_completed\":%s,\"callbacks_installed\":%s,"
               "\"command_timer\":%.9g,\"blend_frames\":%.9g,"
               "\"command_frames\":%u,\"command_cursor_null\":%s,"
               "\"texture_output_commands\":%u}",
               binding->motion_id, binding->anim_id, binding->ground_or_air,
               binding->facing_dir, final_model_scale, binding->shield_health,
               wait_callbacks, wait_selections, first_selection_id, last_selection_id,
               initial_seed, *HSD_RandSeedPtr,
               transition_completed ? "true" : "false",
               transition_completed ? "true" : "false",
               binding->x3E4_fighterCmdScript.timer,
               binding->x8A4_animBlendFrames, command_frames,
               binding->x3E4_fighterCmdScript.x8.u ? "false" : "true",
               texture_output_commands);
    else printf("]}");
    putchar('\n');
    native_host_shutdown();
    return 0;
}
