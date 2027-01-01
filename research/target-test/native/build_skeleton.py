#!/usr/bin/env python3
"""Build the native Target Test executables from original engine and fighter code."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import functools
import hashlib
import json
import os
from pathlib import Path
import re
import shutil

from build import ENGINE, HERE, ROOT, run
from sdk_math import definition, enter, generate
from build_tick import generate_tick
from build_setup import _original_row, fighter_units
from definitions import COURSES, FIGHTER_RUNTIME, LOADED_FIGHTERS
import rng_steer

EXTRA = [f'src/sysdolphin/baselib/{name}.c' for name in
         ('aobj', 'jobj', 'class', 'object', 'id', 'hash', 'mtx', 'random',
          'quatlib')]
EXTRA += ['src/melee/lb/lbanim.c', 'src/melee/ft/ftanim.c',
          'src/melee/ft/ftparts.c', 'src/melee/ft/fighter.c',
          'src/melee/ft/ftwaitanim.c', 'src/melee/ft/ftcolanim.c']
EXTRA += [f'src/melee/ft/kinds/ftCommon/{name}.c' for name in
          ('ftCo_AttackHi4', 'ftCo_AttackLw4', 'ftCo_AttackS3',
           'ftCo_AttackHi3', 'ftCo_AttackLw3', 'ftCo_Attack1',
           'ftCo_Escape', 'ftCo_Guard', 'ftCo_Dash',
           'ftCo_Squat', 'ftCo_Turn', 'ftCo_Walk')]
EXTRA += ['src/melee/ft/ftwalkcommon.c']
# Taunts are out of scope (native-plan.md#scope). Only their input checks are
# original code, so a taunt input reaches the entry trap (ftCo_800DEA28,
# ftFx_AppealS_Enter) instead of being ignored; the taunt states, their entry
# and their kind-specific bodies stay unlinked.
TAUNT_INPUTS = (
    ('src/melee/ft/kinds/ftCommon/ftCo_AppealS.c', ('ftCo_800DE9B8', 'ftCo_800DE9D8')),
    ('src/melee/ft/kinds/ftFox/ftfoxappeals.c',
     ('ftFx_AppealS_CheckIfUsed', 'ftFox_CheckAppealSCount', 'ftFx_AppealS_CheckInput')),
    # The Arwing taunt's stage gate; false on every Target Test course.
    ('src/melee/gr/grcorneria.c', ('grCorneria_801E2CE8',)),
)

# Tumble (DamageFall) interrupt checks for a held Hammer. Each tests the Hammer
# first, so the Hammer states themselves (a general item) stay unlinked.
TUMBLE_CHECKS = (
    ('src/melee/ft/kinds/ftCommon/ftCo_HammerFall.c', ('inlineA0', 'ftCo_800C5DDC', 'ftCo_800C5CD4')),
)


def host_include_copy(out, source):
    """An original unit compiled as is, or a copy with its host patches
    (whole_units.PATCHES) and with its quoted includes of patched headers angled.

    A quoted include resolves in the unit's own directory before any include
    path, so it would bypass the patched host headers (build_host_headers.py):
    ftCo_Escape.c's `#include "types.h"` would see a host _Bool where
    ftCommon/types.h is patched to the GameCube's 4-byte word."""
    from build_host_headers import HEADERS
    import whole_units
    text = (ROOT / source).read_text()
    includes = {m[1]: str(Path(source).parent / m[1]) for m in re.finditer(r'#include "([^"]+)"', text)}
    if source not in whole_units.PATCHES and not any(header in HEADERS for header in includes.values()):
        return source
    text = whole_units.apply_patches(source, text)
    text = re.sub(r'#include "([^"]+)"',
                  lambda m: '#include <' + str(Path(includes[m[1]]).relative_to('src')) + '>', text)
    path = out / 'host_include' / Path(source).name
    path.parent.mkdir(exist_ok=True)
    path.write_text(f'#line 1 "{source}"\n' + text)
    HOST_COPIES[str(path)] = source
    return str(path)


# Each host_include_copy path, by the original unit it stands for.
HOST_COPIES = {}


def unit_extracts_source(entries):
    """Functions extracted with their units' include blocks."""
    parts = []
    for path, names in entries:
        text = (ROOT / path).read_text()
        folder = str(Path(path).parent.relative_to('src'))
        parts += [re.sub(r'#include "([^"]+)"', rf'#include <{folder}/\1>', line)
                  for line in text.splitlines() if re.match(r'#(include|define) ', line)]
    for path, names in entries:
        text = (ROOT / path).read_text()
        for name in names:
            body, line = definition(text, name)
            parts.append(f'#line {line} "{path}"\n{body}')
    return '\n'.join(parts) + '\n'
# The distribution's compiler hardens every function by default. A simulator that reads only its own
# converted assets has no use for the checks, and pays for them on every call.
OPTIMIZED = ['-O3', '-U_FORTIFY_SOURCE', '-D_FORTIFY_SOURCE=0', '-fno-stack-protector',
             '-fno-stack-clash-protection', '-fcf-protection=none']
LOCAL = [str((HERE / name).relative_to(ROOT)) for name in
         ('host.c', 'skeleton_services.c', 'wait_boundary.c', 'skeleton.c')]


@functools.lru_cache(maxsize=None)
def original_data_symbols():
    """Names defined only as data in the original objects, or None if unbuilt."""
    objects = sorted((ROOT / 'build/GALE01/obj').rglob('*.o'))
    nm = ROOT / 'build/binutils/powerpc-eabi-nm'
    if not objects or not nm.exists():
        return None
    kinds = {}
    for start in range(0, len(objects), 200):
        listing = __import__('subprocess').run(
            [str(nm), '--defined-only', *map(str, objects[start:start + 200])],
            capture_output=True, text=True, check=True).stdout
        for line in listing.splitlines():
            fields = line.split()
            if len(fields) == 3:
                kinds.setdefault(fields[2], set()).add(fields[1])
    return {name for name, kind in kinds.items() if not kind & {'T', 't'}}


def main():
    global run
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=ROOT / 'build/native-skeleton')
    parser.add_argument('--cc', default='gcc')
    parser.add_argument('--sanitize', action='store_true')
    args = parser.parse_args()
    import iteration_cache
    iteration_cache.prune()
    cc = shutil.which(args.cc)
    if not cc:
        parser.error('compiler unavailable')
    from iteration_cache import CACHE_ROOT, compiler_cache, source_ledger, digest
    initial_sources = source_ledger()
    initial_sources[cc]=digest(cc)
    out = args.out.resolve()
    run = compiler_cache(run, cc, out=out, cache_root=CACHE_ROOT)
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
    original_spline.write_text('#line 1 "src/sysdolphin/baselib/spline.c"\n'+(ROOT/'src/sysdolphin/baselib/spline.c').read_text().replace('#include \"spline.h\"','#include <sysdolphin/baselib/spline.h>').replace('f32 splGetHelmite(', 'f32 native_unused_splGetHelmite(',1))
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
        for name in ('ftParts_JObjSetRotation', 'ftPartSetRotX', 'ftPartSetRotY', 'ftPartSetRotZ',
                     'ftPartGetRotX', 'ftPartGetRotZ',
                     'ftParts_IntpJObjLoad', 'ftParts_IntpJObjInfoInit',
                     'ftParts_8007462C', 'ftParts_8007482C',
                     'ftParts_80074E58',
                     # Accessory attachment (Link's equipment joint at OnLoad).
                     'ftParts_80075304', 'ftParts_800753D4',
                     'ftParts_SetupParts',
                     'ftParts_GetBoneIndex'):
            rot_body, rot_line = definition((ROOT / parts_source).read_text(), name)
            file.write(f'#line {rot_line} "{parts_source}"\n{rot_body}\n')
        parts_text = (ROOT / parts_source).read_text()
        scale_start = parts_text.index('struct ft_jobj_scale_t {\n    Mtx mtx;')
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
                     'ftParts_80074ACC', 'ftParts_80074A4C', 'ftParts_80074A8C',
                     'ftParts_80074B0C'):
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
    # Each registered fighter's original OnLoad, OnDeath and individual
    # attribute callbacks (named by the ftdata.c per-kind tables), plus any
    # helpers they call from another fighter's unit (FIGHTER_RUNTIME).
    ftdata_tables = (ROOT / 'src/melee/ft/ftdata.c').read_text()
    fighter_functions = []
    fighter_headers = ['melee/ft/inlines.h']
    for fighter_name, runtime in FIGHTER_RUNTIME.items():
        fighter = LOADED_FIGHTERS[fighter_name]
        fighter_headers += runtime.headers
        for path, names in runtime.init_helpers:
            fighter_functions += [(path, name) for name in names]
        for declaration in ('HSD_GObjEvent ftData_OnLoad[Ft_Kind_Max] = {',
                            'HSD_GObjEvent ftData_OnDeath[Ft_Kind_Max] = {',
                            'HSD_GObjEvent ftKindCalcIndiviParamTable[Ft_Kind_Max] = {'):
            fighter_functions.append((fighter.source, _original_row(ftdata_tables, declaration, fighter.kind)))
    fighter_headers += ['melee/it/it_3F14.h', 'melee/it/it_26B1.h']
    fighter_functions.append(('src/melee/it/it_26B1.c', 'it_8026B3F8'))
    # The callbacks keep their units' own system includes (Peach's OnLoad
    # reads motion lengths through lbanim.h).
    for path in dict.fromkeys(path for path, _ in fighter_functions):
        fighter_headers += re.findall(r'^#include <([^>]+)>', (ROOT / path).read_text(), flags=re.M)
    with scene_animation.open('a') as file:
        file.write(''.join(f'#include <{header}>\n' for header in dict.fromkeys(fighter_headers)))
        # Family members share callbacks (Pichu calls ftPk_Init_LoadSpecialAttrs).
        for path, name in dict.fromkeys(fighter_functions):
            body, line = definition((ROOT / path).read_text(), name)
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
        raise ValueError('fighter motion lookup source layout changed')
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
    with scene_animation.open('a') as file:
        file.write('#include <melee/ft/kinds/ftCommon/types.h>\n')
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
        # Items with a camera box (PK Thunder) take a subject from the same
        # pool and return it on destruction.
        for name in ('Camera_80028F5C', 'Camera_80029020',
                     'Camera_80029044', 'Camera_800290D4'):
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
                # Game & Watch's OnLoad colours every material; display only.
                ('src/melee/ft/ftmaterial.c', 'ftMaterial_800BFB4C'),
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
                   '#include <melee/ft/kinds/ftKirby/ftkirby.h>\n'
                   '#include <melee/ft/kinds/ftKirby/types.h>\n'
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
                # Damage (Fighter_procUpdate) asks every fighter whether Kirby
                # loses his copy ability; it returns before any Kirby state.
                ('src/melee/ft/kinds/ftKirby/ftkirbyspecialn.c', 'ftKb_SpecialN_800F5BA4'),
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
    player_helper = out / 'transition_player.c'
    player_helper.write_text('#include <melee/pl/player.h>\n'
                             '#include <melee/pl/plbonus.h>\n'
                             '#include <melee/pl/plbonuslib.h>\n'
                             '#include <melee/pl/plstale.h>\n'
                             '#include <melee/it/types.h>\n'
                             '#include <melee/it/inlines.h>\n'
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
                             + mapping_type + '\n'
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
                                        # A course item hitting the fighter (ftColl_80078998).
                                        ('src/melee/pl/plstale.c',
                                         (ROOT / 'src/melee/pl/plstale.c').read_text(),
                                         'plStale_UpdateStaleMovesFromItem'),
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
    scene_helper.write_text('unsigned native_course_external_kind(void);\n'+gmvs_text[:gmvs_text.index('static u32 lbl_803D5620')]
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
                   '  gm_SetupHumanPlayer(target_start.players, native_setup.selection, native_setup.port, 1, native_setup.costume);\n'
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
                   '  target_start.rules.stkind = native_course_external_kind();\n'
                   '  if (target_start.rules.x54 != NULL) '
                   'native_fail("Target Test unexpectedly uses singleplayer branch");\n'
                   '  if(native_integrated_course){gm_801A4B50(1);native_startup_tick_period(target_start.rules.game_speed); }\n'
                   '  native_scene_camera_pool_prepare(native_scene_camera_pool_count);\n'
                   '  fn_8016DCC0(&target_start);\n'
                   '  if (controller.state.is_singleplayer != 0) '
                   'native_fail("Target Test scene branch changed");\n'
                   '  if (controller.start.stkind != native_course_external_kind() || '
                   'controller.state.fighters[0].x0 != native_setup.selection) '
                   'native_fail("Target Test stage or fighter selection changed");\n'
                   '}\n'
                   'void native_target_scene_spawn(void) { fn_8016E2BC(); }\n'
                   'void native_scene_stage_scalar_prepare(void){controller.state.unk_34=get_unk_float();if(controller.state.unk_34!=1.f)native_fail("Target Test source stage scalar changed");}\n'
                   'struct StartMeleeRules* native_scene_GetRules(void){return &controller.start;}\n'
                   'void native_course_rules_prepare(void){gm_SetupRulesDefaults(&controller.start);controller.start.item_freq=-1;controller.start.x20=0;controller.start.stkind=native_course_external_kind();}\n')
    ftdata_source = 'src/melee/ft/ftdata.c'
    ftdata_text = (ROOT / ftdata_source).read_text()
    for fighter in LOADED_FIGHTERS.values():
        fighter_source = ''.join(path.read_text() for path in fighter_units(fighter))
        if (f'char ft{fighter.code}_Init_DatFilename[] = "Pl{fighter.code}.dat";' not in fighter_source or
                f'char ft{fighter.code}_Init_DataName[] = "ftData{fighter.symbol}";' not in fighter_source):
            raise ValueError(f'{fighter.name} archive names changed in original source')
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
                             *[('src/melee/gr/stage.c',n) for n in ('Stage_80225194','Stage_802251E8','Stage_8022524C','Stage_80225298')]]:
            body, line = definition((ROOT / source).read_text(), name)
            file.write(f'#line {line} "{source}"\n{body}\n')
    scene_course = out / 'scene_course.c'
    course_host = str((HERE / 'course.c').relative_to(ROOT))
    course_stage_sources = [course.source for course in COURSES.values()]
    scene_course.write_text(
        '#include <melee/gr/ground.h>\n#include <melee/gr/grdatfiles.h>\n'
        '#include <melee/gr/granime.h>\n#include <melee/gr/grmaterial.h>\n'
        '#include <melee/gr/grlib.h>\n#include <melee/gr/grbigblue.h>\n'
        '#include <melee/gr/gricemt.h>\n#include <melee/gr/grrcruise.h>\n'
        '#include <melee/ft/ftdevice.h>\n#include <melee/ty/tydisplay.h>\n#include <melee/gm/gmvs.h>\n#include <sysdolphin/baselib/particle.h>\n'
        '#include <melee/gr/inlines.h>\n#include <melee/gr/grdisplay.h>\n#include <melee/lb/lb_00B0.h>\n'
        '#include <melee/lb/lbspdisplay.h>\n#include <melee/lb/lb_013B.h>\n#include <melee/lb/lb_00F9.h>\n'
        '#include <melee/lb/lbvector.h>\n#include <melee/mp/mplib.h>\n'
        '#include <melee/mp/mpcoll.h>\n#include <melee/it/itzako.h>\n'
        '#include <melee/it/it_3F14.h>\n#include <melee/it/it_26B1.h>\n#include <melee/it/item.h>\n'
        '#include <melee/it/inlines.h>\n#include <melee/ft/fighter.h>\n'
        '#include <melee/it/ithitbox.h>\n#include <melee/it/kinds/ityaku.h>\n'
        '#include <melee/ft/ftlib.h>\n#include <melee/gm/gm_unsplit.h>\n'
        '#include <sysdolphin/baselib/gobj.h>\n#include <sysdolphin/baselib/gobjobject.h>\n'
        '#include <sysdolphin/baselib/gobjplink.h>\n#include <sysdolphin/baselib/gobjuserdata.h>\n#include <sysdolphin/baselib/gobjgxlink.h>\n#include <sysdolphin/baselib/gobjproc.h>\n'
        '#include <sysdolphin/baselib/jobj.h>\n#include <sysdolphin/baselib/cobj.h>\n'
        '#include <sysdolphin/baselib/id.h>\n#include <sysdolphin/baselib/memory.h>\n'
        '#include <sysdolphin/baselib/random.h>\n#include <sysdolphin/baselib/debug.h>\n'
        ''
        + ''.join(f'extern StageData {course.stage_data};\n' for course in COURSES.values())
        # Indexed by GrKind, as ground.c's stage_datas is; Ganondorf's course is 0x41.
        + f'static StageData* stage_datas[{max(course.stage for course in COURSES.values()) + 1}] = {{'
        + ','.join(f'[{course.stage}]=&{course.stage_data}' for course in COURSES.values()) + '};\n'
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
        'static void Ground_801C1E94(void){if(stage_info.grkind!=native_setup.stage)native_fail("unsupported stage fog output");}\n'
        'static void Ground_801C466C(void){if(stage_info.grkind!=native_setup.stage)native_fail("unsupported stage light output");}\n'
        'void native_course_callback_prepare(void){\n'
        ' StageCallbacks* cb=&stage_datas[native_setup.stage]->callbacks[2];\n'
        ' if(cb->x10.flags!=0xC0000000u)native_fail("course stage callback flags changed");\n'
        ' cb->x10.flags=0;cb->x10.x0.flags_b0=true;cb->x10.x0.flags_b1=true;\n'
        '}\nvoid native_course_source_prepare(void){zeroBuffer();native_course_callback_prepare();}\n')
    course_extract = [
        ('src/melee/gr/ground.c', n) for n in
        ('Ground_801C10B8','Ground_801C0498','Ground_801BFFB0','Ground_801C0378','Ground_801C0754','Ground_801C0800',
         'Ground_801C28CC','Ground_801C2AD8','Ground_OnLoad','Ground_801C38D0','Ground_801C38EC',
         'Ground_801C3900','Ground_801C392C','Ground_801C3950','Ground_801C3960','Ground_801C3970',
         'initSinglePlayerDisplay','Ground_801C5878',
         'zeroBuffer','mem_free','alloc_user_data_ground','get_jobj_inline',
         'Ground_801C34AC','Ground_GetStageGObj','Ground_GetYakumonoParam',
         'Ground_801C1CD0','Ground_801C1D38','Ground_801C2BBC','Ground_801C2BD4',
         'Ground_801C3128','Ground_801C3214','Ground_InitMapColl','Ground_UpdateMapColl',
         'Ground_801C32D4','Ground_801C33C0','Ground_801C39C0','Ground_801C3BB4','Ground_801C3FA4','Ground_801C4210','Ground_801C42AC','Ground_801C4338')]
    # Stage animation is compiled whole (whole_units.UNITS). Of grmaterial.c,
    # the joint and stage-object item helpers; the rest is material rendering.
    course_extract += [('src/melee/gr/grmaterial.c', n) for n in
                       ('grMaterial_801C8B28','grMaterial_801C8B68','grMaterial_801C8CDC',
                        'grMaterial_801C8CFC','grMaterial_801C8DE0','grMaterial_801C8E08',
                        'grMaterial_801C95C4')]
    course_extract += [('src/melee/lb/lb_00B0.c','lb_8000B804'),
                       ('src/melee/ft/ftlib.c','sgn'),
                       ('src/melee/ft/ftlib.c','ftLib_GetOpponentsDir'),
                       ('src/melee/it/it_26B1.c','it_8026B684'),
                       ('src/melee/it/it_26B1.c','it_8026B40C'),
                       # Floor velocity for stage-carried items (Item_8026A0FC);
                       # other stage kinds' branches stay unresolved traps.
                       ('src/melee/gr/grlib.c','grLib_801C9E60')]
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
    # General items (common and Pokemon kinds) and item material classes are
    # excluded subsystems: reaching them fails here instead of reading their
    # tables, which are not linked.
    # Common items in scope (definitions.COMMON_ITEMS) keep the original
    # common-item selection, reading tables that hold only their rows.
    for original, boundary in (
            ('        item_data->xC4_article_data = it_804D6D24[item_data->kind];\n'
             '        item_data->xB8_itemLogicTable = &it_803F14C4[item_data->kind];',
             '        if (!native_common_item(item_data->kind))\n'
             '            native_fail("unsupported general item kind");\n'
             '        item_data->xC4_article_data = it_804D6D24[item_data->kind];\n'
             '        item_data->xB8_itemLogicTable = &it_803F14C4[item_data->kind];'),
            ('        item_data->xC4_article_data = it_804D6D30[idx];\n'
             '        item_data->xB8_itemLogicTable = &it_803F23CC[idx];',
             '        native_fail("unsupported general item kind");'),
            ('        GObj_SetupGXLink(gobj, it_803F1418[spawnItem->kind].x0_renderFunc, 6,\n'
             '                         0);',
             '        if (!native_common_item(spawnItem->kind))\n'
             '            native_fail("unsupported general item kind");\n'
             '        GObj_SetupGXLink(gobj, it_803F1418[spawnItem->kind].x0_renderFunc, 6,\n'
             '                         0);'),
            ('        GObj_SetupGXLink(gobj, it_803F2310[idx].x0_renderFunc, 6, 0);',
             '        native_fail("unsupported general item kind");'),
            ('                hsdChangeClass(mobj, &it_mobj);',
             '                native_fail("unsupported item material class");')):
        if item_text.count(original) != 1:
            raise ValueError('original item table selection changed')
        item_text = item_text.replace(original, boundary)
    item_text=re.sub(r'#include "([^"]+)"',r'#include <melee/it/\1>',item_text)
    item_original.write_text('#include <stdbool.h>\nbool native_common_item(int);\n'
                             '#line 1 "src/melee/it/item.c"\n'+item_text)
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
        ('it_2725','ithitbox','itmaplib','iteffect')]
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
    item_sources += [auxiliary_host,str(auxiliary_helper),'src/melee/gr/grdynamicattr.c',
                     str((HERE/'chains_native.c').relative_to(ROOT))]
    # Each fighter's archive, costume and motion-archive names, from whichever
    # original unit defines its costume string table.
    fighter_strings = {}
    for fighter in LOADED_FIGHTERS.values():
        prefix = f'ft{fighter.code}_'
        unit = next(path for path in fighter_units(fighter)
                    if f'Fighter_CostumeStrings {prefix}Init_CostumeStrings[] = {{' in path.read_text())
        unit_text = unit.read_text()
        start = unit_text.index(f'Fighter_CostumeStrings {prefix}Init_CostumeStrings[] = {{')
        table = unit_text[start:unit_text.index('};', start) + 2]
        # Some tables name their strings without the prefix (Peach's str_Pl*,
        # Captain Falcon's file-static nr_dat ...). Those are emitted under the
        # prefix, since every fighter's strings share one generated unit.
        referenced = set(re.findall(r'\b\w+\b', table))
        chars = []
        for m in re.finditer(r'^(?:static )?char (\w+)\[\] =\s*("[^"]+");$', unit_text, flags=re.M):
            if m[1].startswith(prefix):
                chars.append(f'char {m[1]}[] = {m[2]};')
            elif m[1] in referenced:
                chars.append(f'char {prefix}{m[1]}[] = {m[2]};')
                table = re.sub(rf'\b{m[1]}\b', prefix + m[1], table)
        if not any(f'{prefix}Init_AnimDatFilename[]' in c for c in chars):
            raise ValueError(f'{fighter.name} motion archive filename missing in source')
        fighter_strings[fighter.name] = ('\n'.join(chars) + '\n' + table + '\n',
                                         table.count('{') - 1, unit)
    for declaration, symbol in (('Fighter_CostumeStrings* ftData_803C2360[Ft_Kind_Max] = {', 'Init_CostumeStrings'),
                                ('char* ftData_803C23E4[Ft_Kind_Max] = {', 'Init_AnimDatFilename'),
                                ('MotionState* ftData_CharacterStateTables[Ft_Kind_Max] = {', 'Init_MotionStateTable')):
        for fighter in LOADED_FIGHTERS.values():
            expected = ((fighter.motion_table or 'NULL') if symbol == 'Init_MotionStateTable'
                        else f'ft{fighter.code}_{symbol}')
            if _original_row(ftdata_text, declaration, fighter.kind, allow_null=True) != expected:
                raise ValueError(f'{fighter.name} {declaration.split("[")[0]} mapping changed in source')
    fighter_costume_counts = [(f.name, f.kind, fighter_strings[f.name][1]) for f in LOADED_FIGHTERS.values()]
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
        + ''.join(f'extern char ft{f.code}_Init_DatFilename[], ft{f.code}_Init_DataName[];\n'
                  for f in LOADED_FIGHTERS.values())
        + 'struct StringPair ftData_803C1F40[Ft_Kind_Max] = {\n'
        + ''.join(f'  [{f.kind}] = {{ ft{f.code}_Init_DatFilename, ft{f.code}_Init_DataName }},\n'
                  for f in LOADED_FIGHTERS.values())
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
                   + ''.join(f'  if (CostumeListsForeachCharacter[{kind}].numCostumes != {count}) '
                             f'native_fail("{name} costume count changed");\n'
                             for name, kind, count in fighter_costume_counts)
                   + '}\n')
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
        for fighter in LOADED_FIGHTERS.values():
            strings, _, _ = fighter_strings[fighter.name]
            file.write(strings)
        file.write('Fighter_CostumeStrings* ftData_803C2360[Ft_Kind_Max] = {\n'
                   + ''.join(f'  [{f.kind}] = ft{f.code}_Init_CostumeStrings,\n' for f in LOADED_FIGHTERS.values())
                   + '};\n')
        costume_body, costume_line = definition(ftdata_text,
                                                'ftData_80085820')
        file.write(f'#line {costume_line} "{ftdata_source}"\n'
                   f'{costume_body}\n')
        file.write('char* ftData_803C23E4[Ft_Kind_Max] = {\n'
                   + ''.join(f'  [{f.kind}] = ft{f.code}_Init_AnimDatFilename,\n' for f in LOADED_FIGHTERS.values())
                   + '};\n')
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
                   '    native_fail("fighter getters disagree '
                   'with original player state");\n'
                   '  if (!native_fighter_assets_kind(fp->kind) || '
                   'fp->ft_data != gFtDataList[fp->kind] ||\n'
                   '      memcmp(&fp->co_attrs, fp->ft_data->x0, '
                   'sizeof(fp->co_attrs)) ||\n'
                   '      memcmp(&fp->x294_itPickup, fp->ft_data->x40, '
                   'sizeof(fp->x294_itPickup)) ||\n'
                   '      memcmp(&fp->x2C4, fp->ft_data->x50, '
                   'sizeof(fp->x2C4)))\n'
                   '    native_fail("fighter attribute copy disagrees '
                   'with its archive");\n'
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
            *((f.source, re.search(rf'MotionState {f.motion_table}\[\w+\] = {{',
                                   (ROOT / f.source).read_text()).group(),
               str(Path(f.source).parent.relative_to('src')))
              for f in LOADED_FIGHTERS.values() if f.motion_table)]:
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
        file.write('MotionState* ftData_CharacterStateTables[Ft_Kind_Max] = {\n'
                   + ''.join(f'  [{f.kind}] = {f.motion_table},\n' for f in LOADED_FIGHTERS.values() if f.motion_table)
                   + '};\n')
    color_source = 'src/melee/ft/ftcolanim.c'
    hammer_source = 'src/melee/ft/kinds/ftCommon/ftCo_HammerWait.c'
    overlay_source = 'src/melee/lb/lb_013B.c'
    color_helper = out / 'transition_color.c'
    color_helper.write_text('#include <melee/ft/fighter.h>\n'
                            '#include <melee/ft/ftdata.h>\n'
                            '#include <melee/ft/ftcolanim.h>\n'
                            '#include <melee/ft/kinds/ftCommon/ftCo_HammerWait.h>\n'
                            '#include <melee/lb/types.h>\n')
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
                           '#include <melee/gm/gm_16A2.h>\n'
                           '#include <melee/pl/player.h>\n'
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
                     'gm_8016B238', 'gm_8016B248', 'gm_8016B014', 'gm_8016AE94', 'gm_8016AEA4',
                     'gm_8016B1D8', 'gm_8016B3D8', 'gm_8016B558',
                     'gm_8016B0FC'):
            body, line = definition(rules_text, name)
            if name == 'gm_8016B014':
                # GALE01 0x8016B074 is the sole successful return of this rule.
                if body.count('return true;') != 1:
                    raise ValueError('IBG match-rule return changed')
                file.write('extern bool native_ibg;\n')
                body = body.replace('return true;', 'return !native_ibg;')
            if name == 'gm_IsCurrently1PMode_inline':
                # GALE01 0x8016B480 jumps from `return true` over `return false`: taken out, this copy of the rule is never true. Of
                # its callers only Fighter_procInput, which zeroes a human's C-stick by it, is of the game played.
                if body.count('return true;') != 1:
                    raise ValueError('single-player rule changed')
                file.write('extern bool native_cstick;\n')
                body = body.replace('return true;', 'return !native_cstick;')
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
    # Melee's own expf/powf series; msl_math.h routes callers to them.
    stick_math = ''.join('#line {1} "{2}"\n{0}\n'.format(*definition((ROOT / stick_source).read_text(), name), stick_source)
                         for name in ('expf', 'powf'))
    stick_helper.write_text('#include <math.h>\n'
                            '#include <melee/lb/lb_00CE.h>\n'
                            f'#line {stick_line} "{stick_source}"\n{stick_body}\n' + stick_math)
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
    collision_helper = out / 'stage_collision_init.c'
    collision_helper.write_text('#include <melee/mp/mpcoll.h>\n'
                                '#include <melee/lb/lb_00B0.h>\n')
    with collision_helper.open('a') as file:
        body, line = definition((ROOT / 'src/melee/lb/lb_00B0.c').read_text(),
                                'memzero')
        file.write(f'#line {line} "src/melee/lb/lb_00B0.c"\n{body}\n')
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
    # mplib.c compiles whole (whole_units.py); this slot stays for the source lists.
    speed_helper = out / 'stage_ground_speed.c'
    speed_helper.write_text('/* Map collision library: see whole_mplib.c. */\n')
    island_source = 'src/melee/mp/mpisland.c'
    island_text = (ROOT / island_source).read_text()
    if island_text.count('HSD_MemAlloc(0x2C)') != 3:
        raise ValueError('island segment allocation layout changed')
    # The islands are kept to each moving joint for the CPU players and for the hookshot (itlinkhookshot.c). For a fighter
    # with neither they are left as the course was loaded, and reading them stops the run: on Ice Climbers' course, of
    # sixty-three joints, keeping them is a seventh of a tick.
    for original, native in (
            ('HSD_MemAlloc(0x2C)', 'HSD_MemAlloc(sizeof(mp_UnkStruct0))'),
            ('mp_UnkStruct0* mpIsland_8005AB54(int surface_idx)\n{\n',
             'mp_UnkStruct0* mpIsland_8005AB54(int surface_idx)\n{\n    if (!native_islands_kept()) native_fail("islands read for a fighter they are not kept for");\n'),
            ('void mpIsland_8005B334(int arg0, int arg1, int arg2, bool arg3)\n{\n    mp_UnkStruct0* temp;\n',
             'void mpIsland_8005B334(int arg0, int arg1, int arg2, bool arg3)\n{\n    mp_UnkStruct0* temp;\n    if (!native_islands_kept()) return;\n')):
        if original not in island_text:
            raise ValueError(f'island source changed: {original}')
        island_text = island_text.replace(original, native)
    island_helper = out / 'stage_island.c'
    island_helper.write_text('#include <stdbool.h>\n__attribute__((weak)) bool native_islands_kept(void) { return true; }\nvoid native_fail(const char* message);\n'
                             f'#line 1 "{island_source}"\n' + island_text)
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
                           f'#line {wind_line} "{wind_source}"\n{wind_body}\n')
    hurt_body, hurt_line = definition((ROOT / wind_source).read_text(),
                                      'ftColl_8007AF28')
    with wind_helper.open('a') as file:
        file.write(f'#line {hurt_line} "{wind_source}"\n{hurt_body}\n')
    collision_counter_source = 'src/melee/ft/ft_0763.c'
    counter_text = (ROOT / collision_counter_source).read_text()
    counter_helper = out / 'stage_collision_counter.c'
    counter_helper.write_text('#include <melee/ft/fighter.h>\n')
    with counter_helper.open('a') as file:
        for name in ('comboCount_Push', 'ftColl_80076528'):
            body, line = definition(counter_text, name)
            file.write(f'#line {line} "{collision_counter_source}"\n{body}\n')
    # ftaction.c and lbcommand.c are whole units (whole_units.py). This
    # helper remains as the component builds' command-source slot.
    command_helper = out / 'wait_command.c'
    command_helper.write_text('/* Command interpreter: see whole_ftaction.c and whole_lbcommand.c. */\n')
    # Header layouts the host cannot express the GameCube way (build_host_headers.py).
    from build_host_headers import write_host_headers
    write_host_headers(ROOT, out)
    import math_runtime
    import fma_contraction
    from build_setup import generate_setup
    generate_setup(out)
    flags = ['-std=gnu11', '-DMELEE_NATIVE', '-include', str(HERE / 'host.h'),
             *math_runtime.flags(out), '-Isrc', '-Isrc/melee/gm', '-Isrc/melee/mp',
             '-Isrc/melee/ft/kinds/ftCommon',
             '-Ilibs/dolphin/include', '-Ilibs/doldecomp/include',
             *(['-O1'] if args.sanitize else OPTIMIZED), '-g',
             '-fno-fast-math', '-ffp-contract=off', '-fno-strict-aliasing',
             '-ffunction-sections', '-fdata-sections', '-Werror=implicit-function-declaration',
             # GCC 14 made these errors; the decomp's callback tables mix
             # bool and int parameters, which GCC 11 only warned about.
             '-Wno-error=incompatible-pointer-types']
    if args.sanitize:
        flags += ['-fsanitize=address,undefined', '-fno-sanitize-recover=all',
                  '-fno-omit-frame-pointer', '-fno-pie', '-no-pie']
    flags += math_runtime.fused(args.sanitize)
    rng_source='src/sysdolphin/baselib/random.c'
    rng_text=(ROOT/rng_source).read_text()
    if rng_text.count('*HSD_RandSeedPtr = *HSD_RandSeedPtr * 214013 + 2531011;')!=2:
        raise ValueError('original RNG state write changed')
    rng_text=rng_text.replace('#include "random.h"','#include <sysdolphin/baselib/random.h>')
    rng_text=rng_text.replace('*HSD_RandSeedPtr = *HSD_RandSeedPtr * 214013 + 2531011;', 'u32 diagnostic_before=*HSD_RandSeedPtr;\n    *HSD_RandSeedPtr = *HSD_RandSeedPtr * 214013 + 2531011;')
    rng_text=rng_text.replace('return *HSD_RandSeedPtr >> 0x10;',
        'native_diagnostic_rng(diagnostic_before,*HSD_RandSeedPtr,1,__builtin_return_address(0));native_rng_draw_record(*HSD_RandSeedPtr,1);\n    return *HSD_RandSeedPtr >> 0x10;',1)
    rng_text=rng_text.replace('return (f32) (*HSD_RandSeedPtr >> 0x10) / (1 << 16);',
        'native_diagnostic_rng(diagnostic_before,*HSD_RandSeedPtr,2,__builtin_return_address(0));native_rng_draw_record(*HSD_RandSeedPtr,2);\n    return (f32) (*HSD_RandSeedPtr >> 0x10) / (1 << 16);',1)
    rng_host=out/'random.c'
    rng_host.write_text(f'#line 1 "{rng_source}"\n'+rng_text)
    tick_sources,_=generate_tick(ROOT,out,scene_helper,mode_helper,scene_course,scene_stage)
    item_sources += tick_sources
    from build_setup import generate_fighter_runtime, generate_fighter_tables
    item_sources += [generate_fighter_runtime(out, ROOT),
                     generate_fighter_tables(out, ROOT, 'fighter_air_special_tables')]
    callback_table_helper = generate_fighter_tables(out, ROOT, 'fighter_callback_tables')
    gobj_source='src/sysdolphin/baselib/gobj.c'
    gobj_text=(ROOT/gobj_source).read_text()
    gobj_text=re.sub(r'#include "([^"]+)"',r'#include <sysdolphin/baselib/\1>',gobj_text)
    gobj_text=gobj_text.replace('proc->on_invoke(proc->gobj);','HSD_GObj* diagnostic_object=proc->gobj;\n                void* diagnostic_function=(void*)proc->on_invoke;\n                native_proc_trace_before(proc->gobj, i);\n                bool diagnostic_bound=native_diagnostic_bound(diagnostic_function);\n                if(diagnostic_bound)native_diagnostic_proc(diagnostic_object,diagnostic_function,false);\n                proc->on_invoke(proc->gobj);\n                if(diagnostic_bound)native_diagnostic_proc(diagnostic_object,diagnostic_function,true);\n                native_proc_trace_after();')
    gobj_host=out/'gobj.c'
    gobj_host.write_text(f'#line 1 "{gobj_source}"\n'+gobj_text)
    fighter_source='src/melee/ft/fighter.c'
    fighter_text=rng_steer.apply(fighter_source,(ROOT/fighter_source).read_text())
    resolve_body,_=definition(fighter_text,'Fighter_procCollResolve')
    if resolve_body.count('bool bool1 = 0;')!=1 or resolve_body.count('bool damage_bool;')!=1:
        raise ValueError('original dealt-damage numeric accumulator changed')
    # Original MSL bool is int. DOL8006D5C4 preserves the full damage in r29,
    # and8006D6FC passes it to CalcHitlag. Host _Bool would normalize4 to1.
    # The knockback branch carries the applied damage through damage_bool into
    # ftCo_80090594 and bool1 (Falco's course hazard: 10 damage, hitlag 9).
    # Widen only these numeric locals; every condition and source call remains.
    fighter_text=fighter_text.replace(resolve_body,resolve_body.replace('bool bool1 = 0;','s32 bool1 = 0;')
                                      .replace('bool damage_bool;','s32 damage_bool;'),1)
    fighter_text=re.sub(r'#include "([^"]+)"',r'#include <melee/ft/\1>',fighter_text)
    unit_extracts=out/'unit_extracts.c'
    unit_extracts.write_text(unit_extracts_source(TAUNT_INPUTS + TUMBLE_CHECKS))
    fighter_host=out/'fighter.c'
    fighter_host.write_text(f'#line 1 "{fighter_source}"\n'+fighter_text)
    sources = [str(fighter_host) if source==fighter_source else str(numeric_fobj) if source=='src/sysdolphin/baselib/fobj.c' else str(original_spline) if source=='src/sysdolphin/baselib/spline.c' else str(numeric_mtx) if source=='src/sysdolphin/baselib/mtx.c' else str(gobj_host) if source==gobj_source else str(rng_host) if source==rng_source else host_include_copy(out, source) if source.startswith('src/') else source for source in ENGINE + EXTRA + LOCAL] + item_sources + [str(numeric_trig),str(numeric_spline),str(generated), str(unit_extracts), str(binding_helper),
                                        str(model_helper), str(scene_animation),
                                        str(player_helper),
                                        str(scene_helper), str(scene_ftdata),
                                        str(scene_motion_tables),
                                        str(scene_stage),
                                        str(scene_course), course_host, *course_stage_sources,
                                        scene_plco,
                                        str(color_helper), str(color_runtime),
                                        str(audio_helper), str(frame_helper),
                                        str(vector_helper),
                                        str(camera_helper),
                                        str(magnify_helper),
                                        callback_table_helper,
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

    import whole_units
    unit_sources = whole_units.generate(out)
    generated = [s for s in sources if Path(s).resolve().is_relative_to(out)]
    whole_removals = whole_units.strip(generated)
    sources += unit_sources
    # Scene-only units read item runtime data that the component
    # executables do not link; they join the scene's item sources.
    item_sources += [s for s in unit_sources if Path(s).name in whole_units.SCENE_ONLY]
    from build_setup import generate_fighter_tables
    sources.append(generate_fighter_tables(out, ROOT))
    # The Wait component skeleton runs its own typed Wait commands.
    command_units = [s for s in unit_sources if Path(s).name in ('whole_ftaction.c', 'whole_lbcommand.c')]

    def compile_command(source):
        obj = out / (Path(source).stem + '.o')
        local_flags = (['-DftAnim_8006EBA4=native_wait_animation_handoff',
                        '-DftAnim_8006EBE8=native_wait_animation_request']
                       if source.endswith('/ftwaitanim.c') else [])
        if source in unit_sources:
            local_flags += whole_units.CAST_ERRORS
        return [cc, *flags, *local_flags, '-c', str(source), '-o', str(obj)]

    from build_commands import generate as generate_commands
    command_sources, _ = generate_commands(out)
    sources += command_sources + ['research/target-test/native/command_native.c']

    # Contraction verdicts come from worker processes (fma_contraction.prepare_all);
    # the compiles themselves release the interpreter while gcc runs.
    prepared = dict(zip(sources, fma_contraction.prepare_all([compile_command(s) for s in sources], out)))

    def compile_source(source):
        command = prepared[source]
        return source, out / (Path(source).stem + '.o'), run(command)

    with ThreadPoolExecutor(max_workers=os.cpu_count() or 4) as pool:
        compiled = list(pool.map(compile_source, sources))
    report = {'scope': 'original Target Test scene, fighter, physics and target gameplay',
              'revision': run(['git', 'rev-parse', 'HEAD'])['stdout'].strip(),
              'tree': __import__('build_identity').tree_identity(),
              'compiler': run([cc, '--version'])['stdout'].splitlines()[0],
              'sanitized': args.sanitize,
              'whole_units': {'units': whole_units.UNITS, 'removed_extractions': whole_removals},
              'compilation': {s: result for s, _, result in compiled}}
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
                   if HOST_COPIES.get(source, source) not in (parts_source, color_source,
                                     str(scene_animation),
                                     str(scene_ftdata), str(scene_motion_tables),
                                     str(scene_stage), str(scene_course), course_host, *course_stage_sources, scene_plco, *item_sources,
                                     str(command_helper), *command_units, str(callback_extra),
                                     callback_table_helper)]
        transition_runtime = [obj for source, obj, _ in compiled
                              if HOST_COPIES.get(source, source) not in (parts_source, str(color_runtime),
                                                str(scene_animation),
                                                str(scene_ftdata), str(scene_motion_tables),
                                                str(scene_stage), str(scene_course), course_host, *course_stage_sources,
                                                scene_plco, *item_sources)]
        probe = [obj for source, obj, _ in compiled
                 if source not in (str(binding_helper), str(color_runtime),
                                   str(scene_animation),
                                   str(scene_ftdata), str(scene_motion_tables),
                                   str(scene_stage), str(scene_course), course_host, *course_stage_sources,
                                   scene_plco, *item_sources)]
        report['link'] = run([*command, *runtime, '-lm', '-o', out / 'skeleton'])
        # The Wait component executable runs only Wait paths; callees of the
        # whole units it links (kept alive by sanitizer data registration)
        # become explicit traps, never silent stubs.
        component_unresolved = sorted(set(re.findall(
            r"undefined reference to [`‘]([^'’]+)['’]", report['link']['stderr'])))
        report['component_unresolved_symbols'] = component_unresolved
        if component_unresolved and all(re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*', n) for n in component_unresolved):
            data_kinds = original_data_symbols()
            component_data = sorted(n for n in component_unresolved if data_kinds and n in data_kinds)
            if component_data:
                raise SystemExit('component link needs original data symbols: ' + ', '.join(component_data))
            component_traps = out / 'unsupported_component.S'
            lines = ['.section .note.GNU-stack,"",@progbits']
            for index, name in enumerate(component_unresolved):
                lines += ['.section .rodata', f'.Lcomponent_message{index}:',
                          f'.asciz "unsupported component service: {name}"',
                          '.text', f'.globl {name}', f'.type {name},@function', f'{name}:',
                          f'lea .Lcomponent_message{index}(%rip), %rdi', 'jmp native_fail@PLT']
            component_traps.write_text('\n'.join(lines) + '\n')
            component_trap_obj = out / 'unsupported_component.o'
            report['component_trap_compilation'] = run([cc, '-c', component_traps, '-o', component_trap_obj])
            if report['component_trap_compilation']['returncode'] == 0:
                report['link'] = run([*command, *runtime, component_trap_obj, '-lm', '-o', out / 'skeleton'])
        # The cast-wide decode test drives the simulator's own decoder.
        command_objects = [obj for source, obj, _ in compiled
                           if source in command_sources or source.endswith('/command_native.c')]
        report['command_decode_test_link'] = run([
            cc, *flags, str(HERE / 'command_decode_main.c'), *command_objects,
            '-o', out / 'command-decode-test'])
        # The cast-wide article survey drives the generic converter alone.
        report['article_survey_test_link'] = run([
            cc, *flags, '-DNATIVE_ARTICLE_SURVEY', str(HERE / 'article_survey_main.c'),
            str(HERE / 'article_generic.c'), *command_objects, '-lm', '-o', out / 'article-survey-test'])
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
                            {'ftCamera_UpdateCameraBox'})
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
                                 if HOST_COPIES.get(source, source) not in (parts_source, str(color_runtime),
                                                   str(scene_animation),
                                                   str(scene_ftdata), str(scene_motion_tables),
                                                   str(scene_stage), str(scene_course), course_host, *course_stage_sources,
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
                             if HOST_COPIES.get(source, source) not in (parts_source, str(color_runtime))]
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
            # A trap is a code label; an unresolved original *data* symbol
            # linked to one would be read as instruction bytes, so any fails
            # the build.
            prior_data_traps = set()
            data_kinds = original_data_symbols()
            report['scene_unresolved_data'] = sorted(
                n for n in report['scene_unresolved_symbols']
                if n in data_kinds and n not in scene_data) if data_kinds is not None else None
            new_data = sorted(set(report['scene_unresolved_data'] or ()) - prior_data_traps)
            if new_data:
                raise SystemExit('unresolved original data symbols would link to traps: ' + ', '.join(new_data))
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
                        '-Wl,--wrap=Fighter_Create',
                        # Dynamics chains and body extents (chains_native.c).
                        '-Wl,--wrap=ftCo_8009E0A8', '-Wl,--wrap=lb_8001044C', '-Wl,--wrap=lb_8000B1CC',
                        '-Wl,--wrap=ftCo_800A0DA4',
                        *scene_runtime, scene_trap_obj, '-lm',
                        '-o', out / 'scene-start-probe'])
    final_sources=source_ledger()
    final_sources[cc]=digest(cc)
    if initial_sources!=final_sources:
        raise ValueError('sources changed during build; rerun against a stable tree')
    report['iteration_sources'] = initial_sources
    report['iteration_executables'] = {str(p): digest(p) for p in out.iterdir() if p.is_file() and p.name in ('skeleton', 'scene-start-probe', 'wait-transition-probe')}
    (out / 'build-report.json').write_text(json.dumps(report, indent=2) + '\n')
    if (report.get('link', {}).get('returncode') != 0 or
            report.get('transition_probe_link', {}).get('returncode') != 0 or
            report.get('scene_probe_link', {}).get('returncode') != 0 or
            report.get('table_reset_test_link', {}).get('returncode') != 0 or
            report.get('command_decode_test_link', {}).get('returncode') != 0 or
            report.get('article_survey_test_link', {}).get('returncode') != 0):
        for s, _, r in compiled:
            if r['returncode']:
                print(s, r['stderr'])
        print(report.get('link', {}).get('stderr', 'compilation failed'))
        print(report.get('transition_probe_link', {}).get('stderr',
              'transition probe compilation or link failed'))
        for name in ('scene_probe_link', 'table_reset_test_link', 'command_decode_test_link',
                     'article_survey_test_link'):
            if report.get(name, {}).get('returncode'):
                print(name, report[name].get('stderr', ''))
        raise SystemExit(1)
    print(json.dumps({'executable': str(out / 'skeleton'),
                      'fighter_unresolved_symbols': len(report['fighter_unresolved_symbols']),
                      'wait_transition_unresolved_symbols':
                          len(report['wait_transition_unresolved_symbols'])}))


if __name__ == '__main__':
    main()
