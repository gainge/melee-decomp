#!/usr/bin/env python3
"""Build the bounded Pichu skeleton component with original engine code."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import shutil

from build import ENGINE, HERE, ROOT, run
from sdk_math import definition, generate
from build_tick import generate_tick

EXTRA = [f'src/sysdolphin/baselib/{name}.c' for name in
         ('aobj', 'jobj', 'class', 'object', 'id', 'hash', 'mtx', 'random',
          'quatlib')]
EXTRA += ['src/melee/lb/lbanim.c', 'src/melee/ft/ftanim.c',
          'src/melee/ft/ftparts.c', 'src/melee/ft/fighter.c',
          'src/melee/ft/ftwaitanim.c', 'src/melee/ft/ftcolanim.c']
EXTRA += [f'src/melee/ft/kinds/ftCommon/{name}.c' for name in
          ('ftCo_AttackHi4', 'ftCo_AttackLw4', 'ftCo_AttackS3',
           'ftCo_AttackHi3', 'ftCo_AttackLw3', 'ftCo_Attack1',
           'ftCo_Escape', 'ftCo_Guard', 'ftCo_AppealS', 'ftCo_Dash',
           'ftCo_Squat', 'ftCo_Turn', 'ftCo_Walk')]
EXTRA += ['src/melee/ft/kinds/ftFox/ftfoxappeals.c',
          'src/melee/ft/ftwalkcommon.c']
LOCAL = [str((HERE / name).relative_to(ROOT)) for name in
         ('host.c', 'skeleton_services.c', 'wait_boundary.c', 'skeleton.c')]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=ROOT / 'build/native-skeleton')
    parser.add_argument('--cc', default='gcc')
    parser.add_argument('--sanitize', action='store_true')
    args = parser.parse_args()
    cc = shutil.which(args.cc)
    if not cc:
        parser.error('compiler unavailable')
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    generated = out / 'sdk_math.c'
    sdk_sources = generate(ROOT, generated)
    from numeric_math import trig_source, hermite_body, fobj_source, preserve_srt_fma
    numeric_fobj=out/'numeric_fobj.c'
    numeric_fobj.write_text(fobj_source(ROOT))
    numeric_trig=out/'numeric_trig.c'
    numeric_trig.write_text(trig_source(ROOT))
    numeric_spline=out/'numeric_spline.c'
    spline_body,spline_line=hermite_body((ROOT/'src/sysdolphin/baselib/spline.c').read_text())
    numeric_spline.write_text('#include <math.h>\n#include <sysdolphin/baselib/spline.h>\n'+f'#line {spline_line} "src/sysdolphin/baselib/spline.c"\n'+spline_body+'\n')
    original_spline=out/'original_spline.c'
    original_spline.write_text((ROOT/'src/sysdolphin/baselib/spline.c').read_text().replace('#include \"spline.h\"','#include <sysdolphin/baselib/spline.h>').replace('f32 splGetHelmite(', 'f32 native_unused_splGetHelmite(',1))
    numeric_mtx=out/'numeric_mtx.c'
    numeric_mtx.write_text('#include <dolphin/types.h>\nf32 native_msl_sinf(f32),native_msl_cosf(f32);\n#define sinf native_msl_sinf\n#define cosf native_msl_cosf\n#line 1 \"src/sysdolphin/baselib/mtx.c\"\n'+preserve_srt_fma((ROOT/'src/sysdolphin/baselib/mtx.c').read_text()).replace('#include "mtx.h"','#include <sysdolphin/baselib/mtx.h>').replace('#include "debug.h"','#include <sysdolphin/baselib/debug.h>').replace('#include "quatlib.h"','#include <sysdolphin/baselib/quatlib.h>'))
    sdk_sources += ['src/MSL/trigf.c','src/MSL/math_data.c','src/sysdolphin/baselib/spline.c','research/target-test/native/numeric_math.py']
    # ASan global registration retains unrelated render-class vtables in the full
    # ftparts unit. Compile the one required original helper separately; keep the
    # full unit in the fighter link probe. No sanitizer checks are disabled.
    parts_source = 'src/melee/ft/ftparts.c'
    body, line = definition((ROOT / parts_source).read_text(), 'ftParts_8007506C')
    binding_helper = out / 'parts_binding.c'
    binding_helper.write_text('#include <melee/ft/fighter.h>\n'
                              '#include <sysdolphin/baselib/jobj.h>\n'
                              f'#line {line} "{parts_source}"\n{body}\n')
    with binding_helper.open('a') as file:
        for name in ('ftPartSetRotX', 'ftPartSetRotY', 'ftPartSetRotZ',
                     'ftParts_IntpJObjLoad', 'ftParts_IntpJObjInfoInit',
                     'ftParts_8007462C', 'ftParts_8007482C',
                     'ftParts_80074E58',
                     'ftParts_SetupParts',
                     'ftParts_GetBoneIndex'):
            rot_body, rot_line = definition((ROOT / parts_source).read_text(), name)
            file.write(f'#line {rot_line} "{parts_source}"\n{rot_body}\n')
        parts_text = (ROOT / parts_source).read_text()
        scale_start = parts_text.index('struct {\n    Mtx mtx;')
        scale_end = parts_text.index('} ft_jobj_scale;', scale_start) + len('} ft_jobj_scale;')
        file.write(f'#line 25 "{parts_source}"\n'
                   f'{parts_text[scale_start:scale_end]}\n'
                   'HSD_JObjInfo ftJObj = { ftParts_JObjInfoInit };\n')
        for name in ('ftParts_JObjMakePositionMtx',
                     'ftParts_JObjInfoInit', 'ftParts_80073758'):
            part_body, part_line = definition(parts_text, name)
            file.write(f'#line {part_line} "{parts_source}"\n{part_body}\n')
        part_body, part_line = definition(parts_text, 'ftParts_80074194')
        part_body = part_body.replace(
            'hsdChangeClass(mobj, &ftMObj);',
            'native_fail("unsupported non-null fighter material");')
        file.write(f'#line {part_line} "{parts_source}"\n{part_body}\n')
    binding_text = binding_helper.read_text()
    binding_helper.write_text(binding_text.replace(
        '#include <melee/ft/fighter.h>\n',
        '#include <melee/ft/fighter.h>\n'
        '#include <melee/ft/ftparts.h>\n'
        '#include <sysdolphin/baselib/gobj.h>\n'
        '#include <sysdolphin/baselib/mtx.h>\n'
        '#include <sysdolphin/baselib/class.h>\n'
        '#include <sysdolphin/baselib/jobj.h>\n'
        'HSD_JObjInfo ftIntpJObj = { ftParts_IntpJObjInfoInit };\n', 1))
    model_source = 'src/melee/ft/ftcommon.c'
    model_body, model_line = definition((ROOT / model_source).read_text(),
                                        'ftCommon_GetModelScale')
    model_helper = out / 'fighter_model.c'
    model_helper.write_text('#include <melee/ft/fighter.h>\n'
                            '#include <sysdolphin/baselib/jobj.h>\n'
                            f'#line {model_line} "{model_source}"\n{model_body}\n')
    common_blend, common_blend_line = definition((ROOT / model_source).read_text(),
                                                'ftCommon_8007F6A4')
    with model_helper.open('a') as file:
        file.write(f'#line {common_blend_line} "{model_source}"\n{common_blend}\n')
    scene_animation = out / 'scene_animation.c'
    anim_source = 'src/melee/ft/ftanim.c'
    anim_body, anim_line = definition((ROOT / anim_source).read_text(),
                                      'ftAnim_80070308')
    anim_body = anim_body.replace(
        'void ftAnim_80070308(',
        'void native_scene_original_ftAnim_80070308(', 1)
    anim_body = anim_body.replace(
        'ftAnim_80070200(fp, &fp->ft_data->x8->x8, &fp->tobj_list, '
        '&fp->dobj_list);',
        'native_scene_texture_init(fp, &fp->ft_data->x8->x8, '
        '&fp->tobj_list, &fp->dobj_list);')
    scene_animation.write_text(
        '#include <melee/ft/fighter.h>\n'
        '#include <melee/ft/ftdata.h>\n'
        '#include <melee/ft/types.h>\n'
        '#include <sysdolphin/baselib/jobj.h>\n'
        'void native_scene_texture_init(Fighter*, struct ftData_x8_x8*, '
        'CostumeTObjList*, DObjList*);\n'
        f'#line {anim_line} "{anim_source}"\n{anim_body}\n')
    metal_source = 'src/melee/ft/ft_0C88.c'
    metal_body, metal_line = definition((ROOT / metal_source).read_text(),
                                        'ftCo_800C884C')
    with scene_animation.open('a') as file:
        file.write('#include <melee/ft/ft_0C88.h>\n'
                   '#include <melee/ft/ftmetal.h>\n'
                   '#include <melee/ft/ftparts.h>\n'
                   f'#line {metal_line} "{metal_source}"\n{metal_body}\n')
    parts_source = 'src/melee/ft/ftparts.c'
    parts_text = (ROOT / parts_source).read_text()
    with scene_animation.open('a') as file:
        for name in ('ftParts_8007487C', 'ftParts_800749CC',
                     'ftParts_80074ACC', 'ftParts_80074A4C', 'ftParts_80074A8C'):
            body, line = definition(parts_text, name)
            if name == 'ftParts_800749CC':
                body = body.replace('void ftParts_800749CC(',
                                    'void native_scene_original_ftParts_800749CC(', 1)
            file.write(f'#line {line} "{parts_source}"\n{body}\n')
    dynamics_source = 'src/melee/ft/ftdynamics.c'
    dynamics_body, dynamics_line = definition(
        (ROOT / dynamics_source).read_text(), 'ftCo_8009CF84')
    dynamics_body = dynamics_body.replace(
        'void ftCo_8009CF84(',
        'void native_scene_original_ftCo_8009CF84(', 1)
    with scene_animation.open('a') as file:
        file.write('#include <melee/lb/lb_00F9.h>\n'
                   'void ftCo_8009CB40(Fighter*, ssize_t, bool, FigaTree*);\n'
                   f'#line {dynamics_line} "{dynamics_source}"\n'
                   f'{dynamics_body}\n')
    with scene_animation.open('a') as file:
        file.write('#include <melee/ft/inlines.h>\n'
                   '#include <melee/ft/kinds/ftPikachu/ftpikachu.h>\n'
                   '#include <melee/ft/kinds/ftPikachu/types.h>\n'
                   '#include <melee/ft/kinds/ftPichu/ftpichu.h>\n'
                   '#include <melee/ft/kinds/ftPichu/types.h>\n'
                   '#include <melee/it/it_3F14.h>\n'
                   '#include <melee/it/it_26B1.h>\n')
        for path, name in (
            ('src/melee/ft/kinds/ftPikachu/ftpikachu.c',
             'ftPk_Init_OnLoadForPichu'),
            ('src/melee/ft/kinds/ftPikachu/ftpikachu.c',
             'ftPk_Init_LoadSpecialAttrs'),
            ('src/melee/ft/kinds/ftPichu/ftpichu.c',
             'ftPc_Init_OnLoad'),
            ('src/melee/ft/kinds/ftPichu/ftpichu.c',
             'ftPc_Init_OnDeath'),
            ('src/melee/ft/kinds/ftPichu/ftpichu.c',
             'ftPc_Init_LoadSpecialAttrs'),
            ('src/melee/it/it_26B1.c', 'it_8026B3F8'),
        ):
            body, line = definition((ROOT / path).read_text(), name)
            if name == 'ftPc_Init_LoadSpecialAttrs':
                body = body.replace('void ftPc_Init_LoadSpecialAttrs(',
                    'void native_scene_original_ftPc_Init_LoadSpecialAttrs(', 1)
            file.write(f'#line {line} "{path}"\n{body}\n')
    lookup_source = 'src/melee/ft/ftdata.c'
    lookup_text = (ROOT / lookup_source).read_text()
    lookup_body, lookup_line = definition(lookup_text, 'ftData_80085E50')
    lookup_body = lookup_body.replace(
        'struct ftData_80085FD4_ret* temp_r3;',
        'Fighter_WaitAnimData* temp_r3;')
    lookup_body = lookup_body.replace(
        'temp_r3 = ftData_80085FD4(arg0, msid);',
        'temp_r3 = native_scene_motion_row(arg0, msid);')
    if ('native_scene_motion_row(arg0, msid)' not in lookup_body or
            'struct ftData_80085FD4_ret* temp_r3;' in lookup_body):
        raise ValueError('Pichu motion lookup source layout changed')
    with scene_animation.open('a') as file:
        file.write('#include <melee/pl/player.h>\n'
                   '#include <melee/lb/lbarq.h>\n'
                   '#include <melee/lb/lbarchive.h>\n'
                   'Fighter_WaitAnimData* native_scene_motion_row(Fighter*, int);\n'
                   f'#line {lookup_line} "{lookup_source}"\n'
                   f'{lookup_body}\n')
        owner_body, owner_line = definition(lookup_text, 'ftData_80086060')
        file.write(f'#line {owner_line} "{lookup_source}"\n'
                   f'{owner_body}\n')
        transition_body, transition_line = definition(lookup_text, 'ftData_80085CD8')
        transition_body = transition_body.replace(
            'void ftData_80085CD8(', 'void native_scene_original_ftData_80085CD8(', 1)
        transition_body = transition_body.replace(
            '(struct Fighter_WaitAnimData*) ftData_80085FD4(arg1, msid)',
            'native_scene_transition_motion_row(arg1, msid)')
        if 'native_scene_transition_motion_row(arg1, msid)' not in transition_body:
            raise ValueError('transition motion lookup source changed')
        file.write('Fighter_WaitAnimData* native_scene_transition_motion_row(Fighter*, int);\n'
                   f'#line {transition_line} "{lookup_source}"\n'
                   f'{transition_body}\n')
    collision_source = 'src/melee/ft/ftcoll.c'
    collision_body, collision_line = definition(
        (ROOT / collision_source).read_text(), 'ftColl_8007B320')
    collision_body = collision_body.replace(
        'void ftColl_8007B320(',
        'void native_scene_original_ftColl_8007B320(', 1)
    with scene_animation.open('a') as file:
        file.write('#include <melee/ft/kinds/ftCommon/types.h>\n'
                   f'#line {collision_line} "{collision_source}"\n'
                   f'{collision_body}\n')
    camera_source = 'src/melee/cm/camera.c'
    camera_text = (ROOT / camera_source).read_text()
    if 'Camera_Init(70);' not in (ROOT / 'src/melee/gm/gmvs.c').read_text():
        raise ValueError('gmvs Target Test camera subject count changed')
    with scene_animation.open('a') as file:
        file.write('#include <melee/cm/camera.h>\n'
                   '#include <melee/cm/types.h>\n'
                   'extern CmSubject* cm_804D6458;\n'
                   'extern CmSubject* cm_804D6460;\n'
                   'extern CmSubject* cm_804D6468;\n')
        for name in ('Camera_80028F5C', 'Camera_80029020',
                     'Camera_80029044'):
            body, line = definition(camera_text, name)
            if name == 'Camera_80029020':
                body = body.replace('CmSubject* Camera_80029020(',
                                    'CmSubject* native_scene_original_Camera_80029020(', 1)
            file.write(f'#line {line} "{camera_source}"\n{body}\n')
        for path, name in (
                ('src/melee/ft/ftcommon.c', 'ftCommon_800804EC'),
                ('src/melee/ft/ft_0C88.c', 'ftCo_800C88A0')):
            body, line = definition((ROOT / path).read_text(), name)
            file.write(f'#line {line} "{path}"\n{body}\n')
        modifier_source = 'src/melee/ft/ftchangeparam.c'
        modifier_body, modifier_line = definition(
            (ROOT / modifier_source).read_text(), 'ftCo_800D105C')
        modifier_body = modifier_body.replace('void ftCo_800D105C(',
            'void native_scene_original_ftCo_800D105C(', 1)
        file.write('#include <melee/ft/ftchangeparam.h>\n'
                   'extern HSD_GObjEvent ftKindCalcIndiviParamTable[];\n'
                   f'#line {modifier_line} "{modifier_source}"\n'
                   f'{modifier_body}\n')
        file.write('#include <melee/gr/stage.h>\n'
                   '#include <melee/gr/ground.h>\n')
        for path, name in (
                ('src/melee/ft/kinds/ftCommon/ftCo_Bury.c', 'ftCo_800C09B4'),
                ('src/melee/ft/ftcommon.c', '_func_8007E2FC_inline'),
                ('src/melee/ft/ftcommon.c', 'ftCommon_8007E2FC'),
                ('src/melee/ft/ft_0881.c', 'ft_800890BC'),
                ('src/melee/ft/ft_0892.c', 'ft_800892D4'),
                ('src/melee/ft/ft_0819.c', 'ft_80081938')):
            body, line = definition((ROOT / path).read_text(), name)
            file.write(f'#line {line} "{path}"\n{body}\n')
        audio_source = 'src/melee/ft/ft_0881.c'
        audio_body, audio_line = definition((ROOT / audio_source).read_text(),
                                            'ft_80088A50')
        audio_body = audio_body.replace('lbAudioAx_80023870(',
                                         'native_scene_audio_stop_channel(')
        audio_body = audio_body.replace('lbAudioAx_8002500C(',
                                         'native_scene_audio_release_handle(')
        audio_body = audio_body.replace('lbAudioAx_80025038(',
                                         'native_scene_audio_release_handle(')
        file.write('void native_scene_audio_stop_channel(int,int,int,int);\n'
                   'void native_scene_audio_release_handle(int);\n'
                   f'#line {audio_line} "{audio_source}"\n{audio_body}\n')
    with scene_animation.open('a') as file:
        file.write('#include <melee/ft/ftcoll.h>\n'
                   '#include <melee/ft/ftmetal.h>\n'
                   '#include <melee/ft/ftcolanim.h>\n'
                   '#include <melee/ft/ft_0C88.h>\n'
                   '#include <melee/ft/ft_0C8C.h>\n'
                   '#include <melee/ft/ftchangeparam.h>\n'
                   '#include <melee/ft/ft_081B.h>\n'
                   '#include <melee/lb/lbcollision.h>\n'
                   '#include <melee/lb/lbspdisplay.h>\n#include <melee/lb/lb_013B.h>\n'
                   '#include <melee/lb/lbrefract.h>\n'
                   '#include <melee/ft/ftmaterial.h>\n'
                   '#include <melee/ft/ftCo_800C7CA0.h>\n'
                   '#include <melee/ft/ftcommon.h>\n'
                   'void enableMetal(Fighter*);\n')
        for path, name in (
                ('src/melee/ft/ftmetal.c', 'ftCo_800C8438'),
                ('src/melee/ft/ft_0C88.c', 'ftCo_800C88D4_inline'),
                ('src/melee/ft/ft_0C88.c', 'ftCo_800C89A0'),
                ('src/melee/ft/ft_0C8C.c', 'ftCo_800C8FC4'),
                ('src/melee/ft/ftcoll.c', 'ftColl_8007AFF8'),
                ('src/melee/ft/ftcoll.c', 'ftColl_8007B0C0'),
                ('src/melee/lb/lbcollision.c', 'lbColl_80008428')):
            body, line = definition((ROOT / path).read_text(), name)
            file.write(f'#line {line} "{path}"\n{body}\n')
    with scene_animation.open('a') as file:
        file.write('#include <melee/ft/kinds/ftCommon/ftCo_0A01.h>\n'
                   '#include <melee/ft/ftcpuattack.h>\n'
                   '#include <melee/mp/mplib.h>\n'
                   '#include <melee/gr/grbigblue.h>\n'
                   '#include <melee/gr/grinishie1.h>\n'
                   '#include <melee/gr/grcorneria.h>\n'
                   '#include <melee/gr/grvenom.h>\n'
                   '#include <sysdolphin/baselib/random.h>\n'
                   '#include <melee/ef/efasync.h>\n'
                   '#include <melee/ef/types.h>\n'
                   'extern HSD_ObjAllocData efAsync_AllocData;\n'
                   'bool ftCo_800A1B38(enum_t);\n'
                   'Fighter* ftCo_800A589C(Fighter*);\n')
        for path, name in (
                ('src/melee/gr/grbigblue.c', 'grBigBlue_801EF844'),
                ('src/melee/gr/grinishie1.c', 'grInishie1_801FCAAC'),
                ('src/melee/gr/grcorneria.c', 'grCorneria_801E2D90'),
                ('src/melee/gr/grvenom.c', 'grVenom_80206D10'),
                ('src/melee/ft/kinds/ftCommon/ftCo_0A01.c', 'ftCo_800A1B38'),
                ('src/melee/ft/kinds/ftCommon/ftCo_0A01.c', 'ftCo_800A0FB0'),
                ('src/melee/ft/kinds/ftCommon/ftCo_0A01.c', 'ftCo_800A101C'),
                ('src/melee/ft/ftcpuattack.c', 'ftCo_800B9704'),
                ('src/melee/ef/efasync.c', 'efAsync_QueueClear')):
            body, line = definition((ROOT / path).read_text(), name)
            if name == 'ftCo_800A0FB0':
                body = body.replace('bool ftCo_800A0FB0(',
                                    'bool native_scene_original_ftCo_800A0FB0(', 1)
            if name == 'ftCo_800A101C':
                body = body.replace('void ftCo_800A101C(',
                                    'void native_scene_original_ftCo_800A101C(', 1)
            if name == 'efAsync_QueueClear':
                body = body.replace('void efAsync_QueueClear(',
                                    'void native_scene_original_efAsync_QueueClear(', 1)
            file.write(f'#line {line} "{path}"\n{body}\n')
    with scene_animation.open('a') as file:
        file.write('#include <melee/lb/lb_00B0.h>\n'
                   '#include <melee/lb/lb_00F9.h>\n'
                   '#include <melee/ft/ft_0892.h>\n'
                   '#include <melee/ft/ftwaitanim.h>\n'
                   '#include <melee/ft/ft_07C1.h>\n'
                   '#include <melee/ft/ft_07C6.h>\n'
                   '#include <melee/ft/ftlib.h>\n'
                   '#include <melee/ft/kinds/ftCommon/ftCo_Fall.h>\n'
                   '#include <melee/ft/kinds/ftCommon/ftCo_HammerWait.h>\n'
                   '#include <melee/ft/kinds/ftCommon/ftCo_HammerFall.h>\n'
                   '#include <melee/ft/kinds/ftCommon/ftCo_DamageFall.h>\n'
                   '#include <melee/ft/kinds/ftMasterHand/ftmasterhandwait12.h>\n'
                   '#include <melee/ft/kinds/ftCrazyHand/ftcrazyhandtagcancel.h>\n')
        for path, name in (
                ('src/melee/ft/ft_07C1.c', 'ft_8007C224'),
                ('src/melee/ft/ft_07C1.c', 'ft_8007C17C'),
                ('src/melee/ft/ft_07C6.c', 'ft_8007C630'),
                ('src/melee/lb/lbcollision.c', 'lbColl_80008440'),
                ('src/melee/ft/ftlib.c', 'ftLib_GetKind'),
                ('src/melee/ft/ftlib.c', 'ftLib_DisableInput'),
                ('src/melee/ft/ftcommon.c', 'ftCommon_8007D92C'),
                ('src/melee/ft/ftcommon.c', 'ftCommon_ClampSelfVelX'),
                ('src/melee/ft/ftcommon.c', 'ftCommon_ClampAirDrift'),
                ('src/melee/ft/kinds/ftCommon/ftCo_Fall.c', 'ftCo_Fall_inline'),
                ('src/melee/ft/kinds/ftCommon/ftCo_Fall.c', 'ftCo_Fall_Enter'),
                ('src/melee/ft/ftdynamics.c', 'ftCo_8009E7B4')):
            body, line = definition((ROOT / path).read_text(), name)
            if name == 'ftCo_8009E7B4':
                body = body.replace('void ftCo_8009E7B4(',
                                    'void native_scene_original_ftCo_8009E7B4(', 1)
            if name == 'ftCo_Fall_Enter':
                body = body.replace('void ftCo_Fall_Enter(',
                                    'void native_scene_original_ftCo_Fall_Enter(', 1)
            if name in ('ft_8007C17C', 'ft_8007C630'):
                body = body.replace('void ' + name + '(',
                                    'void native_scene_original_' + name + '(', 1)
            file.write(f'#line {line} "{path}"\n{body}\n')
    player_source = 'src/melee/pl/player.c'
    player_text = (ROOT / player_source).read_text()
    gmvs_source = 'src/melee/gm/gmvs.c'
    gmvs_text = (ROOT / gmvs_source).read_text()
    mapping_type = player_text[player_text.index('typedef struct _ftMapping'):]
    mapping_type = mapping_type[:mapping_type.index('} ftMapping;') + len('} ftMapping;')]
    mapping_table = player_text[player_text.index('ftMapping ftMapping_list'):]
    mapping_table = mapping_table[:mapping_table.index('};') + 2]
    player_helper = out / 'transition_player.c'
    player_helper.write_text('#include <melee/pl/player.h>\n'
                             '#include <melee/pl/plbonus.h>\n'
                             '#include <melee/pl/plbonuslib.h>\n'
                             '#include <melee/pl/plstale.h>\n'
                             '#include <melee/pl/plattack.h>\n'
                             '#include <melee/pl/pl_040D.h>\n'
                             '#include <melee/pl/pltrick.h>\n'
                             '#include <melee/ft/fighter.h>\n'
                             '#include <melee/ft/ft_0877.h>\n'
                              '#include <melee/ft/ft_0881.h>\n'
                              '#include <melee/ft/kinds/ftCommon/ftCo_09F7.h>\n'
                             '#include <melee/ft/ftlib.h>\n'
                             '#include <melee/mp/mpcoll.h>\n'
                             '#include <sysdolphin/baselib/debug.h>\n'
                             '#include <sysdolphin/baselib/rumble.h>\n'
                             + mapping_type + '\n' + mapping_table + '\n'
                             'StaticPlayer player_slots[Gm_Player_NumMax];\n'
                             'HSD_ObjAllocData Player_AllocData;\n'
                             'u16 staleAttackInstance = 1;\n'
                             'u16 unk_804D6480 = 1;\n')
    with player_helper.open('a') as file:
        for source, body_text, name in [(player_source, player_text, 'Player_CheckSlot'),
                                        (player_source, player_text, 'Player_InitOrResetPlayer'),
                                        (player_source, player_text, 'Player_InitAllPlayers'),
                                        (player_source, player_text, 'Player_80036DA4'),
                                        (player_source, player_text, 'Player_80032768'),
                                        (player_source, player_text, 'Player_LoadPlayerCoords'),
                                        (player_source, player_text, 'Player_GetDamage'),
                                        (player_source, player_text, 'Player_80031AD0'),
                                        (player_source, player_text, 'Player_8003544C'),
                                        (player_source, player_text, 'Player_GetModelScale'),
                                        (player_source, player_text, 'Player_GetSubColor'),
                                        (player_source, player_text, 'Player_GetFlagsBit3'),
                                        (player_source, player_text, 'Player_GetFlagsBit5'),
                                        (player_source, player_text, 'Player_GetFlagsBit6'),
                                        (player_source, player_text, 'Player_GetFlagsBit7'),
                                        (player_source, player_text, 'Player_GetMoreFlagsBit0'),
                                        (player_source, player_text, 'Player_GetCpuType'),
                                        (player_source, player_text, 'Player_GetCpuLevel'),
                                        (player_source, player_text, 'Player_GetMoreFlagsBit1'),
                                        (player_source, player_text, 'Player_GetMoreFlagsBit2'),
                                        (player_source, player_text, 'Player_GetMoreFlagsBit6'),
                                        (player_source, player_text, 'Player_GetFlagsAEBit0'),
                                        (player_source, player_text, 'Player_GetUnk6A8Ptr'),
                                        (player_source, player_text, 'Player_8003248C'),
                                        (player_source, player_text,
                                         'Player_GetStaleMoveTableIndexPtr2'),
                                        (player_source, player_text,
                                         'Player_GetStaleMoveTableIndexPtr'),
                                        (player_source, player_text,
                                         'Player_GetActionStats'),
                                        ('src/melee/pl/plbonuslib.c',
                                         (ROOT / 'src/melee/pl/plbonuslib.c').read_text(),
                                         'pl_80040330'),
                                        ('src/melee/pl/plstale.c',
                                         (ROOT / 'src/melee/pl/plstale.c').read_text(),
                                         'plStale_InitAttackInstance'),
                                        ('src/melee/pl/plstale.c',
                                         (ROOT / 'src/melee/pl/plstale.c').read_text(),
                                         'plStale_ResetStaleMoveTableForPlayer'),
                                        ('src/melee/pl/plattack.c',
                                         (ROOT / 'src/melee/pl/plattack.c').read_text(),
                                         'plAttack_80037590'),
                                        ('src/melee/pl/plattack.c',
                                         (ROOT / 'src/melee/pl/plattack.c').read_text(),
                                         'clearAttackStats'),
                                        ('src/melee/pl/plattack.c',
                                         (ROOT / 'src/melee/pl/plattack.c').read_text(),
                                         'plAttack_8003759C'),
                                        ('src/melee/pl/plbonus.c',
                                         (ROOT / 'src/melee/pl/plbonus.c').read_text(),
                                         'pl_8003891C'),
                                        ('src/melee/pl/plbonus.c',
                                         (ROOT / 'src/melee/pl/plbonus.c').read_text(),
                                         'fn_80038FB8'),
                                        ('src/melee/pl/pl_040D.c',
                                         (ROOT / 'src/melee/pl/pl_040D.c').read_text(),
                                         'pl_80040DDC'),
                                        ('src/melee/pl/pl_040D.c',
                                         (ROOT / 'src/melee/pl/pl_040D.c').read_text(),
                                         'pl_80041524'),
                                        ('src/melee/pl/pl_040D.c',
                                         (ROOT / 'src/melee/pl/pl_040D.c').read_text(),
                                         'pl_800418F4'),
                                        ('src/melee/pl/plstale.c',
                                         (ROOT / 'src/melee/pl/plstale.c').read_text(),
                                         'plStale_IncrementAttackInstance'),
                                        ('src/melee/pl/plattack.c',
                                         (ROOT / 'src/melee/pl/plattack.c').read_text(),
                                         'plAttack_80037B08'),
                                        ('src/melee/pl/pltrick.c',
                                         (ROOT / 'src/melee/pl/pltrick.c').read_text(),
                                         'pl_80037C60'),
                                        (model_source, (ROOT / model_source).read_text(),
                                         'ftCommon_8007ECD4'),
                                        (model_source, (ROOT / model_source).read_text(),
                                         'ftCommon_8007E2F4'),
                                        ('src/melee/mp/mpcoll.c',
                                         (ROOT / 'src/melee/mp/mpcoll.c').read_text(),
                                         'mpClearFloorSkip'),
                                        ('src/melee/ft/ft_0DF0.c',
                                         (ROOT / 'src/melee/ft/ft_0DF0.c').read_text(),
                                         'ftCo_800DEEA8')]:
            body, line = definition(body_text, name)
            if name == 'Player_LoadPlayerCoords':
                body = body.replace('void Player_LoadPlayerCoords(',
                                    'void native_scene_original_Player_LoadPlayerCoords(', 1)
            file.write(f'#line {line} "{source}"\n{body}\n')
        scene_player_names = sorted(set(re.findall(
            r'\b(Player_(?:Set|Get)[A-Za-z0-9_]+)\s*\(',
            gmvs_text[gmvs_text.index('void fn_8016D8AC('):
                      gmvs_text.index('bool fn_8016E5C0(')])))
        existing_player_names = {'Player_GetStaleMoveTableIndexPtr2',
                                 'Player_GetStaleMoveTableIndexPtr',
                                 'Player_GetActionStats'}
        for name in scene_player_names:
            if name in existing_player_names:
                continue
            body, line = definition(player_text, name)
            file.write(f'#line {line} "{player_source}"\n{body}\n')
    gmvs_source = 'src/melee/gm/gmvs.c'
    gmvs_text = (ROOT / gmvs_source).read_text()
    scene_helper = out / 'target_scene.c'
    scene_helper.write_text(gmvs_text[:gmvs_text.index('static u32 lbl_803D5620')]
        + 'static u32 lbl_803D5620[] = {0x7C859, 0x7C85A, 0x7C85B, 0x7C85C};\n'
        + 'static u32 lbl_803D5630[] = {U32_MAX, 0x7C858, 0x7C862, '
          '0x7C85F, 0x7C854, 0x7C853};\n'
        + 'static VsSceneController controller;\n'
        + 'static StartMeleeData target_start;\n'
        + 'HSD_PadStatus HSD_PadCopyStatus[4];\n'
        + 'void native_scene_camera_pool_prepare(unsigned);\n'
        + 'extern unsigned native_scene_camera_pool_count;\n'
        + 'void Camera_SetQuakeScale(f32 value) { '
          'if (value != 1.f) native_fail("unsupported scene quake scale"); }\n')
    with scene_helper.open('a') as file:
        for source, names in [
            ('src/melee/gm/gm_1601.c',
             ('gm_SetupPlayerDefaults', 'gm_SetupAllPlayerDefaults',
              'gm_SetupRulesDefaults', 'fn_80160840', 'gm_80160854')),
            ('src/melee/gm/gm_1B03.c',
             ('gm_801B05F4', 'gm_SetupHumanPlayer')),
            (gmvs_source,
             ('gmVs_GetSceneController', 'fn_8016D8AC', 'fn_8016DCC0',
              'direction', 'getSpawnPoint', 'setPlayerUnk45', 'get_unk_float',
              'fn_8016DEEC', 'fn_8016E124', 'fn_8016E2BC'))]:
            body_text = (ROOT / source).read_text()
            for name in names:
                body, line = definition(body_text, name)
                file.write(f'#line {line} "{source}"\n{body}\n')
    with scene_helper.open('a') as file:
        file.write('void native_target_scene_prepare(void) {\n'
                   '  extern void native_startup_tick_period(float);\n'
                   '  gm_SetupRulesDefaults(&target_start.rules);\n'
                   '  gm_SetupAllPlayerDefaults(target_start.players);\n'
                   '  gm_SetupHumanPlayer(target_start.players, CKind_Pichu, 0, 1, 0);\n'
                   '  target_start.players[0].xC_b1 = false;\n'
                   '  target_start.rules.match_kind = 1;\n'
                   '  target_start.rules.is_teams = false;\n'
                   '  target_start.rules.timer_enabled = true;\n'
                   '  target_start.rules.time_limit = 0;\n'
                   '  target_start.rules.timer_counts_up = true;\n'
                   '  target_start.rules.timer_shows_hours = true;\n'
                   '  target_start.rules.x4_2 = true;\n'
                   '  target_start.rules.x2_5 = false;\n'
                   '  target_start.rules.x5_1 = true;\n'
                   '  target_start.rules.x4_3 = true;\n'
                   '  target_start.rules.x4_4 = false;\n'
                   '  target_start.rules.x3_1 = false;\n'
                   '  target_start.rules.x3_3 = true;\n'
                   '  target_start.rules.x3_2 = true;\n'
                   '  target_start.rules.sd_penalty = -1;\n'
                   '  target_start.rules.x18 = 0;\n'
                   '  target_start.rules.x20 = 0;\n'
                   '  target_start.rules.x3_7 = true;\n'
                   '  target_start.rules.x9 = 1;\n'
                   '  target_start.rules.item_freq = -1;\n'
                   '  target_start.rules.on_pause_override = gm_80165290;\n'
                   '  target_start.rules.stkind = 0x31;\n'
                   '  if (target_start.rules.x54 != NULL) '
                   'native_fail("Target Test unexpectedly uses singleplayer branch");\n'
                   '  if(native_integrated_start){gm_801A4B50(1);native_startup_tick_period(target_start.rules.game_speed); }\n'
                   '  native_scene_camera_pool_prepare(native_scene_camera_pool_count);\n'
                   '  fn_8016DCC0(&target_start);\n'
                   '  if (controller.state.is_singleplayer != 0) '
                   'native_fail("Target Test scene branch changed");\n'
                   '  if (controller.start.stkind != 0x31 || '
                   'controller.state.fighters[0].x0 != CKind_Pichu) '
                   'native_fail("Target Test stage or fighter selection changed");\n'
                   '}\n'
                   'void native_target_scene_spawn(void) { fn_8016E2BC(); }\n'
                   'void native_scene_stage_scalar_prepare(void){controller.state.unk_34=get_unk_float();if(controller.state.unk_34!=1.f)native_fail("Target Test source stage scalar changed");}\n'
                   'struct StartMeleeRules* native_scene_GetRules(void){return &controller.start;}\n'
                   'void native_course_rules_prepare(void){gm_SetupRulesDefaults(&controller.start);controller.start.item_freq=-1;controller.start.x20=0;controller.start.stkind=0x31;}\n')
    ftdata_source = 'src/melee/ft/ftdata.c'
    ftdata_text = (ROOT / ftdata_source).read_text()
    indivi_match = re.search(r'ftKindCalcIndiviParamTable\[Ft_Kind_Max\]'
                            r'\s*=\s*\{([^}]+)\}', ftdata_text)
    indivi_rows = [entry.strip() for entry in indivi_match.group(1).split(',')
                  if entry.strip()] if indivi_match else []
    if (len(indivi_rows) != 33 or
            indivi_rows[23] != 'ftPc_Init_LoadSpecialAttrs'):
        raise ValueError('Pichu individual attribute callback changed')
    pichu_source = (ROOT / 'src/melee/ft/kinds/ftPichu/ftpichu.c').read_text()
    if ('char ftPc_Init_DatFilename[] = "PlPc.dat";' not in pichu_source or
            'char ftPc_Init_DataName[] = "ftDataPichu";' not in pichu_source):
        raise ValueError('Pichu archive names changed in original source')
    costume_initializer = ftdata_text[
        ftdata_text.index('CostumeListsForeachCharacter[Ft_Kind_Max] = {'):]
    costume_initializer = costume_initializer[:costume_initializer.index('};')]
    costume_names = re.findall(
        r'\{\s*(ft[A-Za-z0-9]+_CostumeList),\s*'
        r'(?:ARRAY_SIZE\([^)]*\)|FTNANA_COSTUME_COUNT)\s*\}',
        costume_initializer)
    costume_definitions = '\n'.join(
        path.read_text() for path in
        (ROOT / 'src/melee/ft/kinds').rglob('*.c'))
    costume_counts = {name: int(count) for name, count in re.findall(
        r'UnkCostumeStruct\s+(ft[A-Za-z0-9]+_CostumeList)\[(\d+)\]',
        costume_definitions)}
    if len(costume_names) != 33 or len(set(costume_names)) != 33 or any(
            name not in costume_counts for name in costume_names):
        raise ValueError('incomplete original fighter costume list definitions')
    scene_ftdata = out / 'scene_ftdata.c'
    scene_motion_tables = out / 'scene_motion_tables.c'
    scene_plco = str((HERE / 'scene_plco.c').relative_to(ROOT))
    scene_stage = out / 'scene_stage.c'
    stage_text=(ROOT/'src/melee/gr/stage.c').read_text()
    stage_map=re.search(r'struct StageIdMapEntry stage_id_map\[\] = \{.*?\n\};',stage_text,re.S).group()
    scene_stage.write_text(
        '#include <melee/gr/ground.h>\n'
        '#include <melee/gr/stage.h>\n'
        '#include <melee/lb/lb_00B0.h>\n'
        '#include <melee/lb/lbvector.h>\n'
        '#include <melee/mp/mplib.h>\n'
        '#include <sysdolphin/baselib/debug.h>\n'
        'struct StageIdMapEntry {GrKind grkind;s32 unk1,unk2;};\n'
        'struct StageSelection {StKind stkind;struct StageIdMapEntry* entry;};\n'
        'struct StageSelection selected_stage={St_Kind_Izumi,NULL};\n'
        'StageIdPair default_stage_pair={Gr_Kind_Izumi,St_Kind_Izumi};\n'+stage_map+'\n')
    with scene_stage.open('a') as file:
        for source, name in [('src/melee/gr/ground.c', 'Ground_801C2D24'),
                             ('src/melee/gr/stage.c', 'Stage_80224E64'),
                             *[('src/melee/gr/stage.c',n) for n in ('Stage_802251E8','Stage_8022524C','Stage_80225298')]]:
            body, line = definition((ROOT / source).read_text(), name)
            file.write(f'#line {line} "{source}"\n{body}\n')
    scene_course = out / 'scene_course.c'
    course_host = str((HERE / 'course.c').relative_to(ROOT))
    course_stage_source = 'src/melee/gr/grtpichu.c'
    scene_course.write_text(
        '#include <melee/gr/ground.h>\n#include <melee/gr/grdatfiles.h>\n'
        '#include <melee/gr/granime.h>\n#include <melee/gr/grmaterial.h>\n'
        '#include <melee/ft/ftdevice.h>\n#include <melee/ty/tydisplay.h>\n#include <melee/gm/gmvs.h>\n#include <sysdolphin/baselib/particle.h>\n'
        '#include <melee/gr/inlines.h>\n#include <melee/gr/grdisplay.h>\n#include <melee/lb/lb_00B0.h>\n'
        '#include <melee/lb/lbspdisplay.h>\n#include <melee/lb/lb_013B.h>\n#include <melee/lb/lb_00F9.h>\n'
        '#include <melee/lb/lbvector.h>\n#include <melee/mp/mplib.h>\n'
        '#include <melee/mp/mpcoll.h>\n#include <melee/it/itzako.h>\n'
        '#include <melee/it/it_3F14.h>\n#include <melee/it/it_26B1.h>\n#include <melee/it/item.h>\n'
        '#include <melee/it/inlines.h>\n#include <melee/ft/fighter.h>\n'
        '#include <melee/ft/ftlib.h>\n#include <melee/gm/gm_unsplit.h>\n'
        '#include <sysdolphin/baselib/gobj.h>\n#include <sysdolphin/baselib/gobjobject.h>\n'
        '#include <sysdolphin/baselib/gobjplink.h>\n#include <sysdolphin/baselib/gobjuserdata.h>\n#include <sysdolphin/baselib/gobjgxlink.h>\n#include <sysdolphin/baselib/gobjproc.h>\n'
        '#include <sysdolphin/baselib/jobj.h>\n#include <sysdolphin/baselib/cobj.h>\n'
        '#include <sysdolphin/baselib/id.h>\n#include <sysdolphin/baselib/memory.h>\n'
        '#include <sysdolphin/baselib/random.h>\n#include <sysdolphin/baselib/debug.h>\n'
        'extern StageData grTPc_StageData;\n'
        'static StageData* stage_datas[64] = {[Gr_Kind_TPichu]=&grTPc_StageData};\n'
        'static u8 ground_disable_storage[64];\n'
        'static u8* Ground_804D6950=ground_disable_storage;\n'
        'static s16 Ground_804D6954;\nstatic const int Gr_CObj_Max=4;\n'
        'static const ssize_t buffer_size=64;\nstatic void zeroBuffer(void);\n'
        'static const HSD_Joint Ground_803B7E0C={.scale={1,1,1}};\n'
        'static void Ground_801C1CD0(HSD_GObj*);\n'
        'static void Ground_801C1D38(HSD_GObj*);\n'
        'static void Ground_801C2BBC(Ground_GObj*,int);\n'
        'static void Ground_801C2BD4(void*);\n'
        'static ColorOverlay* grMaterial_GetOverlay(Ground* gp){return &gp->color_overlay;}\n'
        'HSD_GObj* Item_8026862C(SpawnItem*);\n'
        'static void Ground_801C28CC(s32*,StKind);\nstatic void Ground_801C5878(void);\n'
        'static void panicMissingStageParam(StKind k,ssize_t n){native_fail("unsupported missing stage scalar row");}\n'
        'static void Ground_801C1E94(void){if(stage_info.grkind!=Gr_Kind_TPichu)native_fail("unsupported stage fog output");}\n'
        'static void Ground_801C466C(void){if(stage_info.grkind!=Gr_Kind_TPichu)native_fail("unsupported stage light output");}\n'
        'void native_course_callback_prepare(void){\n'
        ' StageCallbacks* cb=&grTPc_StageData.callbacks[2];\n'
        ' if(cb->flags!=0xC0000000u)native_fail("Pichu stage callback flags changed");\n'
        ' cb->flags=0;cb->flags_b0=true;cb->flags_b1=true;\n'
        '}\nvoid native_course_source_prepare(void){zeroBuffer();native_course_callback_prepare();}\n')
    course_extract = [
        ('src/melee/gr/ground.c', n) for n in
        ('Ground_801C0498','Ground_801BFFB0','Ground_801C0378','Ground_801C0754','Ground_801C0800',
         'Ground_801C28CC','Ground_OnLoad','Ground_801C38D0','Ground_801C38EC',
         'Ground_801C3900','Ground_801C392C','Ground_801C3950','Ground_801C3960','Ground_801C3970',
         'initSinglePlayerDisplay','Ground_801C5878',
         'zeroBuffer','mem_free','alloc_user_data_ground','get_jobj_inline',
         'Ground_801C34AC','Ground_GetStageGObj',
         'Ground_801C1CD0','Ground_801C1D38','Ground_801C2BBC','Ground_801C2BD4',
         'Ground_801C3128','Ground_801C3214','Ground_InitMapColl','Ground_UpdateMapColl',
         'Ground_801C39C0','Ground_801C3BB4','Ground_801C4210','Ground_801C42AC','Ground_801C4338')]
    course_extract += [('src/melee/gr/grmaterial.c', n) for n in
                       ('grMaterial_801C8B68','grMaterial_801C95C4')]
    course_extract += [('src/melee/gr/granime.c','grAnime_801C8138'),
                       ('src/melee/lb/lb_00B0.c','lb_8000B804'),
                       ('src/melee/ft/ftlib.c','sgn'),
                       ('src/melee/ft/ftlib.c','ftLib_GetOpponentsDir'),
                       ('src/melee/it/it_26B1.c','it_8026B684'),
                       ('src/melee/it/it_26B1.c','it_8026B40C'),
                       ('src/melee/it/itzako.c','it_8027B5B0')]
    with scene_course.open('a') as file:
        for source, name in course_extract:
            body, line = definition((ROOT/source).read_text(),name)
            file.write(f'#line {line} "{source}"\n{body}\n')
    dat_text=(ROOT/'src/melee/gr/grdatfiles.c').read_text()
    dat_extract=('grDatFiles_801C6038','grDatFiles_801C6288','grDatFiles_801C62B4','grDatFiles_GetArchive','grDatFiles_801C6330')
    with scene_course.open('a') as file:
        file.write('#include <melee/lb/lbarchive.h>\n#include <sysdolphin/baselib/archive.h>\n#include <sysdolphin/baselib/particle.h>\n'
                   'static UnkArchiveStruct grDatFiles_8049EE10[4];\n'
                   'static UnkArchiveStruct* grDatFiles_801C62B4(void);\n'
                   'static void grDatFiles_801C6228(UnkStageDat* p){if(p->unk28 || p->unk2C)native_fail("unsupported retained map material graph");}\n')
        for name in dat_extract:
            body,line=definition(dat_text,name)
            if name=='grDatFiles_801C6038':
                start=body.index('    } else {\n        temp_r3->unk4')
                body=body[:start]+'    } else { native_fail("unsupported missing stage archive"); }\n}'
            if name in ('grDatFiles_GetArchive','grDatFiles_801C6330'):
                body=body.replace(name+'(', 'native_original_'+name+'(',1)
            file.write(f'#line {line} "src/melee/gr/grdatfiles.c"\n{body}\n')
    course_extract += [('src/melee/gr/grdatfiles.c',n) for n in dat_extract]
    item_host = str((HERE/'item_native.c').relative_to(ROOT))
    item_original = out/'scene_item.c'
    item_text = (ROOT/'src/melee/it/item.c').read_text()
    item_text = item_text.replace('static HSD_GObj* Item_8026862C(',
                                  'HSD_GObj* native_original_Item_8026862C(')
    item_text = item_text.replace('void Item_80268E5C(',
                                  'void native_original_Item_80268E5C(',1)
    item_text = item_text.replace('bool Item_80266F3C(void)',
        'HSD_GObj* Item_8026862C(SpawnItem*);\ns32 native_item_frequency(void);\n'
        'bool Item_80266F3C(void)',1)
    item_text = item_text.replace('gm_8016AE80()', 'native_item_frequency()')
    item_text=re.sub(r'#include "([^"]+)"',r'#include <melee/it/\1>',item_text)
    item_original.write_text('#line 1 "src/melee/it/item.c"\n'+item_text)
    item_spawn = out/'scene_item_spawn.c'
    item_spawn_text=(ROOT/'src/melee/it/itspawn.c').read_text()
    item_spawn_text=re.sub(r'#include "([^"]+)"',r'#include <melee/it/\1>',item_spawn_text)
    item_spawn.write_text('s32 native_item_frequency(void);\n' +
        '#line 1 "src/melee/it/itspawn.c"\n'+item_spawn_text.replace(
            'gm_8016AE80()', 'native_item_frequency()'))
    item_helper = out/'scene_item_helpers.c'
    item_helper.write_text(
        '#include <melee/it/item.h>\n#include <melee/it/it_26B1.h>\n'
        '#include <melee/it/it_3F14.h>\n#include <melee/it/inlines.h>\n'
        '#include <melee/it/it_279C.h>\n#include <melee/ft/ft_0892.h>\n'
        '#include <melee/ft/fighter.h>\n#include <melee/ft/ftlib.h>\n'
        '#include <melee/gm/types.h>\n#include <melee/gm/gm_unsplit.h>\n'
        '#include <melee/lb/lb_00B0.h>\n#include <melee/lb/lb_013B.h>\n'
        '#include <melee/lb/lblanguage.h>\n#include <melee/gm/gmmain_lib.h>\n'
        '#include <sysdolphin/baselib/random.h>\n'
        'extern UnkAllstarData gm_80473A18;\n'
        'static int db_ShowItemCollisionBubbles;\n'
        'static struct {u32 ShowItemPickupRange;} db_ItemAndPokemonMenu;\n')
    item_extract=[('src/melee/it/it_26B1.c',n) for n in
        ('it_8026B390','itGetTeamId','it_8026BDB4')]
    item_extract += [('src/melee/ft/ftlib.c','ftLib_IsFighter'),
        ('src/melee/gm/gm_17DB.c','fn_8017DF28'),
        ('src/melee/gm/gm_17DB.c','gm_8017E068'),
        ('src/melee/gm/gm_1879.c','gm_8018841C'),
        ('src/melee/lb/lblanguage.c','lbLang_IsSettingUS'),
        ('src/melee/it/itzako.c','it_8027B730'),
        ('src/melee/it/it_279C.c','it_8027B0C4'),
        ('src/melee/db/dbitem.c','db_ShowItemPickupRange'),
        ('src/melee/db/dbitem.c','db_80225D64')]
    item_extract += [('src/melee/gm/gmvs.c','gm_8016AE80')]
    with item_helper.open('a') as file:
        for source,name in item_extract:
            body,line=definition((ROOT/source).read_text(),name)
            if name=="gm_8016AE80":
                body=body.replace("bool gm_8016AE80(","s32 native_item_frequency(",1)
            file.write(f'#line {line} "{source}"\n{body}\n')
    item_collision_source='src/melee/it/itcoll.c'
    item_collision=(ROOT/item_collision_source).read_text()
    if item_collision.count('void it_8026F9AC(')!=1:
        raise ValueError('original item damage log declaration changed')
    item_collision=item_collision.replace('void it_8026F9AC(', 'void native_original_it_8026F9AC(',1)
    item_collision=re.sub(r'#include "([^"]+)"',r'#include <melee/it/\1>',item_collision)
    item_collision_host=out/'itcoll.c'
    item_collision_host.write_text(f'#line 1 "{item_collision_source}"\n'+item_collision)
    item_mato_source='src/melee/it/kinds/itmato.c'
    item_mato=(ROOT/item_mato_source).read_text()
    if item_mato.count('bool it_802D85F4(')!=1:
        raise ValueError('original target damage callback declaration changed')
    item_mato=item_mato.replace('bool it_802D85F4(', 'bool native_original_it_802D85F4(',1)
    item_mato=re.sub(r'#include "([^"]+)"',r'#include <melee/it/kinds/\1>',item_mato)
    item_mato_host=out/'itmato.c'
    item_mato_host.write_text(f'#line 1 "{item_mato_source}"\n'+item_mato)
    item_sources=[item_host,str(item_original),str(item_spawn),str(item_helper),str(item_collision_host),str(item_mato_host)] + [
        'src/melee/it/'+name+'.c' for name in
        ('it_2725','ithitbox','itmaplib','itanimlist','iteffect')]
    auxiliary_host=str((HERE/'startup_aux.c').relative_to(ROOT))
    auxiliary_helper=out/'scene_startup_aux.c'
    auxiliary_helper.write_text(
        '#include <melee/ty/toy.h>\n#include <melee/ty/tydisplay.h>\n#include <melee/ty/types.h>\n'
        '#include <melee/gm/gmmain_lib.h>\n#include <melee/gm/types.h>\n'
        '#include <melee/gm/gm_1A3F.h>\n#include <melee/gm/gmvs.h>\n'
        '#include <melee/pl/player.h>\n#include <melee/pl/types.h>\n'
        '#include <melee/lb/lbarchive.h>\n#include <melee/lb/lblanguage.h>\n'
        '#include <sysdolphin/baselib/archive.h>\n#include <sysdolphin/baselib/random.h>\n'
        'extern u16 Toy_804A284C[302];\nextern HSD_Archive* _Toy_sbss_804D6ED0;\n'
        'extern TrophyData* _Toy_sbss_804D6EC4,*_Toy_sbss_804D6EC0;\n'
        'extern void* _Toy_sbss_804D6EBC,*_Toy_sbss_804D6EB8;\nextern s16* _Toy_sbss_804D6EB4;\n'
        'extern TyDspEntry* Toy_sbss_804D6EB0,*Toy_sbss_804D6EAC;\n'
        'static char* getDataiDatFilename(void);\nstatic void loadTrophyMetadata(void);\n'
        'extern char str_PdPmdat_start_of_data[],str_plLoadCommonData[];\n')
    auxiliary_extract=[('src/melee/ty/toy.c',name) for name in
        ('getDataiDatFilename','loadTrophyMetadata','Toy_80304B0C','Toy_80305058','Toy_803060BC','Toy_803124BC')]
    auxiliary_extract += [('src/melee/ty/tydisplay.c',name) for name in ('tyDisplay_8031C2CC','tyDisplay_8031C2EC')]
    auxiliary_extract += [('src/melee/lb/lblanguage.c',name) for name in
        ('lbLang_IsSettingJP','lbLang_IsSavedLanguageJP','lbLang_IsSavedLanguageUS')]
    auxiliary_extract += [('src/melee/gm/gmmain_lib.c',name) for name in
        ('gmMainLib_GetCardData','gmMainLib_GetGamePrefs','gmMainLib_GetTrophyFlags','gmMainLib_GetTrophyCategoryFlags')]
    auxiliary_extract += [('src/melee/pl/player.c','Player_80036DD8')]
    auxiliary_extract += [('src/melee/lb/lb_0195.c','lb_80019880')]
    with auxiliary_helper.open('a') as file:
        clock_text=(ROOT/'src/melee/lb/lb_0195.c').read_text()
        clock_types=clock_text[clock_text.index('struct UnkArrElem {'):clock_text.index('void lb_8001955C(')]
        file.write('#include <dolphin/os.h>\n'+clock_types+'\n')
        for source,name in auxiliary_extract:
            body,line=definition((ROOT/source).read_text(),name)
            file.write(f'#line {line} "{source}"\n{body}\n')
        file.write('void native_startup_tick_period(float speed){if(!isfinite(speed) || speed!=1.f)native_fail("unsupported startup tick speed");lb_80019880((u64)(1.f/60.f/speed*40500000.f));}\n'
                   'u64 native_startup_tick_period_value(void){return lb_804329F0.x38;}\n')
        file.write('s32 tyDisplay_8031C454(s32 id){Toy_803124BC();if(id==-1)return -1;native_fail("unsupported nonempty trophy display graph");}\n')
    item_sources += [auxiliary_host,str(auxiliary_helper),'src/melee/gr/grdynamicattr.c']
    scene_ftdata.write_text(
        '#include <string.h>\n'
        '#include <melee/ft/ftdata.h>\n'
        '#include <melee/ft/types.h>\n'
        '#include <melee/ft/fighter.h>\n'
        '#include <melee/pl/player.h>\n'
        '#include <melee/lb/lbarchive.h>\n'
        '#include <melee/lb/lbfile.h>\n'
        '#include <sysdolphin/baselib/debug.h>\n'
        '_Static_assert(Ft_Kind_Max == 33, "fighter table count changed");\n'
        + ''.join(f'UnkCostumeStruct {name}[{costume_counts[name]}];\n'
                  for name in costume_names)
        + ''.join(f'_Static_assert(ARRAY_SIZE({name}) == '
                  f'{costume_counts[name]}, "costume count changed");\n'
                  for name in costume_names)
        + 'struct UnkCostumeList CostumeListsForeachCharacter[Ft_Kind_Max] = {\n'
        + ''.join(f'  {{ {name}, {costume_counts[name]} }},\n'
                  for name in costume_names)
        + '};\n'
        + 'ftData* gFtDataList[Ft_Kind_Max];\n'
        + 'typedef struct { u32 pad_x0; u8 pad_x4[2]; '
          'u16 x6_b0:1; u16 x6_b1_b2:2; } NativeFtInitState;\n'
        + '_Static_assert(sizeof(NativeFtInitState) == 8, '
          '"fighter init state layout changed");\n'
        + 'NativeFtInitState ft_8045993C[6];\n'
        + 'int ft_8045996C[Ft_Kind_Max];\n'
        + 'extern StaticPlayer player_slots[Gm_Player_NumMax];\n'
        + 'struct StringPair { char* a; char* b; };\n'
        + 'static char pichu_dat_filename[] = "PlPc.dat";\n'
        + 'static char pichu_data_name[] = "ftDataPichu";\n'
        + 'struct StringPair ftData_803C1F40[Ft_Kind_Max] = {\n'
        + '  [Ft_Kind_Pichu] = { pichu_dat_filename, pichu_data_name },\n'
        + '};\n')
    with scene_ftdata.open('a') as file:
        for name in ('ftData_Table_Unk0', 'ftData_UnkIntPairs'):
            start = ftdata_text.index(f'{name}[Ft_Kind_Max] = {{')
            start = ftdata_text.rfind('ftData_UnkCountStruct ', 0, start)
            end = ftdata_text.index('};', start) + 2
            file.write(ftdata_text[start:end] + '\n')
        file.write('void ft_800852B0(void) {\n'
                   '  for (int i = 0; i < Ft_Kind_Max; ++i) {\n'
                   '    struct UnkCostumeList* entry = '
                   '&CostumeListsForeachCharacter[i];\n'
                   '    if (!entry->costume_list || !entry->numCostumes) '
                   'native_fail("invalid original costume storage");\n'
                   '    gFtDataList[i] = NULL;\n'
                   '    for (int j = 0; j < entry->numCostumes; ++j) {\n'
                   '      entry->costume_list[j].joint = NULL;\n'
                   '      entry->costume_list[j].pad_x8 = 0;\n'
                   '    }\n'
                   '    ftData_Table_Unk0[i].data = NULL;\n'
                   '    ftData_UnkIntPairs[i].data = NULL;\n'
                   '  }\n'
                   '  for (int i = 0; i < 6; ++i) {\n'
                   '    ft_8045993C[i].pad_x0 = 0;\n'
                   '    ft_8045993C[i].x6_b0 = 0;\n'
                   '    ft_8045993C[i].x6_b1_b2 = 0;\n'
                   '  }\n'
                   '  for (int i = 0; i < Ft_Kind_Max; ++i) {\n'
                   '    if (gFtDataList[i] || ftData_Table_Unk0[i].data || '
                   'ftData_UnkIntPairs[i].data) '
                   'native_fail("fighter table reset failed");\n'
                   '    for (int j = 0; j < '
                   'CostumeListsForeachCharacter[i].numCostumes; ++j) {\n'
                   '      UnkCostumeStruct* c = '
                   '&CostumeListsForeachCharacter[i].costume_list[j];\n'
                   '      if (c->joint || c->pad_x8) '
                   'native_fail("costume table reset failed");\n'
                   '    }\n'
                   '  }\n'
                   '  if (CostumeListsForeachCharacter[Ft_Kind_Pichu].'
                   'numCostumes != 4) native_fail("Pichu costume count changed");\n'
                   '}\n')
        file.write('void native_ftdata_reset_selftest(void) {\n'
                   '  for (int i = 0; i < Ft_Kind_Max; ++i) {\n'
                   '    gFtDataList[i] = (ftData*) &gFtDataList[i];\n'
                   '    ftData_Table_Unk0[i].data = &gFtDataList[i];\n'
                   '    ftData_UnkIntPairs[i].data = &gFtDataList[i];\n'
                   '    for (int j = 0; j < '
                   'CostumeListsForeachCharacter[i].numCostumes; ++j) {\n'
                   '      UnkCostumeStruct* c = '
                   '&CostumeListsForeachCharacter[i].costume_list[j];\n'
                   '      c->joint = (HSD_JObj*) &gFtDataList[i];\n'
                   '      c->pad_x8 = 0xA5A5A5A5u;\n'
                   '    }\n'
                   '  }\n'
                   '  for (int i = 0; i < 6; ++i) {\n'
                   '    ft_8045993C[i].pad_x0 = 0xA5A5A5A5u;\n'
                   '    ft_8045993C[i].x6_b0 = 1;\n'
                   '    ft_8045993C[i].x6_b1_b2 = 3;\n'
                   '  }\n'
                   '  ft_800852B0();\n'
                   '  for (int i = 0; i < 6; ++i) {\n'
                   '    if (ft_8045993C[i].pad_x0 || '
                   'ft_8045993C[i].x6_b0 || ft_8045993C[i].x6_b1_b2) '
                   'native_fail("fighter init record reset failed");\n'
                   '  }\n'
                   '}\n')
        init_body, init_line = definition(ftdata_text, 'ft_8008549C')
        file.write(f'#line {init_line} "{ftdata_source}"\n{init_body}\n')
        load_body, load_line = definition(ftdata_text, 'ftData_8008572C')
        file.write(f'#line {load_line} "{ftdata_source}"\n{load_body}\n')
        costume_defs = re.findall(
            r'^char ftPc_Init_803D[0-9A-Fa-f]+\[\] = "[^"]+";$',
            pichu_source, flags=re.M)
        if len(costume_defs) != 12:
            raise ValueError('Pichu costume archive names changed in source')
        file.write('\n'.join(costume_defs) + '\n')
        costume_start = pichu_source.index(
            'Fighter_CostumeStrings ftPc_Init_CostumeStrings[] = {')
        costume_end = pichu_source.index('};', costume_start) + 2
        file.write(pichu_source[costume_start:costume_end] + '\n')
        costume_table = ftdata_text[ftdata_text.index(
            'Fighter_CostumeStrings* ftData_803C2360[Ft_Kind_Max] = {'):]
        costume_table = costume_table[:costume_table.index('};')]
        costume_rows = re.findall(r'\b(ft[A-Za-z0-9]+_Init_CostumeStrings|NULL)\s*,',
                                  costume_table)
        if (len(costume_rows) != 33 or
                costume_rows[23] != 'ftPc_Init_CostumeStrings'):
            raise ValueError('Pichu costume mapping changed in source')
        file.write('Fighter_CostumeStrings* ftData_803C2360[Ft_Kind_Max] = {\n'
                   '  [Ft_Kind_Pichu] = ftPc_Init_CostumeStrings,\n'
                   '};\n')
        costume_body, costume_line = definition(ftdata_text,
                                                'ftData_80085820')
        file.write(f'#line {costume_line} "{ftdata_source}"\n'
                   f'{costume_body}\n')
        anim_table_start = ftdata_text.index(
            'char* ftData_803C23E4[Ft_Kind_Max] = {')
        anim_table = ftdata_text[anim_table_start:
                                 ftdata_text.index('};', anim_table_start)]
        anim_names = re.findall(
            r'\b(ft[A-Za-z0-9]+_Init_AnimDatFilename|NULL)\s*,',
            anim_table)
        if len(anim_names) != 33 or anim_names[23] != 'ftPc_Init_AnimDatFilename':
            raise ValueError('Pichu motion archive mapping changed in source')
        anim_name = re.search(
            r'^char ftPc_Init_AnimDatFilename\[\] = "PlPcAJ\.dat";$',
            pichu_source, flags=re.M)
        if not anim_name:
            raise ValueError('Pichu motion archive filename changed in source')
        file.write(anim_name.group() + '\n'
                   'char* ftData_803C23E4[Ft_Kind_Max] = {\n'
                   '  [Ft_Kind_Pichu] = ftPc_Init_AnimDatFilename,\n'
                   '};\n')
        for name in ('ftData_80085A14', 'ftData_80085B10'):
            motion_body, motion_line = definition(ftdata_text, name)
            file.write(f'#line {motion_line} "{ftdata_source}"\n'
                       f'{motion_body}\n')
        attrs_source = 'src/melee/ft/ftchangeparam.c'
        attrs_body, attrs_line = definition((ROOT / attrs_source).read_text(),
                                            'ftCo_800D0FA0')
        attrs_body = attrs_body.replace('void ftCo_800D0FA0(',
                                        'static void native_original_ftCo_800D0FA0(', 1)
        file.write(f'#line {attrs_line} "{attrs_source}"\n{attrs_body}\n')
        file.write('void ftCo_800D0FA0(Fighter_GObj* gobj) {\n'
                   '  Fighter* fp = GET_FIGHTER(gobj);\n'
                   '  native_original_ftCo_800D0FA0(gobj);\n'
                   '  StaticPlayer* player = &player_slots[0];\n'
                   '  if (fp->player_idx != 0 || '
                   'fp->x34_scale.x != player->model_scale ||\n'
                   '      fp->pad_port != player->pad_port || '
                   'fp->sub_color != player->sub_color ||\n'
                   '      fp->team != player->team)\n'
                   '    native_fail("Pichu fighter getters disagree '
                   'with original player state");\n'
                   '  if (fp->kind != Ft_Kind_Pichu || '
                   'fp->ft_data != gFtDataList[Ft_Kind_Pichu] ||\n'
                   '      memcmp(&fp->co_attrs, fp->ft_data->x0, '
                   'sizeof(fp->co_attrs)) ||\n'
                   '      memcmp(&fp->x294_itPickup, fp->ft_data->x40, '
                   'sizeof(fp->x294_itPickup)) ||\n'
                   '      memcmp(&fp->x2C4, fp->ft_data->x50, '
                   'sizeof(fp->x2C4)))\n'
                   '    native_fail("Pichu fighter attribute copy disagrees '
                   'with PlPc");\n'
                   '}\n')
        effect_start = ftdata_text.index(
            'u8 ftData_UnkBytePerCharacter[Ft_Kind_Max] = {')
        effect_end = ftdata_text.index('};', effect_start) + 2
        file.write(ftdata_text[effect_start:effect_end] + '\n')
    scene_motion_tables.write_text('#include <melee/ft/ftdata.h>\n')
    with scene_motion_tables.open('a') as file:
        for source, declaration, include_base in [
            ('src/melee/ft/ftmotionstates.c',
             'MotionState ftData_MotionStateList[ftCo_MS_Count] = {',
             'melee/ft'),
            ('src/melee/ft/kinds/ftPichu/ftpichu.c',
             'MotionState ftPc_Init_MotionStateTable[ftPk_MS_SelfCount] = {',
             'melee/ft/kinds/ftPichu')]:
            source_text = (ROOT / source).read_text()
            start = source_text.index(declaration)
            end = source_text.index('\n};', start) + 3
            prefix = ''.join(line for line in source_text[:start].splitlines(True)
                             if line.lstrip().startswith('#include'))
            prefix = re.sub(r'^#include "([^"]+)"',
                            lambda match: '#include <' + include_base + '/' +
                            match.group(1) + '>', prefix, flags=re.M)
            file.write(prefix + f'#line {source_text[:start].count(chr(10)) + 1} '
                       f'"{source}"\n' + source_text[start:end] + '\n')
        character_table = ftdata_text[ftdata_text.index(
            'MotionState* ftData_CharacterStateTables[Ft_Kind_Max] = {'):]
        character_table = character_table[:character_table.index('};')]
        character_rows = re.findall(r'\b(ft[A-Za-z0-9]+_Init_MotionStateTable|NULL)\s*,',
                                    character_table)
        if (len(character_rows) != 33 or
                character_rows[23] != 'ftPc_Init_MotionStateTable'):
            raise ValueError('Pichu action table mapping changed in source')
        file.write('MotionState* ftData_CharacterStateTables[Ft_Kind_Max] = {\n'
                   '  [Ft_Kind_Pichu] = ftPc_Init_MotionStateTable,\n'
                   '};\n')
    color_source = 'src/melee/ft/ftcolanim.c'
    hammer_source = 'src/melee/ft/kinds/ftCommon/ftCo_HammerWait.c'
    overlay_source = 'src/melee/lb/lb_013B.c'
    color_helper = out / 'transition_color.c'
    color_helper.write_text('#include <melee/ft/fighter.h>\n'
                            '#include <melee/ft/ftdata.h>\n'
                            '#include <melee/ft/ftcolanim.h>\n'
                            '#include <melee/ft/kinds/ftCommon/ftCo_HammerWait.h>\n'
                            '#include <melee/lb/types.h>\n'
                            'HSD_GObjEvent ftData_UnkMotionStates4[Ft_Kind_Max] = '
                            '{ [Ft_Kind_Pichu] = NULL };\n')
    with color_helper.open('a') as file:
        for source, name in [(overlay_source, 'lb_80014498'),
                             (hammer_source, 'ftCo_800C53E4')]:
            body, line = definition((ROOT / source).read_text(), name)
            file.write(f'#line {line} "{source}"\n{body}\n')
    color_runtime = out / 'transition_color_runtime.c'
    color_body, color_line = definition((ROOT / color_source).read_text(),
                                        'ftCo_800C0134')
    color_runtime.write_text('#include <melee/ft/fighter.h>\n'
                             '#include <melee/ft/ftdata.h>\n'
                             '#include <melee/ft/ftcolanim.h>\n'
                             '#include <melee/ft/kinds/ftCommon/ftCo_HammerWait.h>\n'
                             '#include <melee/lb/lbspdisplay.h>\n#include <melee/lb/lb_013B.h>\n'
                             '#include <melee/lb/types.h>\n'
                             f'#line {color_line} "{color_source}"\n{color_body}\n')
    audio_source = 'src/melee/ft/ft_0881.c'
    audio_helper = out / 'transition_audio.c'
    audio_helper.write_text('#include <melee/ft/fighter.h>\n'
                            '#include <melee/pl/plstale.h>\n'
                            '#include <melee/lb/lbaudio_ax.h>\n')
    with audio_helper.open('a') as file:
        for name in ('ft_80088770','ft_800887CC', 'ft_80088884', 'ft_800888E0',
                     'inlineB0', 'ft_800890D0'):
            body, line = definition((ROOT / audio_source).read_text(), name)
            file.write(f'#line {line} "{audio_source}"\n{body}\n')
    move_source = 'src/melee/ft/ft_0892.c'
    move_text = (ROOT / move_source).read_text()
    move_helper = out / 'transition_move.c'
    local_type = re.search(r'typedef struct \{[\s\S]*?\} UnkStruct89768;', move_text)
    if not local_type:
        raise ValueError('missing original move bookkeeping type')
    move_helper.write_text('#include <melee/ft/fighter.h>\n'
                           '#include <melee/ft/ft_0892.h>\n'
                           '#include <melee/pl/plattack.h>\n'
                           '#include <melee/it/it_26B1.h>\n'
                           + local_type.group(0) + '\n')
    with move_helper.open('a') as file:
        for name in ('ft_80089768', 'ft_800895E0'):
            body, line = definition(move_text, name)
            file.write(f'#line {line} "{move_source}"\n{body}\n')
    frame_source = 'src/melee/lb/lb_00B0.c'
    frame_helper = out / 'wait_frame.c'
    frame_helper.write_text('#include <sysdolphin/baselib/jobj.h>\n'
                            '#include <sysdolphin/baselib/aobj.h>\n'
                            '#include <sysdolphin/baselib/quatlib.h>\n')
    with frame_helper.open('a') as file:
        for name in ('lb_8000B074', 'lb_8000B4FC', 'lb_8000B5DC',
                     'lb_8000B6A4', 'lb_8000B760', 'lbFindJObjWithAObj',
                     'lbGetJObjFramerate', 'lbGetJObjCurrFrame',
                     'lbGetJObjEndFrame', 'lb_8000C490', 'lbCopyJObjSRT',
                     'lb_8000B1CC'):
            body, line = definition((ROOT / frame_source).read_text(), name)
            file.write(f'#line {line} "{frame_source}"\n{body}\n')
    vector_source = 'src/melee/lb/lbvector.c'
    vector_helper = out / 'wait_vector.c'
    vector_helper.write_text('#include <dolphin/mtx.h>\n')
    with vector_helper.open('a') as file:
        for name in ('lbVector_Add', 'lbVector_Diff'):
            body, line = definition((ROOT / vector_source).read_text(), name)
            file.write(f'#line {line} "{vector_source}"\n{body}\n')
    camera_source = 'src/melee/cm/camera.c'
    camera_body, camera_line = definition((ROOT / camera_source).read_text(),
                                          'Camera_80031144')
    camera_helper = out / 'transition_camera.c'
    camera_helper.write_text('#include <melee/cm/types.h>\n'
                             '/* Original camera startup assigns x2BC = 1.0f. */\n'
                             'static Camera game_camera = { .x2BC = 1.0f };\n'
                             f'#line {camera_line} "{camera_source}"\n{camera_body}\n')
    magnify_source = 'src/melee/if/ifmagnify.c'
    magnify_body, magnify_line = definition((ROOT / magnify_source).read_text(),
                                            'ifMagnify_802FC998')
    magnify_helper = out / 'transition_magnify.c'
    magnify_helper.write_text('#include <melee/if/ifmagnify.h>\n'
                              'ifMagnify ifMagnify_804A1DE0;\n'
                              f'#line {magnify_line} "{magnify_source}"\n{magnify_body}\n')
    magnify_body, magnify_line = definition((ROOT / magnify_source).read_text(),
                                            'ifMagnify_802FB6E8')
    with magnify_helper.open('a') as file:
        file.write(f'#line {magnify_line} "{magnify_source}"\n{magnify_body}\n')
    callback_table_source = 'src/melee/ft/ftdata.c'
    callback_table_text = (ROOT / callback_table_source).read_text()
    callback_table = callback_table_text.split(
        'HSD_GObjEvent ftData_UnkMotionStates3[Ft_Kind_Max] = {', 1)[1].split('};', 1)[0]
    if callback_table.count('NULL') < 24 or callback_table.split(',')[23].strip() != 'NULL':
        raise ValueError('Pichu motion-state callback table changed')
    callback_table_helper = out / 'transition_callback_table.c'
    special_table = callback_table_text.split(
        'HSD_GObjEvent ftData_SpecialS[Ft_Kind_Max] = {', 1)[1].split('};', 1)[0]
    special_hi_table = callback_table_text.split(
        'HSD_GObjEvent ftData_SpecialHi[Ft_Kind_Max] = {', 1)[1].split('};', 1)[0]
    special_n_table = callback_table_text.split(
        'HSD_GObjEvent ftData_SpecialN[Ft_Kind_Max] = {', 1)[1].split('};', 1)[0]
    special_lw_table = callback_table_text.split(
        'HSD_GObjEvent ftData_SpecialLw[Ft_Kind_Max] = {', 1)[1].split('};', 1)[0]
    if special_table.split(',')[23].strip() != 'ftPk_SpecialS_Enter':
        raise ValueError('Pichu SpecialS callback table changed')
    if special_hi_table.split(',')[23].strip() != 'ftPk_SpecialHi_Enter':
        raise ValueError('Pichu SpecialHi callback table changed')
    if special_n_table.split(',')[23].strip() != 'ftPk_SpecialN_Enter':
        raise ValueError('Pichu SpecialN callback table changed')
    if special_lw_table.split(',')[23].strip() != 'ftPk_SpecialLw_Enter':
        raise ValueError('Pichu SpecialLw callback table changed')
    callback_table_helper.write_text('#include <melee/ft/types.h>\n'
                                     '#include <sysdolphin/baselib/gobj.h>\n'
                                     '/* Source table has NULL at Pichu index 23. */\n'
                                     'HSD_GObjEvent ftData_UnkMotionStates3[Ft_Kind_Max];\n'
                                     'void ftPk_SpecialS_Enter(Fighter_GObj*);\n'
                                     'void ftPk_SpecialHi_Enter(Fighter_GObj*);\n'
                                     'void ftPk_SpecialN_Enter(Fighter_GObj*);\n'
                                     'void ftPk_SpecialLw_Enter(Fighter_GObj*);\n'
                                     'HSD_GObjEvent ftData_SpecialS[Ft_Kind_Max] = '
                                     '{ [Ft_Kind_Pichu] = ftPk_SpecialS_Enter };\n'
                                     'HSD_GObjEvent ftData_SpecialHi[Ft_Kind_Max] = '
                                     '{ [Ft_Kind_Pichu] = ftPk_SpecialHi_Enter };\n'
                                     'HSD_GObjEvent ftData_SpecialN[Ft_Kind_Max] = '
                                     '{ [Ft_Kind_Pichu] = ftPk_SpecialN_Enter };\n'
                                     'HSD_GObjEvent ftData_SpecialLw[Ft_Kind_Max] = '
                                     '{ [Ft_Kind_Pichu] = ftPk_SpecialLw_Enter };\n')
    callback_source = 'src/melee/ft/kinds/ftCommon/ftCo_Wait.c'
    callback_text = (ROOT / callback_source).read_text()
    callback_helper = out / 'wait_callback.c'
    callback_body, callback_line = definition(callback_text, 'ftCo_Wait_Anim')
    callback_helper.write_text('#include <melee/ft/fighter.h>\n'
                               '#include <melee/ft/ftwaitanim.h>\n'
                               '#include <melee/ft/kinds/ftCommon/ftCo_DownSpot.h>\n'
                               f'#line {callback_line} "{callback_source}"\n{callback_body}\n')
    callback_extra = out / 'wait_callback_extra.c'
    callback_extra.write_text(callback_text.split('void ftCo_Wait_Anim')[0])
    with callback_extra.open('a') as file:
        for name in ('ftCo_Wait_IASA', 'ftCo_Wait_Phys', 'ftCo_Wait_Coll'):
            body, line = definition(callback_text, name)
            file.write(f'#line {line} "{callback_source}"\n{body}\n')
    capture_source = 'src/melee/ft/kinds/ftCommon/ftCo_CapturePulled.c'
    capture_body, capture_line = definition((ROOT / capture_source).read_text(),
                                            'ftCo_800DB500')
    capture_helper = out / 'transition_capture.c'
    capture_helper.write_text('#include <melee/ft/fighter.h>\n'
                              '#include <melee/ft/ftanim.h>\n'
                              '#include <melee/ft/ftparts.h>\n'
                              '#include <melee/ft/kinds/ftCommon/ftpickupitem.h>\n'
                              '#include <melee/ft/kinds/ftCommon/ftCo_Attack100.h>\n'
                              '#include <sysdolphin/baselib/jobj.h>\n'
                              f'#line {capture_line} "{capture_source}"\n{capture_body}\n')
    attack_source = 'src/melee/ft/kinds/ftCommon/ftCo_Attack100.c'
    attack_text = (ROOT / attack_source).read_text()
    attack_helper = out / 'transition_attack.c'
    attack_helper.write_text('#include <melee/ft/fighter.h>\n'
                             '#include <melee/ft/ftdata.h>\n'
                             '#include <melee/ft/kinds/ftCommon/ftpickupitem.h>\n'
                             '#include <melee/ft/kinds/ftCommon/ftCo_Attack100.h>\n')
    with attack_helper.open('a') as file:
        for name in ('ftCo_800D6824', 'ftCo_800D68C0',
                     'ftCo_800D688C', 'ftCo_800D6928',
                     'ftCo_Attack100_CheckInput', 'ftCo_800D71D8'):
            body, line = definition(attack_text, name)
            file.write(f'#line {line} "{attack_source}"\n{body}\n')
    special_source = 'src/melee/ft/kinds/ftCommon/ftCo_SpecialS.c'
    special_text = (ROOT / special_source).read_text()
    special_helper = out / 'transition_special.c'
    special_helper.write_text('#include <melee/ft/fighter.h>\n'
                              '#include <melee/ft/kinds/ftCommon/ftCo_SpecialS.h>\n'
                              '#include <melee/ft/ft_081B.h>\n'
                              '#include <melee/ft/ftcommon.h>\n'
                              '#include <melee/ft/ftdata.h>\n'
                              'static void doEnter(Fighter_GObj*);\n')
    with special_helper.open('a') as file:
        for name in ('ftCo_SpecialS_HasInput', 'doEnter',
                     'ftCo_SpecialS_CheckInput'):
            body, line = definition(special_text, name)
            file.write(f'#line {line} "{special_source}"\n{body}\n')
    specialn_source = 'src/melee/ft/kinds/ftCommon/ftCo_0D67.c'
    specialn_body, specialn_line = definition((ROOT / specialn_source).read_text(),
                                              'ftCo_800D67C4')
    specialn_helper = out / 'transition_specialn.c'
    specialn_helper.write_text('#include <melee/ft/fighter.h>\n'
                                f'#line {specialn_line} "{specialn_source}"\n{specialn_body}\n')
    catch_source = 'src/melee/ft/kinds/ftCommon/ftCo_Catch.c'
    catch_text = (ROOT / catch_source).read_text()
    catch_helper = out / 'transition_catch.c'
    catch_helper.write_text(catch_text.split('bool ftCo_Catch_CheckInput')[0] +
                            'bool fn_800D952C(Fighter_GObj*);\n'
                            'void ftCo_80095A30(HSD_GObj*);\n')
    with catch_helper.open('a') as file:
        for name in ('fn_800D8E94', 'ftCo_Catch_CheckInput', 'ftCo_800D8A38'):
            body, line = definition(catch_text, name)
            file.write(f'#line {line} "{catch_source}"\n{body}\n')
        source = 'src/melee/ft/kinds/ftCommon/ftCo_0D8E.c'
        body, line = definition((ROOT / source).read_text(), 'fn_800D952C')
        file.write(f'#line {line} "{source}"\n{body}\n')
        source = 'src/melee/ft/kinds/ftCommon/ftCo_ItemThrow.c'
        for name in ('ftCo_800951D0', 'ftCo_80095254'):
            body, line = definition((ROOT / source).read_text(), name)
            file.write(f'#line {line} "{source}"\n{body}\n')
    combo_source = 'src/melee/ft/ft_0763.c'
    combo_body, combo_line = definition((ROOT / combo_source).read_text(),
                                        'ftColl_800764DC')
    combo_helper = out / 'transition_combo.c'
    combo_helper.write_text('#include <melee/ft/fighter.h>\n'
                            f'#line {combo_line} "{combo_source}"\n{combo_body}\n')
    bookkeeping_source = 'src/melee/pl/pl_040D.c'
    bookkeeping_text = (ROOT / bookkeeping_source).read_text()
    bookkeeping_helper = out / 'transition_bookkeeping.c'
    bookkeeping_helper.write_text('#include <melee/pl/player.h>\n'
                                  '#include <melee/pl/pl_040D.h>\n'
                                  '#include <melee/pl/plbonus.h>\n'
                                  '#include <melee/pl/plbonusinline.h>\n'
                                  '#include <melee/pl/types.h>\n')
    with bookkeeping_helper.open('a') as file:
        for name in ('fn_8004138C', 'pl_800411C4'):
            body, line = definition(bookkeeping_text, name)
            file.write(f'#line {line} "{bookkeeping_source}"\n{body}\n')
    smash_source = 'src/melee/ft/ft_0DF0.c'
    smash_text = (ROOT / smash_source).read_text()
    smash_helper = out / 'transition_smash.c'
    smash_helper.write_text('#include <melee/ft/fighter.h>\n'
                            '#include <melee/ft/ftanim.h>\n'
                            '#include <melee/ft/ft_0877.h>\n'
                              '#include <melee/ft/ft_0881.h>\n'
                              '#include <melee/ft/kinds/ftCommon/ftCo_09F7.h>\n'
                            '#include <melee/ft/ftcolanim.h>\n'
                            '#include <melee/ft/ftcommon.h>\n'
                            '#include <melee/ft/ft_0DF0.h>\n')
    with smash_helper.open('a') as file:
        for name in ('ftCo_800DEF38', 'ftCo_800DF0D0'):
            body, line = definition(smash_text, name)
            file.write(f'#line {line} "{smash_source}"\n{body}\n')
    smash_input_source = 'src/melee/ft/ft_0DF1.c'
    smash_input_text = (ROOT / smash_input_source).read_text()
    smash_input_helper = out / 'transition_smash_input.c'
    smash_input_helper.write_text('#include <melee/ft/fighter.h>\n'
                                  '#include <melee/ft/ft_0DF1.h>\n')
    with smash_input_helper.open('a') as file:
        for name in ('ftCo_800DF1C8', 'ftCo_800DF2D8', 'ftCo_800DF3A8'):
            body, line = definition(smash_input_text, name)
            file.write(f'#line {line} "{smash_input_source}"\n{body}\n')
    smash_s4_source = 'src/melee/ft/kinds/ftCommon/ftCo_AttackS4.c'
    smash_s4_text = (ROOT / smash_s4_source).read_text()
    smash_s4_helper = out / 'transition_smash_s4.c'
    smash_s4_helper.write_text(smash_s4_text.split('static bool checkLStick')[0])
    with smash_s4_helper.open('a') as file:
        for name in ('checkLStick', 'checkFacingDir', 'ftCo_AttackS4_CheckInput', 'ftCo_AttackS4_8008C114',
                     'checkItemThrow', 'decideFighter', 'doEnter'):
            body, line = definition(smash_s4_text, name)
            file.write(f'#line {line} "{smash_s4_source}"\n{body}\n')
    nudge_source = 'src/melee/ft/ftcommon.c'
    nudge_text = (ROOT / nudge_source).read_text()
    nudge_helper = out / 'transition_nudge.c'
    nudge_helper.write_text('#include <melee/ft/fighter.h>\n'
                            '#include <melee/ft/ftcommon.h>\n'
                            '#include <melee/ft/ft_081B.h>\n'
                            '#include <melee/ft/ftlib.h>\n'
                            '#include <melee/pl/player.h>\n'
                            '#include <melee/mp/mpcoll.h>\n'
                            '#include <melee/mp/mplib.h>\n'
                            '#include <sysdolphin/baselib/gobj.h>\n')
    with nudge_helper.open('a') as file:
        for name in ('ftCommon_8007F8B4', 'ftCommon_8007DD7C',
                     'ftCommon_8007E0E4', 'ftCommon_8008031C',
                     'ftCommon_CalcGroundAccel_Deaccel',
                     'ftCommon_SetSelfMovementFromGroundedMovement'):
            body, line = definition(nudge_text, name)
            file.write(f'#line {line} "{nudge_source}"\n{body}\n')
    ground_physics_source = 'src/melee/ft/ft_084E.c'
    ground_physics_body, ground_physics_line = definition(
        (ROOT / ground_physics_source).read_text(), 'ft_80084F3C')
    ground_physics_helper = out / 'transition_ground_physics.c'
    ground_physics_helper.write_text('#include <melee/ft/fighter.h>\n'
                                     '#include <melee/ft/ftcommon.h>\n'
                                     f'#line {ground_physics_line} "{ground_physics_source}"\n'
                                     f'{ground_physics_body}\n')
    ground_friction_source = 'src/melee/ft/ft_081B.c'
    ground_friction_body, ground_friction_line = definition(
        (ROOT / ground_friction_source).read_text(), 'ft_GetGroundFrictionMultiplier')
    ground_friction_helper = out / 'transition_ground_friction.c'
    ground_friction_helper.write_text('#include <melee/ft/fighter.h>\n'
                                      '#include <melee/mp/mpcoll.h>\n'
                                      f'#line {ground_friction_line} "{ground_friction_source}"\n'
                                      f'{ground_friction_body}\n')
    shield_source = 'src/melee/ft/ftcoll.c'
    shield_body, shield_line = definition((ROOT / shield_source).read_text(),
                                          'ftColl_8007AEE0')
    shield_helper = out / 'transition_shield.c'
    shield_helper.write_text('#include <melee/ft/fighter.h>\n'
                             f'#line {shield_line} "{shield_source}"\n{shield_body}\n')
    cpu_source = 'src/melee/ft/kinds/ftCommon/ftCo_0A01.c'
    cpu_body, cpu_line = definition((ROOT / cpu_source).read_text(),
                                    'ftCo_IsCpuControlled')
    cpu_helper = out / 'transition_cpu.c'
    cpu_helper.write_text('#include <melee/ft/fighter.h>\n'
                          '#include <melee/pl/player.h>\n'
                          f'#line {cpu_line} "{cpu_source}"\n{cpu_body}\n')
    debug_source = 'src/melee/db/dbinit.c'
    if 'DbLKind DbLevel = DbLKind_NoDebugRom;' not in (ROOT / debug_source).read_text():
        raise ValueError('debug level startup changed')
    debug_helper = out / 'transition_debug.c'
    debug_helper.write_text('#include <melee/db/db.h>\n'
                            'DbLKind DbLevel = DbLKind_NoDebugRom;\n')
    controller_source = 'src/sysdolphin/baselib/controller.c'
    if 'HSD_PadStatus HSD_PadGameStatus[4];' not in (ROOT / controller_source).read_text():
        raise ValueError('game pad storage changed')
    controller_helper = out / 'transition_controller.c'
    controller_helper.write_text('#include <sysdolphin/baselib/controller.h>\n'
                                 'HSD_PadStatus HSD_PadGameStatus[4];\n')
    mode_source = 'src/melee/gm/gm_1A3F.c'
    mode_text = (ROOT / mode_source).read_text()
    mode_types = mode_text[mode_text.index('struct routingInfo {'):]
    mode_types = mode_types[:mode_types.index('/* 1A3F48 */')]
    mode_body, mode_line = definition(mode_text, 'gm_GetCurrentGameMode')
    rules_source = 'src/melee/gm/gmvs.c'
    rules_text = (ROOT / rules_source).read_text()
    mode_helper = out / 'transition_mode.c'
    mode_helper.write_text('#include <melee/gm/gmvs.h>\n'
                           '#include <melee/gm/gmscene.h>\n'
                           '#include <melee/gm/types.h>\n'
                           + mode_types + '\n'
                           'static struct stateMachine state_machine = '
                           '{ .routing.curr_mode = GM_TARGET_TEST };\n'
                           f'#line {mode_line} "{mode_source}"\n{mode_body}\n'
                           'static VsSceneController controller;\n')
    with mode_helper.open('a') as file:
        body,line=definition(mode_text,'gm_Is1PMode')
        file.write(f'#line {line} "{mode_source}"\n{body}\n')
        for name in ('gm_IsCurrently1PMode','gm_IsCurrently1PMode_inline', 'gm_GetStartMeleeRules',
                     'gm_8016B238',
                     'gm_8016B0FC'):
            body, line = definition(rules_text, name)
            if name == 'gm_GetStartMeleeRules':
                body=body.replace('gm_GetStartMeleeRules(', 'native_component_GetRules(',1)
            file.write(f'#line {line} "{rules_source}"\n{body}\n')
        file.write('extern struct StartMeleeRules* native_scene_GetRules(void) __attribute__((weak));\n'
                   'struct StartMeleeRules* gm_GetStartMeleeRules(void){return native_scene_GetRules?native_scene_GetRules():native_component_GetRules();}\n')
        scene_source = 'src/melee/gm/gmscene.c'
        scene_body, scene_line = definition((ROOT / scene_source).read_text(),
                                            'gm_GetDbPauseFlag')
        file.write('static struct gm_80479D58_t gm_80479D58;\n'
                   f'#line {scene_line} "{scene_source}"\n{scene_body}\n')
        body,line=definition((ROOT/scene_source).read_text(),'gm_801A4B50')
        file.write(f'#line {line} "{scene_source}"\n{body}\n')
    stick_source = 'src/melee/lb/lb_00CE.c'
    stick_body, stick_line = definition((ROOT / stick_source).read_text(),
                                        'lb_8000D148')
    stick_helper = out / 'transition_stick.c'
    stick_helper.write_text('#include <math.h>\n'
                            '#include <melee/lb/lb_00CE.h>\n'
                            f'#line {stick_line} "{stick_source}"\n{stick_body}\n')
    jump_source = 'src/melee/ft/kinds/ftCommon/ftCo_Jump.c'
    jump_text = (ROOT / jump_source).read_text()
    jump_helper = out / 'transition_jump.c'
    jump_helper.write_text('#include <melee/ft/fighter.h>\n'
                           '#include <melee/ft/kinds/ftCommon/ftCo_Jump.h>\n'
                           '#include <melee/ft/kinds/ftCommon/ftCo_HammerWait.h>\n'
                           '#include <melee/ft/kinds/ftCommon/ftCo_HammerJump.h>\n'
                           '#include <melee/ft/kinds/ftCommon/ftCo_KneeBend.h>\n'
                           '#include <melee/it/it_26B1.h>\n')
    with jump_helper.open('a') as file:
        for name in ('ftCo_Jump_GetInput', 'ftCo_Jump_CheckInput', 'fn_800CAF78'):
            body, line = definition(jump_text, name)
            file.write(f'#line {line} "{jump_source}"\n{body}\n')
        hammer_source = 'src/melee/ft/kinds/ftCommon/ftCo_HammerWait.c'
        body, line = definition((ROOT / hammer_source).read_text(), 'ftCo_800C5240')
        file.write(f'#line {line} "{hammer_source}"\n{body}\n')
    bury_source = 'src/melee/ft/kinds/ftCommon/ftCo_Bury.c'
    bury_body, bury_line = definition((ROOT / bury_source).read_text(),
                                      'ftCo_800C0A98')
    bury_helper = out / 'transition_bury.c'
    bury_helper.write_text('#include <melee/ft/fighter.h>\n'
                           '#include <melee/gr/forward.h>\n'
                           f'#line {bury_line} "{bury_source}"\n{bury_body}\n')
    collision_source = 'src/melee/mp/mpcoll.c'
    collision_text = (ROOT / collision_source).read_text()
    collision_helper = out / 'stage_collision_init.c'
    collision_helper.write_text('#include <melee/mp/mpcoll.h>\n'
                                '#include <melee/mp/mplib.h>\n'
                                '#include <melee/gr/grdynamicattr.h>\n'
                                '#include <melee/ft/fighter.h>\n'
                                '#include <melee/ft/ftlib.h>\n'
                                '#include <melee/it/it_26B1.h>\n'
                                '#include <melee/db/db.h>\n'
                                '#include <melee/lb/lb_00B0.h>\n'
                                '#include <sysdolphin/baselib/debug.h>\n'
                                '#define CollisionFlagAir_CanGrabLedge 0x4\n'
                                '#define CollisionFlagAir_StayAirborne 0x1\n'
                                '#define CollisionFlagAir_PlatformPassCallback 0x2\n'
                                'struct mpColl_80458810_t { int right[9]; int left[9]; '
                                'Vec3 normal; u8 x54_pad[4]; };\n'
                                'static struct mpColl_80458810_t mpColl_80458810;\n'
                                'static int mpColl_804D6488, mpColl_804D648C;\n'
                                'static float mpColl_804D6490_max_x;\n'
                                'static int mpColl_804D6494_line_id;\n'
                                'static u32 mpColl_804D6498_flags;\n'
                                'int mpColl_804D64AC;\n'
                                'static bool (*mpColl_804D64A0)(Fighter_GObj*, int);\n'
                                'static Fighter_GObj* mpColl_804D64A4;\nstatic Event mpColl_804D64A8;\n'
                                'static bool mpColl_IsEcbTiny;\n'
                                '/* Material lookup lives with shared mplib runtime arrays. */\n')
    with collision_helper.open('a') as file:
        body, line = definition((ROOT / 'src/melee/lb/lb_00B0.c').read_text(),
                                'memzero')
        file.write(f'#line {line} "src/melee/lb/lb_00B0.c"\n{body}\n')
        for name in ('mpColl_80041C78','clamp_above', 'clamp_below', 'update_min_max',
                     'mpCollCheckBounding', 'Vec2_Interpolate',
                     'mpCollInterpolateECB', 'max_inline',
                     'mpColl_80041EE4', 'mpColl_SetECBSource_JObj',
                     'mpColl_SetECBSource_Fixed',
                     'mpColl_SetLedgeSnap', 'mpCollPrev',
                     'mpColl_80042384', 'mpColl_LoadECB_JObj', 'mpColl_80043670',
                     'mpColl_800436E4',
                     'mpColl_LoadECB_inline', 'inline2',
                     'mpCollSetFacingDir', 'mpColl_8004CA6C',
                     'mpColl_8004B4B0', 'mpColl_80043754',
                     'floorWallHug', 'mpCollFloorInline',
                     'mpColl_LeftWall_inline', 'mpColl_LeftWall_inline3',
                     'mpColl_LeftWall_inline2',
                     'mpColl_RightWall_inline', 'mpColl_RightWall_inline2',
                     'mpCollEnd_inline2', 'mpCollEnd_inline',
                     'mpColl_80043268', 'mpCollEnd',
                     'mpColl_8004ACE4', 'mpColl_80049778_LeftWall',
                     'mpColl_80048AB0_RightWall',
                     'mpColl_80044AD8_Ceiling', 'mpColl_800488F4',
                     'mpColl_8004A908_Floor', 'mpColl_LoadECB',
                     'mpColl_80045B74_LeftWall', 'mpColl_80044E10_RightWall',
                     'mpColl_80044628_Floor', 'mpCollCeilingInline',
                     'mpColl_80046904', 'inline0', 'mpColl_800471F8',
                     'mpColl_80046224_LeftWall', 'mpColl_800454A4_RightWall'):
            body, line = definition(collision_text, name)
            if name == 'mpColl_80046224_LeftWall':
                body=body.replace('{', '{\n    if(!native_integrated_route399)native_fail("unsupported linked projectile left-wall response mode");',1)
            if name == 'mpColl_800454A4_RightWall':
                body=body.replace('{', '{\n    if(!native_integrated_route447)native_fail("unsupported Thunder right-wall response mode");',1)
            if name == 'mpColl_800436E4':
                body=body.replace('{', '{\n    if(!native_integrated_route447||coll->ecb_source.kind!=ECBSource_Fixed)native_fail("unsupported Thunder fixed ECB rotation mode");',1)
            file.write(f'#line {line} "{collision_source}"\n{body}\n')
    wait_collision_source = 'src/melee/ft/ft_081B.c'
    wait_collision_text = (ROOT / wait_collision_source).read_text()
    wait_collision_helper = out / 'stage_wait_collision.c'
    wait_collision_helper.write_text('#include <melee/ft/fighter.h>\n'
                                     '#include <melee/ft/inlines.h>\n'
                                     '#include <melee/ft/ft_081B.h>\n'
                                     '#include <melee/mp/mpcoll.h>\n'
                                     '#include <melee/ft/kinds/ftCommon/ftCo_Fall.h>\n'
                                     '#include <melee/ft/kinds/ftCommon/ftCo_Ottotto.h>\n')
    with wait_collision_helper.open('a') as file:
        for name in ('ft_80081B38', 'ft_80084280_inline', 'ft_80084280',
                     'ft_80082A68'):
            body, line = definition(wait_collision_text, name)
            file.write(f'#line {line} "{wait_collision_source}"\n{body}\n')
        file.write('#include <melee/ft/ftcommon.h>\n'
                   '#include <sysdolphin/baselib/debug.h>\n')
        common_source = 'src/melee/ft/ftcommon.c'
        for name in ('ftCommon_8007D5D4', 'ftCommon_8007D6A4'):
            body, line = definition((ROOT / common_source).read_text(), name)
            file.write(f'#line {line} "{common_source}"\n{body}\n')
        ottotto_source = 'src/melee/ft/kinds/ftCommon/ftCo_Ottotto.c'
        ottotto_text = (ROOT / ottotto_source).read_text()
        for name in ('ftCo_8009A410', 'ftCo_8009A3C8'):
            body, line = definition(ottotto_text, name)
            file.write(f'#line {line} "{ottotto_source}"\n{body}\n')
    map_source = 'src/melee/mp/mplib.c'
    map_text = (ROOT / map_source).read_text()
    speed_helper = out / 'stage_ground_speed.c'
    speed_helper.write_text('#include <Runtime/platform.h>\n'
                            '#include <placeholder.h>\n'
                            '#include <melee/mp/mplib.h>\n'
                            '#include <melee/mp/mpisland.h>\n#include <melee/gr/ground.h>\n#include <melee/gr/grdynamicattr.h>\n'
                            '#include <sysdolphin/baselib/memory.h>\n#include <sysdolphin/baselib/gobj.h>\n#include <sysdolphin/baselib/gobjproc.h>\n'
                            'mpCollisionBox mpLib_80458868[2];\n'
                            'static const size_t groundCollVtx_count=2048,groundCollLine_count=1536,groundCollJoint_count=256;\n'
                            '#include <melee/db/db.h>\n'
                            '#include <sysdolphin/baselib/jobj.h>\n'
                            '#include <sysdolphin/baselib/debug.h>\n'
                            'CollVtx* groundCollVtx;\n'
                            'CollLine* groundCollLine;\n'
                            'CollJoint* groundCollJoint;\n'
                            'CollJoint* jointListStart;\n'
                            'CollJoint* jointListEnd;\n'
                            'MapCollData* mpLib_804D64B4;\n'
                            'static bool didCheckBounding;\n'
                            'static s32 mpLib_804D64CC;\n'
                            'extern int mpColl_804D64AC;\n'
                            '#define LINEID_CHECK(line, line_id) '
                            'do { if ((line_id) == -1 || '
                            '(line_id) >= mpLib_804D64B4->line_count) '
                            'native_fail("invalid course line ID"); } while (0)\n'
                            '')
    with speed_helper.open('a') as file:
        # These original static helpers are appended by the integrated tick
        # closure later in this TU. Declare them before the new wall walkers.
        for name in ('mpLineGetNextCheckInline','mpLineGetPrevCheckInline',
                     'mpLineGetPrevCheckInlineVtx','mpLineGetNextCheckInlineVtx',
                     'mpLineIterNonResult','mpLineGetKindInline'):
            body,_=definition(map_text,name)
            file.write(body[:body.index('{')].strip()+';\n')
        for name in ('mpPruneEmptyLines','mpLibLoad','mpLib_80058614_Floor','mpLib_800587FC','mpLib_80058820',
                     'mpLib_8004D164', 'mpGetGroundCollVtx',
                     'mpGetGroundCollLine', 'mpGetGroundCollJoint',
                     'mpLineGetNext', 'mpLineGetPrev',
                     'mpRemap2d', 'mpLineIntersection', 'mpLineIntersectionV',
                     'mpLineIntersectionH',
                     'mpLineGetCollLine', 'mpLib_8004ED5C',
                     'mpCheckCeiling', 'mpCheckFloor', 'mpCheckMultiple',
                     'mpCheckLeftWall', 'mpLib_800515A0_LeftWall',
                     'mpLib_8004E398_LeftWall',
                     'mpLineNextNonLeftWall', 'mpLinePrevNonLeftWall', 'mpLinePrevNonCeiling',
                     'mpLineGetV0Pos', 'mpLineGetV1Pos',
                     'mpLeftWallGetTop', 'mpLeftWallGetBottom',
                     'mpRightWallGetTop', 'mpRightWallGetBottom',
                     'mpLib_8004E684_RightWall', 'mpLinePrevNonRightWall',
                     'mpLineNextNonRightWall',
                     'mpLineNextNonCeiling',
                     'mpLib_8004E090_Ceiling', 'mpLineGetNormal',
                     'mpCheckRightWall', 'mpLib_800511A4_RightWall',
                     'mpGetSpeed', 'mpLib_80054ED8',
                     'mpLib_800552B0',
                     'mpJointHide', 'mpJointUnhide',
                     'mpJointUpdateDynamics', 'mpLib_80055E9C',
                     'mpLib_80057424', 'mpJointFromLine',
                     'mpCheckedBounding', 'mpBoundingCheck',
                     'mpBoundingCheck2', 'mpBoundingCheck3',
                     'mpUncheckBounding'):
            body, line = definition(map_text, name)
            if name in ('mpRightWallGetTop','mpRightWallGetBottom',
                        'mpLib_8004E684_RightWall','mpLinePrevNonRightWall',
                        'mpLineNextNonRightWall',
                        'mpLineNextNonCeiling'):
                body=body.replace('{', '{\n    if(!native_integrated_route447)native_fail("unsupported Thunder right-wall projection mode");',1)
            if name in ('mpLib_8004E398_LeftWall','mpLineNextNonLeftWall',
                        'mpLinePrevNonLeftWall',
                        'mpLinePrevNonCeiling','mpLineGetV0Pos','mpLineGetV1Pos',
                        'mpLeftWallGetTop','mpLeftWallGetBottom',
                        'mpLib_8004E090_Ceiling','mpLineGetNormal'):
                body=body.replace('{', '{\n    if(!native_integrated_route399)native_fail("unsupported linked projectile left-wall projection mode");',1)
            if name=='mpLibLoad':body=body.replace('coll_data = &mpLib_803BF760;', 'native_fail("unsupported missing runtime course collision");')
            file.write(f'#line {line} "{map_source}"\n{body}\n')
    island_source = 'src/melee/mp/mpisland.c'
    island_text = (ROOT / island_source).read_text()
    if island_text.count('HSD_MemAlloc(0x2C)') != 3:
        raise ValueError('island segment allocation layout changed')
    island_helper = out / 'stage_island.c'
    island_helper.write_text(f'#line 1 "{island_source}"\n' +
        island_text.replace('HSD_MemAlloc(0x2C)',
                            'HSD_MemAlloc(sizeof(mp_UnkStruct0))'))
    stage_source = 'src/melee/gr/stage.c'
    stage_text = (ROOT / stage_source).read_text()
    stage_helper = out / 'stage_bounds.c'
    stage_helper.write_text('#include <melee/gr/ground.h>\n'
                            '#include <melee/gr/stage.h>\n'
                            'StageInfo stage_info;\n')
    with stage_helper.open('a') as file:
        for name in ('Stage_GetBlastZoneRightOffset',
                     'Stage_GetBlastZoneLeftOffset',
                     'Stage_GetBlastZoneTopOffset',
                     'Stage_GetBlastZoneBottomOffset',
                     'Stage_CalcUnkCamY', 'Stage_CalcUnkCamYBounds'):
            body, line = definition(stage_text, name)
            file.write(f'#line {line} "{stage_source}"\n{body}\n')
    death_source = 'src/melee/ft/ft_0D31.c'
    death_body, death_line = definition((ROOT / death_source).read_text(),
                                        'ftCo_800D3158')
    death_helper = out / 'stage_death_bounds.c'
    death_helper.write_text('#include <melee/ft/fighter.h>\n'
                            '#include <melee/ft/ft_0D31.h>\n'
                            '#include <melee/gr/stage.h>\n'
                            '#include <melee/pl/player.h>\n'
                            '#include <melee/cm/camera.h>\n'
                            '#include <sysdolphin/baselib/random.h>\n'
                            f'#line {death_line} "{death_source}"\n'
                            f'{death_body}\n')
    wind_source = 'src/melee/ft/ftcoll.c'
    wind_body, wind_line = definition((ROOT / wind_source).read_text(),
                                      'ftColl_GetWindOffsetVec')
    wind_helper = out / 'stage_wind.c'
    wind_helper.write_text('#include <melee/ft/fighter.h>\n'
                           '#include <melee/ft/ftdevice.h>\n'
                           '#include <melee/ft/kinds/ftCommon/ftCo_Bury.h>\n'
                           'struct ftDeviceUnk3 ft_80459A68[1];\n'
                           'struct ftDeviceUnk4 ft_804D6578;\nstruct ftDeviceUnk3 ft_80459A8C[1];\n'
                           'struct ftDeviceUnk5 ftDevice_BuryThings[2];\nint ftDevice_BuryThingCount,ft_804D6570;\n'
                           f'#line {wind_line} "{wind_source}"\n{wind_body}\n')
    hurt_body, hurt_line = definition((ROOT / wind_source).read_text(),
                                      'ftColl_8007AF28')
    with wind_helper.open('a') as file:
        body,line=definition((ROOT/'src/melee/ft/ftdevice.c').read_text(),'ftCo_800C06C0')
        file.write(f'#line {line} "src/melee/ft/ftdevice.c"\n{body}\n')
        file.write(f'#line {hurt_line} "{wind_source}"\n{hurt_body}\n')
    collision_counter_source = 'src/melee/ft/ft_0763.c'
    counter_text = (ROOT / collision_counter_source).read_text()
    counter_helper = out / 'stage_collision_counter.c'
    counter_helper.write_text('#include <melee/ft/fighter.h>\n')
    with counter_helper.open('a') as file:
        for name in ('comboCount_Push', 'ftColl_80076528'):
            body, line = definition(counter_text, name)
            file.write(f'#line {line} "{collision_counter_source}"\n{body}\n')
    action_source = 'src/melee/ft/ftaction.c'
    command_source = 'src/melee/lb/lbcommand.c'
    command_helper = out / 'wait_command.c'
    command_helper.write_text('#include <melee/ft/fighter.h>\n'
                              '#include <melee/ft/ftaction.h>\n'
                              '#include <melee/ft/ftcommon.h>\n'
                              '#include <melee/ft/ft_081B.h>\n'
                              '#include <melee/ft/ft_0877.h>\n'
                              '#include <melee/ft/ft_0881.h>\n'
                              '#include <melee/ft/kinds/ftCommon/ftCo_09F7.h>\n'
                              '#include <melee/ft/ftdynamics.h>\n'
                              '#include <melee/ft/ftanim.h>\n'
                              '#include <melee/lb/lbcommand.h>\n'
                              '#include <melee/lb/inlines.h>\n'
                              '#include <melee/lb/types.h>\n'
                              '#define gmScriptEventCast(p_event, type) ((type*) (p_event))\n'
                              'static void native_unsupported_wait_command(CommandInfo* cmd) '
                              '{ native_fail("unsupported common Wait command opcode"); }\n'
                              'static void native_unsupported_fighter_command(Fighter_GObj* gobj, '
                              'CommandInfo* cmd) '
                              '{ native_fail("unsupported fighter Wait command opcode"); }\n'
                              'void ftAction_80071028(Fighter_GObj*, CommandInfo*);\n'
                              'void ftAction_800711DC(Fighter_GObj*, CommandInfo*);\n'
                              'void ftAction_800726F4(Fighter_GObj*, CommandInfo*);\n'
                              'void ftAction_80072CD8(Fighter_GObj*, CommandInfo*);\n'
                              'void ftAction_80072E4C(Fighter_GObj*, CommandInfo*);\n'
                              'void ftAction_80071820(Fighter_GObj*, CommandInfo*);\n'
                              'void ftAction_80072A5C(Fighter_GObj*, CommandInfo*);\n'
                              'void ftAction_80072BF4(Fighter_GObj*, CommandInfo*);\n'
                              '#include <melee/ft/ftcolanim.h>\n'
                              'static void native_rumble_command(Fighter_GObj* gobj, CommandInfo* cmd){(void)gobj;NEXT_CMD(cmd);/* Controller output only; preserve script cursor. */}\n'
                              'void (*lbCommand_803B9840[16])(CommandInfo*) = {\n'
                              ' [0] = Command_00, [1] = Command_01, [2] = Command_02,\n'
                              ' [3] = native_unsupported_wait_command,\n'
                              ' [4] = native_unsupported_wait_command,\n'
                              ' [5] = Command_05, [6] = Command_06,\n'
                              ' [7 ... 15] = native_unsupported_wait_command };\n'
                              'static FtCmd ftAction_803C06E8[49] = {\n'
                              ' [0 ... 48] = native_unsupported_fighter_command,\n'
                              ' [0] = ftAction_80071028, [7] = ftAction_80071B50, [9] = ftAction_80071820, [30] = ftAction_800726F4, [33] = native_rumble_command, [36] = ftAction_80072A5C, [41] = ftAction_80072BF4, [44] = ftAction_80072CD8, [45] = ftAction_80072E4C };\n')
    with command_helper.open('a') as file:
        for name in ('Command_00', 'Command_01', 'Command_02',
                     'Command_05', 'Command_06', 'Command_Execute'):
            body, line = definition((ROOT / command_source).read_text(), name)
            file.write(f'#line {line} "{command_source}"\n{body}\n')
        for name in ('ftAction_80071028','ftAction_800711DC','ftAction_80071B50','ftAction_80071820','ftAction_80072A5C','ftAction_80072BF4','ftAction_80072CD8','ftAction_80072E4C','ftAction_800726F4', 'ftAction_80073240'):
            body, line = definition((ROOT / action_source).read_text(), name)
            if name == 'ftAction_80072E4C':
                body=body.replace('((u16*) cmd->u)[1]', '((cmd->u->unk_fx_0.x2_b0_7 << 8) | cmd->u->unk_fx_0.x3_b0_7)')
                body=body.replace('        _cmd.u = (union CmdUnion*) cmd_words;', '        native_fail("unsupported alternate material SFX command");\n        _cmd.u = (union CmdUnion*) cmd_words;')
            file.write(f'#line {line} "{action_source}"\n{body}\n')
    host_include=out/'host-include/melee/ty'
    host_include.mkdir(parents=True,exist_ok=True)
    ty_types=(ROOT/'src/melee/ty/types.h').read_text()
    ty_types=re.sub(r'STATIC_ASSERT\(offsetof\(struct ToyED8Data, (gobj|gobj2|jobjs|x30|archive|x54)\) == 0x[0-9A-F]+\);',
                    '/* Excluded Toy display graph: GameCube pointer offset assertion. */',ty_types)
    ty_types=re.sub(r'#include "([^"]+)"',r'#include <melee/ty/\1>',ty_types)
    (host_include/'types.h').write_text('#line 1 "src/melee/ty/types.h"\n'+ty_types)
    pika_include=out/'host-include/melee/ft/kinds/ftPikachu'
    pika_include.mkdir(parents=True,exist_ok=True)
    pika_types=(ROOT/'src/melee/ft/kinds/ftPikachu/types.h').read_text()
    numeric_state='Item_GObj* x0;\n        bool x4;'
    if pika_types.count(numeric_state)!=1:raise ValueError('original Thunder motion-variable field changed')
    pika_types=pika_types.replace(numeric_state,'Item_GObj* x0;\n        s32 x4;')
    pika_types=re.sub(r'#include "([^\"]+)"',r'#include <melee/ft/kinds/ftPikachu/\1>',pika_types)
    (pika_include/'types.h').write_text('#line 1 "src/melee/ft/kinds/ftPikachu/types.h"\n'+pika_types)
    flags = ['-std=gnu11', '-DMELEE_NATIVE', '-include', str(HERE / 'host.h'),
             '-I'+str(out/'host-include'), '-Isrc', '-Isrc/melee/gm', '-Isrc/melee/mp',
             '-Isrc/melee/ft/kinds/ftCommon',
             '-Ilibs/dolphin/include', '-O1' if args.sanitize else '-O2', '-g',
             '-fno-fast-math', '-ffp-contract=off', '-fno-strict-aliasing',
             '-ffunction-sections', '-fdata-sections', '-Werror=implicit-function-declaration']
    if args.sanitize:
        flags += ['-fsanitize=address,undefined', '-fno-sanitize-recover=all',
                  '-fno-omit-frame-pointer', '-fno-pie', '-no-pie']
    rng_source='src/sysdolphin/baselib/random.c'
    rng_text=(ROOT/rng_source).read_text()
    if rng_text.count('*HSD_RandSeedPtr = *HSD_RandSeedPtr * 214013 + 2531011;')!=2:
        raise ValueError('original RNG state write changed')
    rng_text=rng_text.replace('#include "random.h"','#include <sysdolphin/baselib/random.h>')
    rng_text=rng_text.replace('return *HSD_RandSeedPtr >> 0x10;',
        'native_rng_draw_record(*HSD_RandSeedPtr,1);\n    return *HSD_RandSeedPtr >> 0x10;',1)
    rng_text=rng_text.replace('return (f32) (*HSD_RandSeedPtr >> 0x10) / (1 << 16);',
        'native_rng_draw_record(*HSD_RandSeedPtr,2);\n    return (f32) (*HSD_RandSeedPtr >> 0x10) / (1 << 16);',1)
    rng_host=out/'random.c'
    rng_host.write_text(f'#line 1 "{rng_source}"\n'+rng_text)
    tick_sources,tick_tracked=generate_tick(ROOT,out,scene_helper,mode_helper,scene_course,scene_stage)
    item_sources += tick_sources
    gobj_source='src/sysdolphin/baselib/gobj.c'
    gobj_text=(ROOT/gobj_source).read_text()
    gobj_text=re.sub(r'#include "([^"]+)"',r'#include <sysdolphin/baselib/\1>',gobj_text)
    gobj_text=gobj_text.replace('proc->on_invoke(proc->gobj);','native_proc_trace_before(proc->gobj, i);\n                proc->on_invoke(proc->gobj);\n                native_proc_trace_after();')
    gobj_host=out/'gobj.c'
    gobj_host.write_text(f'#line 1 "{gobj_source}"\n'+gobj_text)
    fighter_source='src/melee/ft/fighter.c'
    fighter_text=(ROOT/fighter_source).read_text()
    resolve_body,_=definition(fighter_text,'Fighter_procCollResolve')
    if resolve_body.count('bool bool1 = 0;')!=1:
        raise ValueError('original dealt-damage numeric accumulator changed')
    # Original MSL bool is int. DOL8006D5C4 preserves the full damage in r29,
    # and8006D6FC passes it to CalcHitlag. Host _Bool would normalize4 to1.
    # Widen only this numeric local; every condition and source call remains.
    fighter_text=fighter_text.replace(resolve_body,resolve_body.replace('bool bool1 = 0;','s32 bool1 = 0;'),1)
    fighter_text=re.sub(r'#include "([^"]+)"',r'#include <melee/ft/\1>',fighter_text)
    fighter_host=out/'fighter.c'
    fighter_host.write_text(f'#line 1 "{fighter_source}"\n'+fighter_text)
    sources = [str(fighter_host) if source==fighter_source else str(numeric_fobj) if source=='src/sysdolphin/baselib/fobj.c' else str(original_spline) if source=='src/sysdolphin/baselib/spline.c' else str(numeric_mtx) if source=='src/sysdolphin/baselib/mtx.c' else str(gobj_host) if source==gobj_source else str(rng_host) if source==rng_source else source for source in ENGINE + EXTRA + LOCAL] + item_sources + [str(numeric_trig),str(numeric_spline),str(generated), str(binding_helper),
                                        str(model_helper), str(scene_animation),
                                        str(player_helper),
                                        str(scene_helper), str(scene_ftdata),
                                        str(scene_motion_tables),
                                        str(scene_stage),
                                        str(scene_course), course_host, course_stage_source,
                                        scene_plco,
                                        str(color_helper), str(color_runtime),
                                        str(audio_helper), str(frame_helper),
                                        str(vector_helper),
                                        str(camera_helper),
                                        str(magnify_helper),
                                        str(callback_table_helper),
                                        str(move_helper),
                                        str(callback_helper), str(callback_extra),
                                        str(capture_helper),
                                        str(attack_helper),
                                        str(special_helper), str(specialn_helper),
                                        str(catch_helper),
                                        str(combo_helper),
                                        str(bookkeeping_helper),
                                        str(smash_helper),
                                        str(smash_input_helper), str(smash_s4_helper),
                                        str(nudge_helper),
                                        str(ground_physics_helper),
                                        str(ground_friction_helper), str(shield_helper),
                                        str(cpu_helper),
                                        str(debug_helper),
                                        str(controller_helper),
                                        str(mode_helper),
                                        str(stick_helper),
                                        str(jump_helper),
                                        str(bury_helper), str(collision_helper),
                                        str(wind_helper), str(counter_helper),
                                        str(speed_helper), str(stage_helper),
                                        str(death_helper), str(wait_collision_helper),
                                        str(command_helper), str(island_helper)]

    def compile_source(source):
        obj = out / (Path(source).stem + '.o')
        local_flags = (['-DftAnim_8006EBA4=native_wait_animation_handoff',
                        '-DftAnim_8006EBE8=native_wait_animation_request']
                       if source.endswith('/ftwaitanim.c') else [])
        return source, obj, run([cc, *flags, *local_flags, '-c', source, '-o', obj])

    with ThreadPoolExecutor(max_workers=4) as pool:
        compiled = list(pool.map(compile_source, sources))
    report = {'scope': 'bounded original Pichu scene, fighter, physics and target gameplay fixtures',
              'revision': run(['git', 'rev-parse', 'HEAD'])['stdout'].strip(),
              'compiler': run([cc, '--version'])['stdout'].splitlines()[0],
              'sanitized': args.sanitize,
              'compilation': {s: result for s, _, result in compiled}}
    tracked = ENGINE + EXTRA + LOCAL + sdk_sources + [source for source, _ in course_extract+item_extract+auxiliary_extract] + [item_host,auxiliary_host,'src/melee/ft/ftdevice.c','src/melee/gr/stage.c','src/melee/ty/tydisplay.c','src/melee/ty/toy.h','src/melee/ty/types.h','src/melee/ty/forward.h','src/melee/ty/tydisplay.h','src/melee/gr/stage.h','src/melee/gr/grdynamicattr.h','libs/dolphin/include/dolphin/os.h','src/melee/gm/forward.h','src/melee/lb/lb_0195.h','src/melee/pl/types.h','src/melee/pl/player.h',
        "src/melee/it/item.c","src/melee/it/itspawn.c","src/melee/it/it_3F2F.c",item_mato_source] + [
        path for path in item_sources if not Path(path).is_absolute()] + [course_host, course_stage_source,
        'src/melee/gr/granime.c','src/melee/gr/grmaterial.c',
        'src/melee/it/itzako.c','src/melee/it/item.c','src/melee/ft/ftlib.c',
        'src/melee/gr/inlines.h','src/melee/gr/types.h',
        'src/melee/gr/ground.h','src/melee/gr/grdatfiles.h','src/melee/gr/granime.h',
        'src/melee/gr/grmaterial.h','src/melee/gr/grdisplay.h','src/melee/gr/forward.h',
        'src/melee/it/item.h','src/melee/it/itzako.h','src/melee/it/types.h',
        'src/melee/it/forward.h','src/melee/it/inlines.h','src/melee/it/it_26B1.h',
        'src/melee/it/it_3F14.h','src/melee/it/it_3F2F.h','src/melee/it/it_279C.h',
        'src/melee/it/it_2725.h','src/melee/it/itspawn.h','src/melee/it/itcoll.h',
        'src/melee/it/ithitbox.h','src/melee/it/itmaplib.h','src/melee/it/itanimlist.h',
        'src/melee/it/iteffect.h','src/melee/it/itdraw.h',
        'src/melee/it/itCommonItems.h','src/melee/it/kinds/itmato.h',
        'src/melee/it/kinds/types.h','src/melee/lb/types.h','src/melee/lb/lblanguage.h',
        'src/melee/gm/gmmain_lib.h','src/melee/gm/types.h','src/melee/gm/gmvs.h',
        'src/melee/ft/ft_0892.h','src/melee/mp/types.h','src/melee/mp/mplib.h',
        'src/melee/mp/mpcoll.h','src/sysdolphin/baselib/jobj.h',
        'src/sysdolphin/baselib/aobj.h','src/sysdolphin/baselib/fobj.h',
        'src/sysdolphin/baselib/random.h','src/sysdolphin/baselib/id.h',
        'src/sysdolphin/baselib/gobjproc.h'] + [model_source, player_source,
                                                       scene_plco,
                                                       gmvs_source,
                                                       ftdata_source,
                                                       'src/melee/pl/plbonuslib.c',
                                                       'src/melee/pl/plstale.c',
                                                       'src/melee/pl/plattack.c',
                                                       'src/melee/pl/pltrick.c',
                                                       'src/melee/mp/mpcoll.c',
                                                       'src/melee/mp/mpisland.c',
                                                       wait_collision_source,
                                                       map_source,
                                                       stage_source, death_source,
                                                       'src/melee/ft/ftcoll.c',
                                                       collision_counter_source,
                                                       'src/melee/ft/ft_0DF0.c', color_source,
                                                       hammer_source, overlay_source, audio_source,
                                                       move_source,
                                                       frame_source, vector_source,
                                                       camera_source,
                                                       magnify_source,
                                                       callback_table_source,
                                                       callback_source, action_source,
                                                       capture_source,
                                                       attack_source,
                                                       special_source, specialn_source,
                                                       catch_source,
                                                       'src/melee/ft/kinds/ftCommon/ftCo_0D8E.c',
                                                       'src/melee/ft/kinds/ftCommon/ftCo_ItemThrow.c',
                                                       combo_source,
                                                       bookkeeping_source,
                                                       smash_source,
                                                       smash_input_source, smash_s4_source,
                                                       nudge_source,
                                                       ground_physics_source,
                                                       ground_friction_source, shield_source,
                                                       cpu_source,
                                                       debug_source,
                                                       controller_source,
                                                       mode_source, rules_source,
                                                       'src/melee/gm/gmscene.c',
                                                       stick_source,
                                                       jump_source,
                                                       bury_source,
                                                       'src/melee/ft/kinds/ftCommon/ftCo_HammerWait.c',
                                                       command_source] + [
        str(p.relative_to(ROOT)) for p in HERE.glob('*.h')] + [
        'src/Runtime/platform.h'] + [str((HERE / name).relative_to(ROOT)) for name in
        ('sdk_math.py', 'prepare_assets.py', 'prepare_skeleton.py',
         'prepare_fighter.py', 'prepare_wait.py', 'prepare_stage.py',
         'test_skeleton.py', 'test_fighter.py',
         'test_wait.py', 'test_transition.py', 'test_neutral.py',
         'test_scene.py', 'test_course.py', 'test_integrated.py',
         'build_skeleton.py', 'course_target.inc')]
    tracked += tick_tracked
    report['source_sha256'] = {p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in tracked}
    if all(r['returncode'] == 0 for _, _, r in compiled):
        command = [cc, *flags, '-Wl,--gc-sections']
        table_test_main = out / 'fighter_table_test_main.c'
        table_test_main.write_text(
            '#include <stdio.h>\n#include <stdlib.h>\n'
            'void native_ftdata_reset_selftest(void);\n'
            'void native_fail(const char* message) { '
            'fprintf(stderr, "native: %s\\n", message); exit(2); }\n'
            'int main(void) { native_ftdata_reset_selftest(); '
            'puts("fighter table reset ok"); return 0; }\n')
        table_test_obj = out / 'fighter_table_test_main.o'
        report['table_reset_test_compilation'] = run([
            cc, *flags, '-c', table_test_main, '-o', table_test_obj])
        if report['table_reset_test_compilation']['returncode'] == 0:
            ftdata_obj = next(obj for source, obj, _ in compiled
                              if source == str(scene_ftdata))
            report['table_reset_test_link'] = run([
                *command, table_test_obj, ftdata_obj,
                '-o', out / 'fighter-table-reset-test'])
        runtime = [obj for source, obj, _ in compiled
                   if source not in (parts_source, color_source,
                                     str(scene_animation),
                                     str(scene_ftdata), str(scene_motion_tables),
                                     str(scene_stage), str(scene_course), course_host, course_stage_source, scene_plco, *item_sources,
                                     str(command_helper), str(callback_extra),
                                     str(callback_table_helper))]
        transition_runtime = [obj for source, obj, _ in compiled
                              if source not in (parts_source, str(color_runtime),
                                                str(scene_animation),
                                                str(scene_ftdata), str(scene_motion_tables),
                                                str(scene_stage), str(scene_course), course_host, course_stage_source,
                                                scene_plco, *item_sources)]
        probe = [obj for source, obj, _ in compiled
                 if source not in (str(binding_helper), str(color_runtime),
                                   str(scene_animation),
                                   str(scene_ftdata), str(scene_motion_tables),
                                   str(scene_stage), str(scene_course), course_host, course_stage_source,
                                   scene_plco, *item_sources)]
        report['link'] = run([*command, *runtime, '-lm', '-o', out / 'skeleton'])
        report['fighter_link_probe'] = run([*command, *probe, '-lm', '-Wl,--undefined=Fighter_Create',
                                            '-o', out / 'fighter-link-probe'])
        report['fighter_unresolved_symbols'] = sorted(set(re.findall(
            r"undefined reference to [`‘]([^'’]+)['’]", report['fighter_link_probe']['stderr'])))
        report['wait_transition_link_probe'] = run([
            *command, *transition_runtime, '-lm',
            '-Wl,--undefined=Fighter_ChangeMotionState',
            '-Wl,--undefined=Fighter_procAnim',
            '-Wl,--undefined=Fighter_procInput',
            '-Wl,--undefined=Fighter_procUpdate',
            '-Wl,--undefined=Fighter_procMap',
            '-Wl,--undefined=ftCo_Wait_IASA',
            '-Wl,--undefined=ftCo_Wait_Phys',
            '-Wl,--undefined=ftCo_Wait_Coll',
            '-o', out / 'wait-transition-link-probe'])
        report['wait_transition_unresolved_symbols'] = sorted(set(re.findall(
            r"undefined reference to [`‘]([^'’]+)['’]",
            report['wait_transition_link_probe']['stderr'])))
        unresolved = sorted(set(report['wait_transition_unresolved_symbols']) |
                            {'ftCamera_UpdateCameraBox',
                             'ftPk_SpecialS_Enter', 'ftPk_SpecialHi_Enter',
                             'ftPk_SpecialN_Enter', 'ftPk_SpecialLw_Enter'})
        report['transition_trap_symbols'] = unresolved
        if unresolved and all(re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*', name)
                              for name in unresolved):
            traps = out / 'unsupported_transition.S'
            lines = ['.section .note.GNU-stack,"",@progbits']
            for index, name in enumerate(unresolved):
                if name == 'ftData_UnkCallbackPairs0':
                    lines += ['.bss', f'.globl {name}', '.align 8', f'{name}:', '.zero 4096']
                    continue
                lines += ['.section .rodata', f'.Lmessage{index}:',
                          f'.asciz "unsupported transition service: {name}"',
                          '.text', f'.globl {name}', f'.type {name},@function',
                          f'{name}:', f'lea .Lmessage{index}(%rip), %rdi',
                          'jmp native_fail@PLT']
            traps.write_text('\n'.join(lines) + '\n')
            probe_main = out / 'transition_main.o'
            trap_obj = out / 'unsupported_transition.o'
            report['transition_probe_compilation'] = [
                run([cc, *flags, '-DNATIVE_TRANSITION_PROBE', '-c',
                     str(HERE / 'skeleton.c'), '-o', probe_main]),
                run([cc, '-c', traps, '-o', trap_obj])]
            if all(result['returncode'] == 0 for result in report['transition_probe_compilation']):
                probe_runtime = [probe_main if source == str((HERE / 'skeleton.c').relative_to(ROOT))
                                 else obj for source, obj, _ in compiled
                                 if source not in (parts_source, str(color_runtime),
                                                   str(scene_animation),
                                                   str(scene_ftdata), str(scene_motion_tables),
                                                   str(scene_stage), str(scene_course), course_host, course_stage_source,
                                                   scene_plco, *item_sources)]
                report['transition_probe_link'] = run([
                    *command, '-Wl,--wrap=ftAnim_8006EBE8',
                    '-Wl,--wrap=ftAnim_800704F0', *probe_runtime,
                    trap_obj, '-lm',
                    '-o', out / 'wait-transition-probe'])
        scene_main = out / 'scene_main.o'
        report['scene_probe_compilation'] = run([
            cc, *flags, '-DNATIVE_SCENE_PROBE', '-c',
            str(HERE / 'skeleton.c'), '-o', scene_main])
        if report['scene_probe_compilation']['returncode'] == 0:
            scene_runtime = [scene_main if source == str((HERE / 'skeleton.c').relative_to(ROOT))
                             else obj for source, obj, _ in compiled
                             if source not in (parts_source, str(color_runtime))]
            report['scene_link_probe'] = run([
                *command, *scene_runtime, '-lm',
                '-o', out / 'scene-start-link-probe'])
            report['scene_unresolved_symbols'] = sorted(set(re.findall(
                r"undefined reference to [`‘]([^'’]+)['’]",
                report['scene_link_probe']['stderr'])))
            scene_data = {
                'CostumeListsForeachCharacter', 'HSD_GObj_JObjKind',
                'ftData_CharacterStateTables', 'ftData_MotionStateList',
                'ftData_OnAbsorb', 'ftData_OnDeath', 'ftData_OnLoad',
                'ftData_OnUserDataRemove', 'ftData_Table_Unk1',
                'ftData_UnkBytePerCharacter', 'ftData_UnkCallbackPairs0',
                'gFtDataList', 'pl_804D6470',
            }
            if all(re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*', name)
                   for name in report['scene_unresolved_symbols']):
                scene_traps = out / 'unsupported_scene.S'
                lines = ['.section .note.GNU-stack,"",@progbits']
                for index, name in enumerate(report['scene_unresolved_symbols']):
                    if name in scene_data:
                        lines += ['.bss', f'.globl {name}', '.align 8',
                                  f'{name}:', '.zero 65536']
                    else:
                        lines += ['.section .rodata', f'.Lscene_message{index}:',
                                  f'.asciz "unsupported scene service: {name}"',
                                  '.text', f'.globl {name}',
                                  f'.type {name},@function', f'{name}:',
                                  f'lea .Lscene_message{index}(%rip), %rdi',
                                  'jmp native_fail@PLT']
                scene_traps.write_text('\n'.join(lines) + '\n')
                scene_trap_obj = out / 'unsupported_scene.o'
                report['scene_trap_compilation'] = run([
                    cc, '-c', scene_traps, '-o', scene_trap_obj])
                if report['scene_trap_compilation']['returncode'] == 0:
                    report['scene_probe_link'] = run([
                        *command, '-Wl,--wrap=ftAnim_80070654', '-Wl,--wrap=ftAnim_800704F0', '-Wl,--wrap=ftAnim_80070308',
                        '-Wl,--wrap=ft_80081B38',
                        '-Wl,--wrap=ft_80082A68',
                        '-Wl,--wrap=Fighter_ChangeMotionState',
                        '-Wl,--wrap=ftCo_8009E7B4',
                        '-Wl,--wrap=ftData_80085CD8',
                        '-Wl,--wrap=ftAction_80073240',
                        *scene_runtime, scene_trap_obj, '-lm',
                        '-o', out / 'scene-start-probe'])
    (out / 'build-report.json').write_text(json.dumps(report, indent=2) + '\n')
    if (report.get('link', {}).get('returncode') != 0 or
            report.get('transition_probe_link', {}).get('returncode') != 0 or
            report.get('scene_probe_link', {}).get('returncode') != 0 or
            report.get('table_reset_test_link', {}).get('returncode') != 0):
        for s, _, r in compiled:
            if r['returncode']:
                print(s, r['stderr'])
        print(report.get('link', {}).get('stderr', 'compilation failed'))
        print(report.get('transition_probe_link', {}).get('stderr',
              'transition probe compilation or link failed'))
        raise SystemExit(1)
    print(json.dumps({'executable': str(out / 'skeleton'),
                      'fighter_unresolved_symbols': len(report['fighter_unresolved_symbols']),
                      'wait_transition_unresolved_symbols':
                          len(report['wait_transition_unresolved_symbols'])}))


if __name__ == '__main__':
    main()
