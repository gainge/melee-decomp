"""Original source closure for Pichu's supported Thunder Jolt projectile."""
from pathlib import Path
import re
from sdk_math import definition


def generate_projectile(root, out, append):
    sources = []
    ledger = ['research/target-test/native/build_projectile.py',
              'research/target-test/native/projectile_native.c',
              'research/target-test/native/projectile_native.h',
              'research/target-test/native/projectile_linked.c',
              'research/target-test/native/projectile_thunder.c',
              'src/melee/it/it_3F14.c']
    # The decompiled SDK cleanup body combines separately declared guest BSS
    # symbols into one artificial aggregate. Original DOL hsd_8039D0A0 reads
    # heads at 804D08E8+20 (804D0908) and frees via +678 (804D0F60). Transport
    # those identities directly on the host; keep its original removal loop.
    particle = out / 'startup_particle.c'
    particle_text = particle.read_text()
    cleanup, _ = definition(particle_text, 'hsd_8039D0A0')
    aggregate = re.search(r'    ParticleData\* data = \(ParticleData\*\) hsd_804D08E8;\n',
                          cleanup)
    if not aggregate or cleanup.count('data->particle') != 1 or \
            cleanup.count('data->jobj') != 3 or cleanup.count('data->alloc_data') != 1:
        raise ValueError('original particle cleanup BSS transport changed')
    transported = cleanup.replace(aggregate.group(), '\n' * aggregate.group().count('\n'))
    transported = transported.replace('data->particle', 'hsd_804D0908') \
                             .replace('data->jobj', 'hsd_804D08E8') \
                             .replace('data->alloc_data', 'hsd_804D0F60.alloc_data')
    particle.write_text(particle_text.replace(cleanup, transported))
    ledger.append('src/sysdolphin/baselib/particle.c')
    for name in ('itpikachutjoltground', 'itpikachutjoltair', 'itpikachuthunder', 'itmariofireball'):
        source = f'src/melee/it/kinds/{name}.c'
        text = (root / source).read_text()
        text = re.sub(r'#include "([^"]+)"',
                      r'#include <melee/it/kinds/\1>', text)
        # Retain the original MSL single precision trig implementation already
        # used for proved fighter/matrix consumers, rather than host libm trig.
        text = '#include <dolphin/types.h>\n' + \
               'f32 native_msl_sinf(f32),native_msl_cosf(f32);\n' + \
               '#define sinf native_msl_sinf\n#define cosf native_msl_cosf\n' + text
        generated = out / f'projectile_{name}.c'
        generated.write_text(f'#line 1 "{source}"\n' + text)
        sources.append(str(generated))
        ledger.append(source)

    helper = out / 'projectile_helpers.c'
    helper.write_text('#include <melee/it/kinds/itmariofireball.h>\n#include <melee/it/kinds/types.h>\n'
                      '#include <melee/it/it_3F2F.h>\n'
                      '#include <melee/it/itdraw.h>\n'
                      '#include <melee/it/kinds/itpikachutjoltground.h>\n'
                      '#include <melee/it/kinds/itpikachutjoltair.h>\n'
                      '#include <melee/it/kinds/itpikachuthunder.h>\n'
                      'extern int ft_8045996C[Ft_Kind_Max];\n'
                      'static int db_ShowItemCollisionBubbles;\n')
    source = 'src/melee/it/it_3F2F.c'
    text = (root / source).read_text()
    gfx = text[text.index('struct sdata_ItemGXLink it_803F2F28[118] = {'):
               text.index('struct ItemLogicTable it_803F3100[')]
    callbacks = re.findall(r'\bit_\w+\b', gfx)[1:]
    if len(callbacks) != 118 or callbacks[48] != 'it_8026EECC' or \
            callbacks[49] != 'it_8026EECC':
        raise ValueError('Pichu projectile GX table identity changed')
    rows = []
    for label in ('Pichu tjolt ground', 'Pichu tjolt air', 'Pichu thunder', 'Mario fireball'):
        marker = text.index('// ' + label)
        start = text.rfind('    {', 0, marker)
        end = text.index('    },', marker) + len('    },')
        rows.append(text[start:end].strip().rstrip(','))
    with helper.open('a') as file:
        file.write('struct sdata_ItemGXLink it_803F2F28[118] = {\n'
                   ' [It_Kind_Mario_Fire-It_Kind_Kuriboh]={it_8026EECC},\n'
                   ' [It_Kind_Pichu_TJolt_Ground-It_Kind_Kuriboh]={it_8026EECC},\n'
                   ' [It_Kind_Pichu_TJolt_Air-It_Kind_Kuriboh]={it_8026EECC},\n'
                   ' [It_Kind_Pichu_Thunder-It_Kind_Kuriboh]={it_8026EECC},\n};\n'
                   'struct ItemLogicTable it_803F3100[118] = {\n'
                   ' [It_Kind_Pichu_TJolt_Ground-It_Kind_Kuriboh]=' + rows[0] + ',\n'
                   ' [It_Kind_Pichu_TJolt_Air-It_Kind_Kuriboh]=' + rows[1] + ',\n'
                   ' [It_Kind_Pichu_Thunder-It_Kind_Kuriboh]=' + rows[2] + ',\n'
                   ' [It_Kind_Mario_Fire-It_Kind_Kuriboh]=' + rows[3] + ',\n};\n')
    ledger.append(source)
    append(helper, 'src/melee/it/it_26B1.c',
           ('it_8026B3A8', 'it_8026B894', 'it_8026BB68', 'it_8026B6C8', 'itGetKind'))
    append(helper, 'src/melee/it/itgroundcoll.c', ('it_8026E9A4','it_8026D9A0'))
    append(out/'stage_collision_init.c','src/melee/mp/mpcoll.c',('mpColl_800477E0',))
    append(helper, 'src/melee/mp/mplib.c', ('mpCheckAllRemap',))
    # Items load their fixed ECB in the original priority-1 physics pass.
    # Keep its clamp/rotation computation and real descriptor values; fighter
    # JObj ECB support alone does not cover this gameplay collision dependency.
    append(helper, 'src/melee/mp/mpcoll.c',
           ('update_min_max_2', 'clamp_above_2', 'clamp_below_2',
            'mpColl_LoadECB_Fixed'))
    append(helper, 'src/melee/lb/lb_00B0.c', ('lb_8000B9D8', 'lb_8000BA0C'))
    append(helper, 'src/melee/ft/ftlib.c',
           ('vector_add', 'ftLib_GetECBCenter', 'ftLib_GetTeam', 'ftLib_IncFighterRefCount',
            'ftLib_DecFighterRefCount', 'ftLib_GetPlayerIndex', 'ftLib_IsSubFighter'))
    append(helper, 'src/melee/it/it_279C.c',
           ('it_8027B070', 'it_8027B408', 'it_8027B508'))
    append(helper, 'src/melee/it/itzako.c', ('it_2725_Logic9_Destroyed',))
    append(helper, 'src/melee/ft/ftdata.c', ('ftData_80085560',))
    append(helper, 'src/melee/db/dbitem.c', ('db_80225DD8',))
    append(helper, 'src/melee/db/dbanim.c', ('fn_8022697C',))
    append(helper, 'src/melee/ft/ft_0881.c',
           ('ft_80089118', 'getStaleMul', 'ft_80089228'))
    # Collision sound selection remains original; the final audio device call
    # already ends at the shared headless output boundary in this unit.
    append(out / 'startup_status.c', 'src/melee/lb/lbaudio_ax.c',
           ('lbAudioAx_80024184',))

    collision = out / 'projectile_collision.c'
    collision.write_text('/* Original hit/hurt capsule and victim tracking bodies. */\n')
    append(collision, 'src/melee/lb/lbcollision.c',
           ('lbColl_80005EBC', 'lbColl_80006E58', 'lbColl_8000805C',
            'lbColl_80008688', 'lbColl_8000ACFC'))
    collision_text = (root / 'src/melee/lb/lbcollision.c').read_text()
    hit_sfx = re.search(r'int lbColl_803B9880\[\] = \{.*?\};',
                        collision_text, re.S).group()
    append(collision, 'src/melee/lb/lbcollision.c', ('lbColl_80005BB0',),
           hit_sfx + '\n')

    # pl_800384DC records bonus attack/hit statistics and then sets a copied
    # fighter event flag. Keep the original unconditional flag write; omit
    # its statistics block, which has no gameplay/timing/RNG readers.
    source = 'src/melee/pl/pltrick.c'
    body, line = definition((root / source).read_text(), 'pl_800384DC')
    begin = body.index('    if (ev.x0.x2073 != 0 && ev.x0.x2073 < 0x64) {')
    end = body.index('    fp->x2074.x10.x0.x2084_b7 = 1;')
    body = body[:begin] + '    /* Output-only bonus table updates omitted. */\n' + body[end:]
    with helper.open('a') as file:
        file.write('#include <melee/pl/pltrick.h>\n#include <melee/pl/types.h>\n'
                   '#include <melee/ft/inlines.h>\n'
                   f'#line {line} "{source}"\n' + body + '\n')
    ledger.extend(('src/melee/it/it_26B1.c', 'src/melee/it/itgroundcoll.c',
                   'src/melee/mp/mplib.c', 'src/melee/mp/mpcoll.c',
                   'src/melee/lb/lb_00B0.c', 'src/melee/ft/ftlib.c',
                   'src/melee/ft/ftdata.c', 'src/melee/it/it_279C.c', 'src/melee/db/dbitem.c',
                   'src/melee/db/dbanim.c', 'src/melee/it/itzako.c',
                   'src/melee/ft/ft_0881.c', 'src/melee/lb/lbcollision.c',
                   'src/melee/lb/lbaudio_ax.c',
                   'src/melee/pl/pltrick.c', 'src/melee/pl/plbonuslib.c'))
    sources.extend((str(helper), str(collision), 'research/target-test/native/projectile_native.c',
                    'research/target-test/native/projectile_linked.c',
                    'research/target-test/native/projectile_thunder.c','research/target-test/native/projectile_mario.c'))
    return sources, ledger
