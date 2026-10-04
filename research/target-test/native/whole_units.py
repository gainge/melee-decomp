"""Original translation units compiled whole, and their host patches.

A whole unit is compiled from its original file with only the asserted,
single-match patches below. Definitions previously extracted from it into
generated helpers are removed from those helpers. Removal refuses to drop a
helper definition that differs from the original text unless its patch is
registered here, so a host fix cannot disappear silently.
"""
from pathlib import Path
import re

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
    # Common actions the qualified Pichu references reach next (frontier.py).
    'src/melee/ft/kinds/ftCommon/ftCo_Ottotto.c',
    'src/melee/ft/kinds/ftCommon/ftCo_Jump.c',
    'src/melee/ft/kinds/ftCommon/ftCo_JumpAerial.c',
    'src/melee/ft/kinds/ftCommon/ftCo_AttackAir.c',
    'src/melee/ft/kinds/ftCommon/ftCo_FallSpecial.c',
    'src/melee/ft/kinds/ftCommon/ftCo_PassiveWall.c',
    # Pikachu specials, shared by Pichu.
    'src/melee/ft/kinds/ftPikachu/ftpikachuspecialn.c',
    'src/melee/ft/kinds/ftPikachu/ftpikachuspecials.c',
    'src/melee/ft/kinds/ftPikachu/ftpikachuspecialhi.c',
    'src/melee/ft/kinds/ftPikachu/ftpikachuspeciallw.c',
    # Mario's side special (cape), reached by the Mario recording.
    'src/melee/ft/kinds/ftMario/ftmariospecials.c',
    # Joint constraints: attached effect models follow their joints.
    'src/sysdolphin/baselib/robj.c',
    'src/melee/lb/lbtrigf.c',
    'src/MSL/float.c',
]

# source -> [(original, replacement, reason[, count])]; each original must
# occur exactly once, or exactly `count` times when given.
PATCHES = {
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
        ('    HSD_JObjSetupMatrix(jobj);',
         '    HSD_JObjSetupMatrix(jobj);\n'
         '    if(native_integrated_landing){if(joint_id<0||joint_id>=256)native_fail("course matrix diagnostic index");'
         'memcpy(native_course_matrices[joint_id][0],native_course_matrices[joint_id][1],48);'
         'memcpy(native_course_matrices[joint_id][1],jobj->mtx,48);}',
         'platform-carry diagnostic matrices (test_integrated_landing, test_platform_numeric)'),
        ('    speed->z = 0.0F;',
         '    speed->z = 0.0F;\n'
         '    if(native_integrated_landing){static unsigned observed; if(!observed++)printf("{\\"first_platform_carry\\":true,\\"floor\\":%d,\\"before\\":[%.9g,%.9g,%.9g],\\"previous_vertices\\":[[%.9g,%.9g],[%.9g,%.9g]],\\"current_vertices\\":[[%.9g,%.9g],[%.9g,%.9g]],\\"remapped\\":[%.9g,%.9g],\\"difference\\":[%.9g,%.9g,%.9g]}\\n",line_id,pos->x,pos->y,pos->z,v0_r5->x10,v0_r5->x14,v1_r6->x10,v1_r6->x14,v0_r5->pos.x,v0_r5->pos.y,v1_r6->pos.x,v1_r6->pos.y,new_x,new_y,speed->x,speed->y,speed->z);}\n'
         '    if(native_integrated_landing){static unsigned observed; if(!observed++){int ji=mpJointFromLine(line_id);float* m=&native_course_matrices[ji][0][0][0];printf("{\\"first_platform_matrices\\":true,\\"joint\\":%d,\\"local_vertices\\":[[%.9g,%.9g],[%.9g,%.9g]],\\"previous_current_matrices\\":[",ji,v0_r5->x0,v0_r5->x4,v1_r6->x0,v1_r6->x4);for(unsigned k=0;k<24;++k)printf("%s%.9g",k?",":"",m[k]);printf("]}\\n");}}',
         'first platform-carry diagnostic records'),
    ],
    'src/melee/ft/ftcommon.c': [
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
    'src/melee/ft/kinds/ftPikachu/ftpikachuspeciallw.c': [
        ('mv.pk.specialhi.x0', 'mv.pk.speciallw.x0',
         'host layout: the down-special state is the speciallw motion-variable struct', 2),
        ('mv.pk.specialhi.x4', 'mv.pk.speciallw.x4',
         'host layout: the down-special state is the speciallw motion-variable struct', 6),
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
    'src/melee/ft/ftcoll.c': [
        ('    if (idx == 0) {',
         '    if (idx != 0) native_fail("unsupported active integrated damage log");\n    if (idx == 0) {',
         'only the first damage log is modeled'),
        ('ftColl_8007B7FC(fp, (int) it_80272818(item));',
         'ftColl_8007B7FC(fp, (int) (intptr_t) it_80272818(item));',
         '64-bit pointer: the star item result is consumed as a 32-bit integer'),
        ('ip->xDA8_short, (UNK_T) arg2,', 'ip->xDA8_short, (UNK_T) (intptr_t) arg2,',
         '64-bit pointer: an integer argument travels in a pointer parameter', 3),
        ('void ftColl_8007B320(Fighter_GObj* gobj)\n{',
         'void native_scene_original_ftColl_8007B320(Fighter_GObj* gobj)\n{',
         'scene_plco.c wraps this callback; callers inside the unit reach the wrapper'),
    ],
    'src/melee/mp/mpcoll.c': [
        ('bool mpColl_80044838_Floor(CollData* coll, bool ignore_bottom)\n{',
         'bool mpColl_80044838_Floor(CollData* coll, bool ignore_bottom)\n{\n'
         '    if(!native_integrated_landing)native_fail("unsupported scene service: mpColl_80044838_Floor");',
         'legacy pre-landing tick probe boundary (test_integrated_tick); retire with step D'),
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
         '            cmd->x8.u->create_hitbox_0.bone >= native_scene_fighter_joint_count()))\n'
         '            native_fail("unsupported target fighter hitbox index/bone");\n'
         '        hit_group = cmd->x8.u->create_hitbox_0.hit_group;',
         'four fighter hitboxes; bone bounds against the loaded skeleton'),
        ('void ftAction_80071950(Fighter_GObj* gobj, CommandInfo* cmd)\n{',
         'void ftAction_80071950(Fighter_GObj* gobj, CommandInfo* cmd)\n{\n'
         '    if (!native_integrated_course && cmd->x8.u->Command_00.value)\n'
         '        native_fail("unsupported UpAir interrupt command");',
         'legacy single-route probe shim (reserved bits); retire with step D'),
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

# (source, function): reason. Helper definitions that were patched and whose
# patch now lives in PATCHES (or is no longer needed, with the reason).
MOVED = {}
# Declarations the whole units need for their host patches.
PRELUDE = {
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


def generate(out, only=None):
    paths = []
    for source in (UNITS if only is None else only):
        if source not in UNITS:
            raise ValueError(f'not a whole unit: {source}')
        text = (ROOT / source).read_text()
        for original, replacement, _, *count in PATCHES.get(source, ()):
            if text.count(original) != (count[0] if count else 1):
                raise ValueError(f'{source}: patch target changed: {original[:60]!r}')
            text = text.replace(original, replacement)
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
