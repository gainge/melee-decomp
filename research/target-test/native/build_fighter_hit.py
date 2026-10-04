"""Original primary fighter hitbox creation and first-hit timing closure."""
from sdk_math import definition, enter


def preserve_capsule_projection_fma(text):
    body, _ = definition(text, 'lbColl_80006E58')
    original = body
    replacements = {
        'broadphase_radius = (hurt_radius * broadphase_scale) + hit_radius;':
            'broadphase_radius = fmaf(hurt_radius,broadphase_scale,hit_radius);',
        'hurt_start_dot =\n        axis.z * offset.z + (axis.x * offset.x + axis.y * offset.y);':
            'hurt_start_dot = fmaf(axis.z,offset.z,fmaf(axis.x,offset.x,axis.y*offset.y));',
        'segment_dot =\n        hit_delta.z * axis.z + (hit_delta.x * axis.x + midpoint.y * axis.y);':
            'segment_dot = fmaf(hit_delta.z,axis.z,fmaf(hit_delta.x,axis.x,midpoint.y*axis.y));',
        'hit_start_dot = hit_delta.z * offset.z +\n                        (hit_delta.x * offset.x + midpoint.y * offset.y);':
            'hit_start_dot = fmaf(hit_delta.z,offset.z,fmaf(hit_delta.x,offset.x,midpoint.y*offset.y));',
        'hurt_len_sq = axis.y * axis.y;\n    hurt_len_sq = axis.x * axis.x + hurt_len_sq;\n    hurt_len_sq = axis.z * axis.z + hurt_len_sq;':
            'hurt_len_sq = fmaf(axis.z,axis.z,fmaf(axis.x,axis.x,axis.y*axis.y));',
        'closest_denom = (hit_len_sq * hurt_len_sq) - (segment_dot * segment_dot);':
            'closest_denom = fmaf(hit_len_sq,hurt_len_sq,-(segment_dot*segment_dot));',
    }
    # DOL80006E80,8000710C..7174: explicit fmadds/fmsubs. The hit-axis
    # length at80007138..715C uses separately rounded products and is intact.
    for old, new in replacements.items():
        assert body.count(old) == 1
        body = body.replace(old, new)
    assert text.count(original) == 1
    return text.replace(original, body)


def preserve_capsule_fma(text):
    body, _ = definition(text, 'lbColl_80006E58')
    original = body
    for name in ('closest_dist_sq', 'local_dist_sq'):
        old = (f'{name} =\n        (separation.z * separation.z) +\n'
               '        ((separation.x * separation.x) + (separation.y * separation.y));')
        assert body.count(old) == 1
        body = body.replace(old, f'{name} = fmaf(separation.z,separation.z,\n'
                            '        fmaf(separation.x,separation.x,separation.y*separation.y));')
    # Original DOL80007500..7538 closest points and8000771C/7730/7744
    # final contact interpolation use fmadds, as do both squared norms.
    for axis, start in (('x', 'hurt_start_copy.x'), ('y', 'hurt_start_y'),
                        ('z', 'hurt_start_z')):
        old = f'hit_closest->{axis} = (hit_delta.{axis} * hit_param) + hit_start_copy.{axis};'
        assert body.count(old) == 1
        body = body.replace(old, f'hit_closest->{axis} = fmaf(hit_delta.{axis},hit_param,hit_start_copy.{axis});')
        old = f'hurt_closest->{axis} = (axis.{axis} * hurt_param) + {start};'
        assert body.count(old) == 1
        body = body.replace(old, f'hurt_closest->{axis} = fmaf(axis.{axis},hurt_param,{start});')
        old = (f'out_contact_pos->{axis} =\n'
               f'        (contact_lerp * (hit_closest->{axis} - hurt_closest_{axis})) + hurt_closest_{axis};')
        assert body.count(old) == 1
        body = body.replace(old, f'out_contact_pos->{axis} = fmaf(contact_lerp,\n'
                            f'        hit_closest->{axis}-hurt_closest_{axis},hurt_closest_{axis});')
    assert text.count(original) == 1
    return preserve_capsule_projection_fma(text.replace(original, body))


def generate_fighter_hit(root, out, append, fall):
    ledger = ['research/target-test/native/build_fighter_hit.py']
    commands = out/'wait_command.c'
    text = commands.read_text()
    text = text.replace(' [3] = native_unsupported_wait_command,', ' [3] = Command_03,')
    text = text.replace(' [4] = native_unsupported_wait_command,', ' [4] = Command_04,')
    text = text.replace(' [0] = ftAction_80071028,',
                        ' [0] = ftAction_80071028, [1] = ftAction_8007121C, [6] = ftAction_800717D8, [13] = ftAction_80071950,')
    prefix = ('#include <stdint.h>\n#include <melee/lb/types.h>\n#include <melee/ft/ftcoll.h>\n#include <melee/ft/ftparts.h>\n'
              '#include <melee/pl/player.h>\n#include <sysdolphin/baselib/gobjproc.h>\n'

              'void ftAction_8007121C(Fighter_GObj*,CommandInfo*);\n'
              'void ftAction_80071950(Fighter_GObj*,CommandInfo*);\n'
              'void ftAction_800717D8(Fighter_GObj*,CommandInfo*);\n')
    commands.write_text(prefix+text)
    source = 'src/melee/lb/lbcommand.c'
    body, line = definition((root/source).read_text(), 'Command_03')
    # The host CommandInfo models three return slots; SetLoop pushes two.
    guard = ('\n    if(info->loop_count>1)native_fail("fighter command return stack exceeds modeled capacity");\n')
    body = enter(body,guard)
    body = body.replace('(union CmdUnion*) info->x8.u->Command_03.value',
                        '(union CmdUnion*)(uintptr_t) info->x8.u->Command_03.value')
    with commands.open('a') as file:
        file.write(f'#line {line} "{source}"\n{body}\n')
    body, line = definition((root/source).read_text(), 'Command_04')
    guard = ('\n    if(info->loop_count<2||info->loop_count>3)\n'
             '        native_fail("unsupported fighter ExecuteLoop stack");\n')
    body = enter(body,guard)
    # The GameCube aliases count/pointer words in a 32-bit CommandInfo.
    # Preserve its decrement/branch/pop using the widened typed pair.
    body = body.replace('    u32* ptr = (u32*) info;\n    ptr[info->loop_count + 3] -= 1;',
                        '    u32 remaining=(u32)(uintptr_t)info->event_return[info->loop_count-1]-1;\n'
                        '    info->event_return[info->loop_count-1]=(CmdUnion*)(uintptr_t)remaining;')
    body = body.replace('(s32) info->event_return[info->loop_count - 1]', '(s32)remaining')
    body = body.replace('info->x8.ptr[0] = &info->x8.ptr[info->loop_count][0];',
                        'info->x8.u = info->event_return[info->loop_count-2];')
    with commands.open('a') as file:
        file.write(f'#line {line} "{source}"\n{body}\n')
    ledger.append(source)
    source = 'src/melee/ft/ftaction.c'
    action_text = (root/source).read_text()
    start = action_text.index('static u8 ftAction_803C0870[')
    end = action_text.index('};', start) + 2
    table = action_text[start:end].replace('ARRAY_SIZE(ftAction_803C06E8)', '49')
    body, line = definition(action_text, 'ftAction_8007349C')
    # Seeking skips by the original length table; every word it lands on
    # must start a decoded command (a data-dependent length would not).
    original = '            u32 id = cmd->x8.u->Command_09.id;'
    if body.count(original) != 1: raise ValueError('original command seek changed')
    body = body.replace(original, '            native_script_check_cursor(cmd->x8.u);\n' + original)
    original = '                cmd->x8.u += ftAction_803C0870[id - 10];'
    if body.count(original) != 1: raise ValueError('original command seek changed')
    body = body.replace(original, '                if(id>=59)native_fail("unknown fighter command opcode");\n' + original)
    with commands.open('a') as file:
        file.write(table+'\n_Static_assert(sizeof(ftAction_803C0870)==49,"original command lengths");\n'
                   +f'#line {line} "{source}"\n{body}\n')
    for name in ('ftAction_800715EC', 'ftAction_8007121C', 'ftAction_800717D8', 'ftAction_80071950'):
        body, line = definition((root/source).read_text(), name)
        if name == 'ftAction_80071950':
            # Retained single-route probes reject the reserved value bits the
            # original handler ignores (legacy shim; see the plan's legacy modes).
            guard = ('\n    Fighter* subject=GET_FIGHTER(gobj);\n'
                     '    if(cmd!=&subject->x3E4_fighterCmdScript||\n'
                     '       (!native_integrated_course&&cmd->x8.u->Command_00.value))\n'
                     '        native_fail("unsupported UpAir interrupt command");\n')
            body = enter(body,guard)
        elif name != 'ftAction_800715EC':
            guard = ('\n    Fighter* subject=GET_FIGHTER(gobj);\n'
                     '    if(cmd!=&subject->x3E4_fighterCmdScript)\n'
                     '        native_fail("unsupported fighter hit command cursor");\n')
            body = enter(body,guard)
        if name == 'ftAction_8007121C':
            # Original +0xF bit3 and next-word byte1 bit3 aliases. Retain
            # guest bits rather than reading across widened CmdUnion storage.
            body = body.replace('skip->xF_b4',
                                '((native_script_raw(cmd->x8.u+3)>>3)&1)')
            body = body.replace('cmd->x8.u->create_hitbox_5.x1_b4',
                                '((native_script_raw(cmd->x8.u)>>19)&1)')
            body = body.replace('    fp = GET_FIGHTER(gobj);',
                                '    if(cmd->x8.u->create_hitbox_0.id>=4||(!cmd->x8.u->create_hitbox_0.use_common_bone_ids&&\n'
                                '       cmd->x8.u->create_hitbox_0.bone>=native_scene_fighter_joint_count()))\n'
                                '        native_fail("unsupported target fighter hitbox index/bone");\n'
                                '    fp = GET_FIGHTER(gobj);')
        with commands.open('a') as file:
            file.write(f'#line {line} "{source}"\n{body}\n')
    ledger.append(source)
    append(fall, 'src/melee/ft/ftcoll.c',
           ('ftColl_800768A0', 'ftColl_80076808', 'ftColl_8007ABD0',
            'ftColl_8007AC68', 'ftColl_8007AC9C'))
    append(fall, 'src/melee/lb/lbcollision.c', ('lbColl_CopyHitCapsule',))
    append(fall, 'src/melee/ft/ftcommon.c',
           ('ftCommon_80080484', 'ftCommon_CalcHitlag'))
    append(fall, 'src/melee/ft/ft_0881.c', ('ft_80088478', 'ft_80088828'))
    # Original DOL8007DAA8 uses fmadds before the integer conversion.
    text = fall.read_text()
    text = text.replace('int tmp = dmg * p_ftCommonData->x198 + p_ftCommonData->x19C;',
                        'int tmp = fmaf((float)dmg,p_ftCommonData->x198,p_ftCommonData->x19C);')
    fall.write_text(text)
    with fall.open('a') as file:
        file.write('void ftCommon_8007EE0C(Fighter* fp,s32 damage){\n'
                   ' if(!native_integrated_fighter_hit||fp->kind!=Ft_Kind_Pichu||fp->player_idx||damage<=0)native_fail("unsupported dealt-damage feedback scope");\n'
                   ' /* ftcommon.c:1223 computes only controller vibration; no gameplay, timing or RNG writes. */\n}\n')
    append(fall, 'src/melee/ft/ft_0DF0.c', ('ftCo_800DEEB8',))
    append(fall, 'src/melee/ft/kinds/ftCommon/ftCo_LandingAir.c',
           ('ftCo_LandingAir_EnterWithLag', 'ftCo_LandingAir_EnterWithMsidLag',
            'ftCo_LandingAir_Anim', 'ftCo_LandingAir_IASA',
            'ftCo_LandingAir_Phys', 'ftCo_LandingAir_Coll'))
    append(fall, 'src/melee/it/it_279C.c', ('it_8027B378', 'it_8027B4A4'))
    source = 'src/melee/ft/ft_0892.c'
    append(fall, source, ('ft_800898A8',))
    # The shared extractor recognizes struct/typedef returns; the original
    # accessor returns a union pointer. This typedef changes no representation.
    text = (root/source).read_text().replace('union Struct2070* ft_80089884',
                                           'NativeUnion2070* ft_80089884')
    body, line = definition(text, 'ft_80089884')
    with fall.open('a') as file:
        file.write('typedef union Struct2070 NativeUnion2070;\n'
                   f'#line {line} "{source}"\n{body}\n')
    collision = out/'projectile_collision.c'
    collision.write_text(preserve_capsule_fma(collision.read_text()))
    return [], ledger
