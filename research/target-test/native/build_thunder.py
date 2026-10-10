"""Bounded original aerial Thunder controls with explicit host pointer transport."""
from sdk_math import definition, enter
from definitions import FIGHTER_RUNTIME


def generate_thunder(root, out, append):
    source='src/melee/ft/kinds/ftPikachu/ftpikachuspeciallw.c'
    path=out/'fighter_thunder.c'
    path.write_text('#include <melee/ft/fighter.h>\n#include <melee/ft/kinds/ftPikachu/types.h>\n')
    # Thunder's fighter callbacks compile whole with ftpikachuspeciallw.c.
    # Thunder's command handlers come from the whole ftaction.c unit.
    append(path,'src/melee/ft/ft_0899.c',('ft_8008A1B8',))
    append(path,'src/melee/ft/ft_084E.c',('ft_80084EEC',))
    append(path,'src/melee/it/itgroundcoll.c',('it_8026DA70',))
    text=path.read_text();body,_=definition(text,'it_8026DA70')
    kinds=[a.item_kind for r in FIGHTER_RUNTIME.values() for a in r.articles if a.name=='thunder']
    accepted='&&'.join(f'GET_ITEM(gobj)->kind!={kind}' for kind in kinds)
    guard=f'\n    if(!native_integrated_course||({accepted}))native_fail("unsupported Thunder terrain collision scope");\n'
    path.write_text(text.replace(body,enter(body,guard)))
    return [str(path)],['research/target-test/native/build_thunder.py',source,'src/melee/ft/ft_0899.c','src/melee/ft/ft_084E.c','src/melee/ft/kinds/ftPikachu/types.h','src/melee/it/it_26B1.c','src/melee/it/it_2725.c','src/melee/it/itgroundcoll.c']

