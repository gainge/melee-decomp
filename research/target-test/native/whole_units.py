"""Original translation units compiled whole, and their host patches.

A whole unit is compiled from its original file with only the asserted,
single-match patches below. Definitions previously extracted from it into
generated helpers are removed from those helpers. Removal refuses to drop a
helper definition that differs from the original text unless its patch is
registered here, so a host fix cannot disappear silently.
"""
from pathlib import Path
import re

from definitions import FIGHTER_RUNTIME
import rng_steer

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]

# Compiled whole, in this order. Pointer/integer casts are errors here so each
# 64-bit pointer hazard is patched explicitly.
UNITS = [
    'src/melee/lb/lbcommand.c',
    'src/melee/ft/ftaction.c',
    'src/melee/mp/mplib.c',
    'src/melee/mp/mpcoll.c',
    'src/melee/ft/ftcoll.c',
    'src/melee/ft/ftcommon.c',
    'src/melee/ft/ft_081B.c',
    # Common actions the qualified references reach next (frontier.py).
    'src/melee/ft/kinds/ftCommon/ftCo_Ottotto.c',
    'src/melee/ft/kinds/ftCommon/ftCo_Jump.c',
    'src/melee/ft/kinds/ftCommon/ftCo_JumpAerial.c',
    'src/melee/ft/kinds/ftCommon/ftCo_AttackAir.c',
    'src/melee/ft/kinds/ftCommon/ftCo_FallSpecial.c',
    'src/melee/ft/kinds/ftCommon/ftCo_PassiveWall.c',
    # Pichu's remaining common motion-table units, ported eagerly.
    'src/melee/ft/kinds/ftCommon/ftCo_0C35.c',
    'src/melee/ft/kinds/ftCommon/ftCo_0C60.c',
    'src/melee/ft/kinds/ftCommon/ftCo_0D72.c',
    'src/melee/ft/kinds/ftCommon/ftCo_0D8E.c',
    'src/melee/ft/kinds/ftCommon/ftCo_0D95.c',
    'src/melee/ft/kinds/ftCommon/ftCo_AirCatch.c',
    'src/melee/ft/kinds/ftCommon/ftCo_Attack100.c',
    'src/melee/ft/kinds/ftCommon/ftCo_AttackDash.c',
    'src/melee/ft/kinds/ftCommon/ftCo_AttackS4.c',
    'src/melee/ft/kinds/ftCommon/ftCo_BarrelWait.c',
    'src/melee/ft/kinds/ftCommon/ftCo_Bury.c',
    'src/melee/ft/kinds/ftCommon/ftCo_CaptureCut.c',
    'src/melee/ft/kinds/ftCommon/ftCo_CaptureKoopa.c',
    'src/melee/ft/kinds/ftCommon/ftCo_CapturePulled.c',
    'src/melee/ft/kinds/ftCommon/ftCo_Catch.c',
    'src/melee/ft/kinds/ftCommon/ftCo_CatchCut.c',
    'src/melee/ft/kinds/ftCommon/ftCo_CatchPull.c',
    'src/melee/ft/kinds/ftCommon/ftCo_CliffAttack.c',
    'src/melee/ft/kinds/ftCommon/ftCo_CliffClimb.c',
    'src/melee/ft/kinds/ftCommon/ftCo_CliffEscape.c',
    'src/melee/ft/kinds/ftCommon/ftCo_CliffJump.c',
    'src/melee/ft/kinds/ftCommon/ftCo_CliffWait.c',
    'src/melee/ft/kinds/ftCommon/ftCo_Damage.c',
    'src/melee/ft/kinds/ftCommon/ftCo_DamageBind.c',
    'src/melee/ft/kinds/ftCommon/ftCo_DamageFall.c',
    'src/melee/ft/kinds/ftCommon/ftCo_DamageIce.c',
    'src/melee/ft/kinds/ftCommon/ftCo_DamageScrew.c',
    'src/melee/ft/kinds/ftCommon/ftCo_DamageSong.c',
    'src/melee/ft/kinds/ftCommon/ftCo_Down.c',
    'src/melee/ft/kinds/ftCommon/ftCo_DownAttack.c',
    'src/melee/ft/kinds/ftCommon/ftCo_DownBound.c',
    'src/melee/ft/kinds/ftCommon/ftCo_DownDamage.c',
    'src/melee/ft/kinds/ftCommon/ftCo_DownSpot.c',
    'src/melee/ft/kinds/ftCommon/ftCo_DownStand.c',
    'src/melee/ft/kinds/ftCommon/ftCo_EscapeAir.c',
    'src/melee/ft/kinds/ftCommon/ftCo_FallAerial.c',
    'src/melee/ft/kinds/ftCommon/ftCo_FlyReflect.c',
    'src/melee/ft/kinds/ftCommon/ftCo_Furafura.c',
    'src/melee/ft/kinds/ftCommon/ftCo_ItemThrow.c',
    # Parasol states: Peach's up special opens her parasol into them
    # (ftPe_MS_ItemParasolOpen/Fall run these callbacks).
    'src/melee/ft/kinds/ftCommon/ftCo_ItemParasolDamageFall.c',
    'src/melee/ft/kinds/ftCommon/ftCo_ItemParasolFall.c',
    'src/melee/ft/kinds/ftCommon/ftCo_ItemParasolFallSpecial.c',
    'src/melee/ft/kinds/ftCommon/ftCo_ItemParasolOpen.c',
    'src/melee/ft/kinds/ftCommon/ftCo_JumpAerialF1.c',
    'src/melee/ft/kinds/ftCommon/ftCo_Landing.c',
    'src/melee/ft/kinds/ftCommon/ftCo_MissFoot.c',
    'src/melee/ft/kinds/ftCommon/ftCo_Pass.c',
    'src/melee/ft/kinds/ftCommon/ftCo_Passive.c',
    'src/melee/ft/kinds/ftCommon/ftCo_PassiveCeil.c',
    'src/melee/ft/kinds/ftCommon/ftCo_PassiveStand.c',
    'src/melee/ft/kinds/ftCommon/ftCo_Rebound.c',
    'src/melee/ft/kinds/ftCommon/ftCo_RunBrake.c',
    'src/melee/ft/kinds/ftCommon/ftCo_RunDirect.c',
    'src/melee/ft/kinds/ftCommon/ftCo_ShieldBreakDown.c',
    'src/melee/ft/kinds/ftCommon/ftCo_ShieldBreakFall.c',
    'src/melee/ft/kinds/ftCommon/ftCo_ShieldBreakFly.c',
    'src/melee/ft/kinds/ftCommon/ftCo_ShieldBreakStand.c',
    'src/melee/ft/kinds/ftCommon/ftCo_SquatRv.c',
    'src/melee/ft/kinds/ftCommon/ftCo_SquatWait.c',
    'src/melee/ft/kinds/ftCommon/ftCo_StopCeil.c',
    'src/melee/ft/kinds/ftCommon/ftCo_StopWall.c',
    'src/melee/ft/kinds/ftCommon/ftCo_Throw.c',
    'src/melee/ft/kinds/ftCommon/ftCo_TurnRun.c',
    'src/melee/ft/kinds/ftCommon/ftpickupitem.c',
    # Common fighter engine units Pichu's motion table reaches, ported eagerly.
    'src/melee/ft/ftlib.c',
    'src/melee/ft/ftdevice.c',
    'src/melee/ft/ftdynamics.c',
    'src/melee/ft/ftcliffcommon.c',
    'src/melee/ft/ft_084E.c',
    'src/melee/ft/ft_0877.c',
    'src/melee/ft/ft_0881.c',
    'src/melee/ft/ft_0892.c',
    'src/melee/ft/ft_0C31.c',
    'src/melee/ft/ft_0C88.c',
    'src/melee/ft/ft_0CD3.c',
    'src/melee/ft/ft_0CDD.c',
    'src/melee/ft/ft_0CDF.c',
    'src/melee/ft/ft_0CE3.c',
    'src/melee/ft/ft_0D31.c',
    'src/melee/ft/ft_0D4D.c',
    'src/melee/ft/ft_0DF1.c',
    'src/melee/ft/ftCo_800C7590.c',
    'src/melee/ft/ftCo_800C7CA0.c',
    # Smash-attack charge and the two-part forward smash, reached by every
    # fighter's AttackS4/Hi4/Lw4.
    'src/melee/ft/ft_0DF0.c',
    'src/melee/ft/ftattacks4combo.c',
    # Taking damage and knockback (Falco's course hazard is the first reached
    # hit): damage application, wall/ceiling reflection and flight helpers.
    'src/melee/ft/ftCo_800C7434.c',
    'src/melee/ft/ftCo_800C703C.c',
    'src/melee/ft/ft_0763.c',
    'src/melee/ft/ft_07C1.c',
    'src/melee/ft/ft_0CD1.c',
    'src/melee/ft/ftswing.c',
    # Player, library and crowd units the fighter code reaches, ported eagerly.
    'src/melee/sfx/crowdsfx.c',
    'src/melee/sfx/crowdsfx_1.c',
    'src/melee/pl/player.c',
    'src/melee/pl/pl_040D.c',
    'src/melee/pl/pltrick.c',
    'src/melee/lb/lbvector.c',
    'src/melee/lb/lb_00F9.c',
    'src/melee/lb/lbcollision.c',
    'src/melee/lb/lb_00CE.c',
    # Joint/animation helpers; Mario's cape attaches through lb_8000C2F8.
    'src/melee/lb/lb_00B0.c',
    # Item accessors shared by the supported articles (Mario's cape).
    'src/melee/it/it_26B1.c',
    # Shared item helpers: knockback, destruction and stage-object damage.
    'src/melee/it/itzako.c',
    # Item terrain collision: thrown, dropped and bouncing articles (Peach's
    # turnips) and Pichu's Thunder.
    'src/melee/it/itgroundcoll.c',
    # Item script interpreter; generic articles run their decoded scripts here.
    'src/melee/it/itanimlist.c',
    # Registered fighters' own units (definitions.FIGHTER_RUNTIME); family
    # members share theirs.
    *dict.fromkeys(unit for runtime in FIGHTER_RUNTIME.values() for unit in runtime.units),
    # Stage joint/material animation: animated collision joints (the Ice
    # Climbers' course).
    'src/melee/gr/granime.c',
    # Joint constraints: attached effect models follow their joints.
    'src/sysdolphin/baselib/robj.c',
    'src/melee/lb/lbtrigf.c',
    'src/MSL/float.c',
]

# Generated units linked only into the scene executable, with the item runtime.
SCENE_ONLY = {'whole_itanimlist.c'}

# MWCC's bool is MSL's int (src/MSL/stdbool.h). Item terrain collision ORs the
# floor result with wall (4, 8) and ceiling (2) bits in bool locals and returns,
# and callers test the bits (`& 0xE` bounces, `& 1` lands); a host _Bool would
# collapse a wall hit to 1, a landing.
_MASK_BOOL = 'MWCC bool is an int: the terrain collision mask (floor 1, ceiling 2, walls 4/8) must survive'


# Raw guest-byte views of an item script cell (itanimlist.c).
_ITEM_CELL = ('decoded item cells keep the guest word in their high half (command_native.c); '
              'the 8-byte host cell cannot be reinterpreted as guest bytes')

# source -> [(original, replacement, reason[, count])]; each original must
# occur exactly once, or exactly `count` times when given.
PATCHES = {
    'src/melee/gr/granime.c': [
        ('void grAnime_801C8138(HSD_GObj* gobj, enum_t arg1, bool arg2)',
         'void grAnime_801C8138(HSD_GObj* gobj, enum_t arg1, s32 arg2)',
         'MWCC bool is an int; arg2 is an animation index (negative skips) that a host _Bool '
         'would collapse to 0 or 1'),
        ('bool grAnime_801C83D0(HSD_GObj* gobj, bool arg1, enum_t arg2)',
         'bool grAnime_801C83D0(HSD_GObj* gobj, s32 arg1, enum_t arg2)',
         'MWCC bool is an int; arg1 is the joint index grAnime_801C8318 looks up'),
    ],
    'src/melee/ft/kinds/ftCommon/ftCo_Escape.c': [
        ('FtMotionId msid, bool arg2)', 'FtMotionId msid, int arg2)',
         'MWCC bool is an int; the roll passes PlCo common data x324 (5) through it into '
         'escape.x0, which a host _Bool would store as 1', 4),
        ('FtMotionId msid,\n                                       bool arg2);',
         'FtMotionId msid,\n                                       int arg2);',
         'the prototypes of the definitions above', 3),
        ('FtMotionId msid,\n                                       bool);',
         'FtMotionId msid,\n                                       int);',
         'the prototype of ftCo_800992A8 above'),
    ],
    'src/melee/ft/ftcolanim.c': [
        ('bool ftCo_800BFFD0(Fighter* fp, FtColAnim arg1, bool arg2)',
         'bool ftCo_800BFFD0(Fighter* fp, FtColAnim arg1, int arg2)',
         "the overlay lifetime is an int count; see build_host_headers.py's ftcolanim.h entry"),
    ],
    'src/melee/it/itzako.c': [
        ('    item->xDD4_itemVar.gamewatch.attr = arg_attr_address;',
         '    item->xDD4_itemVar.gamewatch.attr = (u32) (uintptr_t) arg_attr_address;',
         'gamewatch.attr is a GameCube-width word on the host (build_host_headers.py); '
         'nothing reads it'),
    ],
    'src/melee/it/kinds/itlinkhookshot.c': [
        ('        *(&y + 6) = (f32) (x * guess);\n        return *(&y + 6);',
         '        y = (f32) (x * guess);\n        return y;',
         'a stack-slot matching hack: the store goes six floats past the volatile local, out '
         'of bounds on the host; the volatile store and reload round the root to f32 either way'),
        ('    arg2->z *= inv;\n    return len;\n}\n\ns32 it_802A3D90(ItemLink* item_link)',
         '    arg2->z *= inv;\n    return len;\n}\n\n'
         'static inline float it_802A3C98_inline(Vec3* arg0, Vec3* arg1, Vec3* arg2)\n'
         '{\n'
         '    f32 inv;\n'
         '    f32 len;\n'
         '    arg2->x = arg0->x - arg1->x;\n'
         '    arg2->y = arg0->y - arg1->y;\n'
         '    arg2->z = arg0->z - arg1->z;\n\n'
         '    len = sqrtf(arg2->x * arg2->x + arg2->y * arg2->y + arg2->z * arg2->z);\n'
         '    if (len == (f64) 0.0F) {\n'
         '        inv = (f64) 0.0F;\n'
         '    } else {\n'
         '        inv = (f64) 1.0F / len;\n'
         '    }\n'
         '    arg2->x *= inv;\n'
         '    arg2->y *= inv;\n'
         '    arg2->z *= inv;\n'
         '    return len;\n'
         '}\n'
         '#define it_802A3C98 it_802A3C98_inline\n\n'
         's32 it_802A3D90(ItemLink* item_link)',
         'MWCC inlines it_802A3C98 into every later caller in this unit and contracts the '
         'inlined copies (fmadds), while the out-of-line symbol the Yo-Yo, belay string and '
         'Grapple Beam call stays unfused; the later callers use a static copy the contraction '
         'record covers'),
        ('        temp_f1 = item_owner->scl * item->xCC_item_attr->x60_scale;',
         '        temp_f1 = (item->owner->classifier == HSD_GOBJ_CLASS_FIGHTER\n'
         '                       ? GET_FIGHTER(item->owner)->x34_scale.y\n'
         '                       : item_owner->scl) *\n'
         '                  item->xCC_item_attr->x60_scale;',
         'the owner is read through Item; for a fighter owner (the Grapple Beam) the GameCube '
         'Item.scl offset (+0x38) is Fighter x34_scale.y, which the host layout moves'),
    ],
    'src/melee/ft/kinds/ftLink/ftlinkspecialhi.c': [
        ('    Fighter* fp = GET_FIGHTER(gobj)->dat_attrs;\n'
         '    if (ft_CheckGroundAndLedge(gobj, 0)) {\n'
         '        ftCo_LandingFallSpecial_Enter(gobj, false, fp->facing_dir1);',
         '    ftLk_DatAttrs* da = GET_FIGHTER(gobj)->dat_attrs;\n'
         '    if (ft_CheckGroundAndLedge(gobj, 0)) {\n'
         '        ftCo_LandingFallSpecial_Enter(gobj, false, da->x30);',
         'the decomp reads the landing lag through a Fighter* view of the special attributes; '
         'Fighter facing_dir1 is at +0x30 on the GameCube (ftLk_DatAttrs x30), which the '
         'host Fighter layout moves'),
    ],
    'src/melee/it/kinds/itlinkarrow.c': [
        ('MTXDegToRad((lookup_table[8] * rand) + lookup_table[0])',
         'MTXDegToRad(fmaf(lookup_table[8], rand, lookup_table[0]))',
         'MWCC fuses the spread angle (fmadds); the site trace cannot pair loads through '
         'the variable table index with the original instruction', 2),
        ('temp_r3 = (f32*) &it_803F6A28 + ip->xDD4_itemVar.linkarrow.x9C;\n'
         '        var_f32 = MTXDegToRad((temp_r3[31] * rand) + temp_r3[23]);',
         'temp_r3 = &it_803F6A84[ip->xDD4_itemVar.linkarrow.x9C];\n'
         '        var_f32 = MTXDegToRad(fmaf(temp_r3[8], rand, temp_r3[0]));',
         'the stuck wobble reads it_803F6A84 at its GameCube offset from the 0x50-byte state '
         'table it_803F6A28 (23 floats); the host table holds pointers, so the read lands '
         'inside it. The spread is the same fused angle as itLinkArrow_802A81C4', 2),
    ],
    'src/sysdolphin/baselib/psdisp.c': [
        ('    STATIC_ASSERT(sizeof(buckets[0]) == 8);\n', '',
         'a sort bucket is two particle pointers, 16 bytes on the host'),
    ],
    'src/melee/it/itanimlist.c': [
        ('((u16*) cmd->x8.u)[0]', 'NATIVE_ITEM_U16(cmd->x8.u, 0)', _ITEM_CELL, 2),
        ('((u16*) cmd->x8.u)[1]', 'NATIVE_ITEM_U16(cmd->x8.u, 1)', _ITEM_CELL, 2),
        ('((s16*) cmd->x8.u)[0]', '((s16) NATIVE_ITEM_U16(cmd->x8.u, 0))', _ITEM_CELL, 3),
        ('((s16*) cmd->x8.u)[1]', '((s16) NATIVE_ITEM_U16(cmd->x8.u, 1))', _ITEM_CELL, 3),
        ('((u8*) cmd->x8.u)[2]', 'NATIVE_ITEM_U8(cmd->x8.u, 2)', _ITEM_CELL, 7),
        ('((u8*) cmd->x8.u)[3]', 'NATIVE_ITEM_U8(cmd->x8.u, 3)', _ITEM_CELL),
        ('*(u32*) cmd->x8.u', 'NATIVE_ITEM_U32(cmd->x8.u)', _ITEM_CELL),
        ('s32 opcode = ptr->opcode;', 's32 opcode = (NATIVE_ITEM_U16(cmd->x8.u, 0) >> 2) & 0xFF;',
         'itAnimlistCmdUnk.opcode is bits 9..2 of the guest halfword; the host cell holds the guest word separately'),
        ('cmd->x8.u = (union CmdUnion*) (ptr + 1);', 'cmd->x8.u = cmd->x8.u + 1;',
         'ptr + 1 steps one 4-byte guest word; the host cursor steps one 8-byte cell per guest word'),
    ],
    'src/melee/mp/mplib.c': [
        ('            HSD_ASSERTREPORT(line, 0, "%s:%d:not found lineID=%d\\n",          \\\n'
         '                             __FILE__, line, line_id);',
         '            native_fail("invalid course line ID");',
         'out-of-range line IDs fail explicitly'),
    ] + [(f'static {decl};', f'{decl};',
          'native course loader and geometry diagnostics read the runtime collision arrays')
         for decl in ('MapCollData* mpLib_804D64B4', 'CollVtx* groundCollVtx',
                      'CollLine* groundCollLine', 'CollJoint* groundCollJoint',
                      'CollJoint* jointListStart', 'CollJoint* jointListEnd')] + [
        ('        coll_data = &mpLib_803BF760;',
         '        native_fail("unsupported missing runtime course collision");',
         'courses supply runtime collision data'),
        ('(int) groundCollLine + line_offset', '(char*) groundCollLine + line_offset',
         '64-bit pointer: byte offset from the host CollLine array', 8),
        ('flags_base[result * 2]', 'groundCollLine[result].flags',
         'CollLine holds a host pointer; the two-word stride is guest-only', 2),
        ('flags_base[start_id * 2]', 'groundCollLine[start_id].flags',
         'CollLine holds a host pointer; the two-word stride is guest-only'),
        ('sqrtf_store(x_f2 + y_f0, sqrt_tmp - 4)', 'sqrtf_store(x_f2 + y_f0, sqrt_tmp)',
         'mpLib_80056C54 stores its square root through a pointer before the array to land on '
         'the original\'s dead stack slot; on the host that write is out of bounds'),
        ('sqrtf_store(x_f2 + y_f0, sqrt_tmp - 5)', 'sqrtf_store(x_f2 + y_f0, sqrt_tmp + 1)',
         'mpLib_80056C54 stores its square root through a pointer before the array to land on '
         'the original\'s dead stack slot; on the host that write is out of bounds'),
        ('    HSD_JObjSetupMatrix(jobj);',
         '    HSD_JObjSetupMatrix(jobj);\n'
         '    if(native_integrated_course){if(joint_id<0||joint_id>=256)native_fail("course matrix diagnostic index");'
         'memcpy(native_course_matrices[joint_id][0],native_course_matrices[joint_id][1],48);'
         'memcpy(native_course_matrices[joint_id][1],jobj->mtx,48);}',
         'platform-carry diagnostic matrices'),
        ('    speed->z = 0.0F;',
         '    speed->z = 0.0F;\n'
         '    if(native_integrated_course){static unsigned observed; if(!observed++)printf("{\\"first_platform_carry\\":true,\\"floor\\":%d,\\"before\\":[%.9g,%.9g,%.9g],\\"previous_vertices\\":[[%.9g,%.9g],[%.9g,%.9g]],\\"current_vertices\\":[[%.9g,%.9g],[%.9g,%.9g]],\\"remapped\\":[%.9g,%.9g],\\"difference\\":[%.9g,%.9g,%.9g]}\\n",line_id,pos->x,pos->y,pos->z,v0_r5->x10,v0_r5->x14,v1_r6->x10,v1_r6->x14,v0_r5->pos.x,v0_r5->pos.y,v1_r6->pos.x,v1_r6->pos.y,new_x,new_y,speed->x,speed->y,speed->z);}\n'
         '    if(native_integrated_course){static unsigned observed; if(!observed++){int ji=mpJointFromLine(line_id);float* m=&native_course_matrices[ji][0][0][0];printf("{\\"first_platform_matrices\\":true,\\"joint\\":%d,\\"local_vertices\\":[[%.9g,%.9g],[%.9g,%.9g]],\\"previous_current_matrices\\":[",ji,v0_r5->x0,v0_r5->x4,v1_r6->x0,v1_r6->x4);for(unsigned k=0;k<24;++k)printf("%s%.9g",k?",":"",m[k]);printf("]}\\n");}}',
         'first platform-carry diagnostic records'),
    ],
    'src/melee/ft/kinds/ftCommon/ftCo_JumpAerial.c': [
        ('        HSD_JObjAddRotationY(fp->parts->joint, -MTXDegToRad(180.0F / arg1));',
         '        {\n'
         '            HSD_JObj* jobj = fp->parts->joint;\n'
         '            HSD_ASSERT(1041, jobj);\n'
         '            jobj->rotate.y = fmaf(-0.01745329252f, 180.0F / arg1, jobj->rotate.y);\n'
         '            if (!(jobj->flags & JOBJ_MTX_INDEP_SRT)) {\n'
         '                HSD_JObjSetMtxDirty(jobj);\n'
         '            }\n'
         '        }',
         'original DOL ft_800CB6EC fuses the inlined HSD_JObjAddRotationY add with the '
         'argument\'s product (fnmsubs), across the inline boundary'),
    ],
    'src/melee/ft/ftcommon.c': [
        ('void ftCommon_8007F5CC(Item_GObj* gobj, bool arg1)',
         'void ftCommon_8007F5CC(Item_GObj* gobj, s32 arg1)',
         "MWCC bool is an int; the item-visibility script command passes its 26-bit value, "
         'which the comparison with x221E_b3 reads whole'),
        ('        lb_80014574(fp->pad_port, arg1 + 2, arg1, arg2);',
         '        /* Output-only controller rumble omitted after the original player/state guards. */',
         'rumble is controller output with no in-game effect'),
        ('    int tmp = dmg * p_ftCommonData->x198 + p_ftCommonData->x19C;',
         '    int tmp = fmaf((float) dmg, p_ftCommonData->x198, p_ftCommonData->x19C);',
         'original DOL 8007DAA8 uses fmadds before the integer conversion'),
        ('    if (fp->x2224_b5) {',
         '    if (fp->x2224_b5) {\n        native_fail("unsupported active grab shake graph");',
         'grab mash shake table data is not decoded'),
    ],
    # ftYs_Init_8012B6E8 (OnLoad) and ftYs_Init_8012B804 (the shield-egg crack
    # frame) walk visibility-lookup DObj indices to time material animations.
    # The typed costume has no DObjs (display omitted), so they keep the index
    # bound and skip the material work; the attribute end frame they record
    # (ftYoshiAttributes.xC) feeds only that animation's frame.
    'src/melee/ft/kinds/ftYoshi/ftyoshi.c': [
        ('HSD_DObj* dobj_r3 = fp->dobj_list.data[index[i]];',
         'if (index[i] >= 0x1f0 / 4) native_fail("Yoshi material DObj index outside the display list");\n'
         '        continue;\n        HSD_DObj* dobj_r3 = fp->dobj_list.data[index[i]];',
         'the typed costume has no DObjs; material animation is display-only', 2),
    ],
    'src/melee/ft/kinds/ftCommon/ftCo_DamageFall.c': [
        ('(u8) (u32) Fighter_804D6530[', '(u8) (u32) (uintptr_t) Fighter_804D6530[',
         '64-bit pointer: the shake graph frame count is stored in a pointer slot'),
    ],
    'src/melee/ft/kinds/ftCommon/ftCo_Bury.c': [
        ('        (fp->dmg.x1830_percent * p_ftCommonData->x60C) +\n            ((p_ftCommonData->x5FC *\n              (p_ftCommonData->x600 - Player_GetHandicap(fp->player_idx))) +\n             p_ftCommonData->x5F8 +',
         '        fmaf(fp->dmg.x1830_percent, p_ftCommonData->x60C,\n'
         '            fmaf(p_ftCommonData->x5FC,\n'
         '                 p_ftCommonData->x600 - Player_GetHandicap(fp->player_idx),\n'
         '                 p_ftCommonData->x5F8) +',
         'original DOL ftCo_800C0D0C fuses the handicap and percent terms with fmadds; '
         'the escape-count product is a separate fmuls/fadds'),
    ],
    'src/melee/ft/kinds/ftCommon/ftCo_DamageBind.c': [
        ('        (fp->dmg.x1830_percent * p_ftCommonData->released_inputs) +\n            (p_ftCommonData->x65C *\n                 (p_ftCommonData->x660 - Player_GetHandicap(fp->player_idx)) +\n             p_ftCommonData->x658 +',
         '        fmaf(fp->dmg.x1830_percent, p_ftCommonData->released_inputs,\n'
         '            fmaf(p_ftCommonData->x65C,\n'
         '                 p_ftCommonData->x660 - Player_GetHandicap(fp->player_idx),\n'
         '                 p_ftCommonData->x658) +',
         'original DOL ftCo_800C4550 fuses the handicap and percent terms with fmadds; '
         'the escape-count product is a separate fmuls/fadds'),
    ],
    'src/melee/ft/kinds/ftCommon/ftCo_DamageSong.c': [
        ('        (fp->dmg.x1830_percent * p_ftCommonData->x638) +\n        ((p_ftCommonData->x628 *\n          (p_ftCommonData->x62C - Player_GetHandicap(fp->player_idx))) +\n         p_ftCommonData->x624 +',
         '        fmaf(fp->dmg.x1830_percent, p_ftCommonData->x638,\n'
         '        fmaf(p_ftCommonData->x628,\n'
         '             p_ftCommonData->x62C - Player_GetHandicap(fp->player_idx),\n'
         '             p_ftCommonData->x624) +',
         'original DOL ftCo_800C318C fuses the handicap and percent terms with fmadds; '
         'the escape-count product is a separate fmuls/fadds'),
    ],
    'src/melee/ft/kinds/ftCommon/ftCo_Damage.c': [
        ('sqrtf(kb_x * kb_x + kb_y * kb_y) * p_ftCommonData->x1AC',
         'sqrtf(fmaf(kb_x, kb_x, kb_y * kb_y)) * p_ftCommonData->x1AC',
         'original DOL ftCo_Damage_OnExitHitlag fuses the knockback magnitude, not the stick check'),
    ],
    'src/melee/ft/ft_0D31.c': [
        ('void ftCo_800D331C(Fighter_GObj* gobj)\n{',
         'void ftCo_800D331C(Fighter_GObj* gobj)\n{\n'
         '    Fighter* scoped = GET_FIGHTER(gobj);\n'
         '    if (!native_integrated_course || scoped->kind != native_setup.fighter || '
         'scoped->player_idx || scoped->is_sub_fighter || scoped->victim_gobj || '
         'scoped->x197C || scoped->x1980 || '
         'scoped->is_metal || scoped->x2226_b4 || '
'(scoped->x2180 != 6 && scoped->x2180 != scoped->player_idx) || '
         '(scoped->dmg.x18c4_source_ply != 6 && scoped->dmg.x18c4_source_ply != scoped->player_idx))\n'
         '        native_fail("unsupported original failure cleanup state");',
         'death cleanup supports only the scoped course fighter without grabs or modifiers; a held item takes the original release path (Peach dies holding a turnip) and a self-credited last hit the original bonus path (Young Link dies to his own bomb)'),
    ],
    'src/melee/ft/ft_0881.c': [
        ('void ft_80088A50(Fighter* fp)\n{',
         '#define lbAudioAx_80023870 native_scene_audio_stop_channel\n'
         '#define lbAudioAx_8002500C native_scene_audio_release_handle\n'
         '#define lbAudioAx_80025038 native_scene_audio_release_handle\n'
         'void ft_80088A50(Fighter* fp)\n{',
         'fighter startup audio channel stops are checked output-only commands (scene_plco.c)'),
        ('void ft_80088C5C(Fighter_GObj* gobj)\n{',
         '#undef lbAudioAx_80023870\n#undef lbAudioAx_8002500C\n#undef lbAudioAx_80025038\n'
         'void ft_80088C5C(Fighter_GObj* gobj)\n{',
         'the audio redirection covers ft_80088A50 only'),
    ],
    'src/melee/mp/mpcoll.c': [
        ('void mpColl_LoadECB_JObj(CollData* coll, u32 flags)\n{',
         'void native_scene_original_mpColl_LoadECB_JObj(CollData* coll, u32 flags)\n{',
         'host.c wraps the joint-sourced ECB load for the skeleton diagnostic family; '
         'callers inside the unit reach the wrapper'),
    ],
    'src/melee/ft/ftdynamics.c': [
        ('void ftCo_8009CF84(', 'void native_scene_original_ftCo_8009CF84(',
         'scene_plco.c wraps this callback; callers inside the unit reach the wrapper'),
        ('void ftCo_8009E7B4(', 'void native_scene_original_ftCo_8009E7B4(',
         'scene_plco.c wraps this handoff and wait_boundary.c supplies the Wait component'),
    ],
    'src/melee/ft/ftdevice.c': [
        ('(int) fp->x408.x28_colanim.ptr != 0', 'fp->x408.x28_colanim.ptr != NULL',
         '64-bit pointer: the original tests the colour-animation pointer for null'),
        ('    return (int) &fp->x508.x28_colanim.ptr->x7B;',
         '    return fp->x508.x28_colanim.ptr == NULL\n'
         '               ? 0x7B\n'
         '               : (int) (intptr_t) &fp->x508.x28_colanim.ptr->x7B;',
         '64-bit pointer: callers compare against 0x7B, the guest value of the field address for a null pointer'),
    ],
    'src/melee/ft/ft_07C1.c': [
        ('void ft_8007C17C(Fighter_GObj* gobj)\n{', 'void native_scene_original_ft_8007C17C(Fighter_GObj* gobj)\n{',
         'scene_plco.c wraps the thrown-hitbox setup; callers inside the unit reach the wrapper'),
    ],
    'src/melee/ft/ftCo_800C7CA0.c': [
        ('void ftCo_800C8064(void)\n{', 'void native_display_original_ftCo_800C8064(void)\n{',
         'stores the metal-overlay MObj for rendering only; scene_plco.c supplies the output-free body'),
    ],
    'src/melee/lb/lb_00F9.c': [
        ('    /* 0x00 */ char pad_00[0x0C];\n    /* 0x0C */ f32 radius;\n'
         '    /* 0x10 */ char pad_10[0x08];\n    /* 0x18 */ Vec3 position;\n'
         '    /* 0x24 */ char pad_24[0x04];\n',
         '    Vec3 offset;\n    f32 radius;\n    HSD_JObj* jobj;\n    f32 x14;\n'
         '    Vec3 position;\n    s32 x24;\n',
         'the colliders are Fighter_x1670_t (ftdynamics.c) or Item xB6C_t records, '
         'whose HSD_JObj* moves position and the stride on the host'),
    ],
    'src/melee/lb/lbvector.c': [
        ('float cosine = (a->x * b->x + a->y * b->y) / lena_lenb;',
         'float cosine = fmaf(a->x, b->x, a->y * b->y) / lena_lenb;',
         'original DOL lbVector_AngleXY fuses x*x onto the rounded y*y with fmadds'),
        ('float cosine = (a->x * b->x + a->y * b->y + a->z * b->z) / lena_lenb;',
         'float cosine = fmaf(a->z, b->z, fmaf(a->x, b->x, a->y * b->y)) / lena_lenb;',
         'original DOL lbVector_Angle 8000D748/D750 fuses the dot product; both inlined lengths stay unfused'),
        ('return (a->x * b->x + a->y * b->y) / (sqrtf(',
         'return fmaf(a->x, b->x, a->y * b->y) / (sqrtf(',
         'original DOL lbVector_CosAngle 8000DD9C fuses the dot product; both lengths stay unfused'),
        ('        return lbVector_Len(&c_a);',
         '        return sqrtf(fmaf(c_a.z, c_a.z, fmaf(c_a.x, c_a.x, c_a.y * c_a.y)));',
         'original DOL lbVector_8000E838 fuses this inlined length (y*y, then x, then z), unlike lbVector_Angle'),
        ('        return lbVector_Len(&v3);',
         '        return sqrtf(fmaf(v3.z, v3.z, fmaf(v3.x, v3.x, v3.y * v3.y)));',
         'original DOL lbVector_8000E838 fuses this inlined length (y*y, then x, then z), unlike lbVector_Angle'),
    ],
    'src/melee/lb/lbcollision.c': [
        ('sqrtf_store(n1, sqrt_tmp - 1)', 'sqrtf_store(n1, &sqrt_tmp[1])',
         'lbColl_800077A0 stores its square root through a pointer before the array to land on '
         'the original\'s dead stack slot; on the host that write is out of bounds'),
        ('dot_diff_cb = diff_cb.x * diff_cb.x + diff_cb.y * diff_cb.y +\n                      diff_cb.z * diff_cb.z;',
         'dot_diff_cb = native_unfused_add(native_unfused_add(diff_cb.x * diff_cb.x, diff_cb.y * diff_cb.y),\n'
         '                                  diff_cb.z * diff_cb.z);',
         'original DOL lbColl_800077A0 computes this squared length with fmuls/fadds; marking it keeps the '
         'contraction rule to the fused diff_ba length, which the trace cannot tell apart'),
    ],
    'src/melee/pl/player.c': [
        ('void Player_LoadPlayerCoords(', 'void native_scene_original_Player_LoadPlayerCoords(',
         'the scene wraps this setter; callers inside the unit reach the wrapper'),
    ],
    'src/melee/sfx/crowdsfx_1.c': [
        ('void un_8032233C(u32 arg0, u32 arg1)\n{\n    s32 cat;\n    CrowdSFX_UnkStruct* data = crowdsfx_ptr;\n    HSD_GObj* gobj;\n    f32 kb_mag;\n    PAD_STACK(8);\n\n    gobj = ftLib_FindBySpawnNum(arg0);\n    kb_mag = ftLib_GetCrowdKnockback(ftLib_FindBySpawnNum(arg1));\n\n    cat = un_80322298(kb_mag);\n    if (cat == 0) {\n        return;\n    }\n\n    if (gobj != NULL && ftLib_GetCrowdKnockback(gobj) >= 3.0f) {\n        un_80321D30(arg0, kb_mag);\n    } else if (data->x0 == arg0 && (f32) data->x4 < gCrowdConfig->x18) {\n        un_80321D30(arg0, kb_mag > data->x8 ? kb_mag : data->x8);\n    } else {\n        switch (cat) {\n        case 3:\n            un_80321CA4(0x144);\n            break;\n        case 2:\n            un_80321CA4(0x145);\n            break;\n        case 1:\n            un_80321CA4(0x146);\n            break;\n        }\n\n        if (cat == 3 || (cat == 2 && data->xC == arg1)) {\n            un_80321C70();\n        }\n    }\n    data->x4 = 0;\n    data->x0 = arg0;\n    data->x8 = kb_mag;\n}\n',
         'void un_8032233C(u32 arg0, u32 arg1)\n{\n    (void) arg0;\n    (void) arg1;\n}\n',
         'crowd reaction to a knockback (ftCo_8008DCE0): returns nothing and writes only crowd audio '
         'state through crowdsfx_ptr, which the native scene never creates (gmvs.c sfx_setupCrowdSFX)'),
    ],
    'src/melee/sfx/crowdsfx.c': [
        ('bool un_8032201C(u32 arg0, s32 cat)\n{\n    CrowdSFX_UnkStruct* data = crowdsfx_ptr;\n    HSD_GObj* gobj;\n\n    switch (cat) {\n    case 3:\n        un_80321CA4(0x13d);\n        break;\n    case 2:\n        un_80321CA4(0x13e);\n        break;\n    case 1:\n        un_80321CA4(0x13f);\n        break;\n    case 0:\n        return false;\n    }\n\n    if (arg0 != 0) {\n        if (data->xC == arg0) {\n            un_80321C70();\n        }\n\n        gobj = ftLib_FindBySpawnNum(arg0);\n        pl_8003FDC8(ftLib_GetPlayerIndex(gobj), ftLib_IsSubFighter(gobj));\n    }\n    return true;\n}\n',
         'bool un_8032201C(u32 arg0, s32 cat)\n{\n    return cat != 0;\n}\n',
         'crowd reaction: callers read only the category result (ftcommon.c clears knockback on it); '
         'the crowd audio state and bonus statistic it updates have no gameplay, timing or RNG readers, '
         'and the native scene creates no crowd GObj (gmvs.c sfx_setupCrowdSFX)'),
    ],
    'src/melee/ft/kinds/ftPikachu/ftpikachuspeciallw.c': [
        ('mv.pk.specialhi.x0', 'mv.pk.speciallw.x0',
         'host layout: the down-special state is the speciallw motion-variable struct', 2),
        ('mv.pk.specialhi.x4', 'mv.pk.speciallw.x4',
         'host layout: the down-special state is the speciallw motion-variable struct', 6),
    ],
    'src/melee/it/kinds/itdrmariopill.c': [
        ('        guess = _half * guess * (_three - guess * guess * x);',
         '        guess = _half * guess * fma(-x, guess * guess, _three);',
         'original DOL itDrMarioPill my_sqrtf fuses 3 - x*g*g with fnmsub in each of its four Newton steps', 4),
    ],
    'src/melee/lb/lbtrigf.c': [
        ('#define SIGN_BIT (1 << 31)', '#define SIGN_BIT (-0x7FFFFFFF - 1)',
         'the same int sign mask; 1 << 31 overflows a host int (UBSan)'),
        ('#ifndef NAN\n#define NAN MSL_TrigF_80400770[0]\n#endif', '#undef NAN\n#define NAN MSL_TrigF_80400770[0]',
         'host math.h defines NAN; the original loads the MSL_TrigF quiet NaN'),
        ('    float result = 1.0F - x * x;', '    float result = fmaf(-x, x, 1.0F);',
         'original DOL acosf 80022D1C computes 1 - x*x with fnmsubs'),
        ('__frsqrte(', '(float) native_frsqrte_estimate(',
         'original DOL rounds the Gekko frsqrte estimate with frsp before single Newton steps', 2),
        ('0.5f * guess * (3.0f - guess * guess * result)', '0.5f * guess * fmaf(-result, guess * guess, 3.0f)',
         'original DOL acosf fuses 3 - x*g*g with fnmsubs', 3),
        ('0.5f * guess * (3.0f - guess * guess * x)', '0.5f * guess * fmaf(-x, guess * guess, 3.0f)',
         'original DOL lb_sqrtf fuses 3 - x*g*g with fnmsubs', 3),
        ('-(x * x - 1.0f)', 'fmaf(-x, x, 1.0f)', 'original DOL asinf computes 1 - x*x with fnmsubs'),
        ('#ifdef __MWERKS__\nfloat atanf(float x)', 'float atanf(float x)',
         'the host compiles the original atanf; __fnmsubs is defined in the prelude'),
        ('    return result;\n}\n#endif', '    return result;\n}', 'closes the removed __MWERKS__ guard'),
        ('&atanf_lookup[lookup_index]', 'atanf_lookup + lookup_index',
         'index -1 forms the original base pointer; every later subscript stays in bounds', 2),
        ('        result = result *\n            result_squared * (\n                result_squared * (\n                    result_squared * (\n                        result_squared * (\n                            result_squared * (\n                                result_squared * (\n                                    atanf_lookup[6]\n                                ) + atanf_lookup[5]\n                            ) + atanf_lookup[4]\n                        ) + atanf_lookup[3]\n                    ) + atanf_lookup[2]\n                ) + atanf_lookup[1]\n            ) + result;',
         '        result = fmaf(result * result_squared,\n'
         '            fmaf(result_squared, fmaf(result_squared, fmaf(result_squared,\n'
         '                fmaf(result_squared, fmaf(result_squared, atanf_lookup[6], atanf_lookup[5]),\n'
         '                    atanf_lookup[4]), atanf_lookup[3]), atanf_lookup[2]), atanf_lookup[1]),\n'
         '            result);',
         'original DOL atanf evaluates the polynomial with six fmadds'),
    ],
    'src/melee/ft/kinds/ftPikachu/ftpikachuspecials.c': [
        ('fp->mv.pk.unk3.x0 * sa->x2C + sa->x28', 'fmaf(fp->mv.pk.unk3.x0, sa->x2C, sa->x28)',
         'original DOL SpecialS0_Anim/SpecialAirS0_Anim use fmadds for the charge damage', 2),
        ('sa->x40 * fp->mv.pk.unk3.x0 + sa->x3C', 'fmaf(sa->x40, fp->mv.pk.unk3.x0, sa->x3C)',
         'original DOL ChangeMotion_Unk10 uses fmadds for the launch speed'),
        ('0.5f * sa->x44 + sa->x44 * temp', 'fmaf(0.5f, sa->x44, sa->x44 * temp)',
         'original DOL ChangeMotion_Unk10 fuses 0.5*x44 onto the rounded x44*temp'),
    ],
    'src/melee/ft/kinds/ftPikachu/ftpikachuspecialhi.c': [
        ('(fp->facing_dir * angle) + (pika_attr->x78 - half_pi)',
         'fmaf(fp->facing_dir, angle, pika_attr->x78 - half_pi)',
         'original DOL ftPk_SpecialHi_8012642C uses fmadds after the fsubs'),
        ('6 * tempf - 3', 'fmaf(6, tempf, -3)',
         'original DOL SpecialHiStart1_Anim uses fmsubs for the effect jitter', 2),
        ('(10 * tempf) - 5', 'fmaf(10, tempf, -5)',
         'original DOL SpecialAirHiStart1_Anim uses fmsubs for the effect jitter', 2),
        ('(fighter2->facing_dir * angle) + pika_attr->x68',
         'fmaf(fighter2->facing_dir, angle, pika_attr->x68)',
         'original DOL SpecialHiStart1_Coll uses fmadds for the rotation'),
        ('(fp->facing_dir * atan2f(collData->floor.normal.x,\n'
         '                                               collData->floor.normal.y)) +\n'
         '                      pika_attr->x68',
         'fmaf(fp->facing_dir, atan2f(collData->floor.normal.x, collData->floor.normal.y),\n'
         '                           pika_attr->x68)',
         'original DOL ChangeMotion_Unk03 uses fmadds for the floor rotation'),
        ('(pika_attr->x90 * stick_mag) + pika_attr->x94',
         'fmaf(pika_attr->x90, stick_mag, pika_attr->x94)',
         'original DOL ftPk_SpecialHi_80126C0C uses fmadds for the grounded zip speed'),
        ('((pika_attr->x90 * final_stick_mag) + pika_attr->x94)',
         'fmaf(pika_attr->x90, final_stick_mag, pika_attr->x94)',
         'original DOL ftPk_SpecialHi_80126E1C uses fmadds for both aerial zip components', 2),
    ],
    'src/melee/ft/kinds/ftPikachu/ftpikachuspecialn.c': [
        ('(fp->x34_scale.y *\n                 (pika_attr->specialairn_spawn_offset.x * fp->facing_dir)) +\n                fp->cur_pos.x',
         'fmaf(fp->x34_scale.y, pika_attr->specialairn_spawn_offset.x * fp->facing_dir, fp->cur_pos.x)',
         'original DOL computes the spawn offset with fmadds'),
        ('(pika_attr->specialairn_spawn_offset.y * fp->x34_scale.y) +\n                fp->cur_pos.y',
         'fmaf(pika_attr->specialairn_spawn_offset.y, fp->x34_scale.y, fp->cur_pos.y)',
         'original DOL computes the spawn offset with fmadds'),
    ],
    'src/melee/ft/kinds/ftPeach/ftpeachspeciallw.c': [
        ('            randi_max += a->speciallw_item_table[idx + 1].randi_max;',
         '            if (idx + 1 < a->speciallw_item_table_count)\n'
         '                randi_max += a->speciallw_item_table[idx + 1].randi_max;',
         'pickVeg reads one entry past the table after its last comparison; the value is '
         'dead (randi is below the sum, so the last entry always matches), and the host '
         'bounds the read'),
    ],
    'src/melee/it/kinds/itpeachturnip.c': [
        ('item->xDD4_itemVar.peachturnip.xDE8_scl = item->scl;', 'item->xDD4_itemVar.bombhei.xDE8 = item->scl;',
         'host layout: the pulled Bob-omb reads its scale back as bombhei.xDE8 when thrown (it_3F14_Logic6_Thrown), '
         'and the turnip struct holds a host pointer before that word'),
        ('    bool chk;\n', '    s32 chk;\n', _MASK_BOOL),
    ],
    'src/melee/ft/ftcoll.c': [
        ('ftColl_8007B7FC(fp, (int) it_80272818(item));',
         'ftColl_8007B7FC(fp, (int) (intptr_t) it_80272818(item));',
         '64-bit pointer: the star item result is consumed as a 32-bit integer'),
        ('ip->xDA8_short, (UNK_T) arg2,', 'ip->xDA8_short, (UNK_T) (intptr_t) arg2,',
         '64-bit pointer: an integer argument travels in a pointer parameter', 3),
        ('void ftColl_8007B320(Fighter_GObj* gobj)\n{',
         'void native_scene_original_ftColl_8007B320(Fighter_GObj* gobj)\n{',
         'scene_plco.c wraps this callback; callers inside the unit reach the wrapper'),
    ],
    'src/melee/lb/lbcommand.c': [
        ('void Command_03(CommandInfo* info)\n{',
         'void Command_03(CommandInfo* info)\n{\n    if (info->loop_count > 1)\n'
         '        native_fail("fighter command return stack exceeds modeled capacity");',
         'host CommandInfo models three return slots; SetLoop pushes two'),
        ('(union CmdUnion*) info->x8.u->Command_03.value',
         '(union CmdUnion*) (uintptr_t) info->x8.u->Command_03.value',
         'loop count stored in a pointer slot'),
        ('    u32* ptr = (u32*) info;\n    ptr[info->loop_count + 3] -= 1;\n\n'
         '    if ((s32) info->event_return[info->loop_count - 1]) {\n'
         '        info->x8.ptr[0] = &info->x8.ptr[info->loop_count][0];',
         '    /* The GameCube aliases the count word through a 32-bit CommandInfo;\n'
         '     * decrement and branch on the widened count/pointer pair. */\n'
         '    if (info->loop_count < 2 || info->loop_count > 3)\n'
         '        native_fail("unsupported fighter ExecuteLoop stack");\n'
         '    u32 remaining = (u32) (uintptr_t) info->event_return[info->loop_count - 1] - 1;\n'
         '    info->event_return[info->loop_count - 1] = (CmdUnion*) (uintptr_t) remaining;\n\n'
         '    if ((s32) remaining) {\n'
         '        info->x8.u = info->event_return[info->loop_count - 2];',
         '32-bit CommandInfo aliasing in ExecuteLoop'),
        ('void Command_05(CommandInfo* info)\n{',
         'void Command_05(CommandInfo* info)\n{\n    if (info->loop_count > 2)\n'
         '        native_fail("fighter command return stack exceeds modeled capacity");',
         'host CommandInfo models three return slots'),
    ],
    'src/melee/ft/kinds/ftKirby/ftkirby.c': [
        ('hsdChangeClass(mobj, &ftMObj);', 'native_fail("unsupported non-null fighter material");',
         'copy-hat DObjs carry display materials, which the native omits (as ftParts_80074194)', 2),
    ],
    'src/melee/ft/kinds/ftKirby/ftkirbyspeciallw.c': [
        ('(struct ftKb_Init_803CB490_layout*) ftKb_Init_803CB490;',
         '(struct ftKb_Init_803CB490_layout*) ((char*) &ftKb_Init_803CB4EC.vec -\n'
         '            offsetof(struct ftKb_Init_803CB490_layout, vec));',
         'the layout reads ftKb_Init_803CB4EC.vec at its GameCube offset past the bool table; '
         'host data is laid out differently', 8),
    ],
    'src/melee/ft/kinds/ftKirby/ftkirbyspecialn.c': [
        ('(u32) fp->victim_gobj == 0U', 'fp->victim_gobj == NULL',
         '64-bit pointer: the null test, not its truncated low word', 2),
    ],
    'src/melee/ft/ftaction.c': [
        ('    behavior = cmd->x8.u->sound_effect_0.behavior;',
         '    behavior = (native_script_raw(cmd->x8.u) >> 18) & 0xff;',
         'footstep/material words reach the sound handler in another layout'),
        ('            eventCode =\n                gmScriptEventCast(ftCommand->x8.u, gmScriptEventDefault)',
         '            native_script_check_cursor(ftCommand->x8.u);\n'
         '            eventCode =\n                gmScriptEventCast(ftCommand->x8.u, gmScriptEventDefault)',
         'execution lands only on decoded commands'),
        ('            {\n                float timer = cmd->timer;\n                eventCode =',
         '            {\n                float timer = cmd->timer;\n'
         '                native_script_check_cursor(cmd->x8.u);\n                eventCode =',
         'resume execution lands only on decoded commands'),
        ('            u32 id = cmd->x8.u->Command_09.id;',
         '            native_script_check_cursor(cmd->x8.u);\n'
         '            u32 id = cmd->x8.u->Command_09.id;',
         'seeking lands only on decoded commands'),
        ('                cmd->x8.u += ftAction_803C0870[id - 10];',
         '                if (id >= 59) native_fail("unknown fighter command opcode");\n'
         '                cmd->x8.u += ftAction_803C0870[id - 10];',
         'seek table index'),
        ('skip->xF_b4', '((native_script_raw(cmd->x8.u + 3) >> 3) & 1)',
         'original +0xF bit alias reads the fourth guest word'),
        ('cmd->x8.u->create_hitbox_5.x1_b4', '((native_script_raw(cmd->x8.u) >> 19) & 1)',
         'next-command peek reads its guest word'),
        ('        hit_group = cmd->x8.u->create_hitbox_0.hit_group;',
         '        if (cmd->x8.u->create_hitbox_0.id >= 4 ||\n'
         '            (!cmd->x8.u->create_hitbox_0.use_common_bone_ids &&\n'
         '            (cmd->x8.u->create_hitbox_0.bone >= MAX_FT_PARTS ||\n'
         '             (cmd->x8.u->create_hitbox_0.bone >= native_scene_fighter_part_count() &&\n'
         '              !fp->parts[cmd->x8.u->create_hitbox_0.bone].joint))))\n'
         '            native_fail("unsupported target fighter hitbox index/bone");\n'
         '        hit_group = cmd->x8.u->create_hitbox_0.hit_group;',
         'four fighter hitboxes; a bone past the skeleton must be a slot an article has bound '
         '(the Grapple Beam sets parts[0x8B], it_802B7E34) within the MAX_FT_PARTS allocation'),
    ] + [(old, new, 'GameCube word copies use host cells, keeping the original word')
         for old, new in (
        ('    u32 cmd_words[3];\n    Vec3 offset;\n    Vec3 range;\n    u32 part;',
         '    CmdUnion cmd_words[3];\n    Vec3 offset;\n    Vec3 range;\n    u32 part;'),
        ('            cmd_words[0] = *(u32*) cmd->x8.u;\n            cmd_words[1] = sp64;\n'
         '            cmd_words[2] = *(u32*) ((u8*) cmd->x8.u + 8);',
         '            cmd_words[0] = cmd->x8.u[0];\n            cmd_words[1].sound_effect_1.sfx_id = sp64;\n'
         '            cmd_words[2] = cmd->x8.u[2];'),
        ('    u32 cmd_words[3];\n    Vec3 offset;\n    Vec3 range;\n    Fighter* fp;',
         '    CmdUnion cmd_words[3];\n    Vec3 offset;\n    Vec3 range;\n    Fighter* fp;'),
        ('        cmd_words[0] = *(u32*) cmd->x8.u;\n        cmd_words[1] = sp64;\n'
         '        cmd_words[2] = ((u32*) cmd->x8.u)[2];',
         '        cmd_words[0] = cmd->x8.u[0];\n        cmd_words[1].sound_effect_1.sfx_id = sp64;\n'
         '        cmd_words[2] = cmd->x8.u[2];'),
        ('        gfx_id = ((u16*) cmd->x8.u)[1];',
         '        gfx_id = native_script_raw(cmd->x8.u) & 0xffff;'),
    )],
}

def _omit_bonus_statistics(text):
    # pl_800384DC records bonus attack/hit statistics, then sets a copied fighter
    # event flag. Keep the flag write; the statistics have no gameplay, timing or
    # RNG readers.
    begin = text.index('    if (ev.x0.x2073 != 0 && ev.x0.x2073 < 0x64) {')
    end = text.index('    fp->x2074.x10.x0.x2084_b7 = 1;', begin)
    text = text[:begin] + '    /* Output-only bonus table updates omitted. */\n' + text[end:]
    # pl_80037C60 counts the entered motion's attack id in the action stats,
    # read only by results bonuses and Fox's excluded Arwing taunt. Motion flags
    # double as the attack word (ft_800895E0), so Turn's low byte 0x64 indexes
    # by_attack_hi[100], past its 65 entries into the following counters.
    from sdk_math import definition
    body, _ = definition(text, 'pl_80037C60')
    head = body[:body.index('{') + 1]
    return text.replace(body, head + '\n    (void) fgp;\n    (void) prev2070_int;\n'
                        '    /* Output-only attack statistics omitted. */\n}', 1)


def _int_bools(text):
    count = len(re.findall(r'\bbool\b', text))
    if not count:
        raise ValueError('itgroundcoll.c bool declarations changed')
    return re.sub(r'\bbool\b', 's32', text)


def _capsule_fma(text):
    from build_fighter_hit import preserve_capsule_fma
    return preserve_capsule_fma(text)


# source -> whole-text rewrites applied after PATCHES; each asserts its targets.
TRANSFORMS = {
    'src/melee/lb/lbcollision.c': _capsule_fma,
    'src/melee/pl/pltrick.c': _omit_bonus_statistics,
    # _MASK_BOOL: every bool in the unit carries or returns the mask.
    'src/melee/it/itgroundcoll.c': _int_bools,
}

# (source, function): reason. Helper definitions that were patched and whose
# patch now lives in PATCHES (or is no longer needed, with the reason).
MOVED = {
    ('src/melee/ft/ft_0892.c', 'ft_80089884'):
        'the union return typedef only served the helper extractor; the whole unit compiles the original',
    ('src/melee/ft/ft_0D31.c', 'ftCo_800D331C'): 'failure cleanup guard is a ft_0D31.c patch',
    ('src/melee/ft/ft_0881.c', 'ft_80088A50'): 'startup audio redirection is a ft_0881.c patch',
    ('src/melee/ft/ftdynamics.c', 'native_scene_original_ftCo_8009CF84'): 'wrapper rename is a ftdynamics.c patch',
    ('src/melee/ft/ftdynamics.c', 'native_scene_original_ftCo_8009E7B4'): 'wrapper rename is a ftdynamics.c patch',
    ('src/melee/lb/lbvector.c', 'lbVector_AngleXY'): 'fused dot product is a lbvector.c patch',
    ('src/melee/pl/player.c', 'native_scene_original_Player_LoadPlayerCoords'): 'wrapper rename is a player.c patch',
    ('src/melee/ft/ft_07C1.c', 'native_scene_original_ft_8007C17C'): 'wrapper rename is a ft_07C1.c patch',
    ('src/melee/lb/lbcollision.c', 'lbColl_80006E58'): 'capsule fused multiply-adds are a lbcollision.c transform',
    ('src/melee/pl/pltrick.c', 'pl_800384DC'): 'bonus statistics omission is a pltrick.c transform',
    ('src/melee/sfx/crowdsfx_1.c', 'un_8032233C'):
        'the crowd knockback reaction is omitted in a crowdsfx_1.c patch',
    ('src/melee/sfx/crowdsfx.c', 'un_8032201C'):
        'the crowd reaction is narrowed to its category result in a crowdsfx.c patch',
}
# Declarations the whole units need for their host patches.
PRELUDE = {
    'src/melee/it/itanimlist.c': '#include <string.h>\n#include <dolphin/types.h>\n'
        'static inline u32 native_item_word(const void* cell)\n'
        '{ u32 word; memcpy(&word, (const char*) cell + 4, 4); return word; }\n'
        '#define NATIVE_ITEM_U32(cell) native_item_word(cell)\n'
        '#define NATIVE_ITEM_U16(cell, i) ((u16) (native_item_word(cell) >> (16 - 16 * (i))))\n'
        '#define NATIVE_ITEM_U8(cell, i) ((u8) (native_item_word(cell) >> (24 - 8 * (i))))\n',
    'src/melee/lb/lbcollision.c': 'static inline float native_unfused_add(float a, float b) { return a + b; }\n',
    'src/melee/ft/ft_0D31.c': '#include "' + str(HERE / 'runtime_setup.h') + '"\n',
    'src/melee/ft/ft_0881.c': 'void native_scene_audio_stop_channel(int, int, int, int);\n'
                              'void native_scene_audio_release_handle(int);\n',
    'src/melee/mp/mplib.c': '#include <stdio.h>\n#include <string.h>\n'
                            'static float native_course_matrices[256][2][3][4];\n',
    'src/melee/lb/lbcommand.c': '#include <stdint.h>\n',
    'src/melee/lb/lbtrigf.c': '#include <math.h>\ndouble native_frsqrte_estimate(double);\n'
                              '#define __fnmsubs(a, b, c) fmaf(-(a), (b), (c))\n',
    'src/melee/ft/ftaction.c': '#include <melee/lb/types.h>\n'
                               'void native_script_check_cursor(const CmdUnion*);\n'
                               'u32 native_script_raw(const CmdUnion*);\n',
}

def _platform_numeric():
    # Native diagnostics that read the unit's static course geometry.
    from platform_numeric import source
    return source()


EPILOGUE = {'src/melee/mp/mplib.c': _platform_numeric}

CAST_ERRORS = ['-Werror=pointer-to-int-cast', '-Werror=int-to-pointer-cast']


def unit_path(out, source):
    return Path(out) / ('whole_' + Path(source).stem + '.c')


# Decomp stack-padding statements (`GET_FIGHTER(0);`, ftCo_800C18A8) read
# user_data through a null GObj and discard it. The GameCube reads low memory
# harmlessly; the host faults. They have no effect beyond the stack frame.
_NULL_PADDING = re.compile(r'^[ \t]*GET_FIGHTER\((?:0|NULL)\);[ \t]*\n', re.M)


def apply_patches(source, text):
    """Apply source's PATCHES entries, each asserted against its target count, then its steered draws."""
    for original, replacement, _, *count in PATCHES.get(source, ()):
        if text.count(original) != (count[0] if count else 1):
            raise ValueError(f'{source}: patch target changed: {original[:60]!r}')
        text = text.replace(original, replacement)
    return _NULL_PADDING.sub('', rng_steer.apply(source, text))


def generate(out, only=None):
    paths = []
    for source in (UNITS if only is None else only):
        if source not in UNITS:
            raise ValueError(f'not a whole unit: {source}')
        text = apply_patches(source, (ROOT / source).read_text())
        if source in TRANSFORMS:
            text = TRANSFORMS[source](text)
        # Quote includes resolve against the original directory.
        text = re.sub(r'#include "([^"]+)"',
                      lambda m: '#include <' + str((Path(source).parent / m[1]).relative_to('src')) + '>',
                      text)
        path = unit_path(out, source)
        epilogue = EPILOGUE[source]() if source in EPILOGUE else ''
        path.write_text(PRELUDE.get(source, '') + f'#line 1 "{source}"\n' + text + epilogue)
        paths.append(str(path))
    return paths


_marker = re.compile(r'^#line (\d+) "([^"]+)"\n', re.M)


def _block_end(text, start):
    """End of one extracted definition: a braced body plus any declarator tail."""
    depth, pos, opened = 0, start, False
    while pos < len(text):
        c = text[pos]
        if c == '{':
            depth += 1; opened = True
        elif c == '}':
            depth -= 1
            if opened and depth == 0:
                pos += 1
                tail = text[pos:text.find('\n', pos) if '\n' in text[pos:] else len(text)]
                if tail.strip().endswith(';'):
                    pos += len(tail)
                return pos
        elif c == ';' and not opened:
            return pos + 1
        pos += 1
    raise ValueError('unterminated extracted definition')


def _extracted_item(text, start):
    """Span and function head of one extracted item.

    definition() emits a function together with the local struct definitions
    directly above it; consume those up to the function itself.
    """
    pos = start
    while True:
        end = _block_end(text, pos)
        segment = text[pos:end]
        head = segment[:segment.find('{')] if '{' in segment else segment
        if '(' in head:
            return end, head
        following = text[end:].lstrip('\n')
        brace = following.find('{')
        lead = following[:brace] if brace >= 0 else ';'
        # Continue through another local type definition or into the function.
        if ';' in lead or not (re.match(r'\s*(struct|union)\s+\w+', following) or '(' in lead):
            return end, head
        pos = end


def strip(files):
    """Remove whole-unit definitions from generated helpers; return removals."""
    originals = {s: (ROOT / s).read_text() for s in UNITS}
    removed, unmoved = [], []
    for name in files:
        path = Path(name)
        text = path.read_text()
        out, pos, changed = [], 0, False
        for match in _marker.finditer(text):
            if match.start() < pos:
                continue
            source = match[2]
            if source not in originals:
                continue
            end, head = _extracted_item(text, match.end())
            # File-local statics and type definitions are private copies that
            # remaining extractions may still use; only external definitions
            # would collide with the whole unit.
            if head.strip().startswith(('static', 'typedef')) or '(' not in head:
                continue
            block = text[match.end():end]
            function = re.findall(r'([A-Za-z_]\w*)\s*\(', head)[0]
            patched = block.strip() not in originals[source]
            removed.append(dict(helper=path.name, source=source, line=int(match[1]),
                                function=function, patched=patched))
            if patched and (source, function) not in MOVED:
                unmoved.append(f'{path.name}: {source}:{match[1]} {function}')
            out.append(text[pos:match.start()])
            pos = end
            changed = True
        if changed:
            out.append(text[pos:])
            path.write_text(''.join(out))
    if unmoved:
        raise ValueError('patched helper definitions without a whole-unit patch:\n  ' + '\n  '.join(unmoved))
    return removed
